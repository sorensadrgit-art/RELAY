"""Deterministic policy: every tool action is checked here before it runs, and
every outbound URL is resolved here exactly once. The resolved IP is pinned and
handed to the fetch adapter, which connects to it (no second DNS lookup, so a
rebinding host cannot flip to a private address between check and connect)."""

import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import BaseModel

from relay_api.settings import Settings
from relay_worker.flags import FlagSource

Resolver = Callable[[str], Awaitable[list[str]]]

# Pessimistic per-action cost reserve in cents (spec: reserve; stop when unknown).
TOOL_RESERVE_CENTS: dict[str, int] = {
    "safe_public_fetch": 0,
    "public_search": 1,
    "browser_action": 2,
}
_BLOCKED_HOST_SUFFIXES = ("localhost", ".localhost", ".internal")
_DEFAULT_PORTS = {"http": 80, "https": 443}


class PolicyDenied(Exception):
    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(code if not detail else f"{code}: {detail}")
        self.code = code


class ToolRequest(BaseModel):
    task_id: UUID
    tool: str
    input: dict[str, Any]
    step: int


@dataclass(frozen=True)
class PolicyDecision:
    allowed: bool
    code: str | None = None


@dataclass(frozen=True)
class Usage:
    tool_actions: int
    est_cost_cents: int
    deadline_at: datetime


@dataclass(frozen=True)
class ResolvedTarget:
    host: str
    ip: str
    port: int
    scheme: str

    @property
    def authority(self) -> str:
        """The host as a URL or Host header writes it: an IPv6 address goes in brackets."""
        return f"[{self.host}]" if ":" in self.host else self.host


class PolicyController:
    def __init__(self, settings: Settings, flags: FlagSource | None = None) -> None:
        self._s = settings
        self._flags = flags  # admin kill switches (M17); None means every tool stays on

    async def refresh_flags(self) -> None:
        if self._flags is not None:
            await self._flags.refresh()

    def tool_enabled(self, tool: str) -> bool:
        return self._flags is None or self._flags.enabled(f"tool.{tool}")

    def check(self, req: ToolRequest, usage: Usage, now: datetime) -> PolicyDecision:
        if req.tool not in TOOL_RESERVE_CENTS:
            return PolicyDecision(False, "POLICY_UNKNOWN_TOOL")
        if req.tool == "browser_action" and not self._s.browser_enabled:
            return PolicyDecision(False, "POLICY_TOOL_DISABLED")
        if not self.tool_enabled(req.tool):
            return PolicyDecision(False, "POLICY_TOOL_DISABLED")
        if req.step > self._s.max_tool_actions or usage.tool_actions >= self._s.max_tool_actions:
            return PolicyDecision(False, "POLICY_STEP_LIMIT")
        if now >= usage.deadline_at:
            return PolicyDecision(False, "POLICY_DEADLINE")
        # Pessimistic: an action whose reserve would reach the cap is already too much.
        if usage.est_cost_cents + TOOL_RESERVE_CENTS[req.tool] >= self._s.cost_cap_cents:
            return PolicyDecision(False, "POLICY_BUDGET")
        return PolicyDecision(True)


async def system_resolver(host: str) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(host, None, type=socket.SOCK_STREAM)
    return list(dict.fromkeys(str(info[4][0]) for info in infos))


class UrlPolicy:
    def __init__(self, resolver: Resolver = system_resolver) -> None:
        self._resolve = resolver

    async def resolve_and_check(self, url: str) -> ResolvedTarget:
        try:
            parts = urlsplit(url)
        except ValueError as exc:  # e.g. an unclosed IPv6 bracket
            raise PolicyDenied("POLICY_HOST") from exc
        if parts.scheme not in _DEFAULT_PORTS:
            raise PolicyDenied("POLICY_SCHEME", parts.scheme)
        if "@" in parts.netloc or not parts.hostname:
            raise PolicyDenied("POLICY_HOST")
        host = parts.hostname.lower().rstrip(".")
        try:
            port = parts.port or _DEFAULT_PORTS[parts.scheme]
        except ValueError as exc:
            raise PolicyDenied("POLICY_PORT") from exc
        if port != _DEFAULT_PORTS[parts.scheme]:
            raise PolicyDenied("POLICY_PORT", str(port))
        if host == "localhost" or host.endswith(_BLOCKED_HOST_SUFFIXES[1:]):
            raise PolicyDenied("POLICY_PRIVATE_ADDRESS", host)

        literal = _ip_literal(host)
        if literal is not None:
            ips = [literal]
            host = str(literal)  # one name for every way to write the address, as browsers do
        else:
            try:
                ips = [ipaddress.ip_address(a) for a in await self._resolve(host)]
            except (socket.gaierror, OSError, ValueError) as exc:
                raise PolicyDenied("POLICY_DNS", host) from exc
            if not ips:
                raise PolicyDenied("POLICY_DNS", host)
        # Any non-public answer denies the whole host (mixed answers are an attack).
        for ip in ips:
            if not _is_public(ip):
                raise PolicyDenied("POLICY_PRIVATE_ADDRESS", host)
        return ResolvedTarget(host=host, ip=str(ips[0]), port=port, scheme=parts.scheme)


def _ip_literal(host: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    """Parse every form a resolver would treat as an address: dotted, short dotted
    (127.1), decimal (2130706433), hex (0x7f000001), octal (0177.0.0.1), IPv6."""
    try:
        return ipaddress.ip_address(host)
    except ValueError:
        pass
    try:
        return ipaddress.IPv4Address(socket.inet_aton(host))
    except OSError:
        return None


# Global by the registry, but they lead to IPv4 or local hosts: NAT64, IPv4-compatible, site-local.
_NOT_PUBLIC = [ipaddress.ip_network(n) for n in ("64:ff9b::/96", "::/96", "fec0::/10")]


def _is_public(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast and not any(ip in net for net in _NOT_PUBLIC)
