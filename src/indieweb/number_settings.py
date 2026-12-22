"""Read positive numbers such as size limits, cooldowns and time budgets from the Django settings."""

from __future__ import annotations

import logging
import math

from django.conf import settings


def positive_int_setting(logger: logging.Logger, name: str, default: int) -> int:
    """Return the setting, or ``default`` with a warning when it is not a positive whole number."""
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


def optional_positive_int_setting(logger: logging.Logger, name: str, default: int) -> int | None:
    """Like :func:`positive_int_setting`, but ``None`` stays ``None`` and turns the limit off."""
    if getattr(settings, name, default) is None:
        return None
    return positive_int_setting(logger, name, default)


def positive_seconds_setting(logger: logging.Logger, name: str, default: float) -> float:
    """Return a time budget, or ``default`` with a warning when it is not a positive finite number."""
    configured = getattr(settings, name, default)
    if isinstance(configured, (int, float)) and not isinstance(configured, bool):
        try:
            seconds = float(configured)
        except OverflowError:
            pass
        else:
            if math.isfinite(seconds) and seconds > 0:
                return seconds
    logger.warning(f"Invalid {name}; using {default} seconds")
    return default
