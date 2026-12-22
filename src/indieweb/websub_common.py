"""What both WebSub sides, subscriptions and deliveries, need: rejections, settings values and row locks."""

from __future__ import annotations

import logging
from collections.abc import Iterable
from itertools import islice
from typing import Any

from django.conf import settings
from django.db import connections, router
from django.db.models import F

from .models import WebSubSubscription

# Hosts filter on the logger name these messages have always had.
logger = logging.getLogger("indieweb.websub")

MAX_WEBSUB_INTEGER = 2**31 - 1


class WebSubRejection(ValueError):
    """A rejected WebSub callback or delivery.

    The message is always a fixed sentence written in this package and never
    contains request data, so callers may log it (other exception text is
    logged as the class name only, see ``indieweb.log_redaction``).
    """


def as_string_tuple(value: Any, *, setting_name: str, max_items: int | None = None) -> tuple[str, ...]:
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


def positive_int(value: int | str | None, *, label: str) -> int | None:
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


def byte_limit_setting(name: str, default: int) -> int | None:
    """Return a configured byte limit, or ``None`` when the setting is ``None`` and turns it off.

    Any other malformed value, including an empty string, falls back to the
    default so that an empty environment variable does not silently weaken the
    protection.
    """
    configured = getattr(settings, name, default)
    if configured is None:
        return None
    try:
        parsed = positive_int(configured, label=name)
    except ValueError:
        logger.warning(f"Ignoring invalid {name} value; using the default limit")
        return default
    if parsed is None:
        logger.warning(f"Ignoring empty {name} value; using the default limit")
        return default
    return parsed


def subscription_write_db(subscription: WebSubSubscription) -> str:
    """Return the database alias that ``subscription`` is written to."""
    return router.db_for_write(WebSubSubscription, instance=subscription)


def lock_current_subscription(subscription: WebSubSubscription, *, using: str) -> None:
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
