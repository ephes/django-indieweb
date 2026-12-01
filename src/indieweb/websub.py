"""WebSub publisher and subscriber helpers."""

from __future__ import annotations

import hashlib
import hmac
import inspect
import logging
import math
import re
import string
import uuid
import warnings
from collections.abc import Iterable, Iterator, Mapping
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from itertools import islice
from typing import Any
from urllib.parse import urlparse

import httpx
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.db import DatabaseError, IntegrityError, connections, router, transaction
from django.db.models import Case, F, Field, Q, QuerySet, Value, When
from django.http import HttpResponseBase
from django.utils import timezone
from django.utils.module_loading import import_string

from .http_client import (
    SAFE_HTTP_DEFAULT_LIMITS,
    HTTPResponseTooLarge,
    UnsafeHTTPUrlError,
    WebmentionRedirectError,
    default_address_resolver,
    disable_client_cookies,
    outbound_user_agent,
    request_with_safe_redirects,
    validate_safe_http_url,
)
from .log_redaction import exc_info_without_messages, redact_url, text_fingerprint
from .models import (
    WEBSUB_SECRET_ENCRYPTED_PREFIX,
    WebSubAcceptedDelivery,
    WebSubDeliveryAttempt,
    WebSubSecretDecryptionError,
    WebSubSubscription,
)

logger = logging.getLogger(__name__)

DEFAULT_WEBSUB_TIMEOUT = 10.0
MAX_WEBSUB_TIMEOUT = 24 * 60 * 60
MAX_WEBSUB_CONFIGURED_HUBS = 16
MAX_WEBSUB_INTEGER = 2**31 - 1
DEFAULT_WEBSUB_DELIVERY_MAX_BYTES = 1024 * 1024
DEFAULT_WEBSUB_HUB_RESPONSE_MAX_BYTES = 256 * 1024
DEFAULT_WEBSUB_DELIVERY_REPLAY_WINDOW_SECONDS = 300
DEFAULT_WEBSUB_DELIVERY_REPLAY_HISTORY_MAX = 64
DEFAULT_WEBSUB_MIN_LEASE_SECONDS = 5 * 60
DEFAULT_WEBSUB_MAX_LEASE_SECONDS = 30 * 24 * 60 * 60
WEBSUB_LEASE_BOUNDS_FLOOR_SECONDS = 60
WEBSUB_LEASE_BOUNDS_CEILING_SECONDS = 90 * 24 * 60 * 60
WEBSUB_SECRET_MIN_BYTES = 20
WEBSUB_SECRET_MAX_BYTES = 200
WEBSUB_ALLOWED_SCHEMES = ("http", "https")
WEBSUB_SUBSCRIPTION_MODES = (WebSubSubscription.MODE_SUBSCRIBE, WebSubSubscription.MODE_UNSUBSCRIBE)
WEBSUB_SIGNED_DELIVERIES_SETTING = "INDIEWEB_WEBSUB_REQUIRE_SIGNED_DELIVERIES"
WEBSUB_DELIVERY_ALLOWED_TYPES_SETTING = "INDIEWEB_WEBSUB_DELIVERY_ALLOWED_TYPES"
# RFC 6838 section 4.2 defines the syntax for type and subtype names.
_MEDIA_TYPE_NAME = r"[A-Za-z0-9][A-Za-z0-9!#$&^_.+-]{0,126}"
_BASE_MEDIA_TYPE = re.compile(rf"{_MEDIA_TYPE_NAME}/{_MEDIA_TYPE_NAME}")
WEBSUB_SIGNATURE_ALGORITHMS = {
    "sha1": hashlib.sha1,
    "sha256": hashlib.sha256,
    "sha384": hashlib.sha384,
    "sha512": hashlib.sha512,
}
WEBSUB_SIGNATURE_STRENGTH = {"sha1": 1, "sha256": 2, "sha384": 3, "sha512": 4}


@dataclass(frozen=True)
class WebSubLink:
    """One WebSub discovery link."""

    rel: str
    url: str


class WebSubRejection(ValueError):
    """A rejected WebSub callback or delivery.

    The message is always a fixed sentence written in this module and never
    contains request data, so callers may log it (other exception text is
    logged as the class name only, see ``indieweb.log_redaction``).
    """


class WebSubDeliveryAdmissionError(WebSubRejection):
    """A fixed, safe delivery rejection with its HTTP response metadata."""

    def __init__(self, reason: str, status_code: int, signature_algorithm: str | None = None) -> None:
        super().__init__(reason)
        self.status_code = status_code
        self.signature_algorithm = signature_algorithm


@dataclass(frozen=True)
class WebSubNotificationResult:
    """Result from notifying one WebSub hub about a changed topic."""

    hub_url: str
    topic_url: str
    success: bool
    status_code: int | None = None
    error: str = ""


@dataclass(frozen=True)
class WebSubSubscriptionRequestResult:
    """Result from asking a hub to subscribe or unsubscribe a callback."""

    subscription: WebSubSubscription
    mode: str
    success: bool
    status_code: int | None = None
    error: str = ""


@dataclass(frozen=True)
class WebSubLeaseSummary:
    """Operator-facing summary of one WebSub subscription lease."""

    subscription_id: int
    hub_url: str
    topic_url: str
    state: str
    lease_expires_at: datetime | None
    expired: bool


class WebSubSecretRequiresHTTPSError(ValueError):
    """Raised when ``hub.secret`` would be sent over a plain-HTTP hub URL."""


class WebSubDeliveryHookError(Exception):
    """Configured WebSub delivery hook failed to load or run."""


class WebSubDeliveryEnqueueError(Exception):
    """Configured WebSub delivery enqueue hook failed to load or run."""


def _as_string_tuple(value: Any, *, setting_name: str, max_items: int | None = None) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        return (value,)
    if not isinstance(value, Iterable):
        raise ValueError(f"{setting_name} must be a string or iterable of strings")

    values = tuple(value if max_items is None else islice(value, max_items + 1))
    if max_items is not None and len(values) > max_items:
        raise ValueError(f"{setting_name} must contain at most {max_items} entries")
    if not all(isinstance(item, str) and item for item in values):
        raise ValueError(f"{setting_name} must contain non-empty strings")
    return values


def _validate_url(value: str, *, label: str) -> str:
    validator = URLValidator(schemes=list(WEBSUB_ALLOWED_SCHEMES))
    try:
        validator(value)
    except ValidationError as exc:
        raise ValueError(f"{label} must be a valid http:// or https:// URL") from exc
    return value


def get_websub_hubs(hubs: Iterable[str] | str | None = None) -> tuple[str, ...]:
    """Return distinct validated WebSub hub URLs in first-seen order."""
    configured_hubs = getattr(settings, "INDIEWEB_WEBSUB_HUBS", ()) if hubs is None else hubs
    parsed_hubs = _as_string_tuple(
        configured_hubs, setting_name="INDIEWEB_WEBSUB_HUBS", max_items=MAX_WEBSUB_CONFIGURED_HUBS
    )
    return tuple(dict.fromkeys(_validate_url(hub_url, label="hub URL") for hub_url in parsed_hubs))


def build_websub_links(topic_url: str, hubs: Iterable[str] | str | None = None) -> tuple[WebSubLink, ...]:
    """Build WebSub discovery links for a topic.

    The result contains one ``rel=hub`` link for each hub and exactly one
    ``rel=self`` link for the topic URL, matching the WebSub publisher
    discovery requirements.
    """
    validated_topic_url = _validate_url(topic_url, label="topic URL")
    hub_urls = get_websub_hubs(hubs)
    if not hub_urls:
        raise ValueError("at least one WebSub hub URL is required")
    hub_links = tuple(WebSubLink(rel="hub", url=hub_url) for hub_url in hub_urls)
    return (*hub_links, WebSubLink(rel="self", url=validated_topic_url))


def websub_link_header(topic_url: str, hubs: Iterable[str] | str | None = None) -> str:
    """Return a combined HTTP ``Link`` header value for WebSub discovery."""
    return ", ".join(f'<{link.url}>; rel="{link.rel}"' for link in build_websub_links(topic_url, hubs))


def add_websub_link_header(
    response: HttpResponseBase,
    topic_url: str,
    hubs: Iterable[str] | str | None = None,
) -> HttpResponseBase:
    """Add WebSub discovery links to a Django response's ``Link`` header."""
    header_value = websub_link_header(topic_url, hubs)
    if response.has_header("Link"):
        response["Link"] = f"{response['Link']}, {header_value}"
    else:
        response["Link"] = header_value
    return response


def _websub_timeout(timeout: float | None) -> float:
    configured = DEFAULT_WEBSUB_TIMEOUT if timeout is None else timeout
    if isinstance(configured, bool):
        raise ValueError("WebSub timeout must be a positive number")
    try:
        parsed = float(configured)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("WebSub timeout must be a positive number") from exc
    if not math.isfinite(parsed) or not 0 < parsed <= MAX_WEBSUB_TIMEOUT:
        raise ValueError("WebSub timeout must be a positive number")
    return parsed


def _positive_int(value: int | str | None, *, label: str) -> int | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        raise ValueError(f"{label} must be a positive integer")
    try:
        parsed = int(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{label} must be a positive integer") from exc
    if parsed <= 0:
        raise ValueError(f"{label} must be a positive integer")
    return parsed


def _non_negative_int(value: int | str | None, *, label: str) -> int | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        raise ValueError(f"{label} must be a non-negative integer")
    try:
        parsed = int(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{label} must be a non-negative integer") from exc
    if not 0 <= parsed <= MAX_WEBSUB_INTEGER:
        raise ValueError(f"{label} must be a non-negative integer")
    return parsed


def _validate_subscription_mode(mode: str) -> str:
    if mode not in WEBSUB_SUBSCRIPTION_MODES:
        raise ValueError("WebSub subscription mode must be 'subscribe' or 'unsubscribe'")
    return mode


def _delivery_max_bytes() -> int | None:
    """Return the per-callback delivery body cap, or ``None`` to disable.

    ``None`` is the explicit "disable cap" sentinel. Any other malformed value —
    including the empty string that ``_positive_int`` translates back to ``None`` —
    falls back to the default cap so an empty environment variable does not silently
    weaken the protection.
    """
    configured = getattr(settings, "INDIEWEB_WEBSUB_DELIVERY_MAX_BYTES", DEFAULT_WEBSUB_DELIVERY_MAX_BYTES)
    if configured is None:
        return None
    try:
        parsed = _positive_int(configured, label="WebSub delivery max bytes")
    except ValueError:
        logger.warning("Ignoring invalid INDIEWEB_WEBSUB_DELIVERY_MAX_BYTES value; using the default limit")
        return DEFAULT_WEBSUB_DELIVERY_MAX_BYTES
    if parsed is None:
        logger.warning("Ignoring empty INDIEWEB_WEBSUB_DELIVERY_MAX_BYTES value; using the default limit")
        return DEFAULT_WEBSUB_DELIVERY_MAX_BYTES
    return parsed


def _hub_response_max_bytes() -> int | None:
    """Return the decoded byte cap applied to hub HTTP responses, or ``None`` to disable.

    ``None`` is the explicit "disable cap" sentinel. Any other malformed value —
    including the empty string that ``_positive_int`` translates back to ``None`` —
    falls back to the default cap so an empty environment variable does not silently
    weaken the protection.
    """
    configured = getattr(settings, "INDIEWEB_WEBSUB_HUB_RESPONSE_MAX_BYTES", DEFAULT_WEBSUB_HUB_RESPONSE_MAX_BYTES)
    if configured is None:
        return None
    try:
        parsed = _positive_int(configured, label="WebSub hub response max bytes")
    except ValueError:
        logger.warning(
            "Ignoring invalid INDIEWEB_WEBSUB_HUB_RESPONSE_MAX_BYTES value; using the default limit",
        )
        return DEFAULT_WEBSUB_HUB_RESPONSE_MAX_BYTES
    if parsed is None:
        logger.warning(
            "Ignoring empty INDIEWEB_WEBSUB_HUB_RESPONSE_MAX_BYTES value; using the default limit",
        )
        return DEFAULT_WEBSUB_HUB_RESPONSE_MAX_BYTES
    return parsed


def validate_websub_delivery_allowed_types() -> None:
    """Validate the allowlist for Django's security checks without consuming iterators."""
    configured = getattr(settings, WEBSUB_DELIVERY_ALLOWED_TYPES_SETTING, None)
    if isinstance(configured, Iterator):
        raise ValueError("Use a reusable iterable for the delivery type allowlist")
    allowed_types = _as_string_tuple(configured, setting_name=WEBSUB_DELIVERY_ALLOWED_TYPES_SETTING)
    if any(not _BASE_MEDIA_TYPE.fullmatch(media_type) for media_type in allowed_types):
        raise ValueError("Delivery types must be bare media type names")


def _delivery_content_type_allowed(content_type: str) -> bool:
    configured = getattr(settings, WEBSUB_DELIVERY_ALLOWED_TYPES_SETTING, None)
    if configured is None:
        return True
    try:
        allowed_types = _as_string_tuple(configured, setting_name=WEBSUB_DELIVERY_ALLOWED_TYPES_SETTING)
    except ValueError:
        logger.warning("Ignoring invalid INDIEWEB_WEBSUB_DELIVERY_ALLOWED_TYPES value; allowing all delivery types")
        return True
    if not allowed_types:
        return True
    base_content_type = content_type.split(";", 1)[0].strip().lower()
    return base_content_type in {allowed.lower() for allowed in allowed_types}


def _setting_enabled(name: str, *, default: bool = False) -> bool:
    return bool(getattr(settings, name, default))


def hub_response_error(response: httpx.Response) -> str:
    """Return the stored/logged diagnostic for a failed hub response: status, body length and digest.

    The body itself is never stored or logged; see ``indieweb.log_redaction.text_fingerprint``.
    """
    return f"HTTP {response.status_code}; body {text_fingerprint(response.content)}"


def websub_signature_policy() -> bool | None:
    """Read the signature requirement, returning None for malformed configuration."""
    value = getattr(settings, WEBSUB_SIGNED_DELIVERIES_SETTING, True)
    return value if isinstance(value, bool) else None


def websub_signed_deliveries_required() -> bool:
    """Return whether WebSub deliveries must carry a valid signature.

    ``INDIEWEB_WEBSUB_REQUIRE_SIGNED_DELIVERIES`` defaults to ``True``: a
    delivery for a subscription without a stored secret is rejected. Set it to
    ``False`` to accept unsigned deliveries for subscriptions created without a
    secret. Malformed values retain the signature requirement.
    """
    return websub_signature_policy() is not False


def _warn_unsigned_subscription(subscription: WebSubSubscription) -> None:
    """Log that a subscribe request carries no ``hub.secret`` and none is stored."""
    hub = redact_url(subscription.hub_url)
    topic = redact_url(subscription.topic_url)
    if websub_signed_deliveries_required():
        logger.warning(
            "WebSub subscription for topic=%r hub=%r has no hub.secret. Signed deliveries are required "
            "(INDIEWEB_WEBSUB_REQUIRE_SIGNED_DELIVERIES defaults to True), so every delivery for it will be "
            "rejected with 403. Subscribe again with a secret of at least 20 bytes, or set "
            "INDIEWEB_WEBSUB_REQUIRE_SIGNED_DELIVERIES = False to accept unsigned deliveries.",
            topic,
            hub,
        )
    else:
        logger.warning(
            "WebSub subscription for topic=%r hub=%r has no hub.secret and "
            "INDIEWEB_WEBSUB_REQUIRE_SIGNED_DELIVERIES is False: unsigned deliveries will be accepted and "
            "passed to the configured delivery hook. Anyone who learns the callback URL can submit content. "
            "Subscribe with a secret of at least 20 bytes to authenticate deliveries.",
            topic,
            hub,
        )


LeaseBoundWarnings = list[tuple[str, tuple[object, ...]]]


def _emit_lease_bound_warnings(warnings: LeaseBoundWarnings, *, using: str) -> None:
    """Log lease configuration warnings on a best-effort basis.

    Each warning runs in its own atomic block inside the exception boundary,
    so a handler that fails, or whose database write breaks the block or fails
    when it commits, neither stops verification nor leaves a transaction
    marked for rollback.
    """
    for message, args in warnings:
        with suppress(Exception), transaction.atomic(using=using):
            logger.warning(message, *args)


def _configured_positive_int(name: str, *, default: int, label: str, warnings: LeaseBoundWarnings) -> int:
    configured = getattr(settings, name, default)
    try:
        parsed = _positive_int(configured, label=label)
    except ValueError:
        warnings.append(("Ignoring invalid %s value; using the default", (name,)))
        return default
    return parsed if parsed is not None else default


def _clamp_to_lease_range(value: int, *, setting_name: str, warnings: LeaseBoundWarnings) -> int:
    """Clamp ``value`` to ``[WEBSUB_LEASE_BOUNDS_FLOOR_SECONDS, WEBSUB_LEASE_BOUNDS_CEILING_SECONDS]``.

    Out-of-range values produce a warning and are pulled to the nearest in-range bound so a
    misconfigured ``INDIEWEB_WEBSUB_MIN_LEASE_SECONDS`` / ``INDIEWEB_WEBSUB_MAX_LEASE_SECONDS``
    cannot disable the documented protection (e.g. accepting one-second leases or thousand-year
    leases).
    """
    if value < WEBSUB_LEASE_BOUNDS_FLOOR_SECONDS:
        warnings.append(
            (
                "Clamping %s=%d to WebSub lease floor of %d seconds",
                (setting_name, value, WEBSUB_LEASE_BOUNDS_FLOOR_SECONDS),
            )
        )
        return WEBSUB_LEASE_BOUNDS_FLOOR_SECONDS
    if value > WEBSUB_LEASE_BOUNDS_CEILING_SECONDS:
        warnings.append(
            (
                "Clamping %s=%d to WebSub lease ceiling of %d seconds",
                (setting_name, value, WEBSUB_LEASE_BOUNDS_CEILING_SECONDS),
            )
        )
        return WEBSUB_LEASE_BOUNDS_CEILING_SECONDS
    return value


def _confirmed_lease_bounds(warnings: LeaseBoundWarnings) -> tuple[int, int]:
    """Return the clamped lease bounds and collect configuration warnings."""
    minimum = _clamp_to_lease_range(
        _configured_positive_int(
            "INDIEWEB_WEBSUB_MIN_LEASE_SECONDS",
            default=DEFAULT_WEBSUB_MIN_LEASE_SECONDS,
            label="WebSub minimum lease seconds",
            warnings=warnings,
        ),
        setting_name="INDIEWEB_WEBSUB_MIN_LEASE_SECONDS",
        warnings=warnings,
    )
    maximum = _clamp_to_lease_range(
        _configured_positive_int(
            "INDIEWEB_WEBSUB_MAX_LEASE_SECONDS",
            default=DEFAULT_WEBSUB_MAX_LEASE_SECONDS,
            label="WebSub maximum lease seconds",
            warnings=warnings,
        ),
        setting_name="INDIEWEB_WEBSUB_MAX_LEASE_SECONDS",
        warnings=warnings,
    )
    if minimum > maximum:
        warnings.append(("Ignoring invalid WebSub lease bounds; using the defaults", ()))
        return DEFAULT_WEBSUB_MIN_LEASE_SECONDS, DEFAULT_WEBSUB_MAX_LEASE_SECONDS
    return minimum, maximum


def _clamp_confirmed_lease_seconds(lease_seconds: int | None, bounds: tuple[int, int]) -> int | None:
    if lease_seconds is None:
        return None
    minimum, maximum = bounds
    return min(max(lease_seconds, minimum), maximum)


def _ratchet_renewal_lease(
    subscription: WebSubSubscription, confirmed_lease: int | None, bounds: tuple[int, int]
) -> int | None:
    """Floor a renewal lease at half of the prior confirmed value.

    Prevents a hostile-but-trusted hub from amplifying our renewal traffic
    by shrinking every renewal to the minimum allowed lease.
    """
    if (
        subscription.state != WebSubSubscription.STATE_ACTIVE
        or subscription.confirmed_lease_seconds is None
        or confirmed_lease is None
    ):
        return confirmed_lease
    floor_minimum, _ = bounds
    ratchet_floor = max(floor_minimum, subscription.confirmed_lease_seconds // 2)
    if confirmed_lease < ratchet_floor:
        return ratchet_floor
    return confirmed_lease


def _delivery_replay_history_max() -> int | None:
    """Return the per-subscription replay history cap, or ``None`` to disable pruning.

    ``None`` is the explicit "disable cap" sentinel and is also returned for an
    explicit ``0``: setting ``INDIEWEB_WEBSUB_DELIVERY_REPLAY_HISTORY_MAX`` to
    ``0`` opts into "unbounded by count" semantics so pruning is purely
    time-based by ``INDIEWEB_WEBSUB_DELIVERY_REPLAY_WINDOW_SECONDS``. Any other
    malformed value — including the empty string that ``_non_negative_int``
    translates back to ``None`` — falls back to the default so an empty
    environment variable does not silently weaken the protection by allowing
    the cache to grow without bound.
    """
    configured = getattr(
        settings,
        "INDIEWEB_WEBSUB_DELIVERY_REPLAY_HISTORY_MAX",
        DEFAULT_WEBSUB_DELIVERY_REPLAY_HISTORY_MAX,
    )
    if configured is None:
        return None
    try:
        parsed = _non_negative_int(configured, label="WebSub delivery replay history max")
    except ValueError:
        logger.warning(
            "Ignoring invalid INDIEWEB_WEBSUB_DELIVERY_REPLAY_HISTORY_MAX value; using the default cap",
        )
        return DEFAULT_WEBSUB_DELIVERY_REPLAY_HISTORY_MAX
    if parsed == 0:
        return None
    if parsed is None:
        logger.warning(
            "Ignoring empty INDIEWEB_WEBSUB_DELIVERY_REPLAY_HISTORY_MAX value; using the default cap",
        )
        return DEFAULT_WEBSUB_DELIVERY_REPLAY_HISTORY_MAX
    return parsed


def _delivery_replay_window_seconds() -> int | None:
    configured = getattr(
        settings,
        "INDIEWEB_WEBSUB_DELIVERY_REPLAY_WINDOW_SECONDS",
        DEFAULT_WEBSUB_DELIVERY_REPLAY_WINDOW_SECONDS,
    )
    if configured is None:
        return None
    try:
        parsed = _non_negative_int(configured, label="WebSub delivery replay window seconds")
    except ValueError:
        logger.warning(
            "Ignoring invalid INDIEWEB_WEBSUB_DELIVERY_REPLAY_WINDOW_SECONDS value; using the default window"
        )
        return DEFAULT_WEBSUB_DELIVERY_REPLAY_WINDOW_SECONDS
    if parsed == 0:
        return None
    return parsed


def _validate_websub_secret(secret: str | None) -> str | None:
    if secret is None:
        return None
    if secret == "":
        raise ValueError("WebSub secret must not be empty; pass None to omit hub.secret")
    if secret.startswith(WEBSUB_SECRET_ENCRYPTED_PREFIX):
        raise ValueError("WebSub secret uses a reserved prefix")
    secret_bytes = secret.encode("utf-8")
    if len(secret_bytes) > WEBSUB_SECRET_MAX_BYTES:
        raise ValueError("WebSub secret must be at most 200 bytes")
    if len(secret_bytes) < WEBSUB_SECRET_MIN_BYTES:
        raise ValueError("WebSub secret must be at least 20 bytes")
    return secret


def build_websub_callback_url(
    subscription: WebSubSubscription,
    callback_base_url: str | None = None,
) -> str:
    """Return the absolute subscriber callback URL for ``subscription``.

    ``callback_base_url`` defaults to ``INDIEWEB_WEBSUB_CALLBACK_BASE_URL`` and
    must be an absolute URL for the callback route prefix, without the token.
    The subscription token is appended as a path component.
    """
    configured_base = callback_base_url or getattr(settings, "INDIEWEB_WEBSUB_CALLBACK_BASE_URL", None)
    if not configured_base:
        raise ValueError("INDIEWEB_WEBSUB_CALLBACK_BASE_URL is required for subscriber requests")
    base = _validate_url(str(configured_base), label="WebSub callback base URL")
    callback_url = f"{base.rstrip('/')}/{subscription.callback_token}/"
    return _validate_url(callback_url, label="WebSub callback URL")


def _save_subscription_request_success(
    subscription: WebSubSubscription,
    *,
    using: str,
    mode: str,
    status_code: int,
) -> None:
    WebSubSubscription.objects.using(using).filter(
        pk=subscription.pk,
        request_generation=subscription.request_generation,
    ).update(
        last_request_at=timezone.now(),
        last_request_mode=mode,
        last_request_status_code=status_code,
        last_request_error="",
        modified=timezone.now(),
    )


@dataclass(frozen=True)
class _PreviousSubscriptionRequest:
    state: str
    pending_mode: str
    pending_secret: str
    pending_secret_set: bool
    requested_lease_seconds: int | None
    confirmed_lease_seconds: int | None
    lease_expires_at: datetime | None
    # The earlier request completed (no POST in flight), so its hub response is known.
    completed: bool


def _restore_unchanged(field: str, prepared: Any, previous: Any) -> Case:
    """Restore ``previous`` only while ``field`` still holds the value preparation wrote."""
    condition = Q(**{f"{field}__isnull": True}) if prepared is None else Q(**{field: prepared})
    output_field = WebSubSubscription._meta.get_field(field)
    assert isinstance(output_field, Field)
    return Case(When(condition, then=Value(previous, output_field=output_field)), default=F(field))


def _save_subscription_request_failure(
    subscription: WebSubSubscription,
    *,
    using: str,
    mode: str,
    previous: _PreviousSubscriptionRequest,
    status_code: int | None,
    error: str,
) -> None:
    state = previous.state
    # Restore only a completed earlier request: an overlapping in-flight POST
    # may still be rejected, and its own failure is fenced by our generation.
    restore_pending = previous.completed and (
        (
            previous.pending_mode == WebSubSubscription.MODE_SUBSCRIBE
            and state in {WebSubSubscription.STATE_PENDING_SUBSCRIBE, WebSubSubscription.STATE_ACTIVE}
        )
        or (
            previous.pending_mode == WebSubSubscription.MODE_UNSUBSCRIBE
            and state == WebSubSubscription.STATE_PENDING_UNSUBSCRIBE
        )
    )
    lease_fields: dict[str, Case] = {}
    if restore_pending:
        # Lease values edited while the request was in flight are kept.
        lease_fields["requested_lease_seconds"] = _restore_unchanged(
            "requested_lease_seconds", subscription.requested_lease_seconds, previous.requested_lease_seconds
        )
        if mode == WebSubSubscription.MODE_SUBSCRIBE and state != WebSubSubscription.STATE_ACTIVE:
            # Preparing this subscribe cleared the prior confirmed lease.
            for field in ("confirmed_lease_seconds", "lease_expires_at"):
                lease_fields[field] = _restore_unchanged(field, getattr(subscription, field), getattr(previous, field))
    elif state in {WebSubSubscription.STATE_PENDING_SUBSCRIBE, WebSubSubscription.STATE_PENDING_UNSUBSCRIBE} or (
        mode == WebSubSubscription.MODE_SUBSCRIBE and state != WebSubSubscription.STATE_ACTIVE
    ):
        state = WebSubSubscription.STATE_DENIED

    diagnostics = {
        "last_request_at": timezone.now(),
        "last_request_mode": mode,
        "last_request_status_code": status_code,
        "last_request_error": error[:500],
    }
    owned = WebSubSubscription.objects.using(using).filter(
        pk=subscription.pk,
        request_generation=subscription.request_generation,
    )
    # One conditional write: callbacks and newer preparations retire our ownership.
    # Keep the new generation even when restoring the previous callback intent.
    settled = owned.filter(pending_mode=mode).update(
        **diagnostics,
        pending_mode=previous.pending_mode if restore_pending else "",
        pending_secret=previous.pending_secret,
        pending_secret_set=previous.pending_secret_set,
        state=state,
        modified=timezone.now(),
        **lease_fields,
    )
    if not settled:
        # A callback already settled this generation; still record the completed request.
        owned.update(**diagnostics, modified=timezone.now())


def _prepare_subscription_request(
    topic_url: str,
    hub_url: str,
    *,
    using: str,
    mode: str,
    lease_seconds: int | None,
    secret: str | None,
) -> tuple[WebSubSubscription, str, _PreviousSubscriptionRequest]:
    validated_topic_url = _validate_url(topic_url, label="topic URL")
    validated_hub_url = _validate_url(hub_url, label="hub URL")
    validated_mode = _validate_subscription_mode(mode)
    validated_lease_seconds = _positive_int(lease_seconds, label="lease seconds")
    if validated_lease_seconds is not None and validated_lease_seconds > MAX_WEBSUB_INTEGER:
        raise ValueError("requested lease seconds exceeds the supported database integer range")
    validated_secret = _validate_websub_secret(secret) if validated_mode == WebSubSubscription.MODE_SUBSCRIBE else None

    subscriptions = WebSubSubscription.objects.using(using)
    # SQLite needs the writer reservation before reading the current state.
    if connections[using].vendor == "sqlite":
        subscriptions.filter(hub_url=validated_hub_url, topic_url=validated_topic_url).update(modified=F("modified"))
    subscriptions = subscriptions.select_for_update()
    if validated_mode == WebSubSubscription.MODE_UNSUBSCRIBE:
        try:
            subscription = subscriptions.get(hub_url=validated_hub_url, topic_url=validated_topic_url)
        except WebSubSubscription.DoesNotExist as exc:
            raise ValueError("cannot unsubscribe an unknown WebSub subscription") from exc
    else:
        subscription, _created = subscriptions.get_or_create(hub_url=validated_hub_url, topic_url=validated_topic_url)

    previous = _PreviousSubscriptionRequest(
        state=subscription.state,
        pending_mode=subscription.pending_mode,
        pending_secret=subscription.pending_secret,
        pending_secret_set=subscription.pending_secret_set,
        requested_lease_seconds=subscription.requested_lease_seconds,
        confirmed_lease_seconds=subscription.confirmed_lease_seconds,
        lease_expires_at=subscription.lease_expires_at,
        completed=subscription.last_request_at is not None,
    )
    if validated_mode == WebSubSubscription.MODE_SUBSCRIBE:
        if previous.state != WebSubSubscription.STATE_ACTIVE:
            subscription.state = WebSubSubscription.STATE_PENDING_SUBSCRIBE
            subscription.confirmed_lease_seconds = None
            subscription.lease_expires_at = None
    else:
        subscription.state = WebSubSubscription.STATE_PENDING_UNSUBSCRIBE
    subscription.request_generation = uuid.uuid4()
    # Cleared until this request completes, marking it as in flight.
    subscription.last_request_at = None
    subscription.pending_mode = validated_mode
    subscription.requested_lease_seconds = validated_lease_seconds
    if validated_mode == WebSubSubscription.MODE_SUBSCRIBE:
        subscription.set_pending_secret(validated_secret or "")
        subscription.pending_secret_set = validated_secret is not None
    subscription.save(
        using=using,
        update_fields=[
            "state",
            "pending_mode",
            "requested_lease_seconds",
            "request_generation",
            "confirmed_lease_seconds",
            "lease_expires_at",
            "pending_secret",
            "pending_secret_set",
            "last_request_at",
            "modified",
        ],
    )
    return subscription, validated_mode, previous


def _post_subscription_request(
    *,
    hub_url: str,
    mode: str,
    topic_url: str,
    callback_url: str,
    secret: str | None,
    lease_seconds: int | None = None,
    timeout: float | None = None,
    client: httpx.Client | None = None,
    use_resolver: bool | None = None,
) -> httpx.Response:
    """Send a single WebSub subscribe/unsubscribe ``POST`` to ``hub_url``.

    Performs the HTTPS-required gate for ``hub.secret`` before any network
    call, validates the hub URL with the shared SSRF helper when no caller
    client is injected, and routes the POST through the strict cross-origin
    redirect helper so a hub redirect cannot replay the ``hub.secret``-bearing
    body to a different origin.

    When ``use_resolver`` is ``None`` (the default) the SSRF resolver is used
    only when this helper opens its own ``httpx.Client``; injected clients
    skip DNS-based blocking and IP pinning, mirroring the
    ``request_websub_subscription`` injection contract. Pass ``use_resolver``
    explicitly to override that default — for example,
    ``request_websub_subscription`` opens its own client and forwards it to
    this helper while requesting that the resolver still run.

    Returns the raw :class:`httpx.Response`. Callers are responsible for
    inspecting status, recording subscription state changes, and translating
    network errors into operator-facing failures.
    """
    if secret and urlparse(hub_url).scheme.lower() != "https":
        raise WebSubSecretRequiresHTTPSError("WebSub subscription with hub.secret requires an https hub_url")

    data: dict[str, str | int] = {
        "hub.mode": mode,
        "hub.callback": callback_url,
        "hub.topic": topic_url,
    }
    if lease_seconds is not None:
        data["hub.lease_seconds"] = lease_seconds
    if secret is not None and mode == WebSubSubscription.MODE_SUBSCRIBE:
        data["hub.secret"] = secret

    request_timeout = _websub_timeout(timeout)
    close_client = client is None
    http_client = client or disable_client_cookies(
        httpx.Client(
            timeout=request_timeout,
            follow_redirects=False,
            verify=True,
            trust_env=False,
            limits=SAFE_HTTP_DEFAULT_LIMITS,
            headers={"User-Agent": outbound_user_agent()},
        )
    )
    if use_resolver is None:
        use_resolver = close_client
    resolver = default_address_resolver if use_resolver else None
    try:
        validate_safe_http_url(hub_url, resolver=resolver)
        delivered = request_with_safe_redirects(
            http_client,
            "POST",
            hub_url,
            data=data,
            resolver=resolver,
            max_bytes=_hub_response_max_bytes(),
            total_timeout=request_timeout,
            cross_origin_strip=True,
        )
        return delivered.response
    finally:
        if close_client:
            http_client.close()


def request_websub_subscription(
    topic_url: str,
    hub_url: str,
    *,
    mode: str = WebSubSubscription.MODE_SUBSCRIBE,
    callback_base_url: str | None = None,
    lease_seconds: int | None = None,
    secret: str | None = None,
    timeout: float | None = None,
    client: httpx.Client | None = None,
) -> WebSubSubscriptionRequestResult:
    """Ask a hub to subscribe or unsubscribe django-indieweb's callback.

    The request uses WebSub's form fields: ``hub.mode``, ``hub.callback``,
    ``hub.topic``, optional ``hub.lease_seconds``, and optional ``hub.secret``
    for subscribe requests. A successful HTTP response means the hub accepted
    the request and should later verify the callback; verification state is
    confirmed by the callback view.

    If the subscription is removed before finalization, the result reports a
    failure with the hub's HTTP status if available. Its subscription is the
    in-memory instance prepared for the request.

    The write database must be in autocommit mode so the callback can see
    the prepared row. An enclosing transaction raises ``RuntimeError``.
    """
    using = router.db_for_write(WebSubSubscription)
    if not transaction.get_autocommit(using=using):
        raise RuntimeError("WebSub subscription requests require autocommit on the write database")

    configured_timeout = timeout if timeout is not None else getattr(settings, "INDIEWEB_WEBSUB_TIMEOUT", None)
    request_timeout = _websub_timeout(configured_timeout)
    if secret and mode == WebSubSubscription.MODE_SUBSCRIBE and urlparse(hub_url).scheme.lower() != "https":
        raise WebSubSecretRequiresHTTPSError("WebSub subscription with hub.secret requires an https hub_url")
    # Callback construction depends on the token. Roll back preparation if it fails.
    with transaction.atomic(using=using):
        subscription, validated_mode, previous = _prepare_subscription_request(
            topic_url,
            hub_url,
            using=using,
            mode=mode,
            lease_seconds=lease_seconds,
            secret=secret,
        )
        callback_url = build_websub_callback_url(subscription, callback_base_url)

    if validated_mode == WebSubSubscription.MODE_SUBSCRIBE and secret is None and not subscription.secret:
        _warn_unsigned_subscription(subscription)

    close_client = client is None
    http_client = client or disable_client_cookies(
        httpx.Client(
            timeout=request_timeout,
            follow_redirects=False,
            verify=True,
            trust_env=False,
            limits=SAFE_HTTP_DEFAULT_LIMITS,
            headers={"User-Agent": outbound_user_agent()},
        )
    )
    try:
        status_code: int | None
        try:
            response = _post_subscription_request(
                hub_url=subscription.hub_url,
                mode=validated_mode,
                topic_url=subscription.topic_url,
                callback_url=callback_url,
                secret=secret if validated_mode == WebSubSubscription.MODE_SUBSCRIBE else None,
                lease_seconds=lease_seconds,
                timeout=request_timeout,
                client=http_client,
                use_resolver=close_client,
            )
        except (
            WebSubSecretRequiresHTTPSError,
            httpx.RequestError,
            UnsafeHTTPUrlError,
            WebmentionRedirectError,
            HTTPResponseTooLarge,
        ) as exc:
            status_code = None
            error = type(exc).__name__
        else:
            status_code = response.status_code
            error = "" if response.is_success else hub_response_error(response)

        if status_code is not None and not error:
            _save_subscription_request_success(subscription, using=using, mode=validated_mode, status_code=status_code)
        else:
            _save_subscription_request_failure(
                subscription,
                using=using,
                mode=validated_mode,
                previous=previous,
                status_code=status_code,
                error=error,
            )
        try:
            subscription.refresh_from_db(using=using)
        except WebSubSubscription.DoesNotExist:
            error = "WebSub subscription was removed during the request"
        if status_code is None:
            with suppress(Exception):
                logger.warning(
                    f"WebSub subscription request failed for hub={redact_url(subscription.hub_url)!r}: {error}"
                )
        return WebSubSubscriptionRequestResult(
            subscription=subscription,
            mode=validated_mode,
            success=not error,
            status_code=status_code,
            error=error,
        )
    finally:
        if close_client:
            http_client.close()


def _subscription_write_db(subscription: WebSubSubscription) -> str:
    """Return the database alias that ``subscription`` is written to."""
    return router.db_for_write(WebSubSubscription, instance=subscription)


def _lock_current_subscription(subscription: WebSubSubscription, *, using: str) -> None:
    """Reload ``subscription`` from database ``using`` under a row lock.

    Must run inside ``transaction.atomic(using=using)``. A callback transition
    then branches on the committed row instead of the caller's possibly stale
    instance, and a concurrent transition for the same row waits for this
    transaction to finish. Unsaved changes on the instance are discarded.
    The transaction, the locked reload and the following save all use the
    same alias, so a subscription stored in a non-default database is never
    confused with a row of the same primary key in another one.
    """
    # SQLite has no row locks. Acquire its writer reservation before reading
    # authority so a competing transition cannot commit between read and write.
    if connections[using].vendor == "sqlite":
        WebSubSubscription.objects.using(using).filter(pk=subscription.pk).update(modified=F("modified"))
    try:
        subscription.refresh_from_db(
            using=using,
            from_queryset=WebSubSubscription.objects.using(using).select_for_update(),
        )
    except WebSubSubscription.DoesNotExist as exc:
        raise WebSubRejection("WebSub subscription no longer exists") from exc


def confirm_websub_verification(
    subscription: WebSubSubscription,
    *,
    mode: str,
    topic_url: str,
    challenge: str,
    lease_seconds: str | int | None,
) -> None:
    """Confirm a WebSub callback verification request or raise ``ValueError``.

    The transition runs in a transaction on the row as currently stored:
    ``subscription`` is reloaded under ``select_for_update()`` first, so the
    pending mode, state, lease ratchet and staged secret all come from the
    locked row. A stale callback (for example one that arrives after a denial
    or another confirmation already cleared the pending request) raises
    ``ValueError`` and changes nothing.
    """
    using = _subscription_write_db(subscription)
    # The bounds never depend on logging. Their warnings are emitted before the
    # verification transaction, each isolated from it (see the helper).
    lease_warnings: LeaseBoundWarnings = []
    lease_bounds = _confirmed_lease_bounds(lease_warnings)
    _emit_lease_bound_warnings(lease_warnings, using=using)
    with transaction.atomic(using=using):
        _lock_current_subscription(subscription, using=using)
        _apply_websub_verification(
            subscription,
            mode=mode,
            topic_url=topic_url,
            challenge=challenge,
            lease_seconds=lease_seconds,
            lease_bounds=lease_bounds,
        )


def _apply_websub_verification(
    subscription: WebSubSubscription,
    *,
    mode: str,
    topic_url: str,
    challenge: str,
    lease_seconds: str | int | None,
    lease_bounds: tuple[int, int],
) -> None:
    validated_mode = _validate_subscription_mode(mode)
    if not challenge:
        raise WebSubRejection("WebSub verification challenge is required")
    if topic_url != subscription.topic_url:
        raise WebSubRejection("WebSub verification topic does not match subscription")
    if subscription.pending_mode != validated_mode:
        raise WebSubRejection("WebSub verification mode does not match pending subscription mode")

    if validated_mode == WebSubSubscription.MODE_SUBSCRIBE:
        if subscription.state not in {
            WebSubSubscription.STATE_PENDING_SUBSCRIBE,
            WebSubSubscription.STATE_ACTIVE,
        }:
            raise WebSubRejection("WebSub subscription is not pending subscribe verification")
        confirmed_lease = _positive_int(lease_seconds, label="lease seconds")
        if confirmed_lease is None:
            confirmed_lease = subscription.requested_lease_seconds
        confirmed_lease = _clamp_confirmed_lease_seconds(confirmed_lease, lease_bounds)
        confirmed_lease = _ratchet_renewal_lease(subscription, confirmed_lease, lease_bounds)
        subscription.state = WebSubSubscription.STATE_ACTIVE
        subscription.confirmed_lease_seconds = confirmed_lease
        subscription.lease_expires_at = (
            timezone.now() + timedelta(seconds=confirmed_lease) if confirmed_lease is not None else None
        )
        if subscription.pending_secret_set:
            subscription.set_secret(subscription.get_pending_secret())
    else:
        if subscription.state != WebSubSubscription.STATE_PENDING_UNSUBSCRIBE:
            raise WebSubRejection("WebSub subscription is not pending unsubscribe verification")
        subscription.state = WebSubSubscription.STATE_UNSUBSCRIBED
        subscription.confirmed_lease_seconds = None
        subscription.lease_expires_at = None

    # Truncate ``hub.challenge`` to the field's declared max length. SQLite
    # silently stores beyond ``CharField(max_length=200)`` so a hostile hub
    # could otherwise inflate row sizes without bound.
    last_challenge_max = WebSubSubscription._meta.get_field("last_challenge").max_length or 200
    subscription.last_challenge = challenge[:last_challenge_max]
    subscription.last_verified_at = timezone.now()
    subscription.pending_mode = ""
    subscription.pending_secret = ""
    subscription.pending_secret_set = False
    subscription.save(
        update_fields=[
            "state",
            "pending_mode",
            "secret",
            "pending_secret",
            "pending_secret_set",
            "confirmed_lease_seconds",
            "lease_expires_at",
            "last_challenge",
            "last_verified_at",
            "modified",
        ]
    )


def record_websub_denial(
    subscription: WebSubSubscription,
    *,
    topic_url: str,
    reason: str,
) -> None:
    """Record a WebSub ``hub.mode=denied`` verification callback.

    A denial is accepted only for the tokenized subscription and exact topic
    URL. If the denied callback corresponds to a pending subscribe request,
    the subscription moves to ``denied``. If it corresponds to a pending
    unsubscribe request, the existing subscription remains ``active`` because
    the hub rejected cancellation. In both cases pending request/secret staging
    is cleared so operators can inspect and retry explicitly.

    Like ``confirm_websub_verification``, the transition runs in a transaction
    on the row reloaded under ``select_for_update()``. A stale denial that
    arrives after the pending request was already confirmed or denied raises
    ``ValueError`` and cannot demote the subscription.
    """
    using = _subscription_write_db(subscription)
    with transaction.atomic(using=using):
        _lock_current_subscription(subscription, using=using)
        _apply_websub_denial(subscription, topic_url=topic_url, reason=reason)


def _apply_websub_denial(
    subscription: WebSubSubscription,
    *,
    topic_url: str,
    reason: str,
) -> None:
    if topic_url != subscription.topic_url:
        raise WebSubRejection("WebSub denial topic does not match subscription")
    if subscription.pending_mode not in WEBSUB_SUBSCRIPTION_MODES:
        raise WebSubRejection("WebSub denial does not match a pending subscription request")

    now = timezone.now()
    denied_mode = subscription.pending_mode
    if denied_mode == WebSubSubscription.MODE_SUBSCRIBE:
        if subscription.state not in {
            WebSubSubscription.STATE_PENDING_SUBSCRIBE,
            WebSubSubscription.STATE_ACTIVE,
        }:
            raise WebSubRejection("WebSub denial does not match pending subscribe verification")
        was_active_renewal = subscription.state == WebSubSubscription.STATE_ACTIVE
        if not was_active_renewal:
            subscription.state = WebSubSubscription.STATE_DENIED
            subscription.confirmed_lease_seconds = None
            subscription.lease_expires_at = None
    else:
        if subscription.state != WebSubSubscription.STATE_PENDING_UNSUBSCRIBE:
            raise WebSubRejection("WebSub denial does not match pending unsubscribe verification")
        subscription.state = WebSubSubscription.STATE_ACTIVE

    subscription.last_denied_at = now
    subscription.last_denied_mode = denied_mode
    # The hub's free text is stored as a fingerprint only, like hub response bodies.
    subscription.last_denial_reason = f"hub.reason {text_fingerprint(reason)}" if reason else ""
    subscription.pending_mode = ""
    update_fields = [
        "state",
        "pending_mode",
        "confirmed_lease_seconds",
        "lease_expires_at",
        "last_denied_at",
        "last_denied_mode",
        "last_denial_reason",
        "modified",
    ]
    # Preserve any staged secret rotation when denying a renewal of an
    # already-active subscription: the active secret continues to validate
    # incoming hub deliveries, and the operator can retry the renewal
    # without rebuilding the staged rotation. For non-active denials
    # (e.g. an initial pending subscribe rejected by the hub), clear the
    # pending secret so a follow-up subscribe starts fresh.
    if subscription.state != WebSubSubscription.STATE_ACTIVE:
        subscription.pending_secret = ""
        subscription.pending_secret_set = False
        update_fields.extend(["pending_secret", "pending_secret_set"])
    subscription.save(update_fields=update_fields)


@dataclass(frozen=True)
class WebSubDeliveryAttemptPruneResult:
    """Outcome of one ``prune_websub_delivery_attempts`` run."""

    retention_days: int
    cutoff: datetime
    matched: int
    deleted: int
    dry_run: bool
    committed: bool = False


class WebSubDeliveryAttemptPruneError(DatabaseError):
    """A database or commit-hook failure after one or more prune batches committed."""

    def __init__(self, deleted: int) -> None:
        self.deleted = deleted
        super().__init__(f"WebSub delivery attempt pruning failed. The number of committed deletions is {deleted}.")


def websub_delivery_attempt_retention_days(retention_days: int | str | None = None) -> int:
    """Return the validated delivery-attempt retention in days.

    An explicit ``retention_days`` wins over
    ``INDIEWEB_WEBSUB_DELIVERY_ATTEMPT_RETENTION_DAYS``. There is no default:
    pruning deletes rows, so a missing or invalid value raises ``ValueError``
    instead of falling back to a guessed policy.
    """
    label = "WebSub delivery-attempt retention days"
    value: Any = retention_days
    if value is None:
        value = getattr(settings, "INDIEWEB_WEBSUB_DELIVERY_ATTEMPT_RETENTION_DAYS", None)
        label = "INDIEWEB_WEBSUB_DELIVERY_ATTEMPT_RETENTION_DAYS"
    if isinstance(value, bool) or not isinstance(value, int | str):
        value = None if value is None else "invalid"
    parsed = _positive_int(value, label=label)
    if parsed is None:
        raise ValueError(
            "WebSub delivery-attempt retention is not configured; set "
            "INDIEWEB_WEBSUB_DELIVERY_ATTEMPT_RETENTION_DAYS or pass the number of days"
        )
    return parsed


def _delete_expired_websub_attempts(
    attempts: QuerySet[WebSubDeliveryAttempt],
    expired: QuerySet[WebSubDeliveryAttempt],
    *,
    alias: str,
    batch_size: int,
    owns_transactions: bool,
) -> int:
    connection = connections[alias]
    deleted = 0
    batch_deleted = 0
    batch_committed = False

    def count_committed_batch() -> None:
        nonlocal deleted, batch_committed
        deleted += batch_deleted
        batch_committed = True

    try:
        while True:
            batch_deleted = 0
            batch_committed = False
            # The initial count is provisional. Check for work before taking
            # SQLite's write reservation, then select the batch under it.
            if connection.vendor == "sqlite" and not expired.exists():
                return deleted
            with transaction.atomic(using=alias):
                if owns_transactions:
                    # Registered before the delete, so it runs right after the
                    # commit and ahead of any on_commit callback that delete
                    # signal handlers add. A failing host callback then cannot
                    # hide a committed batch from the reported count.
                    transaction.on_commit(count_committed_batch, using=alias)
                if connection.vendor == "sqlite":
                    # Reserve the writer before reading IDs. The impossible PK
                    # predicate acquires the reservation without updating any row.
                    attempts.filter(pk__isnull=True).update(modified=F("modified"))
                batch = list(expired.order_by("pk").values_list("pk", flat=True)[:batch_size])
                if not batch:
                    return deleted
                _, deleted_by_model = attempts.filter(pk__in=batch).delete()
                batch_deleted = deleted_by_model.get(WebSubDeliveryAttempt._meta.label, 0)
            if not owns_transactions:
                deleted += batch_deleted
    except Exception as exc:
        # A committed current batch is reported even when it deleted no row
        # (another transaction removed the collected rows first).
        if owns_transactions and (batch_committed or (deleted and isinstance(exc, DatabaseError))):
            raise WebSubDeliveryAttemptPruneError(deleted) from exc
        raise


def prune_websub_delivery_attempts(
    *,
    retention_days: int | str | None = None,
    now: datetime | None = None,
    batch_size: int = 1000,
    dry_run: bool = False,
) -> WebSubDeliveryAttemptPruneResult:
    """Delete ``WebSubDeliveryAttempt`` rows received before the retention cutoff.

    The cutoff is ``now`` minus the retention days. With ``USE_TZ`` enabled,
    a naive ``now`` raises ``ValueError``. Attempts received exactly at the cutoff
    are kept. Rows are deleted in primary-key batches of at most ``batch_size``
    (capped at 1,000 and the write backend's public
    parameter limit) until none is left, so one run drains the backlog without
    one unbounded ``DELETE``. SQLite probes for expired rows before reserving
    a writer for each batch. The count includes only attempt rows, even when
    related rows cascade. ``dry_run`` only counts. Subscriptions, their
    ``last_delivery_*`` summary fields and the ``WebSubAcceptedDelivery``
    replay-protection rows are never touched. Every query runs on the
    database that ``WebSubDeliveryAttempt`` is written to
    (``router.db_for_write``). Nothing calls this automatically: run it from the ``prune_websub_delivery_attempts``
    management command or a host job. In autocommit mode, a database error
    after committed deletions or an exception from a callback after the batch
    commits raises ``WebSubDeliveryAttemptPruneError`` with the committed count
    in ``deleted`` and the original exception as its cause.
    """
    days = websub_delivery_attempt_retention_days(retention_days)
    if isinstance(batch_size, bool) or not isinstance(batch_size, int) or batch_size <= 0:
        raise ValueError("WebSub delivery-attempt prune batch size must be a positive integer")
    reference_time = now if now is not None else timezone.now()
    if settings.USE_TZ and timezone.is_naive(reference_time):
        raise ValueError("WebSub delivery-attempt prune reference time must be timezone-aware when USE_TZ is enabled")
    try:
        cutoff = reference_time - timedelta(days=days)
    except OverflowError as exc:
        raise ValueError("WebSub delivery-attempt retention exceeds the supported datetime range") from exc
    # Count, select and delete on the write database. Batches selected from a
    # lagging read replica would keep returning rows that are already deleted.
    alias = router.db_for_write(WebSubDeliveryAttempt)
    connection = connections[alias]
    parameter_limit = connection.features.max_query_params
    batch_size = min(batch_size, parameter_limit or 1000, 1000)
    attempts = WebSubDeliveryAttempt.objects.using(alias)
    expired = attempts.filter(received_at__lt=cutoff)
    matched = expired.count()
    owns_transactions = not dry_run and connection.get_autocommit()
    deleted = (
        0
        if dry_run
        else _delete_expired_websub_attempts(
            attempts, expired, alias=alias, batch_size=batch_size, owns_transactions=owns_transactions
        )
    )
    return WebSubDeliveryAttemptPruneResult(
        retention_days=days,
        cutoff=cutoff,
        matched=matched,
        deleted=deleted,
        dry_run=dry_run,
        committed=owns_transactions,
    )


def get_websub_expired_subscriptions(*, now: datetime | None = None) -> QuerySet[WebSubSubscription]:
    """Return active subscriptions whose confirmed lease has expired."""
    reference_time = now or timezone.now()
    return WebSubSubscription.objects.filter(
        state=WebSubSubscription.STATE_ACTIVE,
        lease_expires_at__isnull=False,
        lease_expires_at__lte=reference_time,
    ).order_by("lease_expires_at", "pk")


def get_websub_renewal_candidates(
    *,
    within: timedelta = timedelta(days=1),
    now: datetime | None = None,
) -> QuerySet[WebSubSubscription]:
    """Return active subscriptions whose lease expires within ``within``.

    Already-expired active subscriptions are included in the candidate set.
    """
    if within < timedelta(0):
        raise ValueError("renewal candidate window must be non-negative")
    reference_time = now or timezone.now()
    try:
        cutoff = reference_time + within
    except OverflowError as exc:
        raise ValueError("renewal candidate window exceeds the supported datetime range") from exc
    return WebSubSubscription.objects.filter(
        state=WebSubSubscription.STATE_ACTIVE,
        lease_expires_at__isnull=False,
        lease_expires_at__lte=cutoff,
    ).order_by("lease_expires_at", "pk")


def iter_websub_lease_summaries(
    *,
    within: timedelta = timedelta(days=1),
    now: datetime | None = None,
) -> Iterator[WebSubLeaseSummary]:
    """Stream lease metadata in expiry/primary-key order, fetching 500 rows at a time.

    Window validation is eager so invalid ranges fail before iteration/output.
    No secret, callback token or diagnostic columns are selected.
    """
    reference_time = now or timezone.now()
    subscriptions = get_websub_renewal_candidates(within=within, now=reference_time)
    rows = subscriptions.values_list("pk", "hub_url", "topic_url", "state", "lease_expires_at").iterator(
        chunk_size=500
    )
    return (
        WebSubLeaseSummary(
            subscription_id=pk,
            hub_url=hub_url,
            topic_url=topic_url,
            state=state,
            lease_expires_at=expires,
            expired=expires is not None and expires <= reference_time,
        )
        for pk, hub_url, topic_url, state, expires in rows
    )


def summarize_websub_leases(
    *,
    within: timedelta = timedelta(days=1),
    now: datetime | None = None,
) -> list[WebSubLeaseSummary]:
    """Return the compatible list form of :func:`iter_websub_lease_summaries`."""
    return list(iter_websub_lease_summaries(within=within, now=now))


def delivery_body_too_large(body: bytes) -> bool:
    """Return whether a WebSub delivery body exceeds the configured size limit."""
    max_bytes = _delivery_max_bytes()
    return max_bytes is not None and len(body) > max_bytes


def delivery_max_bytes() -> int | None:
    """Return the configured WebSub delivery byte limit."""
    return _delivery_max_bytes()


def delivery_content_length_too_large(content_length: str | None) -> bool:
    """Return whether a WebSub delivery ``Content-Length`` exceeds the configured limit.

    A negative value is malformed and rejected early like an oversized one.
    """
    if not content_length:
        return False
    value = content_length.strip()
    digits = value[1:] if value.startswith(("+", "-")) else value
    if not digits.isascii() or not digits.isdecimal():
        return False
    digits = digits.lstrip("0")
    if not digits:
        return False
    if value.startswith("-"):
        return True
    max_bytes = _delivery_max_bytes()
    if max_bytes is None:
        return False
    # Decimal formats even a configured integer beyond Python's int-to-str digit limit.
    limit = str(Decimal(max_bytes))
    return (len(digits), digits) > (len(limit), limit)


def delivery_content_type_allowed(content_type: str) -> bool:
    """Return whether a WebSub delivery content type is accepted by configuration."""
    return _delivery_content_type_allowed(content_type)


def _get_header(headers: Mapping[str, str], name: str) -> str | None:
    """Return a header value from a possibly case-sensitive mapping."""
    direct = headers.get(name)
    if direct is not None:
        return direct
    name_lower = name.lower()
    for header_name, value in headers.items():
        if header_name.lower() == name_lower:
            return value
    return None


def _split_quoted_header_value(value: str, separator: str) -> list[str]:
    """Split a Link header outside quoted parameters and angle-bracket targets.

    Unbalanced/nested delimiters invalidate the header rather than inventing
    a topic identity from a partial entry.
    """
    parts: list[str] = []
    current: list[str] = []
    closing = ""
    escaped = False
    for char in value:
        if closing:
            if escaped:
                escaped = False
            elif char == "\\" and closing == '"':
                escaped = True
            elif char == closing:
                closing = ""
        elif char in ('"', "<"):
            closing = '"' if char == '"' else ">"
        elif char == ">":
            return []
        elif char == separator:
            parts.append("".join(current).strip())
            current = []
            continue
        current.append(char)
    if closing:
        return []
    parts.append("".join(current).strip())
    return [part for part in parts if part]


def _unquote_link_parameter(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
        return value[1:-1].replace(r"\\", "\\").replace(r"\"", '"')
    return value


def _link_targets_for_rel(link_header: str, rel_token: str) -> list[str]:
    """Return Link header target URLs whose ``rel`` parameter includes ``rel_token``."""
    rel_token = rel_token.lower()
    targets: list[str] = []
    for entry in _split_quoted_header_value(link_header, ","):
        pieces = _split_quoted_header_value(entry, ";")
        if not pieces:
            continue
        target_part = pieces[0].strip()
        if not (target_part.startswith("<") and target_part.endswith(">")):
            continue
        target = target_part[1:-1]
        if not target or any(char in target for char in '<>"\r\n'):
            continue
        for param in pieces[1:]:
            name, separator, value = param.partition("=")
            if separator != "=" or name.strip().lower() != "rel":
                continue
            rel_values = _unquote_link_parameter(value).lower().split()
            if rel_token in rel_values:
                targets.append(target)
                break
    return targets


def delivery_topic_link_allowed(headers: Mapping[str, str], topic_url: str) -> bool:
    """Return whether delivery headers bind the body to the subscribed topic."""
    if not _setting_enabled("INDIEWEB_WEBSUB_REQUIRE_TOPIC_LINK", default=True):
        return True
    link_header = _get_header(headers, "Link")
    if not link_header:
        return False
    return topic_url in _link_targets_for_rel(link_header, "self")


def _signature_headers(headers: Mapping[str, str]) -> list[tuple[str, str]]:
    values: list[tuple[str, str]] = []
    for header_name in ("X-Hub-Signature-256", "X-Hub-Signature"):
        value = _get_header(headers, header_name)
        if value:
            for part in (part.strip() for part in value.split(",") if part.strip()):
                algorithm, separator, received_digest = part.partition("=")
                algorithm = algorithm.lower()
                # The ``-256`` header name promises sha256; any other algorithm
                # token in it is ignored rather than trusted.
                if header_name == "X-Hub-Signature-256" and algorithm != "sha256":
                    continue
                if separator == "=" and received_digest:
                    values.append((algorithm, received_digest))
    return values


def validate_websub_delivery_signature(
    subscription: WebSubSubscription,
    body: bytes,
    headers: Mapping[str, str],
) -> str | None:
    """Validate a signed WebSub delivery.

    Returns the accepted algorithm name, or ``None`` when the subscription has
    no secret and ``INDIEWEB_WEBSUB_REQUIRE_SIGNED_DELIVERIES`` is ``False``.
    Raises ``ValueError`` for missing, malformed, unsupported, or mismatched
    signatures, and for a subscription without a secret while signed
    deliveries are required (the default).
    """
    secret = subscription.get_secret()
    if not secret:
        if websub_signed_deliveries_required():
            raise WebSubRejection("WebSub delivery rejected: unsigned, and the subscription has no stored secret")
        return None

    signatures = _signature_headers(headers)
    allowed_algorithms = set(WEBSUB_SIGNATURE_ALGORITHMS)
    if not _setting_enabled("INDIEWEB_WEBSUB_ALLOW_SHA1_SIGNATURES"):
        allowed_algorithms.discard("sha1")
    supported_signatures = [
        (algorithm, received_digest)
        for algorithm, received_digest in signatures
        if algorithm in allowed_algorithms and algorithm in WEBSUB_SIGNATURE_ALGORITHMS
    ]
    if not supported_signatures:
        raise WebSubRejection("WebSub delivery rejected: no supported algorithm in the delivery signature")

    strongest = max(WEBSUB_SIGNATURE_STRENGTH[algorithm] for algorithm, _received_digest in supported_signatures)
    expected_digests: dict[str, str] = {}
    for algorithm, received_digest in supported_signatures:
        if WEBSUB_SIGNATURE_STRENGTH[algorithm] != strongest:
            continue
        # Multiple signatures for the strongest algorithm are allowed; any valid
        # digest for that strongest algorithm authenticates the delivery.
        if algorithm not in expected_digests:
            digestmod = WEBSUB_SIGNATURE_ALGORITHMS[algorithm]
            expected_digests[algorithm] = hmac.new(secret.encode("utf-8"), body, digestmod).hexdigest()
        expected = expected_digests[algorithm]
        if len(received_digest) != len(expected) or any(char not in string.hexdigits for char in received_digest):
            continue
        if hmac.compare_digest(expected, received_digest.lower()):
            return algorithm
    raise WebSubRejection("WebSub delivery rejected: the HMAC did not validate against the stored secret")


def _accepted_delivery_write_db(subscription: WebSubSubscription) -> str:
    return router.db_for_write(WebSubAcceptedDelivery, instance=subscription)


def delivery_is_replay(
    subscription: WebSubSubscription,
    body: bytes,
    *,
    now: datetime | None = None,
) -> bool:
    """Return whether ``body`` duplicates any accepted delivery in the replay window.

    .. deprecated::
        ``delivery_is_replay`` is replaced by :func:`accept_websub_delivery`,
        which performs the replay check and acceptance gate atomically against
        the ``WebSubAcceptedDelivery`` table. The legacy helper is retained for
        backwards compatibility and reads the same write database as acceptance.
    """
    warnings.warn(
        "delivery_is_replay is deprecated; use accept_websub_delivery for atomic replay-check + acceptance",
        DeprecationWarning,
        stacklevel=2,
    )
    replay_window_seconds = _delivery_replay_window_seconds()
    if replay_window_seconds is None:
        return False
    received_at = now or timezone.now()
    cutoff = received_at - timedelta(seconds=replay_window_seconds)
    body_digest = hashlib.sha256(body).hexdigest()

    alias = _accepted_delivery_write_db(subscription)
    return (
        WebSubAcceptedDelivery.objects.using(alias)
        .filter(
            subscription=subscription,
            body_digest=body_digest,
            accepted_at__gte=cutoff,
        )
        .exists()
    )


def accept_websub_delivery(
    subscription: WebSubSubscription,
    body_digest: str,
    *,
    now: datetime | None = None,
) -> bool:
    """Atomically gate a delivery body against the per-subscription replay window.

    Returns ``True`` when the digest was accepted (this is a fresh delivery)
    and ``False`` when the digest collides with an earlier accepted delivery
    inside the configured replay window.

    When ``INDIEWEB_WEBSUB_DELIVERY_REPLAY_WINDOW_SECONDS`` is unset or ``0``
    (i.e. ``_delivery_replay_window_seconds()`` returns ``None``), the in-process
    replay window is disabled per the documented semantics: every delivery is
    accepted, no row is inserted into ``WebSubAcceptedDelivery``, and the
    configured hook fires for each duplicate.

    The implementation prunes expired rows inside an outer atomic block and
    inserts the new row in an inner ``transaction.atomic()`` savepoint so an
    ``IntegrityError`` from the unique constraint on ``(subscription,
    body_digest)`` rolls back only the failing insert. The unique constraint
    plus Django's transaction write serialization is what guarantees that two
    concurrent identical deliveries cannot both record an acceptance,
    independent of whether the backend supports ``SELECT FOR UPDATE``.

    Cap-by-count maintenance is best-effort: under concurrent distinct-digest
    deliveries the count can momentarily exceed the cap because we do not lock
    the subscription row. Replay correctness is unaffected because each digest
    still goes through the unique-constraint gate.
    """
    received_at = now or timezone.now()
    replay_window_seconds = _delivery_replay_window_seconds()
    history_max = _delivery_replay_history_max()

    # ``replay_window_seconds is None`` means the operator opted out of
    # in-process replay detection (``INDIEWEB_WEBSUB_DELIVERY_REPLAY_WINDOW_SECONDS``
    # set to ``0`` or unset to disable). Skip the unique-constraint gate
    # entirely so duplicate deliveries are accepted unconditionally and the
    # configured hook fires every time. Nothing is recorded in
    # ``WebSubAcceptedDelivery`` because there is no window in which to
    # consult those rows.
    if replay_window_seconds is None:
        return True

    alias = _accepted_delivery_write_db(subscription)
    with transaction.atomic(using=alias):
        cutoff = received_at - timedelta(seconds=replay_window_seconds)
        WebSubAcceptedDelivery.objects.using(alias).filter(
            subscription=subscription,
            accepted_at__lt=cutoff,
        ).delete()

        try:
            with transaction.atomic(using=alias):  # savepoint
                WebSubAcceptedDelivery.objects.using(alias).create(
                    subscription=subscription,
                    body_digest=body_digest,
                    accepted_at=received_at,
                )
        except IntegrityError:
            # The savepoint has rolled back; only a retained matching digest
            # establishes a replay. Other constraints are storage failures.
            if (
                WebSubAcceptedDelivery.objects.using(alias)
                .filter(subscription=subscription, body_digest=body_digest, accepted_at__gte=cutoff)
                .exists()
            ):
                return False
            raise

        # ``history_max is None`` covers both the explicit
        # ``INDIEWEB_WEBSUB_DELIVERY_REPLAY_HISTORY_MAX = None`` opt-out and the
        # ``= 0`` "unbounded by count" opt-in; in either case count-based
        # eviction is skipped and pruning happens purely via the replay window.
        if history_max is not None:
            # Fetch only the first evicted row (newest-first order) and delete it
            # and everything older. This keeps the work in the database without a
            # LIMIT inside an IN subquery, which MySQL/MariaDB reject.
            boundary = list(
                WebSubAcceptedDelivery.objects.using(alias)
                .filter(subscription=subscription)
                .order_by("-accepted_at", "-pk")
                .values_list("accepted_at", "pk")[history_max : history_max + 1]
            )
            if boundary:
                boundary_at, boundary_pk = boundary[0]
                WebSubAcceptedDelivery.objects.using(alias).filter(subscription=subscription).filter(
                    Q(accepted_at__lt=boundary_at) | Q(accepted_at=boundary_at, pk__lte=boundary_pk)
                ).delete()

    return True


def admit_websub_delivery(
    subscription: WebSubSubscription, body: bytes, headers: Mapping[str, str], *, body_digest: str
) -> str | None:
    """Validate current authority and commit replay acceptance before host work.

    The caller's instance is refreshed on the subscription's write database.
    No host callable or network operation runs while this transaction is held.
    """
    using = _subscription_write_db(subscription)
    with transaction.atomic(using=using):
        try:
            _lock_current_subscription(subscription, using=using)
        except WebSubRejection as exc:
            raise WebSubDeliveryAdmissionError("subscription unavailable", 404) from exc
        if subscription.state != WebSubSubscription.STATE_ACTIVE or (
            subscription.lease_expires_at is not None and subscription.lease_expires_at <= timezone.now()
        ):
            raise WebSubDeliveryAdmissionError("subscription unavailable", 404)
        try:
            algorithm = validate_websub_delivery_signature(subscription, body, headers)
        except WebSubSecretDecryptionError as exc:
            raise WebSubDeliveryAdmissionError("secret decryption failed", 403) from exc
        except ValueError as exc:
            raise WebSubDeliveryAdmissionError("invalid signature", 403) from exc
        if not delivery_topic_link_allowed(headers, subscription.topic_url):
            raise WebSubDeliveryAdmissionError("topic link mismatch", 400, algorithm)
        # Related replay rows must live on the same database as their FK target.
        if _accepted_delivery_write_db(subscription) != using:
            raise ValueError("WebSub delivery admission requires subscription and replay rows on the same database")
        if not accept_websub_delivery(subscription, body_digest):
            raise WebSubDeliveryAdmissionError("replay detected", 409, algorithm)
    return algorithm


def _hook_accepts_body_digest(callable_obj: Any) -> bool:
    """Return whether ``callable_obj`` advertises a ``body_digest`` keyword argument.

    A hook accepts ``body_digest`` if its signature has either an explicit
    keyword-capable parameter named ``body_digest`` or a ``**kwargs``-style ``VAR_KEYWORD``
    parameter. ``inspect.signature`` can raise ``TypeError`` or ``ValueError``
    for some builtins or proxies — in that case we conservatively report
    ``False`` so the hook receives the legacy keyword set unchanged.
    """
    try:
        sig = inspect.signature(callable_obj)
    except (TypeError, ValueError):
        return False
    for param in sig.parameters.values():
        if param.kind is inspect.Parameter.VAR_KEYWORD:
            return True
        if param.name == "body_digest" and param.kind in (
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
            inspect.Parameter.KEYWORD_ONLY,
        ):
            return True
    return False


def record_websub_delivery(
    subscription: WebSubSubscription,
    body: bytes,
    *,
    content_type: str,
    status_code: int,
    error: str = "",
    signature_algorithm: str | None = None,
) -> None:
    """Record metadata for the latest WebSub delivery attempt."""
    received_at = timezone.now()
    clipped_content_type = content_type[:200]
    delivery_size = len(body)
    delivery_digest = hashlib.sha256(body).hexdigest()
    clipped_error = error[:500]
    summary = {
        "last_delivery_at": received_at,
        "last_delivery_content_type": clipped_content_type,
        "last_delivery_size": delivery_size,
        "last_delivery_digest": delivery_digest,
        "last_delivery_signature_algorithm": signature_algorithm or "",
        "last_delivery_status_code": status_code,
        "last_delivery_error": clipped_error,
    }
    accepted = {
        "last_accepted_delivery_at": received_at,
        "last_accepted_delivery_digest": delivery_digest,
    }
    alias = router.db_for_write(WebSubSubscription, instance=subscription)
    with transaction.atomic(using=alias):
        current = WebSubSubscription.objects.using(alias).filter(pk=subscription.pk)
        # QuerySet.update only touches diagnostics: Model.save may re-encrypt
        # stale credentials and add them to update_fields after a key rotation.
        current.filter(Q(last_delivery_at__isnull=True) | Q(last_delivery_at__lt=received_at)).update(
            **summary, modified=timezone.now()
        )
        if status_code == 204:
            current.filter(
                Q(last_accepted_delivery_at__isnull=True) | Q(last_accepted_delivery_at__lt=received_at)
            ).update(**accepted, modified=timezone.now())
        WebSubDeliveryAttempt.objects.using(alias).create(
            subscription_id=subscription.pk,
            received_at=received_at,
            content_type=clipped_content_type,
            size=delivery_size,
            digest=delivery_digest,
            signature_algorithm=signature_algorithm or "",
            status_code=status_code,
            error=clipped_error,
        )
        subscription.refresh_from_db(using=alias, fields=[*summary, *accepted, "modified"])


def get_websub_delivery_hook() -> Any | None:
    """Load the optional WebSub delivery hook callable."""
    hook_path = getattr(settings, "INDIEWEB_WEBSUB_DELIVERY_HOOK", None)
    if not hook_path:
        return None
    try:
        hook = import_string(hook_path)
    except Exception as exc:
        logger.error(
            f"Failed to load INDIEWEB_WEBSUB_DELIVERY_HOOK {hook_path!r}", exc_info=exc_info_without_messages()
        )
        raise WebSubDeliveryHookError from exc
    if not callable(hook):
        logger.error(f"INDIEWEB_WEBSUB_DELIVERY_HOOK {hook_path!r} is not callable")
        raise WebSubDeliveryHookError
    return hook


def process_websub_delivery(
    subscription: WebSubSubscription,
    body: bytes,
    headers: Mapping[str, str],
    *,
    body_digest: str | None = None,
) -> None:
    """Call the optional host hook for an accepted WebSub delivery.

    When ``body_digest`` is supplied and the configured hook signature accepts
    it (a keyword-capable ``body_digest`` parameter or a ``**kwargs`` parameter),
    the digest is forwarded so hosts can use it as an idempotency key. Hooks
    with the legacy signature continue to receive the existing keyword set
    unchanged.
    """
    hook = get_websub_delivery_hook()
    if hook is None:
        return
    hook_kwargs: dict[str, Any] = {
        "subscription_id": subscription.pk,
        "hub_url": subscription.hub_url,
        "topic_url": subscription.topic_url,
        "body": body,
        "headers": dict(headers),
    }
    if body_digest is not None and _hook_accepts_body_digest(hook):
        hook_kwargs["body_digest"] = body_digest
    try:
        hook(**hook_kwargs)
    except Exception as exc:
        logger.error(
            f"WebSub delivery hook failed for subscription {subscription.pk}", exc_info=exc_info_without_messages()
        )
        raise WebSubDeliveryHookError from exc


def get_websub_delivery_enqueue() -> Any | None:
    """Load the optional WebSub delivery enqueue callable."""
    enqueue_path = getattr(settings, "INDIEWEB_WEBSUB_DELIVERY_ENQUEUE", None)
    if not enqueue_path:
        return None
    try:
        enqueue = import_string(enqueue_path)
    except Exception as exc:
        logger.error(
            f"Failed to load INDIEWEB_WEBSUB_DELIVERY_ENQUEUE {enqueue_path!r}", exc_info=exc_info_without_messages()
        )
        raise WebSubDeliveryEnqueueError from exc
    if not callable(enqueue):
        logger.error(f"INDIEWEB_WEBSUB_DELIVERY_ENQUEUE {enqueue_path!r} is not callable")
        raise WebSubDeliveryEnqueueError
    return enqueue


def enqueue_websub_delivery(
    subscription: WebSubSubscription,
    body: bytes,
    headers: Mapping[str, str],
    *,
    body_digest: str | None = None,
) -> bool:
    """Hand an accepted WebSub delivery to the configured enqueue callable.

    Returns ``True`` when the enqueue callable was invoked successfully, ``False``
    when no ``INDIEWEB_WEBSUB_DELIVERY_ENQUEUE`` setting is configured. Raises
    ``WebSubDeliveryEnqueueError`` for import failures, non-callables, and
    runtime exceptions raised by the configured callable so the caller can
    record a failed delivery and return HTTP 500.

    When ``body_digest`` is supplied and the configured callable advertises a
    ``body_digest`` keyword argument (or a ``**kwargs`` parameter), the digest
    is forwarded so the enqueued payload carries an idempotency key. Callables
    with the legacy signature receive the existing keyword set unchanged.
    """
    enqueue = get_websub_delivery_enqueue()
    if enqueue is None:
        return False
    enqueue_kwargs: dict[str, Any] = {
        "subscription_id": subscription.pk,
        "hub_url": subscription.hub_url,
        "topic_url": subscription.topic_url,
        "body": body,
        "headers": dict(headers),
    }
    if body_digest is not None and _hook_accepts_body_digest(enqueue):
        enqueue_kwargs["body_digest"] = body_digest
    try:
        enqueue(**enqueue_kwargs)
    except Exception as exc:
        logger.error(
            f"WebSub delivery enqueue hook failed for subscription {subscription.pk}",
            exc_info=exc_info_without_messages(),
        )
        raise WebSubDeliveryEnqueueError from exc
    return True


def notify_hubs(
    topic_url: str,
    hubs: Iterable[str] | str | None = None,
    *,
    timeout: float | None = None,
    client: httpx.Client | None = None,
) -> list[WebSubNotificationResult]:
    """Notify configured WebSub hubs that ``topic_url`` has changed.

    Sends the widely-supported publisher notification form as an
    ``application/x-www-form-urlencoded`` POST with ``hub.mode=publish`` and
    ``hub.url=<topic_url>``. Network failures and non-2xx hub responses are
    captured in the returned results instead of being raised. The shared HTTP
    helper applies the same redirect policy with an injected ``client``.
    Closing an internally created client is best effort. Callers retain
    ownership of injected clients.
    """
    validated_topic_url = _validate_url(topic_url, label="topic URL")
    hub_urls = get_websub_hubs(hubs)
    if not hub_urls:
        return []
    configured_timeout = timeout if timeout is not None else getattr(settings, "INDIEWEB_WEBSUB_TIMEOUT", None)
    request_timeout = _websub_timeout(configured_timeout)
    data = {"hub.mode": "publish", "hub.url": validated_topic_url}

    close_client = client is None
    http_client = client
    if http_client is None:
        http_client = disable_client_cookies(
            httpx.Client(
                timeout=request_timeout,
                follow_redirects=False,
                verify=True,
                trust_env=False,
                limits=SAFE_HTTP_DEFAULT_LIMITS,
                headers={"User-Agent": outbound_user_agent()},
            )
        )
    resolver = default_address_resolver if close_client else None
    results: list[WebSubNotificationResult] = []
    try:
        for hub_url in hub_urls:
            try:
                delivered = request_with_safe_redirects(
                    http_client,
                    "POST",
                    hub_url,
                    data=data,
                    resolver=resolver,
                    max_bytes=_hub_response_max_bytes(),
                    total_timeout=request_timeout,
                    cross_origin_strip=True,
                )
                response = delivered.response
            except (httpx.RequestError, UnsafeHTTPUrlError, WebmentionRedirectError, HTTPResponseTooLarge) as exc:
                results.append(
                    WebSubNotificationResult(
                        hub_url=hub_url,
                        topic_url=validated_topic_url,
                        success=False,
                        error=type(exc).__name__,
                    )
                )
                with suppress(Exception):
                    logger.warning(f"WebSub hub notification failed for {redact_url(hub_url)!r}: {type(exc).__name__}")
                continue

            success = response.is_success
            results.append(
                WebSubNotificationResult(
                    hub_url=hub_url,
                    topic_url=validated_topic_url,
                    success=success,
                    status_code=response.status_code,
                    error="" if success else hub_response_error(response),
                )
            )
    finally:
        if close_client:
            try:
                http_client.close()
            except Exception:
                with suppress(Exception):
                    logger.warning("Failed to close WebSub notification client")

    return results
