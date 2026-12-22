"""Template tags for displaying webmentions."""

from collections.abc import Mapping, Sequence
from typing import Any, cast

from django import template
from django.db import connections
from django.db.models import DateTimeField, F, Value
from django.db.models.expressions import Combinable
from django.db.models.functions import Coalesce, Collate, Concat, StrIndex, Substr
from django.urls import reverse
from django.utils.html import format_html
from django.utils.safestring import SafeString

from indieweb.models import Webmention, WebmentionNestedResponse
from indieweb.sanitizers import sanitize_remote_webmention_url, sanitize_webmention_html
from indieweb.webmention_urls import webmention_target_spellings

register = template.Library()

# A source that is spam under one spelling of a page must not come back through
# another one. This does not depend on row times, because every new submission
# changes them before the mention is processed. Pending and failed rows say
# nothing about the other spellings: anybody could hide a mention by submitting
# a spelling of the target that the source does not link.
SETTLED_STATUSES = ("verified", "spam")


def _nested_response_keys(nested_response: WebmentionNestedResponse) -> set[str]:
    """Return stable URL-like keys that can identify a nested response in display."""
    keys = {nested_response.identity}
    if nested_response.response_url:
        keys.add(nested_response.response_url)
    return keys


def _attach_displayable_nested_responses(
    webmentions: Sequence[Webmention],
    direct_source_urls: set[str],
) -> list[Webmention]:
    """Attach template-ready nested responses while suppressing duplicate renders."""
    displayed_child_keys: set[str] = set()
    prepared_webmentions = []

    for webmention in webmentions:
        displayable_nested_responses = []
        prefetched_children = getattr(webmention, "_verified_nested_responses", [])

        if webmention.mention_type == "reply":
            for nested_response in prefetched_children:
                keys = _nested_response_keys(nested_response)
                if keys & direct_source_urls or keys & displayed_child_keys:
                    continue

                displayed_child_keys.update(keys)
                displayable_nested_responses.append(_prepare_nested_response_for_display(nested_response))

        cast(Any, webmention).displayable_nested_responses = displayable_nested_responses
        prepared_webmentions.append(webmention)

    return prepared_webmentions


def _prepare_nested_response_for_display(nested_response: WebmentionNestedResponse) -> WebmentionNestedResponse:
    """Sanitize remote child response fields before bundled templates render them.

    ``identity`` and ``response_url`` flow into the bundled
    ``nested_response.html`` template as the ``href`` of the response link
    (via ``firstof response_url identity as nested_response_url``). The
    ingestion path already validates these values, but a display-time
    sanitizer guards against latent bad rows and any future code path
    that bypasses ingestion validation, in line with the same defensive
    treatment applied to ``author_url`` / ``author_photo``.
    """
    nested_response.author_url = sanitize_remote_webmention_url(nested_response.author_url)
    nested_response.author_photo = sanitize_remote_webmention_url(nested_response.author_photo)
    nested_response.identity = sanitize_remote_webmention_url(nested_response.identity)
    nested_response.response_url = sanitize_remote_webmention_url(nested_response.response_url)
    nested_response.content_html = sanitize_webmention_html(nested_response.content_html)
    return nested_response


def _prepare_webmention_for_display(webmention: Webmention) -> Webmention:
    """Sanitize remote Webmention fields before bundled templates render them."""
    webmention.author_url = sanitize_remote_webmention_url(webmention.author_url)
    webmention.author_photo = sanitize_remote_webmention_url(webmention.author_photo)
    webmention.content_html = sanitize_webmention_html(webmention.content_html)
    return webmention


@register.simple_tag
def webmention_endpoint_link(endpoint_url: str | None = None) -> SafeString:
    """
    Return a link tag for the webmention endpoint.

    Usage:
        {% webmention_endpoint_link %}
        {% webmention_endpoint_link "https://custom.endpoint/webmention" %}

    The optional override is rejected unless it is an absolute HTTP(S) URL
    or a same-origin path. Non-conforming arguments fall back to the
    reversed indieweb webmention endpoint so a templating mistake cannot
    smuggle a ``javascript:`` or ``data:`` href into the rendered link.
    """
    if endpoint_url is None or not _is_safe_endpoint_link_argument(endpoint_url):
        endpoint_url = reverse("indieweb:webmention")

    return format_html('<link rel="webmention" href="{}" />', endpoint_url)


def _is_safe_endpoint_link_argument(value: object) -> bool:
    """Return whether ``value`` is a safe href for the bundled webmention link tag."""
    if not isinstance(value, str) or not value:
        return False
    if value.startswith("/") and not value.startswith("//"):
        # Same-origin absolute paths are always safe to render.
        return True
    from urllib.parse import urlparse

    try:
        parsed = urlparse(value)
    except ValueError:
        return False
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


@register.inclusion_tag("indieweb/webmentions.html")
def show_webmentions(target_url: str, mention_type: str | None = None) -> dict[str, Any]:
    """
    Display webmentions for a given URL.

    Usage:
        {% show_webmentions target_url %}
        {% show_webmentions target_url "like" %}
    """
    if not target_url:
        return {"webmentions": [], "target_url": target_url}

    # All direct sources participate in suppression, even for a type-filtered
    # render. Load them and their children in the same SQL statement so a
    # concurrent moderation commit cannot mix read generations.
    all_webmentions = _display_webmention_snapshot(target_url)
    direct_source_urls = {row.source_url for row in all_webmentions}
    webmentions = [
        _prepare_webmention_for_display(row)
        for row in all_webmentions
        if not mention_type or row.mention_type == mention_type
    ]
    return {
        "webmentions": _attach_displayable_nested_responses(webmentions, direct_source_urls),
        "target_url": target_url,
        "mention_type": mention_type,
    }


def _without_fragment(field: str, using: str) -> Substr:
    """Return an SQL expression for the URL in ``field`` up to its fragment."""
    url: Combinable = F(field)
    if connections[using].vendor == "postgresql":
        # Substring search fails on a column with a nondeterministic collation.
        url = Collate(url, "C")
    return Substr(url, 1, StrIndex(Concat(url, Value("#")), Value("#")) - 1)


def _display_webmention_snapshot(target_url: str) -> list[Webmention]:
    """Stream separate parent/child projections in one portable UNION ALL SELECT.

    SQL collation equality is only a candidate filter. Exact URL, status and
    type identity is decided in Python before display preparation. Large
    ingestion-only payloads stay deferred on the returned model instances.
    Of several spellings of the page sent by one source, the row that changed
    last represents it, unless one of them is spam, see ``SETTLED_STATUSES``.
    """
    spellings = webmention_target_spellings(target_url)
    # Resolve routing once for the statement and for deferred model fields.
    read_alias = Webmention.objects.all().db
    parent_deferred = {
        "spam_check_result",
        "status_token",
        "vouch_url",
        "verified_at",
        "vouch_verified_at",
        "last_received_at",
    }
    parent_columns = [field for field in Webmention._meta.concrete_fields if field.attname not in parent_deferred]
    parent_fields = [field.attname for field in parent_columns]
    child_columns = [
        field
        for field in WebmentionNestedResponse._meta.concrete_fields
        if field.attname not in {"parsed_h_entry", "content_digest"}
    ]
    child_fields = [field.attname for field in child_columns]
    # A joined parent projection repeats potentially large bodies for every
    # child. UNION ALL keeps the one-statement moderation snapshot while
    # transferring each body once. Only small parent ordering keys repeat.
    parent_projection: dict[str, F | Value] = {f"p_{field}": F(field) for field in parent_fields}
    parent_projection.update({f"c_{field.attname}": Value(None, output_field=field) for field in child_columns})
    child_projection = {
        f"p_{field.attname}": (
            F(f"webmention__{field.attname}")
            if field.attname in {"id", "published", "created"}
            else Value(None, output_field=field)
        )
        for field in parent_columns
    }
    child_projection.update({f"c_{field}": F(field) for field in child_fields})
    fields = [*parent_projection, "child_order"]
    parent_rows = (
        Webmention.objects.using(read_alias)
        .alias(target_page=_without_fragment("target_url", read_alias))
        .filter(target_page__in=spellings, status__in=SETTLED_STATUSES)  # type: ignore[misc]
        .order_by()
        .annotate(**parent_projection, child_order=Value(None, output_field=DateTimeField()))
        .values(*fields)
    )
    child_rows = (
        WebmentionNestedResponse.objects.using(read_alias)
        .alias(target_page=_without_fragment("webmention__target_url", read_alias))
        .filter(  # type: ignore[misc]
            target_page__in=spellings,
            webmention__status="verified",
            webmention__mention_type="reply",
            status="verified",
        )
        .order_by()
        .annotate(**child_projection, child_order=Coalesce("published", "first_seen_at"))
        .values(*fields)
    )
    rows = parent_rows.union(child_rows, all=True).order_by(
        F("p_published").desc(nulls_last=True),
        "-p_created",
        "p_id",
        "-child_order",
        "-c_first_seen_at",
        "-c_created",
        "c_id",
    )
    parents: dict[int, Webmention] = {}
    children: dict[int, list[WebmentionNestedResponse]] = {}
    for row in rows.iterator(chunk_size=100):
        if row["c_id"] is not None:
            if row["c_status"] == "verified":
                child = WebmentionNestedResponse.from_db(
                    read_alias, child_fields, [row[f"c_{field}"] for field in child_fields]
                )
                children.setdefault(row["p_id"], []).append(child)
        elif row["p_target_url"].partition("#")[0] in spellings and row["p_status"] in SETTLED_STATUSES:
            parents[row["p_id"]] = Webmention.from_db(
                read_alias, parent_fields, [row[f"p_{field}"] for field in parent_fields]
            )
    for pk, parent in parents.items():
        cast(Any, parent)._verified_nested_responses = children.get(pk, [])
    spam_sources = {parent.source_url for parent in parents.values() if parent.status == "spam"}
    latest: dict[str, Webmention] = {}
    for parent in parents.values():
        current = latest.get(parent.source_url)
        if current is None or (current.modified, current.pk) < (parent.modified, parent.pk):
            latest[parent.source_url] = parent
    return [
        parent
        for parent in parents.values()
        if latest[parent.source_url] is parent and parent.source_url not in spam_sources
    ]


@register.simple_tag
def prepare_webmention_counts(target_urls: Sequence[str]) -> dict[str, dict[str, int]]:
    """Count verified mentions per page and type; assign as ``webmention_counts``."""
    counts: dict[str, dict[str, int]] = {url: {} for url in target_urls if url}
    if not counts:
        return counts
    urls_by_spelling: dict[str, list[str]] = {}
    for url in counts:
        for spelling in webmention_target_spellings(url):
            urls_by_spelling.setdefault(spelling, []).append(url)

    using = Webmention.objects.all().db
    rows = (
        Webmention.objects.using(using)
        .alias(target_page=_without_fragment("target_url", using))
        .filter(target_page__in=urls_by_spelling, status__in=SETTLED_STATUSES)  # type: ignore[misc]
        .order_by("modified", "pk")
        .values_list("source_url", "target_url", "mention_type", "status")
        .iterator()
    )
    # SQL is only a candidate filter: collations may equate distinct URLs,
    # types or statuses. Never group or compare these strings in the DB.
    # One source counts once per page, with the type of its latest row.
    latest: dict[tuple[str, str], str] = {}
    spam: set[tuple[str, str]] = set()
    for source, target, kind, status in rows:
        if status in SETTLED_STATUSES:
            for url in urls_by_spelling.get(target.partition("#")[0], ()):
                latest[url, source] = kind
                if status == "spam":
                    spam.add((url, source))
    for (url, source), kind in latest.items():
        if (url, source) not in spam:
            counts[url][kind] = counts[url].get(kind, 0) + 1
    return counts


@register.simple_tag(takes_context=True)
def webmention_count(context: dict[str, Any], target_url: str, mention_type: str | None = None) -> int:
    """
    Get count of webmentions for a URL.

    Always returns an integer for consistent template comparisons.

    Usage:
        {% webmention_count target_url %}
        {% webmention_count target_url "reply" %}
        {% webmention_count target_url as count %}
    """
    if not target_url:
        return 0

    counts = context.get("webmention_counts")
    if isinstance(counts, Mapping):
        by_type = counts.get(target_url)
        if isinstance(by_type, Mapping) and all(type(value) is int for value in by_type.values()):
            typed_counts = cast(Mapping[str, int], by_type)
            return typed_counts.get(mention_type, 0) if mention_type else sum(typed_counts.values())

    by_type = prepare_webmention_counts([target_url])[target_url]
    return by_type.get(mention_type, 0) if mention_type else sum(by_type.values())
