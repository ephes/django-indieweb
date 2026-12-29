"""Test cases for WebmentionProcessor."""

import hashlib
import sys
from contextlib import contextmanager
from datetime import timedelta
from unittest.mock import Mock, patch

import httpx
import pytest
from django.contrib.auth import get_user_model
from django.db.models import QuerySet
from django.test import RequestFactory, override_settings
from django.utils import timezone as django_timezone

from indieweb import webmention_microformats
from indieweb.models import Profile, Webmention, WebmentionNestedResponse, WebmentionSourceSnapshot
from indieweb.processors import WebmentionProcessor, process_queued_webmention
from indieweb.sanitizers import sanitize_remote_webmention_url, sanitize_webmention_html


def _source_response(*, status_code, text="", content_type="text/html", headers=None):
    """Build an httpx.Response for source/vouch fetch tests."""
    if headers is None:
        headers = {"content-type": content_type}
    return httpx.Response(status_code, headers=headers, text=text)


def _make_test_http_client(handler):
    """Build an ``httpx.Client`` backed by ``MockTransport``."""
    return httpx.Client(transport=httpx.MockTransport(handler))


def _build_response_handler(*, return_value, side_effect):
    """Return a request->response callable matching legacy Mock semantics."""
    fixed_exc: BaseException | None = None
    if side_effect is not None:
        if isinstance(side_effect, BaseException):
            fixed_exc = side_effect
        elif callable(side_effect) and not hasattr(side_effect, "__iter__"):
            return side_effect
        else:
            sequence = iter(list(side_effect))

            def from_sequence(request: httpx.Request) -> httpx.Response:
                item = next(sequence)
                if isinstance(item, BaseException):
                    raise item
                return item(request) if callable(item) else item

            return from_sequence
    elif isinstance(return_value, BaseException):
        fixed_exc = return_value
    else:
        assert return_value is not None, "Pass return_value or side_effect to _processor_client"

    if fixed_exc is not None:

        def raise_fixed(_request: httpx.Request) -> httpx.Response:
            raise fixed_exc

        return raise_fixed

    def fixed_response(_request: httpx.Request) -> httpx.Response:
        return return_value

    return fixed_response


@contextmanager
def _processor_client(processor, *, return_value=None, side_effect=None):
    """Inject a MockTransport-backed ``httpx.Client`` into ``processor`` for the duration.

    Mirrors the legacy ``mock_client.get.return_value`` / ``side_effect``
    semantics. ``return_value`` answers every request with the same
    ``httpx.Response``; ``side_effect`` accepts an exception, a callable
    ``request -> response``, or an iterable of responses/callables/exceptions.

    Yields the list of captured ``httpx.Request`` objects.
    """
    handler = _build_response_handler(return_value=return_value, side_effect=side_effect)

    captured: list[httpx.Request] = []

    def wrapped(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return handler(request)

    client = _make_test_http_client(wrapped)
    original = processor._injected_client
    processor._injected_client = client
    try:
        yield captured
    finally:
        processor._injected_client = original
        client.close()


@pytest.mark.parametrize(
    "value",
    [
        "javascript:alert(1)",
        "data:image/svg+xml,<svg onload=alert(1)>",
        "file:///etc/passwd",
        "ftp://example.com/avatar.jpg",
        "http://[broken",
        "/relative/path",
    ],
)
def test_sanitize_remote_webmention_url_blanks_unsafe_values(value):
    """Remote Webmention URL fields only accept absolute HTTP(S) URLs."""
    assert sanitize_remote_webmention_url(value) == ""


@pytest.mark.parametrize("value", ["http://example.com/author", "https://example.com/avatar.jpg"])
def test_sanitize_remote_webmention_url_allows_http_urls(value):
    """Remote Webmention URL sanitization preserves absolute HTTP(S) URLs."""
    assert sanitize_remote_webmention_url(value) == value


@pytest.mark.parametrize(
    "value",
    [
        "https://attacker.example@trusted.example/post",
        "https://attacker.example:secret@trusted.example/post",
        "http://user@trusted.example/post",
    ],
)
def test_sanitize_remote_webmention_url_rejects_userinfo(value):
    """URLs with userinfo are a phishing vector and must be dropped at sanitization.

    A hostile sender can craft ``https://trusted.example@attacker.example/`` so
    the leading authority looks like a familiar host. The sanitizer must
    return an empty string for any URL that carries a user or password
    component, even when the rest of the URL would otherwise validate.
    """
    assert sanitize_remote_webmention_url(value) == ""


def test_sanitize_webmention_html_drops_relative_url_attributes():
    """Remote HTML fragments cannot create same-origin-looking relative links."""
    sanitized = sanitize_webmention_html(
        '<p><a href="/admin">local link</a> '
        '<a href="https://example.com/post">remote link</a> '
        '<blockquote cite="/private">quote</blockquote></p>'
    )

    assert 'href="/admin"' not in sanitized
    assert 'cite="/private"' not in sanitized
    assert 'href="https://example.com/post"' in sanitized


@pytest.mark.django_db
class TestWebmentionProcessor:
    """Test cases for the WebmentionProcessor class."""

    @pytest.fixture
    def processor(self):
        """Create a WebmentionProcessor instance."""
        return WebmentionProcessor()

    @pytest.fixture
    def factory(self):
        """Create a RequestFactory instance."""
        return RequestFactory()

    def test_verify_target_link_accepts_exact_absolute_link(self, processor):
        """Test that exact absolute target links still verify."""
        target_url = "https://mysite.com/article"
        html_content = f'<html><body><a href="{target_url}">Link</a></body></html>'

        assert processor._verify_target_link(html_content, target_url) is True

    def test_verify_target_link_rejects_template_link(self, processor):
        """Links inside template content are not rendered source links."""
        target_url = "https://mysite.com/article"
        html_content = f'<html><body><template><a href="{target_url}">Link</a></template></body></html>'

        assert processor._verify_target_link(html_content, target_url) is False

    def test_verify_target_link_rejects_noscript_link(self, processor):
        """Links inside noscript content are not accepted for source verification."""
        target_url = "https://mysite.com/article"
        html_content = f'<html><body><noscript><a href="{target_url}">Link</a></noscript></body></html>'

        assert processor._verify_target_link(html_content, target_url) is False

    def test_verify_target_link_rejects_comment_link(self, processor):
        """Links inside HTML comments are not accepted for source verification."""
        target_url = "https://mysite.com/article"
        html_content = f'<html><body><!-- <a href="{target_url}">Link</a> --></body></html>'

        assert processor._verify_target_link(html_content, target_url) is False

    def test_content_value_text_token_does_not_verify_without_rendered_link(self, processor):
        """Plain-text URL tokens in parsed content are not standalone source-link proof."""
        target_url = "https://mysite.com/article"
        content = {
            "html": "<p>Plain text mention without a link</p>",
            "value": f"Plain text mention {target_url}",
        }

        assert processor._content_links_to_target(content, target_url) is False

    def test_content_html_rendered_link_still_verifies(self, processor):
        """Rendered content links still identify the mentioning h-entry."""
        target_url = "https://mysite.com/article"
        content = {
            "html": f'<p>Rendered <a href="{target_url}">link</a></p>',
            "value": "Rendered link",
        }

        assert processor._content_links_to_target(content, target_url) is True

    def test_verify_target_link_matches_source_fragment_variant(self, processor):
        """Test that a source link with a fragment matches a target without it."""
        target_url = "https://mysite.com/article"
        html_content = '<html><body><a href="https://mysite.com/article#comments">Link</a></body></html>'

        assert processor._verify_target_link(html_content, target_url) is True

    def test_verify_target_link_matches_submitted_fragment_variant(self, processor):
        """Test that a submitted target with a fragment matches a source link without it."""
        target_url = "https://mysite.com/article#comments"
        html_content = '<html><body><a href="https://mysite.com/article">Link</a></body></html>'

        assert processor._verify_target_link(html_content, target_url) is True

    def test_verify_target_link_matches_scheme_and_host_case_variants(self, processor):
        """Test that scheme and host case differences are ignored."""
        target_url = "https://mysite.com/Post"
        html_content = '<html><body><a href="HTTPS://MySite.COM/Post">Link</a></body></html>'

        assert processor._verify_target_link(html_content, target_url) is True

    def test_verify_target_link_matches_leading_www_variant(self, processor):
        """Test that leading www on the host is ignored during target matching."""
        target_url = "https://mysite.com/article"
        html_content = '<html><body><a href="https://www.mysite.com/article">Link</a></body></html>'

        assert processor._verify_target_link(html_content, target_url) is True

    def test_verify_target_link_matches_trailing_slash_variant(self, processor):
        """Test that one trailing slash on non-root paths is ignored."""
        target_url = "https://mysite.com/article"
        html_content = '<html><body><a href="https://mysite.com/article/">Link</a></body></html>'

        assert processor._verify_target_link(html_content, target_url) is True

    def test_verify_target_link_matches_query_parameter_order_variant(self, processor):
        """Test that query parameter ordering is ignored."""
        target_url = "https://mysite.com/article?a=1&b=2"
        html_content = '<html><body><a href="https://mysite.com/article?b=2&a=1">Link</a></body></html>'

        assert processor._verify_target_link(html_content, target_url) is True

    def test_verify_target_link_rejects_non_anchor_href(self, processor):
        """Non-anchor href carriers (link, base, area) must not satisfy target verification."""
        target_url = "https://mysite.com/article"
        html_content = f'<html><head><link rel="canonical" href="{target_url}"></head></html>'

        assert processor._verify_target_link(html_content, target_url) is False

    @pytest.mark.parametrize(
        ("href", "target_url"),
        [
            ("https://mysite.com/other", "https://mysite.com/article"),
            ("https://mysite.com/article?a=2", "https://mysite.com/article?a=1"),
            ("https://mysite.com/article?a=1&a=1", "https://mysite.com/article?a=1"),
            ("https://mysite.com/foo", "https://mysite.com/Foo"),
            ("https://mysite.com/", "https://mysite.com"),
        ],
    )
    def test_verify_target_link_rejects_non_equivalent_urls(self, processor, href, target_url):
        """Test that genuinely different target URLs do not verify."""
        html_content = f'<html><body><a href="{href}">Link</a></body></html>'

        assert processor._verify_target_link(html_content, target_url) is False

    def test_verify_target_link_handles_malformed_href_without_crashing(self, processor):
        """Test that malformed href values do not crash target verification."""
        html_content = '<html><body><a href="http://[broken">Link</a></body></html>'

        assert processor._verify_target_link(html_content, "https://mysite.com/article") is False

    def test_processor_fetches_source_url(self, processor):
        """Test that processor fetches the source URL."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"

        with _processor_client(
            processor,
            return_value=httpx.Response(
                200,
                headers={"content-type": "text/html"},
                text='<html><body><a href="https://mysite.com/article">Link</a></body></html>',
            ),
        ) as captured:
            webmention = processor.process_webmention(source_url, target_url)

            assert len(captured) == 1
            assert str(captured[0].url) == source_url
            assert dict(captured[0].headers).get("user-agent") == "django-indieweb/1.0"
            assert webmention.status == "verified"

    def test_processor_serializes_writes_and_fetches_outside_row_lock(self, processor):
        """Writes run under select_for_update; the source fetch happens before the lock."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"

        events: list[str] = []
        original_select_for_update = QuerySet.select_for_update

        def spying_select_for_update(queryset, *args, **kwargs):
            if queryset.model is Webmention:
                events.append("lock")
            return original_select_for_update(queryset, *args, **kwargs)

        def fetching_handler(request: httpx.Request) -> httpx.Response:
            events.append("fetch")
            return httpx.Response(
                200,
                headers={"content-type": "text/html"},
                text=f'<html><body><a href="{target_url}">Link</a></body></html>',
            )

        with (
            patch.object(QuerySet, "select_for_update", spying_select_for_update),
            _processor_client(processor, side_effect=[fetching_handler]),
        ):
            webmention = processor.process_webmention(source_url, target_url)

        # Source fetch must run before the row lock is acquired so a slow source
        # cannot hold the lock open and block duplicate receives for the same pair.
        assert "fetch" in events
        assert "lock" in events
        assert events.index("fetch") < events.index("lock")
        assert webmention.status == "verified"

    @override_settings(INDIEWEB_WEBMENTION_FETCH_MAX_BYTES=10)
    def test_processor_marks_oversized_source_failed_without_snapshot(self, processor):
        """Source responses over the decoded byte cap fail without storing raw HTML."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"
        html_content = f'<html><body><a href="{target_url}">Link</a></body></html>'

        with _processor_client(processor, return_value=_source_response(status_code=200, text=html_content)):
            webmention = processor.process_webmention(source_url, target_url)

        assert webmention.status == "failed"
        assert not WebmentionSourceSnapshot.objects.filter(webmention=webmention).exists()

    @override_settings(INDIEWEB_WEBMENTION_NESTED_RESPONSE_MAX_DEPTH=2)
    def test_nested_h_entries_respects_depth_cap(self, processor):
        """Deep h-entry descendants are ignored after the configured depth."""
        item = {
            "children": [
                {
                    "type": ["h-entry"],
                    "properties": {"uid": ["https://example.com/one"]},
                    "children": [
                        {
                            "type": ["h-entry"],
                            "properties": {"uid": ["https://example.com/two"]},
                            "children": [
                                {
                                    "type": ["h-entry"],
                                    "properties": {"uid": ["https://example.com/three"]},
                                }
                            ],
                        }
                    ],
                }
            ]
        }

        nested = webmention_microformats.nested_h_entries(item)

        assert [entry["properties"]["uid"][0] for entry in nested] == [
            "https://example.com/one",
            "https://example.com/two",
        ]

    @override_settings(INDIEWEB_WEBMENTION_NESTED_RESPONSE_MAX_CANDIDATES=2)
    def test_nested_h_entries_respects_candidate_cap(self, processor):
        """Only the configured number of nested h-entry candidates is returned."""
        item = {
            "children": [
                {"type": ["h-entry"], "properties": {"uid": [f"https://example.com/{index}"]}} for index in range(5)
            ]
        }

        assert len(webmention_microformats.nested_h_entries(item)) == 2

    def test_search_for_any_h_entry_handles_deeply_nested_children(self, processor):
        """Deep ``children`` chains do not crash the fallback h-entry walk.

        Lowering ``sys.setrecursionlimit`` confirms the walk is iterative: the original
        recursive implementation would blow the stack on a 200-level chain at this limit.
        """
        leaf = {"type": ["h-entry"], "properties": {"uid": ["https://example.com/leaf"]}}
        node: dict = leaf
        for _ in range(200):
            node = {"type": ["h-feed"], "children": [node]}

        previous_limit = sys.getrecursionlimit()
        sys.setrecursionlimit(100)
        try:
            result = webmention_microformats.find_mentioning_entry({"items": [node]}, "https://mysite.com/")
        finally:
            sys.setrecursionlimit(previous_limit)
        # Fallback returns None when the leaf is past the depth cap; the key contract is
        # "does not raise RecursionError".
        assert result is None or result is leaf

    def test_search_for_any_h_entry_terminates_within_item_budget(self, processor):
        """A wide tree of non-matching items terminates within the configured item budget."""
        siblings = [{"type": ["h-something"], "properties": {"name": [f"item-{index}"]}} for index in range(5000)]
        # No h-entry exists; the fallback must terminate (does not loop or crash).
        assert webmention_microformats.find_mentioning_entry({"items": siblings}, "https://mysite.com/") is None

    def test_collect_page_level_h_cards_handles_deeply_nested_children(self, processor):
        """Deeply nested non-h-entry children do not blow the recursion limit."""
        leaf = {"type": ["h-card"], "properties": {"name": ["leaf"]}}
        node: dict = leaf
        for _ in range(200):
            node = {"type": ["h-feed"], "children": [node]}

        previous_limit = sys.getrecursionlimit()
        sys.setrecursionlimit(100)
        try:
            author = webmention_microformats.extract_author({}, {"items": [node]}, "https://example.com/")
        finally:
            sys.setrecursionlimit(previous_limit)
        assert author == {}

    def test_search_items_for_h_card_id_handles_deeply_nested_children(self, processor):
        """Deeply nested h-card-by-id lookups do not blow the recursion limit."""
        leaf = {"type": ["h-card"], "id": "leaf", "properties": {"name": ["leaf"]}}
        node: dict = leaf
        for _ in range(200):
            node = {"type": ["h-feed"], "children": [node]}

        previous_limit = sys.getrecursionlimit()
        sys.setrecursionlimit(100)
        try:
            result = webmention_microformats._find_h_card_by_id({"items": [node]}, "leaf")
        finally:
            sys.setrecursionlimit(previous_limit)
        assert result is None or result is leaf

    def test_fallback_authorship_finds_page_level_h_card_on_typical_page(self, processor):
        """Normal-shaped pages still surface a single page-level h-card as the fallback author."""
        parsed = {
            "items": [
                {
                    "type": ["h-card"],
                    "properties": {
                        "name": ["Alice"],
                        "url": ["https://example.com/"],
                        "photo": ["https://example.com/avatar.jpg"],
                    },
                },
                {
                    "type": ["h-feed"],
                    "children": [
                        {
                            "type": ["h-entry"],
                            "properties": {"name": ["First post"]},
                        }
                    ],
                },
            ]
        }
        author = webmention_microformats.extract_author({}, parsed, "https://example.com/")

        assert author == {
            "name": "Alice",
            "url": "https://example.com/",
            "photo": "https://example.com/avatar.jpg",
        }

    def test_processor_stores_vouch_without_verification_when_policy_unset(self, processor):
        """Test submitted Vouch metadata is stored without extra fetching by default."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"
        vouch_url = "https://trusted.example/vouch-for-example"
        html_content = f'<html><body><a href="{target_url}">Link</a></body></html>'

        with _processor_client(
            processor,
            return_value=_source_response(status_code=200, text=html_content),
        ) as captured:
            webmention = processor.process_webmention(source_url, target_url, vouch_url=vouch_url)

            assert webmention.status == "verified"
            assert webmention.vouch_url == vouch_url
            assert webmention.vouch_verified_at is None
            assert len(captured) == 1
            assert str(captured[0].url) == source_url
            assert dict(captured[0].headers).get("user-agent") == "django-indieweb/1.0"

    def test_processor_without_vouch_does_not_clear_existing_vouch(self, processor):
        """Test synchronous duplicate processing preserves existing Vouch metadata."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"
        vouch_url = "https://trusted.example/vouch-for-example"
        vouch_verified_at = django_timezone.now() - timedelta(days=1)
        Webmention.objects.create(
            source_url=source_url,
            target_url=target_url,
            vouch_url=vouch_url,
            vouch_verified_at=vouch_verified_at,
        )
        html_content = f'<html><body><a href="{target_url}">Link</a></body></html>'

        with _processor_client(processor, return_value=_source_response(status_code=200, text=html_content)):
            webmention = processor.process_webmention(source_url, target_url)

            assert webmention.status == "verified"
            assert webmention.vouch_url == vouch_url
            assert webmention.vouch_verified_at == vouch_verified_at

    @override_settings(INDIEWEB_WEBMENTION_VOUCH_TRUSTED_DOMAINS=("trusted.example",))
    def test_repeat_submission_with_failing_vouch_keeps_previous_verified_metadata(self, processor):
        """A repeat submission whose new vouch fails verification must NOT downgrade
        a row that already has a verified vouch."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"
        original_vouch_url = "https://trusted.example/vouch-for-example"
        original_verified_at = django_timezone.now() - timedelta(days=1)
        Webmention.objects.create(
            source_url=source_url,
            target_url=target_url,
            vouch_url=original_vouch_url,
            vouch_verified_at=original_verified_at,
        )
        new_vouch_url = "https://trusted.example/vouch-for-other"
        source_html = f'<html><body><a href="{target_url}">Link</a></body></html>'
        # Vouch HTML deliberately does NOT link to the source domain, so verification fails.
        failing_vouch_html = '<html><body><a href="https://someone-else.example/">No</a></body></html>'

        with _processor_client(
            processor,
            side_effect=[
                _source_response(status_code=200, text=source_html),
                _source_response(status_code=200, text=failing_vouch_html),
            ],
        ):
            webmention = processor.process_webmention(source_url, target_url, vouch_url=new_vouch_url)

        webmention.refresh_from_db()
        assert webmention.vouch_url == original_vouch_url
        assert webmention.vouch_verified_at == original_verified_at

    @override_settings(INDIEWEB_WEBMENTION_VOUCH_TRUSTED_DOMAINS=("trusted.example",))
    def test_repeat_submission_with_succeeding_vouch_replaces_verified_metadata(self, processor):
        """A repeat submission whose new vouch succeeds replaces the metadata."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"
        original_vouch_url = "https://trusted.example/vouch-for-example"
        original_verified_at = django_timezone.now() - timedelta(days=1)
        Webmention.objects.create(
            source_url=source_url,
            target_url=target_url,
            vouch_url=original_vouch_url,
            vouch_verified_at=original_verified_at,
        )
        new_vouch_url = "https://trusted.example/vouch-for-other"
        source_html = f'<html><body><a href="{target_url}">Link</a></body></html>'
        succeeding_vouch_html = '<html><body><a href="https://example.com/">Yes</a></body></html>'

        with _processor_client(
            processor,
            side_effect=[
                _source_response(status_code=200, text=source_html),
                _source_response(status_code=200, text=succeeding_vouch_html),
            ],
        ):
            webmention = processor.process_webmention(source_url, target_url, vouch_url=new_vouch_url)

        webmention.refresh_from_db()
        assert webmention.vouch_url == new_vouch_url
        assert webmention.vouch_verified_at is not None
        assert webmention.vouch_verified_at > original_verified_at

    @override_settings(INDIEWEB_WEBMENTION_VOUCH_TRUSTED_DOMAINS=("trusted.example",))
    def test_processor_verifies_trusted_vouch_linking_to_source_domain(self, processor):
        """Test opt-in Vouch verification fetches trusted vouchers in processor-owned logic."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"
        vouch_url = "https://trusted.example/vouch-for-example"
        source_html = f'<html><body><a href="{target_url}">Link</a></body></html>'
        vouch_html = '<html><body><a href="https://example.com/">Example</a></body></html>'

        with _processor_client(
            processor,
            side_effect=[
                _source_response(status_code=200, text=source_html),
                _source_response(status_code=200, text=vouch_html),
            ],
        ) as captured:
            webmention = processor.process_webmention(source_url, target_url, vouch_url=vouch_url)

            assert webmention.status == "verified"
            assert webmention.vouch_url == vouch_url
            assert webmention.vouch_verified_at is not None
            assert str(captured[0].url) == source_url
            assert str(captured[1].url) == vouch_url

    @override_settings(
        INDIEWEB_WEBMENTION_VOUCH_TRUST_POLICY="tests.vouch_policies.trust_submitted_and_final",
        INDIEWEB_WEBMENTION_VOUCH_TRUSTED_DOMAINS=("other.example",),
    )
    def test_processor_verifies_vouch_with_trust_policy(self, processor):
        """Test a configured trust policy decides submitted and final Vouch URL trust."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"
        vouch_url = "https://trusted.example/vouch-for-example"
        final_vouch_url = "https://trusted.example/final-vouch"
        source_html = f'<html><body><a href="{target_url}">Link</a></body></html>'
        vouch_html = '<html><body><a href="https://example.com/">Example</a></body></html>'

        with _processor_client(
            processor,
            side_effect=[
                _source_response(status_code=200, text=source_html),
                _source_response(status_code=302, headers={"Location": final_vouch_url}),
                _source_response(status_code=200, text=vouch_html),
            ],
        ) as captured:
            webmention = processor.process_webmention(source_url, target_url, vouch_url=vouch_url)

            assert webmention.status == "verified"
            assert webmention.vouch_verified_at is not None
            assert str(captured[0].url) == source_url
            assert str(captured[1].url) == vouch_url
            assert str(captured[2].url) == final_vouch_url

    @override_settings(INDIEWEB_WEBMENTION_VOUCH_TRUST_POLICY="tests.vouch_policies.reject_submitted")
    def test_processor_policy_rejects_submitted_vouch_without_fetching_it(self, processor):
        """Test trust-policy rejection before fetch fails Vouch verification."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"
        source_html = f'<html><body><a href="{target_url}">Link</a></body></html>'

        with _processor_client(
            processor,
            return_value=_source_response(status_code=200, text=source_html),
        ) as captured:
            webmention = processor.process_webmention(
                source_url,
                target_url,
                vouch_url="https://trusted.example/vouch-for-example",
            )

            assert webmention.status == "failed"
            assert webmention.vouch_verified_at is None
            assert len(captured) == 1
            assert str(captured[0].url) == source_url
            assert dict(captured[0].headers).get("user-agent") == "django-indieweb/1.0"

    @override_settings(INDIEWEB_WEBMENTION_VOUCH_TRUST_POLICY="tests.vouch_policies.reject_final")
    def test_processor_policy_rejects_final_vouch_after_redirect(self, processor):
        """Test trust-policy rejection after redirects fails Vouch verification."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"
        vouch_url = "https://trusted.example/vouch-for-example"
        final_vouch_url = "https://untrusted.example/final-vouch"
        source_html = f'<html><body><a href="{target_url}">Link</a></body></html>'
        vouch_html = '<html><body><a href="https://example.com/">Example</a></body></html>'

        with _processor_client(
            processor,
            side_effect=[
                _source_response(status_code=200, text=source_html),
                _source_response(status_code=302, headers={"Location": final_vouch_url}),
                _source_response(status_code=200, text=vouch_html),
            ],
        ) as captured:
            webmention = processor.process_webmention(source_url, target_url, vouch_url=vouch_url)

            assert webmention.status == "failed"
            assert webmention.vouch_verified_at is None
            assert str(captured[2].url) == final_vouch_url

    @pytest.mark.parametrize(
        "policy_path",
        [
            "tests.vouch_policies.missing_policy",
            "tests.vouch_policies.non_callable",
            "tests.vouch_policies.raises",
        ],
    )
    def test_processor_vouch_policy_misconfiguration_fails_closed(self, processor, settings, policy_path):
        """Test bad policy imports, non-callables, and exceptions fail Vouch verification."""
        settings.INDIEWEB_WEBMENTION_VOUCH_TRUST_POLICY = policy_path
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"
        source_html = f'<html><body><a href="{target_url}">Link</a></body></html>'

        with _processor_client(
            processor,
            return_value=_source_response(status_code=200, text=source_html),
        ) as captured:
            webmention = processor.process_webmention(
                source_url,
                target_url,
                vouch_url="https://trusted.example/vouch-for-example",
            )

            assert webmention.status == "failed"
            assert webmention.vouch_verified_at is None
            assert len(captured) == 1
            assert str(captured[0].url) == source_url
            assert dict(captured[0].headers).get("user-agent") == "django-indieweb/1.0"

    @override_settings(INDIEWEB_WEBMENTION_VOUCH_TRUSTED_DOMAINS=("trusted.example",))
    def test_processor_preserves_parsed_fields_after_successful_vouch_verification(self, processor):
        """Test successful Vouch verification does not overwrite parsed microformats fields."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"
        vouch_url = "https://trusted.example/vouch-for-example"
        source_html = f"""
        <html>
        <body>
            <article class="h-entry">
                <div class="p-author h-card">
                    <a class="p-name u-url" href="https://author.example/">Jane Doe</a>
                </div>
                <div class="e-content">
                    <p>Hello from Vouch <a href="{target_url}">target</a></p>
                </div>
            </article>
        </body>
        </html>
        """
        vouch_html = '<html><body><a href="https://example.com/">Example</a></body></html>'

        with _processor_client(
            processor,
            side_effect=[
                _source_response(status_code=200, text=source_html),
                _source_response(status_code=200, text=vouch_html),
            ],
        ):
            webmention = processor.process_webmention(source_url, target_url, vouch_url=vouch_url)

        webmention.refresh_from_db()
        assert webmention.status == "verified"
        assert webmention.vouch_verified_at is not None
        assert webmention.author_name == "Jane Doe"
        assert webmention.author_url == "https://author.example/"
        assert "Hello from Vouch" in webmention.content
        assert "Hello from Vouch" in webmention.content_html
        assert webmention.source_snapshot.raw_source_html == source_html
        assert webmention.source_snapshot.content_digest == hashlib.sha256(source_html.encode("utf-8")).hexdigest()

    @override_settings(INDIEWEB_WEBMENTION_VOUCH_TRUSTED_DOMAINS=("trusted.example",))
    def test_processor_fails_untrusted_vouch_without_fetching_it(self, processor):
        """Test Vouch verification rejects untrusted voucher domains before fetch."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"
        source_html = f'<html><body><a href="{target_url}">Link</a></body></html>'

        with _processor_client(
            processor,
            return_value=_source_response(status_code=200, text=source_html),
        ) as captured:
            webmention = processor.process_webmention(
                source_url,
                target_url,
                vouch_url="https://untrusted.example/vouch-for-example",
            )

            assert webmention.status == "failed"
            assert webmention.vouch_verified_at is None
            assert len(captured) == 1
            assert str(captured[0].url) == source_url
            assert dict(captured[0].headers).get("user-agent") == "django-indieweb/1.0"

    @override_settings(INDIEWEB_WEBMENTION_VOUCH_TRUSTED_DOMAINS=("trusted.example",))
    def test_processor_fails_vouch_that_does_not_link_to_source_domain(self, processor):
        """Test Vouch verification rejects vouchers that do not link to the source domain."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"
        vouch_url = "https://trusted.example/vouch-for-example"
        source_html = f'<html><body><a href="{target_url}">Link</a></body></html>'
        vouch_html = '<html><body><a href="https://someone-else.example/">Elsewhere</a></body></html>'

        with _processor_client(
            processor,
            side_effect=[
                _source_response(status_code=200, text=source_html),
                _source_response(status_code=200, text=vouch_html),
            ],
        ):
            webmention = processor.process_webmention(source_url, target_url, vouch_url=vouch_url)

            assert webmention.status == "failed"
            assert webmention.vouch_verified_at is None

    @override_settings(INDIEWEB_WEBMENTION_VOUCH_REQUIRED=True)
    def test_processor_fails_missing_vouch_when_required(self, processor):
        """Test deployments can require Vouch without changing the endpoint request path."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"
        source_html = f'<html><body><a href="{target_url}">Link</a></body></html>'

        with _processor_client(processor, return_value=_source_response(status_code=200, text=source_html)):
            webmention = processor.process_webmention(source_url, target_url)

            assert webmention.status == "failed"
            assert webmention.vouch_url == ""

    @override_settings(INDIEWEB_WEBMENTION_VOUCH_REQUIRED=True)
    def test_processor_required_vouch_without_trust_configuration_fails_closed(self, processor):
        """Test required mode needs an explicit trust policy or domain allowlist."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"
        source_html = f'<html><body><a href="{target_url}">Link</a></body></html>'

        with _processor_client(
            processor,
            return_value=_source_response(status_code=200, text=source_html),
        ) as captured:
            webmention = processor.process_webmention(
                source_url,
                target_url,
                vouch_url="https://mysite.com/vouch-for-example",
            )

            assert webmention.status == "failed"
            assert webmention.vouch_verified_at is None
            assert len(captured) == 1
            assert str(captured[0].url) == source_url
            assert dict(captured[0].headers).get("user-agent") == "django-indieweb/1.0"

    @override_settings(INDIEWEB_WEBMENTION_VOUCH_TRUSTED_DOMAINS=("trusted.example",))
    def test_process_queued_webmention_verifies_stored_vouch(self):
        source_url = "https://example.com/post"
        target_url = "https://mysite.example/article"
        vouch_url = "https://trusted.example/vouch"
        webmention = Webmention.objects.create(source_url=source_url, target_url=target_url, vouch_url=vouch_url)
        responses = {
            source_url: f'<a href="{target_url}">Target</a>',
            vouch_url: f'<a href="{source_url}">Source</a>',
        }

        def handler(request):
            return _source_response(status_code=200, text=responses[str(request.url)])

        with _make_test_http_client(handler) as client:
            result = process_queued_webmention(webmention.pk, client=client)

        assert result.pk == webmention.pk
        assert result.status == "verified"
        assert result.vouch_url == vouch_url and result.vouch_verified_at is not None

    def test_process_queued_webmention_creates_source_snapshot(self):
        """Test the worker helper can create snapshots through WebmentionProcessor."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"
        webmention = Webmention.objects.create(source_url=source_url, target_url=target_url)
        html_content = f'<html><body><a href="{target_url}">Link</a></body></html>'

        def handler(request: httpx.Request) -> httpx.Response:
            return _source_response(status_code=200, text=html_content)

        result = process_queued_webmention(webmention.pk, client=_make_test_http_client(handler))

        assert result.status == "verified"
        snapshot = result.source_snapshot
        assert snapshot.raw_source_html == html_content
        assert snapshot.content_digest == hashlib.sha256(html_content.encode("utf-8")).hexdigest()

    def test_process_queued_webmention_creates_nested_responses(self):
        """Test the worker helper can create child responses through WebmentionProcessor."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"
        webmention = Webmention.objects.create(source_url=source_url, target_url=target_url)
        html_content = f'''
        <html><body>
            <article class="h-entry">
                <a class="u-in-reply-to" href="{target_url}">Reply</a>
                <article class="h-entry"><a class="u-url" href="/comments/child">Child</a></article>
            </article>
        </body></html>
        '''

        def handler(request: httpx.Request) -> httpx.Response:
            return _source_response(status_code=200, text=html_content)

        result = process_queued_webmention(webmention.pk, client=_make_test_http_client(handler))

        assert result.status == "verified"
        child = WebmentionNestedResponse.objects.get(webmention=result)
        assert child.identity == "https://example.com/comments/child"
        assert child.status == "verified"

    def test_process_queued_webmention_raises_for_missing_row(self):
        """Test the public worker helper surfaces missing queued rows."""
        with pytest.raises(Webmention.DoesNotExist):
            process_queued_webmention(99999)

    def test_processor_follows_source_redirect_and_preserves_submitted_urls(self, processor):
        """Test source redirects verify the submitted source/target row."""
        source_url = "https://example.com/post"
        final_url = "https://cdn.example.com/posts/post"
        target_url = "https://mysite.com/article"
        html_content = f'<html><body><a href="{target_url}">Link</a></body></html>'

        with _processor_client(
            processor,
            side_effect=[
                _source_response(status_code=302, headers={"Location": final_url}),
                _source_response(status_code=200, text=html_content),
            ],
        ) as captured:
            webmention = processor.process_webmention(source_url, target_url)

            assert webmention.status == "verified"
            assert webmention.source_url == source_url
            assert webmention.target_url == target_url
            assert str(captured[0].url) == source_url
            assert str(captured[1].url) == final_url

    @pytest.mark.parametrize("queued", [False, True])
    @pytest.mark.parametrize("location", ["/article", "https://www.mysite.com/article/#comments"])
    def test_source_that_redirects_to_its_target_is_no_mention(self, processor, location, queued):
        """A moved page that links to itself is no mention, not even one that was verified before the move."""
        source_url = "https://mysite.com/old-article"
        target_url = "https://mysite.com/article"
        existing = Webmention.objects.create(
            source_url=source_url,
            target_url=target_url,
            status="verified",
            verified_at=django_timezone.now(),
        )
        responses = [
            _source_response(status_code=301, headers={"Location": location}),
            _source_response(status_code=200, text=f'<a class="u-url" href="{target_url}">Permalink</a>'),
        ]

        if queued:
            client = _make_test_http_client(_build_response_handler(return_value=None, side_effect=responses))
            process_queued_webmention(existing.pk, client=client)
        else:
            with _processor_client(processor, side_effect=responses):
                processor.process_webmention(source_url, target_url)

        existing.refresh_from_db()
        assert existing.status == "failed"
        assert existing.verified_at is None

    @pytest.mark.parametrize("location", ["/new-article", "/article?page=2"])
    def test_source_that_redirects_to_another_page_of_the_site_can_mention(self, processor, location):
        """Only the target itself is refused after a redirect."""
        target_url = "https://mysite.com/article"

        with _processor_client(
            processor,
            side_effect=[
                _source_response(status_code=301, headers={"Location": location}),
                _source_response(status_code=200, text=f'<a href="{target_url}">Link</a>'),
            ],
        ):
            webmention = processor.process_webmention("https://mysite.com/old-article", target_url)

        assert webmention.status == "verified"

    def test_processor_resolves_relative_source_redirect_location(self, processor):
        """Test relative source redirect locations resolve against the redirecting URL."""
        source_url = "https://example.com/posts/original"
        target_url = "https://mysite.com/article"
        html_content = f'<html><body><a href="{target_url}">Link</a></body></html>'

        with _processor_client(
            processor,
            side_effect=[
                _source_response(status_code=302, headers={"Location": "/posts/final"}),
                _source_response(status_code=200, text=html_content),
            ],
        ) as captured:
            webmention = processor.process_webmention(source_url, target_url)

            assert webmention.status == "verified"
            assert str(captured[1].url) == "https://example.com/posts/final"

    def test_processor_uses_final_source_url_as_microformats_base_after_redirect(self, processor):
        """Test relative author URLs resolve against the final redirected source URL."""
        source_url = "https://old.example.com/posts/original"
        final_url = "https://new.example.com/final/post"
        target_url = "https://mysite.com/article"
        html_content = f'''
        <html>
        <body>
            <article class="h-entry">
                <div class="p-author h-card">
                    <img class="u-photo" src="avatar.jpg" alt="Jane">
                    <a class="p-name u-url" href="author">Jane Doe</a>
                </div>
                <div class="e-content">
                    Content with <a href="{target_url}">link</a>
                </div>
            </article>
        </body>
        </html>
        '''

        with _processor_client(
            processor,
            side_effect=[
                _source_response(status_code=301, headers={"Location": final_url}),
                _source_response(status_code=200, text=html_content),
            ],
        ):
            webmention = processor.process_webmention(source_url, target_url)

            assert webmention.status == "verified"
            assert webmention.author_url == "https://new.example.com/final/author"
            assert webmention.author_photo == "https://new.example.com/final/avatar.jpg"

    def test_processor_sanitizes_remote_webmention_content_html(self, processor):
        """Remote rich content is allowlist-sanitized before it is stored."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"
        html_content = f'''
        <html>
        <body>
            <article class="h-entry">
                <div class="e-content">
                    <p onclick="alert(1)">Safe <strong>formatting</strong>
                        <a href="{target_url}">target</a>
                        <a href="javascript:alert(1)">bad link</a>
                        <a href="data:text/html,evil">bad data</a>
                    </p>
                    <script>alert(1)</script>
                    <svg onload="alert(1)"><circle></circle></svg>
                    <form action="https://evil.example"><input name="x"></form>
                    <iframe src="https://evil.example/frame"></iframe>
                    <style>body {{ background: url(javascript:alert(1)); }}</style>
                </div>
            </article>
        </body>
        </html>
        '''

        with _processor_client(processor, return_value=_source_response(status_code=200, text=html_content)):
            webmention = processor.process_webmention(source_url, target_url)

        assert webmention.status == "verified"
        assert "<strong>formatting</strong>" in webmention.content_html
        assert f'href="{target_url}"' in webmention.content_html
        assert "<script" not in webmention.content_html
        assert "<svg" not in webmention.content_html
        assert "<form" not in webmention.content_html
        assert "<iframe" not in webmention.content_html
        assert "<style" not in webmention.content_html
        assert "onclick" not in webmention.content_html
        assert "onload" not in webmention.content_html
        assert 'href="javascript:' not in webmention.content_html
        assert 'href="data:' not in webmention.content_html

    def test_processor_blanks_unsafe_remote_author_url_fields(self, processor):
        """Unsafe top-level author URL and photo schemes are not persisted."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"
        html_content = f'''
        <html>
        <body>
            <article class="h-entry">
                <div class="p-author h-card">
                    <a class="p-name u-url" href="javascript:alert(1)">Mallory</a>
                    <img class="u-photo" src="data:image/svg+xml,<svg onload=alert(1)>">
                </div>
                <div class="e-content">
                    Content with <a href="{target_url}">link</a>
                </div>
            </article>
        </body>
        </html>
        '''

        with _processor_client(processor, return_value=_source_response(status_code=200, text=html_content)):
            webmention = processor.process_webmention(source_url, target_url)

        assert webmention.status == "verified"
        assert webmention.author_name == "Mallory"
        assert webmention.author_url == ""
        assert webmention.author_photo == ""

    def test_processor_fails_when_source_redirect_limit_is_exceeded(self, processor):
        """Test excess redirects fail predictably and clear stale verification."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"
        existing = Webmention.objects.create(
            source_url=source_url,
            target_url=target_url,
            status="verified",
            verified_at=django_timezone.now(),
        )

        with _processor_client(
            processor,
            side_effect=[
                _source_response(status_code=302, headers={"Location": f"https://example.com/r{i}"}) for i in range(6)
            ],
        ):
            webmention = processor.process_webmention(source_url, target_url)

            assert webmention.id == existing.id
            assert webmention.status == "failed"
            assert webmention.verified_at is None

    def test_processor_fails_when_source_redirect_lands_on_non_html(self, processor):
        """Test redirected non-HTML source responses remain failed."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"

        with _processor_client(
            processor,
            side_effect=[
                _source_response(status_code=302, headers={"Location": "https://example.com/data.json"}),
                _source_response(status_code=200, text='{"ok": true}', content_type="application/json"),
            ],
        ):
            webmention = processor.process_webmention(source_url, target_url)

            assert webmention.status == "failed"
            assert webmention.verified_at is None

    def test_processor_fails_when_source_redirect_lands_on_non_200(self, processor):
        """Test redirected non-200 source responses remain failed."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"

        with _processor_client(
            processor,
            side_effect=[
                _source_response(status_code=302, headers={"Location": "https://example.com/missing"}),
                _source_response(status_code=404, text="Not found"),
            ],
        ):
            webmention = processor.process_webmention(source_url, target_url)

            assert webmention.status == "failed"
            assert webmention.verified_at is None

    def test_processor_fails_when_source_redirect_uses_unsupported_scheme(self, processor):
        """Test source redirects only continue to HTTP and HTTPS URLs."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"

        with _processor_client(
            processor,
            return_value=_source_response(
                status_code=302,
                headers={"Location": "mailto:a@example.com"},
            ),
        ) as captured:
            webmention = processor.process_webmention(source_url, target_url)

            assert webmention.status == "failed"
            assert len(captured) == 1

    def test_processor_verifies_canonical_equivalent_target_link(self, processor):
        """Test processing succeeds when the source links a canonical-equivalent target."""
        source_url = "https://example.com/canonical-source"
        target_url = "https://mysite.com/article?a=1&b=2"
        html_content = '<html><body><a href="https://www.mysite.com/article/?b=2&a=1#comments">Link</a></body></html>'

        with _processor_client(
            processor,
            return_value=httpx.Response(200, headers={"content-type": "text/html"}, text=html_content),
        ):
            webmention = processor.process_webmention(source_url, target_url)

            assert webmention.status == "verified"
            assert webmention.source_url == source_url
            assert webmention.target_url == target_url

    @override_settings(INDIEWEB_WEBMENTION_FETCH_TOTAL_TIMEOUT_SECONDS=4)
    @pytest.mark.parametrize("vouch", [False, True])
    def test_processor_fails_source_and_vouch_fetches_over_the_total_timeout(self, processor, monkeypatch, vouch):
        """A source or Vouch body that drips past the fetch budget fails the Webmention."""
        from indieweb import http_client

        now = [0.0]
        monkeypatch.setattr(http_client.time, "monotonic", lambda: now[0])
        target_url = "https://mysite.com/article"
        chunks_read = []

        class Drip(httpx.SyncByteStream):
            def __iter__(self):
                for _ in range(20):
                    now[0] += 1
                    chunks_read.append(now[0])
                    yield b"x"

        response = httpx.Response(200, headers={"content-type": "text/html"}, stream=Drip())
        with _processor_client(processor, return_value=response):
            if vouch:
                with pytest.raises(http_client.HTTPTotalTimeoutExceeded):
                    processor._fetch("https://vouch.example/page")
            else:
                webmention = processor.process_webmention("https://example.com/post", target_url)
                assert webmention.status == "failed"
        assert chunks_read == [1.0, 2.0, 3.0, 4.0]

    @pytest.mark.parametrize("value", [0, -1, True, "5", float("inf"), float("nan"), None, 10**400])
    def test_invalid_fetch_total_timeout_setting_falls_back_to_the_default(self, settings, caplog, value):
        from indieweb.processors import _webmention_fetch_total_timeout

        settings.INDIEWEB_WEBMENTION_FETCH_TOTAL_TIMEOUT_SECONDS = value
        assert _webmention_fetch_total_timeout() == 15.0
        assert "Invalid INDIEWEB_WEBMENTION_FETCH_TOTAL_TIMEOUT_SECONDS" in caplog.text

    @pytest.mark.parametrize("value,expected", [(3, 3.0), (0.5, 0.5)])
    def test_fetch_total_timeout_setting_accepts_positive_numbers(self, settings, value, expected):
        from indieweb.processors import _webmention_fetch_total_timeout

        settings.INDIEWEB_WEBMENTION_FETCH_TOTAL_TIMEOUT_SECONDS = value
        assert _webmention_fetch_total_timeout() == expected

    def test_processor_handles_fetch_errors(self, processor):
        """Test that processor handles fetch errors gracefully."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"

        with _processor_client(processor, side_effect=Exception("Network error")):
            webmention = processor.process_webmention(source_url, target_url)

            assert webmention.status == "failed"
            assert webmention.source_url == source_url
            assert webmention.target_url == target_url

    def test_processor_verifies_target_link_exists(self, processor):
        """Test that processor verifies the target link exists in source."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"

        # Test with link present
        present_html = f'<html><body><a href="{target_url}">Link to article</a></body></html>'
        with _processor_client(
            processor,
            return_value=httpx.Response(200, headers={"content-type": "text/html"}, text=present_html),
        ):
            webmention = processor.process_webmention(source_url, target_url)
            assert webmention.status == "verified"

        # Test with link missing
        missing_html = "<html><body>No link here</body></html>"
        with _processor_client(
            processor,
            return_value=httpx.Response(200, headers={"content-type": "text/html"}, text=missing_html),
        ):
            webmention = processor.process_webmention(source_url, target_url)
            assert webmention.status == "failed"

    def test_processor_handles_404_response(self, processor):
        """Test that processor handles 404 responses."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"

        with _processor_client(processor, return_value=httpx.Response(404, text="Not found")):
            webmention = processor.process_webmention(source_url, target_url)
            assert webmention.status == "failed"

    def test_processor_parses_microformats2(self, processor):
        """Test that processor parses microformats2 data."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"

        html_content = f'''
        <html>
        <body>
            <article class="h-entry">
                <div class="p-author h-card">
                    <img class="u-photo" src="https://example.com/avatar.jpg" alt="John Doe">
                    <a class="p-name u-url" href="https://example.com">John Doe</a>
                </div>
                <div class="e-content">
                    <p>Great article! <a href="{target_url}">Check it out</a></p>
                </div>
                <time class="dt-published" datetime="2024-01-15T10:00:00Z">January 15, 2024</time>
            </article>
        </body>
        </html>
        '''

        with _processor_client(
            processor,
            return_value=httpx.Response(200, headers={"content-type": "text/html"}, text=html_content),
        ):
            webmention = processor.process_webmention(source_url, target_url)

            assert webmention.status == "verified"
            assert webmention.author_name == "John Doe"
            assert webmention.author_url == "https://example.com"
            assert webmention.author_photo == "https://example.com/avatar.jpg"
            assert "Great article!" in webmention.content
            assert webmention.published is not None

    def test_extract_published_parses_compact_timezone_offset(self):
        """Python 3.10 requires ISO offsets to include a colon."""
        published = webmention_microformats.extract_published(
            {"properties": {"published": ["2026-05-01T10:00:00+0000"]}}
        )

        assert published is not None
        assert published.isoformat() == "2026-05-01T10:00:00+00:00"

    def test_processor_creates_source_snapshot_after_verified_processing(self, processor):
        """Test verified processing stores the latest fetched source snapshot."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"
        html_content = f'''
        <html>
        <body>
            <article class="h-entry" id="parent">
                <a class="u-in-reply-to" href="{target_url}">In reply to</a>
                <div class="e-content">
                    <p>Parent response</p>
                    <article class="h-entry" id="child-with-id">
                        <p class="p-name">Child with id</p>
                    </article>
                    <article class="h-entry">
                        <a class="u-url" href="/comments/child-with-url">Child with URL</a>
                    </article>
                    <article class="h-entry">
                        <data class="u-uid" value="https://example.com/comments/child-with-uid"></data>
                    </article>
                </div>
            </article>
        </body>
        </html>
        '''

        with _processor_client(processor, return_value=_source_response(status_code=200, text=html_content)):
            webmention = processor.process_webmention(source_url, target_url)

        snapshot = webmention.source_snapshot
        assert snapshot.raw_source_html == html_content
        assert snapshot.final_source_url == source_url
        assert snapshot.content_digest == hashlib.sha256(html_content.encode("utf-8")).hexdigest()
        assert snapshot.fetched_at is not None
        assert snapshot.parsed_h_entry["type"] == ["h-entry"]
        assert snapshot.parsed_h_entry["id"] == "parent"
        assert snapshot.nested_response_identities == [
            "https://example.com/comments/child-with-uid",
            "https://example.com/comments/child-with-url",
            "https://example.com/post#child-with-id",
        ]

    def test_processor_creates_nested_responses_after_verified_processing(self, processor):
        """Test verified processing stores stable nested h-entry responses."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"
        html_content = f'''
        <html>
        <body>
            <article class="h-entry">
                <a class="u-in-reply-to" href="{target_url}">In reply to</a>
                <div class="e-content">
                    Parent response
                    <article class="h-entry">
                        <a class="u-url" href="/comments/child">Permalink</a>
                        <a class="u-in-reply-to" href="{source_url}">Reply</a>
                        <div class="p-author h-card">
                            <a class="p-name u-url" href="/authors/jane">Jane Child</a>
                            <img class="u-photo" src="/authors/jane.jpg">
                        </div>
                        <time class="dt-published" datetime="2026-05-01T10:00:00+00:00">May 1</time>
                        <div class="e-content"><p>Nested reply content</p></div>
                    </article>
                </div>
            </article>
        </body>
        </html>
        '''

        with _processor_client(processor, return_value=_source_response(status_code=200, text=html_content)):
            webmention = processor.process_webmention(source_url, target_url)

        child = WebmentionNestedResponse.objects.get(webmention=webmention)
        assert child.identity == "https://example.com/comments/child"
        assert child.response_url == "https://example.com/comments/child"
        assert child.author_name == "Jane Child"
        assert child.author_url == "https://example.com/authors/jane"
        assert child.author_photo == "https://example.com/authors/jane.jpg"
        assert child.content == "Nested reply content"
        assert child.content_html == "<p>Nested reply content</p>"
        assert child.published is not None
        assert child.mention_type == "reply"
        assert child.status == "verified"
        assert child.verified_at is not None
        assert child.first_seen_at == child.last_seen_at
        assert child.parsed_h_entry["type"] == ["h-entry"]
        assert len(child.content_digest) == 64
        assert child.is_currently_displayable is True

    def test_processor_sanitizes_nested_response_remote_fields(self, processor):
        """Nested response author URLs and HTML content use the same remote sanitizers."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"
        html_content = f'''
        <html>
        <body>
            <article class="h-entry">
                <a class="u-in-reply-to" href="{target_url}">In reply to</a>
                <div class="e-content">
                    Parent response
                    <article class="h-entry">
                        <a class="u-url" href="/comments/unsafe-child">Permalink</a>
                        <a class="u-in-reply-to" href="{source_url}">Reply</a>
                        <div class="p-author h-card">
                            <a class="p-name u-url" href="data:text/html,evil">Nested Mallory</a>
                            <img class="u-photo" src="javascript:alert(1)">
                        </div>
                        <div class="e-content">
                            <p onmouseover="alert(1)">Nested <em>reply</em></p>
                            <script>alert(1)</script>
                            <svg onload="alert(1)"></svg>
                            <iframe src="https://evil.example"></iframe>
                            <a href="javascript:alert(1)">bad child link</a>
                        </div>
                    </article>
                </div>
            </article>
        </body>
        </html>
        '''

        with _processor_client(processor, return_value=_source_response(status_code=200, text=html_content)):
            webmention = processor.process_webmention(source_url, target_url)

        child = WebmentionNestedResponse.objects.get(webmention=webmention)
        assert child.author_name == "Nested Mallory"
        assert child.author_url == ""
        assert child.author_photo == ""
        assert "<em>reply</em>" in child.content_html
        assert "<script" not in child.content_html
        assert "<svg" not in child.content_html
        assert "<iframe" not in child.content_html
        assert "onmouseover" not in child.content_html
        assert 'href="javascript:' not in child.content_html

    def test_processor_duplicate_receive_updates_existing_nested_response(self, processor):
        """Test duplicate processing updates one child row without creating duplicates."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"
        first_html = f'''
        <html><body>
            <article class="h-entry">
                <a class="u-in-reply-to" href="{target_url}">Reply</a>
                <article class="h-entry">
                    <a class="u-url" href="/comments/child">Child</a>
                    <div class="e-content">First nested content</div>
                </article>
            </article>
        </body></html>
        '''
        second_html = f'''
        <html><body>
            <article class="h-entry">
                <a class="u-in-reply-to" href="{target_url}">Reply</a>
                <article class="h-entry">
                    <a class="u-url" href="/comments/child">Child</a>
                    <div class="e-content">Updated nested content</div>
                </article>
            </article>
        </body></html>
        '''

        with _processor_client(processor, return_value=_source_response(status_code=200, text=first_html)):
            webmention = processor.process_webmention(source_url, target_url)

        child = WebmentionNestedResponse.objects.get(webmention=webmention)
        first_child_id = child.pk
        first_seen_at = child.first_seen_at

        with _processor_client(processor, return_value=_source_response(status_code=200, text=second_html)):
            duplicate = processor.process_webmention(source_url, target_url)

        child.refresh_from_db()
        assert duplicate.pk == webmention.pk
        assert WebmentionNestedResponse.objects.filter(webmention=webmention).count() == 1
        assert child.pk == first_child_id
        assert child.first_seen_at == first_seen_at
        assert child.content == "Updated nested content"
        assert child.status == "verified"

    def test_processor_duplicate_receive_clears_missing_current_nested_fields(self, processor):
        """Test current child fields stay consistent with the latest parsed nested snapshot."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"
        first_html = f'''
        <html><body>
            <article class="h-entry">
                <a class="u-in-reply-to" href="{target_url}">Reply</a>
                <article class="h-entry">
                    <a class="u-url" href="/comments/child">Child</a>
                    <a class="u-in-reply-to" href="{source_url}">Nested reply</a>
                    <div class="p-author h-card">
                        <a class="p-name u-url" href="/authors/jane">Jane Child</a>
                    </div>
                    <div class="e-content">First nested content</div>
                </article>
            </article>
        </body></html>
        '''
        second_html = f'''
        <html><body>
            <article class="h-entry">
                <a class="u-in-reply-to" href="{target_url}">Reply</a>
                <article class="h-entry">
                    <a class="u-url" href="/comments/child">Child</a>
                </article>
            </article>
        </body></html>
        '''

        with _processor_client(processor, return_value=_source_response(status_code=200, text=first_html)):
            webmention = processor.process_webmention(source_url, target_url)

        child = WebmentionNestedResponse.objects.get(webmention=webmention)
        assert child.content == "First nested content"
        assert child.author_name == "Jane Child"
        assert child.mention_type == "reply"

        with _processor_client(processor, return_value=_source_response(status_code=200, text=second_html)):
            processor.process_webmention(source_url, target_url)

        child.refresh_from_db()
        assert child.content == ""
        assert child.content_html == ""
        assert child.author_name == ""
        assert child.author_url == ""
        assert child.mention_type == "mention"
        assert child.parsed_h_entry["properties"]["url"] == ["https://example.com/comments/child"]

    def test_processor_creates_newly_discovered_nested_response_from_previous_snapshot(self, processor):
        """Test duplicate processing creates stable children discovered after the previous snapshot."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"
        first_html = f'''
        <html><body>
            <article class="h-entry">
                <a class="u-in-reply-to" href="{target_url}">Reply</a>
                <article class="h-entry"><a class="u-url" href="/comments/one">One</a></article>
            </article>
        </body></html>
        '''
        second_html = f'''
        <html><body>
            <article class="h-entry">
                <a class="u-in-reply-to" href="{target_url}">Reply</a>
                <article class="h-entry"><a class="u-url" href="/comments/one">One</a></article>
                <article class="h-entry"><a class="u-url" href="/comments/two">Two</a></article>
            </article>
        </body></html>
        '''

        with _processor_client(processor, return_value=_source_response(status_code=200, text=first_html)):
            webmention = processor.process_webmention(source_url, target_url)

        assert webmention.source_snapshot.nested_response_identities == ["https://example.com/comments/one"]

        with _processor_client(processor, return_value=_source_response(status_code=200, text=second_html)):
            processor.process_webmention(source_url, target_url)

        assert WebmentionNestedResponse.objects.filter(webmention=webmention).count() == 2
        assert WebmentionNestedResponse.objects.filter(
            webmention=webmention,
            identity="https://example.com/comments/two",
            status="verified",
        ).exists()
        webmention.source_snapshot.refresh_from_db()
        assert webmention.source_snapshot.nested_response_identities == [
            "https://example.com/comments/one",
            "https://example.com/comments/two",
        ]

    def test_processor_marks_disappeared_nested_responses_missing(self, processor):
        """Test disappeared children stop being current without deleting historical fields."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"
        first_html = f'''
        <html><body>
            <article class="h-entry">
                <a class="u-in-reply-to" href="{target_url}">Reply</a>
                <article class="h-entry"><a class="u-url" href="/comments/one">One</a></article>
                <article class="h-entry">
                    <a class="u-url" href="/comments/two">Two</a>
                    <div class="e-content">Keep this historical content</div>
                </article>
            </article>
        </body></html>
        '''
        second_html = f'''
        <html><body>
            <article class="h-entry">
                <a class="u-in-reply-to" href="{target_url}">Reply</a>
                <article class="h-entry"><a class="u-url" href="/comments/one">One</a></article>
            </article>
        </body></html>
        '''

        with _processor_client(processor, return_value=_source_response(status_code=200, text=first_html)):
            webmention = processor.process_webmention(source_url, target_url)

        missing_child = WebmentionNestedResponse.objects.get(webmention=webmention, identity__endswith="/two")

        with _processor_client(processor, return_value=_source_response(status_code=200, text=second_html)):
            processor.process_webmention(source_url, target_url)

        missing_child.refresh_from_db()
        assert missing_child.status == "missing"
        assert missing_child.verified_at is None
        assert missing_child.content == "Keep this historical content"
        assert missing_child.is_currently_displayable is False

    def test_processor_marks_all_nested_responses_missing_when_current_source_has_none(self, processor):
        """Test a verified source with no current children retires all stored child rows."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"
        first_html = f'''
        <html><body>
            <article class="h-entry">
                <a class="u-in-reply-to" href="{target_url}">Reply</a>
                <article class="h-entry"><a class="u-url" href="/comments/one">One</a></article>
                <article class="h-entry"><a class="u-url" href="/comments/two">Two</a></article>
            </article>
        </body></html>
        '''
        second_html = f'''
        <html><body>
            <article class="h-entry">
                <a class="u-in-reply-to" href="{target_url}">Reply</a>
                <div class="e-content">Parent only</div>
            </article>
        </body></html>
        '''

        with _processor_client(processor, return_value=_source_response(status_code=200, text=first_html)):
            webmention = processor.process_webmention(source_url, target_url)

        assert WebmentionNestedResponse.objects.filter(webmention=webmention, status="verified").count() == 2

        with _processor_client(processor, return_value=_source_response(status_code=200, text=second_html)):
            processor.process_webmention(source_url, target_url)

        assert WebmentionNestedResponse.objects.filter(webmention=webmention, status="missing").count() == 2
        webmention.source_snapshot.refresh_from_db()
        assert webmention.source_snapshot.nested_response_identities == []

    def test_processor_ignores_nested_entries_without_stable_identity(self, processor):
        """Test nested h-entries without uid, url, or HTML id do not become durable child rows."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"
        html_content = f'''
        <html><body>
            <article class="h-entry">
                <a class="u-in-reply-to" href="{target_url}">Reply</a>
                <article class="h-entry">
                    <div class="e-content">No stable identity</div>
                </article>
            </article>
        </body></html>
        '''

        with _processor_client(processor, return_value=_source_response(status_code=200, text=html_content)):
            webmention = processor.process_webmention(source_url, target_url)

        assert webmention.status == "verified"
        assert WebmentionNestedResponse.objects.filter(webmention=webmention).count() == 0
        assert webmention.source_snapshot.nested_response_identities == []

    def test_processor_ignores_overlong_nested_response_identity(self, processor):
        """Test stable identities longer than the storage field are skipped."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"
        overlong_id = "child-" + ("x" * 520)
        html_content = f'''
        <html><body>
            <article class="h-entry">
                <a class="u-in-reply-to" href="{target_url}">Reply</a>
                <article class="h-entry" id="{overlong_id}">
                    <div class="e-content">Too long to store safely</div>
                </article>
            </article>
        </body></html>
        '''

        with _processor_client(processor, return_value=_source_response(status_code=200, text=html_content)):
            webmention = processor.process_webmention(source_url, target_url)

        assert WebmentionNestedResponse.objects.filter(webmention=webmention).count() == 0
        assert webmention.source_snapshot.nested_response_identities == []

    def test_processor_updates_existing_source_snapshot_on_duplicate_receive(self, processor):
        """Test duplicate Webmention processing updates the related snapshot row."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"
        first_html = f'<html><body><a href="{target_url}">First</a></body></html>'
        second_html = f'<html><body><a href="{target_url}">Second</a></body></html>'

        with _processor_client(processor, return_value=_source_response(status_code=200, text=first_html)):
            webmention = processor.process_webmention(source_url, target_url)

        snapshot = webmention.source_snapshot
        snapshot_id = snapshot.pk

        with _processor_client(processor, return_value=_source_response(status_code=200, text=second_html)):
            duplicate = processor.process_webmention(source_url, target_url)

        duplicate_snapshot = duplicate.source_snapshot
        assert duplicate.pk == webmention.pk
        assert duplicate_snapshot.pk == snapshot_id
        assert duplicate_snapshot.raw_source_html == second_html
        assert duplicate_snapshot.content_digest == hashlib.sha256(second_html.encode("utf-8")).hexdigest()

    def test_processor_preserves_verified_status_when_source_snapshot_write_fails(
        self, processor, django_capture_on_commit_callbacks
    ):
        """Test snapshot storage failures do not demote an otherwise verified Webmention."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"
        html_content = f'<html><body><a href="{target_url}">Link</a></body></html>'

        with _processor_client(processor, return_value=_source_response(status_code=200, text=html_content)):
            with (
                patch(
                    "indieweb.processors.WebmentionProcessor._store_source_snapshot",
                    side_effect=RuntimeError("snapshot unavailable"),
                ),
                patch("indieweb.processors.webmention_received.send_robust") as mock_signal,
                django_capture_on_commit_callbacks(execute=True),
            ):
                webmention = processor.process_webmention(source_url, target_url)

        webmention.refresh_from_db()
        assert webmention.status == "verified"
        assert webmention.verified_at is not None
        assert not WebmentionSourceSnapshot.objects.filter(webmention=webmention).exists()
        mock_signal.assert_called_once_with(
            sender=WebmentionProcessor,
            webmention=webmention,
            source_url=source_url,
            target_url=target_url,
        )

    def test_processor_does_not_overwrite_concurrent_field_updates(
        self, processor, django_capture_on_commit_callbacks
    ):
        """A concurrent commit between phase 1 and phase 2 must not be clobbered.

        Simulates the race the reviewer flagged: request A loads the row before
        a concurrent request B commits a ``vouch_url`` change. After A finishes
        Phase 1 (HTTP fetch + parsing on the stale snapshot) we mutate the DB
        to mimic B's commit, then let A enter Phase 2. A must save with scoped
        ``update_fields`` so B's ``vouch_url`` survives, instead of being
        echoed back to its old value from A's stale instance.
        """
        source_url = "https://example.com/post-race"
        target_url = "https://mysite.com/article"
        html_content = f'<html><body><a href="{target_url}">Link</a></body></html>'
        concurrent_vouch_url = "https://other.example/vouch-from-b"

        original_collect = processor._collect_webmention_outcome

        def collect_then_simulate_concurrent_commit(webmention, *args, **kwargs):
            outcome = original_collect(webmention, *args, **kwargs)
            # B commits a vouch_url change between Phase 1 and Phase 2.
            Webmention.objects.filter(pk=webmention.pk).update(vouch_url=concurrent_vouch_url)
            return outcome

        with _processor_client(processor, return_value=_source_response(status_code=200, text=html_content)):
            with (
                patch.object(
                    processor,
                    "_collect_webmention_outcome",
                    side_effect=collect_then_simulate_concurrent_commit,
                ),
                django_capture_on_commit_callbacks(execute=True),
            ):
                processor.process_webmention(source_url, target_url)

        reloaded = Webmention.objects.get(source_url=source_url, target_url=target_url)
        assert reloaded.status == "verified"
        # The concurrent update from B must survive A's persistence phase.
        assert reloaded.vouch_url == concurrent_vouch_url

    @override_settings(INDIEWEB_WEBMENTION_VOUCH_TRUSTED_DOMAINS=("trusted.example",))
    def test_processor_does_not_apply_vouch_timestamp_to_concurrently_changed_url(
        self, processor, django_capture_on_commit_callbacks
    ):
        """Verified ``vouch_verified_at`` must not be written to a different ``vouch_url``.

        Phase 1 verifies the vouch URL the row had when the request arrived.
        If a concurrent receive commits a different ``vouch_url`` before this
        request acquires the row lock, Phase 2 must not stamp the verification
        timestamp onto the new (unverified) URL.
        """
        source_url = "https://example.com/post-vouch-race"
        target_url = "https://mysite.com/article"
        verified_vouch_url = "https://trusted.example/vouch-A"
        concurrent_vouch_url = "https://other.example/vouch-B-not-verified"
        source_html = f'<html><body><a href="{target_url}">Link</a></body></html>'
        vouch_html = '<html><body><a href="https://example.com/">Example</a></body></html>'

        # Pre-create the row with vouch_url=A so Phase 1 verifies A without the
        # request supplying a vouch_url itself (pending_vouch_save=False).
        Webmention.objects.create(
            source_url=source_url,
            target_url=target_url,
            vouch_url=verified_vouch_url,
        )

        original_collect = processor._collect_webmention_outcome

        def collect_then_change_vouch(webmention, *args, **kwargs):
            outcome = original_collect(webmention, *args, **kwargs)
            # Concurrent commit between Phase 1 and Phase 2 swaps the vouch_url.
            Webmention.objects.filter(pk=webmention.pk).update(vouch_url=concurrent_vouch_url)
            return outcome

        with _processor_client(
            processor,
            side_effect=[
                _source_response(status_code=200, text=source_html),
                _source_response(status_code=200, text=vouch_html),
            ],
        ):
            with (
                patch.object(
                    processor,
                    "_collect_webmention_outcome",
                    side_effect=collect_then_change_vouch,
                ),
                django_capture_on_commit_callbacks(execute=True),
            ):
                processor.process_webmention(source_url, target_url)

        reloaded = Webmention.objects.get(source_url=source_url, target_url=target_url)
        assert reloaded.status == "verified"
        # Concurrent vouch_url survives.
        assert reloaded.vouch_url == concurrent_vouch_url
        # The verification timestamp must NOT be applied to URL B (which we
        # never verified). It is correct for it to remain unset.
        assert reloaded.vouch_verified_at is None

    @override_settings(INDIEWEB_WEBMENTION_VOUCH_TRUSTED_DOMAINS=("trusted.example",))
    def test_processor_persists_vouch_verified_at_on_spam_outcome(self, processor, django_capture_on_commit_callbacks):
        """A successful vouch verification must survive a later spam classification.

        Before refactoring, ``_verify_vouch_for_webmention`` saved
        ``vouch_verified_at`` mid-pipeline so a later spam result still
        retained that timestamp. The two-phase pipeline must preserve the same
        guarantee: spam outcomes carry ``vouch_verified_at`` so Phase 2 writes
        it onto the locked row.
        """
        source_url = "https://example.com/post-spam-vouch"
        target_url = "https://mysite.com/article"
        vouch_url = "https://trusted.example/vouch-spam"
        source_html = f'<html><body><a href="{target_url}">Link</a></body></html>'
        vouch_html = '<html><body><a href="https://example.com/">Example</a></body></html>'

        spam_checker = Mock()
        spam_checker.check.return_value = {"is_spam": True, "reason": "test"}

        with _processor_client(
            processor,
            side_effect=[
                _source_response(status_code=200, text=source_html),
                _source_response(status_code=200, text=vouch_html),
            ],
        ):
            with (
                patch.object(processor, "_get_spam_checker", return_value=spam_checker),
                django_capture_on_commit_callbacks(execute=True),
            ):
                webmention = processor.process_webmention(source_url, target_url, vouch_url=vouch_url)

        webmention.refresh_from_db()
        assert webmention.status == "spam"
        assert webmention.vouch_url == vouch_url
        # Vouch verification succeeded before the spam check; the timestamp
        # must be preserved.
        assert webmention.vouch_verified_at is not None

    def test_processor_freshness_watermark_uses_start_time_not_exception_time(
        self, processor, django_capture_on_commit_callbacks
    ):
        """An older receive that times out must not overwrite a newer success.

        Captures the reviewer's timeout race: the older receive started before
        a newer receive arrived, but its ``_fetch`` call took longer
        than the newer receive's whole pipeline. If we stamped
        ``received_at`` when the exception is *caught*, the older outcome
        would have a *later* timestamp than the newer success and pass the
        freshness gate. The watermark must reflect when the receive started,
        not when its failure surfaced.
        """
        from datetime import timedelta

        source_url = "https://example.com/post-timeout-race"
        target_url = "https://mysite.com/article"

        # Newer success already committed: row state mimics request B having
        # arrived after our (about-to-run) older request A and committing
        # verified before A's slow fetch unwinds.
        newer_received_at = django_timezone.now()
        existing = Webmention.objects.create(
            source_url=source_url,
            target_url=target_url,
            status="verified",
            verified_at=newer_received_at,
            last_received_at=newer_received_at,
            content_html="<p>B's verified content</p>",
        )

        # Pin Phase 1's start time to *before* the newer success, and any
        # later ``timezone.now()`` call to *after* it. Without start-time
        # anchoring the older receive would otherwise post-date B and
        # overwrite it.
        a_started_at = newer_received_at - timedelta(seconds=10)
        a_raised_at = newer_received_at + timedelta(seconds=30)
        now_calls = {"count": 0}

        def fake_now():
            now_calls["count"] += 1
            # First call is Phase 1's start-time capture; any subsequent
            # call (e.g., a buggy exception-path timestamp) lands after B.
            return a_started_at if now_calls["count"] == 1 else a_raised_at

        def slow_fetch_then_raise(*args, **kwargs):
            raise RuntimeError("connection timed out")

        with (
            patch("indieweb.processors.timezone.now", side_effect=fake_now),
            patch.object(processor, "_fetch", side_effect=slow_fetch_then_raise),
            django_capture_on_commit_callbacks(execute=True),
        ):
            processor.process_webmention(source_url, target_url)

        existing.refresh_from_db()
        # B's verified state survives — A's failure outcome was gated by
        # ``a_started_at`` (before B), not by ``a_raised_at`` (after B).
        assert existing.status == "verified"
        assert existing.last_received_at == newer_received_at
        assert existing.content_html == "<p>B's verified content</p>"

    def test_processor_skips_stale_outcome_when_newer_outcome_already_committed(
        self, processor, django_capture_on_commit_callbacks
    ):
        """An older outcome must not overwrite a newer outcome already committed.

        Simulates the reviewer's race: request A fetches an old/failing source
        and computes ``status='failed'`` outside the lock. Before A acquires
        the lock, request B fetches a newer valid source and commits
        ``status='verified'``. A then acquires the lock — its outcome's
        ``received_at`` is older than the row's ``last_received_at``, so it
        must be skipped rather than downgrading B's verified result.
        """
        from datetime import timedelta

        source_url = "https://example.com/post-stale-race"
        target_url = "https://mysite.com/article"
        html_content = "<html><body>no link here</body></html>"

        # Pre-create the row in a state mimicking "B already committed verified
        # with a newer fetch": status=verified and last_received_at in the future
        # relative to A's outcome.
        future = django_timezone.now() + timedelta(minutes=5)
        existing = Webmention.objects.create(
            source_url=source_url,
            target_url=target_url,
            status="verified",
            verified_at=django_timezone.now(),
            last_received_at=future,
            content_html="<p>B's verified content</p>",
        )

        # A's fetch: 200 but missing target link → A's outcome would be failed.
        with _processor_client(processor, return_value=_source_response(status_code=200, text=html_content)):
            with django_capture_on_commit_callbacks(execute=True):
                processor.process_webmention(source_url, target_url)

        existing.refresh_from_db()
        # B's verified state survives — A's stale failed outcome was skipped.
        assert existing.status == "verified"
        assert existing.last_received_at == future
        assert existing.content_html == "<p>B's verified content</p>"

    def test_processor_preserves_verified_status_when_safe_helpers_raise_db_error(
        self, processor, django_capture_on_commit_callbacks
    ):
        """Real DB errors inside safe helpers must roll back to a savepoint, not the parent.

        Without savepoints, a DB exception inside ``_store_source_snapshot_safely`` or
        ``_sync_nested_responses_safely`` poisons the surrounding ``transaction.atomic``
        block: the caught Python exception still leaves Django's connection in an
        ``InternalError: cannot commit`` state, so the earlier ``status='verified'`` save
        is rolled back. Simulate a real DB error by raising ``IntegrityError`` from the
        snapshot write path.
        """
        from django.db import IntegrityError

        source_url = "https://example.com/post-savepoint"
        target_url = "https://mysite.com/article"
        html_content = f'<html><body><a href="{target_url}">Link</a></body></html>'

        with _processor_client(processor, return_value=_source_response(status_code=200, text=html_content)):
            with (
                patch(
                    "indieweb.processors.WebmentionProcessor._store_source_snapshot",
                    side_effect=IntegrityError("simulated db error"),
                ),
                django_capture_on_commit_callbacks(execute=True),
            ):
                webmention = processor.process_webmention(source_url, target_url)

        webmention.refresh_from_db()
        assert webmention.status == "verified"
        assert webmention.verified_at is not None
        assert not WebmentionSourceSnapshot.objects.filter(webmention=webmention).exists()

    @pytest.mark.parametrize(
        ("status_code", "html_content", "content_type"),
        [
            (404, "Not found", "text/html"),
            (200, '{"ok": true}', "application/json"),
            (200, "<html><body>No target link</body></html>", "text/html"),
        ],
    )
    def test_processor_failure_paths_do_not_create_source_snapshot(
        self, processor, status_code, html_content, content_type
    ):
        """Test failed fetch, non-HTML, and missing-target paths do not store snapshots."""
        source_url = f"https://example.com/post-{status_code}-{content_type}"
        target_url = "https://mysite.com/article"

        with _processor_client(
            processor,
            return_value=_source_response(status_code=status_code, text=html_content, content_type=content_type),
        ):
            webmention = processor.process_webmention(source_url, target_url)

        assert webmention.status == "failed"
        assert not WebmentionSourceSnapshot.objects.filter(webmention=webmention).exists()

    def test_processor_failure_does_not_update_existing_source_snapshot(self, processor):
        """Test later failure preserves the previous successful source snapshot."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"
        verified_html = f'<html><body><a href="{target_url}">Verified</a></body></html>'

        with _processor_client(processor, return_value=_source_response(status_code=200, text=verified_html)):
            webmention = processor.process_webmention(source_url, target_url)

        snapshot = webmention.source_snapshot
        original_snapshot_id = snapshot.pk
        original_digest = snapshot.content_digest

        with _processor_client(processor, return_value=_source_response(status_code=410)):
            processor.process_webmention(source_url, target_url)

        snapshot.refresh_from_db()
        assert snapshot.pk == original_snapshot_id
        assert snapshot.raw_source_html == verified_html
        assert snapshot.content_digest == original_digest

    def test_processor_failure_preserves_children_but_parent_status_controls_displayability(self, processor):
        """Test later source failures do not update children from failed content."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"
        verified_html = f'''
        <html><body>
            <article class="h-entry">
                <a class="u-in-reply-to" href="{target_url}">Reply</a>
                <article class="h-entry">
                    <a class="u-url" href="/comments/child">Child</a>
                    <div class="e-content">Original child content</div>
                </article>
            </article>
        </body></html>
        '''

        with _processor_client(processor, return_value=_source_response(status_code=200, text=verified_html)):
            webmention = processor.process_webmention(source_url, target_url)

        child = WebmentionNestedResponse.objects.get(webmention=webmention)

        with _processor_client(processor, return_value=_source_response(status_code=410)):
            processor.process_webmention(source_url, target_url)

        webmention.refresh_from_db()
        child.refresh_from_db()
        assert webmention.status == "failed"
        assert child.status == "verified"
        assert child.content == "Original child content"
        assert child.is_currently_displayable is False

    @override_settings(INDIEWEB_WEBMENTION_VOUCH_TRUSTED_DOMAINS=("trusted.example",))
    def test_processor_vouch_failure_does_not_create_source_snapshot(self, processor):
        """Test Vouch failures do not store snapshots for otherwise fetched sources."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"
        source_html = f'''
        <html><body>
            <article class="h-entry">
                <a class="u-in-reply-to" href="{target_url}">Reply</a>
                <article class="h-entry"><a class="u-url" href="/comments/child">Child</a></article>
            </article>
        </body></html>
        '''

        with _processor_client(processor, return_value=_source_response(status_code=200, text=source_html)):
            webmention = processor.process_webmention(
                source_url,
                target_url,
                vouch_url="https://untrusted.example/vouch-for-example",
            )

        assert webmention.status == "failed"
        assert not WebmentionSourceSnapshot.objects.filter(webmention=webmention).exists()
        assert not WebmentionNestedResponse.objects.filter(webmention=webmention).exists()

    @override_settings(INDIEWEB_SPAM_CHECKER="indieweb.interfaces.NoOpSpamChecker")
    def test_processor_spam_does_not_create_source_snapshot(self, processor):
        """Test spam-classified Webmentions do not store source snapshots."""
        source_url = "https://spam.example/post"
        target_url = "https://mysite.com/article"
        html_content = f'''
        <html><body>
            <article class="h-entry">
                <a class="u-in-reply-to" href="{target_url}">Reply</a>
                <article class="h-entry"><a class="u-url" href="/comments/child">Child</a></article>
            </article>
        </body></html>
        '''

        with _processor_client(processor, return_value=_source_response(status_code=200, text=html_content)):
            with patch("indieweb.interfaces.NoOpSpamChecker.check") as mock_check:
                mock_check.return_value = {
                    "is_spam": True,
                    "confidence": 0.95,
                    "details": "Spam keywords detected",
                }

                webmention = processor.process_webmention(source_url, target_url)

        assert webmention.status == "spam"
        assert not WebmentionSourceSnapshot.objects.filter(webmention=webmention).exists()
        assert not WebmentionNestedResponse.objects.filter(webmention=webmention).exists()

    def test_processor_detects_mention_types(self, processor):
        """Test that processor correctly detects different mention types."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"

        # Test reply
        reply_html = f'''
        <html>
        <body>
            <article class="h-entry">
                <a class="u-in-reply-to" href="{target_url}">In reply to</a>
                <div class="e-content">This is a reply</div>
            </article>
        </body>
        </html>
        '''

        with _processor_client(
            processor,
            return_value=httpx.Response(200, headers={"content-type": "text/html"}, text=reply_html),
        ):
            webmention = processor.process_webmention(source_url, target_url)
            assert webmention.mention_type == "reply"

        # Test like
        like_html = f'''
        <html>
        <body>
            <article class="h-entry">
                <a class="u-like-of" href="{target_url}">Liked</a>
            </article>
        </body>
        </html>
        '''

        with _processor_client(
            processor,
            return_value=httpx.Response(200, headers={"content-type": "text/html"}, text=like_html),
        ):
            webmention = processor.process_webmention(source_url, target_url)
            assert webmention.mention_type == "like"

        # Test repost
        repost_html = f'''
        <html>
        <body>
            <article class="h-entry">
                <a class="u-repost-of" href="{target_url}">Reposted</a>
            </article>
        </body>
        </html>
        '''

        with _processor_client(
            processor,
            return_value=httpx.Response(200, headers={"content-type": "text/html"}, text=repost_html),
        ):
            webmention = processor.process_webmention(source_url, target_url)
            assert webmention.mention_type == "repost"

    def test_processor_classifies_microformats_with_canonical_target_variant(self, processor):
        """Test microformats mention type matching uses canonical URL equivalence."""
        source_url = "https://example.com/canonical-reply"
        target_url = "https://mysite.com/article?a=1&b=2"

        html_content = """
        <html>
        <body>
            <article class="h-entry">
                <a class="u-in-reply-to" href="https://www.mysite.com/article/?b=2&a=1#comments">Reply</a>
                <div class="e-content">This is a reply</div>
            </article>
        </body>
        </html>
        """

        with _processor_client(
            processor,
            return_value=httpx.Response(200, headers={"content-type": "text/html"}, text=html_content),
        ):
            webmention = processor.process_webmention(source_url, target_url)

            assert webmention.status == "verified"
            assert webmention.mention_type == "reply"

    def test_entry_mentions_target_matches_dict_property_value(self, processor):
        """Test microformats URL properties can match dict-shaped values."""
        target_url = "https://mysite.com/article"
        items = [
            {
                "type": ["h-entry"],
                "properties": {
                    "like-of": [{"value": "https://www.mysite.com/article#liked"}],
                },
            }
        ]

        assert webmention_microformats._entry_mentions_target(items[0], target_url, None)

    def test_entry_mentions_target_rejects_plain_text_url_token(self, processor):
        """Plain text URL tokens no longer identify the mentioning entry."""
        target_url = "https://en.wikipedia.org/wiki/Foo_(bar)"
        items = [
            {
                "type": ["h-entry"],
                "properties": {
                    "content": [
                        {
                            "value": (
                                "Reading https://en.wikipedia.org/wiki/Foo_(bar), then https://example.com/other."
                            ),
                        }
                    ],
                },
            }
        ]

        assert not webmention_microformats._entry_mentions_target(items[0], target_url, None)

    def test_entry_mentions_target_rejects_angle_bracketed_plain_text_url_token(self, processor):
        """Angle-bracketed plain text URL tokens are not standalone source links."""
        target_url = "https://mysite.com/article"
        items = [
            {
                "type": ["h-entry"],
                "properties": {
                    "content": [
                        {
                            "value": "Reading <https://mysite.com/article> now.",
                        }
                    ],
                },
            }
        ]

        assert not webmention_microformats._entry_mentions_target(items[0], target_url, None)

    def test_processor_handles_no_microformats(self, processor):
        """Test that processor handles pages without microformats."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"

        html_content = f'''
        <html>
        <body>
            <p>Simple page with <a href="{target_url}">a link</a></p>
        </body>
        </html>
        '''

        with _processor_client(
            processor,
            return_value=httpx.Response(200, headers={"content-type": "text/html"}, text=html_content),
        ):
            webmention = processor.process_webmention(source_url, target_url)

            assert webmention.status == "verified"
            assert webmention.author_name == ""
            assert webmention.author_url == ""
            assert webmention.mention_type == "mention"

    @override_settings(INDIEWEB_SPAM_CHECKER="indieweb.interfaces.NoOpSpamChecker")
    def test_processor_uses_spam_checker(self, processor):
        """Test that processor uses configured spam checker."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"

        html_content = f'<html><body><a href="{target_url}">Link</a></body></html>'

        with _processor_client(
            processor,
            return_value=httpx.Response(200, headers={"content-type": "text/html"}, text=html_content),
        ):
            # Patch the spam checker to verify it's called
            with patch("indieweb.interfaces.NoOpSpamChecker.check") as mock_check:
                mock_check.return_value = {
                    "is_spam": False,
                    "confidence": 0.0,
                    "details": None,
                }

                webmention = processor.process_webmention(source_url, target_url)

                mock_check.assert_called_once()
                assert webmention.status == "verified"
                assert webmention.spam_check_result is not None

    @override_settings(INDIEWEB_SPAM_CHECKER="indieweb.interfaces.NoOpSpamChecker")
    def test_processor_marks_spam(self, processor):
        """Test that processor marks webmentions as spam when detected."""
        source_url = "https://spam.com/post"
        target_url = "https://mysite.com/article"

        html_content = f'<html><body>Buy cheap stuff! <a href="{target_url}">Link</a></body></html>'

        with _processor_client(
            processor,
            return_value=httpx.Response(200, headers={"content-type": "text/html"}, text=html_content),
        ):
            # Mock spam checker to return spam
            with patch("indieweb.interfaces.NoOpSpamChecker.check") as mock_check:
                mock_check.return_value = {
                    "is_spam": True,
                    "confidence": 0.95,
                    "details": "Spam keywords detected",
                }

                webmention = processor.process_webmention(source_url, target_url)

                assert webmention.status == "spam"
                assert webmention.spam_check_result["is_spam"] is True
                assert webmention.verified_at is None

    @override_settings(INDIEWEB_SPAM_CHECKER="indieweb.interfaces.NoOpSpamChecker")
    def test_processor_clears_verified_timestamp_and_preserves_fields_when_existing_webmention_becomes_spam(
        self, processor
    ):
        """Test that spam reclassification clears timestamps and preserves parsed fields."""
        source_url = "https://spam.com/post"
        target_url = "https://mysite.com/article"
        Webmention.objects.create(
            source_url=source_url,
            target_url=target_url,
            status="verified",
            author_name="Original Author",
            content="Original content",
            content_html="<p>Original content</p>",
            mention_type="reply",
            verified_at=django_timezone.now() - timedelta(days=1),
        )

        html_content = f'''
        <html>
        <body>
            <article class="h-entry">
                <div class="p-author h-card">
                    <a class="p-name" href="https://spam.com">Spam Author</a>
                </div>
                <a class="u-like-of" href="{target_url}">Liked</a>
                <div class="e-content">Spam content</div>
            </article>
        </body>
        </html>
        '''

        with _processor_client(processor, return_value=_source_response(status_code=200, text=html_content)):
            with patch("indieweb.interfaces.NoOpSpamChecker.check") as mock_check:
                mock_check.return_value = {
                    "is_spam": True,
                    "confidence": 0.95,
                    "details": "Spam keywords detected",
                }

                webmention = processor.process_webmention(source_url, target_url)

                assert webmention.status == "spam"
                assert webmention.verified_at is None
                assert webmention.author_name == "Original Author"
                assert webmention.content == "Original content"
                assert webmention.content_html == "<p>Original content</p>"
                assert webmention.mention_type == "reply"

    def test_processor_updates_existing_webmention(self, processor):
        """Test that processor updates existing webmention."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"

        # Create existing webmention
        existing = Webmention.objects.create(
            source_url=source_url,
            target_url=target_url,
            status="pending",
            author_name="Old Name",
        )

        html_content = f'''
        <html>
        <body>
            <article class="h-entry">
                <div class="p-author h-card">
                    <a class="p-name" href="https://example.com">New Name</a>
                </div>
                <div class="e-content">Updated content <a href="{target_url}">link</a></div>
            </article>
        </body>
        </html>
        '''

        with _processor_client(
            processor,
            return_value=httpx.Response(200, headers={"content-type": "text/html"}, text=html_content),
        ):
            webmention = processor.process_webmention(source_url, target_url)

            assert webmention.id == existing.id
            assert webmention.author_name == "New Name"
            assert webmention.status == "verified"
            assert "Updated content" in webmention.content

    def test_processor_handles_deleted_source(self, processor):
        """Test that processor handles when source is deleted."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"
        verified_at = django_timezone.now()

        # Create existing verified webmention
        existing = Webmention.objects.create(
            source_url=source_url,
            target_url=target_url,
            status="verified",
            author_name="John Doe",
            author_url="https://example.com/author",
            author_photo="https://example.com/avatar.jpg",
            content="Original content",
            content_html="<p>Original content</p>",
            verified_at=verified_at,
        )

        with _processor_client(processor, return_value=_source_response(status_code=410)):
            webmention = processor.process_webmention(source_url, target_url)

            assert webmention.id == existing.id
            assert webmention.status == "failed"
            assert webmention.source_url == source_url
            assert webmention.target_url == target_url
            assert webmention.verified_at is None
            # Original content should be preserved
            assert webmention.author_name == "John Doe"
            assert webmention.author_url == "https://example.com/author"
            assert webmention.author_photo == "https://example.com/avatar.jpg"
            assert webmention.content == "Original content"
            assert webmention.content_html == "<p>Original content</p>"

    def test_processor_clears_verified_timestamp_when_source_no_longer_links_target(self, processor):
        """Test that a verified webmention fails when the source no longer links the target."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"

        existing = Webmention.objects.create(
            source_url=source_url,
            target_url=target_url,
            status="verified",
            author_name="John Doe",
            content="Original content",
            verified_at=django_timezone.now(),
        )

        new_html = "<html><body><p>The old target link is gone.</p></body></html>"
        with _processor_client(
            processor,
            return_value=_source_response(status_code=200, text=new_html),
        ):
            webmention = processor.process_webmention(source_url, target_url)

            assert webmention.id == existing.id
            assert webmention.status == "failed"
            assert webmention.verified_at is None
            assert webmention.author_name == "John Doe"
            assert webmention.content == "Original content"

    def test_processor_can_reverify_existing_failed_webmention(self, processor):
        """Test that a failed webmention can become verified again when the link returns."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"
        existing = Webmention.objects.create(
            source_url=source_url,
            target_url=target_url,
            status="failed",
            author_name="Old Name",
            content="Original content",
            verified_at=django_timezone.now() - timedelta(days=1),
        )
        html_content = f'''
        <html>
        <body>
            <article class="h-entry">
                <div class="p-author h-card">
                    <a class="p-name" href="https://example.com">New Name</a>
                </div>
                <div class="e-content">Restored content <a href="{target_url}">link</a></div>
            </article>
        </body>
        </html>
        '''

        with _processor_client(processor, return_value=_source_response(status_code=200, text=html_content)):
            before = django_timezone.now()
            webmention = processor.process_webmention(source_url, target_url)
            after = django_timezone.now()

            assert webmention.id == existing.id
            assert webmention.status == "verified"
            assert webmention.author_name == "New Name"
            assert "Restored content" in webmention.content
            assert webmention.verified_at is not None
            assert before <= webmention.verified_at <= after

    def test_processor_handles_new_gone_source_without_verified_timestamp(self, processor):
        """Test that a new webmention with a gone source fails predictably."""
        source_url = "https://example.com/gone"
        target_url = "https://mysite.com/article"

        with _processor_client(processor, return_value=_source_response(status_code=410)):
            webmention = processor.process_webmention(source_url, target_url)

            assert webmention.status == "failed"
            assert webmention.source_url == source_url
            assert webmention.target_url == target_url
            assert webmention.verified_at is None

    def test_processor_clears_verified_timestamp_on_failed_fetch(self, processor):
        """Test that failed reprocessing clears stale verification timestamps."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"
        existing = Webmention.objects.create(
            source_url=source_url,
            target_url=target_url,
            status="verified",
            verified_at=django_timezone.now(),
        )

        with _processor_client(processor, return_value=_source_response(status_code=404)):
            webmention = processor.process_webmention(source_url, target_url)

            assert webmention.id == existing.id
            assert webmention.status == "failed"
            assert webmention.verified_at is None

    def test_processor_emits_signal(self, processor, django_capture_on_commit_callbacks):
        """Test that processor emits webmention_received signal."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"

        html_content = f'<html><body><a href="{target_url}">Link</a></body></html>'

        with _processor_client(
            processor,
            return_value=httpx.Response(200, headers={"content-type": "text/html"}, text=html_content),
        ):
            with patch("indieweb.processors.webmention_received.send_robust") as mock_signal:
                with django_capture_on_commit_callbacks(execute=True):
                    webmention = processor.process_webmention(source_url, target_url)

                mock_signal.assert_called_once_with(
                    sender=WebmentionProcessor,
                    webmention=webmention,
                    source_url=source_url,
                    target_url=target_url,
                )

    def test_processor_sets_verified_timestamp(self, processor):
        """Test that processor sets verified_at timestamp."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"

        html_content = f'<html><body><a href="{target_url}">Link</a></body></html>'

        with _processor_client(
            processor,
            return_value=httpx.Response(200, headers={"content-type": "text/html"}, text=html_content),
        ):
            before = django_timezone.now()
            webmention = processor.process_webmention(source_url, target_url)
            after = django_timezone.now()

            assert webmention.verified_at is not None
            assert before <= webmention.verified_at <= after

    def test_processor_handles_non_html_content(self, processor):
        """Test that processor rejects non-HTML content."""
        source_url = "https://example.com/data.json"
        target_url = "https://mysite.com/article"

        with _processor_client(
            processor,
            return_value=httpx.Response(200, headers={"content-type": "application/json"}, text='{"data": "json"}'),
        ):
            webmention = processor.process_webmention(source_url, target_url)
            assert webmention.status == "failed"

    def test_processor_handles_relative_author_urls(self, processor):
        """Test that processor handles relative URLs in author data."""
        source_url = "https://example.com/posts/123"
        target_url = "https://mysite.com/article"

        html_content = f'''
        <html>
        <body>
            <article class="h-entry">
                <div class="p-author h-card">
                    <img class="u-photo" src="/avatar.jpg" alt="John">
                    <a class="p-name u-url" href="/about">John Doe</a>
                </div>
                <div class="e-content">
                    Content with <a href="{target_url}">link</a>
                </div>
            </article>
        </body>
        </html>
        '''

        with _processor_client(
            processor,
            return_value=httpx.Response(200, headers={"content-type": "text/html"}, text=html_content),
        ):
            webmention = processor.process_webmention(source_url, target_url)

            assert webmention.author_url == "https://example.com/about"
            assert webmention.author_photo == "https://example.com/avatar.jpg"

    def test_processor_extracts_text_content(self, processor):
        """Test that processor extracts both text and HTML content."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"

        html_content = f'''
        <html>
        <body>
            <article class="h-entry">
                <div class="e-content">
                    <p>This is <strong>bold</strong> text with a <a href="{target_url}">link</a>.</p>
                </div>
            </article>
        </body>
        </html>
        '''

        with _processor_client(
            processor,
            return_value=httpx.Response(200, headers={"content-type": "text/html"}, text=html_content),
        ):
            webmention = processor.process_webmention(source_url, target_url)

            assert webmention.content == "This is bold text with a link."
            assert "<strong>bold</strong>" in webmention.content_html

    def test_processor_logging(self, processor, caplog, django_capture_on_commit_callbacks):
        """Test that processor logs appropriate messages."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"

        html_content = f'<html><body><a href="{target_url}">Link</a></body></html>'

        with _processor_client(
            processor,
            return_value=httpx.Response(200, headers={"content-type": "text/html"}, text=html_content),
        ):
            import logging

            with caplog.at_level(logging.INFO), django_capture_on_commit_callbacks(execute=True):
                processor.process_webmention(source_url, target_url)

            assert "Processing webmention" in caplog.text
            assert "Successfully processed webmention" in caplog.text

    def test_processor_handles_author_url_with_separate_hcard(self, processor):
        """Test that processor handles author as URL reference with separate h-card (like feed.city)."""
        source_url = "https://example.com/post/123"
        target_url = "https://mysite.com/article"

        # Simulate feed.city style markup: separate h-card and h-entry with author as URL string
        html_content = f'''
        <html>
        <body>
            <div class="h-card">
                <img class="u-photo" src="https://example.com/avatar.jpg" alt="John">
                <a class="p-name u-url" href="https://example.com/author">John Doe</a>
            </div>
            <article class="h-entry">
                <a class="u-like-of" href="{target_url}">Liked this</a>
                <data class="p-author" value="https://example.com/author"></data>
            </article>
        </body>
        </html>
        '''

        with _processor_client(
            processor,
            return_value=httpx.Response(200, headers={"content-type": "text/html"}, text=html_content),
        ):
            webmention = processor.process_webmention(source_url, target_url)

            # Should extract author info from the separate h-card
            assert webmention.status == "verified"
            assert webmention.author_name == "John Doe"
            assert webmention.author_url == "https://example.com/author"
            assert webmention.author_photo == "https://example.com/avatar.jpg"
            assert webmention.mention_type == "like"

    @pytest.mark.parametrize(
        ("author_reference", "h_card_url"),
        [
            ("https://example.com/author/", "https://example.com/author"),
            ("https://www.example.com/author", "https://example.com/author"),
            ("HTTPS://Example.COM/author", "https://example.com/author"),
            ("https://example.com/author#bio", "https://example.com/author"),
            ("https://example.com/author?b=2&a=1", "https://example.com/author?a=1&b=2"),
        ],
    )
    def test_processor_matches_explicit_author_reference_to_canonical_hcard_url(
        self, processor, author_reference, h_card_url
    ):
        """Test explicit URL-valued p-author references use canonical h-card URL matching."""
        source_url = "https://example.com/post/123"
        target_url = "https://mysite.com/article"

        html_content = f'''
        <html>
        <body>
            <div class="h-card">
                <img class="u-photo" src="https://example.com/avatar.jpg" alt="John">
                <a class="p-name u-url" href="{h_card_url}">John Doe</a>
            </div>
            <article class="h-entry">
                <a class="u-like-of" href="{target_url}">Liked this</a>
                <data class="p-author" value="{author_reference}"></data>
            </article>
        </body>
        </html>
        '''

        with _processor_client(processor, return_value=_source_response(status_code=200, text=html_content)):
            webmention = processor.process_webmention(source_url, target_url)

            assert webmention.status == "verified"
            assert webmention.author_name == "John Doe"
            assert webmention.author_url == h_card_url
            assert webmention.author_photo == "https://example.com/avatar.jpg"

    def test_processor_matches_rel_author_to_canonical_hcard_url(self, processor):
        """Test rel=author uses canonical h-card URL matching."""
        source_url = "https://example.com/post/123"
        target_url = "https://mysite.com/article"

        html_content = f'''
        <html>
        <head><link rel="author" href="https://www.example.com/author/?b=2&a=1"></head>
        <body>
            <div class="h-card">
                <img class="u-photo" src="https://example.com/avatar.jpg" alt="John">
                <a class="p-name u-url" href="https://example.com/author?a=1&b=2">John Doe</a>
            </div>
            <article class="h-entry">
                <a class="u-like-of" href="{target_url}">Liked this</a>
            </article>
        </body>
        </html>
        '''

        with _processor_client(processor, return_value=_source_response(status_code=200, text=html_content)):
            webmention = processor.process_webmention(source_url, target_url)

            assert webmention.status == "verified"
            assert webmention.author_name == "John Doe"
            assert webmention.author_url == "https://example.com/author?a=1&b=2"
            assert webmention.author_photo == "https://example.com/avatar.jpg"

    def test_find_h_card_by_url_ignores_non_string_url_properties(self, processor):
        """Test malformed h-card URL properties do not crash canonical h-card lookup."""
        items = [
            {
                "type": ["h-card"],
                "properties": {
                    "name": ["Broken"],
                    "url": [{"value": "https://example.com/author"}, None],
                },
            },
            {
                "type": ["h-card"],
                "properties": {
                    "name": ["John Doe"],
                    "url": ["https://example.com/author"],
                },
            },
        ]

        h_card = webmention_microformats._find_h_card_by_url({"items": items}, "https://example.com/author/")

        assert h_card == items[1]

    def test_processor_handles_nested_hcard_in_hfeed(self, processor):
        """Test that processor handles h-card nested inside an h-feed structure."""
        source_url = "https://example.com/feed"
        target_url = "https://mysite.com/article"

        # Simulate h-feed containing h-card and h-entry
        html_content = f'''
        <html>
        <body>
            <div class="h-feed">
                <div class="h-card">
                    <img class="u-photo" src="https://example.com/photo.jpg" alt="Jane">
                    <a class="p-name u-url" href="https://example.com/jane">Jane Smith</a>
                </div>
                <article class="h-entry">
                    <a class="u-in-reply-to" href="{target_url}">Reply</a>
                    <data class="p-author" value="https://example.com/jane"></data>
                    <div class="e-content">Great post!</div>
                </article>
            </div>
        </body>
        </html>
        '''

        with _processor_client(
            processor,
            return_value=httpx.Response(200, headers={"content-type": "text/html"}, text=html_content),
        ):
            webmention = processor.process_webmention(source_url, target_url)

            # Should find the nested h-card and extract author info
            assert webmention.status == "verified"
            assert webmention.author_name == "Jane Smith"
            assert webmention.author_url == "https://example.com/jane"
            assert webmention.author_photo == "https://example.com/photo.jpg"
            assert webmention.mention_type == "reply"

    def test_processor_handles_author_url_without_matching_hcard(self, processor):
        """Test that processor falls back to URL as name when no matching h-card exists."""
        source_url = "https://example.com/post"
        target_url = "https://mysite.com/article"

        # Author is a URL but there's no matching h-card on the page
        html_content = f'''
        <html>
        <body>
            <article class="h-entry">
                <a class="u-like-of" href="{target_url}">Liked</a>
                <data class="p-author" value="https://example.com/nonexistent"></data>
            </article>
        </body>
        </html>
        '''

        with _processor_client(
            processor,
            return_value=httpx.Response(200, headers={"content-type": "text/html"}, text=html_content),
        ):
            webmention = processor.process_webmention(source_url, target_url)

            # Should fall back to using URL as name (backwards compatibility)
            assert webmention.status == "verified"
            assert webmention.author_name == "https://example.com/nonexistent"
            assert webmention.author_url == "https://example.com/nonexistent"
            assert webmention.author_photo == ""
            assert webmention.mention_type == "like"

    def test_processor_handles_relative_author_url_without_matching_hcard(self, processor):
        """Test relative author URL references fall back to an absolute URL as the name."""
        source_url = "https://example.com/posts/source"
        target_url = "https://mysite.com/article"

        html_content = f'''
        <html>
        <body>
            <article class="h-entry">
                <a class="u-like-of" href="{target_url}">Liked</a>
                <data class="p-author" value="/authors/missing"></data>
            </article>
        </body>
        </html>
        '''

        with _processor_client(processor, return_value=_source_response(status_code=200, text=html_content)):
            webmention = processor.process_webmention(source_url, target_url)

            assert webmention.status == "verified"
            assert webmention.author_name == "https://example.com/authors/missing"
            assert webmention.author_url == "https://example.com/authors/missing"
            assert webmention.author_photo == ""

    def test_processor_uses_rel_author_fragment_to_find_same_page_hcard(self, processor):
        """Test rel=author can point to an h-card already present on the same page."""
        source_url = "https://example.com/posts/source"
        target_url = "https://mysite.com/article"

        html_content = f'''
        <html>
        <head><link rel="author" href="#author"></head>
        <body>
            <div id="author" class="h-card">
                <img class="u-photo" src="/avatar.jpg" alt="Alice">
                <a class="p-name u-url" href="/authors/alice">Alice Author</a>
            </div>
            <article class="h-entry">
                <a class="u-in-reply-to" href="{target_url}">Reply</a>
                <div class="e-content">Reply content</div>
            </article>
        </body>
        </html>
        '''

        with _processor_client(processor, return_value=_source_response(status_code=200, text=html_content)):
            webmention = processor.process_webmention(source_url, target_url)

            assert webmention.status == "verified"
            assert webmention.author_name == "Alice Author"
            assert webmention.author_url == "https://example.com/authors/alice"
            assert webmention.author_photo == "https://example.com/avatar.jpg"

    def test_processor_prefers_explicit_author_over_rel_author_and_page_hcard(self, processor):
        """Test explicit h-entry author data has priority over later authorship fallbacks."""
        source_url = "https://example.com/posts/source"
        target_url = "https://mysite.com/article"

        html_content = f'''
        <html>
        <head><link rel="author" href="#rel-author"></head>
        <body>
            <div id="rel-author" class="h-card">
                <a class="p-name u-url" href="/authors/rel">Rel Author</a>
            </div>
            <div class="h-card">
                <a class="p-name u-url" href="/authors/page">Page Author</a>
            </div>
            <article class="h-entry">
                <div class="p-author h-card">
                    <a class="p-name u-url" href="/authors/explicit">Explicit Author</a>
                </div>
                <a class="u-like-of" href="{target_url}">Liked</a>
            </article>
        </body>
        </html>
        '''

        with _processor_client(processor, return_value=_source_response(status_code=200, text=html_content)):
            webmention = processor.process_webmention(source_url, target_url)

            assert webmention.status == "verified"
            assert webmention.author_name == "Explicit Author"
            assert webmention.author_url == "https://example.com/authors/explicit"

    def test_processor_resolves_relative_rel_author_to_same_page_hcard(self, processor):
        """Test relative rel=author links resolve against the source base URL."""
        source_url = "https://example.com/posts/source"
        target_url = "https://mysite.com/article"

        html_content = f'''
        <html>
        <head><link rel="author" href="/authors/bob"></head>
        <body>
            <div class="h-card">
                <a class="p-name u-url" href="/authors/bob">Bob Author</a>
            </div>
            <article class="h-entry">
                <a class="u-repost-of" href="{target_url}">Repost</a>
            </article>
        </body>
        </html>
        '''

        with _processor_client(processor, return_value=_source_response(status_code=200, text=html_content)):
            webmention = processor.process_webmention(source_url, target_url)

            assert webmention.status == "verified"
            assert webmention.author_name == "Bob Author"
            assert webmention.author_url == "https://example.com/authors/bob"

    def test_processor_uses_final_source_url_as_rel_author_base_after_redirect(self, processor):
        """Test relative rel=author links resolve against the final redirected source URL."""
        source_url = "https://old.example.com/posts/source"
        final_url = "https://new.example.com/posts/final"
        target_url = "https://mysite.com/article"

        html_content = f'''
        <html>
        <head><link rel="author" href="/authors/carol"></head>
        <body>
            <div class="h-card">
                <img class="u-photo" src="avatar.jpg" alt="Carol">
                <a class="p-name u-url" href="/authors/carol">Carol Author</a>
            </div>
            <article class="h-entry">
                <a class="u-like-of" href="{target_url}">Liked</a>
            </article>
        </body>
        </html>
        '''

        with _processor_client(
            processor,
            side_effect=[
                _source_response(status_code=302, headers={"Location": final_url}),
                _source_response(status_code=200, text=html_content),
            ],
        ):
            webmention = processor.process_webmention(source_url, target_url)

            assert webmention.status == "verified"
            assert webmention.author_name == "Carol Author"
            assert webmention.author_url == "https://new.example.com/authors/carol"
            assert webmention.author_photo == "https://new.example.com/posts/avatar.jpg"

    def test_processor_uses_single_page_level_hcard_fallback(self, processor):
        """Test a single page-level h-card is used when an h-entry has no author."""
        source_url = "https://example.com/posts/source"
        target_url = "https://mysite.com/article"

        html_content = f'''
        <html>
        <body>
            <div class="h-card">
                <img class="u-photo" src="/dana.jpg" alt="Dana">
                <a class="p-name u-url" href="/authors/dana">Dana Author</a>
            </div>
            <article class="h-entry">
                <a class="u-in-reply-to" href="{target_url}">Reply</a>
                <div class="e-content">No explicit author here.</div>
            </article>
        </body>
        </html>
        '''

        with _processor_client(processor, return_value=_source_response(status_code=200, text=html_content)):
            webmention = processor.process_webmention(source_url, target_url)

            assert webmention.status == "verified"
            assert webmention.author_name == "Dana Author"
            assert webmention.author_url == "https://example.com/authors/dana"
            assert webmention.author_photo == "https://example.com/dana.jpg"

    def test_processor_uses_page_hcard_when_rel_author_has_no_matching_hcard(self, processor):
        """Test an unresolved rel=author link can fall through to the page-level h-card fallback."""
        source_url = "https://example.com/posts/source"
        target_url = "https://mysite.com/article"

        html_content = f'''
        <html>
        <head><link rel="author" href="/authors/missing"></head>
        <body>
            <div class="h-card">
                <a class="p-name u-url" href="/authors/erin">Erin Author</a>
            </div>
            <article class="h-entry">
                <a class="u-in-reply-to" href="{target_url}">Reply</a>
            </article>
        </body>
        </html>
        '''

        with _processor_client(processor, return_value=_source_response(status_code=200, text=html_content)):
            webmention = processor.process_webmention(source_url, target_url)

            assert webmention.status == "verified"
            assert webmention.author_name == "Erin Author"
            assert webmention.author_url == "https://example.com/authors/erin"

    def test_processor_declines_ambiguous_page_level_hcard_fallback(self, processor):
        """Test multiple page-level h-cards do not produce a guessed fallback author."""
        source_url = "https://example.com/posts/source"
        target_url = "https://mysite.com/article"

        html_content = f'''
        <html>
        <body>
            <div class="h-card"><a class="p-name u-url" href="/authors/one">One Author</a></div>
            <div class="h-card"><a class="p-name u-url" href="/authors/two">Two Author</a></div>
            <article class="h-entry">
                <a class="u-like-of" href="{target_url}">Liked</a>
            </article>
        </body>
        </html>
        '''

        with _processor_client(processor, return_value=_source_response(status_code=200, text=html_content)):
            webmention = processor.process_webmention(source_url, target_url)

            assert webmention.status == "verified"
            assert webmention.author_name == ""
            assert webmention.author_url == ""
            assert webmention.author_photo == ""

    def test_processor_does_not_use_local_profile_for_remote_source_author_claim(self, processor):
        """Remote source pages cannot impersonate local profiles by claiming their u-url."""
        user = get_user_model().objects.create_user(username="localauthor", email="local@example.com")
        Profile.objects.create(
            user=user,
            h_card={
                "name": ["Local Profile Name"],
                "url": ["https://example.com/authors/local"],
                "photo": ["https://example.com/local-profile.jpg"],
            },
        )
        source_url = "https://remote.example.com/posts/source"
        target_url = "https://mysite.com/article"

        html_content = f'''
        <html>
        <head><link rel="author" href="https://example.com/authors/local"></head>
        <body>
            <div class="h-card">
                <img class="u-photo" src="https://remote.example.com/remote.jpg" alt="Remote">
                <a class="p-name u-url" href="https://example.com/authors/local">Remote Parsed Name</a>
            </div>
            <article class="h-entry">
                <a class="u-in-reply-to" href="{target_url}">Reply</a>
            </article>
        </body>
        </html>
        '''

        with _processor_client(processor, return_value=_source_response(status_code=200, text=html_content)):
            webmention = processor.process_webmention(source_url, target_url)

            assert webmention.status == "verified"
            assert webmention.author_name == "Remote Parsed Name"
            assert webmention.author_url == "https://example.com/authors/local"
            assert webmention.author_photo == "https://remote.example.com/remote.jpg"

    def test_processor_uses_local_profile_after_canonical_hcard_url_match(self, processor):
        """Test Profile overrides still apply after canonical h-card URL matching."""
        user = get_user_model().objects.create_user(username="canonicalauthor", email="canonical@example.com")
        Profile.objects.create(
            user=user,
            h_card={
                "name": ["Canonical Profile Name"],
                "url": ["https://example.com/authors/canonical"],
                "photo": ["https://example.com/canonical-profile.jpg"],
            },
        )
        source_url = "https://example.com/posts/source"
        target_url = "https://mysite.com/article"

        html_content = f'''
        <html>
        <head><link rel="author" href="https://www.example.com/authors/canonical/"></head>
        <body>
            <div class="h-card">
                <img class="u-photo" src="https://remote.example.com/remote.jpg" alt="Remote">
                <a class="p-name u-url" href="https://example.com/authors/canonical">Remote Parsed Name</a>
            </div>
            <article class="h-entry">
                <a class="u-in-reply-to" href="{target_url}">Reply</a>
            </article>
        </body>
        </html>
        '''

        with _processor_client(processor, return_value=_source_response(status_code=200, text=html_content)):
            webmention = processor.process_webmention(source_url, target_url)

            assert webmention.status == "verified"
            assert webmention.author_name == "Canonical Profile Name"
            assert webmention.author_url == "https://example.com/authors/canonical"
            assert webmention.author_photo == "https://example.com/canonical-profile.jpg"


from indieweb.processors import _html_links_to_source_domain, _html_links_to_target  # noqa: E402

ANCHOR_ONLY_NEGATIVE_FIXTURES = [
    ('<link rel="alternate" href="https://target.example/post"/>', "link element"),
    ('<base href="https://target.example/post"/>', "base element"),
    ('<map><area href="https://target.example/post"/></map>', "area element"),
]


@pytest.mark.parametrize("html,label", ANCHOR_ONLY_NEGATIVE_FIXTURES)
def test_html_links_to_target_rejects_non_anchor(html, label):
    assert _html_links_to_target(html, "https://target.example/post") is False, label


def test_html_links_to_target_accepts_anchor():
    html = '<a href="https://target.example/post">link</a>'
    assert _html_links_to_target(html, "https://target.example/post") is True


@pytest.mark.parametrize("html,label", ANCHOR_ONLY_NEGATIVE_FIXTURES)
def test_html_links_to_source_domain_rejects_non_anchor(html, label):
    html_for_domain = html.replace("target.example/post", "source.example")
    assert _html_links_to_source_domain(html_for_domain, "https://source.example/page") is False, label


def test_html_links_to_source_domain_accepts_anchor():
    html = '<a href="https://source.example/about">about</a>'
    assert _html_links_to_source_domain(html, "https://source.example/page") is True


def test_canonicalize_storage_url_rejects_userinfo():
    """Direct callers must not be able to collapse userinfo via canonicalization."""
    from indieweb.processors import (
        WebmentionCanonicalizationError,
        canonicalize_webmention_storage_url,
    )

    with pytest.raises(WebmentionCanonicalizationError):
        canonicalize_webmention_storage_url("https://alice@example.com/post")
    with pytest.raises(WebmentionCanonicalizationError):
        canonicalize_webmention_storage_url("https://alice:secret@example.com/post")


def test_canonicalize_storage_url_collapses_cosmetic_variants():
    """Two cosmetic variants of the same logical pair must canonicalize equal."""
    from indieweb.processors import canonicalize_webmention_storage_url

    a = canonicalize_webmention_storage_url("HTTPS://Example.com:443/post")
    b = canonicalize_webmention_storage_url("https://example.com/post")
    assert a == b


def _nested_candidate(identity: str, **overrides: str) -> dict:
    candidate = {
        "identity": identity,
        "response_url": identity,
        "author_name": "Alice",
        "author_url": "https://alice.example/",
        "author_photo": "https://alice.example/photo.jpg",
        "content": "Nice",
        "content_html": "<p>Nice</p>",
        "published": None,
        "mention_type": "reply",
        "parsed_h_entry": {},
        "content_digest": "digest",
    }
    candidate.update(overrides)
    return candidate


@pytest.mark.django_db
def test_sync_nested_responses_enforces_url_validators_at_ingest():
    """Nested-response URLs pass the model validators before save, not only producer-side filters."""
    webmention = Webmention.objects.create(
        source_url="https://source.example/post", target_url="https://mysite.com/article", status="verified"
    )
    stale = WebmentionNestedResponse.objects.create(
        webmention=webmention,
        identity="javascript:alert(1)",
        first_seen_at=django_timezone.now(),
        last_seen_at=django_timezone.now(),
    )
    candidates = [
        _nested_candidate("https://reply.example/ok"),
        _nested_candidate(
            "https://reply.example/bad-optional-urls",
            response_url="javascript:alert(1)",
            author_url="ftp://alice.example/",
            author_photo="https://" + "a" * 250 + ".example/p.jpg",
        ),
        _nested_candidate("javascript:alert(1)"),
    ]

    WebmentionProcessor()._sync_nested_responses(
        webmention=webmention, candidates=candidates, previous_identities=set(), seen_at=django_timezone.now()
    )

    rows = {row.identity: row for row in WebmentionNestedResponse.objects.filter(webmention=webmention)}
    assert rows["https://reply.example/ok"].author_url == "https://alice.example/"
    blanked = rows["https://reply.example/bad-optional-urls"]
    assert (blanked.response_url, blanked.author_url, blanked.author_photo) == ("", "", "")
    assert blanked.author_name == "Alice"
    # The invalid identity is dropped, so its existing row is retired instead of refreshed.
    stale.refresh_from_db()
    assert stale.status == "missing"


def _local_profile(username: str, url: str) -> Profile:
    user = get_user_model().objects.create_user(username=username, email=f"{username}@example.com")
    return Profile.objects.create(user=user, h_card={"name": [username], "url": [url]})


@pytest.mark.django_db
@pytest.mark.parametrize(
    "author_url",
    [
        "https://example.com/authors/me",
        "https://Example.COM/authors/me",
        "HTTPS://example.com:443/authors/me",
        "https://example.com/authors/me/",
        "https://EXAMPLE.com:443/authors/me/",
    ],
)
def test_get_local_profile_matches_canonical_url_variants(author_url):
    profile = _local_profile("me", "https://example.com/authors/me")

    found = WebmentionProcessor()._get_local_profile(author_url, source_url="https://example.com/posts/1")

    assert found == profile


@pytest.mark.django_db
def test_get_local_profile_matches_stored_variant_and_idna():
    from django.contrib.sites.models import Site

    Site.objects.update(domain="bücher.example")
    Site.objects.clear_cache()
    profile = _local_profile("idn", "https://BÜCHER.example:443/me/")

    processor = WebmentionProcessor()
    assert processor._get_local_profile("https://xn--bcher-kva.example/me", source_url="https://bücher.example/p") == (
        profile
    )
    assert processor._get_local_profile("https://bücher.example/me", source_url="https://bücher.example/p") == profile


@pytest.mark.django_db
@pytest.mark.parametrize(
    "author_url",
    [
        "https://example.com/Authors/me",  # path case is significant
        "https://example.com/authors/me?x=1",
        "https://www.example.com/authors/me",
        "http://example.com:8443/authors/me",
        "ftp://example.com/authors/me",
        "https://user@example.com/authors/me",
    ],
)
def test_get_local_profile_does_not_match_different_urls(author_url):
    _local_profile("me", "https://example.com/authors/me")

    assert WebmentionProcessor()._get_local_profile(author_url, source_url="https://example.com/posts/1") is None


@pytest.mark.django_db
def test_get_local_profile_still_requires_local_source():
    _local_profile("me", "https://example.com/authors/me")

    processor = WebmentionProcessor()
    assert (
        processor._get_local_profile("https://EXAMPLE.com/authors/me/", source_url="https://remote.example/p") is None
    )


@pytest.mark.django_db
def test_get_local_profile_ambiguous_canonical_match_falls_back(caplog):
    _local_profile("first", "https://example.com/authors/me")
    _local_profile("second", "https://Example.com/authors/me/")
    processor = WebmentionProcessor()

    # An exact stored match is unique and wins.
    assert processor._get_local_profile(
        "https://example.com/authors/me", source_url="https://example.com/p"
    ).user.username == ("first")
    # A variant that only matches after normalisation is ambiguous: no profile.
    with caplog.at_level("WARNING", logger="indieweb.processors"):
        for _ in range(3):
            assert (
                processor._get_local_profile("https://example.com:443/authors/me/", source_url="https://example.com/p")
                is None
            )
    assert "2 profiles match author URL" in caplog.text


@pytest.mark.django_db
def test_get_local_profile_duplicate_exact_urls_fall_back():
    _local_profile("first", "https://example.com/authors/me")
    _local_profile("second", "https://example.com/authors/me")

    processor = WebmentionProcessor()
    assert processor._get_local_profile("https://example.com/authors/me", source_url="https://example.com/p") is None


@pytest.mark.django_db
def test_get_local_profile_site_domain_with_default_port():
    from django.contrib.sites.models import Site

    Site.objects.update(domain="localhost:80")
    Site.objects.clear_cache()
    profile = _local_profile("porty", "http://localhost/me")

    processor = WebmentionProcessor()
    assert processor._get_local_profile("http://localhost:80/me/", source_url="http://localhost:80/p") == profile


_UNREPRESENTABLE_PUBLISHED_HTML = """
<html>
<body>
    <article class="h-entry">
        <div class="p-author h-card"><a class="p-name u-url" href="https://example.com">Jane</a></div>
        <div class="e-content"><p>Nice <a href="{target_url}">post</a></p></div>
        <time class="dt-published" datetime="{published}">Then</time>
    </article>
</body>
</html>
"""


@pytest.mark.django_db
@pytest.mark.parametrize(
    "published",
    [
        "0001-01-01T00:30:00+01:00",  # before datetime.min once converted to UTC
        "9999-12-31T23:30:00-01:00",  # after datetime.max once converted to UTC
        "0001-01-01T00:30:00+0100",
        "9999-12-31T23:30:00Z",  # storable in UTC, but overflows in any eastern display zone
        "0001-01-01T00:30:00-01:00",  # storable in UTC, but underflows in any western display zone
    ],
)
def test_processor_drops_published_instants_outside_the_utc_calendar(published):
    """A well-formed offset timestamp whose UTC instant is unrepresentable is not stored."""
    processor = WebmentionProcessor()
    source_url = "https://example.com/post"
    target_url = "https://mysite.com/article"
    html_content = _UNREPRESENTABLE_PUBLISHED_HTML.format(target_url=target_url, published=published)

    with _processor_client(processor, return_value=_source_response(status_code=200, text=html_content)):
        webmention = processor.process_webmention(source_url, target_url)

    webmention.refresh_from_db()
    assert webmention.status == "verified"
    assert webmention.author_name == "Jane"
    assert webmention.published is None


def test_extract_published_keeps_representable_year_boundary_instants():
    """Year-boundary instants more than a day inside the UTC calendar are still parsed."""
    early = webmention_microformats.extract_published({"properties": {"published": ["0001-01-02T23:30:00-01:00"]}})
    late = webmention_microformats.extract_published({"properties": {"published": ["9999-12-30T00:30:00+01:00"]}})

    assert early is not None and early.isoformat() == "0001-01-02T23:30:00-01:00"
    assert late is not None and late.isoformat() == "9999-12-30T00:30:00+01:00"


_AUTHOR_FRAGMENT_HTML = """
<html>
<head>{head}</head>
<body>
    <div id="author" class="h-card">
        <a class="p-name u-url" href="/authors/local">Local Card</a>
    </div>
    <div class="h-card"><a class="p-name u-url" href="/authors/other">Second Card</a></div>
    <article class="h-entry">
        {author}
        <a class="u-in-reply-to" href="{target_url}">Reply</a>
        <div class="e-content">Reply content</div>
    </article>
</body>
</html>
"""


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("head", "author"),
    [
        ("", '<a class="u-author" href="https://other.example/profile#author">Other</a>'),
        ("", '<a class="u-author" href="/about#author">About</a>'),
        ('<link rel="author" href="https://other.example/profile#author">', ""),
    ],
)
def test_processor_ignores_same_named_local_card_for_other_document_author_fragment(head, author):
    """An author reference to another document's #author must not pick up this page's #author card."""
    processor = WebmentionProcessor()
    source_url = "https://example.com/posts/source"
    target_url = "https://mysite.com/article"
    html_content = _AUTHOR_FRAGMENT_HTML.format(head=head, author=author, target_url=target_url)

    with _processor_client(processor, return_value=_source_response(status_code=200, text=html_content)):
        webmention = processor.process_webmention(source_url, target_url)

    assert webmention.status == "verified"
    # Two page-level cards keep the single-card fallback out of the picture.
    assert webmention.author_name not in ("Local Card", "Second Card")
    assert webmention.author_url != "https://example.com/authors/local"


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("head", "author"),
    [
        ("", '<a class="u-author" href="#author">Me</a>'),
        ("", '<a class="u-author" href="https://example.com/posts/source#author">Me</a>'),
        ('<link rel="author" href="https://example.com/posts/source#author">', ""),
    ],
)
def test_processor_resolves_same_document_author_fragment_to_local_card(head, author):
    """Fragment references that identify the fetched document still resolve to its card."""
    processor = WebmentionProcessor()
    source_url = "https://example.com/posts/source"
    target_url = "https://mysite.com/article"
    html_content = _AUTHOR_FRAGMENT_HTML.format(head=head, author=author, target_url=target_url)

    with _processor_client(processor, return_value=_source_response(status_code=200, text=html_content)):
        webmention = processor.process_webmention(source_url, target_url)

    assert webmention.status == "verified"
    assert webmention.author_name == "Local Card"
    assert webmention.author_url == "https://example.com/authors/local"


@override_settings(TIME_ZONE="Europe/Berlin")
def test_extract_published_drops_naive_instant_unrepresentable_in_default_zone():
    """Naive dates keep their default-zone interpretation, and are dropped when that leaves the calendar."""
    dropped = webmention_microformats.extract_published({"properties": {"published": ["0001-01-01T00:30:00"]}})
    kept = webmention_microformats.extract_published({"properties": {"published": ["2026-05-01T10:00:00"]}})

    assert dropped is None
    assert kept is not None and kept.tzinfo is None and kept.isoformat() == "2026-05-01T10:00:00"


@pytest.mark.django_db
def test_overlong_author_data_does_not_block_the_webmention():
    """PostgreSQL refuses values beyond the column length; SQLite would store them."""
    target = "https://mysite.com/post"
    long_url = "https://cdn.example/avatar.jpg?signature=" + "a" * 200
    author = (
        f'<div class="p-author h-card"><a class="u-url" href="{long_url}">me</a>'
        f'<img class="u-photo" src="{long_url}" alt=""><span class="p-name">{"N" * 201}</span></div>'
    )
    html = (
        f'<article class="h-entry">{author}<a class="u-in-reply-to" href="{target}">post</a>'
        '<p class="e-content">Parent</p>'
        f'<article class="h-entry">{author}<a class="u-url" href="https://child.example/1">c</a>'
        "</article></article>"
    )
    with _make_test_http_client(lambda request: _source_response(status_code=200, text=html)) as client:
        webmention = WebmentionProcessor(client=client).process_webmention("https://source.example/reply", target)

    webmention.refresh_from_db()
    assert webmention.status == "verified"
    [child] = webmention.nested_responses.all()
    for row in (webmention, child):
        assert (row.author_name, row.author_url, row.author_photo) == ("N" * 200, "", "")
        for field_name in ("author_name", "author_url", "author_photo"):
            assert len(getattr(row, field_name)) <= row._meta.get_field(field_name).max_length


@pytest.mark.django_db
def test_author_data_at_the_column_length_is_kept():
    target = "https://mysite.com/post"
    photo = "https://cdn.example/" + "a" * 180
    html = (
        f'<article class="h-entry"><div class="p-author h-card"><img class="u-photo" src="{photo}" alt="">'
        f'<span class="p-name">{"N" * 200}</span></div><a class="u-in-reply-to" href="{target}">post</a></article>'
    )
    with _make_test_http_client(lambda request: _source_response(status_code=200, text=html)) as client:
        webmention = WebmentionProcessor(client=client).process_webmention("https://source.example/reply", target)

    assert (webmention.author_name, webmention.author_photo) == ("N" * 200, photo)


@pytest.mark.django_db
@pytest.mark.parametrize("encoding", ["iso-8859-1", "windows-1252"])
def test_processor_reads_the_encoding_named_in_the_source_html(encoding):
    target = "https://target.example/post/"
    html = (
        f'<html><head><meta charset="{encoding}"></head><body><article class="h-entry">'
        f'<a class="u-in-reply-to" href="{target}">post</a>'
        '<a class="p-author h-card" href="https://source.example/">Jörg Müller</a>'
        '<p class="e-content">Schöne Grüße</p></article></body></html>'
    )
    response = httpx.Response(200, headers={"content-type": "text/html"}, content=html.encode(encoding))

    with httpx.Client(transport=httpx.MockTransport(lambda request: response)) as client:
        mention = WebmentionProcessor(client=client).process_webmention("https://source.example/reply", target)

    assert (mention.status, mention.author_name, mention.content) == ("verified", "Jörg Müller", "Schöne Grüße")


class _ToggleSpamChecker:
    is_spam = True

    def check(self, webmention):
        return {**(webmention.spam_check_result or {}), "is_spam": self.is_spam}


@pytest.mark.django_db
@pytest.mark.parametrize("marked_by_owner", [False, True])
def test_spam_checker_can_only_withdraw_its_own_verdict(settings, monkeypatch, marked_by_owner):
    settings.INDIEWEB_SPAM_CHECKER = f"{__name__}._ToggleSpamChecker"
    source, target = "https://source.example/reply", "https://target.example/post/"
    if marked_by_owner:
        Webmention.objects.create(
            source_url=source, target_url=target, status="spam", spam_check_result={"is_spam": False}
        )
    html = f'<a href="{target}">post</a>'

    with httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, headers={"content-type": "text/html"}, text=html)
        )
    ) as client:
        processor = WebmentionProcessor(client=client)
        assert processor.process_webmention(source, target).status == "spam"
        monkeypatch.setattr(_ToggleSpamChecker, "is_spam", False)
        mention = processor.process_webmention(source, target)

    assert mention.status == ("spam" if marked_by_owner else "verified")


@pytest.mark.django_db
def test_spam_checker_cannot_take_over_an_earlier_owner_decision(settings, monkeypatch):
    """The owner lifted the decision; the checker returns its metadata with a new verdict."""
    settings.INDIEWEB_SPAM_CHECKER = f"{__name__}._ToggleSpamChecker"
    source, target = "https://source.example/reply", "https://target.example/post/"
    Webmention.objects.create(
        source_url=source,
        target_url=target,
        status="pending",
        spam_check_result={"is_spam": True, "overruled_by_owner": True},
    )
    response = httpx.Response(200, headers={"content-type": "text/html"}, text=f'<a href="{target}">post</a>')

    with httpx.Client(transport=httpx.MockTransport(lambda request: response)) as client:
        processor = WebmentionProcessor(client=client)
        assert processor.process_webmention(source, target).status == "spam"
        monkeypatch.setattr(_ToggleSpamChecker, "is_spam", False)
        assert processor.process_webmention(source, target).status == "verified"
