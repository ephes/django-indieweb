"""Shared HTTP helpers for IndieWeb protocol clients."""

from __future__ import annotations

import codecs
import ipaddress
import socket
import time
from collections.abc import Callable, Iterable, Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx
from bs4.dammit import EncodingDetector
from django.conf import settings

WEBMENTION_ALLOWED_REDIRECT_SCHEMES = ("http", "https")
WEBMENTION_MAX_REDIRECTS = 5
WEBMENTION_REDIRECT_STATUS_CODES = {301, 302, 303, 307, 308}
SAFE_HTTP_ALLOWED_SCHEMES = ("http", "https")
SAFE_HTTP_DEFAULT_TIMEOUT = httpx.Timeout(connect=3.0, read=5.0, write=5.0, pool=2.0)
# Owned clients use HTTP/1.1. Disable keep-alive so origins sharing a pinned
# IP cannot reuse a connection authenticated for a different hostname.
SAFE_HTTP_DEFAULT_LIMITS = httpx.Limits(max_connections=10, max_keepalive_connections=0)
# Addresses tried per request while connecting fails; each may use up the connect timeout.
SAFE_HTTP_MAX_CONNECT_ADDRESSES = 3
# A document can only choose among real character sets. Python also decodes names
# such as ``punycode`` or ``unicode_escape``, which no web page may switch on.
HTML_DECLARED_ENCODING_PREFIXES = (
    "big5",
    "cp",
    "euc_",
    "gb",
    "iso2022_jp",
    "iso8859-",
    "koi8-",
    "mac-",
    "shift_jis",
)
# Browsers read these as the larger character set that real pages use.
HTML_ENCODING_SUPERSETS = {
    "ascii": "cp1252",
    "iso8859-1": "cp1252",
    "iso8859-9": "cp1254",
    "iso8859-11": "cp874",
    "tis-620": "cp874",
    "gb2312": "gb18030",
    "gbk": "gb18030",
    "shift_jis": "cp932",
    "euc_kr": "cp949",
}
DEFAULT_OUTBOUND_USER_AGENT = "django-indieweb/1.0"


class HTTPTotalTimeoutExceeded(httpx.TimeoutException):
    """The total time budget of one redirect chain was used up."""


def _check_deadline(deadline: float | None) -> None:
    if deadline is not None and time.monotonic() >= deadline:
        raise HTTPTotalTimeoutExceeded("HTTP total deadline exceeded")


class _DeadlineStream(httpx.SyncByteStream):
    """Check the deadline per raw chunk: a decoder can consume input without yielding output."""

    def __init__(self, stream: httpx.SyncByteStream, deadline: float) -> None:
        self._stream = stream
        self._deadline = deadline

    def __iter__(self) -> Iterator[bytes]:
        for chunk in self._stream:
            _check_deadline(self._deadline)
            yield chunk
        # The read that finds the end of the body can block as well.
        _check_deadline(self._deadline)

    def close(self) -> None:
        self._stream.close()


def outbound_user_agent() -> str:
    """Return the operator-configurable User-Agent for outbound HTTP."""
    configured = getattr(settings, "INDIEWEB_USER_AGENT", None)
    if isinstance(configured, str) and configured.strip():
        return configured
    return DEFAULT_OUTBOUND_USER_AGENT


def disable_client_cookies(client: httpx.Client) -> httpx.Client:
    """Disable cookie persistence on an ``httpx.Client`` and return it.

    ``httpx.Client(cookies=None)`` still constructs a real cookie jar that
    harvests ``Set-Cookie`` from every response and replays the cookies on
    later requests through the same client. ``httpx.Client`` also re-wraps
    any ``Cookies`` subclass passed in via the constructor in a vanilla
    ``Cookies`` instance, so a subclass override of ``extract_cookies`` is
    silently dropped. This helper instead binds a no-op ``extract_cookies``
    onto the live ``client.cookies`` instance after construction so
    inbound ``Set-Cookie`` headers are dropped on the floor.

    The IndieWeb protocol clients are never authenticated against an
    inbound site, so any state collected in the cookie jar is at best
    wasted memory and at worst a cross-request fingerprinting hazard.
    """
    import types

    def _drop(self: httpx.Cookies, response: httpx.Response) -> None:
        return None

    client.cookies.extract_cookies = types.MethodType(_drop, client.cookies)  # type: ignore[method-assign]
    return client


AddressResolver = Callable[[str, int], Iterable[str]]


def new_outbound_client(*, timeout: httpx.Timeout | float = 5.0) -> httpx.Client:
    """Return the client for one outbound operation; the caller closes it.

    It verifies TLS, ignores proxy settings of the environment, keeps no
    cookies and follows no redirects by itself. ``timeout`` is only the
    fallback for requests that do not name their own; 5 seconds is the default
    of httpx.
    """
    return disable_client_cookies(
        httpx.Client(
            timeout=timeout,
            follow_redirects=False,
            verify=True,
            trust_env=False,
            limits=SAFE_HTTP_DEFAULT_LIMITS,
            headers={"User-Agent": outbound_user_agent()},
        )
    )


class WebmentionRedirectError(Exception):
    """Raised when a Webmention HTTP redirect cannot be followed safely."""


class UnsafeHTTPUrlError(ValueError):
    """Raised when an outbound protocol URL is not safe to request."""


class HTTPResponseTooLarge(ValueError):
    """Raised when a fetched response exceeds the configured decoded byte limit."""


@dataclass(frozen=True)
class RedirectedResponse:
    """HTTP response plus the URL reached after following redirects."""

    response: httpx.Response
    final_url: str


def default_address_resolver(host: str, port: int) -> Iterable[str]:
    """Resolve ``host`` for outbound safety checks, in the system's order of preference."""
    results = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return list(dict.fromkeys(str(result[4][0]) for result in results))


def _canonical_host(host: str) -> str:
    stripped = host.strip("[]").rstrip(".").lower()
    if not stripped:
        raise UnsafeHTTPUrlError("URL host is empty after canonicalization")
    # Reject empty labels like ``foo..bar`` or leading/trailing dots before
    # IDNA encoding. Some runtimes accept these silently; we never want a
    # connection attempt against a malformed host.
    if any(label == "" for label in stripped.split(".")):
        raise UnsafeHTTPUrlError("URL host contains empty labels")
    try:
        return str(ipaddress.ip_address(stripped))
    except ValueError:
        pass
    try:
        return stripped.encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise UnsafeHTTPUrlError("URL host is not valid IDNA") from exc


NAT64_WELL_KNOWN_PREFIX = ipaddress.IPv6Network("64:ff9b::/96")
NAT64_LOCAL_USE_PREFIX = ipaddress.IPv6Network("64:ff9b:1::/48")


def _blocked_ip_address(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address)
    except ValueError as exc:
        raise UnsafeHTTPUrlError(f"resolved address is not a valid IP address: {address}") from exc
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if isinstance(ip, ipaddress.IPv6Address):
        if ip in NAT64_WELL_KNOWN_PREFIX or ip in NAT64_LOCAL_USE_PREFIX:
            embedded_v4 = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
            return _blocked_ip_address(str(embedded_v4))
        # Block deprecated IPv6 site-local ``fec0::/10`` explicitly even
        # though ``not ip.is_global`` should already cover it. Defense in
        # depth against runtime classification drift.
        if getattr(ip, "is_site_local", False):
            return True
    if not ip.is_global:
        return True
    if ip.is_multicast or ip.is_reserved or ip.is_unspecified or ip.is_loopback or ip.is_link_local or ip.is_private:
        return True
    return False


def _validate_parsed_http_url(url: str) -> tuple[str, int]:
    try:
        parsed = urlparse(url)
        port = parsed.port
    except ValueError as exc:
        raise UnsafeHTTPUrlError("URL is malformed") from exc

    if parsed.scheme.lower() not in SAFE_HTTP_ALLOWED_SCHEMES or not parsed.netloc:
        raise UnsafeHTTPUrlError("URL must be absolute HTTP(S)")
    if "@" in parsed.netloc:
        raise UnsafeHTTPUrlError("URL userinfo is not supported")
    if not parsed.hostname:
        raise UnsafeHTTPUrlError("URL host is required")

    host = _canonical_host(parsed.hostname)
    if host == "localhost" or host.endswith(".localhost"):
        raise UnsafeHTTPUrlError("localhost URLs are not allowed")

    port = port if port is not None else (443 if parsed.scheme.lower() == "https" else 80)
    return host, port


def validate_safe_http_url(url: str, *, resolver: AddressResolver | None = default_address_resolver) -> None:
    """Validate that ``url`` is an absolute HTTP(S) URL safe for outbound protocol use.

    When ``resolver`` is provided, hostnames are resolved and every returned IP
    address must be globally routable. Passing ``resolver=None`` keeps the same
    syntactic and IP-literal checks but skips DNS, which is useful for callers
    using a fully mocked ``httpx`` transport in tests.
    """
    host, port = _validate_parsed_http_url(url)

    try:
        ipaddress.ip_address(host)
    except ValueError:
        if resolver is None:
            return
        try:
            addresses = tuple(resolver(host, port))
        except OSError as exc:
            raise UnsafeHTTPUrlError(f"URL host could not be resolved: {host}") from exc
        if not addresses:
            raise UnsafeHTTPUrlError(f"URL host did not resolve: {host}") from None
        for address in addresses:
            if _blocked_ip_address(address):
                raise UnsafeHTTPUrlError(f"URL resolves to a blocked address: {address}") from None
        return

    if _blocked_ip_address(host):
        raise UnsafeHTTPUrlError(f"URL host is a blocked address: {host}")


def is_safe_http_url(url: str, *, resolver: AddressResolver | None = None) -> bool:
    """Return whether ``url`` passes the shared outbound safety checks.

    By default this performs syntactic and IP-literal checks only; pass
    ``resolver=default_address_resolver`` for DNS-based blocking.
    """
    try:
        validate_safe_http_url(url, resolver=resolver)
    except UnsafeHTTPUrlError:
        return False
    return True


def resolve_safe_http_url(url: str, *, resolver: AddressResolver) -> tuple[str, int, str]:
    """Validate ``url`` and resolve its host to one safe IP literal.

    Returns ``(host, port, ip)`` where ``host`` is the canonical original
    hostname (or the IP literal when the URL already targets one), ``port`` is
    the effective destination port, and ``ip`` is a globally-routable address
    selected from the resolver's response. Every address returned by the
    resolver must pass :func:`_blocked_ip_address`; if any one fails, the call
    raises :class:`UnsafeHTTPUrlError`. This is the building block for binding
    the SSRF policy to the actual socket connection (DNS rebinding / TOCTOU
    protection): callers that resolve once with this helper and then connect to
    the returned IP cannot be tricked by a second DNS lookup that returns a
    different (blocked) address.
    """
    host, port, addresses = _resolve_safe_addresses(url, resolver=resolver)
    return host, port, addresses[0]


def _resolve_safe_addresses(url: str, *, resolver: AddressResolver) -> tuple[str, int, tuple[str, ...]]:
    """Return ``(host, port, addresses)`` for ``url`` after checking every address.

    The addresses keep the resolver's order; a URL with an IP literal yields
    just that literal. See :func:`resolve_safe_http_url`.
    """
    host, port = _validate_parsed_http_url(url)
    host_is_ip_literal = True
    try:
        ipaddress.ip_address(host)
    except ValueError:
        host_is_ip_literal = False
    if host_is_ip_literal:
        if _blocked_ip_address(host):
            raise UnsafeHTTPUrlError(f"URL host is a blocked address: {host}")
        return host, port, (host,)
    try:
        addresses = tuple(resolver(host, port))
    except OSError as exc:
        raise UnsafeHTTPUrlError(f"URL host could not be resolved: {host}") from exc
    if not addresses:
        raise UnsafeHTTPUrlError(f"URL host did not resolve: {host}") from None
    for address in addresses:
        if _blocked_ip_address(address):
            raise UnsafeHTTPUrlError(f"URL resolves to a blocked address: {address}") from None
    return host, port, addresses


def _origin_for_url(url: str) -> tuple[str, str, int]:
    """Return ``(scheme, host, port)`` for ``url`` for cross-origin comparison.

    Hostnames are lowercased and the port falls back to the scheme default
    (443 for ``https``, 80 for ``http``) so a redirect that omits the port and
    one that includes the default port are treated as the same origin.
    """
    parsed = urlparse(url)
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower()
    port = parsed.port if parsed.port is not None else (443 if scheme == "https" else 80)
    return scheme, host, port


def _ip_url_replacement(url: str, ip: str) -> str:
    """Return ``url`` with its host replaced by ``ip`` (bracketed when IPv6)."""
    parsed = urlparse(url)
    port_suffix = f":{parsed.port}" if parsed.port is not None else ""
    new_netloc = f"[{ip}]{port_suffix}" if ":" in ip else f"{ip}{port_suffix}"
    return parsed._replace(netloc=new_netloc).geturl()


def _host_header_value(original_host: str, scheme: str, port: int) -> str:
    """Return the RFC 7230 §5.4 authority form for the ``Host`` header.

    Includes the port when it is not the scheme default (RFC-strict servers
    and virtual hosts on non-standard ports rely on this), brackets bare IPv6
    literals, and otherwise returns the bare hostname.
    """
    default_port = 443 if scheme == "https" else 80
    bracketed_host = original_host
    try:
        ip_obj = ipaddress.ip_address(original_host)
    except ValueError:
        ip_obj = None
    if isinstance(ip_obj, ipaddress.IPv6Address):
        bracketed_host = f"[{original_host}]"
    if port == default_port:
        return bracketed_host
    return f"{bracketed_host}:{port}"


def _build_pinned_request_kwargs(
    *, original_host: str, scheme: str, port: int, request_kwargs: dict[str, Any]
) -> dict[str, Any]:
    """Return a copy of ``request_kwargs`` with the original Host header and TLS SNI preserved.

    The connection is made to a URL whose host has been replaced by a checked
    IP literal; for HTTP correctness the original hostname is restored as the
    ``Host`` header (including the port when it is not the scheme default,
    per RFC 7230 §5.4), and for HTTPS the same hostname (without port) is
    forwarded as the TLS SNI / certificate-verification hostname through
    ``extensions["sni_hostname"]``.
    """
    new_kwargs = dict(request_kwargs)
    headers = dict(new_kwargs.get("headers") or {})
    for key in [k for k in headers if k.lower() == "host"]:
        del headers[key]
    headers["Host"] = _host_header_value(original_host, scheme, port)
    new_kwargs["headers"] = headers
    if scheme == "https":
        extensions = dict(new_kwargs.get("extensions") or {})
        extensions["sni_hostname"] = original_host
        new_kwargs["extensions"] = extensions
    return new_kwargs


def request_with_webmention_redirects(
    client: httpx.Client,
    method: str,
    url: str,
    *,
    max_bytes: int | None = None,
    **request_kwargs: Any,
) -> RedirectedResponse:
    """Run a safe HTTP request with explicit bounded Webmention redirect handling.

    Redirects are followed only to absolute ``http`` and ``https`` URLs after
    resolving relative ``Location`` values against the URL that produced the
    redirect. The original method and request body are preserved across all
    followed redirects, including Webmention endpoint ``POST`` delivery. Each
    request URL and redirect target is screened with the shared SSRF checks.

    Webmention sender compatibility permits cross-origin redirects with
    method/body preservation by default. Callers that opt into
    ``INDIEWEB_WEBMENTION_STRICT_REDIRECTS`` pass ``cross_origin_strip=True``
    through ``request_kwargs`` to refuse them (see
    :func:`request_with_safe_redirects`).

    When ``max_bytes`` is provided the response is streamed and decoded bytes are
    bounded so a hostile Webmention endpoint cannot force the sender to buffer
    an unbounded reply; oversized responses surface as
    :class:`HTTPResponseTooLarge`.
    """
    return request_with_safe_redirects(client, method, url, max_bytes=max_bytes, **request_kwargs)


def request_with_safe_redirects(
    client: httpx.Client,
    method: str,
    url: str,
    *,
    resolver: AddressResolver | None = default_address_resolver,
    max_bytes: int | None = None,
    total_timeout: float | None = None,
    pin_to_resolved_ip: bool = True,
    cross_origin_strip: bool = False,
    **request_kwargs: Any,
) -> RedirectedResponse:
    """Run an HTTP request after SSRF checks, re-checking every redirect.

    The helper handles redirects itself, overriding HTTPX's ``follow_redirects``
    setting for every request.

    When ``max_bytes`` is provided, the request is routed through streaming so the
    body is bounded before it is fully buffered. Guarded requests advertise
    identity encoding and refuse any other Content-Encoding before decoding.
    This avoids unbounded decompressor output allocation, including stacked
    encodings. Servers that ignore identity negotiation are incompatible with
    guarded fetches and raise httpx.DecodingError.

    When ``pin_to_resolved_ip`` is True (default) and a ``resolver`` is
    configured, the URL host is resolved once and the request is connected to
    the resolved IP address while the original hostname is preserved as the
    ``Host`` header and the TLS SNI / certificate-verification hostname.
    This binds the SSRF safety decision to the actual socket connection so a
    DNS rebinding host cannot resolve to a public address during validation
    and to a private address during the connect. While no connection can be
    established, up to ``SAFE_HTTP_MAX_CONNECT_ADDRESSES`` addresses of that
    one checked lookup are tried. A request is never repeated once a
    connection exists.

    When ``cross_origin_strip`` is True, a redirect whose target origin
    (scheme/host/port) differs from the URL that produced the redirect raises
    :class:`WebmentionRedirectError` before any network call to the new origin
    is made. Use this for secret-bearing callers (WebSub subscribe and
    publish) where method/body/header replay across origins is unsafe; the
    Webmention sender path keeps the default permissive behavior unless
    ``INDIEWEB_WEBMENTION_STRICT_REDIRECTS`` is enabled.

    When ``total_timeout`` is provided, the request is also routed through
    streaming so the budget covers the whole redirect chain and the body
    reads; see :func:`stream_with_safe_redirects` for its limits.
    """
    if max_bytes is not None or total_timeout is not None:
        return stream_with_safe_redirects(
            client,
            method,
            url,
            max_bytes=max_bytes,
            total_timeout=total_timeout,
            resolver=resolver,
            pin_to_resolved_ip=pin_to_resolved_ip,
            cross_origin_strip=cross_origin_strip,
            **request_kwargs,
        )

    current_url = url
    request_method = getattr(client, method.lower())

    for redirects_followed in range(WEBMENTION_MAX_REDIRECTS + 1):
        try:
            attempts = _prepare_pinned_requests(
                current_url,
                resolver=resolver,
                pin_to_resolved_ip=pin_to_resolved_ip,
                request_kwargs=request_kwargs,
            )
        except UnsafeHTTPUrlError as exc:
            if redirects_followed == 0:
                raise
            raise WebmentionRedirectError(f"unsupported Webmention redirect target: {current_url}") from exc
        response = _first_connected(attempts, request_method)
        if response.status_code not in WEBMENTION_REDIRECT_STATUS_CODES:
            return RedirectedResponse(response=response, final_url=current_url)

        location = response.headers.get("location") or response.headers.get("Location")
        if not location:
            return RedirectedResponse(response=response, final_url=current_url)

        if redirects_followed >= WEBMENTION_MAX_REDIRECTS:
            raise WebmentionRedirectError(f"exceeded {WEBMENTION_MAX_REDIRECTS} Webmention redirects")

        next_url = urljoin(current_url, location)
        if cross_origin_strip and _origin_for_url(current_url) != _origin_for_url(next_url):
            raise WebmentionRedirectError(
                f"cross-origin redirect not permitted for strict caller: {current_url} -> {next_url}"
            )
        current_url = next_url

    raise WebmentionRedirectError(f"exceeded {WEBMENTION_MAX_REDIRECTS} Webmention redirects")


def _first_connected(
    attempts: list[tuple[str, dict[str, Any]]],
    send: Callable[..., httpx.Response],
    *,
    deadline: float | None = None,
) -> httpx.Response:
    """Send the first attempt that gets a connection; the last connection error propagates.

    ``ConnectError`` and ``ConnectTimeout`` mean that no request was sent yet,
    so trying the next address cannot deliver anything twice.
    """
    *earlier, last = attempts
    for connect_url, connect_kwargs in earlier:
        try:
            return send(connect_url, **connect_kwargs)
        except (httpx.ConnectError, httpx.ConnectTimeout):
            _check_deadline(deadline)
    connect_url, connect_kwargs = last
    return send(connect_url, **connect_kwargs)


@contextmanager
def _stream_first_connected(
    client: httpx.Client, method: str, attempts: list[tuple[str, dict[str, Any]]], *, deadline: float | None
) -> Iterator[httpx.Response]:
    """Stream the response of the first attempt that gets a connection."""
    with ExitStack() as stack:

        def open_stream(url: str, **kwargs: Any) -> httpx.Response:
            return stack.enter_context(client.stream(method, url, **kwargs))

        yield _first_connected(attempts, open_stream, deadline=deadline)


def _prepare_pinned_requests(
    url: str,
    *,
    resolver: AddressResolver | None,
    pin_to_resolved_ip: bool,
    request_kwargs: dict[str, Any],
) -> list[tuple[str, dict[str, Any]]]:
    """Validate ``url`` and return the URL and kwargs of each connection attempt, in order.

    Every dispatch disables HTTPX redirect following. When
    ``pin_to_resolved_ip`` is False, only validate the URL (with resolver if
    given) and return one attempt. When True and a resolver is configured, the
    host is resolved once and every returned address is checked. Each attempt
    then replaces the URL host with one of these IP literals, sets the ``Host``
    header to the original hostname, and for HTTPS adds
    ``extensions["sni_hostname"]`` so TLS SNI / certificate verification still
    target the original hostname.
    """
    request_kwargs = {**request_kwargs, "follow_redirects": False}
    if not pin_to_resolved_ip or resolver is None:
        validate_safe_http_url(url, resolver=resolver)
        return [(url, request_kwargs)]

    host, port, (preferred, *others) = _resolve_safe_addresses(url, resolver=resolver)
    if preferred == host:
        return [(url, request_kwargs)]

    # After the resolver's first choice comes the other address family: usually
    # a whole family is unreachable, not a single address.
    alternate = [ip for ip in others if (":" in ip) != (":" in preferred)][:1]
    others = [ip for ip in others if ip not in alternate]
    addresses = [preferred, *alternate, *others][:SAFE_HTTP_MAX_CONNECT_ADDRESSES]
    parsed_scheme = urlparse(url).scheme.lower()
    pinned_kwargs = _build_pinned_request_kwargs(
        original_host=host, scheme=parsed_scheme, port=port, request_kwargs=request_kwargs
    )
    return [(_ip_url_replacement(url, ip), pinned_kwargs) for ip in addresses]


def _decoded_response_content_with_limit(
    response: httpx.Response, *, max_bytes: int | None, deadline: float | None = None
) -> bytes:
    """Bound body reads, refusing compression before any decoder can allocate output."""
    if max_bytes is not None and response.headers.get("content-encoding", "identity").strip().lower() != "identity":
        raise httpx.DecodingError("guarded responses require identity Content-Encoding")
    if deadline is not None:
        if not isinstance(response.stream, httpx.SyncByteStream):
            raise TypeError("a total timeout needs a synchronous response stream")
        response.stream = _DeadlineStream(response.stream, deadline)
    chunks: list[bytes] = []
    total = 0
    for chunk in response.iter_bytes():
        total += len(chunk)
        if max_bytes is not None and total > max_bytes:
            raise HTTPResponseTooLarge(f"response exceeded {max_bytes} decoded bytes")
        chunks.append(chunk)
    return b"".join(chunks)


def _html_declared_encoding(content: bytes) -> str | None:
    """Return the usable legacy encoding an HTML document names in its first 1024 bytes."""
    if content.startswith(codecs.BOM_UTF8):
        return None
    label = EncodingDetector.find_declared_encoding(content[:1024], is_html=True)
    try:
        # Old names such as ``x-sjis`` are valid on the web, but unknown to Python.
        encoding = codecs.lookup((label or "").removeprefix("x-")).name
    except (LookupError, ValueError):
        return None
    encoding = HTML_ENCODING_SUPERSETS.get(encoding, encoding)
    return encoding if encoding.startswith(HTML_DECLARED_ENCODING_PREFIXES) else None


def _copy_response_with_content(response: httpx.Response, content: bytes) -> httpx.Response:
    """Return a standalone response with already-decoded ``content``."""
    headers = httpx.Headers(response.headers)
    for header_name in ("content-encoding", "content-length"):
        if header_name in headers:
            del headers[header_name]
    copied = httpx.Response(
        response.status_code,
        headers=headers,
        content=content,
        request=response.request,
        extensions=response.extensions,
    )
    encoding = response.encoding
    if response.charset_encoding is None and response.headers.get("content-type", "").lower().startswith("text/html"):
        encoding = _html_declared_encoding(content) or encoding
    if encoding is not None:
        copied.encoding = encoding
    return copied


def stream_with_safe_redirects(
    client: httpx.Client,
    method: str,
    url: str,
    *,
    max_bytes: int | None,
    total_timeout: float | None = None,
    resolver: AddressResolver | None = default_address_resolver,
    pin_to_resolved_ip: bool = True,
    cross_origin_strip: bool = False,
    **request_kwargs: Any,
) -> RedirectedResponse:
    """Stream an HTTP response after SSRF checks, re-checking every redirect.

    The original method and request body are intentionally preserved across all
    redirect statuses, including 301/302/303 for Webmention endpoint delivery
    compatibility. This differs from browser-style POST redirect rewriting.

    See :func:`request_with_safe_redirects` for the ``pin_to_resolved_ip`` and
    ``cross_origin_strip`` semantics. The same logic applies for streamed
    requests.

    ``total_timeout`` is a budget in seconds for the whole redirect chain. It
    is only checked when the HTTP client hands something over: before each
    hop, when a hop's response headers have arrived, after every raw body
    chunk and at the end of the body. It never interrupts the client, which
    may do any number of socket reads, each inside the per-operation
    ``timeout``, before it hands over headers, the next chunk (chunk framing)
    or the end of the body (trailers). Such a wait is noticed only afterwards.
    :class:`HTTPTotalTimeoutExceeded` is raised when the budget is used up.
    """
    if max_bytes is not None:
        headers = httpx.Headers(request_kwargs.get("headers"))
        headers["Accept-Encoding"] = "identity"
        request_kwargs = {**request_kwargs, "headers": headers}
    deadline = time.monotonic() + total_timeout if total_timeout is not None else None
    current_url = url

    for redirects_followed in range(WEBMENTION_MAX_REDIRECTS + 1):
        _check_deadline(deadline)
        try:
            attempts = _prepare_pinned_requests(
                current_url,
                resolver=resolver,
                pin_to_resolved_ip=pin_to_resolved_ip,
                request_kwargs=request_kwargs,
            )
        except UnsafeHTTPUrlError as exc:
            if redirects_followed == 0:
                raise
            raise WebmentionRedirectError(f"unsupported Webmention redirect target: {current_url}") from exc
        with _stream_first_connected(client, method, attempts, deadline=deadline) as response:
            _check_deadline(deadline)
            location = response.headers.get("location") or response.headers.get("Location")
            if response.status_code not in WEBMENTION_REDIRECT_STATUS_CODES or not location:
                content = _decoded_response_content_with_limit(response, max_bytes=max_bytes, deadline=deadline)
                return RedirectedResponse(
                    response=_copy_response_with_content(response, content),
                    final_url=current_url,
                )

        if redirects_followed >= WEBMENTION_MAX_REDIRECTS:
            raise WebmentionRedirectError(f"exceeded {WEBMENTION_MAX_REDIRECTS} Webmention redirects")

        next_url = urljoin(current_url, location)
        if cross_origin_strip and _origin_for_url(current_url) != _origin_for_url(next_url):
            raise WebmentionRedirectError(
                f"cross-origin redirect not permitted for strict caller: {current_url} -> {next_url}"
            )
        current_url = next_url

    raise WebmentionRedirectError(f"exceeded {WEBMENTION_MAX_REDIRECTS} Webmention redirects")


def response_text_with_limit(response: httpx.Response, *, max_bytes: int | None) -> str:
    """Return decoded response text, aborting if decoded bytes exceed ``max_bytes``."""
    if max_bytes is None:
        return response.text

    if isinstance(response, httpx.Response):
        content = _decoded_response_content_with_limit(response, max_bytes=max_bytes)
        encoding = response.encoding or "utf-8"
        return content.decode(encoding, errors="replace")

    text = response.text
    if len(text.encode("utf-8")) > max_bytes:
        raise HTTPResponseTooLarge(f"response exceeded {max_bytes} decoded bytes")
    return text
