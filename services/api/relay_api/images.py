"""Screenshot minimization without decoding (audit G-6, spec M04). The container is
walked chunk by chunk: the type and size come from the header, metadata chunks are
dropped, pixel data is copied verbatim. Nothing here allocates a bitmap, so a
crafted image cannot blow up memory or CPU."""

import struct
from dataclasses import dataclass
from typing import Literal

MediaType = Literal["image/png", "image/jpeg", "image/webp"]
MAX_BYTES = 10_485_760
MAX_SIDE = 4096
MEDIA_TYPES: frozenset[str] = frozenset({"image/png", "image/jpeg", "image/webp"})

_PNG_SIG = b"\x89PNG\r\n\x1a\n"
# Chunks the decoder needs (critical) or that change how pixels look; everything
# else (tEXt, iTXt, zTXt, eXIf, tIME, private chunks) is dropped.
_PNG_KEEP = frozenset(
    {
        b"IHDR",
        b"PLTE",
        b"IDAT",
        b"IEND",
        b"tRNS",
        b"gAMA",
        b"sRGB",
        b"pHYs",
        b"acTL",
        b"fcTL",
        b"fdAT",
    }
)
_JPEG_SOF = frozenset(range(0xC0, 0xD0)) - {0xC4, 0xC8, 0xCC}  # frame headers carry the size
_JPEG_KEEP_APP = {0xE0, 0xEE}  # JFIF, Adobe colour transform; APP1..APP13/APP15 and COM go
_WEBP_DROP = {b"EXIF", b"XMP "}
_VP8X_META_FLAGS = 0x08 | 0x04  # EXIF, XMP


class ImageError(Exception):
    def __init__(self, code: Literal["UNSUPPORTED_CONTEXT_TYPE", "CONTEXT_INVALID"]) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class ImageInfo:
    media_type: MediaType
    width: int
    height: int


def sniff(data: bytes) -> ImageInfo:
    try:
        return _sniff(data)
    except (struct.error, IndexError) as exc:  # truncated or lying length fields
        raise ImageError("CONTEXT_INVALID") from exc


def strip_metadata(data: bytes) -> bytes:
    try:
        return _strip(data)
    except (struct.error, IndexError) as exc:
        raise ImageError("CONTEXT_INVALID") from exc


def _sniff(data: bytes) -> ImageInfo:
    if data.startswith(_PNG_SIG):
        return _png_info(data)
    if data.startswith(b"\xff\xd8"):
        return _jpeg_info(data)
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return _webp_info(data)
    raise ImageError("UNSUPPORTED_CONTEXT_TYPE")


def _strip(data: bytes) -> bytes:
    info = _sniff(data)
    if info.media_type == "image/png":
        return _PNG_SIG + b"".join(raw for kind, raw in _png_chunks(data) if kind in _PNG_KEEP)
    if info.media_type == "image/jpeg":
        return _jpeg_strip(data)
    return _webp_strip(data)


# PNG ---------------------------------------------------------------------------


def _png_chunks(data: bytes) -> list[tuple[bytes, bytes]]:
    out: list[tuple[bytes, bytes]] = []
    pos = len(_PNG_SIG)
    while pos < len(data):
        if pos + 8 > len(data):
            raise ImageError("CONTEXT_INVALID")
        (length,) = struct.unpack(">I", data[pos : pos + 4])
        kind = data[pos + 4 : pos + 8]
        end = pos + 12 + length
        if end > len(data) or not kind.isalpha():
            raise ImageError("CONTEXT_INVALID")
        out.append((kind, data[pos:end]))
        pos = end
        if kind == b"IEND":
            break
    if not out or out[0][0] != b"IHDR" or out[-1][0] != b"IEND":
        raise ImageError("CONTEXT_INVALID")
    return out


def _png_info(data: bytes) -> ImageInfo:
    chunks = _png_chunks(data)
    ihdr = chunks[0][1]
    width, height = struct.unpack(">II", ihdr[8:16])
    if not (width and height):
        raise ImageError("CONTEXT_INVALID")
    return ImageInfo("image/png", width, height)


# JPEG --------------------------------------------------------------------------


def _jpeg_segments(data: bytes) -> tuple[list[tuple[int, bytes]], bytes]:
    """Segments up to and including SOS, then the rest (entropy data + EOI) verbatim."""
    segments: list[tuple[int, bytes]] = []
    pos = 2
    while True:
        if pos + 4 > len(data) or data[pos] != 0xFF:
            raise ImageError("CONTEXT_INVALID")
        marker = data[pos + 1]
        if marker == 0xD9:  # EOI before any scan
            raise ImageError("CONTEXT_INVALID")
        (length,) = struct.unpack(">H", data[pos + 2 : pos + 4])
        end = pos + 2 + length
        if length < 2 or end > len(data):
            raise ImageError("CONTEXT_INVALID")
        segments.append((marker, data[pos:end]))
        pos = end
        if marker == 0xDA:
            return segments, data[pos:]


def _jpeg_info(data: bytes) -> ImageInfo:
    segments, _ = _jpeg_segments(data)
    for marker, raw in segments:
        if marker in _JPEG_SOF:
            height, width = struct.unpack(">HH", raw[5:9])
            if not (width and height):
                raise ImageError("CONTEXT_INVALID")
            return ImageInfo("image/jpeg", width, height)
    raise ImageError("CONTEXT_INVALID")


def _jpeg_strip(data: bytes) -> bytes:
    segments, rest = _jpeg_segments(data)
    kept = [
        raw
        for marker, raw in segments
        if not ((0xE1 <= marker <= 0xEF and marker not in _JPEG_KEEP_APP) or marker == 0xFE)
    ]
    return b"\xff\xd8" + b"".join(kept) + rest


# WebP --------------------------------------------------------------------------


def _webp_chunks(data: bytes) -> list[tuple[bytes, bytes]]:
    out: list[tuple[bytes, bytes]] = []
    pos = 12
    while pos + 8 <= len(data):
        fourcc = data[pos : pos + 4]
        (length,) = struct.unpack("<I", data[pos + 4 : pos + 8])
        end = pos + 8 + length
        if end > len(data):
            raise ImageError("CONTEXT_INVALID")
        out.append((fourcc, data[pos + 8 : end]))
        pos = end + (length % 2)
    if not out:
        raise ImageError("CONTEXT_INVALID")
    return out


def _webp_info(data: bytes) -> ImageInfo:
    fourcc, payload = _webp_chunks(data)[0]
    if fourcc == b"VP8X" and len(payload) >= 10:
        width = int.from_bytes(payload[4:7], "little") + 1
        height = int.from_bytes(payload[7:10], "little") + 1
    elif fourcc == b"VP8 " and len(payload) >= 10 and payload[3:6] == b"\x9d\x01\x2a":
        width, height = struct.unpack("<HH", payload[6:10])
        width, height = width & 0x3FFF, height & 0x3FFF
    elif fourcc == b"VP8L" and len(payload) >= 5 and payload[0] == 0x2F:
        bits = int.from_bytes(payload[1:5], "little")
        width, height = (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    else:
        raise ImageError("CONTEXT_INVALID")
    if not (width and height):
        raise ImageError("CONTEXT_INVALID")
    return ImageInfo("image/webp", width, height)


def _webp_strip(data: bytes) -> bytes:
    chunks: list[bytes] = [b"WEBP"]
    for fourcc, payload in _webp_chunks(data):
        if fourcc in _WEBP_DROP:
            continue
        if fourcc == b"VP8X":
            payload = bytes([payload[0] & ~_VP8X_META_FLAGS]) + payload[1:]
        chunks.append(fourcc + struct.pack("<I", len(payload)) + payload)
        if len(payload) % 2:
            chunks.append(b"\x00")
    body = b"".join(chunks)
    return b"RIFF" + struct.pack("<I", len(body)) + body
