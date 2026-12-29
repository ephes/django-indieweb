"""What a Micropub request asks for, and which of its properties are acceptable.

Both Micropub endpoints read their requests here. Nothing in this module
builds an HTTP response, stores a file or calls the content handler.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from email.message import Message
from typing import Any
from urllib.parse import urlparse

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.core.validators import URLValidator
from django.http import HttpRequest

from .handlers import MicropubContentHandler
from .micropub_urls import absolute_url_is_local

MICROPUB_FORM_CREATE_PROPERTIES = (
    "content",
    "name",
    "summary",
    "description",
    "category",
    "location",
    "start",
    "end",
    "in-reply-to",
    "bookmark-of",
    "like-of",
    "repost-of",
    "rsvp",
    "url",
    "published",
    "photo",
    "audio",
    "video",
    "syndication",
    "mp-slug",
    "mp-channel",
    "mp-photo-alt",
    "mp-syndicate-to",
)
# Properties whose ``name[]`` spelling keeps empty values, because the position of a value can matter.
MICROPUB_FORM_CREATE_LIST_PROPERTIES = (
    "content",
    "photo",
    "audio",
    "video",
    "category",
    "mp-channel",
    "mp-photo-alt",
    "mp-syndicate-to",
)
# Who may see a post: the property and the handler attribute naming its supported values.
MICROPUB_PUBLICATION_PROPERTIES = {
    "post-status": "supported_post_statuses",
    "visibility": "supported_visibilities",
}
MICROPUB_DEFAULT_SERVER_MANAGED_PROPERTIES = frozenset({"uid", "author"})
MICROPUB_URL_CREATE_PROPERTIES = frozenset(
    {"photo", "audio", "video", "in-reply-to", "like-of", "repost-of", "bookmark-of", "syndication"}
)


def _configured_server_managed_properties() -> frozenset[str]:
    """Return the deny-list of server-managed Micropub property names.

    The default set (``uid``, ``author``) can be extended by hosts that key on
    additional reserved property names via ``INDIEWEB_MICROPUB_SERVER_MANAGED_PROPERTIES``.
    Configured names extend rather than replace the defaults so the spec-mandated
    server-managed properties are always rejected.
    """
    extra = getattr(settings, "INDIEWEB_MICROPUB_SERVER_MANAGED_PROPERTIES", ())
    if extra is None:
        return MICROPUB_DEFAULT_SERVER_MANAGED_PROPERTIES
    if isinstance(extra, str):
        extra_iter: tuple[str, ...] = (extra,)
    else:
        extra_iter = tuple(extra)
    return MICROPUB_DEFAULT_SERVER_MANAGED_PROPERTIES | frozenset(
        name.lower() for name in extra_iter if isinstance(name, str) and name
    )


# Fixed protocol domain, independent of the platform's native integer size.
MICROPUB_QUERY_MAX_OFFSET = 2**31 - 1


def query_page(request: HttpRequest) -> tuple[int, int]:
    """Return bounded source/media paging arguments or reject invalid input."""
    default = getattr(settings, "INDIEWEB_MICROPUB_QUERY_DEFAULT_LIMIT", 20)
    maximum = getattr(settings, "INDIEWEB_MICROPUB_QUERY_MAX_LIMIT", 100)
    if (
        type(default) is not int
        or type(maximum) is not int
        or not 1 <= default <= maximum <= MICROPUB_QUERY_MAX_OFFSET
    ):
        raise ImproperlyConfigured(
            "Micropub query limits must be integers with 1 <= "
            "INDIEWEB_MICROPUB_QUERY_DEFAULT_LIMIT <= INDIEWEB_MICROPUB_QUERY_MAX_LIMIT <= 2147483647"
        )
    limit = int(request.GET.get("limit", default))
    offset = int(request.GET.get("offset", 0))
    if not 1 <= limit <= maximum or not 0 <= offset <= MICROPUB_QUERY_MAX_OFFSET:
        raise ValueError("unsupported Micropub query page")
    return limit, offset


MICROPUB_HTTP_URL_VALIDATOR = URLValidator(schemes=["http", "https"])


class MicropubInvalidProperties(ValueError):
    """A microformats2 JSON create that does not have the microformats2 shape."""


class MicropubUnsupportedFileField(ValueError):
    """A multipart create with a file in a field that cannot be stored."""


class MicropubUnsupportedHtmlContent(ValueError):
    """A form create whose only text is ``content[html]``; the message goes to the client."""


class MicropubUnsupportedPublication(ValueError):
    """A ``post-status`` or ``visibility`` the site cannot honour; the message goes to the client."""


def content_type_header_value(value: str | None) -> str:
    """Return a lowercased media type from a Content-Type header value."""
    if not value:
        return ""
    message = Message()
    message["content-type"] = value
    return message.get_content_type().lower()


def request_content_type(request: HttpRequest) -> str:
    """Return the structured request Content-Type without parameters."""
    return content_type_header_value(request.headers.get("content-type") or request.content_type)


_JSON_UNSET = object()
_JSON_INVALID = object()


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """Reject ambiguous JSON members at every object depth."""
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON member")
        result[key] = value
    return result


def _load_json_object(request: HttpRequest) -> dict[str, Any] | object | None:
    """Parse the JSON body of a Micropub or Micropub-media request once per request.

    Returns:
        - The parsed ``dict`` when the body is a valid JSON object.
        - ``None`` when the request is not ``application/json``.
        - The ``_JSON_INVALID`` sentinel when the body is malformed
          (syntax error, duplicate members, invalid UTF-8, excessive integer
          digits, or recursion-limited) or decodes to a non-object value.

    The parsed result is cached on the request so each authenticated body is
    parsed at most once, regardless of how many helpers consume it.
    ``RecursionError`` from extremely deeply nested JSON is treated as a
    malformed body rather than escaping as an authenticated HTTP 500.
    """
    if request_content_type(request) != "application/json":
        return None
    cached = getattr(request, "_indieweb_micropub_json_payload", _JSON_UNSET)
    if cached is not _JSON_UNSET:
        return cached
    try:
        payload = json.loads(request.body, object_pairs_hook=_unique_json_object)
    except (ValueError, AttributeError, RecursionError):
        result: dict[str, Any] | object = _JSON_INVALID
    else:
        result = payload if isinstance(payload, dict) else _JSON_INVALID
    request._indieweb_micropub_json_payload = result  # type: ignore[attr-defined]
    return result


def has_malformed_json(request: HttpRequest) -> bool:
    """Return whether the request says ``application/json`` but carries no JSON object."""
    return _load_json_object(request) is _JSON_INVALID


def json_payload(request: HttpRequest) -> dict[str, Any] | None:
    """Return the JSON object of the request, or ``None`` when there is none."""
    payload = _load_json_object(request)
    return payload if isinstance(payload, dict) else None


def submitted_action(request: HttpRequest) -> str | None:
    """Return the ``action`` value from a POST body, regardless of encoding."""
    action = request.POST.get("action")
    if action:
        return action
    value = (json_payload(request) or {}).get("action")
    return value if isinstance(value, str) else None


def submitted_url(request: HttpRequest) -> str | None:
    """Return the target ``url`` for an action POST, accepting form-encoded and JSON bodies."""
    url = request.POST.get("url")
    if url:
        return url
    value = (json_payload(request) or {}).get("url")
    return value if isinstance(value, str) and value else None


def _property_name(field_name: str) -> str:
    """Return the Micropub property name represented by a submitted field name."""
    return field_name.removesuffix("[]")


def has_server_managed_property(property_names: Iterable[object]) -> bool:
    """Return whether submitted property names include server-owned properties."""
    deny_list = _configured_server_managed_properties()
    return any(isinstance(name, str) and _property_name(name).lower() in deny_list for name in property_names)


def parse_json_properties(request: HttpRequest) -> dict[str, Any]:
    """Return the properties of a JSON create, in microformats2 or simple form.

    Raises ``MicropubInvalidProperties`` when a microformats2 JSON body
    carries a ``properties`` value that is not an object, or when
    ``properties`` comes without a ``type`` array: a handler would save
    such a body as an empty post.
    """
    data = json_payload(request)
    if data is None:
        return {}
    if isinstance(data.get("type"), list):
        # Already in microformats2 JSON format
        properties = data.get("properties", {})
        if not isinstance(properties, dict):
            raise MicropubInvalidProperties("Micropub JSON properties must be an object")
        return properties
    if "properties" in data:
        raise MicropubInvalidProperties("Micropub JSON type must be an array")
    return {
        key: value if isinstance(value, list) else [value]
        for key, value in data.items()
        if key not in ["access_token", "h", "action", "url"]
    }


def _form_publication_properties(request: HttpRequest) -> dict[str, list[str]]:
    """Return ``post-status`` and ``visibility`` of a form create; each may have one value."""
    properties: dict[str, list[str]] = {}
    for name in MICROPUB_PUBLICATION_PROPERTIES:
        submitted = [*request.POST.getlist(name), *request.POST.getlist(f"{name}[]")]
        values = list(dict.fromkeys(value for value in submitted if value))
        if len(values) > 1:
            raise MicropubUnsupportedPublication(f"{name} must have one value")
        if values:
            properties[name] = values
    return properties


def parse_form_properties(request: HttpRequest) -> dict[str, Any]:
    """Return the properties of a form-encoded or multipart create, without its files.

    Raises ``MicropubUnsupportedFileField`` when a file arrives outside
    ``photo``, so a file is never dropped silently,
    ``MicropubUnsupportedHtmlContent`` when ``content[html]`` is the only
    text, because Micropub defines HTML content for JSON alone, and
    ``MicropubUnsupportedPublication`` for two different ``post-status`` or
    ``visibility`` values.
    """
    if any(_property_name(name) != "photo" for name in request.FILES):
        raise MicropubUnsupportedFileField("Micropub file uploads are only supported for photo")
    properties: dict[str, Any] = {}
    for name in MICROPUB_FORM_CREATE_PROPERTIES:
        value = request.POST.get(name, "")
        if name == "category" and "," in value:
            properties[name] = [category.strip() for category in value.split(",") if category.strip()]
        elif value:  # Only add non-empty values
            properties[name] = [value]

    # The array spelling wins over the plain one.
    for name in MICROPUB_FORM_CREATE_PROPERTIES:
        values = request.POST.getlist(f"{name}[]")
        if name not in MICROPUB_FORM_CREATE_LIST_PROPERTIES:
            values = [value for value in values if value]
        if values:
            properties[name] = values

    if request.POST.get("content[html]") and not any(properties.get("content", [])):
        raise MicropubUnsupportedHtmlContent("HTML content needs a JSON request, nothing was saved")

    return properties | _form_publication_properties(request)


def check_publication_properties(properties: dict[str, Any], handler: MicropubContentHandler) -> None:
    """Raise ``MicropubUnsupportedPublication`` for a value the handler does not declare as supported."""
    for name, handler_attribute in MICROPUB_PUBLICATION_PROPERTIES.items():
        if name not in properties:
            continue
        supported = getattr(handler, handler_attribute, None)
        if supported is None:
            continue
        values = properties[name]
        if not isinstance(values, list) or len(values) > 1:
            raise MicropubUnsupportedPublication(f"{name} must be an array with one value")
        if any(not isinstance(value, str) or value not in supported for value in values):
            raise MicropubUnsupportedPublication(
                f"The {name} value is not supported, nothing was saved. Supported: {', '.join(sorted(supported))}"
            )


def _is_property_map(value: Any) -> bool:
    """Return whether ``value`` is a dict mapping property names to arrays of values (§3.4)."""
    return isinstance(value, dict) and all(isinstance(prop_values, list) for prop_values in value.values())


def _is_delete_operation(value: Any) -> bool:
    """Return whether a Micropub ``delete`` value is a list of property names or a property map (§3.4)."""
    if isinstance(value, list):
        return all(isinstance(name, str) for name in value)
    return _is_property_map(value)


def update_operations(payload: dict[str, Any]) -> dict[str, Any] | None:
    """Extract the update operations of a JSON update payload per Micropub §3.4.

    The spec requires that an update body include at least one of ``replace``, ``add``,
    or ``delete``; that ``replace`` and ``add`` map property names to *arrays* of values;
    and that ``delete`` is either a list of property names or a map of property names to
    arrays of values to remove. Scalar values inside operations and an empty update body
    are spec violations and must be rejected here rather than papered over by the
    handler's normalization. Returns the operations dict on success, or ``None`` on any
    validation failure.
    """
    updates: dict[str, Any] = {}
    for key, is_valid in (("replace", _is_property_map), ("add", _is_property_map), ("delete", _is_delete_operation)):
        if key not in payload:
            continue
        if not is_valid(payload[key]):
            return None
        updates[key] = payload[key]
    return updates or None


def updates_have_server_managed_property(updates: dict[str, Any]) -> bool:
    """Return whether update operations attempt to mutate server-managed properties."""
    return any(has_server_managed_property(operation) for operation in updates.values())


def _is_http_url(value: Any, request: HttpRequest) -> bool:
    if not isinstance(value, str):
        return False
    # Reject userinfo before structural validation so a syntactically
    # legal URL like ``https://user:pass@example.org/`` cannot leak
    # credentials through a stored Micropub property. The same-host
    # fallback also rejects userinfo for parity.
    try:
        parsed = urlparse(value)
    except ValueError:
        return False
    if parsed.username is not None or parsed.password is not None:
        return False
    try:
        MICROPUB_HTTP_URL_VALIDATOR(value)
    except ValidationError:
        return absolute_url_is_local(request, value)
    return True


def _is_photo_object(value: Any, request: HttpRequest) -> bool:
    """Return whether ``value`` is a photo with alternative text: ``{"value": url, "alt": text}``."""
    return (
        isinstance(value, dict)
        and set(value) <= {"value", "alt"}
        and _is_http_url(value.get("value"), request)
        and isinstance(value.get("alt", ""), str)
    )


def has_invalid_url_property(properties: dict[str, Any], request: HttpRequest) -> bool:
    """Return whether URL-typed properties contain non-HTTP(S) values."""
    for name in MICROPUB_URL_CREATE_PROPERTIES:
        if name not in properties:
            continue
        values = properties[name]
        if not isinstance(values, list):
            return True
        for value in values:
            if not _is_http_url(value, request) and not (name == "photo" and _is_photo_object(value, request)):
                return True
    return False


def updates_have_invalid_url_property(updates: dict[str, Any], request: HttpRequest) -> bool:
    """Return whether ``replace``/``add`` operations carry non-HTTP(S) URL-typed values.

    ``delete`` is intentionally skipped: the values inside a delete map identify which
    existing values to remove, not new content to persist, and the spec's per-property
    URL validation does not apply to deletions.
    """
    return any(has_invalid_url_property(updates.get(key, {}), request) for key in ("replace", "add"))


def _sanitized_slug(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    # Keep slug semantics handler-owned while removing path/control tricks:
    # control characters and slashes are dropped, any run of dots collapses
    # to one so no ``..`` survives, and leading dots and whitespace are
    # stripped (trailing whitespace too).
    cleaned = re.sub(r"[\x00-\x1f\x7f/\\]+", "", value)
    cleaned = re.sub(r"\.{2,}", ".", cleaned)
    cleaned = re.sub(r"^[\s.]+", "", cleaned).rstrip()
    return cleaned or None


def normalize_slug_property(properties: dict[str, Any]) -> bool:
    """Sanitize ``mp-slug`` values in-place, omitting the property when all values empty out."""
    if "mp-slug" not in properties:
        return True
    values = properties["mp-slug"]
    if not isinstance(values, list):
        return False
    sanitized = [slug for slug in map(_sanitized_slug, values) if slug is not None]
    if sanitized:
        properties["mp-slug"] = sanitized
    else:
        del properties["mp-slug"]
    return True


def _optional_non_negative_int(value: str | None) -> int | None:
    """Parse an optional non-negative ``int`` query value.

    Returns ``None`` when the parameter is omitted, the parsed value when it is a
    well-formed non-negative integer, and raises ``ValueError`` for malformed
    input that the caller should reject with ``400 invalid_request``. Floats like
    ``"1.5"`` and negative values like ``"-1"`` are treated as malformed protocol
    input rather than silently coerced to ``0``.
    """
    if value is None:
        return None
    parsed = int(value)
    if parsed < 0:
        raise ValueError
    return parsed


def _matches_filter(item: Any, needle: str) -> bool:
    """Return whether a list item matches a case-insensitive substring filter.

    Strings are matched directly; non-string items (typically dicts such as
    ``{"uid": ..., "name": ...}``) are matched against a stable JSON
    serialization so common fields are searchable without a per-shape policy.
    """
    text = item if isinstance(item, str) else json.dumps(item, sort_keys=True)
    return needle in text.lower()


def filtered_query_items(items: list[Any], request: HttpRequest) -> list[Any] | None:
    """Apply ``filter``/``offset``/``limit`` to a list-valued query response.

    Returns the filtered list, or ``None`` when ``limit``/``offset`` are malformed
    so the caller can return ``400 invalid_request``. ``filter`` is a free-form
    string that is compared case-insensitively as a substring; an empty value
    matches every item. The order is filter → offset → limit, matching the
    Indiekit reference and avoiding surprising interactions with ``offset``.
    """
    try:
        limit = _optional_non_negative_int(request.GET.get("limit"))
        offset = _optional_non_negative_int(request.GET.get("offset"))
    except ValueError:
        return None

    needle = request.GET.get("filter", "").lower()
    result = [item for item in items if not needle or _matches_filter(item, needle)]
    return result[offset or 0 :][:limit]
