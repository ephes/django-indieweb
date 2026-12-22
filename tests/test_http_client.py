import gzip
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest

from indieweb.http_client import (
    SAFE_HTTP_DEFAULT_LIMITS,
    HTTPResponseTooLarge,
    HTTPTotalTimeoutExceeded,
    UnsafeHTTPUrlError,
    WebmentionRedirectError,
    _blocked_ip_address,
    default_address_resolver,
    disable_client_cookies,
    new_outbound_client,
    request_with_safe_redirects,
    request_with_webmention_redirects,
    resolve_safe_http_url,
    response_text_with_limit,
    stream_with_safe_redirects,
    validate_safe_http_url,
)


def public_resolver(host: str, port: int) -> tuple[str, ...]:
    return ("93.184.216.34",)


def private_resolver(host: str, port: int) -> tuple[str, ...]:
    return ("10.0.0.5",)


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/admin",
        "http://localhost/admin",
        "http://169.254.169.254/latest/meta-data/",
        "http://[::1]/",
        "http://[::ffff:127.0.0.1]/",
        "ftp://example.com/file",
        "http://user@example.com/",
        "http://[broken",
    ],
)
def test_validate_safe_http_url_rejects_unsafe_urls(url):
    with pytest.raises(UnsafeHTTPUrlError):
        validate_safe_http_url(url, resolver=public_resolver)


def test_validate_safe_http_url_rejects_dns_to_private_address():
    with pytest.raises(UnsafeHTTPUrlError, match="blocked address"):
        validate_safe_http_url("https://attacker.example/post", resolver=private_resolver)


def test_validate_safe_http_url_allows_public_ipv6_literal_without_dns():
    validate_safe_http_url("https://[2001:4860:4860::8888]/", resolver=private_resolver)


def test_request_with_safe_redirects_rejects_redirect_to_private_address():
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(302, headers={"Location": "http://127.0.0.1/admin"})

    client = httpx.Client(transport=httpx.MockTransport(handler))

    with pytest.raises(WebmentionRedirectError):
        request_with_safe_redirects(client, "GET", "https://example.com/post", resolver=public_resolver)

    assert len(requests) == 1


def test_request_with_safe_redirects_allows_public_mocked_url():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="ok")

    client = httpx.Client(transport=httpx.MockTransport(handler))

    result = request_with_safe_redirects(client, "GET", "https://example.com/post", resolver=public_resolver)

    assert result.response.status_code == 200
    assert result.final_url == "https://example.com/post"


@pytest.mark.parametrize("options", [{}, {"max_bytes": 7}, {"total_timeout": 10}])
def test_locationless_redirect_preserves_terminal_body(options):
    def respond(request):
        return httpx.Response(302, stream=httpx.ByteStream(b"details"))

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        url = "https://example.com/post"
        result = request_with_safe_redirects(client, "GET", url, resolver=public_resolver, **options)

    assert result.final_url == url
    assert result.response.status_code == 302
    assert result.response.content == b"details"


def test_locationless_redirect_enforces_body_size_limit():
    def respond(request):
        return httpx.Response(302, stream=httpx.ByteStream(b"details"))

    with httpx.Client(transport=httpx.MockTransport(respond)) as client, pytest.raises(HTTPResponseTooLarge):
        request_with_safe_redirects(client, "GET", "https://example.com/post", resolver=public_resolver, max_bytes=6)


def test_request_with_safe_redirects_enforces_max_bytes():
    """Passing max_bytes routes through streaming and raises HTTPResponseTooLarge."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"x" * 1024)

    client = httpx.Client(transport=httpx.MockTransport(handler))

    with pytest.raises(HTTPResponseTooLarge):
        request_with_safe_redirects(
            client,
            "GET",
            "https://example.com/post",
            resolver=public_resolver,
            max_bytes=64,
        )


def test_request_with_safe_redirects_max_bytes_allows_small_responses():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"ok")

    client = httpx.Client(transport=httpx.MockTransport(handler))

    result = request_with_safe_redirects(
        client,
        "GET",
        "https://example.com/post",
        resolver=public_resolver,
        max_bytes=1024,
    )

    assert result.response.status_code == 200
    assert result.response.content == b"ok"


def test_response_text_with_limit_counts_decoded_bytes():
    response = httpx.Response(200, content=b"0123456789")

    with pytest.raises(HTTPResponseTooLarge):
        response_text_with_limit(response, max_bytes=4)


def test_request_with_webmention_redirects_enforces_max_bytes():
    """Webmention POST helper bounds decoded response bytes when max_bytes is set."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"x" * 4096)

    client = httpx.Client(transport=httpx.MockTransport(handler))

    with pytest.raises(HTTPResponseTooLarge):
        request_with_webmention_redirects(
            client,
            "POST",
            "https://example.com/webmention",
            data={"source": "https://src/", "target": "https://dst/"},
            max_bytes=64,
            resolver=public_resolver,
        )


def test_request_with_webmention_redirects_allows_small_response():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(202, content=b"ok")

    client = httpx.Client(transport=httpx.MockTransport(handler))

    result = request_with_webmention_redirects(
        client,
        "POST",
        "https://example.com/webmention",
        data={"source": "https://src/", "target": "https://dst/"},
        max_bytes=4096,
        resolver=public_resolver,
    )

    assert result.response.status_code == 202
    assert result.response.content == b"ok"


def test_stream_with_safe_redirects_aborts_while_reading_chunks():
    chunks_read = 0

    class CountingStream(httpx.SyncByteStream):
        def __iter__(self):
            nonlocal chunks_read
            for chunk in (b"1234", b"5678", b"90", b"never-read"):
                chunks_read += 1
                yield chunk

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, stream=CountingStream())

    client = httpx.Client(transport=httpx.MockTransport(handler))

    with pytest.raises(HTTPResponseTooLarge):
        stream_with_safe_redirects(
            client,
            "GET",
            "https://example.com/post",
            max_bytes=5,
            resolver=public_resolver,
        )

    assert chunks_read == 2


def test_stream_with_safe_redirects_rechecks_redirect_target():
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(302, headers={"Location": "http://127.0.0.1/admin"})

    client = httpx.Client(transport=httpx.MockTransport(handler))

    with pytest.raises(WebmentionRedirectError):
        stream_with_safe_redirects(
            client,
            "GET",
            "https://example.com/post",
            max_bytes=1024,
            resolver=public_resolver,
        )

    assert len(requests) == 1


def test_stream_with_safe_redirects_allows_public_redirect():
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/post":
            return httpx.Response(302, headers={"Location": "https://example.com/final"})
        return httpx.Response(200, text="ok")

    client = httpx.Client(transport=httpx.MockTransport(handler))

    result = stream_with_safe_redirects(
        client,
        "GET",
        "https://example.com/post",
        max_bytes=1024,
        resolver=public_resolver,
    )

    assert result.response.status_code == 200
    assert result.response.text == "ok"
    assert result.final_url == "https://example.com/final"
    # Pinning rewrites the connection URL host to the resolved IP literal but
    # preserves the original hostname in the Host header and TLS SNI.
    assert [request.url.host for request in requests] == ["93.184.216.34", "93.184.216.34"]
    assert [request.headers["host"] for request in requests] == ["example.com", "example.com"]
    assert [request.url.path for request in requests] == ["/post", "/final"]


def test_resolve_safe_http_url_returns_safe_address():
    host, port, ip = resolve_safe_http_url("https://example.com/", resolver=public_resolver)
    assert host == "example.com"
    assert port == 443
    assert ip == "93.184.216.34"


def test_resolve_safe_http_url_passes_through_ip_literal():
    host, port, ip = resolve_safe_http_url("https://93.184.216.34/", resolver=private_resolver)
    assert host == "93.184.216.34"
    assert port == 443
    assert ip == "93.184.216.34"


def test_resolve_safe_http_url_rejects_dns_to_private():
    with pytest.raises(UnsafeHTTPUrlError, match="blocked address"):
        resolve_safe_http_url("https://attacker.example/", resolver=private_resolver)


def test_resolve_safe_http_url_rejects_private_ip_literal():
    with pytest.raises(UnsafeHTTPUrlError, match="blocked address"):
        resolve_safe_http_url("https://10.0.0.5/", resolver=public_resolver)


def test_request_with_safe_redirects_pins_connection_to_resolved_ip():
    """Production callers connect to the resolved IP and preserve the original Host header."""
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, text="ok")

    client = httpx.Client(transport=httpx.MockTransport(handler))

    result = request_with_safe_redirects(
        client,
        "GET",
        "https://example.com/post",
        resolver=public_resolver,
    )

    assert result.response.status_code == 200
    assert result.final_url == "https://example.com/post"
    assert len(requests) == 1
    assert requests[0].url.host == "93.184.216.34"
    assert requests[0].headers["host"] == "example.com"
    assert requests[0].extensions.get("sni_hostname") == "example.com"


def test_request_with_safe_redirects_skips_pinning_for_ip_literal_url():
    """When the URL already targets an IP literal, no rewrite is needed."""
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, text="ok")

    client = httpx.Client(transport=httpx.MockTransport(handler))

    request_with_safe_redirects(
        client,
        "GET",
        "https://93.184.216.34/post",
        resolver=public_resolver,
    )

    assert requests[0].url.host == "93.184.216.34"
    # No SNI override required when the original URL already targets an IP literal.
    assert "sni_hostname" not in requests[0].extensions


def test_request_with_safe_redirects_pin_to_resolved_ip_can_be_disabled():
    """Tests and callers that need the legacy hostname-on-the-wire behavior can opt out."""
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, text="ok")

    client = httpx.Client(transport=httpx.MockTransport(handler))

    request_with_safe_redirects(
        client,
        "GET",
        "https://example.com/post",
        resolver=public_resolver,
        pin_to_resolved_ip=False,
    )

    assert requests[0].url.host == "example.com"
    assert "sni_hostname" not in requests[0].extensions


def test_request_with_safe_redirects_resists_dns_rebinding():
    """A private answer on the redirect hop is rejected before transport."""
    call_count = {"value": 0}

    def rebinding_resolver(host: str, port: int) -> tuple[str, ...]:
        call_count["value"] += 1
        if call_count["value"] == 2:
            return ("10.0.0.5",)
        return ("93.184.216.34",)

    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(302, headers={"Location": "https://example.com/two"})

    client = httpx.Client(transport=httpx.MockTransport(handler))

    with pytest.raises(WebmentionRedirectError):
        request_with_safe_redirects(
            client,
            "GET",
            "https://example.com/one",
            resolver=rebinding_resolver,
        )

    # Only the first hop's connection happened; the rebinding lookup on the
    # second hop blocked the second connection before it was attempted.
    assert len(requests) == 1
    assert requests[0].url.host == "93.184.216.34"
    assert call_count["value"] == 2


def test_request_with_safe_redirects_preserves_port_in_host_header():
    """Non-default ports must be preserved in the Host header (RFC 7230 §5.4)."""
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, text="ok")

    client = httpx.Client(transport=httpx.MockTransport(handler))

    request_with_safe_redirects(
        client,
        "GET",
        "https://example.com:8443/post",
        resolver=public_resolver,
    )

    assert requests[0].url.host == "93.184.216.34"
    assert requests[0].url.port == 8443
    assert requests[0].headers["host"] == "example.com:8443"
    # SNI and certificate verification target the bare hostname, no port.
    assert requests[0].extensions.get("sni_hostname") == "example.com"


def test_request_with_safe_redirects_omits_default_port_from_host_header():
    """Default ports for the scheme must NOT appear in the Host header."""
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, text="ok")

    client = httpx.Client(transport=httpx.MockTransport(handler))

    request_with_safe_redirects(
        client,
        "GET",
        "https://example.com:443/post",
        resolver=public_resolver,
    )

    assert requests[0].headers["host"] == "example.com"


def test_stream_with_safe_redirects_rejects_dns_to_private_address():
    """A host whose DNS resolves only to private addresses is rejected before the connection."""
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, text="ok")

    client = httpx.Client(transport=httpx.MockTransport(handler))

    with pytest.raises(UnsafeHTTPUrlError, match="blocked address"):
        stream_with_safe_redirects(
            client,
            "GET",
            "https://attacker.example/",
            max_bytes=1024,
            resolver=private_resolver,
        )

    assert requests == []


def test_stream_with_safe_redirects_rejects_private_ip_literal():
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, text="ok")

    client = httpx.Client(transport=httpx.MockTransport(handler))

    with pytest.raises(UnsafeHTTPUrlError, match="blocked address"):
        stream_with_safe_redirects(
            client,
            "GET",
            "http://10.0.0.5/admin",
            max_bytes=1024,
            resolver=public_resolver,
        )

    assert requests == []


def test_stream_with_safe_redirects_rejects_redirect_to_private_under_pinning():
    """Redirect targets are re-validated and reject DNS-to-private addresses on every hop."""
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(302, headers={"Location": "https://internal.attacker.example/"})

    client = httpx.Client(transport=httpx.MockTransport(handler))

    def split_resolver(host: str, port: int) -> tuple[str, ...]:
        if host == "example.com":
            return ("93.184.216.34",)
        return ("10.0.0.5",)

    with pytest.raises(WebmentionRedirectError):
        stream_with_safe_redirects(
            client,
            "GET",
            "https://example.com/post",
            max_bytes=1024,
            resolver=split_resolver,
        )

    assert len(requests) == 1
    assert requests[0].url.host == "93.184.216.34"
    assert requests[0].headers["host"] == "example.com"


def test_stream_with_safe_redirects_pins_https_sni_to_original_host():
    """HTTPS streamed requests forward the original hostname as TLS SNI."""
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, text="ok")

    client = httpx.Client(transport=httpx.MockTransport(handler))

    stream_with_safe_redirects(
        client,
        "GET",
        "https://example.com/post",
        max_bytes=1024,
        resolver=public_resolver,
    )

    assert requests[0].extensions.get("sni_hostname") == "example.com"
    assert requests[0].headers["host"] == "example.com"
    assert requests[0].url.host == "93.184.216.34"


def test_stream_with_safe_redirects_does_not_set_sni_for_http_scheme():
    """Plain HTTP requests do not need a TLS SNI override."""
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, text="ok")

    client = httpx.Client(transport=httpx.MockTransport(handler))

    stream_with_safe_redirects(
        client,
        "GET",
        "http://example.com/post",
        max_bytes=1024,
        resolver=public_resolver,
    )

    assert "sni_hostname" not in requests[0].extensions
    assert requests[0].url.host == "93.184.216.34"
    assert requests[0].headers["host"] == "example.com"


@pytest.mark.parametrize(
    "address",
    [
        "239.255.255.250",  # IPv4 multicast (SSDP)
        "224.0.0.1",  # IPv4 multicast all-hosts
        "0.0.0.0",  # IPv4 unspecified
        "255.255.255.255",  # IPv4 broadcast
        "169.254.169.254",  # link-local (cloud metadata)
        "100.64.0.1",  # CGNAT shared address space
        "100::1",  # IPv6 discard prefix
        "64:ff9b::7f00:1",  # NAT64 wkn -> 127.0.0.1
        "64:ff9b:1::a9fe:a9fe",  # NAT64 local-use -> 169.254.169.254
    ],
)
def test_blocked_ip_rejects_dangerous(address):
    assert _blocked_ip_address(address) is True, address


@pytest.mark.parametrize(
    "address",
    [
        "1.1.1.1",
        "8.8.8.8",
        "2606:4700:4700::1111",
    ],
)
def test_blocked_ip_allows_public(address):
    assert _blocked_ip_address(address) is False, address


def test_outbound_client_ignores_environment_redirects_and_cookies(settings):
    settings.INDIEWEB_USER_AGENT = "example-agent/1"

    with patch("indieweb.http_client.httpx.Client", wraps=httpx.Client) as constructor:
        client = new_outbound_client(timeout=7)

    with client:
        options = constructor.call_args.kwargs
        assert options["verify"] is True
        assert options["trust_env"] is False
        assert options["limits"] is SAFE_HTTP_DEFAULT_LIMITS
        assert client.trust_env is False
        assert client.follow_redirects is False
        assert client.timeout == httpx.Timeout(7)
        assert client.headers["User-Agent"] == "example-agent/1"
        response = httpx.Response(
            200, headers={"set-cookie": "a=b"}, request=httpx.Request("GET", "https://a.example/")
        )
        client.cookies.extract_cookies(response)
        assert not list(client.cookies.jar)


def test_outbound_client_keeps_the_httpx_default_timeout():
    with new_outbound_client() as client, httpx.Client(trust_env=False) as default:
        assert client.timeout == default.timeout


@pytest.mark.parametrize("module", ["processors", "senders", "websub"])
def test_outbound_modules_build_no_client_of_their_own(module):
    """The safety options of ``new_outbound_client`` must not be bypassed."""
    assert "httpx.Client(" not in Path(f"src/indieweb/{module}.py").read_text()


@pytest.mark.parametrize("max_bytes", [None, 100])
def test_strict_redirect_rejects_cross_origin(max_bytes):
    """When cross_origin_strip=True, a redirect to a different origin must raise."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "a.example":
            return httpx.Response(302, headers={"location": "https://b.example/cb"})
        return httpx.Response(200)

    transport = httpx.MockTransport(handler)
    with httpx.Client(transport=transport, trust_env=False) as client:
        with pytest.raises(WebmentionRedirectError):
            request_with_safe_redirects(
                client,
                "GET",
                "https://a.example/",
                resolver=lambda host, port: ["1.1.1.1"],
                pin_to_resolved_ip=False,
                cross_origin_strip=True,
                max_bytes=max_bytes,
            )


def test_disable_client_cookies_drops_set_cookie_responses():
    """Default protocol clients must not persist Set-Cookie across requests."""
    visits: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        visits.append(dict(request.headers))
        return httpx.Response(200, headers={"set-cookie": "session=should-not-stick; Path=/"})

    transport = httpx.MockTransport(handler)
    client = disable_client_cookies(httpx.Client(transport=transport, trust_env=False))
    with client:
        client.get("https://a.example/")
        client.get("https://a.example/again")

    # Neither request must carry a Cookie header — the harvested Set-Cookie
    # was dropped by ``disable_client_cookies``.
    for headers in visits:
        cookie_header = headers.get("cookie") or headers.get("Cookie")
        assert not cookie_header, f"unexpected cookie replayed: {cookie_header!r}"


@pytest.mark.parametrize("max_bytes", [None, 100])
@pytest.mark.parametrize("request_options", [{}, {"follow_redirects": True}])
def test_safe_redirect_allows_same_origin_when_strict(max_bytes, request_options):
    """Same-origin redirects should be permitted even when strict mode is on."""
    lookups = []

    def resolve(host, port):
        lookups.append((host, port))
        return ("93.184.216.34",)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/":
            return httpx.Response(302, headers={"location": "https://a.example/next"})
        return httpx.Response(200)

    transport = httpx.MockTransport(handler)
    with httpx.Client(transport=transport, trust_env=False, follow_redirects=True) as client:
        result = request_with_safe_redirects(
            client,
            "GET",
            "https://a.example/",
            resolver=resolve,
            pin_to_resolved_ip=False,
            cross_origin_strip=True,
            max_bytes=max_bytes,
            **request_options,
        )
        assert result.response.status_code == 200
        assert result.final_url == "https://a.example/next"
    assert lookups == [("a.example", 443)] * 2


class _Clock:
    """A monotonic clock that only advances when a fake transport says so."""

    def __init__(self, monkeypatch):
        from indieweb import http_client

        self.now = 0.0
        monkeypatch.setattr(http_client.time, "monotonic", lambda: self.now)


@pytest.mark.parametrize("redirect", [False, True])
def test_total_timeout_spans_redirects_and_dripping_body(monkeypatch, redirect):
    clock = _Clock(monkeypatch)
    requests = []

    class Drip(httpx.SyncByteStream):
        closed = False

        def __iter__(self):
            for _ in range(20):
                clock.now += 1
                yield b"x"

        def close(self):
            self.closed = True

    body = Drip()

    def handler(request):
        requests.append(request)
        clock.now += 1
        if redirect and len(requests) == 1:
            return httpx.Response(302, headers={"location": "/final"})
        return httpx.Response(200, stream=body)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(HTTPTotalTimeoutExceeded):
            stream_with_safe_redirects(
                client, "GET", "https://example.com/start", max_bytes=100, resolver=None, total_timeout=4, timeout=30
            )
    assert clock.now == 4
    assert body.closed
    assert len(requests) == (2 if redirect else 1)
    # The per-operation timeout of the caller is passed on unchanged.
    assert requests[-1].extensions["timeout"]["read"] == 30


def test_total_timeout_checks_raw_chunks_that_decode_to_nothing(monkeypatch):
    """A compressed body can drip input for which the decoder yields no output."""
    clock = _Clock(monkeypatch)

    class GzipDrip(httpx.SyncByteStream):
        def __iter__(self):
            for byte in gzip.compress(b"hello"):
                clock.now += 1
                yield bytes([byte])

    def handler(request):
        return httpx.Response(200, headers={"content-encoding": "gzip"}, stream=GzipDrip())

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(HTTPTotalTimeoutExceeded):
            stream_with_safe_redirects(
                client, "GET", "https://example.com/", max_bytes=None, resolver=None, total_timeout=4
            )
    assert clock.now == 4


def test_total_timeout_checks_the_read_that_finds_the_end_of_the_body(monkeypatch):
    clock = _Clock(monkeypatch)

    class SlowEnd(httpx.SyncByteStream):
        def __iter__(self):
            yield b"complete body"
            clock.now += 5

    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, stream=SlowEnd()))) as client:
        with pytest.raises(HTTPTotalTimeoutExceeded):
            stream_with_safe_redirects(
                client, "GET", "https://example.com/", max_bytes=100, resolver=None, total_timeout=4
            )


def test_total_timeout_used_up_by_a_redirect_does_not_start_another_hop(monkeypatch):
    clock = _Clock(monkeypatch)
    calls = []

    def handler(request):
        calls.append(request)
        clock.now += 4
        return httpx.Response(302, headers={"location": "/next"})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(HTTPTotalTimeoutExceeded):
            stream_with_safe_redirects(
                client, "GET", "https://example.com/", max_bytes=100, resolver=None, total_timeout=4
            )
    assert len(calls) == 1


def test_total_timeout_is_a_timeout_and_leaves_fast_responses_alone(monkeypatch):
    clock = _Clock(monkeypatch)

    def handler(request):
        clock.now += 1
        if request.url.path == "/start":
            return httpx.Response(302, headers={"location": "/final"})
        return httpx.Response(200, headers={"content-encoding": "gzip"}, content=gzip.compress(b"ok"))

    assert issubclass(HTTPTotalTimeoutExceeded, httpx.TimeoutException)
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = stream_with_safe_redirects(
            client, "GET", "https://example.com/start", max_bytes=None, resolver=None, total_timeout=4
        )
    assert result.response.content == b"ok"
    assert result.final_url == "https://example.com/final"


def test_without_total_timeout_a_slow_body_is_not_cut_off(monkeypatch):
    clock = _Clock(monkeypatch)

    class Drip(httpx.SyncByteStream):
        def __iter__(self):
            for _ in range(20):
                clock.now += 100
                yield b"x"

    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, stream=Drip()))) as client:
        result = stream_with_safe_redirects(client, "GET", "https://example.com/", max_bytes=100, resolver=None)
    assert result.response.content == b"x" * 20


def test_request_with_safe_redirects_enforces_total_timeout_without_byte_cap(monkeypatch):
    """A total timeout routes through streaming even when ``max_bytes`` is disabled."""
    clock = _Clock(monkeypatch)
    calls = []

    def handler(request):
        calls.append(request)
        clock.now += 3
        return httpx.Response(302, headers={"location": f"/hop-{len(calls)}"})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(HTTPTotalTimeoutExceeded):
            request_with_safe_redirects(
                client, "POST", "https://example.com/", max_bytes=None, resolver=None, total_timeout=5, data={"a": "b"}
            )
    assert len(calls) == 2


@pytest.mark.parametrize("encoding", ["gzip", "gzip, gzip", "gzip, identity", "unknown"])
def test_guarded_fetch_refuses_encoding_before_reading_or_decoding(encoding):
    """Even a single high-ratio chunk must never reach an HTTP decoder."""
    reads = []
    closes = []
    compressed = gzip.compress(b"x" * (1024 * 1024))
    if encoding == "gzip, gzip":
        compressed = gzip.compress(compressed)

    class EncodedBody(httpx.SyncByteStream):
        def __iter__(self):
            reads.append(True)
            yield compressed

        def close(self):
            closes.append(True)

    def handler(request):
        return httpx.Response(200, headers={"Content-Encoding": encoding}, stream=EncodedBody())

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(httpx.DecodingError, match="identity"):
            request_with_safe_redirects(client, "GET", "https://example.com/", max_bytes=16, resolver=None)
    assert reads == []
    assert closes == [True]


@pytest.mark.parametrize("encoding", [None, "identity", " IDENTITY "])
def test_guarded_fetch_requests_identity_on_each_hop_and_retains_byte_limit(encoding):
    requests = []

    def handler(request):
        requests.append(request)
        assert request.headers["Accept-Encoding"] == "identity"
        assert request.headers["X-Synthetic"] == "retained"
        if len(requests) == 1:
            return httpx.Response(302, headers={"Location": "/final"})
        headers = {"Content-Encoding": encoding} if encoding else {}
        return httpx.Response(200, headers=headers, stream=httpx.ByteStream(b"0123456789abcdef"))

    with httpx.Client(transport=httpx.MockTransport(handler), headers={"Accept-Encoding": "gzip"}) as client:
        result = request_with_safe_redirects(
            client,
            "GET",
            "https://example.com/",
            max_bytes=16,
            total_timeout=5,
            resolver=public_resolver,
            headers={"Accept-Encoding": "br", "X-Synthetic": "retained"},
        )
    assert result.response.content == b"0123456789abcdef"
    assert len(requests) == 2
    assert all(request.url.host == "93.184.216.34" for request in requests)
    assert all(request.headers["Host"] == "example.com" for request in requests)


@pytest.mark.parametrize("streaming", [False, True])
def test_pinned_tls_authority_overrides_supplied_sni_across_redirects(streaming):
    requests = []
    extensions = {"sni_hostname": "conflicting.example", "synthetic_extension": "preserved"}
    headers = {"hOsT": "conflicting.example"}

    def capture(request):
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(302, headers={"Location": "https://next.example:8443/final"})
        return httpx.Response(200, content=b"ok")

    helper = stream_with_safe_redirects if streaming else request_with_safe_redirects
    with httpx.Client(transport=httpx.MockTransport(capture)) as client:
        result = helper(
            client,
            "GET",
            "https://original.example/start",
            resolver=public_resolver,
            extensions=extensions,
            headers=headers,
            **({"max_bytes": 100} if streaming else {}),
        )
    assert result.response.status_code == 200
    assert [request.url.host for request in requests] == ["93.184.216.34"] * 2
    assert [request.headers["host"] for request in requests] == ["original.example", "next.example:8443"]
    assert [request.extensions["sni_hostname"] for request in requests] == ["original.example", "next.example"]
    assert all(request.extensions["synthetic_extension"] == "preserved" for request in requests)
    assert extensions["sni_hostname"] == "conflicting.example"
    assert headers == {"hOsT": "conflicting.example"}


@pytest.mark.parametrize("max_bytes", [None, 100])
def test_resolves_each_allowed_redirect_hop_once(max_bytes):
    lookups = []
    requests = []
    addresses = {"first.example": "93.184.216.34", "next.example": "1.1.1.1"}

    def resolve(host, port):
        lookups.append((host, port))
        return (addresses[host],)

    def respond(request):
        requests.append((request.headers["Host"], request.url.host))
        if request.url.path == "/start":
            return httpx.Response(302, headers={"Location": "https://next.example/final"})
        return httpx.Response(200, content=b"ok")

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        result = request_with_safe_redirects(
            client, "GET", "https://first.example/start", resolver=resolve, max_bytes=max_bytes
        )

    assert result.final_url == "https://next.example/final"
    assert result.response.content == b"ok"
    assert lookups == [("first.example", 443), ("next.example", 443)]
    assert requests == list(addresses.items())


def test_default_address_resolver_keeps_the_system_order(monkeypatch):
    """The system lists usable address families first; a set would shuffle them."""
    addresses = [f"2001:4860:4860::{i}" for i in range(1, 9)] + ["93.184.216.34"]
    monkeypatch.setattr(
        "indieweb.http_client.socket.getaddrinfo",
        lambda host, port, type: [(0, type, 0, "", (address, port)) for address in [*addresses, addresses[0]]],
    )

    assert list(default_address_resolver("example.com", 443)) == addresses


V6 = ("2001:4860:4860::8888", "2001:4860:4860::8844")
V4 = ("93.184.216.34", "93.184.216.35")


@pytest.mark.parametrize("max_bytes", [None, 100])
def test_third_attempt_returns_to_the_resolver_order(max_bytes):
    tried: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        tried.append(request.url.host)
        if len(tried) < 3:
            raise httpx.ConnectError("unreachable", request=request)
        return httpx.Response(200)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        request_with_safe_redirects(
            client, "GET", "https://example.com/", resolver=lambda host, port: V6 + V4, max_bytes=max_bytes
        )

    assert tried == [V6[0], V4[0], V6[1]]


@pytest.mark.parametrize("max_bytes", [None, 100])
@pytest.mark.parametrize("error", [httpx.ConnectError, httpx.ConnectTimeout])
@pytest.mark.parametrize("addresses", [V6 + V4, V4 + V6])
def test_unreachable_address_family_falls_back_to_the_other(max_bytes, error, addresses):
    tried: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        tried.append(request.url.host)
        if len(tried) == 1:
            raise error("unreachable", request=request)
        assert request.headers["host"] == "example.com"
        assert request.extensions["sni_hostname"] == "example.com"
        assert request.content == b"a=b"
        return httpx.Response(200, text="ok")

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = request_with_safe_redirects(
            client,
            "POST",
            "https://example.com/post",
            resolver=lambda host, port: addresses,
            max_bytes=max_bytes,
            data={"a": "b"},
        )

    assert result.response.text == "ok"
    assert result.final_url == "https://example.com/post"
    assert tried == [addresses[0], addresses[2]]


@pytest.mark.parametrize("max_bytes", [None, 100])
def test_connection_attempts_are_bounded_and_the_error_surfaces(max_bytes):
    tried: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        tried.append(request.url.host)
        raise httpx.ConnectError("unreachable", request=request)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client, pytest.raises(httpx.ConnectError):
        request_with_safe_redirects(
            client,
            "GET",
            "https://example.com/post",
            resolver=lambda host, port: [f"93.184.216.{i}" for i in range(1, 50)],
            max_bytes=max_bytes,
        )

    assert tried == ["93.184.216.1", "93.184.216.2", "93.184.216.3"]


@pytest.mark.parametrize("max_bytes", [None, 100])
def test_request_is_not_repeated_after_the_connection_was_made(max_bytes):
    tried: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        tried.append(request.url.host)
        raise httpx.ReadTimeout("no answer", request=request)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client, pytest.raises(httpx.ReadTimeout):
        request_with_safe_redirects(
            client, "POST", "https://example.com/", resolver=lambda host, port: V6 + V4, max_bytes=max_bytes
        )

    assert tried == [V6[0]]


def test_total_timeout_stops_further_connection_attempts(monkeypatch):
    clock = _Clock(monkeypatch)
    tried: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        tried.append(request.url.host)
        clock.now += 5
        raise httpx.ConnectTimeout("unreachable", request=request)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client, pytest.raises(HTTPTotalTimeoutExceeded):
        request_with_safe_redirects(
            client, "GET", "https://example.com/", resolver=lambda host, port: V6 + V4, total_timeout=4
        )

    assert tried == [V6[0]]


@pytest.mark.parametrize(
    ("content_type", "body", "expected"),
    [
        ("text/html", '<meta charset="iso-8859-1"><p>Schöne Grüße'.encode("latin-1"), "Schöne Grüße"),
        ("text/html", "<meta charset=windows-1252><p>„Schöne“ Grüße".encode("cp1252"), "„Schöne“ Grüße"),
        # Browsers read a declared ISO-8859-1 as Windows-1252.
        ("text/html", '<meta charset="ISO-8859-1"><p>„Schöne“ Grüße'.encode("cp1252"), "„Schöne“ Grüße"),
        (
            "text/html",
            '<meta http-equiv="Content-Type" content="text/html; charset=iso-8859-15"><p>5 €'.encode("iso-8859-15"),
            "5 €",
        ),
        ("text/html", "<meta charset=x-sjis><p>髙橋①".encode("cp932"), "髙橋①"),
        ("text/html", "<meta charset=x-mac-cyrillic><p>Привет".encode("mac-cyrillic"), "Привет"),
        ("text/html", "<meta charset=gb2312><p>朱镕基".encode("gbk"), "朱镕基"),
        ("text/html", '<meta charset="utf-8"><p>Grüße'.encode(), "Grüße"),
        ("text/html", "<p>Grüße".encode(), "Grüße"),
        # The header and a byte order mark win over the document's own claim.
        ("text/html; charset=utf-8", '<meta charset="iso-8859-1"><p>Grüße'.encode(), "Grüße"),
        ("text/html", '\ufeff<meta charset="iso-8859-1"><p>Grüße'.encode(), "Grüße"),
        # Unknown names and names that are no document encoding keep UTF-8.
        ("text/html", '<meta charset="no-such-charset"><p>Grüße'.encode(), "Grüße"),
        ("text/html", '<meta charset="utf-16"><p>Grüße'.encode(), "Grüße"),
        ("text/html", '<meta charset="base64"><p>Grüße'.encode(), "Grüße"),
        ("text/html", '<meta charset="punycode"><p>Grüße'.encode(), "Grüße"),
        ("text/html", '<meta charset="\x00"><p>Grüße'.encode(), "Grüße"),
        # Only the start of the document counts, and only for HTML.
        ("text/html", (" " * 1024 + '<meta charset="iso-8859-1"><p>Grüße').encode(), "Grüße"),
        ("text/plain", '<meta charset="iso-8859-1"><p>Grüße'.encode(), "Grüße"),
    ],
)
@pytest.mark.parametrize("max_bytes", [None, 4096])
def test_html_encoding_from_the_document_is_used_without_a_charset_header(content_type, body, expected, max_bytes):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"Content-Type": content_type}, content=body)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        response = stream_with_safe_redirects(
            client, "GET", "https://example.com/", max_bytes=max_bytes, resolver=None
        ).response

    assert response.text.endswith(expected)
    assert response_text_with_limit(response, max_bytes=max_bytes).endswith(expected)
