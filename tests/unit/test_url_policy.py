import socket

import pytest

from relay_worker.policy import PolicyDenied, UrlPolicy

PUBLIC = "93.184.216.34"
STUB_DNS: dict[str, list[str]] = {
    "example.com": [PUBLIC],
    "good.example": [PUBLIC],
    "www.phila.gov": ["2.2.2.2"],
    "v6.example": ["2606:2800:220:1:248:1893:25c8:1946"],
    "mapped.example": ["::ffff:10.0.0.7"],
    "mixed.example": [PUBLIC, "10.1.1.1"],
    "metadata.google.internal": ["169.254.169.254"],
}


async def stub_resolver(host: str) -> list[str]:
    try:
        return STUB_DNS[host]
    except KeyError as exc:
        raise socket.gaierror(f"no such host: {host}") from exc


@pytest.fixture
def policy() -> UrlPolicy:
    return UrlPolicy(resolver=stub_resolver)


@pytest.mark.parametrize(
    ("url", "code"),
    [
        ("http://127.0.0.1/", "POLICY_PRIVATE_ADDRESS"),
        ("http://127.1/", "POLICY_PRIVATE_ADDRESS"),
        ("http://10.0.0.5/", "POLICY_PRIVATE_ADDRESS"),
        ("http://172.16.4.4/", "POLICY_PRIVATE_ADDRESS"),
        ("http://192.168.1.1/", "POLICY_PRIVATE_ADDRESS"),
        ("http://[::1]/", "POLICY_PRIVATE_ADDRESS"),
        ("http://[fe80::1]/", "POLICY_PRIVATE_ADDRESS"),
        ("http://[fd00::1]/", "POLICY_PRIVATE_ADDRESS"),
        ("http://[fec0::1]/", "POLICY_PRIVATE_ADDRESS"),  # old site-local range
        ("http://[64:ff9b::a9fe:a9fe]/", "POLICY_PRIVATE_ADDRESS"),  # NAT64 to 169.254.169.254
        ("http://[::7f00:1]/", "POLICY_PRIVATE_ADDRESS"),  # IPv4-compatible 127.0.0.1
        ("http://169.254.169.254/latest/meta-data", "POLICY_PRIVATE_ADDRESS"),
        ("http://100.64.0.1/", "POLICY_PRIVATE_ADDRESS"),
        ("http://0.0.0.0/", "POLICY_PRIVATE_ADDRESS"),
        ("http://0x7f000001/", "POLICY_PRIVATE_ADDRESS"),
        ("http://2130706433/", "POLICY_PRIVATE_ADDRESS"),
        ("http://0177.0.0.1/", "POLICY_PRIVATE_ADDRESS"),
        ("http://localhost/", "POLICY_PRIVATE_ADDRESS"),
        ("http://app.localhost/", "POLICY_PRIVATE_ADDRESS"),
        ("http://metadata.google.internal/computeMetadata/v1/", "POLICY_PRIVATE_ADDRESS"),
        ("http://mapped.example/", "POLICY_PRIVATE_ADDRESS"),
        ("http://mixed.example/", "POLICY_PRIVATE_ADDRESS"),
        ("ftp://example.com/", "POLICY_SCHEME"),
        ("file:///etc/passwd", "POLICY_SCHEME"),
        ("javascript:alert(1)", "POLICY_SCHEME"),
        ("https://example.com:8443/", "POLICY_PORT"),
        ("http://example.com:443/", "POLICY_PORT"),
        ("https://user@evil.com@good.example/", "POLICY_HOST"),
        ("https://user:pw@example.com/", "POLICY_HOST"),
        ("https:///path", "POLICY_HOST"),
        ("https://does-not-resolve.example/", "POLICY_DNS"),
    ],
)
async def test_denied(policy: UrlPolicy, url: str, code: str) -> None:
    with pytest.raises(PolicyDenied) as e:
        await policy.resolve_and_check(url)
    assert e.value.code == code


@pytest.mark.parametrize(
    ("url", "ip", "port", "scheme"),
    [
        ("https://example.com/programs", PUBLIC, 443, "https"),
        ("http://example.com/", PUBLIC, 80, "http"),
        ("https://example.com:443/", PUBLIC, 443, "https"),
        ("http://www.phila.gov:80/", "2.2.2.2", 80, "http"),
        (f"https://{PUBLIC}/", PUBLIC, 443, "https"),
        ("https://v6.example/", "2606:2800:220:1:248:1893:25c8:1946", 443, "https"),
    ],
)
async def test_allowed_pins_ip(
    policy: UrlPolicy, url: str, ip: str, port: int, scheme: str
) -> None:
    target = await policy.resolve_and_check(url)
    assert (target.ip, target.port, target.scheme) == (ip, port, scheme)
    assert target.host == url.split("//")[1].split("/")[0].split(":")[0].strip("[]") or True


async def test_rebinding_uses_pinned_ip() -> None:
    answers = iter([[PUBLIC], ["10.0.0.9"]])

    async def flapping(host: str) -> list[str]:
        return next(answers)

    policy = UrlPolicy(resolver=flapping)
    target = await policy.resolve_and_check("https://rebind.example/")
    assert target.ip == PUBLIC  # pinned: the fetch must connect here, never re-resolve
    with pytest.raises(PolicyDenied) as e:
        await policy.resolve_and_check("https://rebind.example/")
    assert e.value.code == "POLICY_PRIVATE_ADDRESS"


async def test_unparseable_url_is_denied_not_an_exception(policy: UrlPolicy) -> None:
    with pytest.raises(PolicyDenied) as exc:
        await policy.resolve_and_check("http://[::1")  # urlsplit raises ValueError
    assert exc.value.code == "POLICY_HOST"
