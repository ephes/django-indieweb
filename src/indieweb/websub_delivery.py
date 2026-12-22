"""Receive WebSub deliveries: size, type, signature, topic and replay checks, then the hand-over to the host."""

from __future__ import annotations

import hashlib
import hmac
import inspect
import logging
import re
import string
import warnings
from collections.abc import Iterator, Mapping
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from django.conf import settings
from django.db import IntegrityError, router, transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.module_loading import import_string

from .log_redaction import exc_info_without_messages
from .models import WebSubAcceptedDelivery, WebSubDeliveryAttempt, WebSubSecretDecryptionError, WebSubSubscription
from .websub_common import (
    MAX_WEBSUB_INTEGER,
    WebSubRejection,
    as_string_tuple,
    byte_limit_setting,
    lock_current_subscription,
    subscription_write_db,
)

# Hosts filter on the logger name these messages have always had.
logger = logging.getLogger("indieweb.websub")

DEFAULT_WEBSUB_DELIVERY_MAX_BYTES = 1024 * 1024
DEFAULT_WEBSUB_DELIVERY_REPLAY_WINDOW_SECONDS = 300
DEFAULT_WEBSUB_DELIVERY_REPLAY_HISTORY_MAX = 64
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


class WebSubDeliveryAdmissionError(WebSubRejection):
    """A fixed, safe delivery rejection with its HTTP response metadata."""

    def __init__(self, reason: str, status_code: int, signature_algorithm: str | None = None) -> None:
        super().__init__(reason)
        self.status_code = status_code
        self.signature_algorithm = signature_algorithm


class WebSubDeliveryHookError(Exception):
    """Configured WebSub delivery hook failed to load or run."""


class WebSubDeliveryEnqueueError(Exception):
    """Configured WebSub delivery enqueue hook failed to load or run."""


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


def delivery_max_bytes() -> int | None:
    """Return the per-callback delivery body cap, or ``None`` when it is disabled."""
    return byte_limit_setting("INDIEWEB_WEBSUB_DELIVERY_MAX_BYTES", DEFAULT_WEBSUB_DELIVERY_MAX_BYTES)


def delivery_body_too_large(body: bytes) -> bool:
    """Return whether a WebSub delivery body exceeds the configured size limit."""
    max_bytes = delivery_max_bytes()
    return max_bytes is not None and len(body) > max_bytes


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
    max_bytes = delivery_max_bytes()
    if max_bytes is None:
        return False
    # Decimal formats even a configured integer beyond Python's int-to-str digit limit.
    limit = str(Decimal(max_bytes))
    return (len(digits), digits) > (len(limit), limit)


def validate_websub_delivery_allowed_types() -> None:
    """Validate the allowlist for Django's security checks without consuming iterators."""
    configured = getattr(settings, WEBSUB_DELIVERY_ALLOWED_TYPES_SETTING, None)
    if isinstance(configured, Iterator):
        raise ValueError("Use a reusable iterable for the delivery type allowlist")
    allowed_types = as_string_tuple(configured, setting_name=WEBSUB_DELIVERY_ALLOWED_TYPES_SETTING)
    if any(not _BASE_MEDIA_TYPE.fullmatch(media_type) for media_type in allowed_types):
        raise ValueError("Delivery types must be bare media type names")


def delivery_content_type_allowed(content_type: str) -> bool:
    """Return whether a WebSub delivery content type is accepted by configuration."""
    configured = getattr(settings, WEBSUB_DELIVERY_ALLOWED_TYPES_SETTING, None)
    if configured is None:
        return True
    try:
        allowed_types = as_string_tuple(configured, setting_name=WEBSUB_DELIVERY_ALLOWED_TYPES_SETTING)
    except ValueError:
        logger.warning("Ignoring invalid INDIEWEB_WEBSUB_DELIVERY_ALLOWED_TYPES value; allowing all delivery types")
        return True
    if not allowed_types:
        return True
    base_content_type = content_type.split(";", 1)[0].strip().lower()
    return base_content_type in {allowed.lower() for allowed in allowed_types}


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


def _setting_enabled(name: str, *, default: bool = False) -> bool:
    return bool(getattr(settings, name, default))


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
    using = subscription_write_db(subscription)
    with transaction.atomic(using=using):
        try:
            lock_current_subscription(subscription, using=using)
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
    return _configured_callable("INDIEWEB_WEBSUB_DELIVERY_HOOK", WebSubDeliveryHookError)


def get_websub_delivery_enqueue() -> Any | None:
    """Load the optional WebSub delivery enqueue callable."""
    return _configured_callable("INDIEWEB_WEBSUB_DELIVERY_ENQUEUE", WebSubDeliveryEnqueueError)


def _configured_callable(setting: str, error: type[Exception]) -> Any | None:
    path = getattr(settings, setting, None)
    if not path:
        return None
    try:
        loaded = import_string(path)
    except Exception as exc:
        logger.error(f"Failed to load {setting} {path!r}", exc_info=exc_info_without_messages())
        raise error from exc
    if not callable(loaded):
        logger.error(f"{setting} {path!r} is not callable")
        raise error
    return loaded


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
    arguments = _host_arguments(hook, subscription, body, headers, body_digest)
    try:
        hook(**arguments)
    except Exception as exc:
        logger.error(
            f"WebSub delivery hook failed for subscription {subscription.pk}", exc_info=exc_info_without_messages()
        )
        raise WebSubDeliveryHookError from exc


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

    ``body_digest`` is forwarded like in :func:`process_websub_delivery`, so
    the enqueued payload can carry an idempotency key.
    """
    enqueue = get_websub_delivery_enqueue()
    if enqueue is None:
        return False
    arguments = _host_arguments(enqueue, subscription, body, headers, body_digest)
    try:
        enqueue(**arguments)
    except Exception as exc:
        logger.error(
            f"WebSub delivery enqueue hook failed for subscription {subscription.pk}",
            exc_info=exc_info_without_messages(),
        )
        raise WebSubDeliveryEnqueueError from exc
    return True


def _host_arguments(
    receiver: Any, subscription: WebSubSubscription, body: bytes, headers: Mapping[str, str], body_digest: str | None
) -> dict[str, Any]:
    arguments: dict[str, Any] = {
        "subscription_id": subscription.pk,
        "hub_url": subscription.hub_url,
        "topic_url": subscription.topic_url,
        "body": body,
        "headers": dict(headers),
    }
    if body_digest is not None and _hook_accepts_body_digest(receiver):
        arguments["body_digest"] = body_digest
    return arguments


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
