"""How the package spells Webmention source and target URLs in storage."""

from __future__ import annotations

import re
from itertools import product
from urllib.parse import urlparse, urlsplit, urlunparse, urlunsplit

from .webmention_parse_worker import percent_encode_non_ascii


class WebmentionCanonicalizationError(ValueError):
    """Raised when a Webmention URL cannot safely be canonicalized for storage."""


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


def is_same_webmention_page(source_url: str, target_url: str) -> bool:
    """Return whether a Webmention source is its own target, see :func:`webmention_target_spellings`."""
    source = canonicalize_webmention_storage_url(source_url.partition("#")[0])
    return source in webmention_target_spellings(target_url)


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
