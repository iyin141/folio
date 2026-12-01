import socket

import pytest

from folio.uploads.guard import UrlRejected, check_url


def resolver(*addrs):
    return lambda host, port, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (a, port)) for a in addrs]


@pytest.mark.parametrize("url", [
    "http://10.0.0.5/x", "http://192.168.1.1/", "http://172.16.3.4/", "http://127.0.0.1/", "http://127.1.2.3:80/",
    "http://169.254.169.254/latest/meta-data/", "http://100.64.0.1/", "http://100.127.255.254/",
    "http://0.0.0.0/", "http://224.0.0.1/", "http://240.0.0.1/",
    "http://[::1]/", "http://[fc00::1]/", "http://[fd12:3456::1]/", "http://[fe80::1]/", "http://[::]/",
    "http://[::ffff:127.0.0.1]/", "http://[::ffff:10.1.2.3]/", "http://[64:ff9b::7f00:1]/",
    "http://localhost/", "http://LOCALHOST./", "http://db.internal/", "http://printer.local/", "http://a.localhost/",
    "http://example.com:8080/", "http://example.com:22/", "https://user:pw@example.com/", "https://user@example.com/",
    "ftp://example.com/f", "file:///etc/passwd", "javascript:alert(1)", "gopher://example.com/", "http:///nohost", "",
])
def test_blocked_without_resolving(url):
    with pytest.raises(UrlRejected):
        check_url(url, resolve=resolver("93.184.216.34"))     # a public resolver answer cannot rescue these


@pytest.mark.parametrize("bad", ["10.0.0.1", "127.0.0.1", "169.254.169.254", "100.64.0.9", "::1", "fc00::1", "::ffff:10.0.0.1"])
def test_host_resolving_to_private_is_blocked(bad):
    with pytest.raises(UrlRejected):
        check_url("https://innocent.example.com/", resolve=resolver(bad))


def test_any_private_address_among_many_blocks():
    with pytest.raises(UrlRejected):
        check_url("https://mixed.example.com/", resolve=resolver("93.184.216.34", "10.0.0.1"))


def test_unresolvable_host_is_rejected():
    def boom(host, port, **k):
        raise socket.gaierror("nope")
    with pytest.raises(UrlRejected):
        check_url("https://nowhere.invalid/", resolve=boom)


@pytest.mark.parametrize("url", ["https://example.com/a?b=1", "http://example.com/", "https://example.com:443/x",
                                 "http://example.com:80/x", "https://[2606:4700::1111]/"])
def test_public_passes(url):
    assert check_url(url, resolve=resolver("93.184.216.34")) == url


def test_resolution_uses_socket_getaddrinfo(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda h, p, **k: [(2, 1, 6, "", ("8.8.8.8", p))])
    assert check_url("https://dns.example/")
    monkeypatch.setattr(socket, "getaddrinfo", lambda h, p, **k: [(2, 1, 6, "", ("127.0.0.1", p))])
    with pytest.raises(UrlRejected):
        check_url("https://dns.example/")
