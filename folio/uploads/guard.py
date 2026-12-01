"""URL guard (SSRF). One function, used by the API before queueing and by the worker before fetching, and again on
the final URL Firecrawl reports.

Residual risk: Firecrawl resolves DNS itself, so a DNS rebinding answer between our lookup and its fetch is not
closed here. Run Firecrawl on a network that cannot reach internal services (host firewall / separate docker net).
Reference idea: Video-gen-pipline tools/page_screenshot.py `_is_public_host`."""
from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlsplit

BAD_SUFFIXES = (".local", ".internal", ".localhost")
_NAT64 = ipaddress.ip_network("64:ff9b::/96")


class UrlRejected(ValueError):
    """The message is one plain sentence for the user."""


def is_public_ip(ip: ipaddress._BaseAddress) -> bool:
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            return is_public_ip(ip.ipv4_mapped)
        if ip in _NAT64:
            return is_public_ip(ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF))
        if ip.sixtofour is not None and not is_public_ip(ip.sixtofour):
            return False
    # is_global is False for private, loopback, link-local, CGNAT (100.64/10), reserved ranges; the rest is belt and braces
    return bool(ip.is_global) and not (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast
                                       or ip.is_reserved or ip.is_unspecified)


def check_url(url: str, resolve=None) -> str:
    """Return the URL when it is safe to fetch, else raise UrlRejected."""
    u = urlsplit((url or "").strip())
    if u.scheme not in ("http", "https"):
        raise UrlRejected("Only http and https links are accepted.")
    if u.username is not None or u.password is not None:
        raise UrlRejected("Links with a username or password are not accepted.")
    try:
        port = u.port
    except ValueError:
        raise UrlRejected("That link has an invalid port.") from None
    if port not in (None, 80, 443):
        raise UrlRejected("Only links on the standard web ports (80 and 443) are accepted.")
    host = (u.hostname or "").lower().rstrip(".")
    if not host:
        raise UrlRejected("That link has no host name.")
    if host == "localhost" or host.endswith(BAD_SUFFIXES):
        raise UrlRejected("That link points to a private address, so it is not accepted.")
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        if not is_public_ip(literal):
            raise UrlRejected("That link points to a private address, so it is not accepted.")
        return u.geturl()
    try:
        infos = (resolve or socket.getaddrinfo)(host, port or (443 if u.scheme == "https" else 80), type=socket.SOCK_STREAM)
    except OSError:
        raise UrlRejected("That link's host name could not be found.") from None
    addrs = {i[4][0].split("%")[0] for i in infos}
    if not addrs:
        raise UrlRejected("That link's host name could not be found.")
    for a in addrs:
        try:
            ok = is_public_ip(ipaddress.ip_address(a))
        except ValueError:
            ok = False
        if not ok:
            raise UrlRejected("That link points to a private address, so it is not accepted.")
    return u.geturl()
