"""
Webmention processing logic.

Handles fetching, parsing, and verifying webmentions.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import re
from collections.abc import Callable, Mapping
from contextlib import suppress
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from itertools import product
from typing import TYPE_CHECKING, Any, cast
from urllib.parse import urldefrag, urljoin, urlparse, urlsplit, urlunparse, urlunsplit

import httpx
from django.conf import settings
from django.contrib.sites.models import Site
from django.core.exceptions import ValidationError
from django.db import connections, router, transaction
from django.db.models import F
from django.dispatch import Signal
from django.utils import timezone
from django.utils.module_loading import import_string

from .http_client import (
    SAFE_HTTP_DEFAULT_LIMITS,
    SAFE_HTTP_DEFAULT_TIMEOUT,
    HTTPResponseTooLarge,
    RedirectedResponse,
    default_address_resolver,
    disable_client_cookies,
    outbound_user_agent,
    response_text_with_limit,
    stream_with_safe_redirects,
)
from .log_redaction import exc_info_without_messages, redact_state, redact_url, text_fingerprint
from .models import Profile, Webmention, WebmentionNestedResponse, WebmentionSourceSnapshot
from .parse_isolation import (
    SourceAnalysis,
    WebmentionParseCapacityError,
    WebmentionSourceRejected,
    analyze_source,
    vouch_links_to_source_domain,
)
from .sanitizers import sanitize_remote_webmention_url, sanitize_webmention_html
from .webmention_parse_worker import (
    _canonical_domain_for_vouch,
    _html_links_to_source_domain,  # noqa: F401 - kept importable from this module
    _html_links_to_target,
    _urls_match,
    content_html_digest,
    extract_entry_content,
    first_property_value,
    percent_encode_non_ascii,
)

if TYPE_CHECKING:
    from .interfaces import SpamChecker

logger = logging.getLogger(__name__)

# Signal sent when a webmention is received and processed
webmention_received = Signal()

_notification_dispatch: ContextVar[bool] = ContextVar("webmention_notification_dispatch", default=False)


class _NotificationLogFilter(logging.Filter):
    """Sanitize Django's robust-dispatch diagnostics in this notification context."""

    def filter(self, record: logging.LogRecord) -> bool:
        if _notification_dispatch.get():
            error_type = type(record.exc_info[1]).__name__[:80] if record.exc_info else "Exception"
            record.msg = "Webmention post-commit receiver failed (%s)"
            record.args = (error_type,)
            record.exc_info = None
            record.exc_text = None
            record.stack_info = None
        return True


# send_robust logs exceptions itself, before returning them to the caller.
# A context-local logging filter keeps those messages/tracebacks out of every
# handler without muting unrelated signals or changing Django's dispatch logic.
logging.getLogger("django.dispatch").addFilter(_NotificationLogFilter())


def _notify_webmention_received(sender: type, webmention: Webmention, source_url: str, target_url: str) -> None:
    context = _notification_dispatch.set(True)
    try:
        webmention_received.send_robust(
            sender=sender, webmention=webmention, source_url=source_url, target_url=target_url
        )
    finally:
        _notification_dispatch.reset(context)


MAX_NESTED_RESPONSE_IDENTITY_LENGTH = 500
AUTHOR_NAME_MAX_LENGTH = cast(int, Webmention._meta.get_field("author_name").max_length)
AUTHOR_URL_MAX_LENGTH = cast(int, Webmention._meta.get_field("author_url").max_length)
_NESTED_RESPONSE_URL_FIELDS = ("identity", "response_url", "author_url", "author_photo")
DEFAULT_WEBMENTION_FETCH_MAX_BYTES = 1024 * 1024
DEFAULT_WEBMENTION_FETCH_TOTAL_TIMEOUT_SECONDS = 15.0
DEFAULT_WEBMENTION_MAX_STORED_BYTES = 2 * 1024 * 1024
DEFAULT_WEBMENTION_NESTED_RESPONSE_MAX_DEPTH = 8
DEFAULT_WEBMENTION_NESTED_RESPONSE_MAX_CANDIDATES = 100
DEFAULT_WEBMENTION_SEARCH_MAX_ITEMS = 1000
TRAILING_TEXT_URL_PUNCTUATION = ".,;:!?\"'"
LEADING_TEXT_URL_PUNCTUATION = "([{<\"'"
WRAPPING_TEXT_URL_PUNCTUATION = {
    ")": "(",
    "]": "[",
    "}": "{",
    ">": "<",
}
ISO8601_OFFSET_WITHOUT_COLON_RE = re.compile(r"([+-]\d{2})(\d{2})$")
# Published instants (in UTC) that stay representable in every time zone.
PUBLISHED_INSTANT_MIN = datetime.min + timedelta(days=1)
PUBLISHED_INSTANT_MAX = datetime.max - timedelta(days=1)


def _positive_int_setting(name: str, default: int) -> int:
    configured = getattr(settings, name, default)
    try:
        if isinstance(configured, bool):
            raise ValueError("booleans are not counts")
        parsed = int(configured)
        if parsed <= 0 or (not isinstance(configured, str) and configured != parsed):
            raise ValueError("counts must be positive integers")
    except (TypeError, ValueError, OverflowError):
        logger.warning("Ignoring invalid %s value; using default %s", name, default)
        return default
    return parsed


def _optional_positive_int_setting(name: str, default: int) -> int | None:
    configured = getattr(settings, name, default)
    if configured is None:
        return None
    return _positive_int_setting(name, default)


def _webmention_fetch_max_bytes() -> int | None:
    return _optional_positive_int_setting("INDIEWEB_WEBMENTION_FETCH_MAX_BYTES", DEFAULT_WEBMENTION_FETCH_MAX_BYTES)


def _webmention_fetch_total_timeout() -> float:
    """Return the time budget in seconds for one source or Vouch fetch."""
    configured = getattr(
        settings, "INDIEWEB_WEBMENTION_FETCH_TOTAL_TIMEOUT_SECONDS", DEFAULT_WEBMENTION_FETCH_TOTAL_TIMEOUT_SECONDS
    )
    if isinstance(configured, (int, float)) and not isinstance(configured, bool):
        if math.isfinite(configured) and configured > 0:
            return float(configured)
    logger.warning(
        "Invalid INDIEWEB_WEBMENTION_FETCH_TOTAL_TIMEOUT_SECONDS; using "
        f"{DEFAULT_WEBMENTION_FETCH_TOTAL_TIMEOUT_SECONDS} seconds"
    )
    return DEFAULT_WEBMENTION_FETCH_TOTAL_TIMEOUT_SECONDS


def _webmention_max_stored_bytes() -> int:
    return _positive_int_setting("INDIEWEB_WEBMENTION_MAX_STORED_BYTES", DEFAULT_WEBMENTION_MAX_STORED_BYTES)


def _stored_value_bytes(value: Any) -> int:
    """Return the encoded size of one value as it is stored with a Webmention."""
    if isinstance(value, str):
        return len(value.encode("utf-8", "surrogatepass"))
    if isinstance(value, (dict, list)):
        return len(json.dumps(value, sort_keys=True, default=str))
    return 0


def _webmention_nested_max_depth() -> int:
    return _positive_int_setting(
        "INDIEWEB_WEBMENTION_NESTED_RESPONSE_MAX_DEPTH",
        DEFAULT_WEBMENTION_NESTED_RESPONSE_MAX_DEPTH,
    )


def _webmention_nested_max_candidates() -> int:
    return _positive_int_setting(
        "INDIEWEB_WEBMENTION_NESTED_RESPONSE_MAX_CANDIDATES",
        DEFAULT_WEBMENTION_NESTED_RESPONSE_MAX_CANDIDATES,
    )


def _webmention_search_max_items() -> int:
    return _positive_int_setting("INDIEWEB_WEBMENTION_SEARCH_MAX_ITEMS", DEFAULT_WEBMENTION_SEARCH_MAX_ITEMS)


def _reject_vouch_policy(**kwargs: Any) -> bool:
    """Reject all vouchers when a configured trust policy cannot be used."""
    return False


class WebmentionCanonicalizationError(ValueError):
    """Raised when a Webmention URL cannot safely be canonicalized for storage."""


class _SpamScreeningError(ValueError):
    """A configured spam policy could not provide a usable decision."""


def _validated_spam_result(result: object) -> dict[str, Any]:
    """Copy a policy mapping only after validating its decision and JSON metadata."""
    if not isinstance(result, Mapping):
        raise _SpamScreeningError("Spam checker must return a mapping")
    normalized = dict(result)
    # Only the admin sets this; a checker may hand back the metadata of an earlier verdict.
    normalized.pop("overruled_by_owner", None)
    if type(normalized.get("is_spam")) is not bool:
        raise _SpamScreeningError("Spam decision must be a boolean")
    if "confidence" in normalized:
        confidence = normalized["confidence"]
        if (
            isinstance(confidence, bool)
            or not isinstance(confidence, (int, float))
            or not 0 <= confidence <= 1
            or not math.isfinite(confidence)
        ):
            raise _SpamScreeningError("Spam confidence must be finite and between zero and one")
    # Refuse invalid extra metadata before it reaches JSONField persistence.
    try:
        json.dumps(normalized, allow_nan=False)
    except (TypeError, ValueError, OverflowError, RecursionError) as e:
        raise _SpamScreeningError("Spam metadata must be JSON serializable") from e
    if _contains_unstorable_text(normalized):
        raise _SpamScreeningError("Spam metadata must not contain NUL characters or lone surrogates")
    return normalized


def _is_storable_text(value: str) -> bool:
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return "\x00" not in value


def _contains_unstorable_text(metadata: object) -> bool:
    """PostgreSQL jsonb rejects NUL and lone surrogates in strings, which json.dumps accepts."""
    pending: list[object] = [metadata]
    while pending:
        value = pending.pop()
        if isinstance(value, str) and not _is_storable_text(value):
            return True
        if isinstance(value, Mapping):
            pending.extend(value.keys())
            pending.extend(value.values())
        elif isinstance(value, (list, tuple)):
            pending.extend(value)
    return False


def canonicalize_webmention_storage_url(value: str) -> str:
    """Return a canonical form of ``value`` for Webmention ``(source, target)`` storage keys.

    Lowercases scheme and host, IDNA-encodes the host, drops default HTTP(S)
    ports, treats an empty root path as ``/``, and lowercases percent-encoded
    triplets. Query strings, params, and fragments are preserved as submitted.
    A canonical-form deviation must not silently re-introduce row sprawl, so
    malformed inputs fall back to the original string.

    Raises :class:`WebmentionCanonicalizationError` when ``value`` carries
    userinfo. Two URLs differing only in userinfo would otherwise collapse
    to a single canonical row that drops the credentials, conflating two
    logically distinct submissions; callers must reject userinfo at the
    submission boundary instead.
    """
    try:
        parsed = urlparse(value)
    except ValueError:
        return value

    if parsed.username is not None or parsed.password is not None:
        raise WebmentionCanonicalizationError("Webmention URL must not carry userinfo")

    if not parsed.scheme or not parsed.hostname:
        return value

    scheme = parsed.scheme.lower()

    def lower_percent(component: str) -> str:
        return re.sub(r"%[0-9A-Fa-f]{2}", lambda match: match.group(0).lower(), component)

    host_raw = parsed.hostname
    try:
        host = host_raw.encode("idna").decode("ascii").lower()
    except (UnicodeError, UnicodeDecodeError):
        host = host_raw.lower()

    try:
        port = parsed.port
    except ValueError:
        return value
    default_port = 443 if scheme == "https" else 80 if scheme == "http" else None
    netloc_host = f"[{host}]" if (":" in host and not host.startswith("[")) else host
    if port is not None and port != default_port:
        netloc = f"{netloc_host}:{port}"
    else:
        netloc = netloc_host

    path = lower_percent(parsed.path) or "/"
    query = lower_percent(parsed.query)
    params = lower_percent(parsed.params)
    fragment = lower_percent(parsed.fragment)
    return urlunparse((scheme, netloc, path, params, query, fragment))


def webmention_target_spellings(page_url: str) -> set[str]:
    """Return the fragment-free target URLs under which mentions of ``page_url`` may be stored.

    A sender chooses how it writes the target, and storage keeps most of that
    (see :func:`canonicalize_webmention_storage_url`). The variants cover what
    target verification accepts for one page: ``www.``, one trailing slash and
    the spelling of percent escapes. ``http`` and ``https`` are equivalent as
    well, because the endpoint accepts both for the local host. Path case and
    the query string, including the order of its keys, stay significant.
    """
    page = page_url.partition("#")[0]
    spellings = {page}
    try:
        parts = urlsplit(canonicalize_webmention_storage_url(page))
    except ValueError:
        return spellings
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return spellings

    bare_netloc = parts.netloc.removeprefix("www.")
    bare_path = parts.path.removesuffix("/")
    variants = product(
        ("http", "https"),
        (bare_netloc, f"www.{bare_netloc}"),
        (path + slash for path in _escape_spellings(bare_path) for slash in ("", "/")),
        _escape_spellings(parts.query),
    )
    spellings.update(urlunsplit((*variant, "")) for variant in variants)
    return spellings


def _escape_spellings(component: str) -> tuple[str, str, str, str]:
    """Return ``component`` unchanged, with lowercase and uppercase escapes, and with readable non-ASCII text."""

    def readable(match: re.Match[str]) -> str:
        try:
            return bytes.fromhex(match.group(0).replace("%", "")).decode("utf-8")
        except UnicodeDecodeError:
            return match.group(0)

    encoded = percent_encode_non_ascii(component)
    lower = re.sub(r"%[0-9A-Fa-f]{2}", lambda match: match.group(0).lower(), encoded)
    upper = re.sub(r"%[0-9A-Fa-f]{2}", lambda match: match.group(0).upper(), encoded)
    return component, lower, upper, re.sub(r"(?:%[89a-f][0-9a-f])+", readable, lower)


def _author_fields(author: Mapping[str, str]) -> dict[str, str]:
    """Return parsed author data as model fields that fit their columns.

    PostgreSQL refuses an overlong value, which would keep the whole
    Webmention from being stored. A cut-off URL is useless, so it is dropped.
    """
    fields = {"author_name": author.get("name", "")[:AUTHOR_NAME_MAX_LENGTH]}
    for field_name, key in (("author_url", "url"), ("author_photo", "photo")):
        url = sanitize_remote_webmention_url(author.get(key, ""))
        fields[field_name] = url if len(url) <= AUTHOR_URL_MAX_LENGTH else ""
    return fields


def _strip_plain_text_url_punctuation(value: str) -> str:
    """Strip surrounding prose punctuation without removing balanced URL parentheses."""
    candidate = value.lstrip(LEADING_TEXT_URL_PUNCTUATION).rstrip(TRAILING_TEXT_URL_PUNCTUATION)
    while candidate:
        closing = candidate[-1]
        opening = WRAPPING_TEXT_URL_PUNCTUATION.get(closing)
        if opening is None or candidate.count(opening) >= candidate.count(closing):
            break
        candidate = candidate[:-1]
    return candidate


@dataclass
class _WebmentionOutcome:
    """Result of the IO/parsing phase for a single Webmention.

    Captures every value the persistence phase needs so the row lock can be
    held only for the DB writes themselves, not for outbound HTTP.
    """

    status: str  # "verified" | "spam" | "failed"
    log: tuple[str, str]  # (level, message)
    # Wall-clock time at which Phase 1 computed this outcome. Phase 2 uses it
    # as a freshness signal so a slow older receive cannot overwrite a newer
    # outcome that has already been committed by a concurrent receive.
    received_at: datetime
    parsed_fields: dict[str, Any] | None = None
    # ``vouch_verified_at`` is the timestamp at which Phase 1 verified
    # ``verified_vouch_url``. Both are recorded so the persistence phase can
    # bind the timestamp to the URL it actually verified — never apply it to a
    # row whose ``vouch_url`` has been changed concurrently.
    vouch_verified_at: datetime | None = None
    verified_vouch_url: str | None = None
    spam_result: dict[str, Any] | None = None
    source_html: str | None = None
    final_url: str | None = None
    fetched_at: datetime | None = None
    h_entry: dict[str, Any] | None = None
    nested_response_candidates: list[dict[str, Any]] | None = None
    previous_nested_identities: set[str] | None = None


class WebmentionProcessor:
    """Process webmentions by fetching and parsing source URLs."""

    def __init__(self, *, client: httpx.Client | None = None) -> None:
        """Initialize the processor with an optional HTTP client.

        Args:
            client: Optional injected ``httpx.Client``. When provided, source
                and Vouch fetches reuse this client and skip the SSRF
                resolver (DNS-based blocking and IP pinning), so callers
                injecting their own transport (typically tests) opt out of
                network-level safety checks. Production callers should leave
                this unset.
        """
        # Load the policy per processing attempt, inside the controlled outcome
        # boundary, so configuration failures are persisted and retries can recover.
        self._injected_client = client

    def _get_spam_checker(self) -> SpamChecker | None:
        """Load spam checker from settings."""
        spam_checker_path = getattr(settings, "INDIEWEB_SPAM_CHECKER", None)
        if spam_checker_path is None or spam_checker_path == "":
            return None
        try:
            spam_checker_class = import_string(spam_checker_path)
            checker = spam_checker_class()
            if not callable(getattr(checker, "check", None)):
                raise TypeError("Spam checker must provide check()")
            return cast("SpamChecker", checker)
        except Exception as e:
            raise _SpamScreeningError("Configured spam checker unavailable") from e

    def process_webmention(self, source_url: str, target_url: str, vouch_url: str | None = None) -> Webmention:
        """
        Process a webmention by fetching and parsing the source.

        Args:
            source_url: The URL that mentions the target
            target_url: The URL being mentioned
            vouch_url: Optional Vouch URL submitted with the Webmention

        Returns:
            Webmention object with processing results
        """
        # Get or create webmention against the canonical pair so cosmetic URL
        # variants of the same logical pair share a single stored row.
        canonical_source = canonicalize_webmention_storage_url(source_url)
        canonical_target = canonicalize_webmention_storage_url(target_url)
        # Pin the writer once: parent, children, snapshots, locks and savepoints
        # must share one database even if routing changes during outbound IO.
        using = router.db_for_write(Webmention)
        webmention, _created = Webmention.objects.using(using).get_or_create(
            source_url=canonical_source,
            target_url=canonical_target,
        )

        return self._process_admitted_webmention(webmention, source_url, target_url, vouch_url=vouch_url, using=using)

    def _process_admitted_webmention(  # noqa: C901
        self,
        webmention: Webmention,
        source_url: str,
        target_url: str,
        *,
        vouch_url: str | None = None,
        using: str,
    ) -> Webmention:
        """Verify and settle an admitted row on its original writer."""
        logger.info(f"Processing webmention from {redact_url(source_url)} to {redact_url(target_url)}")

        # If a different Vouch URL is being submitted, we attempt verification
        # against it. The persistence step at the end of process_webmention
        # decides whether to actually replace the row's ``vouch_url`` /
        # ``vouch_verified_at``: if the row already has a verified Vouch and
        # the new URL fails to verify, the verified state is preserved so an
        # unauthenticated repeat submission cannot downgrade it.
        pending_vouch_save = vouch_url is not None and webmention.vouch_url != vouch_url
        if pending_vouch_save:
            assert vouch_url is not None
            webmention.vouch_url = vouch_url
            webmention.vouch_verified_at = None

        # Phase 1: outbound HTTP, parsing, vouch verification, and spam scoring
        # all run outside any DB lock so a slow source cannot keep a row lock
        # open. The result captures exactly what should be persisted.
        outcome = self._collect_webmention_outcome(webmention, source_url, target_url)

        level, message = outcome.log

        def log_outcome() -> None:
            # Let later post-commit callbacks run even if a handler fails.
            with suppress(Exception):
                getattr(logger, level)(message)

        # Phase 2: serialize the persistence step per row so concurrent receives
        # for the same (source, target) pair cannot interleave writes. Reload
        # the row under the lock so writes never echo stale field values from
        # the pre-lock snapshot — a concurrent receive for the same pair may
        # have committed updates to fields we did not intend to touch.
        with transaction.atomic(using=using):
            admitted = Webmention.objects.using(using).filter(pk=webmention.pk)
            # SQLite has no row locks. Reserve its writer before the first read
            # so a concurrent commit cannot invalidate the settlement snapshot.
            if connections[using].vendor == "sqlite":
                admitted.update(modified=F("modified"))
            locked = admitted.select_for_update().get()

            # Freshness gate: if a concurrent receive has already committed an
            # outcome computed after ours, skip our writes entirely. The lock
            # alone protects against interleaved writes, not stale outcomes.
            if locked.last_received_at is not None and locked.last_received_at >= outcome.received_at:
                logger.info(
                    "Skipping stale webmention outcome for %s: row last received at %s, this outcome computed at %s",
                    redact_url(source_url),
                    locked.last_received_at,
                    outcome.received_at,
                )
                return locked

            if pending_vouch_save:
                assert vouch_url is not None
                replacement_verified = (
                    outcome.vouch_verified_at is not None and outcome.verified_vouch_url == vouch_url
                )
                if locked.vouch_verified_at is not None and not replacement_verified:
                    # Preserve verification committed while Phase 1 was collecting.
                    logger.info(
                        "Preserving verified Vouch on row %s: submitted vouch_url=%r failed verification",
                        locked.pk,
                        redact_url(vouch_url),
                    )
                else:
                    # Either there was no prior verified Vouch (so accepting
                    # the new URL with a cleared timestamp is the previous
                    # behavior) or Phase 1 successfully verified the new URL
                    # and we can persist it together with the timestamp.
                    locked.vouch_url = vouch_url
                    locked.vouch_verified_at = outcome.vouch_verified_at
                    locked.save(using=using, update_fields=["vouch_url", "vouch_verified_at", "modified"])
            elif (
                outcome.vouch_verified_at is not None
                and outcome.verified_vouch_url is not None
                and locked.vouch_url == outcome.verified_vouch_url
                and locked.vouch_verified_at != outcome.vouch_verified_at
            ):
                # Apply the verification timestamp only if the row still holds
                # the URL we verified — a concurrent receive may have changed
                # ``vouch_url`` between Phase 1 and the row lock.
                locked.vouch_verified_at = outcome.vouch_verified_at
                locked.save(using=using, update_fields=["vouch_verified_at", "modified"])

            transaction.on_commit(log_outcome, using=using)
            self._apply_webmention_outcome(locked, outcome, source_url, target_url)

        return locked

    def _collect_webmention_outcome(  # noqa: C901
        self,
        webmention: Webmention,
        source_url: str,
        target_url: str,
    ) -> _WebmentionOutcome:
        """Run all IO/parsing for a Webmention and return the outcome to persist."""
        # Capture the watermark *before* any outbound IO. Using the start of
        # processing (rather than the time of fetch completion or exception
        # capture) ensures that a slow older receive cannot win the freshness
        # gate against a newer receive that already committed — even when the
        # older receive's failure surfaces only after a timeout.
        received_at = timezone.now()

        try:
            fetched = self._fetch_source(source_url)
            response = fetched.response

            if response.status_code == 410:
                return _WebmentionOutcome(
                    status="failed",
                    received_at=received_at,
                    log=("info", f"Source URL returned 410 Gone: {redact_url(source_url)}"),
                )

            if response.status_code != 200:
                return _WebmentionOutcome(
                    status="failed",
                    received_at=received_at,
                    log=(
                        "warning",
                        f"Failed to fetch source URL {redact_url(source_url)}: {response.status_code}",
                    ),
                )

            content_type = response.headers.get("content-type", "").lower()
            if not content_type.startswith("text/html"):
                return _WebmentionOutcome(
                    status="failed",
                    received_at=received_at,
                    log=("warning", f"Source URL is not HTML: {content_type}"),
                )

            source_html = response_text_with_limit(response, max_bytes=_webmention_fetch_max_bytes())

            # All work on the fetched document happens in a limited child
            # process; see ``indieweb.parse_isolation``.
            analysis = analyze_source(source_html, fetched.final_url, target_url)
            if not analysis.links_to_target:
                return _WebmentionOutcome(
                    status="failed",
                    received_at=received_at,
                    log=("warning", f"Target URL {redact_url(target_url)} not found in source"),
                )

            # ``fetched_at`` records when we observed the source content; it is
            # written to ``WebmentionSourceSnapshot`` and surfaces in salmention
            # diffs. Keep it close to the actual fetch return time (``now()``
            # right after fetch completion) so snapshots reflect when the
            # source was read, not when this receive arrived.
            fetched_at = timezone.now()

            # ``_apply_microformats`` mutates the in-memory ``webmention`` so that
            # downstream vouch and spam checks can read parsed fields off it.
            # We capture those mutations into ``parsed_fields`` so the persistence
            # phase can apply them to the freshly locked instance instead of the
            # stale one we loaded before phase 1.
            h_entry = self._apply_microformats(webmention, analysis.parsed, fetched.final_url, target_url, analysis)
            parsed_fields = self._snapshot_parsed_fields(webmention)

            vouch_allowed, vouch_verified_at = self._verify_vouch_for_webmention(webmention, source_url)
            if not vouch_allowed:
                return _WebmentionOutcome(
                    status="failed",
                    received_at=received_at,
                    log=(
                        "warning",
                        f"Vouch verification failed for webmention from {redact_url(source_url)}",
                    ),
                )
            # Bind the timestamp to the URL we actually verified so the
            # persistence phase can refuse to apply it if the row's
            # ``vouch_url`` has changed concurrently.
            verified_vouch_url = webmention.vouch_url if vouch_verified_at is not None else None

            spam_result: dict[str, Any] | None = None
            spam_checker = self._get_spam_checker()
            if spam_checker is not None:
                spam_result = _validated_spam_result(spam_checker.check(webmention))
                if spam_result["is_spam"]:
                    return _WebmentionOutcome(
                        status="spam",
                        received_at=received_at,
                        spam_result=spam_result,
                        vouch_verified_at=vouch_verified_at,
                        verified_vouch_url=verified_vouch_url,
                        log=("info", f"Webmention marked as spam: {redact_url(source_url)}"),
                    )

            previous_nested_identities = self._previous_nested_response_identities(webmention)
            nested_response_candidates = self._nested_response_candidates(
                h_entry or {}, fetched.final_url, analysis=analysis
            )
            self._reject_oversized_stored_data(h_entry or {}, parsed_fields, *nested_response_candidates)

            return _WebmentionOutcome(
                status="verified",
                received_at=received_at,
                parsed_fields=parsed_fields,
                vouch_verified_at=vouch_verified_at,
                verified_vouch_url=verified_vouch_url,
                spam_result=spam_result,
                source_html=source_html,
                final_url=fetched.final_url,
                fetched_at=fetched_at,
                h_entry=h_entry,
                nested_response_candidates=nested_response_candidates,
                previous_nested_identities=previous_nested_identities,
                log=("info", f"Successfully processed webmention from {redact_url(source_url)}"),
            )

        except _SpamScreeningError:
            return _WebmentionOutcome(
                status="failed",
                received_at=received_at,
                log=("error", "Webmention spam screening unavailable or invalid; retry after correcting the policy"),
            )
        except WebmentionParseCapacityError:
            # A busy host says nothing about the source; preserve any verified row.
            raise
        except (HTTPResponseTooLarge, WebmentionSourceRejected) as e:
            return self._over_limit_outcome(e, source_url, received_at)
        except Exception as e:
            return _WebmentionOutcome(
                status="failed",
                received_at=received_at,
                log=(
                    "error",
                    f"Error processing webmention from {redact_url(source_url)}: "
                    + ("transport error" if isinstance(e, httpx.HTTPError) else "unexpected error"),
                ),
            )

    def _over_limit_outcome(self, error: Exception, source_url: str, received_at: datetime) -> _WebmentionOutcome:
        """Return the failed outcome for a source that exceeded a fetch or processing limit."""
        if isinstance(error, HTTPResponseTooLarge):
            message = f"Fetched Webmention source exceeded size limit for {redact_url(source_url)}"
        else:
            # WebmentionSourceRejected carries a fixed reason phrase; other exception text is never logged.
            reason = str(error) if isinstance(error, WebmentionSourceRejected) else type(error).__name__
            message = f"Rejected Webmention from {redact_url(source_url)}: {reason}"
        return _WebmentionOutcome(status="failed", received_at=received_at, log=("warning", message))

    def _apply_webmention_outcome(
        self,
        webmention: Webmention,
        outcome: _WebmentionOutcome,
        source_url: str,
        target_url: str,
    ) -> None:
        """Persist a pre-computed outcome onto the locked Webmention instance.

        ``webmention`` is the freshly locked row. All saves use scoped
        ``update_fields`` so concurrent receives cannot have their unrelated
        field updates clobbered by a stale full save.
        """
        spam_check = webmention.spam_check_result or {}
        if webmention.status == "spam" and (
            spam_check.get("is_spam") is not True or spam_check.get("overruled_by_owner")
        ):
            # The site owner marked the row as spam, not the spam checker. No
            # result may lift that, not even a failure that a later success
            # would turn into "verified" again.
            webmention.verified_at = None
            webmention.last_received_at = outcome.received_at
            webmention.save(using=webmention._state.db, update_fields=["verified_at", "last_received_at", "modified"])
            return

        if outcome.status == "failed":
            self._mark_webmention_failed(webmention, last_received_at=outcome.received_at)
            return

        if outcome.status == "spam":
            webmention.spam_check_result = outcome.spam_result
            webmention.status = "spam"
            webmention.verified_at = None
            webmention.last_received_at = outcome.received_at
            webmention.save(
                using=webmention._state.db,
                update_fields=[
                    "spam_check_result",
                    "status",
                    "verified_at",
                    "last_received_at",
                    "modified",
                ],
            )
            webmention.refresh_from_db(using=webmention._state.db)
            return

        # Verified: copy parsed fields from the outcome onto the locked row,
        # save with scoped update_fields, then persist nested rows and snapshot,
        # then fire the signal post-commit.
        assert outcome.parsed_fields is not None
        assert outcome.fetched_at is not None
        assert outcome.source_html is not None
        assert outcome.final_url is not None
        assert outcome.nested_response_candidates is not None
        assert outcome.previous_nested_identities is not None

        update_fields = [
            "status",
            "verified_at",
            "last_received_at",
            "modified",
            *outcome.parsed_fields.keys(),
        ]
        for field_name, value in outcome.parsed_fields.items():
            setattr(webmention, field_name, value)
        if outcome.spam_result is not None:
            webmention.spam_check_result = outcome.spam_result
            update_fields.append("spam_check_result")
        webmention.status = "verified"
        webmention.verified_at = timezone.now()
        webmention.last_received_at = outcome.received_at
        webmention.save(using=webmention._state.db, update_fields=update_fields)

        self._sync_nested_responses_safely(
            webmention=webmention,
            candidates=outcome.nested_response_candidates,
            previous_identities=outcome.previous_nested_identities,
            seen_at=outcome.fetched_at,
        )
        self._store_source_snapshot_safely(
            webmention=webmention,
            raw_source_html=outcome.source_html,
            final_source_url=outcome.final_url,
            fetched_at=outcome.fetched_at,
            h_entry=outcome.h_entry,
        )

        sender_class = self.__class__
        transaction.on_commit(
            lambda: _notify_webmention_received(
                sender=sender_class,
                webmention=webmention,
                source_url=source_url,
                target_url=target_url,
            ),
            using=webmention._state.db,
            robust=True,
        )

    def _mark_webmention_failed(self, webmention: Webmention, last_received_at: datetime | None = None) -> None:
        """Mark a Webmention as failed without discarding previously parsed fields."""
        webmention.status = "failed"
        webmention.verified_at = None
        update_fields = ["status", "verified_at", "modified"]
        if last_received_at is not None:
            webmention.last_received_at = last_received_at
            update_fields.append("last_received_at")
        webmention.save(using=webmention._state.db, update_fields=update_fields)
        webmention.refresh_from_db(using=webmention._state.db)

    def _fetch_source(self, source_url: str) -> RedirectedResponse:
        """Fetch the source URL with explicit bounded redirect handling."""
        headers = {"User-Agent": outbound_user_agent()}
        injected = self._injected_client
        close_client = injected is None
        client = (
            injected
            if injected is not None
            else disable_client_cookies(httpx.Client(verify=True, trust_env=False, limits=SAFE_HTTP_DEFAULT_LIMITS))
        )
        resolver = default_address_resolver if close_client else None
        try:
            return stream_with_safe_redirects(
                client,
                "GET",
                source_url,
                headers=headers,
                max_bytes=_webmention_fetch_max_bytes(),
                resolver=resolver,
                timeout=SAFE_HTTP_DEFAULT_TIMEOUT,
                total_timeout=_webmention_fetch_total_timeout(),
            )
        finally:
            if close_client:
                client.close()

    def _fetch_vouch(self, vouch_url: str) -> RedirectedResponse:
        """Fetch a Vouch URL with the same bounded redirect policy as source fetches."""
        headers = {"User-Agent": outbound_user_agent()}
        injected = self._injected_client
        close_client = injected is None
        client = (
            injected
            if injected is not None
            else disable_client_cookies(httpx.Client(verify=True, trust_env=False, limits=SAFE_HTTP_DEFAULT_LIMITS))
        )
        resolver = default_address_resolver if close_client else None
        try:
            return stream_with_safe_redirects(
                client,
                "GET",
                vouch_url,
                headers=headers,
                max_bytes=_webmention_fetch_max_bytes(),
                resolver=resolver,
                timeout=SAFE_HTTP_DEFAULT_TIMEOUT,
                total_timeout=_webmention_fetch_total_timeout(),
            )
        finally:
            if close_client:
                client.close()

    def _verify_target_link(self, html_content: str, target_url: str) -> bool:
        """Verify in this process that the target URL is linked in ``html_content``.

        Only for HTML from a trusted origin: fetched sources are verified in
        the limited child process instead (``indieweb.parse_isolation``).
        """
        return _html_links_to_target(html_content, target_url)

    def _verify_vouch_for_webmention(self, webmention: Webmention, source_url: str) -> tuple[bool, datetime | None]:
        """Verify optional Vouch metadata.

        Returns ``(allowed, verified_at)``. ``allowed`` is False when the
        policy requires a Vouch but the submitted URL did not pass; in that
        case the caller should mark the Webmention as failed. ``verified_at``
        is the timestamp at which the Vouch URL was successfully verified, or
        ``None`` when no verification was performed (for example because the
        receiver policy disables verification or the Webmention has no Vouch).
        Persisting ``verified_at`` is the caller's responsibility so the write
        can happen under the row lock.
        """
        if not webmention.vouch_url:
            if getattr(settings, "INDIEWEB_WEBMENTION_VOUCH_REQUIRED", False):
                return False, None
            return True, None

        if not self._vouch_verification_enabled():
            return True, None

        if not self._vouch_url_trusted(webmention, source_url, webmention.vouch_url):
            return False, None

        fetched = self._fetch_vouch(webmention.vouch_url)
        response = fetched.response
        if not self._vouch_url_trusted(webmention, source_url, webmention.vouch_url, fetched.final_url):
            return False, None
        if response.status_code != 200:
            return False, None
        content_type = response.headers.get("content-type", "").lower()
        if not content_type.startswith("text/html"):
            return False, None
        try:
            vouch_html = response_text_with_limit(response, max_bytes=_webmention_fetch_max_bytes())
        except HTTPResponseTooLarge:
            return False, None
        if not vouch_links_to_source_domain(vouch_html, source_url):
            return False, None

        return True, timezone.now()

    def _vouch_verification_enabled(self) -> bool:
        """Return whether this deployment verifies submitted Vouch URLs."""
        return (
            getattr(settings, "INDIEWEB_WEBMENTION_VOUCH_REQUIRED", False)
            or getattr(settings, "INDIEWEB_WEBMENTION_VOUCH_TRUST_POLICY", None) is not None
            or bool(self._configured_vouch_trusted_domains())
        )

    def _get_vouch_trust_policy(self) -> Callable[..., bool] | None:
        """Load the optional configured Vouch trust-policy callable."""
        policy_path = getattr(settings, "INDIEWEB_WEBMENTION_VOUCH_TRUST_POLICY", None)
        if not policy_path:
            return None
        try:
            policy = import_string(policy_path)
        except Exception as exc:
            logger.error(
                f"Failed to load INDIEWEB_WEBMENTION_VOUCH_TRUST_POLICY {redact_state(str(policy_path))} "
                f"({type(exc).__name__})"
            )
            return cast("Callable[..., bool]", _reject_vouch_policy)
        if not callable(policy):
            logger.error(f"INDIEWEB_WEBMENTION_VOUCH_TRUST_POLICY {redact_state(str(policy_path))!r} is not callable")
            return _reject_vouch_policy
        return cast("Callable[..., bool]", policy)

    def _vouch_url_trusted(
        self,
        webmention: Webmention,
        source_url: str,
        vouch_url: str,
        final_vouch_url: str | None = None,
    ) -> bool:
        """Return whether the configured Vouch receiver policy trusts a voucher URL."""
        policy = self._get_vouch_trust_policy()
        if policy is not None:
            try:
                return bool(
                    policy(
                        webmention=webmention,
                        source_url=source_url,
                        target_url=webmention.target_url,
                        vouch_url=vouch_url,
                        final_vouch_url=final_vouch_url,
                    )
                )
            except Exception as exc:
                logger.error(
                    f"INDIEWEB_WEBMENTION_VOUCH_TRUST_POLICY raised for vouch_url={redact_url(vouch_url)!r} "
                    f"({type(exc).__name__})"
                )
                return False

        if not self._configured_vouch_trusted_domains():
            if getattr(settings, "INDIEWEB_WEBMENTION_VOUCH_REQUIRED", False):
                logger.warning(
                    "INDIEWEB_WEBMENTION_VOUCH_REQUIRED is enabled but no Vouch trust policy or trusted domains "
                    "are configured"
                )
            return False

        return self._vouch_domain_trusted(final_vouch_url or vouch_url)

    def _configured_vouch_trusted_domains(self) -> set[str]:
        """Return configured external domains that can be used by the default Vouch trust policy."""
        trusted_domains: set[str] = set()
        configured_value = getattr(settings, "INDIEWEB_WEBMENTION_VOUCH_TRUSTED_DOMAINS", None) or ()
        configured_domains = (configured_value,) if isinstance(configured_value, str) else configured_value
        for configured_domain in configured_domains:
            if isinstance(configured_domain, str):
                configured_url = configured_domain if "://" in configured_domain else f"https://{configured_domain}"
                normalized = _canonical_domain_for_vouch(configured_url)
                if normalized:
                    trusted_domains.add(normalized)
        return trusted_domains

    def _vouch_domain_trusted(self, url: str) -> bool:
        """Return whether a Vouch URL is on this site or an explicitly trusted domain."""
        domain = _canonical_domain_for_vouch(url)
        if domain is None:
            return False

        trusted_domains = self._configured_vouch_trusted_domains()
        if not trusted_domains:
            return False

        try:
            current_domain = _canonical_domain_for_vouch(f"https://{Site.objects.get_current().domain}")
            if current_domain:
                trusted_domains.add(current_domain)
        except Site.DoesNotExist:
            pass

        return domain in trusted_domains

    def _snapshot_parsed_fields(self, webmention: Webmention) -> dict[str, Any]:
        """Capture fields ``_apply_microformats`` writes for later application under lock."""
        return {
            "author_name": webmention.author_name,
            "author_url": webmention.author_url,
            "author_photo": webmention.author_photo,
            "content": webmention.content,
            "content_html": webmention.content_html,
            "published": webmention.published,
            "mention_type": webmention.mention_type,
        }

    def _apply_microformats(
        self,
        webmention: Webmention,
        parsed: dict[str, Any],
        base_url: str,
        target_url: str,
        analysis: SourceAnalysis | None = None,
    ) -> dict[str, Any] | None:
        """Copy the microformats2 data of a parsed source onto ``webmention``.

        ``parsed`` and ``analysis`` come from the isolated analysis of the
        fetched document. Returns the h-entry that mentions the target.
        """
        # Find h-entry that mentions the target
        h_entry = self._find_mentioning_entry(
            parsed, target_url, linking_content=None if analysis is None else analysis.linking_content
        )
        if not h_entry:
            # No microformats found, use defaults
            return None

        # Extract author information
        author = self._extract_author(h_entry, parsed, base_url)

        # Check if this is a local author
        author_url = author.get("url", "")
        local_profile = self._get_local_profile(author_url, source_url=base_url)

        if local_profile:
            # Use local profile data
            webmention.author_name = local_profile.name
            webmention.author_url = sanitize_remote_webmention_url(local_profile.url)
            webmention.author_photo = sanitize_remote_webmention_url(local_profile.photo_url)
        else:
            # Use parsed data
            for field_name, value in _author_fields(author).items():
                setattr(webmention, field_name, value)

        # Extract content
        content_data = self._extract_content(h_entry)
        webmention.content = content_data.get("text", "")
        webmention.content_html = self._sanitized_content_html(content_data.get("html", ""), analysis)

        # Extract published date
        published = self._extract_published(h_entry)
        if published:
            webmention.published = published

        # Determine mention type
        webmention.mention_type = self._determine_mention_type(h_entry, target_url)
        return h_entry

    def _sanitized_content_html(self, html: str, analysis: SourceAnalysis | None) -> str:
        """Return the sanitized form of extracted content HTML.

        For a fetched source the isolated analysis has sanitized the content
        and the result is looked up. Without an analysis the content is
        sanitized in this process, which is only acceptable for trusted HTML.
        """
        if analysis is None:
            return sanitize_webmention_html(html)
        return analysis.sanitized_html(html)

    def _reject_oversized_stored_data(self, h_entry: dict[str, Any], *stored_rows: dict[str, Any]) -> None:
        """Enforce ``INDIEWEB_WEBMENTION_MAX_STORED_BYTES`` on what a source would store.

        Counted are the h-entry of the source snapshot and every text and JSON
        value of the Webmention row and of the nested response rows that would
        be written. The same nested h-entry is stored with the snapshot and
        again with its own row, so the total can be a multiple of the parse
        result.
        """
        limit = _webmention_max_stored_bytes()
        total = _stored_value_bytes(h_entry)
        for row in stored_rows:
            total += sum(_stored_value_bytes(value) for value in row.values())
            if total > limit:
                break
        if total > limit:
            raise WebmentionSourceRejected("stored size limit")

    def _store_source_snapshot(
        self,
        *,
        webmention: Webmention,
        raw_source_html: str,
        final_source_url: str,
        fetched_at: datetime,
        h_entry: dict[str, Any] | None,
    ) -> None:
        """Persist the latest verified source snapshot for future Salmention comparison."""
        normalized_h_entry = self._normalize_snapshot_json(h_entry or {})
        nested_response_identities = self._nested_response_identities(h_entry or {}, final_source_url)
        WebmentionSourceSnapshot.objects.using(webmention._state.db).update_or_create(
            webmention=webmention,
            defaults={
                "raw_source_html": raw_source_html,
                "final_source_url": final_source_url,
                "content_digest": hashlib.sha256(raw_source_html.encode("utf-8")).hexdigest(),
                "fetched_at": fetched_at,
                "parsed_h_entry": normalized_h_entry,
                "nested_response_identities": nested_response_identities,
            },
        )

    def _store_source_snapshot_safely(
        self,
        *,
        webmention: Webmention,
        raw_source_html: str,
        final_source_url: str,
        fetched_at: datetime,
        h_entry: dict[str, Any] | None,
    ) -> None:
        """Store a source snapshot without changing parent verification on failure."""
        # Wrap in a savepoint so a DB error here is rolled back to this point
        # rather than poisoning the outer atomic block (which would discard the
        # parent's "verified" save).
        try:
            with transaction.atomic(using=webmention._state.db):
                self._store_source_snapshot(
                    webmention=webmention,
                    raw_source_html=raw_source_html,
                    final_source_url=final_source_url,
                    fetched_at=fetched_at,
                    h_entry=h_entry,
                )
        except Exception:
            # Log after the receive commits: a logging handler that writes to
            # the same database (or registers its own commit hooks) must not
            # roll back verification or block the received notification.
            webmention_pk = webmention.pk
            exc_info: Any = False
            # Preparing the redacted traceback must not break the receive either.
            with suppress(Exception):
                exc_info = exc_info_without_messages()

            def log_snapshot_failure() -> None:
                with suppress(Exception):
                    logger.error(
                        "Failed to store source snapshot for webmention %s",
                        webmention_pk,
                        exc_info=exc_info,
                    )

            with suppress(Exception):
                transaction.on_commit(log_snapshot_failure, using=webmention._state.db, robust=True)

    def _normalize_snapshot_json(self, value: dict[str, Any]) -> dict[str, Any]:
        """Return a JSON-safe parsed snapshot without mutating the parser result."""
        return cast("dict[str, Any]", json.loads(json.dumps(value, sort_keys=True, default=str)))

    def _previous_nested_response_identities(self, webmention: Webmention) -> set[str]:
        """Return nested identities from the previous successful source snapshot."""
        try:
            values = (
                WebmentionSourceSnapshot.objects.using(webmention._state.db)
                .get(webmention=webmention)
                .nested_response_identities
            )
        except WebmentionSourceSnapshot.DoesNotExist:
            return set()
        if not isinstance(values, list):
            return set()
        return {value for value in values if isinstance(value, str)}

    def _nested_response_candidates(
        self,
        h_entry: dict[str, Any],
        base_url: str,
        *,
        analysis: SourceAnalysis | None = None,
    ) -> list[dict[str, Any]]:
        """Extract stable nested response rows from a parsed parent h-entry."""
        candidates: list[dict[str, Any]] = []
        seen_identities: set[str] = set()
        for nested_entry in self._nested_h_entries(h_entry):
            identity = self._nested_response_identity(nested_entry, base_url)
            if not identity or identity in seen_identities:
                continue
            seen_identities.add(identity)
            normalized_entry = self._normalize_snapshot_json(nested_entry)
            author = self._extract_nested_response_author(nested_entry, base_url)
            content = self._extract_content(nested_entry)
            response_url = self._nested_response_url(nested_entry, base_url)
            candidates.append(
                {
                    "identity": identity,
                    "response_url": response_url,
                    **_author_fields(author),
                    "content": content.get("text", ""),
                    "content_html": self._sanitized_content_html(content.get("html", ""), analysis),
                    "published": self._extract_published(nested_entry),
                    "mention_type": self._determine_mention_type(nested_entry, base_url),
                    "parsed_h_entry": normalized_entry,
                    "content_digest": self._nested_response_digest(normalized_entry),
                }
            )
        return candidates

    def _extract_nested_response_author(self, h_entry: dict[str, Any], base_url: str) -> dict[str, str]:
        """Extract explicit child author data without falling back to the parent page author."""
        properties = h_entry.get("properties", {})
        if not isinstance(properties, dict):
            return {}
        author_data = properties.get("author", [])
        if not author_data:
            return {}
        author = author_data[0] if isinstance(author_data, list) else author_data
        return self._extract_nested_explicit_author(author, base_url)

    def _extract_nested_explicit_author(self, author: str | dict[str, Any], base_url: str) -> dict[str, str]:
        """Extract explicit child author data without document-level h-card fallbacks."""
        if isinstance(author, str):
            if self._is_author_url_reference(author):
                resolved_author_url = _resolve_author_url(base_url, author)
                if not resolved_author_url:
                    return {}
                return {"url": resolved_author_url, "name": resolved_author_url, "photo": ""}
            return {"name": author}

        if isinstance(author, dict):
            author_props = author.get("properties", {}) if "properties" in author else author
            if isinstance(author_props, dict):
                return self._extract_author_properties(author_props, base_url)

        return {}

    def _nested_response_url(self, h_entry: dict[str, Any], base_url: str) -> str:
        """Return the best URL for a nested response when one is available."""
        properties = h_entry.get("properties", {})
        if not isinstance(properties, dict):
            return ""
        # The display URL prefers u-url even when the stable identity prefers uid.
        response_url = (
            self._first_url_identity(properties.get("url"), base_url)
            or self._first_url_identity(properties.get("uid"), base_url)
            or ""
        )
        return response_url if len(response_url) <= MAX_NESTED_RESPONSE_IDENTITY_LENGTH else ""

    def _nested_response_digest(self, normalized_entry: dict[str, Any]) -> str:
        """Return a digest for change detection on a normalized nested h-entry."""
        return hashlib.sha256(json.dumps(normalized_entry, sort_keys=True).encode("utf-8")).hexdigest()

    def _sync_nested_responses_safely(
        self,
        *,
        webmention: Webmention,
        candidates: list[dict[str, Any]],
        previous_identities: set[str],
        seen_at: datetime,
    ) -> None:
        """Persist child responses without changing parent verification on failure."""
        # Savepoint so a DB error here does not discard the parent's verified
        # save when this runs inside the outer atomic block.
        try:
            with transaction.atomic(using=webmention._state.db):
                self._sync_nested_responses(
                    webmention=webmention,
                    candidates=candidates,
                    previous_identities=previous_identities,
                    seen_at=seen_at,
                )
        except Exception:
            # The child savepoint has rolled back. A broken log sink must
            # leave the parent free to commit and send its notification.
            with suppress(Exception):
                logger.error(
                    "Failed to sync nested responses for webmention %s",
                    webmention.pk,
                    exc_info=exc_info_without_messages(),
                )

    def _sync_nested_responses(
        self,
        *,
        webmention: Webmention,
        candidates: list[dict[str, Any]],
        previous_identities: set[str],
        seen_at: datetime,
    ) -> None:
        """Create, update, and retire child responses for the latest verified parent source."""
        candidates = [
            validated
            for candidate in candidates
            if (validated := self._validated_nested_candidate(webmention, candidate)) is not None
        ]
        current_identities = {candidate["identity"] for candidate in candidates}
        newly_discovered_identities = current_identities - previous_identities
        # The current slice upserts all stable current children; the previous snapshot comparison is kept explicit
        # so later notification/rendering work can distinguish newly discovered nested responses.
        if newly_discovered_identities:
            logger.debug(
                "Discovered %d new nested responses for webmention %s",
                len(newly_discovered_identities),
                webmention.pk,
            )

        # Parent processing holds its row lock and the caller's savepoint covers
        # the whole sync. Deduplicate before bulk writes (last candidate wins).
        by_identity = {candidate["identity"]: candidate for candidate in candidates}
        existing = {
            child.identity: child
            for child in WebmentionNestedResponse.objects.using(webmention._state.db)
            .filter(webmention=webmention, identity__in=current_identities)
            .only("identity")
        }
        presentation_fields = (
            "response_url",
            "author_name",
            "author_url",
            "author_photo",
            "content",
            "content_html",
            "published",
            "mention_type",
            "parsed_h_entry",
            "content_digest",
        )
        creates = []
        updates = []
        modified = timezone.now()
        for identity, candidate in by_identity.items():
            child = existing.get(identity)
            if child is None:
                child = WebmentionNestedResponse(webmention=webmention, identity=identity, first_seen_at=seen_at)
                creates.append(child)
            else:
                updates.append(child)
            for field in presentation_fields:
                setattr(child, field, candidate[field])
            child.status = "verified"
            child.last_seen_at = child.verified_at = seen_at
            child.modified = modified
        if creates:
            WebmentionNestedResponse.objects.using(webmention._state.db).bulk_create(creates, batch_size=25)
        if updates:
            WebmentionNestedResponse.objects.using(webmention._state.db).bulk_update(
                updates,
                [*presentation_fields, "status", "last_seen_at", "verified_at", "modified"],
                batch_size=25,
            )

        # QuerySet.update() does not run auto_now, so modified is set explicitly for retired rows.
        WebmentionNestedResponse.objects.using(webmention._state.db).filter(webmention=webmention).exclude(
            identity__in=current_identities
        ).exclude(status="missing").update(status="missing", verified_at=None, modified=timezone.now())

    def _validated_nested_candidate(self, webmention: Webmention, candidate: dict[str, Any]) -> dict[str, Any] | None:
        """Apply the model's URL validators at the ingest boundary.

        ``bulk_create`` and ``bulk_update`` do not run model validation. A candidate
        whose ``identity`` fails is dropped; an invalid optional URL is blanked.
        """
        instance = WebmentionNestedResponse(**{field: candidate[field] for field in _NESTED_RESPONSE_URL_FIELDS})
        exclude = [
            field.name
            for field in WebmentionNestedResponse._meta.fields
            if field.name not in _NESTED_RESPONSE_URL_FIELDS
        ]
        try:
            instance.full_clean(exclude=exclude, validate_unique=False, validate_constraints=False)
        except ValidationError as exc:
            invalid_fields = sorted(exc.message_dict)
            if "identity" in invalid_fields:
                logger.warning(f"Dropped nested response with invalid identity for webmention {webmention.pk}")
                return None
            logger.warning(
                f"Blanked invalid nested response fields {', '.join(invalid_fields)} for webmention {webmention.pk}"
            )
            return {**candidate, **dict.fromkeys(invalid_fields, "")}
        return candidate

    def _nested_response_identities(self, h_entry: dict[str, Any], base_url: str) -> list[str]:
        """Collect stable identities for nested h-entry items inside the parent h-entry."""
        identities: set[str] = set()
        for nested_entry in self._nested_h_entries(h_entry):
            identity = self._nested_response_identity(nested_entry, base_url)
            if identity:
                identities.add(identity)
        return sorted(identities)

    def _nested_h_entries(self, item: dict[str, Any]) -> list[dict[str, Any]]:
        """Return h-entry descendants of a parsed microformats item, excluding the item itself."""
        nested_entries: list[dict[str, Any]] = []
        max_depth = _webmention_nested_max_depth()
        max_candidates = _webmention_nested_max_candidates()

        def visit(candidate: dict[str, Any], depth: int) -> None:
            if depth >= max_depth or len(nested_entries) >= max_candidates:
                return
            for child in candidate.get("children", []):
                if not isinstance(child, dict):
                    continue
                if "h-entry" in child.get("type", []):
                    nested_entries.append(child)
                    if len(nested_entries) >= max_candidates:
                        return
                visit(child, depth + 1)
                if len(nested_entries) >= max_candidates:
                    return

        visit(item, 0)
        return nested_entries

    def _nested_response_identity(self, h_entry: dict[str, Any], base_url: str) -> str | None:
        """Return the preferred stable identity for a nested h-entry."""
        properties = h_entry.get("properties", {})
        if isinstance(properties, dict):
            for prop in ("uid", "url"):
                identity = self._first_url_identity(properties.get(prop), base_url)
                if self._valid_nested_response_identity(identity):
                    return identity

        element_id = h_entry.get("id")
        if isinstance(element_id, str) and element_id:
            identity = urljoin(base_url, f"#{element_id}")
            if self._valid_nested_response_identity(identity):
                return identity
        return None

    def _valid_nested_response_identity(self, identity: str | None) -> bool:
        """Return whether an extracted nested response identity can be stored."""
        return bool(identity and len(identity) <= MAX_NESTED_RESPONSE_IDENTITY_LENGTH)

    def _first_url_identity(self, values: Any, base_url: str) -> str | None:
        """Return the first HTTP(S) URL identity from a microformats property value."""
        candidates = values if isinstance(values, list) else [values]
        for candidate in candidates:
            if isinstance(candidate, dict):
                candidate = candidate.get("value")
            if not isinstance(candidate, str) or not candidate:
                continue
            try:
                resolved = urljoin(base_url, candidate)
                parsed = urlparse(resolved)
            except ValueError:
                # A malformed child URL must not discard its parent or siblings.
                continue
            if parsed.scheme in ("http", "https") and parsed.netloc:
                return resolved
        return None

    def _find_mentioning_entry(
        self,
        parsed: dict[str, Any],
        target_url: str,
        *,
        linking_content: frozenset[str] | None = None,
    ) -> dict[str, Any] | None:
        """
        Find the h-entry that mentions the target URL.

        Recursively searches through items and their children to handle nested structures.
        """
        items = parsed.get("items", [])
        # First pass: look for h-entry that explicitly mentions the target
        result = self._search_for_mentioning_entry(items, target_url, linking_content=linking_content)
        if result:
            return result

        # Second pass: return the first h-entry found (fallback)
        return self._search_for_any_h_entry(items)

    def _search_for_mentioning_entry(
        self,
        items: list[dict[str, Any]],
        target_url: str,
        *,
        linking_content: frozenset[str] | None = None,
    ) -> dict[str, Any] | None:
        """Recursively search for an h-entry that mentions the target URL."""
        max_depth = _webmention_nested_max_depth()
        max_items = _webmention_search_max_items()
        searched = 0
        stack = [(item, 0) for item in reversed(items) if isinstance(item, dict)]

        while stack and searched < max_items:
            item, depth = stack.pop()
            searched += 1
            if "h-entry" in item.get("type", []):
                # Check if this entry mentions the target
                properties = item.get("properties", {})

                # Check various properties for the target URL
                for prop in ["in-reply-to", "like-of", "repost-of", "bookmark-of", "mention-of"]:
                    if self._property_links_to_target(properties, prop, target_url):
                        return item

                # Check content for the URL
                content = properties.get("content", [])
                for c in content:
                    if isinstance(c, dict) and self._content_links_to_target(
                        c, target_url, linking_content=linking_content
                    ):
                        return item

            if depth >= max_depth:
                continue
            children = item.get("children", [])
            stack.extend((child, depth + 1) for child in reversed(children) if isinstance(child, dict))

        return None

    def _property_links_to_target(self, properties: dict[str, Any], prop: str, target_url: str) -> bool:
        """Return whether a microformats URL property matches the target."""
        values = properties.get(prop, [])
        if not isinstance(values, list):
            values = [values]
        for value in values:
            if isinstance(value, str) and _urls_match(value, target_url):
                return True
            if isinstance(value, dict):
                candidate = value.get("value")
                if isinstance(candidate, str) and _urls_match(candidate, target_url):
                    return True
        return False

    def _content_links_to_target(
        self,
        content: dict[str, Any],
        target_url: str,
        *,
        linking_content: frozenset[str] | None = None,
    ) -> bool:
        """Return whether parsed microformats content links to the target.

        For a fetched source the answer was computed by the isolated analysis
        and is looked up in ``linking_content``. Without it the content is
        parsed in this process, which is only acceptable for trusted HTML.
        """
        html = content.get("html")
        if not isinstance(html, str):
            return False
        if linking_content is not None:
            return content_html_digest(html) in linking_content
        return _html_links_to_target(html, target_url)

    def _text_links_to_target(self, value: str, target_url: str) -> bool:
        """Return whether a plain-text URL token matches the target.

        Do not use this as standalone source-link proof; Webmention source
        verification requires a rendered link in the source page.
        """
        if _urls_match(value, target_url):
            return True
        for token in value.split():
            candidate = _strip_plain_text_url_punctuation(token)
            if _urls_match(candidate, target_url):
                return True
        return False

    def _search_for_any_h_entry(self, items: list[dict[str, Any]]) -> dict[str, Any] | None:
        """Iteratively search for any h-entry (fallback)."""
        max_depth = _webmention_nested_max_depth()
        max_items = _webmention_search_max_items()
        stack: list[tuple[dict[str, Any], int]] = [(item, 0) for item in reversed(items) if isinstance(item, dict)]
        visited = 0
        while stack and visited < max_items:
            item, depth = stack.pop()
            visited += 1
            if "h-entry" in item.get("type", []):
                return item
            if depth >= max_depth:
                continue
            children = item.get("children", [])
            stack.extend((child, depth + 1) for child in reversed(children) if isinstance(child, dict))
        return None

    def _find_h_card_by_url(self, parsed: dict[str, Any], url: str) -> dict[str, Any] | None:
        """
        Find an h-card in the parsed data that has a matching URL.

        Recursively searches through items and their children to handle nested structures
        like h-feeds containing h-entries with nested h-cards.
        """
        items = parsed.get("items", [])
        return self._search_items_for_h_card(items, url)

    def _search_items_for_h_card(self, items: list[dict[str, Any]], url: str) -> dict[str, Any] | None:
        """Iteratively search through items and their children for a matching h-card."""
        max_depth = _webmention_nested_max_depth()
        max_items = _webmention_search_max_items()
        stack: list[tuple[dict[str, Any], int]] = [(item, 0) for item in reversed(items) if isinstance(item, dict)]
        visited = 0
        while stack and visited < max_items:
            item, depth = stack.pop()
            visited += 1
            if "h-card" in item.get("type", []):
                properties = item.get("properties", {})
                urls = properties.get("url", [])
                if not isinstance(urls, list):
                    urls = [urls]
                for candidate_url in urls:
                    if isinstance(candidate_url, str) and _urls_match(candidate_url, url):
                        return item
            if depth >= max_depth:
                continue
            children = item.get("children", [])
            stack.extend((child, depth + 1) for child in reversed(children) if isinstance(child, dict))
        return None

    def _find_h_card_by_author_reference(
        self, parsed: dict[str, Any], author_url: str, base_url: str
    ) -> dict[str, Any] | None:
        """Find an h-card referenced by an author URL or same-document fragment."""
        resolved_url = _resolve_author_url(base_url, author_url)
        if not resolved_url:
            return None
        parsed_url = urlparse(resolved_url)

        # A fragment only names an element of this page when the reference
        # identifies the fetched document itself; ``/about#author`` names an
        # element of another document and must not match a local ``id``.
        if parsed_url.fragment and _urls_match(urldefrag(resolved_url).url, urldefrag(base_url).url):
            h_card = self._find_h_card_by_id(parsed, parsed_url.fragment)
            if h_card:
                return h_card

        return self._find_h_card_by_url(parsed, resolved_url)

    def _find_h_card_by_id(self, parsed: dict[str, Any], element_id: str) -> dict[str, Any] | None:
        """Find an h-card by its parsed HTML id."""
        items = parsed.get("items", [])
        return self._search_items_for_h_card_id(items, element_id)

    def _search_items_for_h_card_id(self, items: list[dict[str, Any]], element_id: str) -> dict[str, Any] | None:
        """Iteratively search through items and their children for an h-card with a matching id."""
        max_depth = _webmention_nested_max_depth()
        max_items = _webmention_search_max_items()
        stack: list[tuple[dict[str, Any], int]] = [(item, 0) for item in reversed(items) if isinstance(item, dict)]
        visited = 0
        while stack and visited < max_items:
            item, depth = stack.pop()
            visited += 1
            if "h-card" in item.get("type", []) and item.get("id") == element_id:
                return item
            if depth >= max_depth:
                continue
            children = item.get("children", [])
            stack.extend((child, depth + 1) for child in reversed(children) if isinstance(child, dict))
        return None

    def _extract_author(self, h_entry: dict[str, Any], parsed: dict[str, Any], base_url: str) -> dict[str, str]:
        """
        Extract author information from h-entry.

        Implements the receive-side local/same-page portion of the microformats2 authorship algorithm:
        - Extracts author from nested h-card in author property
        - Resolves author URL references to h-cards on the same page
        - Uses rel=author references to h-cards already parsed from the page
        - Falls back to a single unambiguous page-level h-card when no explicit author exists
        - Falls back to using URL as name if no h-card found

        Does NOT currently implement:
        - Fetching remote author URLs

        See: https://indieweb.org/authorship
        """
        properties = h_entry.get("properties", {})
        author_data = properties.get("author", [])

        if author_data:
            author = author_data[0] if isinstance(author_data, list) else author_data
            return self._extract_explicit_author(author, parsed, base_url)

        rel_author = self._find_author_from_rel_author(parsed, base_url)
        if rel_author:
            return rel_author

        return self._find_page_h_card_author(parsed, base_url)

    def _extract_explicit_author(
        self, author: str | dict[str, Any], parsed: dict[str, Any], base_url: str
    ) -> dict[str, str]:
        """Extract author data from an h-entry author property."""
        if isinstance(author, str):
            if self._is_author_url_reference(author):
                h_card = self._find_h_card_by_author_reference(parsed, author, base_url)
                if h_card:
                    return self._extract_h_card_author(h_card, base_url)
                # If no h-card found, use URL as both url and name (fallback to previous behavior)
                # This ensures something is visible to users even when the h-card is missing
                resolved_author_url = _resolve_author_url(base_url, author)
                if not resolved_author_url:
                    return {}
                return {"url": resolved_author_url, "name": resolved_author_url, "photo": ""}
            # Otherwise, it's a plain text name
            return {"name": author}

        # If author is an h-card
        if isinstance(author, dict):
            # Check if it's a microformat object with properties
            if "properties" in author:
                author_props = author.get("properties", {})
            else:
                # Might be a simplified format
                author_props = author

            return self._extract_author_properties(author_props, base_url)

        return {}

    def _is_author_url_reference(self, value: str) -> bool:
        """Return whether a string author value should be treated as a URL reference."""
        if value.startswith(("/", "./", "../", "#")):
            return True
        try:
            parsed = urlparse(value)
        except ValueError:
            # Malformed URL syntax (for example an unbalanced IPv6 bracket) is
            # still a URL reference; it must not become a display name.
            return True
        return parsed.scheme in ("http", "https")

    def _find_author_from_rel_author(self, parsed: dict[str, Any], base_url: str) -> dict[str, str]:
        """Resolve rel=author links to h-cards already present in the parsed source document."""
        rels = parsed.get("rels", {})
        author_urls = rels.get("author", [])
        if not isinstance(author_urls, list):
            author_urls = [author_urls]

        for author_url in author_urls:
            if not isinstance(author_url, str):
                continue
            h_card = self._find_h_card_by_author_reference(parsed, author_url, base_url)
            if h_card:
                return self._extract_h_card_author(h_card, base_url)

        return {}

    def _find_page_h_card_author(self, parsed: dict[str, Any], base_url: str) -> dict[str, str]:
        """Use a single page-level h-card as a conservative fallback author."""
        h_cards = self._find_page_level_h_cards(parsed)
        if len(h_cards) != 1:
            return {}
        return self._extract_h_card_author(h_cards[0], base_url)

    def _find_page_level_h_cards(self, parsed: dict[str, Any]) -> list[dict[str, Any]]:
        """Find h-cards outside h-entry items for page-level authorship fallback."""
        items = parsed.get("items", [])
        return self._collect_page_level_h_cards(items)

    def _collect_page_level_h_cards(
        self, items: list[dict[str, Any]], inside_h_entry: bool = False
    ) -> list[dict[str, Any]]:
        """Iteratively collect h-cards that are not descendants of an h-entry."""
        max_depth = _webmention_nested_max_depth()
        max_items = _webmention_search_max_items()
        h_cards: list[dict[str, Any]] = []
        stack: list[tuple[dict[str, Any], int, bool]] = [
            (item, 0, inside_h_entry) for item in reversed(items) if isinstance(item, dict)
        ]
        visited = 0
        while stack and visited < max_items:
            item, depth, current_inside = stack.pop()
            visited += 1
            item_types = item.get("type", [])
            item_inside_h_entry = current_inside or "h-entry" in item_types
            if "h-card" in item_types and not item_inside_h_entry:
                h_cards.append(item)
            if depth >= max_depth:
                continue
            children = item.get("children", [])
            stack.extend(
                (child, depth + 1, item_inside_h_entry) for child in reversed(children) if isinstance(child, dict)
            )
        return h_cards

    def _extract_h_card_author(self, h_card: dict[str, Any], base_url: str) -> dict[str, str]:
        """Extract normalized author fields from an h-card item."""
        return self._extract_author_properties(h_card.get("properties", {}), base_url)

    def _extract_author_properties(self, properties: dict[str, Any], base_url: str) -> dict[str, str]:
        """Extract author properties and resolve relative URL fields."""
        result = {
            "name": self._get_first_property(properties, "name"),
            "url": self._get_first_property(properties, "url"),
            "photo": self._get_first_property(properties, "photo"),
        }

        if result["url"]:
            result["url"] = _resolve_author_url(base_url, result["url"])
        if result["photo"]:
            result["photo"] = _resolve_author_url(base_url, result["photo"])

        return result

    def _extract_content(self, h_entry: dict[str, Any]) -> dict[str, str]:
        """Extract content from h-entry."""
        return extract_entry_content(h_entry)

    def _extract_published(self, h_entry: dict[str, Any]) -> datetime | None:
        """Extract published date from h-entry."""
        properties = h_entry.get("properties", {})
        published = self._get_first_property(properties, "published")

        if published:
            try:
                # Parse ISO format datetime
                if isinstance(published, str):
                    published = published.strip()
                    # Handle timezone-aware datetime strings
                    if published.endswith("Z"):
                        published = published[:-1] + "+00:00"
                    else:
                        published = ISO8601_OFFSET_WITHOUT_COLON_RE.sub(r"\1:\2", published)
                    parsed_published = datetime.fromisoformat(published)
                    if not _published_instant_is_representable(parsed_published):
                        logger.warning(f"Dropped unrepresentable published date ({text_fingerprint(str(published))})")
                        return None
                    return parsed_published
            except ValueError:
                logger.warning(f"Failed to parse published date ({text_fingerprint(str(published))})")

        return None

    def _determine_mention_type(self, h_entry: dict[str, Any], target_url: str) -> str:
        """Determine the type of mention."""
        properties = h_entry.get("properties", {})

        # Check for specific mention types
        if self._property_links_to_target(properties, "in-reply-to", target_url):
            return "reply"
        elif self._property_links_to_target(properties, "like-of", target_url):
            return "like"
        elif self._property_links_to_target(properties, "repost-of", target_url):
            return "repost"
        elif self._property_links_to_target(properties, "bookmark-of", target_url):
            return "mention"  # Treat bookmarks as mentions for now

        # Default to generic mention
        return "mention"

    def _get_first_property(self, properties: dict[str, Any], key: str) -> str:
        """Get the first value of a property."""
        return first_property_value(properties, key)

    def _get_local_profile(self, author_url: str, *, source_url: str | None = None) -> Profile | None:
        """Return a local profile only when a local source page claimed it.

        Remote Webmention source pages are attacker-controlled. They may claim
        a local ``u-url`` in their author h-card, so local profile data is only
        trusted as an override when the source document itself is hosted on the
        current Django ``Site`` domain. Stored profile URLs are matched by
        :func:`_lookup_profile_by_canonical_url`.
        """
        if not author_url:
            return None

        try:
            current_site = Site.objects.get_current()
            current_domain = _canonical_domain_for_vouch(f"https://{current_site.domain}")
            if current_domain is None:
                return None

            if source_url is None or _canonical_domain_for_vouch(source_url) != current_domain:
                return None

            # The author URL must also be on the current site; hosts compare
            # like profile URLs (IDNA, default port), with ``www.`` ignored.
            # ``Site.domain`` has no scheme, so either scheme's default port
            # may be dropped from it.
            author_key = _canonical_profile_url(author_url)
            site_hosts = {
                _profile_url_site_host(key)
                for key in (
                    _canonical_profile_url(f"https://{current_site.domain}"),
                    _canonical_profile_url(f"http://{current_site.domain}"),
                )
                if key is not None
            }
            if author_key is None or _profile_url_site_host(author_key) not in site_hosts:
                return None
        except Site.DoesNotExist:
            return None

        return _lookup_profile_by_canonical_url(author_url, author_key)


def _published_instant_is_representable(value: datetime) -> bool:
    """Return whether ``value`` can be stored and later shown in any time zone.

    A well-formed offset timestamp near ``datetime.min``/``datetime.max`` can
    parse but fall outside the calendar once shifted to UTC, which makes the
    database write raise ``OverflowError``; a UTC instant right at the edge can
    still overflow when a template converts it to a local zone. Instants within
    one day of either edge are therefore rejected (real UTC offsets stay below
    a day). Naive values keep their existing interpretation: with ``USE_TZ``
    Django reads them in the default time zone, so they are checked in that
    zone and returned unchanged.
    """
    try:
        if timezone.is_naive(value):
            if not settings.USE_TZ:
                return True
            value = value.replace(tzinfo=timezone.get_default_timezone())
        instant = value.astimezone(UTC).replace(tzinfo=None)
    except (OverflowError, ValueError):
        return False
    return PUBLISHED_INSTANT_MIN <= instant <= PUBLISHED_INSTANT_MAX


def _resolve_author_url(base_url: str, value: str) -> str:
    """Resolve an author URL or photo against ``base_url``, or return ``""`` if it is malformed.

    Remote author values are attacker-controlled; malformed syntax such as an
    unbalanced IPv6 bracket makes :func:`urllib.parse.urljoin` raise
    ``ValueError``. Such a value is dropped so the remaining author fields, the
    response that carries it and its siblings are still processed.
    """
    try:
        resolved = urljoin(base_url, value)
        parsed = urlparse(resolved)
        # Accessing hostname/port validates bracketed hosts and port numbers.
        _ = parsed.hostname
        _ = parsed.port
    except ValueError:
        return ""
    return resolved


def _canonical_profile_url(value: str) -> str | None:
    """Return a comparison key for a profile URL, or ``None`` if it is not one.

    Scheme and host are lowercased, the host is IDNA-encoded, a default port
    (``:80`` for ``http``, ``:443`` for ``https``) is dropped and a trailing
    slash on the path is ignored, so ``https://Example.COM:443/me/`` and
    ``https://example.com/me`` give the same key. Path case, query and fragment
    are kept as they are, and ``www.`` is not stripped: two URLs that may name
    different pages never share a key.
    """
    try:
        parsed = urlparse(value.strip())
        host = parsed.hostname
        port = parsed.port
    except (ValueError, AttributeError):
        return None
    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https") or not host or "@" in parsed.netloc:
        return None
    try:
        host = host.encode("idna").decode("ascii").lower()
    except UnicodeError:
        host = host.lower()
    if ":" in host:
        host = f"[{host}]"
    default_port = 443 if scheme == "https" else 80
    netloc = host if port is None or port == default_port else f"{host}:{port}"
    path = parsed.path.rstrip("/")
    return urlunparse((scheme, netloc, path, parsed.params, parsed.query, parsed.fragment))


def _profile_url_site_host(key: str) -> str:
    """Return the host of a :func:`_canonical_profile_url` key without ``www.``, for the same-site check."""
    netloc = urlparse(key).netloc
    return netloc[4:] if netloc.startswith("www.") else netloc


def _lookup_profile_by_canonical_url(author_url: str, author_key: str) -> Profile | None:
    """Return the one local profile whose ``url`` matches ``author_url``.

    A unique exact match wins. Otherwise stored URLs are compared by
    :func:`_canonical_profile_url` in Python, so no migration or indexed field
    is needed; this streams URLs until the second match (or the catalog ends). When more
    than one profile matches, nothing is returned and the parsed author data is
    used instead, so an ambiguous match never picks a profile at random.
    """
    exact = list(Profile.objects.filter(url=author_url).order_by("pk")[:2])
    if len(exact) == 1:
        return exact[0]

    match = None
    candidates = Profile.objects.exclude(url="").order_by("pk").values_list("pk", "url")
    for pk, url in candidates.iterator(chunk_size=500):
        if _canonical_profile_url(url) != author_key:
            continue
        if match is not None:
            logger.warning(
                "Ignoring local profile override: at least 2 profiles match author URL %s", redact_url(author_url)
            )
            return None
        match = pk
    return Profile.objects.filter(pk=match).first() if match is not None else None


def process_queued_webmention(webmention_id: int, *, client: httpx.Client | None = None) -> Webmention:
    """Process an existing queued Webmention row.

    Queue integrations can call this helper from their worker process after the
    receive endpoint has created or reused a pending ``Webmention`` row.

    The optional ``client`` keyword forwards an injected ``httpx.Client`` to
    the underlying :class:`WebmentionProcessor`; see its ``__init__`` for the
    safety semantics (intended for tests).
    """
    # Keep both admission and settlement on this row and writer, even if the
    # pair is recreated or routing changes while the worker is processing it.
    using = router.db_for_write(Webmention)
    webmention = Webmention.objects.using(using).get(pk=webmention_id)
    return WebmentionProcessor(client=client)._process_admitted_webmention(
        webmention, webmention.source_url, webmention.target_url, using=using
    )
