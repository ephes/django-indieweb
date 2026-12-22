"""Webmention sender implementation."""

import logging
import re
import time
from collections.abc import Sequence
from contextlib import suppress
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup, Tag
from django.conf import settings
from django.db import router
from django.utils import timezone

from . import outbound_history
from .http_client import (
    SAFE_HTTP_DEFAULT_TIMEOUT,
    AddressResolver,
    HTTPResponseTooLarge,
    HTTPTotalTimeoutExceeded,
    RedirectedResponse,
    UnsafeHTTPUrlError,
    WebmentionRedirectError,
    default_address_resolver,
    is_safe_http_url,
    new_outbound_client,
    request_with_webmention_redirects,
    stream_with_safe_redirects,
    validate_safe_http_url,
)
from .log_redaction import redact_url
from .models import WebmentionOutboundTarget
from .number_settings import optional_positive_int_setting, positive_int_setting, positive_seconds_setting
from .outbound_history import (  # noqa: F401 - published names stay importable from this module
    DEFAULT_SALMENTION_MAX_CONSECUTIVE_FAILURES,
    DEFAULT_SALMENTION_RESEND_COOLDOWN_SECONDS,
    DEFAULT_SALMENTION_SUCCESS_CUTOFF_SECONDS,
    OUTBOUND_FAILURE_ATTEMPTS_LIMIT,
)

logger = logging.getLogger(__name__)

_NO_ENDPOINT_ERROR = "No endpoint found"

DEFAULT_WEBMENTION_SENDER_FETCH_MAX_BYTES = 1024 * 1024
DEFAULT_WEBMENTION_SENDER_HEAD_MAX_BYTES = 64 * 1024
DEFAULT_WEBMENTION_SENDER_RESPONSE_MAX_BYTES = 1024 * 1024
DEFAULT_WEBMENTION_MAX_TARGETS_PER_SOURCE = 50
DEFAULT_WEBMENTION_MAX_TARGETS_PER_HOST = 5
DEFAULT_WEBMENTION_SEND_TOTAL_TIMEOUT_SECONDS = 30.0
DEFAULT_WEBMENTION_SOURCE_TOTAL_TIMEOUT_SECONDS = 120
DEFAULT_SALMENTION_HISTORY_SCAN_LIMIT = 1000
# Per-operation timeouts for endpoint discovery and delivery. Each one only
# bounds a single connect, read, write or pool wait; the total budget from
# ``INDIEWEB_WEBMENTION_SEND_TOTAL_TIMEOUT_SECONDS`` bounds a whole call.
WEBMENTION_DISCOVERY_TIMEOUT = SAFE_HTTP_DEFAULT_TIMEOUT
WEBMENTION_DELIVERY_TIMEOUT = httpx.Timeout(connect=3.0, read=15.0, write=5.0, pool=2.0)


def _webmention_send_total_timeout() -> float:
    """Return the time budget in seconds for one outbound discovery, delivery or source fetch."""
    return positive_seconds_setting(
        logger, "INDIEWEB_WEBMENTION_SEND_TOTAL_TIMEOUT_SECONDS", DEFAULT_WEBMENTION_SEND_TOTAL_TIMEOUT_SECONDS
    )


def _close_sender_client(client: httpx.Client, operation: str) -> None:
    try:
        client.close()
    except Exception:
        with suppress(Exception):
            logger.warning(f"Failed to close Webmention {operation} client")


def _source_deadline(deadline: float | None = None) -> float:
    budget = positive_int_setting(
        logger, "INDIEWEB_WEBMENTION_SOURCE_TOTAL_TIMEOUT_SECONDS", DEFAULT_WEBMENTION_SOURCE_TOTAL_TIMEOUT_SECONDS
    )
    own_deadline = time.monotonic() + budget
    return min(own_deadline, deadline) if deadline is not None else own_deadline


def _request_budget(deadline: float | None) -> float:
    budget = _webmention_send_total_timeout()
    return min(budget, deadline - time.monotonic()) if deadline is not None else budget


def _deadline_result(target: str, provenance: str | None = None) -> dict:
    result = {
        "target": target,
        "endpoint": None,
        "success": False,
        "status_code": None,
        "error": "Source deadline exceeded",
        "unattempted": True,
    }
    if provenance is not None:
        result["provenance"] = provenance
    return result


_DEADLINE_TIMEOUT_ERRORS = frozenset(
    {
        "TimeoutException",
        "ConnectTimeout",
        "ReadTimeout",
        "WriteTimeout",
        "PoolTimeout",
        "HTTPTotalTimeoutExceeded",
    }
)


def _deadline_caused_failure(result: dict, deadline: float) -> bool:
    """Return whether a failed delivery is the source deadline, not a remote outcome.

    Only a transport timeout without any HTTP response after the deadline is a
    deadline outcome. A genuine response or other failure is reported and recorded.
    """
    return (
        not result["success"]
        and result.get("status_code") is None
        and result.get("error") in _DEADLINE_TIMEOUT_ERRORS
        and time.monotonic() >= deadline
    )


def _webmention_strict_redirects() -> bool:
    """Return whether endpoint delivery refuses cross-origin redirects."""
    return getattr(settings, "INDIEWEB_WEBMENTION_STRICT_REDIRECTS", False) is True


def _sender_fetch_max_bytes() -> int | None:
    return optional_positive_int_setting(
        logger, "INDIEWEB_WEBMENTION_FETCH_MAX_BYTES", DEFAULT_WEBMENTION_SENDER_FETCH_MAX_BYTES
    )


def _sender_response_max_bytes() -> int | None:
    """Return the decoded POST response cap; only explicit None disables it."""
    return optional_positive_int_setting(
        logger, "INDIEWEB_WEBMENTION_RESPONSE_MAX_BYTES", DEFAULT_WEBMENTION_SENDER_RESPONSE_MAX_BYTES
    )


def _sender_head_max_bytes() -> int | None:
    return optional_positive_int_setting(
        logger, "INDIEWEB_WEBMENTION_HEAD_MAX_BYTES", DEFAULT_WEBMENTION_SENDER_HEAD_MAX_BYTES
    )


def _canonical_destination_host(url: str) -> str | None:
    """Return a stable destination-host key for outbound fanout limits."""
    try:
        parsed = urlparse(url)
        host = parsed.hostname
        port = parsed.port
    except ValueError:
        return None
    if not host:
        return None
    try:
        normalized_host = host.encode("idna").decode("ascii").lower()
    except (UnicodeError, UnicodeDecodeError):
        normalized_host = host.lower()
    if ":" in normalized_host and not normalized_host.startswith("["):
        normalized_host = f"[{normalized_host}]"
    default_port = 443 if parsed.scheme.lower() == "https" else 80 if parsed.scheme.lower() == "http" else None
    if port is not None and port != default_port:
        return f"{normalized_host}:{port}"
    return normalized_host


def _webmention_max_targets_per_source() -> int | None:
    return optional_positive_int_setting(
        logger,
        "INDIEWEB_WEBMENTION_MAX_TARGETS_PER_SOURCE",
        DEFAULT_WEBMENTION_MAX_TARGETS_PER_SOURCE,
    )


def _webmention_max_targets_per_host() -> int | None:
    return optional_positive_int_setting(
        logger,
        "INDIEWEB_WEBMENTION_MAX_TARGETS_PER_HOST",
        DEFAULT_WEBMENTION_MAX_TARGETS_PER_HOST,
    )


def _split_outside_quotes(value: str, separator: str, *, angle_brackets: bool = False) -> list[str]:
    """Split ``value`` on ``separator`` outside quoted strings.

    With ``angle_brackets``, a ``<...>`` section that opens a part is kept
    intact as well. A backslash escapes the next character inside quotes.
    """
    parts: list[str] = []
    current: list[str] = []
    in_quotes = in_angle = escaped = False
    for char in value:
        if in_quotes:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_quotes = False
        elif in_angle:
            in_angle = char != ">"
        elif char == separator:
            parts.append("".join(current))
            current = []
            continue
        elif char == '"':
            in_quotes = True
        elif angle_brackets and char == "<" and not "".join(current).strip():
            in_angle = True
        current.append(char)
    parts.append("".join(current))
    return parts


def _split_link_value(link_value: str) -> tuple[str | None, list[str]]:
    """Return the ``<target>`` and raw parameters of one RFC 8288 link-value."""
    stripped = link_value.strip()
    closing = stripped.find(">")
    if not stripped.startswith("<") or closing == -1:
        return None, []
    target = stripped[1:closing].strip()
    params = _split_outside_quotes(stripped[closing + 1 :], ";")
    return (target or None), params


def _first_link_param(params: list[str], name: str) -> str | None:
    """Return the unquoted value of the first parameter called ``name``, or None."""
    for param in params:
        param_name, separator, raw_value = param.partition("=")
        if not separator or param_name.strip().lower() != name:
            continue
        value = raw_value.strip()
        if len(value) >= 2 and value.startswith('"') and value.endswith('"'):
            return re.sub(r"\\(.)", r"\1", value[1:-1])
        return value
    return None


class WebmentionDiscoveryError(Exception):
    """The target could not be asked for its endpoint; the message is a code-defined category."""


def _discovery_failure_reason(error: Exception) -> tuple[str, bool]:
    """Return a loggable reason and whether the target was out of reach rather than without an endpoint."""
    if isinstance(error, httpx.HTTPStatusError):
        status_code = error.response.status_code
        return f"HTTP {status_code}", status_code == 429 or status_code >= 500
    if isinstance(error, httpx.TransportError):
        return type(error).__name__, True
    unsafe = error.__cause__ if isinstance(error, WebmentionRedirectError) else error
    if isinstance(unsafe, UnsafeHTTPUrlError) and isinstance(unsafe.__cause__, OSError):
        return "DNS lookup failed", True
    return type(error).__name__, False


class WebmentionSender:
    """Sends webmentions to target URLs."""

    def __init__(self) -> None:
        self.timeout: httpx.Timeout = WEBMENTION_DISCOVERY_TIMEOUT
        self.post_timeout: httpx.Timeout = WEBMENTION_DELIVERY_TIMEOUT

    def extract_urls(self, html_content: str) -> list[str]:
        """Extract all URLs from HTML content.

        Args:
            html_content: HTML content to parse

        Returns:
            List of unique URLs found in the content
        """
        soup = BeautifulSoup(html_content, "html.parser")
        urls: list[str] = []
        seen: set[str] = set()

        # Find all anchor tags with href attributes
        for tag in soup.find_all("a", href=True):
            if isinstance(tag, Tag):
                href = tag.get("href")
                if href and isinstance(href, str) and href not in seen:
                    seen.add(href)
                    urls.append(href)

        return urls

    def discover_endpoint(
        self,
        target_url: str,
        *,
        client: httpx.Client | None = None,
        deadline: float | None = None,
        raise_on_outage: bool = False,
    ) -> str | None:
        """Discover the webmention endpoint for a target URL.

        Probes HEAD first, then confirms discovery with GET even when HEAD
        advertises an endpoint. GET is authoritative: its ``Link`` header
        takes precedence over HTML, and a HEAD-only endpoint is not used.
        HEAD error statuses and connection errors still allow GET discovery.
        SSRF, redirect and response-size failures stay fail-closed and are never
        retried with GET, including an unsafe or unresolvable HEAD-advertised
        endpoint.
        HEAD, GET, and endpoint parsing and validation share one
        ``INDIEWEB_WEBMENTION_SEND_TOTAL_TIMEOUT_SECONDS`` budget. Discovery
        returns ``None`` if the deadline has expired.
        Closing an internally created client is best effort. Callers retain
        ownership of injected clients.

        Args:
            target_url: The URL to discover the endpoint for
            client: Optional injected ``httpx.Client``. When provided, the SSRF
                resolver is skipped (DNS-based blocking and IP pinning), so
                callers injecting their own transport (typically tests) opt
                out of network-level safety checks. Production callers should
                leave this unset.
            raise_on_outage: Raise :class:`WebmentionDiscoveryError` instead
                of returning ``None`` when the target could not be reached:
                connection error, timeout, failed DNS lookup, HTTP 429 or 5xx.

        Returns:
            The webmention endpoint URL or None if not found
        """
        request_deadline = time.monotonic() + _webmention_send_total_timeout()
        if deadline is not None:
            request_deadline = min(request_deadline, deadline)
        if request_deadline <= time.monotonic():
            return None

        close_client = client is None
        http_client = client if client is not None else new_outbound_client()
        resolver = default_address_resolver if close_client else None
        try:
            return self._request_endpoint(http_client, target_url, resolver, request_deadline)

        except Exception as error:
            reason, outage = _discovery_failure_reason(error)
            with suppress(Exception):
                logger.warning(f"Webmention endpoint discovery failed for {redact_url(target_url)}: {reason}")
            if outage and raise_on_outage:
                raise WebmentionDiscoveryError(f"Endpoint discovery failed ({reason})") from None
            return None
        finally:
            if close_client:
                _close_sender_client(http_client, "discovery")

    def _request_endpoint(
        self,
        http_client: httpx.Client,
        target_url: str,
        resolver: AddressResolver | None,
        request_deadline: float,
    ) -> str | None:
        """Run the HEAD and GET requests of one discovery; every failure except a HEAD connection error raises."""
        validate_safe_http_url(target_url, resolver=resolver)
        # First try HEAD request to check Link headers. A server that drops
        # HEAD requests may still answer GET.
        with suppress(httpx.TransportError):
            discovered = request_with_webmention_redirects(
                http_client,
                "HEAD",
                target_url,
                resolver=resolver,
                timeout=self.timeout,
                max_bytes=_sender_head_max_bytes(),
                total_timeout=request_deadline - time.monotonic(),
            )
            # Preserve fail-closed validation of successful HEAD advertisements.
            # HEAD errors (e.g. 405) still allow a GET attempt.
            if discovered.response.is_success:
                self._endpoint_from_link_header(discovered, resolver=resolver)

        # Confirm with GET: Link header first, then HTML. The GET gets
        # only what is left of the discovery budget.
        remaining = request_deadline - time.monotonic()
        if remaining <= 0:
            raise HTTPTotalTimeoutExceeded("HTTP total deadline exceeded")
        discovered = stream_with_safe_redirects(
            http_client,
            "GET",
            target_url,
            max_bytes=_sender_fetch_max_bytes(),
            resolver=resolver,
            timeout=self.timeout,
            total_timeout=remaining,
        )
        response = discovered.response
        response.raise_for_status()

        endpoint = self._endpoint_from_link_header(discovered, resolver=resolver)
        if not endpoint:
            endpoint = self._parse_html_for_endpoint(response.text, discovered.final_url)
            if endpoint:
                validate_safe_http_url(endpoint, resolver=resolver)
        if time.monotonic() >= request_deadline:
            raise HTTPTotalTimeoutExceeded("HTTP total deadline exceeded")
        return endpoint

    def _endpoint_from_link_header(
        self, discovered: RedirectedResponse, *, resolver: AddressResolver | None
    ) -> str | None:
        """Return the validated absolute endpoint from a discovery response's ``Link`` header."""
        endpoint = self._parse_link_header(discovered.response.headers.get("Link", ""))
        if not endpoint:
            return None
        resolved_endpoint = urljoin(discovered.final_url, endpoint)
        validate_safe_http_url(resolved_endpoint, resolver=resolver)
        return resolved_endpoint

    def _parse_link_header(self, link_header: str) -> str | None:
        """Parse Link header for webmention endpoint.

        Args:
            link_header: The Link header value

        Returns:
            The webmention endpoint URL or None
        """
        if not link_header:
            return None

        # Per RFC 8288, a Link header is a comma-separated list of link-values,
        # each shaped ``<url>; param1=...; param2=...``. Commas and semicolons
        # inside ``<...>`` or inside a quoted parameter value are data, not
        # separators, so the header is tokenized instead of matched with a
        # comma-stopping regex. ``rel`` can appear at any position, quoted or
        # as a bare token; only the first ``rel`` of a link-value counts, and
        # it must contain the exact ``webmention`` token (case-insensitive).
        for link_value in _split_outside_quotes(link_header, ",", angle_brackets=True):
            target, params = _split_link_value(link_value)
            if target is None:
                continue
            rel = _first_link_param(params, "rel")
            if rel is not None and "webmention" in rel.lower().split():
                return target

        return None

    @staticmethod
    def _rel_attribute_includes_webmention(value: object) -> bool:
        """Return whether an HTML ``rel`` attribute names the exact ``webmention`` token.

        BeautifulSoup may parse ``rel`` as either a list of tokens or a raw
        string depending on the element and parser; require an exact token
        match in both cases so adversarial values like ``not-webmention``
        and ``webmention-foo`` are not accepted as endpoint declarations.
        """
        if isinstance(value, str):
            return "webmention" in value.lower().split()
        if isinstance(value, list):
            return any(isinstance(token, str) and token.lower() == "webmention" for token in value)
        return False

    def _parse_html_for_endpoint(self, html_content: str, base_url: str) -> str | None:
        """Parse HTML for webmention endpoint.

        Args:
            html_content: HTML content to parse
            base_url: Base URL for resolving relative URLs

        Returns:
            The webmention endpoint URL or None
        """
        soup = BeautifulSoup(html_content, "html.parser")

        # The first <link> or <a> in document order wins (Webmention spec 3.1.2).
        # An empty href is a valid relative reference to the page itself.
        element = soup.find(["link", "a"], rel=self._rel_attribute_includes_webmention, href=True)
        if isinstance(element, Tag):
            href = element.get("href")
            if isinstance(href, str):
                return urljoin(base_url, href)

        return None

    def send_webmention(
        self,
        source: str,
        target: str,
        endpoint: str,
        vouch: str | None = None,
        *,
        client: httpx.Client | None = None,
        deadline: float | None = None,
    ) -> dict:
        """Send a webmention to an endpoint.

        Args:
            source: The source URL (your post)
            target: The target URL (the linked post)
            endpoint: The webmention endpoint URL
            vouch: Optional Vouch URL to include with the Webmention
            client: Optional injected ``httpx.Client``. See
                :meth:`discover_endpoint` for the safety semantics.

        The POST, including any redirects and the response body, must finish
        within ``INDIEWEB_WEBMENTION_SEND_TOTAL_TIMEOUT_SECONDS``. With
        ``INDIEWEB_WEBMENTION_STRICT_REDIRECTS = True`` a redirect to another
        origin fails the delivery instead of replaying the POST body there.

        The Vouch URL is only checked syntactically (``resolver=None``): the
        sender never fetches it, so its host is not resolved. The receiver
        fetches it, with its own SSRF checks, when it verifies the Vouch.

        Returns:
            Dict with 'success', 'status_code', and optionally 'error'
        """
        close_client = client is None
        http_client = client if client is not None else new_outbound_client()
        resolver = default_address_resolver if close_client else None
        try:
            validate_safe_http_url(endpoint, resolver=resolver)
            if vouch:
                # Syntactic check only, on purpose: the sender never fetches
                # the Vouch URL, so a DNS lookup would only add latency and a
                # failure mode. Resolve it here if this path ever fetches it.
                validate_safe_http_url(vouch, resolver=None)
            payload = {"source": source, "target": target}
            if vouch:
                payload["vouch"] = vouch
            delivered = request_with_webmention_redirects(
                http_client,
                "POST",
                endpoint,
                data=payload,
                resolver=resolver,
                timeout=self.post_timeout,
                max_bytes=_sender_response_max_bytes(),
                total_timeout=_request_budget(deadline),
                cross_origin_strip=_webmention_strict_redirects(),
            )
            response = delivered.response

            # Webmention 3.1.3: any 2xx status is a success
            if response.is_success:
                return {"success": True, "status_code": response.status_code}
            else:
                # Non-success status code
                return {
                    "success": False,
                    "status_code": response.status_code,
                    "error": f"HTTP {response.status_code}",
                }

        except HTTPResponseTooLarge as e:
            return {"success": False, "status_code": None, "error": f"response too large ({type(e).__name__})"}
        except httpx.RequestError as e:
            # Handle httpx exceptions (network errors, timeouts, etc.)
            status_code = None
            if hasattr(e, "response") and e.response is not None:
                status_code = e.response.status_code
            return {"success": False, "status_code": status_code, "error": type(e).__name__}
        except Exception as e:
            # Handle other exceptions
            return {"success": False, "status_code": None, "error": type(e).__name__}
        finally:
            if close_client:
                _close_sender_client(http_client, "delivery")

    def fetch_content(
        self, url: str, *, client: httpx.Client | None = None, deadline: float | None = None
    ) -> str | None:
        """Fetch HTML content from a URL.

        Args:
            url: URL to fetch
            client: Optional injected ``httpx.Client``. See
                :meth:`discover_endpoint` for the safety semantics.

        Returns:
            HTML content or None if error
        """
        close_client = client is None
        http_client = client if client is not None else new_outbound_client()
        resolver = default_address_resolver if close_client else None
        try:
            validate_safe_http_url(url, resolver=resolver)
            fetched = stream_with_safe_redirects(
                http_client,
                "GET",
                url,
                max_bytes=_sender_fetch_max_bytes(),
                resolver=resolver,
                timeout=SAFE_HTTP_DEFAULT_TIMEOUT,
                total_timeout=_request_budget(deadline),
            )
            response = fetched.response
            response.raise_for_status()
            return response.text
        except Exception:
            return None
        finally:
            if close_client:
                _close_sender_client(http_client, "source fetch")

    def send_webmentions(
        self,
        source_url: str,
        html_content: str | Sequence[str] | None = None,
        vouch_url: str | None = None,
        record_history: bool = True,
        *,
        deadline: float | None = None,
    ) -> list[dict]:
        """Send webmentions to all URLs found in the content.

        Args:
            source_url: The source URL (your post)
            html_content: HTML or ordered link hrefs. If omitted, fetch the source.
            vouch_url: Optional Vouch URL to include with each sent Webmention
            record_history: Whether to record attempted deliveries in outbound target history

        Returns:
            List of results for each webmention attempt. Targets without an
            endpoint are omitted; a target that could not be reached is a failed
            result with ``endpoint=None``. A local history write failure adds
            `history_error` without changing the delivery outcome.
        """
        deadline = _source_deadline(deadline)
        # Fetch content if not provided
        if html_content is None:
            html_content = self.fetch_content(source_url, deadline=deadline)
            if html_content is None:
                return [_deadline_result(source_url)] if time.monotonic() >= deadline else []

        # Extract deliverable target URLs from content
        target_urls = self.select_target_urls(source_url, html_content)
        if not target_urls and time.monotonic() >= deadline:
            return [_deadline_result(source_url)]

        # Send webmentions to each URL
        results = []

        for target_url in target_urls:
            if time.monotonic() >= deadline:
                results.append(_deadline_result(target_url))
                continue
            attempt_started_at = timezone.now()
            result = self._deliver_source_target(source_url, target_url, vouch_url, deadline)
            if result.get("error") == _NO_ENDPOINT_ERROR:
                continue
            results.append(result)
            if record_history and "unattempted" not in result:
                outbound_history.record_delivery(source_url, result, vouch_url, attempt_started_at)

        return results

    def resend_salmentions(
        self,
        source_url: str,
        html_content: str | Sequence[str] | None = None,
        vouch_url: str | None = None,
        *,
        deadline: float | None = None,
    ) -> list[dict]:
        """Resend Webmentions to current and historical targets for a source URL.

        Args:
            source_url: The source URL (your post)
            html_content: HTML or ordered link hrefs. If omitted, fetch the source.
            vouch_url: Optional Vouch URL to include with each sent Webmention

        Returns:
            List of results for each current or historical target, including
            provenance. A local history write failure adds `history_error`
            without changing the delivery outcome.
        """
        deadline = _source_deadline(deadline)
        if html_content is None:
            html_content = self.fetch_content(source_url, deadline=deadline)
            if html_content is None:
                return [_deadline_result(source_url)] if time.monotonic() >= deadline else []

        using = router.db_for_write(WebmentionOutboundTarget)
        target_urls, current_targets, historical_rows, historical_targets = self._salmention_target_context(
            source_url, html_content, using
        )

        results = []
        for target_url in target_urls:
            provenance = self._target_provenance(target_url, current_targets, historical_targets)
            row = historical_rows.get(target_url) if provenance == "history" else None
            results.append(
                self._resend_target(source_url, target_url, provenance, row, vouch_url, deadline, using=using)
            )
        return results

    def _discover_for_delivery(self, target: str, deadline: float) -> tuple[str | None, dict | None]:
        """Return the endpoint, or a failed result when the target could not be reached."""
        try:
            return self.discover_endpoint(target, deadline=deadline, raise_on_outage=True), None
        except WebmentionDiscoveryError as error:
            return None, {"success": False, "status_code": None, "error": str(error)}

    def _deliver_source_target(
        self, source: str, target: str, vouch: str | None, deadline: float, provenance: str | None = None
    ) -> dict:
        endpoint, outage = self._discover_for_delivery(target, deadline)
        if time.monotonic() >= deadline:
            return _deadline_result(target, provenance)
        result = outage or (
            self.send_webmention(source, target, endpoint, vouch=vouch, deadline=deadline)
            if endpoint
            else {"success": False, "status_code": None, "error": _NO_ENDPOINT_ERROR}
        )
        if _deadline_caused_failure(result, deadline):
            return {**_deadline_result(target, provenance), "unattempted": False}
        delivered = {**result, "target": target, "endpoint": endpoint}
        return delivered if provenance is None else {**delivered, "provenance": provenance}

    def _resend_target(
        self,
        source: str,
        target_url: str,
        provenance: str,
        row: WebmentionOutboundTarget | None,
        vouch: str | None,
        deadline: float,
        *,
        using: str,
    ) -> dict:
        if time.monotonic() >= deadline:
            return _deadline_result(target_url, provenance)
        claim = None
        if row is not None:
            claim, skipped = outbound_history.claim_target(row, deadline=deadline)
            if skipped is not None:
                return skipped
        started = timezone.now()
        try:
            result = self._deliver_source_target(source, target_url, vouch, deadline, provenance)
        except Exception:
            outbound_history.release_claim(row, claim)
            raise
        if "unattempted" in result:
            outbound_history.release_claim(row, claim)
            return result
        target = outbound_history.record_delivery(
            source, result, vouch, started, seen_in_source=provenance != "history", row=row, claim=claim, using=using
        )
        if (
            row is not None
            and target is not None
            and not result["success"]
            and outbound_history.drop_failed_target(target, result)
        ):
            result.update(attempted=True, dropped=True, skipped=True, skip_reason="failure_drop")
            result["error"] = f"{result.get('error', 'Delivery failed')}; historical target dropped"
        return result

    def preview_salmention_resend_targets(
        self,
        source_url: str,
        html_content: str | Sequence[str],
        *,
        deadline: float | None = None,
    ) -> list[dict]:
        """Preview Salmention resends from HTML or ordered link hrefs without recording history."""
        deadline = _source_deadline(deadline)
        target_urls, current_targets, historical_rows, historical_targets = self._salmention_target_context(
            source_url, html_content, router.db_for_write(WebmentionOutboundTarget)
        )

        results = []
        for target_url in target_urls:
            provenance = self._target_provenance(target_url, current_targets, historical_targets)
            if provenance == "history":
                skipped = outbound_history.policy_skip_result(historical_rows[target_url], dry_run=True)
                if skipped is not None:
                    results.append(skipped)
                    continue
            if time.monotonic() >= deadline:
                results.append({**_deadline_result(target_url, provenance), "dry_run": True})
                continue
            endpoint = self.discover_endpoint(target_url, deadline=deadline)
            if time.monotonic() >= deadline:
                results.append({**_deadline_result(target_url, provenance), "dry_run": True})
                continue
            results.append(
                {
                    "target": target_url,
                    "endpoint": endpoint,
                    "success": False,
                    "status_code": None,
                    "provenance": provenance,
                    "dry_run": True,
                    "error": "" if endpoint else _NO_ENDPOINT_ERROR,
                }
            )
        return results

    def _salmention_target_context(
        self,
        source_url: str,
        html_content: str | Sequence[str],
        using: str,
    ) -> tuple[list[str], set[str], dict[str, WebmentionOutboundTarget], set[str]]:
        """Return capped Salmention targets plus provenance inputs.

        Current source links are considered first, in document order, followed
        by exact-source historical targets that are not still present. The
        outbound fanout caps apply to the combined list before any endpoint
        discovery so resend and dry-run paths cannot bypass the ordinary
        sender's amplification guard.
        """
        selected = self.select_target_urls(source_url, html_content)
        current_targets = set(selected)
        historical_rows: dict[str, WebmentionOutboundTarget] = {}
        history = WebmentionOutboundTarget.objects.using(using).filter(source_url=source_url)
        historical_targets = set(history.filter(target_url__in=selected).values_list("target_url", flat=True))
        max_targets = _webmention_max_targets_per_source()
        max_host = _webmention_max_targets_per_host()
        scan_limit = positive_int_setting(
            logger, "INDIEWEB_SALMENTION_HISTORY_SCAN_LIMIT", DEFAULT_SALMENTION_HISTORY_SCAN_LIMIT
        )
        host_counts: dict[str | None, int] = {}
        for url in selected:
            host = _canonical_destination_host(url)
            host_counts[host] = host_counts.get(host, 0) + 1
        fields = (
            "target_url",
            "last_attempted_at",
            "last_sent_at",
            "last_success",
            "consecutive_failures",
            "last_seen_in_source_at",
            "first_sent_at",
            "created",
        )
        rows = history.only(*fields).order_by("target_url")[: scan_limit + 1]
        for index, row in enumerate(rows.iterator(chunk_size=128)):
            if max_targets is not None and len(selected) >= max_targets:
                break
            if index >= scan_limit:
                raise ValueError("Salmention history scan budget exceeded; selection is incomplete")
            url = row.target_url
            if url in current_targets:
                continue
            host = _canonical_destination_host(url)
            if host is None or (max_host is not None and host_counts.get(host, 0) >= max_host):
                continue
            selected.append(url)
            host_counts[host] = host_counts.get(host, 0) + 1
            historical_rows[url] = row
            historical_targets.add(url)
        return selected, current_targets, historical_rows, historical_targets

    def select_target_urls(self, source_url: str, html_content: str | Sequence[str]) -> list[str]:
        """Return ordered current external targets after URL, same-host and fanout policy.

        Accepts HTML or ordered link hrefs. Selection performs no network requests
        or history reads/writes.
        """
        return self._limit_target_urls(self._extract_external_target_urls(source_url, html_content))

    def _extract_external_target_urls(self, source_url: str, html_content: str | Sequence[str]) -> list[str]:
        """Filter HTML links or supplied hrefs for absolute external HTTP(S) targets."""
        urls = self.extract_urls(html_content) if isinstance(html_content, str) else dict.fromkeys(html_content)
        # Compare canonical hosts (lowercase, IDNA, default port dropped) so
        # ``https://Example.COM:443/x`` counts as the source's own domain.
        source_domain = _canonical_destination_host(source_url)
        target_urls = []

        for target_url in urls:
            if not is_safe_http_url(target_url, resolver=None):
                continue

            target_domain = _canonical_destination_host(target_url)
            if target_domain == source_domain:
                continue

            target_urls.append(target_url)

        return target_urls

    def _limit_target_urls(self, target_urls: list[str]) -> list[str]:
        """Apply per-source and per-destination fanout caps to outbound targets."""
        max_per_source = _webmention_max_targets_per_source()
        max_per_host = _webmention_max_targets_per_host()
        if max_per_source is None and max_per_host is None:
            return target_urls

        limited: list[str] = []
        host_counts: dict[str, int] = {}
        for target_url in target_urls:
            if max_per_source is not None and len(limited) >= max_per_source:
                break

            host = _canonical_destination_host(target_url)
            if host is None:
                continue
            if max_per_host is not None and host_counts.get(host, 0) >= max_per_host:
                continue

            host_counts[host] = host_counts.get(host, 0) + 1
            limited.append(target_url)
        return limited

    def _target_provenance(self, target_url: str, current_targets: set[str], historical_targets: set[str]) -> str:
        """Return the resend provenance label for a target URL."""
        if target_url in current_targets and target_url in historical_targets:
            return "both"
        if target_url in current_targets:
            return "current"
        return "history"
