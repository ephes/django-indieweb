"""Read a parsed microformats2 document: which entry mentions the target, its author, date and replies.

Everything here works on the parser result. Nothing in this module uses the
database or the network, and remote values are never trusted to be well-formed.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urldefrag, urljoin, urlparse

from django.conf import settings
from django.utils import timezone

from .log_redaction import text_fingerprint
from .number_settings import positive_int_setting
from .webmention_parse_worker import _html_links_to_target, _urls_match, content_html_digest, first_property_value

# Hosts filter on the logger name these messages have always had.
logger = logging.getLogger("indieweb.processors")

MAX_NESTED_RESPONSE_IDENTITY_LENGTH = 500
DEFAULT_WEBMENTION_NESTED_RESPONSE_MAX_DEPTH = 8
DEFAULT_WEBMENTION_NESTED_RESPONSE_MAX_CANDIDATES = 100
DEFAULT_WEBMENTION_SEARCH_MAX_ITEMS = 1000
ISO8601_OFFSET_WITHOUT_COLON_RE = re.compile(r"([+-]\d{2})(\d{2})$")
# Published instants (in UTC) that stay representable in every time zone.
PUBLISHED_INSTANT_MIN = datetime.min + timedelta(days=1)
PUBLISHED_INSTANT_MAX = datetime.max - timedelta(days=1)


def _webmention_nested_max_depth() -> int:
    return positive_int_setting(
        logger,
        "INDIEWEB_WEBMENTION_NESTED_RESPONSE_MAX_DEPTH",
        DEFAULT_WEBMENTION_NESTED_RESPONSE_MAX_DEPTH,
    )


def _webmention_nested_max_candidates() -> int:
    return positive_int_setting(
        logger,
        "INDIEWEB_WEBMENTION_NESTED_RESPONSE_MAX_CANDIDATES",
        DEFAULT_WEBMENTION_NESTED_RESPONSE_MAX_CANDIDATES,
    )


def _webmention_search_max_items() -> int:
    return positive_int_setting(logger, "INDIEWEB_WEBMENTION_SEARCH_MAX_ITEMS", DEFAULT_WEBMENTION_SEARCH_MAX_ITEMS)


def _walk_items(items: list[Any]) -> Iterator[tuple[dict[str, Any], bool]]:
    """Yield items and their children in document order, within the configured depth and item limits.

    The flag says whether the item is an h-entry or lies inside one.
    """
    max_depth = _webmention_nested_max_depth()
    max_items = _webmention_search_max_items()
    stack = [(item, 0, False) for item in reversed(items) if isinstance(item, dict)]
    visited = 0
    while stack and visited < max_items:
        item, depth, inside_entry = stack.pop()
        visited += 1
        inside_entry = inside_entry or "h-entry" in item.get("type", [])
        yield item, inside_entry
        if depth < max_depth:
            children = item.get("children", [])
            stack.extend((child, depth + 1, inside_entry) for child in reversed(children) if isinstance(child, dict))


def find_mentioning_entry(
    parsed: dict[str, Any], target_url: str, *, linking_content: frozenset[str] | None = None
) -> dict[str, Any] | None:
    """Return the first h-entry that mentions the target, or else the first h-entry at all.

    For a fetched document pass the ``linking_content`` of its isolated
    analysis. Without it the embedded HTML is parsed in this process, which is
    only acceptable for trusted HTML.
    """
    items = parsed.get("items", [])
    for item, _ in _walk_items(items):
        if "h-entry" in item.get("type", []) and _entry_mentions_target(item, target_url, linking_content):
            return item
    return next((item for item, _ in _walk_items(items) if "h-entry" in item.get("type", [])), None)


def _entry_mentions_target(entry: dict[str, Any], target_url: str, linking_content: frozenset[str] | None) -> bool:
    properties = entry.get("properties", {})
    if any(
        _property_links_to_target(properties, name, target_url)
        for name in ("in-reply-to", "like-of", "repost-of", "bookmark-of", "mention-of")
    ):
        return True
    return any(
        isinstance(content, dict) and content_links_to_target(content, target_url, linking_content)
        for content in properties.get("content", [])
    )


def _property_links_to_target(properties: dict[str, Any], prop: str, target_url: str) -> bool:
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


def content_links_to_target(
    content: dict[str, Any], target_url: str, linking_content: frozenset[str] | None = None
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


def mention_type(h_entry: dict[str, Any], target_url: str) -> str:
    """Return the ``Webmention.mention_type`` of an entry; bookmarks count as plain mentions."""
    properties = h_entry.get("properties", {})
    for name, kind in (("in-reply-to", "reply"), ("like-of", "like"), ("repost-of", "repost")):
        if _property_links_to_target(properties, name, target_url):
            return kind
    return "mention"


def extract_published(h_entry: dict[str, Any]) -> datetime | None:
    """Return the ``published`` date of an entry, or ``None`` when it is missing or unusable."""
    published = first_property_value(h_entry.get("properties", {}), "published")
    if not published or not isinstance(published, str):
        return None
    published = published.strip()
    if published.endswith("Z"):
        published = published[:-1] + "+00:00"
    else:
        published = ISO8601_OFFSET_WITHOUT_COLON_RE.sub(r"\1:\2", published)
    try:
        parsed = datetime.fromisoformat(published)
    except ValueError:
        logger.warning(f"Failed to parse published date ({text_fingerprint(published)})")
        return None
    if not _published_instant_is_representable(parsed):
        logger.warning(f"Dropped unrepresentable published date ({text_fingerprint(published)})")
        return None
    return parsed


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


def extract_author(h_entry: dict[str, Any], parsed: dict[str, Any], base_url: str) -> dict[str, str]:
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
    authors = _explicit_authors(h_entry.get("properties", {}))
    if authors:
        return _explicit_author(authors[0], base_url, parsed)
    return _rel_author(parsed, base_url) or _page_author(parsed, base_url)


def extract_nested_author(h_entry: dict[str, Any], base_url: str) -> dict[str, str]:
    """Extract the explicit author of a nested entry, never the author of the page around it."""
    properties = h_entry.get("properties", {})
    authors = _explicit_authors(properties) if isinstance(properties, dict) else []
    return _explicit_author(authors[0], base_url) if authors else {}


def _explicit_authors(properties: dict[str, Any]) -> list[Any]:
    authors = properties.get("author", [])
    if not isinstance(authors, list):
        return [authors] if authors else []
    return authors


def _explicit_author(author: Any, base_url: str, parsed: dict[str, Any] | None = None) -> dict[str, str]:
    """Read an ``author`` value: an h-card, a name, or a URL whose h-card is looked up in ``parsed``."""
    if isinstance(author, str):
        if not _is_author_url_reference(author):
            return {"name": author}
        h_card = None if parsed is None else _find_referenced_h_card(parsed, author, base_url)
        if h_card:
            return _author_properties(h_card.get("properties", {}), base_url)
        # Without an h-card the URL is also the name, so that readers see something.
        url = _resolve_author_url(base_url, author)
        return {"url": url, "name": url, "photo": ""} if url else {}
    if isinstance(author, dict):
        # An embedded object without ``properties`` is a simplified h-card.
        properties = author.get("properties", author)
        if isinstance(properties, dict):
            return _author_properties(properties, base_url)
    return {}


def _is_author_url_reference(value: str) -> bool:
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


def _rel_author(parsed: dict[str, Any], base_url: str) -> dict[str, str]:
    """Resolve rel=author links to h-cards already present in the parsed source document."""
    rels = parsed.get("rels", {})
    author_urls = rels.get("author", [])
    if not isinstance(author_urls, list):
        author_urls = [author_urls]

    for author_url in author_urls:
        if not isinstance(author_url, str):
            continue
        h_card = _find_referenced_h_card(parsed, author_url, base_url)
        if h_card:
            return _author_properties(h_card.get("properties", {}), base_url)

    return {}


def _page_author(parsed: dict[str, Any], base_url: str) -> dict[str, str]:
    """Use the h-card outside of all entries as a conservative fallback author, if there is exactly one."""
    h_cards = [
        item
        for item, inside_entry in _walk_items(parsed.get("items", []))
        if not inside_entry and "h-card" in item.get("type", [])
    ]
    return _author_properties(h_cards[0].get("properties", {}), base_url) if len(h_cards) == 1 else {}


def _find_referenced_h_card(parsed: dict[str, Any], author_url: str, base_url: str) -> dict[str, Any] | None:
    """Find an h-card referenced by an author URL or same-document fragment."""
    resolved_url = _resolve_author_url(base_url, author_url)
    if not resolved_url:
        return None
    parsed_url = urlparse(resolved_url)

    # A fragment only names an element of this page when the reference
    # identifies the fetched document itself; ``/about#author`` names an
    # element of another document and must not match a local ``id``.
    if parsed_url.fragment and _urls_match(urldefrag(resolved_url).url, urldefrag(base_url).url):
        h_card = _find_h_card_by_id(parsed, parsed_url.fragment)
        if h_card:
            return h_card

    return _find_h_card_by_url(parsed, resolved_url)


def _find_h_card_by_id(parsed: dict[str, Any], element_id: str) -> dict[str, Any] | None:
    """Return the h-card with this HTML id."""
    for item, _ in _walk_items(parsed.get("items", [])):
        if "h-card" in item.get("type", []) and item.get("id") == element_id:
            return item
    return None


def _find_h_card_by_url(parsed: dict[str, Any], url: str) -> dict[str, Any] | None:
    """Return the first h-card with a matching URL, also from inside h-feeds and h-entries."""
    for item, _ in _walk_items(parsed.get("items", [])):
        if "h-card" not in item.get("type", []):
            continue
        urls = item.get("properties", {}).get("url", [])
        for candidate in urls if isinstance(urls, list) else [urls]:
            if isinstance(candidate, str) and _urls_match(candidate, url):
                return item
    return None


def _author_properties(properties: dict[str, Any], base_url: str) -> dict[str, str]:
    """Extract author properties and resolve relative URL fields."""
    result = {
        "name": first_property_value(properties, "name"),
        "url": first_property_value(properties, "url"),
        "photo": first_property_value(properties, "photo"),
    }

    if result["url"]:
        result["url"] = _resolve_author_url(base_url, result["url"])
    if result["photo"]:
        result["photo"] = _resolve_author_url(base_url, result["photo"])

    return result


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


def nested_h_entries(item: dict[str, Any]) -> list[dict[str, Any]]:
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


def nested_response_identities(h_entry: dict[str, Any], base_url: str) -> list[str]:
    """Collect stable identities for nested h-entry items inside the parent h-entry."""
    identities: set[str] = set()
    for nested_entry in nested_h_entries(h_entry):
        identity = nested_response_identity(nested_entry, base_url)
        if identity:
            identities.add(identity)
    return sorted(identities)


def nested_response_identity(h_entry: dict[str, Any], base_url: str) -> str | None:
    """Return the preferred stable identity for a nested h-entry."""
    properties = h_entry.get("properties", {})
    if isinstance(properties, dict):
        for prop in ("uid", "url"):
            identity = _first_url_identity(properties.get(prop), base_url)
            if _valid_nested_response_identity(identity):
                return identity

    element_id = h_entry.get("id")
    if isinstance(element_id, str) and element_id:
        identity = urljoin(base_url, f"#{element_id}")
        if _valid_nested_response_identity(identity):
            return identity
    return None


def _valid_nested_response_identity(identity: str | None) -> bool:
    """Return whether an extracted nested response identity can be stored."""
    return bool(identity and len(identity) <= MAX_NESTED_RESPONSE_IDENTITY_LENGTH)


def nested_response_url(h_entry: dict[str, Any], base_url: str) -> str:
    """Return the best URL for a nested response when one is available."""
    properties = h_entry.get("properties", {})
    if not isinstance(properties, dict):
        return ""
    # The display URL prefers u-url even when the stable identity prefers uid.
    response_url = (
        _first_url_identity(properties.get("url"), base_url)
        or _first_url_identity(properties.get("uid"), base_url)
        or ""
    )
    return response_url if len(response_url) <= MAX_NESTED_RESPONSE_IDENTITY_LENGTH else ""


def _first_url_identity(values: Any, base_url: str) -> str | None:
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
