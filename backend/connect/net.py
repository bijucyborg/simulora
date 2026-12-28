"""Where connections may go. Names are looked up here and the answer is used, so that a name cannot change its mind in between."""
from __future__ import annotations

import asyncio
import ipaddress
import os
import socket

import httpx

from . import ConnectProblem

# Where clouds hand out credentials, besides the link-local range.
NEVER = {ipaddress.ip_address(x) for x in ("fd00:ec2::254", "100.100.100.200", "168.63.129.16")}


def _refused(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%")[0])
    ip = getattr(ip, "ipv4_mapped", None) or ip
    if ip.is_link_local or ip.is_multicast or ip.is_unspecified or ip in NEVER:
        return True
    return os.environ.get("BLOCK_PRIVATE_NETWORKS", "").lower() in ("1", "true", "yes") and not ip.is_global


async def look_up(host: str, port: int) -> str:
    """The address to connect to. Refuses a name when any of its addresses is out of bounds."""
    try:
        found = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        raise ConnectProblem("The address was not found. Check it for typing mistakes.") from None
    addresses = [x[4][0] for x in found]
    if not addresses or any(map(_refused, addresses)):
        raise ConnectProblem("This address cannot be used.")
    return addresses[0]


class _Guarded(httpx.AsyncHTTPTransport):
    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        address = await look_up(host, request.url.port or (443 if request.url.scheme == "https" else 80))
        request.extensions = {**request.extensions, "sni_hostname": host}  # the certificate must still be for the name
        request.url = request.url.copy_with(host=address)
        return await super().handle_async_request(request)


def web_client(timeout: float = 30) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=_Guarded(), timeout=timeout, follow_redirects=False)
