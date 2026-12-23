"""Image sniffing and metadata stripping without decoding pixels. Fixtures are
built by hand from the container formats so no imaging library is needed."""

import struct
import time
import zlib

import pytest

from relay_api.images import MAX_SIDE, ImageError, sniff, strip_metadata

PNG_SIG = b"\x89PNG\r\n\x1a\n"


def chunk(kind: bytes, body: bytes) -> bytes:
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))


def png(width: int = 2, height: int = 3, *, extra: list[bytes] | None = None) -> bytes:
    ihdr = chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
    idat = chunk(b"IDAT", zlib.compress(b"\x00" + b"\xff\x00\x00" * width) * 1)
    return PNG_SIG + ihdr + b"".join(extra or []) + idat + chunk(b"IEND", b"")


def seg(marker: int, body: bytes) -> bytes:
    return bytes([0xFF, marker]) + struct.pack(">H", len(body) + 2) + body


def jpeg(width: int = 4, height: int = 5, *, extra: list[bytes] | None = None) -> bytes:
    app0 = seg(0xE0, b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00")
    sof0 = seg(0xC0, struct.pack(">BHHB", 8, height, width, 1) + b"\x01\x11\x00")
    sos = seg(0xDA, b"\x01\x01\x00\x00\x3f\x00")
    scan = b"\x12\x34\xff\x00\x56"  # entropy-coded data with a stuffed 0xFF00
    return b"\xff\xd8" + app0 + b"".join(extra or []) + sof0 + sos + scan + b"\xff\xd9"


def riff(chunks: list[tuple[bytes, bytes]]) -> bytes:
    body = b"WEBP"
    for fourcc, payload in chunks:
        body += (
            fourcc
            + struct.pack("<I", len(payload))
            + payload
            + (b"\x00" if len(payload) % 2 else b"")
        )
    return b"RIFF" + struct.pack("<I", len(body)) + body


def vp8x(width: int, height: int, flags: int) -> bytes:
    return (
        bytes([flags, 0, 0, 0])
        + (width - 1).to_bytes(3, "little")
        + (height - 1).to_bytes(3, "little")
    )


def vp8(width: int, height: int) -> bytes:
    return b"\x00\x00\x00\x9d\x01\x2a" + struct.pack("<HH", width, height) + b"\x00" * 8


EXIF_PNG = chunk(b"eXIf", b"Exif\x00\x00II*\x00" + b"\x01" * 20)
TEXT_PNG = chunk(b"tEXt", b"Author\x00Soren")
EXIF_JPEG = seg(0xE1, b"Exif\x00\x00II*\x00" + b"\x02" * 30)
COMMENT_JPEG = seg(0xFE, b"taken at home")


def test_png_sniff_dimensions() -> None:
    info = sniff(png(640, 480))
    assert (info.media_type, info.width, info.height) == ("image/png", 640, 480)


def test_png_strips_text_and_exif_chunks_keeps_pixels() -> None:
    data = png(extra=[TEXT_PNG, EXIF_PNG])
    out = strip_metadata(data)
    assert b"tEXt" not in out and b"eXIf" not in out and b"Soren" not in out
    assert out == png()  # identical critical chunks, valid CRCs
    assert sniff(out).width == 2


def test_jpeg_sniff_dimensions() -> None:
    info = sniff(jpeg(1024, 768))
    assert (info.media_type, info.width, info.height) == ("image/jpeg", 1024, 768)


def test_jpeg_strips_app1_exif_and_comment_keeps_scan() -> None:
    out = strip_metadata(jpeg(extra=[EXIF_JPEG, COMMENT_JPEG]))
    assert b"Exif" not in out and b"taken at home" not in out
    assert out == jpeg()
    assert out.endswith(b"\x12\x34\xff\x00\x56\xff\xd9")


def test_webp_vp8x_strips_exif_chunk_and_flag() -> None:
    data = riff(
        [
            (b"VP8X", vp8x(300, 200, 0x08)),
            (b"EXIF", b"II*\x00" + b"\x03" * 11),
            (b"VP8 ", vp8(300, 200)),
        ]
    )
    info = sniff(data)
    assert (info.media_type, info.width, info.height) == ("image/webp", 300, 200)
    out = strip_metadata(data)
    assert b"EXIF" not in out
    assert out == riff([(b"VP8X", vp8x(300, 200, 0x00)), (b"VP8 ", vp8(300, 200))])
    assert struct.unpack("<I", out[4:8])[0] == len(out) - 8  # RIFF size fixed


def test_webp_simple_vp8_dimensions_and_passthrough() -> None:
    data = riff([(b"VP8 ", vp8(16, 9))])
    assert (sniff(data).width, sniff(data).height) == (16, 9)
    assert strip_metadata(data) == data


@pytest.mark.parametrize(
    "data",
    [b"%PDF-1.7\n%\xe2\xe3\xcf\xd3", b"GIF89a" + b"\x00" * 20, b"", b"\x89PNG\r\n\x1a"],
)
def test_wrong_magic_is_unsupported(data: bytes) -> None:
    with pytest.raises(ImageError) as exc:
        sniff(data)
    assert exc.value.code == "UNSUPPORTED_CONTEXT_TYPE"


def test_polyglot_png_header_with_jpeg_body_is_invalid() -> None:
    with pytest.raises(ImageError) as exc:
        sniff(PNG_SIG + jpeg())
    assert exc.value.code == "CONTEXT_INVALID"


def test_truncated_jpeg_without_frame_header_is_invalid() -> None:
    with pytest.raises(ImageError) as exc:
        sniff(b"\xff\xd8" + seg(0xE0, b"JFIF\x00") + b"\xff\xd9")
    assert exc.value.code == "CONTEXT_INVALID"


def test_dimension_over_limit_is_reported_not_rejected_here() -> None:
    info = sniff(png(MAX_SIDE + 1, 10))
    assert info.width == MAX_SIDE + 1  # the route decides; sniff only reads the header


def test_huge_chunk_png_is_walked_not_decoded() -> None:
    bomb = png(100, 100, extra=[chunk(b"tEXt", b"x\x00" + b"\x00" * 9_000_000)])
    started = time.perf_counter()
    out = strip_metadata(bomb)
    assert time.perf_counter() - started < 1.0
    assert len(out) < 1024
    assert sniff(out).width == 100


# Review fix pass: crafted headers must be CONTEXT_INVALID, never a bare exception.
@pytest.mark.parametrize(
    "data",
    [
        PNG_SIG + chunk(b"IHDR", b"") + chunk(b"IEND", b""),  # IHDR without a body
        b"\xff\xd8" + seg(0xC0, b"\x08\x00"),  # SOF too short for its dimensions
        riff([(b"ABCD", b"xx"), (b"VP8X", b"")]),  # empty VP8X that is not the first chunk
    ],
)
def test_crafted_headers_raise_image_error_only(data: bytes) -> None:
    for fn in (sniff, strip_metadata):
        try:
            fn(data)
        except ImageError as exc:
            assert exc.code == "CONTEXT_INVALID"


def test_webp_strip_handles_many_small_chunks_linearly() -> None:
    """A WebP with many small chunks must not be quadratic in time."""
    import struct
    import time

    from relay_api.images import strip_metadata

    # All payloads even-length (WebP spec: odd chunks need a pad byte).
    flags = 0x00
    vp8x_payload = bytes([flags, 0, 0, 0]) + b"\x09\x00\x00" + b"\x09\x00\x00"  # 10x10
    vp8_payload = b"\x9d\x01\x2a" + struct.pack("<HH", 10, 10) + b"\x00" * 21  # 28 bytes
    chunks_data = (
        b"VP8X"
        + struct.pack("<I", len(vp8x_payload))
        + vp8x_payload
        + b"VP8 "
        + struct.pack("<I", len(vp8_payload))
        + vp8_payload
    )
    for i in range(300):
        tag = f"C{i:03d}".encode()[:4]
        payload = b"xx"
        chunks_data += tag + struct.pack("<I", len(payload)) + payload
    body = b"WEBP" + chunks_data
    data = b"RIFF" + struct.pack("<I", len(body)) + body

    t0 = time.monotonic()
    result = strip_metadata(data)
    elapsed = time.monotonic() - t0
    assert elapsed < 1.0, f"WebP strip took {elapsed:.2f}s for 300 small chunks"
    assert b"VP8X" in result
    assert b"VP8 " in result
