"""Who is asking: local, secure, client address (a proxy on the same host is not local)."""

from __future__ import annotations

from email.message import Message

import pytest

from kdx_core.kernel.client_origin import (
    FORWARD_HEADERS,
    client_address,
    is_local,
    is_secure,
)


def test_a_proxy_on_the_same_host_is_not_local():
    assert is_local("127.0.0.1", {"Host": "127.0.0.1:8765"}) is True
    assert is_local("127.0.0.1", {"Host": "kdx.example.org"}) is False
    assert (
        is_local("127.0.0.1", {"Host": "127.0.0.1:8765", "X-Forwarded-For": "203.0.113.9"}) is False
    )


@pytest.mark.parametrize(
    "host", ["[::1]:8765", "localhost", "LOCALHOST:80", "127.0.0.5:1", "[::1]"]
)
def test_loopback_host_forms_are_local(host):
    assert is_local("127.0.0.1", {"host": host}) is True


@pytest.mark.parametrize("host", ["", "10.0.0.1:80", "localhost.example.org", "[::2]:1"])
def test_other_hosts_are_not_local(host):
    assert is_local("127.0.0.1", {"Host": host}) is False


def test_missing_host_or_remote_peer_is_not_local():
    assert is_local("127.0.0.1", {}) is False
    assert is_local("::1", {"Host": "localhost"}) is True
    assert is_local("192.168.1.5", {"Host": "localhost"}) is False
    assert is_local("not-an-ip", {"Host": "localhost"}) is False


@pytest.mark.parametrize("name", FORWARD_HEADERS)
def test_any_forward_header_makes_a_request_not_local(name):
    assert is_local("127.0.0.1", {"Host": "localhost", name.lower(): "x"}) is False


def test_headers_may_be_an_email_message():
    msg = Message()
    msg["HOST"] = "localhost:1"
    assert is_local("127.0.0.1", msg) is True
    msg["x-forwarded-for"] = "1.2.3.4"
    assert is_local("127.0.0.1", msg) is False


def test_forwarded_for_is_read_only_from_a_trusted_proxy():
    h = {"X-Forwarded-For": "203.0.113.9, 10.0.0.2"}
    assert client_address("10.0.0.2", h, []) == "10.0.0.2"
    assert client_address("10.0.0.2", h, ["10.0.0.0/8"]) == "203.0.113.9"


def test_client_address_takes_the_rightmost_untrusted_hop():
    h = {"x-forwarded-for": "6.6.6.6, 203.0.113.9, 10.0.0.3"}
    assert client_address("10.0.0.2", h, ["10.0.0.0/8"]) == "203.0.113.9"
    assert client_address("10.0.0.2", {"X-Forwarded-For": "10.0.0.3"}, ["10.0.0.0/8"]) == "10.0.0.2"
    assert client_address("10.0.0.2", {"X-Forwarded-For": "junk"}, ["10.0.0.0/8"]) == "10.0.0.2"
    assert client_address("10.0.0.2", {}, ["10.0.0.0/8"]) == "10.0.0.2"
    assert client_address("1.1.1.1", h, ["10.0.0.0/8"]) == "1.1.1.1"


def test_secure_through_a_trusted_proxy_or_tls():
    assert is_secure(
        "10.0.0.2", {"X-Forwarded-Proto": "https"}, tls=False, trusted=["10.0.0.2"], public_url=""
    )
    assert not is_secure(
        "10.0.0.3", {"X-Forwarded-Proto": "https"}, tls=False, trusted=["10.0.0.2"], public_url=""
    )
    assert is_secure("1.2.3.4", {}, tls=True, trusted=[], public_url="")


def test_trusted_proxies_must_be_addresses_or_cidrs():
    from kdx_core.kernel.client_origin import clean_trusted_proxies

    assert clean_trusted_proxies([" 10.0.0.0/8 ", "::1", ""]) == ("10.0.0.0/8", "::1")
    with pytest.raises(ValueError, match="trusted_proxies"):
        clean_trusted_proxies(["proxy.lan"])


def test_public_url_is_empty_or_http_url():
    from kdx_core.kernel.client_origin import clean_public_url

    assert clean_public_url("") == ""
    assert clean_public_url("https://kdx.example.org/") == "https://kdx.example.org"
    for bad in ("kdx.example.org", "ftp://x.org", "https://"):
        with pytest.raises(ValueError, match="public_url"):
            clean_public_url(bad)


URL = "https://kdx.example.org"


def _secure(peer, headers, trusted=(), public_url=URL):
    return is_secure(peer, headers, tls=False, trusted=list(trusted), public_url=public_url)


def test_public_url_host_counts_only_behind_a_loopback_or_trusted_peer():
    assert _secure("127.0.0.1", {"Host": "kdx.example.org"})
    assert _secure("127.0.0.1", {"Host": "KDX.example.org:443"})
    assert _secure("10.0.0.2", {"Host": "kdx.example.org"}, trusted=["10.0.0.2"])
    assert not _secure("203.0.113.9", {"Host": "kdx.example.org"})
    assert not _secure("127.0.0.1", {"Host": "other.org"})
    assert not _secure(
        "127.0.0.1", {"Host": "kdx.example.org"}, public_url="http://kdx.example.org"
    )
    assert not _secure("127.0.0.1", {}, public_url=URL)


def test_a_trusted_proxys_explicit_http_wins_over_public_url():
    h = {"Host": "kdx.example.org", "X-Forwarded-Proto": "http"}
    assert not _secure("10.0.0.2", h, trusted=["10.0.0.2"])
    assert _secure("10.0.0.2", {**h, "X-Forwarded-Proto": "https"}, trusted=["10.0.0.2"])


def test_the_rightmost_forwarded_proto_is_the_trusted_proxys_own():
    t = ["10.0.0.2"]
    assert not _secure("10.0.0.2", {"X-Forwarded-Proto": "https, http"}, t, "")
    assert _secure("10.0.0.2", {"X-Forwarded-Proto": "http, https"}, t, "")


def test_repeated_headers_are_joined():
    msg = Message()
    msg["X-Forwarded-Proto"] = "https"
    msg["X-Forwarded-Proto"] = "http"
    assert not _secure("10.0.0.2", msg, ["10.0.0.2"], "")
    xff = Message()
    xff["X-Forwarded-For"] = "203.0.113.9"
    xff["X-Forwarded-For"] = "10.0.0.3"
    assert client_address("10.0.0.2", xff, ["10.0.0.0/8"]) == "203.0.113.9"


def test_a_declared_proxy_deployment_is_never_local():
    h = {"Host": "127.0.0.1:8765"}
    assert is_local("127.0.0.1", h) is True
    assert is_local("127.0.0.1", h, proxied=True) is False


def test_any_x_forwarded_header_makes_a_request_not_local():
    assert is_local("127.0.0.1", {"Host": "localhost", "X-Forwarded-Prefix": "/a"}) is False
    assert is_local("127.0.0.1", {"Host": "localhost", "x-forwarded-port": "443"}) is False


def test_client_address_is_normalised_and_ports_are_stripped():
    t = ["10.0.0.0/8"]

    def via(hop):
        return client_address("10.0.0.2", {"X-Forwarded-For": hop}, t)

    assert via("1.2.3.4:5678") == "1.2.3.4"
    assert via("[2001:db8::1]:443") == "2001:db8::1"
    assert via("2001:DB8:0:0::1") == "2001:db8::1"
    assert via("::ffff:1.2.3.4") == "1.2.3.4"
    assert via("fe80::1%eth0") == "fe80::1"
    assert client_address("::ffff:10.0.0.2", {"X-Forwarded-For": "1.2.3.4"}, t) == "1.2.3.4"
    assert client_address("::ffff:1.2.3.4", {}, t) == "1.2.3.4"
