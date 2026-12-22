"""The ledger of outbound Webmentions: attempts, failure streaks, resend claims and the resend policy.

Everything that reads or changes the state of a ``WebmentionOutboundTarget``
row is here. Nothing in this module talks to the network. Losing a ledger write
must never lose the outcome of a delivery, so the functions used after a
delivery report database errors in its result instead of raising them.
"""

from __future__ import annotations

import logging
import time
from contextlib import AbstractContextManager, nullcontext, suppress
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from django.db import connections, router, transaction
from django.db.models import Case, F, Q, Value, When
from django.utils import timezone

from .models import WebmentionOutboundTarget
from .number_settings import optional_positive_int_setting, positive_int_setting

# Hosts filter on the logger name these messages have always had.
logger = logging.getLogger("indieweb.senders")

_OUTBOUND_HISTORY_ERROR = "Outbound history update failed"
DEFAULT_SALMENTION_RESEND_COOLDOWN_SECONDS = 24 * 60 * 60
DEFAULT_SALMENTION_SUCCESS_CUTOFF_SECONDS = 30 * 24 * 60 * 60
DEFAULT_SALMENTION_MAX_CONSECUTIVE_FAILURES = 5
# Distinct failure start times kept per outbound target; older ones are folded together.
OUTBOUND_FAILURE_ATTEMPTS_LIMIT = 32


def _salmention_resend_cooldown() -> timedelta:
    seconds = positive_int_setting(
        logger, "INDIEWEB_SALMENTION_RESEND_COOLDOWN_SECONDS", DEFAULT_SALMENTION_RESEND_COOLDOWN_SECONDS
    )
    try:
        return timedelta(seconds=seconds)
    except OverflowError:
        logger.warning("Ignoring invalid INDIEWEB_SALMENTION_RESEND_COOLDOWN_SECONDS; using default")
        return timedelta(seconds=DEFAULT_SALMENTION_RESEND_COOLDOWN_SECONDS)


def _salmention_success_cutoff() -> timedelta | None:
    seconds = optional_positive_int_setting(
        logger, "INDIEWEB_SALMENTION_SUCCESS_CUTOFF_SECONDS", DEFAULT_SALMENTION_SUCCESS_CUTOFF_SECONDS
    )
    if seconds is None:
        return None
    try:
        return timedelta(seconds=seconds)
    except OverflowError:
        logger.warning("Ignoring invalid INDIEWEB_SALMENTION_SUCCESS_CUTOFF_SECONDS; using default")
        return timedelta(seconds=DEFAULT_SALMENTION_SUCCESS_CUTOFF_SECONDS)


def _salmention_max_consecutive_failures() -> int:
    return positive_int_setting(
        logger,
        "INDIEWEB_SALMENTION_MAX_CONSECUTIVE_FAILURES",
        DEFAULT_SALMENTION_MAX_CONSECUTIVE_FAILURES,
    )


def _savepoint_in_caller_transaction(using: str) -> AbstractContextManager[Any]:
    """Keep a swallowed database error from aborting a caller's transaction.

    Autocommit callers get no outer transaction, so their locking order stays.
    """
    if transaction.get_connection(using).in_atomic_block:
        return transaction.atomic(using=using)
    return nullcontext()


def _mark_history_error(result: dict, error: Exception) -> None:
    """Attach a local history failure to a receipt and log only its class."""
    # URLs and database details stay out of the log.
    with suppress(Exception):
        logger.warning(f"Failed to record outbound Webmention history: {type(error).__name__}")
    result["history_error"] = _OUTBOUND_HISTORY_ERROR


def record_delivery(
    source_url: str,
    result: dict,
    vouch_url: str | None,
    started: datetime,
    *,
    seen_in_source: bool = True,
    row: WebmentionOutboundTarget | None = None,
    claim: UUID | None = None,
    using: str | None = None,
) -> WebmentionOutboundTarget | None:
    """Record an attempt without losing its delivery receipt on a write error."""
    using = using or router.db_for_write(WebmentionOutboundTarget)
    try:
        with _savepoint_in_caller_transaction(using):
            return _record_attempt(
                attempt_started_at=started,
                source_url=source_url,
                target_url=result["target"],
                endpoint=result["endpoint"],
                result=result,
                vouch_url=vouch_url,
                seen_in_source=seen_in_source,
                sent=result["endpoint"] is not None,
                claim=claim,
                using=using,
            )
    except Exception as error:
        _mark_history_error(result, error)
        release_claim(row, claim)
        return None


def _record_attempt(
    *,
    source_url: str,
    target_url: str,
    endpoint: str | None,
    result: dict,
    vouch_url: str | None,
    seen_in_source: bool,
    sent: bool,
    attempt_started_at: datetime | None = None,
    claim: UUID | None = None,
    using: str | None = None,
) -> WebmentionOutboundTarget | None:
    """Create or refresh outbound Webmention target history for an attempt."""
    started = attempt_started_at or timezone.now()
    using = using or router.db_for_write(WebmentionOutboundTarget)
    rows = WebmentionOutboundTarget.objects.using(using)
    claim_updates: dict[str, None] = {}
    if claim is None:
        target, _ = rows.get_or_create(source_url=source_url, target_url=target_url)
        completion = rows.filter(pk=target.pk)
    else:
        claimed_target = rows.filter(source_url=source_url, target_url=target_url, resend_claim=claim).first()
        if claimed_target is None:
            return None
        target = claimed_target
        completion = rows.filter(pk=target.pk, resend_claim=claim)
        claim_updates = {"resend_claim": None, "resend_claim_expires_at": None}
    current = Q(last_attempted_at__isnull=True) | Q(last_attempted_at__lte=started)
    success = bool(result.get("success"))
    # Every expression sees the current stored row in one atomic SQL update.
    updates: dict[str, Any] = {
        **claim_updates,
        "modified": timezone.now(),
        "last_attempted_at": Case(When(current, then=Value(started)), default=F("last_attempted_at")),
        "last_status_code": Case(When(current, then=Value(result.get("status_code"))), default=F("last_status_code")),
        "last_success": Case(When(current, then=Value(success)), default=F("last_success")),
        "last_error": Case(When(current, then=Value(result.get("error") or "")), default=F("last_error")),
    }
    if endpoint:
        fresh_endpoint = Q(endpoint_discovered_at__isnull=True) | Q(endpoint_discovered_at__lte=started)
        updates["endpoint_url"] = Case(When(fresh_endpoint, then=Value(endpoint)), default=F("endpoint_url"))
        updates["endpoint_discovered_at"] = Case(
            When(fresh_endpoint, then=Value(started)), default=F("endpoint_discovered_at")
        )
    if sent:
        fresh_sent = Q(last_sent_at__isnull=True) | Q(last_sent_at__lte=started)
        updates["first_sent_at"] = Case(
            When(Q(first_sent_at__isnull=True) | Q(first_sent_at__gt=started), then=Value(started)),
            default=F("first_sent_at"),
        )
        updates["last_sent_at"] = Case(When(fresh_sent, then=Value(started)), default=F("last_sent_at"))
        updates["last_vouch_url"] = Case(When(fresh_sent, then=Value(vouch_url or "")), default=F("last_vouch_url"))
    if seen_in_source:
        updates["last_seen_in_source_at"] = Case(
            When(
                Q(last_seen_in_source_at__isnull=True) | Q(last_seen_in_source_at__lte=started),
                then=Value(started),
            ),
            default=F("last_seen_in_source_at"),
        )
    for field_name, expression in updates.items():
        if isinstance(expression, Case):
            expression.output_field = WebmentionOutboundTarget._meta.get_field(field_name)
    with transaction.atomic(using=using):
        # Reserve the row for the current claim owner before checking the
        # clock. A no-op write also avoids a lock upgrade on SQLite.
        if not completion.update(modified=F("modified")):
            return None
        target.refresh_from_db(using=using)
        expiry = target.resend_claim_expires_at
        if claim is not None and (expiry is None or expiry <= timezone.now()):
            return None
        updates.update(_settle_failures(target, started, success, using=using))
        rows.filter(pk=target.pk).update(**updates)
        target.refresh_from_db(using=using)
    return target


def _settle_failures(
    target: WebmentionOutboundTarget, started: datetime, success: bool, *, using: str
) -> dict[str, Any]:
    """Fold the outcome into the failure streak using attempt start order."""
    watermark = target.last_successful_attempt_at
    if watermark is not None:
        watermark = _failure_clock(watermark)
    started = _failure_clock(started)
    if watermark is not None and started < watermark:
        return {}

    _, max_count = connections[using].ops.integer_field_range("PositiveIntegerField")
    failures, repaired = _read_failure_attempts(
        target.failure_attempts, aware=timezone.is_aware(started), max_count=max_count
    )

    known = sum(failures.values())
    # Rows from before failure_attempts existed carry only the aggregate; that is not a repair.
    legacy = target.failure_attempts == {}
    repaired = repaired or (known != target.consecutive_failures and not legacy)
    if known < target.consecutive_failures:
        # Recover only the unrepresented part of the aggregate.
        legacy_attempt = _failure_clock(target.last_attempted_at or target.last_sent_at or target.created)
        failures[legacy_attempt] = failures.get(legacy_attempt, 0) + target.consecutive_failures - known
    if success:
        watermark = started
        failures = {stamp: count for stamp, count in failures.items() if stamp > started}
    else:
        failures[started] = failures.get(started, 0) + 1
        if watermark is not None:
            retained = {stamp: count for stamp, count in failures.items() if stamp >= watermark}
            repaired = repaired or len(retained) != len(failures)
            failures = retained
    total = sum(failures.values())
    if max_count is not None and total > max_count:
        # Unrepresentable restored totals lose their oldest counts first.
        excess = total - max_count
        for stamp in sorted(failures):
            excess -= failures[stamp]
            if excess < 0:
                failures[stamp] = -excess
                break
            del failures[stamp]
        total = max_count
        repaired = True
    failures = _fold_oldest_failure_attempts(failures)
    if repaired:
        transaction.on_commit(_log_failure_bucket_repair, using=using)
    return {
        "failure_attempts": {stamp.isoformat(): count for stamp, count in failures.items()},
        "consecutive_failures": total,
        "last_successful_attempt_at": watermark,
    }


def _failure_clock(started: datetime) -> datetime:
    return started.astimezone(UTC) if timezone.is_aware(started) else started


def _log_failure_bucket_repair() -> None:
    with suppress(Exception):
        logger.warning("Repaired outbound Webmention failure buckets")


def _read_failure_attempts(
    persisted: object, *, aware: bool, max_count: int | None
) -> tuple[dict[datetime, int], bool]:
    if not isinstance(persisted, dict):
        return {}, True
    failures: dict[datetime, int] = {}
    repaired = False
    for key, count in persisted.items():
        if type(count) is not int or count <= 0 or (max_count is not None and count > max_count):
            repaired = True
            continue
        try:
            stamp = _failure_clock(datetime.fromisoformat(key))
        except (TypeError, ValueError, OverflowError):
            repaired = True
            continue
        if timezone.is_aware(stamp) != aware:
            repaired = True
            continue
        failures[stamp] = failures.get(stamp, 0) + count
    return failures, repaired


def _fold_oldest_failure_attempts(failures: dict[datetime, int]) -> dict[datetime, int]:
    """Bound the per-start failure map without changing the total streak.

    Failures beyond the newest limit move onto the oldest retained start time,
    so a success must start at or after that time to clear them.
    """
    ordered = sorted(failures.items())
    if len(ordered) <= OUTBOUND_FAILURE_ATTEMPTS_LIMIT:
        return dict(ordered)
    overflow = len(ordered) - OUTBOUND_FAILURE_ATTEMPTS_LIMIT
    folded = sum(count for _, count in ordered[: overflow + 1])
    kept = dict(ordered[overflow + 1 :])
    return {ordered[overflow][0]: folded, **kept}


def claim_target(row: WebmentionOutboundTarget, *, deadline: float) -> tuple[UUID | None, dict | None]:
    """Reserve one current policy generation without a lock across HTTP."""
    rows = WebmentionOutboundTarget.objects.using(row._state.db)
    fresh = rows.filter(pk=row.pk).first()
    reason = "history_changed"
    if fresh is not None:
        now = timezone.now()
        if fresh.resend_claim_expires_at and fresh.resend_claim_expires_at > now:
            reason = "claimed"
        else:
            skipped = policy_skip_result(fresh, dry_run=False)
            if skipped is not None:
                return None, skipped
            claim = uuid4()
            # Lease covers remaining source work plus completion overhead;
            # a dead worker can be replaced after this finite interval.
            expiry = now + timedelta(seconds=max(0, deadline - time.monotonic()) + 30)
            unchanged = {
                field: getattr(fresh, field)
                for field in (
                    "last_attempted_at",
                    "last_sent_at",
                    "last_success",
                    "consecutive_failures",
                    "last_seen_in_source_at",
                    "first_sent_at",
                    "created",
                    "resend_claim",
                    "resend_claim_expires_at",
                )
            }
            available = Q(resend_claim_expires_at__isnull=True) | Q(resend_claim_expires_at__lte=now)
            if rows.filter(available, pk=fresh.pk, **unchanged).update(
                resend_claim=claim, resend_claim_expires_at=expiry
            ):
                return claim, None
    return None, _skip_result(
        row.target_url, reason, "Historical resend already claimed or history changed", dry_run=False
    )


def release_claim(row: WebmentionOutboundTarget | None, claim: UUID | None) -> None:
    """Give up a resend claim after an attempt that recorded nothing; an error here is only logged."""
    if row is None or claim is None:
        return
    try:
        with _savepoint_in_caller_transaction(row._state.db or router.db_for_write(WebmentionOutboundTarget)):
            _clear_claim(row, claim)
    except Exception:
        # The claim can expire naturally. A broken log sink must also
        # preserve the delivery outcome.
        with suppress(Exception):
            logger.warning("Failed to release Salmention resend claim")


def _clear_claim(row: WebmentionOutboundTarget, claim: UUID) -> None:
    WebmentionOutboundTarget.objects.using(row._state.db).filter(pk=row.pk, resend_claim=claim).update(
        resend_claim=None, resend_claim_expires_at=None
    )


def policy_skip_result(
    row: WebmentionOutboundTarget,
    *,
    dry_run: bool,
) -> dict | None:
    """Return a policy skip result for a historical-only target, if one applies."""
    now = timezone.now()
    if _failure_limit_reached(row):
        if not dry_run and not _delete_failed_target(row):
            # A concurrent attempt changed or removed this history. Reconsider
            # from a fresh snapshot on the next invocation, without sending now.
            return _skip_result(
                row.target_url,
                "history_changed",
                "Historical target changed during failure pruning",
                dry_run=False,
            )
        return _skip_result(
            row.target_url,
            "failure_drop",
            "Historical target dropped after consecutive failures",
            dry_run=dry_run,
            dropped=True,
        )

    last_attempted_at = row.last_attempted_at or row.last_sent_at
    if last_attempted_at and now - last_attempted_at < _salmention_resend_cooldown():
        return _skip_result(
            row.target_url,
            "cooldown",
            "Historical target skipped during resend cooldown",
            dry_run=dry_run,
        )

    success_cutoff = _salmention_success_cutoff()
    success_reference = row.last_seen_in_source_at or row.first_sent_at or row.last_attempted_at or row.created
    if row.last_success and success_cutoff is not None and now - success_reference >= success_cutoff:
        return _skip_result(
            row.target_url,
            "success_cutoff",
            "Historical target skipped after successful resend cutoff",
            dry_run=dry_run,
        )

    return None


def _skip_result(
    target_url: str,
    reason: str,
    error: str,
    *,
    dry_run: bool,
    dropped: bool = False,
) -> dict:
    """Build a Salmention policy skip result."""
    result = {
        "success": False,
        "status_code": None,
        "error": error,
        "target": target_url,
        "endpoint": None,
        "provenance": "history",
        "skipped": True,
        "skip_reason": reason,
    }
    if dry_run:
        result["dry_run"] = True
    if dropped:
        result["dropped"] = True
    return result


def drop_failed_target(target: WebmentionOutboundTarget, result: dict) -> bool:
    """Apply the failure drop without losing the delivery receipt on a write error."""
    try:
        with _savepoint_in_caller_transaction(target._state.db or router.db_for_write(WebmentionOutboundTarget)):
            return _delete_failed_target(target)
    except Exception as error:
        _mark_history_error(result, error)
        return False


def _delete_failed_target(row: WebmentionOutboundTarget) -> bool:
    """Delete only the failed generation inspected by the caller."""
    deleted, _ = (
        WebmentionOutboundTarget.objects.using(row._state.db)
        .filter(
            pk=row.pk,
            last_attempted_at=row.last_attempted_at,
            last_success=False,
            consecutive_failures__gte=_salmention_max_consecutive_failures(),
        )
        .filter(Q(resend_claim_expires_at__isnull=True) | Q(resend_claim_expires_at__lte=timezone.now()))
        .delete()
    )
    return bool(deleted)


def _failure_limit_reached(row: WebmentionOutboundTarget) -> bool:
    """Return whether a target has reached the historical failure drop threshold."""
    return row.consecutive_failures >= _salmention_max_consecutive_failures()
