import socket
from collections.abc import Callable
from datetime import timedelta
from unittest.mock import ANY, Mock, patch
from urllib.parse import parse_qs
from uuid import uuid4

import httpx
import pytest
from django.db import OperationalError
from django.test import override_settings
from django.utils import timezone

from indieweb import outbound_history, senders
from indieweb.models import WebmentionOutboundTarget
from indieweb.senders import WebmentionSender

pytestmark = pytest.mark.django_db


@pytest.fixture
def sender():
    return WebmentionSender()


@pytest.fixture
def source_url():
    return "https://example.com/my-post"


@pytest.fixture
def target_url():
    return "https://target.com/their-post"


def _sender_response(*, status_code=200, text="", headers=None):
    """Build an httpx.Response for sender redirect tests."""
    return httpx.Response(status_code, headers=headers or {}, text=text)


def _make_test_client(handler: Callable[[httpx.Request], httpx.Response]) -> httpx.Client:
    """Build an httpx.Client backed by MockTransport for sender tests."""
    return httpx.Client(transport=httpx.MockTransport(handler))


def _request_urls(captured: list[httpx.Request]) -> list[str]:
    return [str(request.url) for request in captured]


def test_extract_urls_from_html(sender, source_url, target_url):
    """Test extracting URLs from HTML content."""
    html = """
    <html>
    <body>
        <p>Check out this <a href="https://example.com/page1">link</a></p>
        <p>And this <a href="https://example.com/page2">other link</a></p>
        <p>Relative link: <a href="/relative">here</a></p>
        <p>No href: <a>broken</a></p>
    </body>
    </html>
    """

    urls = sender.extract_urls(html)

    assert len(urls) == 3
    assert "https://example.com/page1" in urls
    assert "https://example.com/page2" in urls
    assert "/relative" in urls


def test_extract_urls_handles_duplicates(sender, source_url, target_url):
    """Test that duplicate URLs are removed."""
    html = """
    <html>
    <body>
        <p><a href="https://example.com/page">Link 1</a></p>
        <p><a href="https://example.com/page">Link 2</a></p>
    </body>
    </html>
    """

    urls = sender.extract_urls(html)

    assert len(urls) == 1
    assert "https://example.com/page" in urls


def test_extract_external_target_urls_filters_unsafe_hosts(sender, source_url):
    """Private and metadata targets are not eligible for outbound discovery."""
    html = """
    <a href="https://target.com/post">Public</a>
    <a href="http://127.0.0.1/admin">Loopback</a>
    <a href="http://169.254.169.254/latest/meta-data/">Metadata</a>
    <a href="ftp://target.com/file">FTP</a>
    """

    assert sender._extract_external_target_urls(source_url, html) == ["https://target.com/post"]


@override_settings(INDIEWEB_WEBMENTION_MAX_TARGETS_PER_SOURCE=3, INDIEWEB_WEBMENTION_MAX_TARGETS_PER_HOST=2)
def test_limit_target_urls_caps_per_source_and_per_host(sender):
    """Outbound sender fanout caps keep one source page from targeting unbounded URLs."""
    urls = [
        "https://a.example/1",
        "https://a.example/2",
        "https://a.example/3",
        "https://b.example/1",
        "https://c.example/1",
    ]

    assert sender._limit_target_urls(urls) == [
        "https://a.example/1",
        "https://a.example/2",
        "https://b.example/1",
    ]


@override_settings(INDIEWEB_WEBMENTION_MAX_TARGETS_PER_SOURCE=None, INDIEWEB_WEBMENTION_MAX_TARGETS_PER_HOST=None)
def test_limit_target_urls_can_be_disabled_for_trusted_content(sender):
    urls = [f"https://target{i}.example/post" for i in range(60)]

    assert sender._limit_target_urls(urls) == urls


@override_settings(INDIEWEB_WEBMENTION_MAX_TARGETS_PER_SOURCE=3, INDIEWEB_WEBMENTION_MAX_TARGETS_PER_HOST=2)
def test_resend_salmentions_applies_fanout_caps_before_discovery(sender, source_url):
    """Salmention resend cannot bypass sender fanout caps with current or historical targets."""
    html_content = """
    <a href="https://a.example/1">A1</a>
    <a href="https://a.example/2">A2</a>
    <a href="https://a.example/3">A3</a>
    <a href="https://b.example/1">B1</a>
    """
    WebmentionOutboundTarget.objects.create(source_url=source_url, target_url="https://history.example/1")
    WebmentionOutboundTarget.objects.create(source_url=source_url, target_url="https://history.example/2")

    with patch.object(
        sender, "discover_endpoint", side_effect=lambda target, **kwargs: f"{target}/webmention"
    ) as discover:
        with patch.object(
            sender,
            "send_webmention",
            side_effect=lambda *args, **kwargs: {"success": True, "status_code": 202},
        ):
            results = sender.resend_salmentions(source_url, html_content)

    expected_targets = ["https://a.example/1", "https://a.example/2", "https://b.example/1"]
    assert [result["target"] for result in results] == expected_targets
    assert [call.args[0] for call in discover.call_args_list] == expected_targets


@override_settings(INDIEWEB_WEBMENTION_MAX_TARGETS_PER_SOURCE=3, INDIEWEB_WEBMENTION_MAX_TARGETS_PER_HOST=2)
def test_salmention_preview_applies_fanout_caps_before_discovery(sender, source_url):
    """Dry-run Salmention previews reflect the capped resend target set."""
    for target_url in (
        "https://a.example/1",
        "https://a.example/2",
        "https://a.example/3",
        "https://b.example/1",
    ):
        WebmentionOutboundTarget.objects.create(source_url=source_url, target_url=target_url)

    with patch.object(sender, "discover_endpoint", return_value=None) as discover:
        results = sender.preview_salmention_resend_targets(source_url, "<p>No current links</p>")

    expected_targets = ["https://a.example/1", "https://a.example/2", "https://b.example/1"]
    assert [result["target"] for result in results] == expected_targets
    assert [call.args[0] for call in discover.call_args_list] == expected_targets


def test_discover_endpoint_from_link_header(sender, source_url, target_url):
    """Test discovering webmention endpoint from Link header."""
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, headers={"Link": '<https://target.com/webmention>; rel="webmention"'})

    with _make_test_client(handler) as client:
        endpoint = sender.discover_endpoint(target_url, client=client)
        assert not client.is_closed

    assert endpoint == "https://target.com/webmention"
    assert [request.method for request in captured] == ["HEAD", "GET"]
    assert str(captured[0].url) == target_url


@override_settings(INDIEWEB_WEBMENTION_HEAD_MAX_BYTES=4096)
@patch("indieweb.senders.request_with_webmention_redirects")
def test_discover_endpoint_passes_head_response_cap_to_helper(
    mock_request_with_redirects, sender, source_url, target_url
):
    """HEAD discovery is routed through the bounded streaming redirect helper."""

    class _Discovered:
        response = httpx.Response(200)
        final_url = target_url

    mock_request_with_redirects.return_value = _Discovered()

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200)

    assert sender.discover_endpoint(target_url, client=_make_test_client(handler)) is None
    assert mock_request_with_redirects.call_args.kwargs["max_bytes"] == 4096


def test_discover_endpoint_follows_redirect_to_link_header(sender, source_url, target_url):
    """Test endpoint discovery follows target redirects before reading Link headers."""
    final_url = "https://target.com/canonical/their-post"
    responses = iter(
        [
            _sender_response(status_code=302, headers={"Location": final_url}),
            _sender_response(status_code=200, headers={"Link": '<https://target.com/webmention>; rel="webmention"'}),
        ]
        * 2
    )
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return next(responses)

    endpoint = sender.discover_endpoint(target_url, client=_make_test_client(handler))

    assert endpoint == "https://target.com/webmention"
    assert _request_urls(captured) == [target_url, final_url] * 2


def test_discover_endpoint_resolves_relative_link_header_against_final_url(sender, source_url, target_url):
    """Test relative Link endpoints after redirects use the final target page URL."""
    final_url = "https://target.com/canonical/their-post"
    responses = iter(
        [
            _sender_response(status_code=301, headers={"Location": final_url}),
            _sender_response(status_code=200, headers={"Link": '<wm>; rel="webmention"'}),
        ]
        * 2
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return next(responses)

    endpoint = sender.discover_endpoint(target_url, client=_make_test_client(handler))

    assert endpoint == "https://target.com/canonical/wm"


def test_discover_endpoint_from_link_header_with_multiple_rels(sender, source_url, target_url):
    """Test discovering webmention endpoint from Link header with multiple rel values."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={
                "Link": '<https://target.com/other>; rel="other", <https://target.com/webmention>; rel="webmention"',
            },
        )

    endpoint = sender.discover_endpoint(target_url, client=_make_test_client(handler))

    assert endpoint == "https://target.com/webmention"


def test_discover_endpoint_from_html_link_tag(sender, source_url, target_url):
    """Test discovering webmention endpoint from HTML link tag."""
    captured: list[httpx.Request] = []
    html = """
    <html>
    <head>
        <link rel="webmention" href="/webmention-endpoint" />
    </head>
    </html>
    """

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        if request.method == "HEAD":
            return httpx.Response(200)
        return httpx.Response(200, text=html)

    endpoint = sender.discover_endpoint(target_url, client=_make_test_client(handler))

    assert endpoint == "https://target.com/webmention-endpoint"
    methods = [request.method for request in captured]
    assert methods == ["HEAD", "GET"]
    assert str(captured[1].url) == target_url


def test_discover_endpoint_resolves_html_endpoint_against_final_url(sender, source_url, target_url):
    """Test HTML endpoint discovery after redirects uses the final page URL."""
    final_url = "https://target.com/canonical/their-post"
    head_responses = iter(
        [
            _sender_response(status_code=302, headers={"Location": final_url}),
            _sender_response(status_code=200),
        ]
    )
    get_responses = iter(
        [
            _sender_response(status_code=302, headers={"Location": final_url}),
            _sender_response(
                status_code=200,
                text="""
                <html>
                <head>
                    <link rel="webmention" href="wm" />
                </head>
                </html>
                """,
            ),
        ]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "HEAD":
            return next(head_responses)
        return next(get_responses)

    endpoint = sender.discover_endpoint(target_url, client=_make_test_client(handler))

    assert endpoint == "https://target.com/canonical/wm"


def test_discover_endpoint_from_html_a_tag(sender, source_url, target_url):
    """Test discovering webmention endpoint from HTML a tag."""
    html = """
    <html>
    <body>
        <a rel="webmention" href="/webmention">Webmention endpoint</a>
    </body>
    </html>
    """

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "HEAD":
            return httpx.Response(200)
        return httpx.Response(200, text=html)

    endpoint = sender.discover_endpoint(target_url, client=_make_test_client(handler))

    assert endpoint == "https://target.com/webmention"


def test_discover_endpoint_relative_url(sender, source_url, target_url):
    """Test that relative URLs are resolved correctly."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"Link": '</api/webmention>; rel="webmention"'})

    endpoint = sender.discover_endpoint("https://example.com/post/123", client=_make_test_client(handler))

    assert endpoint == "https://example.com/api/webmention"


def test_discover_endpoint_not_found(sender, source_url, target_url):
    """Test when no webmention endpoint is found."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "HEAD":
            return httpx.Response(200)
        return httpx.Response(200, text="<html><body>No webmention here</body></html>")

    endpoint = sender.discover_endpoint(target_url, client=_make_test_client(handler))

    assert endpoint is None


def test_discover_endpoint_handles_request_exception(sender, source_url, target_url):
    """Test that discovery handles request exceptions gracefully."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.RequestError("Network error")

    endpoint = sender.discover_endpoint(target_url, client=_make_test_client(handler))

    assert endpoint is None


def _form_body(request: httpx.Request) -> dict[str, list[str]]:
    return parse_qs(request.content.decode("ascii"))


def test_send_webmention_success(sender, source_url, target_url):
    """Test successful webmention sending."""
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(201)

    endpoint = "https://target.com/webmention"
    result = sender.send_webmention(source_url, target_url, endpoint, client=_make_test_client(handler))

    assert result["success"] is True
    assert result["status_code"] == 201
    assert len(captured) == 1
    assert captured[0].method == "POST"
    assert str(captured[0].url) == endpoint
    assert _form_body(captured[0]) == {"source": [source_url], "target": [target_url]}


@pytest.mark.parametrize("status_code", [202, 503])
@pytest.mark.parametrize("broken_logger", [False, True])
def test_send_webmentions_preserves_post_outcome_when_owned_close_fails(
    sender, source_url, target_url, monkeypatch, status_code, broken_logger
):
    endpoint = "https://target.com/webmention"
    handler = Mock(side_effect=lambda request: httpx.Response(status_code))
    monkeypatch.setattr(sender, "discover_endpoint", lambda *args, **kwargs: endpoint)
    monkeypatch.setattr(senders, "default_address_resolver", lambda host, port: ["93.184.216.34"])
    warning_error = RuntimeError("Log sink unavailable") if broken_logger else None

    with _make_test_client(handler) as owned:
        monkeypatch.setattr(senders.httpx, "Client", lambda **kwargs: owned)
        with (
            patch.object(owned, "close", side_effect=OSError("Synthetic cleanup details")) as close,
            patch.object(senders.logger, "warning", side_effect=warning_error) as warning,
        ):
            results = sender.send_webmentions(source_url, [target_url])

    success = status_code == 202
    expected = {"success": success, "status_code": status_code, "target": target_url, "endpoint": endpoint}
    if not success:
        expected["error"] = "HTTP 503"
    assert results == [expected]
    close.assert_called_once_with()
    warning.assert_called_once_with("Failed to close Webmention delivery client")
    handler.assert_called_once()
    assert handler.call_args.args[0].method == "POST"
    target = WebmentionOutboundTarget.objects.get(source_url=source_url, target_url=target_url)
    assert target.last_success is success
    assert target.last_status_code == status_code
    assert target.last_error == expected.get("error", "")
    assert target.consecutive_failures == int(not success)


def test_send_webmention_leaves_injected_client_open(sender, source_url, target_url):
    with _make_test_client(lambda request: httpx.Response(202)) as client:
        with patch.object(client, "close", side_effect=OSError("Caller owns cleanup")) as close:
            result = sender.send_webmention(source_url, target_url, "https://target.com/webmention", client=client)

        close.assert_not_called()
        assert not client.is_closed
    assert result == {"success": True, "status_code": 202}


def test_send_webmention_includes_vouch_when_provided(sender, source_url, target_url):
    """Test sender can opt in to including a Vouch URL."""
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(202)

    endpoint = "https://target.com/webmention"
    vouch = "https://trusted.example/vouch-for-example"
    result = sender.send_webmention(source_url, target_url, endpoint, vouch=vouch, client=_make_test_client(handler))

    assert result["success"] is True
    assert _form_body(captured[0]) == {"source": [source_url], "target": [target_url], "vouch": [vouch]}


@pytest.mark.parametrize("redirect_status_code", [301, 302, 303, 307, 308])
def test_send_webmention_preserves_post_payload_across_endpoint_redirect(
    sender, source_url, target_url, redirect_status_code
):
    """Test endpoint redirects keep the Webmention POST body."""
    endpoint = "https://target.com/webmention"
    final_endpoint = "https://target.com/api/webmention"
    responses = iter(
        [
            _sender_response(status_code=redirect_status_code, headers={"Location": final_endpoint}),
            _sender_response(status_code=202),
        ]
    )
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return next(responses)

    result = sender.send_webmention(source_url, target_url, endpoint, client=_make_test_client(handler))

    assert result["success"] is True
    assert result["status_code"] == 202
    assert _request_urls(captured) == [endpoint, final_endpoint]
    expected_body = captured[0].content
    assert captured[1].content == expected_body


def test_send_webmention_resolves_relative_endpoint_redirect_location(sender, source_url, target_url):
    """Test relative endpoint redirect locations resolve against the redirecting URL."""
    endpoint = "https://target.com/webmention"
    responses = iter(
        [
            _sender_response(status_code=302, headers={"Location": "/api/webmention"}),
            _sender_response(status_code=202),
        ]
    )
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return next(responses)

    result = sender.send_webmention(source_url, target_url, endpoint, client=_make_test_client(handler))

    assert result["success"] is True
    assert str(captured[1].url) == "https://target.com/api/webmention"


@pytest.mark.parametrize("status_code", [200, 201, 202])
def test_send_webmention_with_different_success_codes(sender, source_url, target_url, status_code):
    """Test that 200, 201, and 202 are all considered success."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code)

    result = sender.send_webmention(
        source_url, target_url, "https://example.com/webmention", client=_make_test_client(handler)
    )

    assert result["success"] is True
    assert result["status_code"] == status_code


def test_send_webmention_failure(sender, source_url, target_url):
    """Test failed webmention sending."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404)

    endpoint = "https://target.com/webmention"
    result = sender.send_webmention(source_url, target_url, endpoint, client=_make_test_client(handler))

    assert result["success"] is False
    assert result["status_code"] == 404
    assert "error" in result


def test_send_webmention_network_error(sender, source_url, target_url):
    """Test webmention sending with network error."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.RequestError("Connection failed")

    endpoint = "https://target.com/webmention"
    result = sender.send_webmention(source_url, target_url, endpoint, client=_make_test_client(handler))

    assert result["success"] is False
    assert result["error"] == "RequestError"


@patch("indieweb.senders.request_with_webmention_redirects")
def test_send_webmention_treats_oversized_response_as_failure(
    mock_request_with_redirects, sender, source_url, target_url
):
    """A hostile Webmention endpoint returning a body larger than the cap is a delivery failure."""
    from indieweb.http_client import HTTPResponseTooLarge

    mock_request_with_redirects.side_effect = HTTPResponseTooLarge("response exceeded 1024 decoded bytes")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200)

    result = sender.send_webmention(
        source_url, target_url, "https://target.com/webmention", client=_make_test_client(handler)
    )

    assert result["success"] is False
    assert result["status_code"] is None
    assert "too large" in result["error"]
    # The cap kwarg must have been threaded through to the redirect helper.
    assert "max_bytes" in mock_request_with_redirects.call_args.kwargs
    assert mock_request_with_redirects.call_args.kwargs["max_bytes"] is not None


@override_settings(INDIEWEB_WEBMENTION_RESPONSE_MAX_BYTES=2048)
@patch("indieweb.senders.request_with_webmention_redirects")
def test_send_webmention_passes_configured_response_cap_to_helper(
    mock_request_with_redirects, sender, source_url, target_url
):
    """Configured INDIEWEB_WEBMENTION_RESPONSE_MAX_BYTES is forwarded to the helper."""
    response = _sender_response(status_code=202)

    class _Delivered:
        pass

    delivered = _Delivered()
    delivered.response = response
    delivered.final_url = "https://target.com/webmention"
    mock_request_with_redirects.return_value = delivered

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(202)

    result = sender.send_webmention(
        source_url, target_url, "https://target.com/webmention", client=_make_test_client(handler)
    )

    assert result["success"] is True
    assert mock_request_with_redirects.call_args.kwargs["max_bytes"] == 2048


def test_send_webmention_rejects_unsafe_vouch_without_post(sender, source_url, target_url):
    """send_webmention validates Vouch even when callers bypass the command."""
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200)

    result = sender.send_webmention(
        source_url,
        target_url,
        "https://target.com/webmention",
        vouch="http://127.0.0.1/vouch",
        client=_make_test_client(handler),
    )

    assert result["success"] is False
    assert captured == []


def test_fetch_content(sender, source_url, target_url):
    """Test fetching content from a URL."""
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, text="<html><body>Test content</body></html>")

    with _make_test_client(handler) as client:
        content = sender.fetch_content("https://example.com/page", client=client)
        assert not client.is_closed

    assert content == "<html><body>Test content</body></html>"
    assert len(captured) == 1
    assert captured[0].method == "GET"
    assert str(captured[0].url) == "https://example.com/page"


def test_fetch_content_follows_redirect(sender, source_url, target_url):
    """Test fetching source content follows bounded redirects."""
    final_url = "https://example.com/canonical/page"
    responses = iter(
        [
            _sender_response(status_code=302, headers={"Location": final_url}),
            _sender_response(status_code=200, text="<html><body>Final content</body></html>"),
        ]
    )
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return next(responses)

    content = sender.fetch_content("https://example.com/page", client=_make_test_client(handler))

    assert content == "<html><body>Final content</body></html>"
    assert _request_urls(captured) == ["https://example.com/page", final_url]


def test_fetch_content_resolves_relative_redirect_location(sender, source_url, target_url):
    """Test relative content redirect locations resolve against the redirecting URL."""
    responses = iter(
        [
            _sender_response(status_code=302, headers={"Location": "/canonical/page"}),
            _sender_response(status_code=200, text="<html><body>Final content</body></html>"),
        ]
    )
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return next(responses)

    content = sender.fetch_content("https://example.com/page", client=_make_test_client(handler))

    assert content == "<html><body>Final content</body></html>"
    assert str(captured[1].url) == "https://example.com/canonical/page"


def test_discover_endpoint_returns_none_when_redirect_limit_exceeded(sender, source_url, target_url):
    """Test discovery returns None for redirect errors."""
    responses = iter(
        [_sender_response(status_code=302, headers={"Location": f"https://target.com/r{i}"}) for i in range(6)]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return next(responses)

    endpoint = sender.discover_endpoint(target_url, client=_make_test_client(handler))

    assert endpoint is None


def test_fetch_content_returns_none_when_redirect_limit_exceeded(sender, source_url, target_url):
    """Test content fetch returns None for redirect errors."""
    responses = iter(
        [_sender_response(status_code=302, headers={"Location": f"https://example.com/r{i}"}) for i in range(6)]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return next(responses)

    content = sender.fetch_content("https://example.com/page", client=_make_test_client(handler))

    assert content is None


def test_fetch_content_returns_none_for_unsupported_redirect_scheme(sender, source_url, target_url):
    """Test redirects only continue to HTTP and HTTPS URLs."""
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(302, headers={"Location": "mailto:a@example.com"})

    content = sender.fetch_content("https://example.com/page", client=_make_test_client(handler))

    assert content is None
    assert len(captured) == 1


def test_send_webmention_returns_failure_when_redirect_limit_exceeded(sender, source_url, target_url):
    """Test endpoint POST redirect errors use the safe failure shape."""
    responses = iter(
        [_sender_response(status_code=302, headers={"Location": f"https://target.com/r{i}"}) for i in range(6)]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return next(responses)

    result = sender.send_webmention(
        source_url,
        target_url,
        "https://target.com/webmention",
        client=_make_test_client(handler),
    )

    assert result["success"] is False
    assert result["status_code"] is None
    assert result["error"] == "WebmentionRedirectError"


def test_fetch_content_error(sender, source_url, target_url):
    """Test fetching content handles errors."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.RequestError("Network error")

    content = sender.fetch_content("https://example.com/page", client=_make_test_client(handler))

    assert content is None


@pytest.mark.parametrize("transport_fails", [False, True])
@pytest.mark.parametrize("broken_logger", [False, True])
def test_fetch_content_preserves_result_when_owned_close_fails(
    sender, source_url, monkeypatch, transport_fails, broken_logger
):
    html = "<p>Source content</p>"

    def handler(request: httpx.Request) -> httpx.Response:
        if transport_fails:
            raise httpx.ConnectError("Synthetic transport error", request=request)
        return httpx.Response(200, text=html)

    with _make_test_client(handler) as owned:
        monkeypatch.setattr(senders.httpx, "Client", lambda **kwargs: owned)
        monkeypatch.setattr(senders, "default_address_resolver", lambda host, port: ["93.184.216.34"])
        warning_error = RuntimeError("Log sink unavailable") if broken_logger else None

        with (
            patch.object(owned, "close", side_effect=OSError("Synthetic cleanup details")) as close,
            patch.object(senders.logger, "warning", side_effect=warning_error) as warning,
        ):
            assert sender.fetch_content(source_url) == (None if transport_fails else html)

    close.assert_called_once_with()
    warning.assert_called_once_with("Failed to close Webmention source fetch client")


def test_send_webmentions_without_html_content(sender, source_url, target_url):
    """Test send_webmentions when HTML content is not provided."""
    with patch.object(sender, "fetch_content") as mock_fetch:
        # Link to a different domain so it's not skipped
        mock_fetch.return_value = '<html><body><a href="https://otherdomain.com/link">Link</a></body></html>'

        with patch.object(sender, "discover_endpoint") as mock_discover:
            mock_discover.return_value = "https://otherdomain.com/webmention"

            with patch.object(sender, "send_webmention") as mock_send:
                mock_send.return_value = {"success": True, "status_code": 201}

                results = sender.send_webmentions(source_url)

                mock_fetch.assert_called_once_with(source_url, deadline=ANY)
                assert len(results) == 1
                assert results[0]["target"] == "https://otherdomain.com/link"


def test_send_webmentions_full_flow(sender, source_url, target_url):
    """Test the full webmention sending flow."""
    html_content = """
    <html>
    <body>
        <p>I wrote about <a href="https://target1.com/post">this post</a></p>
        <p>And also mentioned <a href="https://target2.com/article">this article</a></p>
        <p>But not <a href="https://example.com/my-other-post">my own post</a></p>
    </body>
    </html>
    """

    # Mock endpoint discovery
    with patch.object(sender, "discover_endpoint") as mock_discover:

        def discover_side_effect(url, **kwargs):
            if "target1.com" in url:
                return "https://target1.com/webmention"
            elif "target2.com" in url:
                return None  # No endpoint
            return None

        mock_discover.side_effect = discover_side_effect

        # Mock sending
        with patch.object(sender, "send_webmention") as mock_send:
            mock_send.return_value = {"success": True, "status_code": 201}

            results = sender.send_webmentions(source_url, html_content)

            # Should discover endpoints for both external URLs
            assert mock_discover.call_count == 2
            # Should only send to target1 (which has an endpoint)
            assert mock_send.call_count == 1
            assert len(results) == 1
            assert results[0]["target"] == "https://target1.com/post"
            assert results[0]["success"] is True


def test_send_webmentions_passes_vouch_to_each_delivery(sender, source_url, target_url):
    """Test bulk sending can include the same Vouch URL for each outgoing delivery."""
    html_content = '<html><body><a href="https://target.com/post">Target</a></body></html>'
    vouch = "https://trusted.example/vouch-for-example"

    with patch.object(sender, "discover_endpoint") as mock_discover:
        mock_discover.return_value = "https://target.com/webmention"
        with patch.object(sender, "send_webmention") as mock_send:
            mock_send.return_value = {"success": True, "status_code": 202}

            results = sender.send_webmentions(source_url, html_content, vouch_url=vouch)

    assert len(results) == 1
    mock_send.assert_called_once_with(
        source_url,
        "https://target.com/post",
        "https://target.com/webmention",
        vouch=vouch,
        deadline=ANY,
    )


def test_discover_endpoint_handles_fragment_and_query(sender, source_url, target_url):
    """Test that fragments and query strings don't interfere with endpoint discovery."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"Link": '<https://target.com/webmention>; rel="webmention"'})

    # URL with fragment and query
    endpoint = sender.discover_endpoint(
        "https://target.com/post?param=value#section",
        client=_make_test_client(handler),
    )

    assert endpoint == "https://target.com/webmention"


def test_send_webmentions_records_outbound_target_history(sender, source_url, target_url):
    """Test ordinary sends record history for delivered current external targets."""
    html_content = '<a href="https://target.com/post">Target</a>'
    sent_at = timezone.now()

    with patch("indieweb.senders.timezone.now", return_value=sent_at):
        with patch.object(sender, "discover_endpoint", return_value="https://target.com/webmention"):
            with patch.object(sender, "send_webmention", return_value={"success": True, "status_code": 202}):
                results = sender.send_webmentions(source_url, html_content)

    assert len(results) == 1
    target = WebmentionOutboundTarget.objects.get(source_url=source_url, target_url="https://target.com/post")
    assert target.endpoint_url == "https://target.com/webmention"
    assert target.endpoint_discovered_at == sent_at
    assert target.first_sent_at == sent_at
    assert target.last_sent_at == sent_at
    assert target.last_attempted_at == sent_at
    assert target.last_status_code == 202
    assert target.last_success is True
    assert target.last_error == ""
    assert target.consecutive_failures == 0
    assert target.last_seen_in_source_at == sent_at


@pytest.mark.parametrize("first_status", [202, 503])
def test_send_webmentions_returns_receipts_when_history_recording_fails(sender, source_url, target_url, first_status):
    next_target = "https://next.example/post"
    requests = []

    def post(request):
        requests.append(request)
        return httpx.Response(first_status if len(requests) == 1 else 201)

    record = outbound_history._record_attempt

    def record_history(**kwargs):
        if kwargs["target_url"] == target_url:
            assert len(requests) == 1
            raise OperationalError("Synthetic private database details")
        return record(**kwargs)

    with _make_test_client(post) as client:
        send = sender.send_webmention
        with (
            patch.object(sender, "discover_endpoint", side_effect=lambda url, **kwargs: url + "/wm"),
            patch.object(
                sender, "send_webmention", side_effect=lambda *args, **kwargs: send(*args, client=client, **kwargs)
            ),
            patch.object(outbound_history, "_record_attempt", side_effect=record_history),
        ):
            first, second = sender.send_webmentions(source_url, [target_url, next_target])

    expected = {
        "target": target_url,
        "endpoint": target_url + "/wm",
        "success": first_status == 202,
        "status_code": first_status,
        "history_error": "Outbound history update failed",
    }
    if first_status == 503:
        expected["error"] = "HTTP 503"
    assert first == expected
    assert second == {"target": next_target, "endpoint": next_target + "/wm", "success": True, "status_code": 201}
    assert [request.method for request in requests] == ["POST", "POST"]
    assert [_form_body(request)["target"] for request in requests] == [[target_url], [next_target]]
    saved = WebmentionOutboundTarget.objects.get(source_url=source_url)
    assert (saved.target_url, saved.last_status_code) == (next_target, 201)


@pytest.mark.parametrize("claim_replaced", [False, True])
def test_resend_salmentions_returns_receipt_and_releases_only_its_claim_on_history_error(
    sender, source_url, claim_replaced
):
    target = "https://first.example/post"
    next_target = "https://next.example/post"
    row = WebmentionOutboundTarget.objects.create(source_url=source_url, target_url=target)
    next_row = WebmentionOutboundTarget.objects.create(source_url=source_url, target_url=next_target)
    new_claim = uuid4()
    new_expiry = timezone.now() + timedelta(minutes=5)
    record = outbound_history._record_attempt

    def record_history(**kwargs):
        if kwargs["target_url"] == target:
            row.refresh_from_db()
            assert row.resend_claim is not None and row.resend_claim == kwargs["claim"]
            raise OperationalError("Synthetic private database details")
        return record(**kwargs)

    release_claim = outbound_history._clear_claim

    def release_after_replacement(claimed_row, claim):
        # A competing worker replaces the claim after the failed history write.
        if claim_replaced:
            WebmentionOutboundTarget.objects.filter(pk=row.pk).update(
                resend_claim=new_claim, resend_claim_expires_at=new_expiry
            )
        release_claim(claimed_row, claim)

    with (
        patch.object(sender, "discover_endpoint", side_effect=lambda url, **kwargs: url + "/wm"),
        patch.object(
            sender, "send_webmention", side_effect=lambda *args, **kwargs: {"success": True, "status_code": 202}
        ) as send,
        patch.object(outbound_history, "_record_attempt", side_effect=record_history),
        patch.object(outbound_history, "_clear_claim", side_effect=release_after_replacement) as release,
    ):
        first, second = sender.resend_salmentions(source_url, "")

    assert first == {
        "target": target,
        "endpoint": target + "/wm",
        "provenance": "history",
        "success": True,
        "status_code": 202,
        "history_error": "Outbound history update failed",
    }
    assert second["target"] == next_target and second["success"] is True and "history_error" not in second
    assert [call.args[1] for call in send.call_args_list] == [target, next_target]
    release.assert_called_once_with(row, row.resend_claim)
    row.refresh_from_db()
    assert row.last_attempted_at is None
    assert (row.resend_claim, row.resend_claim_expires_at) == (
        (new_claim, new_expiry) if claim_replaced else (None, None)
    )
    next_row.refresh_from_db()
    assert next_row.last_status_code == 202 and next_row.resend_claim is None


def test_send_webmentions_repeated_send_updates_existing_history_row(sender, source_url, target_url):
    """Test repeated ordinary sends update one row while preserving first_sent_at."""
    html_content = '<a href="https://target.com/post">Target</a>'
    first_sent_at = timezone.now()
    second_sent_at = first_sent_at + timedelta(minutes=5)

    with patch.object(sender, "discover_endpoint", return_value="https://target.com/webmention"):
        with patch.object(sender, "send_webmention", return_value={"success": True, "status_code": 202}):
            with patch("indieweb.senders.timezone.now", return_value=first_sent_at):
                sender.send_webmentions(source_url, html_content)
            with patch("indieweb.senders.timezone.now", return_value=second_sent_at):
                sender.send_webmentions(source_url, html_content)

    assert WebmentionOutboundTarget.objects.count() == 1
    target = WebmentionOutboundTarget.objects.get(source_url=source_url, target_url="https://target.com/post")
    assert target.first_sent_at == first_sent_at
    assert target.last_sent_at == second_sent_at
    assert target.last_seen_in_source_at == second_sent_at


def test_send_webmentions_records_failed_delivery_history(sender, source_url, target_url):
    """Test ordinary failed deliveries record latest failure status and error."""
    html_content = '<a href="https://target.com/post">Target</a>'

    with patch.object(sender, "discover_endpoint", return_value="https://target.com/webmention"):
        with patch.object(
            sender,
            "send_webmention",
            return_value={"success": False, "status_code": 500, "error": "HTTP 500"},
        ):
            sender.send_webmentions(source_url, html_content)

    target = WebmentionOutboundTarget.objects.get(source_url=source_url, target_url="https://target.com/post")
    assert target.last_success is False
    assert target.last_status_code == 500
    assert target.last_error == "HTTP 500"
    assert target.consecutive_failures == 1


def test_send_webmentions_success_resets_consecutive_failures(sender, source_url, target_url):
    """Test a successful current send resets prior failure state."""
    WebmentionOutboundTarget.objects.create(
        source_url=source_url,
        target_url="https://target.com/post",
        consecutive_failures=3,
    )
    html_content = '<a href="https://target.com/post">Target</a>'

    with patch.object(sender, "discover_endpoint", return_value="https://target.com/webmention"):
        with patch.object(sender, "send_webmention", return_value={"success": True, "status_code": 202}):
            sender.send_webmentions(source_url, html_content)

    target = WebmentionOutboundTarget.objects.get(source_url=source_url, target_url="https://target.com/post")
    assert target.consecutive_failures == 0


def test_send_webmentions_records_latest_vouch_url(sender, source_url, target_url):
    """Test ordinary sends record the latest Vouch URL used for delivery."""
    html_content = '<a href="https://target.com/post">Target</a>'
    vouch = "https://trusted.example/vouch-for-example"

    with patch.object(sender, "discover_endpoint", return_value="https://target.com/webmention"):
        with patch.object(sender, "send_webmention", return_value={"success": True, "status_code": 202}):
            sender.send_webmentions(source_url, html_content, vouch_url=vouch)

    target = WebmentionOutboundTarget.objects.get(source_url=source_url, target_url="https://target.com/post")
    assert target.last_vouch_url == vouch


def test_send_webmentions_record_history_false_does_not_write_history(sender, source_url, target_url):
    """Test record_history=False keeps ordinary send delivery but avoids writes."""
    html_content = '<a href="https://target.com/post">Target</a>'

    with patch.object(sender, "discover_endpoint", return_value="https://target.com/webmention"):
        with patch.object(sender, "send_webmention", return_value={"success": True, "status_code": 202}):
            results = sender.send_webmentions(source_url, html_content, record_history=False)

    assert len(results) == 1
    assert WebmentionOutboundTarget.objects.count() == 0


def test_send_webmentions_skips_relative_and_same_domain_urls_without_history(sender, source_url, target_url):
    """Test skipped ordinary targets are neither sent nor recorded."""
    html_content = """
    <a href="/relative">Relative</a>
    <a href="https://example.com/other">Same domain</a>
    <a href="https://target.com/post">Target</a>
    """

    with patch.object(sender, "discover_endpoint", return_value="https://target.com/webmention") as discover:
        with patch.object(sender, "send_webmention", return_value={"success": True, "status_code": 202}):
            results = sender.send_webmentions(source_url, html_content)

    assert len(results) == 1
    discover.assert_called_once_with("https://target.com/post", deadline=ANY, raise_on_outage=True)
    assert list(WebmentionOutboundTarget.objects.values_list("target_url", flat=True)) == ["https://target.com/post"]


def test_send_webmentions_no_endpoint_preserves_no_result_and_no_history(sender, source_url, target_url):
    """Test ordinary sends without endpoint discovery do not create results or history."""
    html_content = '<a href="https://target.com/post">Target</a>'

    with patch.object(sender, "discover_endpoint", return_value=None):
        with patch.object(sender, "send_webmention") as send:
            results = sender.send_webmentions(source_url, html_content)

    assert results == []
    send.assert_not_called()
    assert WebmentionOutboundTarget.objects.count() == 0


def test_send_webmentions_history_uses_exact_url_strings(sender, source_url, target_url):
    """Test ordinary history keys are not canonicalized."""
    target_urls = [
        "https://target.com/post?a=1&b=2",
        "https://target.com/post?b=2&a=1",
        "https://target.com/post#fragment",
        "https://TARGET.com/post",
        "https://target.com/post/",
    ]
    html_content = "".join(f'<a href="{target_url}">Target</a>' for target_url in target_urls)

    with patch.object(sender, "discover_endpoint", return_value="https://target.com/webmention"):
        with patch.object(sender, "send_webmention", return_value={"success": True, "status_code": 202}):
            sender.send_webmentions(source_url, html_content)

    assert set(WebmentionOutboundTarget.objects.values_list("target_url", flat=True)) == set(target_urls)


def test_resend_salmentions_sends_current_history_and_both_for_exact_source(sender, source_url, target_url):
    """Test resend_salmentions sends the exact-source union and labels provenance."""
    html_content = """
    <a href="https://current.example/post">Current</a>
    <a href="https://both.example/post">Both</a>
    """
    WebmentionOutboundTarget.objects.create(
        source_url=source_url,
        target_url="https://history.example/post",
        endpoint_url="https://history.example/old-webmention",
    )
    WebmentionOutboundTarget.objects.create(source_url=source_url, target_url="https://both.example/post")
    WebmentionOutboundTarget.objects.create(
        source_url="https://example.com/other-post",
        target_url="https://other-history.example/post",
    )

    def discover(target_url, **kwargs):
        return f"{target_url}/webmention"

    with patch.object(sender, "discover_endpoint", side_effect=discover) as discover_mock:
        with patch.object(
            sender,
            "send_webmention",
            side_effect=lambda *args, **kwargs: {"success": True, "status_code": 202},
        ) as send:
            results = sender.resend_salmentions(source_url, html_content)

    provenance = {result["target"]: result["provenance"] for result in results}
    assert provenance == {
        "https://both.example/post": "both",
        "https://current.example/post": "current",
        "https://history.example/post": "history",
    }
    assert {call.args[0] for call in discover_mock.call_args_list} == set(provenance)
    assert {call.args[1] for call in send.call_args_list} == set(provenance)
    assert "https://other-history.example/post" not in provenance


def test_resend_salmentions_rediscovers_historical_endpoint(sender, source_url, target_url):
    """Test resend delivery uses a freshly discovered endpoint, not stored diagnostics."""
    WebmentionOutboundTarget.objects.create(
        source_url=source_url,
        target_url="https://history.example/post",
        endpoint_url="https://history.example/old-webmention",
    )

    with patch.object(sender, "discover_endpoint", return_value="https://history.example/new-webmention"):
        with patch.object(
            sender,
            "send_webmention",
            return_value={"success": True, "status_code": 202},
        ) as send:
            sender.resend_salmentions(source_url, "<p>No current links</p>")

    send.assert_called_once_with(
        source_url,
        "https://history.example/post",
        "https://history.example/new-webmention",
        vouch=None,
        deadline=ANY,
    )
    target = WebmentionOutboundTarget.objects.get(source_url=source_url, target_url="https://history.example/post")
    assert target.endpoint_url == "https://history.example/new-webmention"


def test_resend_salmentions_refreshes_history_for_current_and_historical_targets(sender, source_url, target_url):
    """Test resend refreshes history rows for both current-only and historical-only targets."""
    html_content = '<a href="https://current.example/post">Current</a>'
    old_seen_at = timezone.now() - timedelta(days=1)
    resent_at = timezone.now()
    WebmentionOutboundTarget.objects.create(
        source_url=source_url,
        target_url="https://history.example/post",
        last_seen_in_source_at=old_seen_at,
    )

    with patch("indieweb.senders.timezone.now", return_value=resent_at):
        with patch.object(sender, "discover_endpoint", return_value="https://endpoint.example/webmention"):
            with patch.object(
                sender,
                "send_webmention",
                side_effect=lambda *args, **kwargs: {"success": True, "status_code": 202},
            ):
                sender.resend_salmentions(source_url, html_content)

    current = WebmentionOutboundTarget.objects.get(
        source_url=source_url,
        target_url="https://current.example/post",
    )
    historical = WebmentionOutboundTarget.objects.get(
        source_url=source_url,
        target_url="https://history.example/post",
    )
    assert current.first_sent_at == resent_at
    assert current.last_seen_in_source_at == resent_at
    assert historical.last_sent_at == resent_at
    assert historical.last_seen_in_source_at == old_seen_at


def test_resend_salmentions_passes_vouch_to_each_delivery(sender, source_url, target_url):
    """Test resend passes Vouch through to all deliveries."""
    html_content = '<a href="https://current.example/post">Current</a>'
    WebmentionOutboundTarget.objects.create(source_url=source_url, target_url="https://history.example/post")
    vouch = "https://trusted.example/vouch-for-example"

    with patch.object(sender, "discover_endpoint", return_value="https://endpoint.example/webmention"):
        with patch.object(
            sender,
            "send_webmention",
            side_effect=lambda *args, **kwargs: {"success": True, "status_code": 202},
        ) as send:
            sender.resend_salmentions(source_url, html_content, vouch_url=vouch)

    assert send.call_count == 2
    for call in send.call_args_list:
        assert call.kwargs["vouch"] == vouch
    assert set(WebmentionOutboundTarget.objects.values_list("last_vouch_url", flat=True)) == {vouch}


def test_resend_salmentions_returns_no_endpoint_result_and_history(sender, source_url, target_url):
    """Test resend reports and records union targets whose endpoints cannot be discovered."""
    discovered_at = timezone.now() - timedelta(days=2, hours=1)
    sent_at = timezone.now() - timedelta(days=2)
    WebmentionOutboundTarget.objects.create(
        source_url=source_url,
        target_url="https://history.example/post",
        endpoint_url="https://history.example/old-webmention",
        endpoint_discovered_at=discovered_at,
        first_sent_at=sent_at,
        last_sent_at=sent_at,
    )

    with patch.object(sender, "discover_endpoint", return_value=None):
        with patch.object(sender, "send_webmention") as send:
            results = sender.resend_salmentions(source_url, "<p>No current links</p>")

    assert results == [
        {
            "success": False,
            "status_code": None,
            "error": "No endpoint found",
            "target": "https://history.example/post",
            "endpoint": None,
            "provenance": "history",
        }
    ]
    send.assert_not_called()
    target = WebmentionOutboundTarget.objects.get(source_url=source_url, target_url="https://history.example/post")
    assert target.last_success is False
    assert target.last_status_code is None
    assert target.last_error == "No endpoint found"
    assert target.consecutive_failures == 1
    assert target.endpoint_url == "https://history.example/old-webmention"
    assert target.endpoint_discovered_at == discovered_at
    assert target.first_sent_at == sent_at
    assert target.last_sent_at == sent_at


def test_resend_salmentions_current_no_endpoint_records_unsent_history(sender, source_url, target_url):
    """Test no-endpoint current resend history is not marked as sent."""
    html_content = '<a href="https://current.example/post">Current</a>'
    discovered_at = timezone.now()

    with patch("indieweb.senders.timezone.now", return_value=discovered_at):
        with patch.object(sender, "discover_endpoint", return_value=None):
            with patch.object(sender, "send_webmention") as send:
                results = sender.resend_salmentions(source_url, html_content)

    assert results == [
        {
            "success": False,
            "status_code": None,
            "error": "No endpoint found",
            "target": "https://current.example/post",
            "endpoint": None,
            "provenance": "current",
        }
    ]
    send.assert_not_called()
    target = WebmentionOutboundTarget.objects.get(source_url=source_url, target_url="https://current.example/post")
    assert target.endpoint_url == ""
    assert target.endpoint_discovered_at is None
    assert target.first_sent_at is None
    assert target.last_sent_at is None
    assert target.last_success is False
    assert target.last_status_code is None
    assert target.last_error == "No endpoint found"
    assert target.consecutive_failures == 1
    assert target.last_seen_in_source_at == discovered_at


@override_settings(INDIEWEB_SALMENTION_RESEND_COOLDOWN_SECONDS=3600)
def test_resend_salmentions_skips_historical_target_inside_cooldown(sender, source_url, target_url):
    """Historical-only targets inside the resend cooldown are skipped without mutation."""
    attempted_at = timezone.now() - timedelta(minutes=30)
    target = WebmentionOutboundTarget.objects.create(
        source_url=source_url,
        target_url="https://history.example/post",
        last_attempted_at=attempted_at,
        consecutive_failures=1,
        last_error="HTTP 500",
    )

    with patch.object(sender, "discover_endpoint") as discover:
        with patch.object(sender, "send_webmention") as send:
            results = sender.resend_salmentions(source_url, "<p>No current links</p>")

    assert results == [
        {
            "success": False,
            "status_code": None,
            "error": "Historical target skipped during resend cooldown",
            "target": "https://history.example/post",
            "endpoint": None,
            "provenance": "history",
            "skipped": True,
            "skip_reason": "cooldown",
        }
    ]
    discover.assert_not_called()
    send.assert_not_called()
    target.refresh_from_db()
    assert target.last_attempted_at == attempted_at
    assert target.consecutive_failures == 1


@override_settings(
    INDIEWEB_SALMENTION_RESEND_COOLDOWN_SECONDS=60,
    INDIEWEB_SALMENTION_SUCCESS_CUTOFF_SECONDS=3600,
)
def test_resend_salmentions_skips_old_successful_historical_target(sender, source_url, target_url):
    """Old successful historical-only targets stop being re-pinged."""
    old_seen_at = timezone.now() - timedelta(hours=2)
    WebmentionOutboundTarget.objects.create(
        source_url=source_url,
        target_url="https://history.example/post",
        first_sent_at=old_seen_at,
        last_sent_at=old_seen_at,
        last_attempted_at=old_seen_at,
        last_seen_in_source_at=old_seen_at,
        last_success=True,
    )

    with patch.object(sender, "discover_endpoint") as discover:
        results = sender.resend_salmentions(source_url, "<p>No current links</p>")

    assert results[0]["skipped"] is True
    assert results[0]["skip_reason"] == "success_cutoff"
    discover.assert_not_called()
    assert WebmentionOutboundTarget.objects.count() == 1


@override_settings(
    INDIEWEB_SALMENTION_RESEND_COOLDOWN_SECONDS=60,
    INDIEWEB_SALMENTION_SUCCESS_CUTOFF_SECONDS=3600,
)
def test_resend_salmentions_attempts_recent_successful_historical_target(sender, source_url, target_url):
    """Successful historical-only targets remain eligible before the success cutoff."""
    seen_at = timezone.now() - timedelta(minutes=30)
    attempted_at = timezone.now() - timedelta(minutes=2)
    WebmentionOutboundTarget.objects.create(
        source_url=source_url,
        target_url="https://history.example/post",
        first_sent_at=seen_at,
        last_sent_at=attempted_at,
        last_attempted_at=attempted_at,
        last_seen_in_source_at=seen_at,
        last_success=True,
    )

    with patch.object(sender, "discover_endpoint", return_value="https://history.example/webmention") as discover:
        with patch.object(sender, "send_webmention", return_value={"success": True, "status_code": 202}) as send:
            results = sender.resend_salmentions(source_url, "<p>No current links</p>")

    assert results[0]["success"] is True
    discover.assert_called_once_with("https://history.example/post", deadline=ANY, raise_on_outage=True)
    send.assert_called_once()


@override_settings(INDIEWEB_SALMENTION_MAX_CONSECUTIVE_FAILURES=2)
def test_resend_salmentions_drops_historical_target_after_failure_limit(sender, source_url, target_url):
    """A historical-only failure that reaches the limit is recorded then deleted."""
    WebmentionOutboundTarget.objects.create(
        source_url=source_url,
        target_url="https://history.example/post",
        consecutive_failures=1,
    )

    with patch.object(sender, "discover_endpoint", return_value=None):
        results = sender.resend_salmentions(source_url, "<p>No current links</p>")

    assert results[0]["dropped"] is True
    assert results[0]["skipped"] is True
    assert results[0]["skip_reason"] == "failure_drop"
    assert "dropped" in results[0]["error"]
    assert not WebmentionOutboundTarget.objects.filter(source_url=source_url).exists()


@override_settings(INDIEWEB_SALMENTION_MAX_CONSECUTIVE_FAILURES=2)
def test_resend_salmentions_drops_previously_exhausted_historical_target(sender, source_url, target_url):
    """Historical-only targets already at the failure limit are deleted without rediscovery."""
    WebmentionOutboundTarget.objects.create(
        source_url=source_url,
        target_url="https://history.example/post",
        consecutive_failures=2,
    )

    with patch.object(sender, "discover_endpoint") as discover:
        results = sender.resend_salmentions(source_url, "<p>No current links</p>")

    assert results[0]["skipped"] is True
    assert results[0]["dropped"] is True
    assert results[0]["skip_reason"] == "failure_drop"
    discover.assert_not_called()
    assert not WebmentionOutboundTarget.objects.filter(source_url=source_url).exists()


@override_settings(
    INDIEWEB_SALMENTION_MAX_CONSECUTIVE_FAILURES=2,
    INDIEWEB_SALMENTION_RESEND_COOLDOWN_SECONDS=86400,
    INDIEWEB_SALMENTION_SUCCESS_CUTOFF_SECONDS=3600,
)
def test_resend_salmentions_current_target_bypasses_historical_policy(sender, source_url, target_url):
    """Current targets are still attempted even when historical-only policy would skip them."""
    old_time = timezone.now() - timedelta(days=3)
    html_content = '<a href="https://history.example/post">Current again</a>'
    WebmentionOutboundTarget.objects.create(
        source_url=source_url,
        target_url="https://history.example/post",
        first_sent_at=old_time,
        last_sent_at=old_time,
        last_attempted_at=timezone.now(),
        last_seen_in_source_at=old_time,
        last_success=True,
        consecutive_failures=2,
    )

    with patch.object(sender, "discover_endpoint", return_value="https://history.example/webmention"):
        with patch.object(sender, "send_webmention", return_value={"success": True, "status_code": 202}) as send:
            results = sender.resend_salmentions(source_url, html_content)

    assert results[0]["provenance"] == "both"
    assert results[0]["success"] is True
    send.assert_called_once()
    assert WebmentionOutboundTarget.objects.get(source_url=source_url).consecutive_failures == 0


@override_settings(INDIEWEB_SALMENTION_MAX_CONSECUTIVE_FAILURES=2)
def test_salmention_preview_does_not_mutate_policy_state(sender, source_url, target_url):
    """Dry-run preview reports policy drops without deleting or updating history."""
    target = WebmentionOutboundTarget.objects.create(
        source_url=source_url,
        target_url="https://history.example/post",
        consecutive_failures=2,
    )

    with patch.object(sender, "discover_endpoint") as discover:
        results = sender.preview_salmention_resend_targets(source_url, "<p>No current links</p>")

    assert results[0]["dry_run"] is True
    assert results[0]["dropped"] is True
    discover.assert_not_called()
    target.refresh_from_db()
    assert target.consecutive_failures == 2


def test_resend_salmentions_returns_empty_when_content_fetch_fails(sender, source_url, target_url):
    """Test resend mirrors ordinary fetch failure behavior."""
    with patch.object(sender, "fetch_content", return_value=None):
        results = sender.resend_salmentions(source_url)

    assert results == []


# ----------------------------------------------------------------------------
# Endpoint discovery must require an exact ``webmention`` rel token, not a
# substring match. The previous regex ``\bwebmention\b`` matched values like
# ``not-webmention`` and ``webmention-foo`` because ``-`` is a non-word
# character at a regex word boundary.
# ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "link_value",
    [
        '<https://target.com/wm>; rel="not-webmention"',
        '<https://target.com/wm>; rel="webmention-foo"',
        '<https://target.com/wm>; rel="foo-webmention-bar"',
    ],
)
def test_parse_link_header_rejects_substring_rel_values(sender, link_value):
    """Substring matches for ``webmention`` in a rel value must not advertise an endpoint."""
    assert sender._parse_link_header(link_value) is None


@pytest.mark.parametrize(
    "link_value, expected",
    [
        ('<https://target.com/wm>; rel="webmention"', "https://target.com/wm"),
        ('<https://target.com/wm>; rel="webmention next"', "https://target.com/wm"),
        ('<https://target.com/wm>; rel="next webmention"', "https://target.com/wm"),
        ('<https://target.com/wm>; rel="WEBMENTION"', "https://target.com/wm"),
        # ``rel`` may appear after other parameters (RFC 8288 makes no
        # ordering requirement). The previous regex only matched ``rel``
        # immediately after ``<url>;`` and silently dropped these.
        ('<https://target.com/wm>; type="text/html"; rel="webmention"', "https://target.com/wm"),
        ('<https://target.com/wm>; hreflang="en"; rel="webmention"; title="WM"', "https://target.com/wm"),
    ],
)
def test_parse_link_header_accepts_exact_webmention_token(sender, link_value, expected):
    assert sender._parse_link_header(link_value) == expected


# ----------------------------------------------------------------------------
# RFC 8288 link-values are tokenized: commas and semicolons inside ``<...>`` or
# inside a quoted parameter value do not end the link-value or the parameter.
# ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "link_value, expected",
    [
        # The exact reproduction: a quoted comma before ``rel``.
        ('<https://example.test/mention>; title="hello, world"; rel="webmention"', "https://example.test/mention"),
        ('<https://example.test/wm>; title="a; b, c"; rel="webmention"', "https://example.test/wm"),
        # Escaped quotes do not end the quoted string.
        (r'<https://example.test/wm>; title="say \"hi, there\""; rel="webmention"', "https://example.test/wm"),
        (r'<https://example.test/wm>; title="trailing backslash \\"; rel="webmention"', "https://example.test/wm"),
        # A comma inside the URL belongs to the URL.
        ('<https://example.test/wm?a=1,2>; rel="webmention"', "https://example.test/wm?a=1,2"),
        ('<https://example.test/wm;v=1,2>; rel="webmention"', "https://example.test/wm;v=1,2"),
        # Multiple link-values: the endpoint comes from the right one.
        (
            '<https://example.test/other>; rel="next"; title="x, y", <https://example.test/wm>; rel="webmention"',
            "https://example.test/wm",
        ),
        (
            '<https://example.test/wm>; rel="webmention", <https://example.test/other>; rel="next"',
            "https://example.test/wm",
        ),
        ('<https://example.test/a>;rel="next",<https://example.test/wm>;rel="webmention"', "https://example.test/wm"),
        # rel ordering, case, bare-token form and relative targets.
        ('<https://example.test/wm>; title="t, u"; REL="Webmention"; type="text/html"', "https://example.test/wm"),
        ("<https://example.test/wm>; rel=webmention", "https://example.test/wm"),
        ("</wm>; rel=webmention", "/wm"),
        ('  <https://example.test/wm> ; rel = "webmention"  ', "https://example.test/wm"),
    ],
)
def test_parse_link_header_handles_quoted_and_bracketed_separators(sender, link_value, expected):
    assert sender._parse_link_header(link_value) == expected


@pytest.mark.parametrize(
    "link_value",
    [
        # A quoted value that merely looks like another link-value or a rel parameter.
        '<https://example.test/other>; title="x, <https://evil.test/wm>; rel=\\"webmention\\""',
        '<https://example.test/other>; title="a; rel=webmention"',
        '<https://example.test/other>; title="rel=\\"webmention\\""; rel="next"',
        # The rel of one link-value must not pair with another link-value's target.
        '<https://example.test/other>; rel="next"; title="x, y", <https://example.test/wm>; rel="not-webmention"',
        # Only the first rel parameter of a link-value counts (RFC 8288 section 3.3).
        '<https://example.test/other>; rel="next"; rel="webmention"',
        "<https://example.test/other>; rel=not-webmention",
        # Malformed link-values advertise nothing.
        'https://example.test/wm; rel="webmention"',
        '<https://example.test/wm; rel="webmention"',
        '<>; rel="webmention"',
        '<https://example.test/wm>; rel="webmention',
        "",
        ",,",
    ],
)
def test_parse_link_header_ignores_misleading_or_malformed_values(sender, link_value):
    assert sender._parse_link_header(link_value) is None


def test_discover_endpoint_uses_link_header_with_quoted_comma(sender):
    """GET confirms the quoted Link endpoint against the final URL."""
    response = Mock()
    response.headers = {"Link": '</webmention>; title="hello, world"; rel="webmention"'}
    discovered = Mock(response=response, final_url="https://93.184.216.34/post")

    with (
        patch("indieweb.senders.request_with_webmention_redirects", return_value=discovered),
        patch("indieweb.senders.stream_with_safe_redirects", return_value=discovered) as mock_get,
    ):
        endpoint = sender.discover_endpoint("https://93.184.216.34/post")

    assert endpoint == "https://93.184.216.34/webmention"
    mock_get.assert_called_once()


@pytest.mark.parametrize(
    "html",
    [
        '<link rel="not-webmention" href="https://target.com/wm">',
        '<link rel="webmention-foo" href="https://target.com/wm">',
        '<a rel="foo-webmention-bar" href="https://target.com/wm">x</a>',
    ],
)
def test_parse_html_for_endpoint_rejects_substring_rel_values(sender, html):
    """An HTML rel attribute that merely contains ``webmention`` as a substring must
    not be treated as a webmention endpoint declaration."""
    assert sender._parse_html_for_endpoint(html, "https://target.com/their-post") is None


def test_parse_html_for_endpoint_accepts_exact_token_in_rel_list(sender):
    html = '<link rel="next webmention" href="https://target.com/wm">'
    assert sender._parse_html_for_endpoint(html, "https://target.com/their-post") == "https://target.com/wm"


@pytest.mark.parametrize("head_status", [400, 403, 404, 405, 500, 501])
def test_discover_endpoint_falls_back_to_get_when_head_fails(sender, target_url, head_status):
    """A target that rejects HEAD still gets a GET discovery attempt."""
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        if request.method == "HEAD":
            # A Link header on an error response is not trusted.
            return httpx.Response(head_status, headers={"Link": '<https://target.com/head-wm>; rel="webmention"'})
        return httpx.Response(200, text='<html><head><link rel="webmention" href="/wm"></head></html>')

    endpoint = sender.discover_endpoint(target_url, client=_make_test_client(handler))

    assert endpoint == "https://target.com/wm"
    assert [request.method for request in captured] == ["HEAD", "GET"]


def test_discover_endpoint_reads_get_link_header_after_head_failure(sender, target_url):
    """The GET response's Link header takes precedence over HTML when HEAD failed."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "HEAD":
            return httpx.Response(405)
        return httpx.Response(
            200,
            headers={"Link": '</header-wm>; rel="webmention"'},
            text='<html><head><link rel="webmention" href="/html-wm"></head></html>',
        )

    endpoint = sender.discover_endpoint(target_url, client=_make_test_client(handler))

    assert endpoint == "https://target.com/header-wm"


def test_discover_endpoint_get_error_after_head_failure_returns_none(sender, target_url):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "HEAD":
            return httpx.Response(405)
        return httpx.Response(404, text='<link rel="webmention" href="/wm">')

    assert sender.discover_endpoint(target_url, client=_make_test_client(handler)) is None


@override_settings(INDIEWEB_WEBMENTION_HEAD_MAX_BYTES=16)
def test_discover_endpoint_does_not_fall_back_to_get_when_head_response_too_large(sender, target_url):
    """Response-size failures on HEAD stay fail-closed instead of retrying with GET."""
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, content=b"x" * 1024)

    assert sender.discover_endpoint(target_url, client=_make_test_client(handler)) is None
    assert [request.method for request in captured] == ["HEAD"]


def test_discover_endpoint_does_not_fall_back_to_get_when_head_redirects_to_unsafe_url(sender, target_url):
    """An unsafe HEAD redirect stays fail-closed instead of retrying with GET."""
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(302, headers={"Location": "http://127.0.0.1/internal"})

    assert sender.discover_endpoint(target_url, client=_make_test_client(handler)) is None
    assert [request.method for request in captured] == ["HEAD"]


@pytest.mark.parametrize(
    ("html", "expected"),
    [
        # An <a> that appears before a <link> wins: document order, not element type.
        (
            '<body><a rel="webmention" href="/a-wm">x</a></body><link rel="webmention" href="/link-wm">',
            "https://target.com/a-wm",
        ),
        (
            '<head><link rel="webmention" href="/link-wm"></head><body><a rel="webmention" href="/a-wm">x</a></body>',
            "https://target.com/link-wm",
        ),
        # An empty href is a relative reference to the page itself.
        ('<link rel="webmention" href="">', "https://target.com/their-post?x=1"),
        (
            '<a rel="webmention" href="">x</a><link rel="webmention" href="/later">',
            "https://target.com/their-post?x=1",
        ),
        # Elements without an href attribute are skipped.
        ('<link rel="webmention"><a rel="webmention" href="/a-wm">x</a>', "https://target.com/a-wm"),
    ],
)
def test_parse_html_for_endpoint_uses_document_order_and_empty_href(sender, html, expected):
    assert sender._parse_html_for_endpoint(html, "https://target.com/their-post?x=1") == expected


class _SenderClock:
    """A monotonic clock that only advances when a fake transport says so."""

    def __init__(self, monkeypatch):
        from indieweb import http_client

        self.now = 0.0
        monkeypatch.setattr(http_client.time, "monotonic", lambda: self.now)


def test_discover_endpoint_falls_back_before_creating_owned_client(sender, target_url, settings, caplog, monkeypatch):
    settings.INDIEWEB_WEBMENTION_SEND_TOTAL_TIMEOUT_SECONDS = 10**400
    _SenderClock(monkeypatch)
    owned = _make_test_client(lambda request: httpx.Response(200, headers={"Link": '</webmention>; rel="webmention"'}))
    warning = "Invalid INDIEWEB_WEBMENTION_SEND_TOTAL_TIMEOUT_SECONDS"
    observed = []

    def create_client(**kwargs):
        observed.append(warning in caplog.text)
        return owned

    monkeypatch.setattr("indieweb.senders.httpx.Client", create_client)
    monkeypatch.setattr("indieweb.senders.default_address_resolver", lambda host, port: ["93.184.216.34"])
    with patch.object(
        senders, "request_with_webmention_redirects", wraps=senders.request_with_webmention_redirects
    ) as head:
        assert sender.discover_endpoint(target_url) == "https://target.com/webmention"
    assert head.call_args.kwargs["total_timeout"] == 30.0
    assert observed == [True]
    assert owned.is_closed


def test_discover_endpoint_expired_deadline_does_not_create_client(sender, target_url, monkeypatch):
    clock = _SenderClock(monkeypatch)
    with (
        patch("indieweb.senders.httpx.Client") as create_client,
        patch("indieweb.senders.default_address_resolver") as resolver,
    ):
        assert sender.discover_endpoint(target_url, deadline=clock.now) is None
    create_client.assert_not_called()
    resolver.assert_not_called()


@pytest.mark.parametrize("status", [200, 503])
@pytest.mark.parametrize("broken_logger", [False, True])
def test_discover_endpoint_preserves_result_when_owned_close_fails(
    sender, target_url, monkeypatch, status, broken_logger
):
    owned = _make_test_client(
        lambda request: httpx.Response(status, headers={"Link": '</webmention>; rel="webmention"'})
    )
    monkeypatch.setattr(senders.httpx, "Client", lambda **kwargs: owned)
    monkeypatch.setattr(senders, "default_address_resolver", lambda host, port: ["93.184.216.34"])
    warning_error = RuntimeError("Log sink unavailable") if broken_logger else None

    with (
        patch.object(owned, "close", side_effect=OSError("Sensitive cleanup details")) as close,
        patch.object(senders.logger, "warning", side_effect=warning_error) as warning,
    ):
        expected = "https://target.com/webmention" if status == 200 else None
        assert sender.discover_endpoint(target_url) == expected
    close.assert_called_once_with()
    assert warning.call_args.args == ("Failed to close Webmention discovery client",)
    assert warning.call_count == (1 if status == 200 else 2)
    owned.close()


def test_send_webmentions_continues_when_discovery_close_fails(sender, source_url, monkeypatch):
    first_target = "https://first.example/post"
    next_target = "https://second.example/post"
    html = f'<a href="{first_target}">First</a><a href="{next_target}">Second</a>'

    with (
        _make_test_client(lambda request: httpx.Response(503)) as failed_client,
        _make_test_client(
            lambda request: httpx.Response(200, headers={"Link": '</webmention>; rel="webmention"'})
        ) as next_client,
    ):
        clients = iter([failed_client, next_client])
        monkeypatch.setattr(senders.httpx, "Client", lambda **kwargs: next(clients))
        monkeypatch.setattr(senders, "default_address_resolver", lambda host, port: ["93.184.216.34"])
        with (
            patch.object(failed_client, "close", side_effect=OSError("Close failed")) as close,
            patch.object(sender, "send_webmention", return_value={"success": True, "status_code": 204}) as send,
        ):
            results = sender.send_webmentions(source_url, html, record_history=False)

    close.assert_called_once_with()
    send.assert_called_once_with(
        source_url, next_target, "https://second.example/webmention", vouch=None, deadline=ANY
    )
    assert [(result["target"], result["success"]) for result in results] == [
        (first_target, False),
        (next_target, True),
    ]
    assert results[1]["endpoint"] == "https://second.example/webmention"


@override_settings(INDIEWEB_WEBMENTION_SEND_TOTAL_TIMEOUT_SECONDS=25)
def test_send_webmention_total_timeout_cuts_off_slow_redirect_chain(sender, source_url, target_url, monkeypatch):
    """A redirect chain where every hop stays inside the per-operation timeouts still hits the total budget."""
    clock = _SenderClock(monkeypatch)
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        clock.now += 10
        return httpx.Response(307, headers={"Location": f"/hop-{len(captured)}"})

    result = sender.send_webmention(
        source_url, target_url, "https://target.com/webmention", client=_make_test_client(handler)
    )

    assert result["success"] is False
    assert result["status_code"] is None
    assert result["error"] == "HTTPTotalTimeoutExceeded"
    # Hops at t=10, 20 and 30: the third hop's headers arrive after the budget.
    assert len(captured) == 3
    assert clock.now == 30


@override_settings(INDIEWEB_WEBMENTION_SEND_TOTAL_TIMEOUT_SECONDS=25)
def test_discover_endpoint_total_timeout_covers_head_and_get(sender, target_url, monkeypatch):
    """HEAD and GET confirmation share one budget; a used-up budget skips the GET."""
    clock = _SenderClock(monkeypatch)
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        clock.now += 10
        if len(captured) < 3:
            return httpx.Response(302, headers={"Location": f"/hop-{len(captured)}"})
        return httpx.Response(200)

    # HEAD at t=10, 20, 30 ends with a 200 without a Link header, but the
    # budget is gone, so discovery fails without a GET.
    assert sender.discover_endpoint(target_url, client=_make_test_client(handler)) is None
    assert [request.method for request in captured] == ["HEAD", "HEAD", "HEAD"]


@override_settings(INDIEWEB_WEBMENTION_SEND_TOTAL_TIMEOUT_SECONDS=25)
def test_discover_endpoint_get_confirmation_gets_the_remaining_budget(sender, target_url, monkeypatch):
    clock = _SenderClock(monkeypatch)
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        clock.now += 10
        if request.method == "HEAD":
            return httpx.Response(405)
        return httpx.Response(200, headers={"Link": '</webmention>; rel="webmention"'})

    # HEAD ends at t=10, the GET's headers arrive at t=20: inside the budget.
    assert sender.discover_endpoint(target_url, client=_make_test_client(handler)) == "https://target.com/webmention"
    clock.now = 0.0
    captured.clear()

    def slow_get(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        clock.now += 20
        if request.method == "HEAD":
            return httpx.Response(405)
        return httpx.Response(200, headers={"Link": '</webmention>; rel="webmention"'})

    # HEAD ends at t=20, the GET's headers arrive at t=40: over the budget.
    assert sender.discover_endpoint(target_url, client=_make_test_client(slow_get)) is None
    assert [request.method for request in captured] == ["HEAD", "GET"]


@override_settings(INDIEWEB_WEBMENTION_SEND_TOTAL_TIMEOUT_SECONDS=25)
@pytest.mark.parametrize("advertisement", ["link-header", "html"])
@pytest.mark.parametrize("finished_at", [24, 25, 26])
def test_discover_endpoint_rechecks_budget_after_parsing(sender, target_url, monkeypatch, advertisement, finished_at):
    clock = _SenderClock(monkeypatch)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "HEAD":
            return httpx.Response(405)
        if advertisement == "link-header":
            return httpx.Response(200, headers={"Link": '</webmention>; rel="webmention"'})
        return httpx.Response(200, text='<link rel="webmention" href="/webmention">')

    parser = "_endpoint_from_link_header" if advertisement == "link-header" else "_parse_html_for_endpoint"
    parse_endpoint = getattr(sender, parser)

    def finish_parsing(*args, **kwargs):
        endpoint = parse_endpoint(*args, **kwargs)
        clock.now = finished_at
        return endpoint

    owned = _make_test_client(handler)
    monkeypatch.setattr(senders.httpx, "Client", lambda **kwargs: owned)
    monkeypatch.setattr(senders, "default_address_resolver", lambda host, port: ["93.184.216.34"])
    monkeypatch.setattr(sender, parser, finish_parsing)

    expected = "https://target.com/webmention" if finished_at < 25 else None
    assert sender.discover_endpoint(target_url) == expected
    assert clock.now == finished_at
    assert owned.is_closed


@override_settings(INDIEWEB_WEBMENTION_SEND_TOTAL_TIMEOUT_SECONDS=25)
def test_fetch_content_total_timeout_cuts_off_dripping_body(sender, source_url, monkeypatch):
    clock = _SenderClock(monkeypatch)

    class Drip(httpx.SyncByteStream):
        def __iter__(self):
            for _ in range(50):
                clock.now += 1
                yield b"x"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, stream=Drip())

    assert sender.fetch_content(source_url, client=_make_test_client(handler)) is None
    assert clock.now == 25


def test_sender_uses_layered_per_operation_timeouts(sender, source_url, target_url):
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(202)

    client = _make_test_client(handler)
    sender.discover_endpoint(target_url, client=client)
    sender.send_webmention(source_url, target_url, "https://target.com/webmention", client=client)

    head, get, post = captured
    assert head.method == "HEAD" and get.method == "GET" and post.method == "POST"
    layered_discovery = {"connect": 3.0, "read": 5.0, "write": 5.0, "pool": 2.0}
    assert head.extensions["timeout"] == layered_discovery
    assert get.extensions["timeout"] == layered_discovery
    assert post.extensions["timeout"] == {"connect": 3.0, "read": 15.0, "write": 5.0, "pool": 2.0}


@pytest.mark.parametrize("value", [0, -1, True, "5", float("inf"), float("nan"), None])
def test_invalid_send_total_timeout_setting_falls_back_to_the_default(settings, caplog, value):
    from indieweb.senders import _webmention_send_total_timeout

    settings.INDIEWEB_WEBMENTION_SEND_TOTAL_TIMEOUT_SECONDS = value
    assert _webmention_send_total_timeout() == 30.0
    assert "Invalid INDIEWEB_WEBMENTION_SEND_TOTAL_TIMEOUT_SECONDS" in caplog.text


@pytest.mark.parametrize("value,expected", [(3, 3.0), (0.5, 0.5)])
def test_send_total_timeout_setting_accepts_positive_numbers(settings, value, expected):
    from indieweb.senders import _webmention_send_total_timeout

    settings.INDIEWEB_WEBMENTION_SEND_TOTAL_TIMEOUT_SECONDS = value
    assert _webmention_send_total_timeout() == expected


def _cross_origin_redirect_handler(captured: list[httpx.Request], location: str):
    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        if len(captured) == 1:
            return httpx.Response(307, headers={"Location": location})
        return httpx.Response(202)

    return handler


@pytest.mark.parametrize("strict", [None, False])
def test_send_webmention_replays_post_cross_origin_by_default(settings, sender, source_url, target_url, strict):
    """Without strict redirects, a cross-origin redirect keeps the POST body (unchanged behaviour)."""
    if strict is not None:
        settings.INDIEWEB_WEBMENTION_STRICT_REDIRECTS = strict
    captured: list[httpx.Request] = []
    handler = _cross_origin_redirect_handler(captured, "https://other.example/webmention")

    result = sender.send_webmention(
        source_url, target_url, "https://target.com/webmention", client=_make_test_client(handler)
    )

    assert result["success"] is True
    assert _request_urls(captured) == ["https://target.com/webmention", "https://other.example/webmention"]
    assert captured[1].method == "POST"
    assert captured[1].content == captured[0].content


@override_settings(INDIEWEB_WEBMENTION_STRICT_REDIRECTS=True)
@pytest.mark.parametrize(
    "location",
    [
        "https://other.example/webmention",
        "http://target.com/webmention",
        "https://target.com:8443/webmention",
    ],
)
def test_strict_redirects_refuse_cross_origin_endpoint_redirect(sender, source_url, target_url, location):
    """With strict redirects, the POST body is never sent to another origin."""
    captured: list[httpx.Request] = []
    handler = _cross_origin_redirect_handler(captured, location)

    result = sender.send_webmention(
        source_url,
        target_url,
        "https://target.com/webmention",
        vouch="https://vouch.example/page",
        client=_make_test_client(handler),
    )

    assert result["success"] is False
    assert result["error"] == "WebmentionRedirectError"
    assert _request_urls(captured) == ["https://target.com/webmention"]


@override_settings(INDIEWEB_WEBMENTION_STRICT_REDIRECTS=True)
@pytest.mark.parametrize("location", ["/api/webmention", "https://TARGET.com:443/api/webmention"])
def test_strict_redirects_still_follow_same_origin_endpoint_redirect(sender, source_url, target_url, location):
    captured: list[httpx.Request] = []
    handler = _cross_origin_redirect_handler(captured, location)

    result = sender.send_webmention(
        source_url, target_url, "https://target.com/webmention", client=_make_test_client(handler)
    )

    assert result["success"] is True
    assert len(captured) == 2
    assert captured[1].url.path == "/api/webmention"
    assert captured[1].content == captured[0].content


@override_settings(INDIEWEB_WEBMENTION_STRICT_REDIRECTS="yes")
def test_strict_redirects_only_enabled_by_true(sender, source_url, target_url):
    captured: list[httpx.Request] = []
    handler = _cross_origin_redirect_handler(captured, "https://other.example/webmention")

    result = sender.send_webmention(
        source_url, target_url, "https://target.com/webmention", client=_make_test_client(handler)
    )

    assert result["success"] is True
    assert len(captured) == 2


def test_extract_external_target_urls_normalises_host_case_and_default_port(sender):
    html = """
    <a href="https://Example.COM:443/x">same, upper case and default port</a>
    <a href="https://example.com/y">same</a>
    <a href="http://EXAMPLE.com:80/z">same host, other scheme with default port</a>
    <a href="https://example.com:8443/other-port">other port</a>
    <a href="https://other.example/post">other host</a>
    """

    assert sender._extract_external_target_urls("https://example.com/x", html) == [
        "https://example.com:8443/other-port",
        "https://other.example/post",
    ]
    assert sender._extract_external_target_urls("https://EXAMPLE.com:443/post", html) == [
        "https://example.com:8443/other-port",
        "https://other.example/post",
    ]


def test_send_webmention_does_not_resolve_vouch_host(sender, source_url, target_url):
    """The Vouch URL is checked syntactically only; its host is never looked up by the sender."""
    resolved_hosts: list[str] = []

    def resolver(host, port):
        resolved_hosts.append(host)
        return ["93.184.216.34"]

    class _Delivered:
        response = httpx.Response(202)
        final_url = "https://target.com/webmention"

    with (
        patch("indieweb.senders.default_address_resolver", resolver),
        patch("indieweb.senders.request_with_webmention_redirects", return_value=_Delivered()) as deliver,
    ):
        result = sender.send_webmention(
            source_url, target_url, "https://target.com/webmention", vouch="https://vouch.example/page"
        )

    assert result["success"] is True
    assert resolved_hosts == ["target.com"]
    assert deliver.call_args.kwargs["resolver"] is resolver
    assert deliver.call_args.kwargs["data"]["vouch"] == "https://vouch.example/page"


@pytest.mark.parametrize(
    ("get_status", "get_headers", "get_html", "expected"),
    [
        (200, {"Link": '</head-wm>; rel="webmention"'}, "", "https://target.com/head-wm"),
        (200, {"Link": '</get-wm>; rel="webmention"'}, "", "https://target.com/get-wm"),
        (200, {}, '<link rel="webmention" href="/html-wm">', "https://target.com/html-wm"),
        (200, {}, "", None),
        (404, {"Link": '</head-wm>; rel="webmention"'}, "", None),
        (200, {"Link": '<http://127.0.0.1/wm>; rel="webmention"'}, "", None),
    ],
)
def test_head_endpoint_requires_get_confirmation(sender, target_url, get_status, get_headers, get_html, expected):
    """Only GET's safe, successful advertisement can select a delivery endpoint."""
    methods = []

    def handler(request):
        methods.append(request.method)
        if request.method == "HEAD":
            return httpx.Response(200, headers={"Link": '</head-wm>; rel="webmention"'})
        return httpx.Response(get_status, headers=get_headers, text=get_html)

    with _make_test_client(handler) as client:
        assert sender.discover_endpoint(target_url, client=client) == expected
    assert methods == ["HEAD", "GET"]


def test_unsafe_head_endpoint_stops_before_get(sender, target_url):
    """Preserve fail-closed HEAD validation even if GET would advertise safely."""
    methods = []

    def handler(request):
        methods.append(request.method)
        if request.method == "HEAD":
            return httpx.Response(200, headers={"Link": '<http://127.0.0.1/wm>; rel="webmention"'})
        return httpx.Response(200, headers={"Link": '</safe-wm>; rel="webmention"'})

    with _make_test_client(handler) as client:
        assert sender.discover_endpoint(target_url, client=client) is None
    assert methods == ["HEAD"]


@pytest.mark.parametrize("status_code", [203, 204, 206])
def test_send_webmention_accepts_every_success_status(sender, source_url, target_url, status_code):
    with _make_test_client(lambda request: httpx.Response(status_code)) as client:
        result = sender.send_webmention(source_url, target_url, "https://target.com/webmention", client=client)

    assert result == {"success": True, "status_code": status_code}


@pytest.mark.parametrize("error", [httpx.ReadTimeout, httpx.ConnectError, httpx.RemoteProtocolError])
def test_discover_endpoint_tries_get_after_a_head_connection_error(sender, target_url, error):
    def handler(request):
        if request.method == "HEAD":
            raise error("no answer", request=request)
        return httpx.Response(200, headers={"Link": '</wm>; rel="webmention"'})

    with _make_test_client(handler) as client:
        assert sender.discover_endpoint(target_url, client=client) == "https://target.com/wm"


def _outage(kind):
    def handler(request):
        if isinstance(kind, int):
            return httpx.Response(kind)
        raise kind("no answer", request=request)

    return handler


@pytest.mark.parametrize("resend", [False, True])
@pytest.mark.parametrize(
    ("kind", "reason"),
    [
        (503, "HTTP 503"),
        (429, "HTTP 429"),
        (httpx.ReadTimeout, "ReadTimeout"),
        (httpx.ConnectError, "ConnectError"),
    ],
)
def test_unreachable_target_is_reported_recorded_and_logged(
    sender, source_url, target_url, settings, monkeypatch, caplog, kind, reason, resend
):
    """A target that is down must not look like a page without a Webmention endpoint."""
    settings.INDIEWEB_LOG_REDACTION = "redact"
    monkeypatch.setattr(senders, "default_address_resolver", lambda host, port: ["93.184.216.34"])
    with _make_test_client(_outage(kind)) as client:
        monkeypatch.setattr(senders.httpx, "Client", lambda **kwargs: client)
        send = sender.resend_salmentions if resend else sender.send_webmentions
        results = send(source_url, [target_url])

    error = f"Endpoint discovery failed ({reason})"
    expected = {"target": target_url, "endpoint": None, "success": False, "status_code": None, "error": error}
    assert results == [{**expected, "provenance": "current"} if resend else expected]
    row = WebmentionOutboundTarget.objects.get(source_url=source_url, target_url=target_url)
    assert (row.last_success, row.last_error, row.consecutive_failures) == (False, error, 1)
    assert row.last_sent_at is None
    assert reason in caplog.text
    assert target_url not in caplog.text


def test_unresolvable_target_is_reported(sender, source_url, target_url, monkeypatch):
    def resolver(host, port):
        raise socket.gaierror("temporary failure")

    monkeypatch.setattr(senders, "default_address_resolver", resolver)

    results = sender.send_webmentions(source_url, [target_url])

    assert [result["error"] for result in results] == ["Endpoint discovery failed (DNS lookup failed)"]


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, text="<p>No endpoint</p>"),
        httpx.Response(404),
        httpx.Response(200, text="x" * (senders.DEFAULT_WEBMENTION_SENDER_FETCH_MAX_BYTES + 1)),
    ],
)
def test_reachable_target_without_a_usable_endpoint_is_still_omitted(
    sender, source_url, target_url, monkeypatch, response
):
    monkeypatch.setattr(senders, "default_address_resolver", lambda host, port: ["93.184.216.34"])

    def handler(request):
        if request.method == "HEAD":
            return httpx.Response(response.status_code)
        return httpx.Response(response.status_code, content=response.content)

    with _make_test_client(handler) as client:
        monkeypatch.setattr(senders.httpx, "Client", lambda **kwargs: client)
        assert sender.send_webmentions(source_url, [target_url]) == []
    assert not WebmentionOutboundTarget.objects.exists()


def test_oversized_target_page_leaves_a_log_line(sender, target_url, settings, caplog):
    settings.INDIEWEB_WEBMENTION_FETCH_MAX_BYTES = 10
    bodies = {"HEAD": "", "GET": "x" * 11}
    with _make_test_client(lambda request: httpx.Response(200, text=bodies[request.method])) as client:
        assert sender.discover_endpoint(target_url, client=client) is None
    assert "HTTPResponseTooLarge" in caplog.text
