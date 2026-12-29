#!/usr/bin/env python

"""
test_micropub_create
--------------------

Tests for Micropub content creation functionality.
"""

import json
from urllib.parse import urlparse

import pytest
from django.contrib.auth.models import User
from django.urls import reverse

from indieweb import models
from indieweb.handlers import InMemoryMicropubHandler


@pytest.fixture
def user(db):
    return User.objects.create_user(username="testuser", email="test@example.org", password="password")


@pytest.fixture
def token(user):
    return models.Token.objects.create(
        me="https://example.org", client_id="https://client.example.org", scope="post", owner=user
    )


@pytest.fixture
def micropub_url():
    return reverse("indieweb:micropub")


class TestMicropubCreate:
    """Test Micropub content creation."""

    @pytest.mark.django_db
    def test_create_simple_note(self, client, token, micropub_url):
        """Test creating a simple note with form-encoded data."""
        auth_header = f"Bearer {token.key}"
        data = {
            "h": "entry",
            "content": "Hello, IndieWeb!",
        }

        response = client.post(micropub_url, data=data, Authorization=auth_header)

        assert response.status_code == 201
        assert "Location" in response
        location = response["Location"]
        assert location.startswith("http")
        assert "/entries/" in location

    @pytest.mark.django_db
    def test_create_note_with_categories(self, client, token, micropub_url):
        """Test creating a note with categories."""
        auth_header = f"Bearer {token.key}"
        data = {
            "h": "entry",
            "content": "A categorized post",
            "category": "indieweb,micropub,test",
        }

        response = client.post(micropub_url, data=data, Authorization=auth_header)

        assert response.status_code == 201
        assert "Location" in response

    @pytest.mark.django_db
    def test_create_article(self, client, token, micropub_url):
        """Test creating an article with name and content."""
        auth_header = f"Bearer {token.key}"
        data = {
            "h": "entry",
            "name": "My First Article",
            "content": "This is the content of my article.",
            "category": "articles,indieweb",
        }

        response = client.post(micropub_url, data=data, Authorization=auth_header)

        assert response.status_code == 201
        assert "Location" in response

    @pytest.mark.django_db
    def test_create_with_json(self, client, token, micropub_url):
        """Test creating content with the microformats2 JSON format."""
        auth_header = f"Bearer {token.key}"
        data = {
            "type": ["h-entry"],
            "properties": {
                "content": ["Hello from JSON!"],
                "category": ["json", "test"],
            },
        }

        response = client.post(
            micropub_url, data=json.dumps(data), content_type="application/json", Authorization=auth_header
        )

        assert response.status_code == 201
        assert "Location" in response

    @pytest.mark.django_db
    def test_create_with_json_flat(self, client, token, micropub_url):
        """Test creating content with flat JSON format."""
        auth_header = f"Bearer {token.key}"
        data = {
            "content": "Flat JSON content",
            "name": "Flat JSON Post",
            "category": ["json", "flat"],
        }

        response = client.post(
            micropub_url, data=json.dumps(data), content_type="application/json", Authorization=auth_header
        )

        assert response.status_code == 201
        assert "Location" in response

    @pytest.mark.django_db
    def test_location_header_format(self, client, token, micropub_url):
        """Test that Location header returns absolute URL."""
        auth_header = f"Bearer {token.key}"
        data = {
            "h": "entry",
            "content": "Testing location header",
        }

        response = client.post(micropub_url, data=data, Authorization=auth_header)

        assert response.status_code == 201
        location = response["Location"]
        parsed = urlparse(location)
        assert parsed.scheme in ["http", "https"]
        assert parsed.netloc != ""
        assert parsed.path != ""

    @pytest.mark.django_db
    def test_create_with_location(self, client, token, micropub_url):
        """Test creating a post with location data."""
        auth_header = f"Bearer {token.key}"
        data = {
            "h": "entry",
            "content": "Posted from San Francisco!",
            "location": "geo:37.786971,-122.399677",
        }

        response = client.post(micropub_url, data=data, Authorization=auth_header)

        assert response.status_code == 201

    @pytest.mark.django_db
    def test_create_reply(self, client, token, micropub_url):
        """Test creating a reply post."""
        auth_header = f"Bearer {token.key}"
        data = {
            "h": "entry",
            "content": "Great post!",
            "in-reply-to": "https://example.com/some-post",
        }

        response = client.post(micropub_url, data=data, Authorization=auth_header)

        assert response.status_code == 201

    @pytest.mark.django_db
    def test_create_with_photo_url(self, client, token, micropub_url):
        """Test creating a post with photo URL."""
        auth_header = f"Bearer {token.key}"
        data = {
            "h": "entry",
            "content": "Check out this photo!",
            "photo": "https://example.com/photo.jpg",
        }

        response = client.post(micropub_url, data=data, Authorization=auth_header)

        assert response.status_code == 201

    @pytest.mark.django_db
    def test_handler_receives_photo_url_property(self, client, token, micropub_url, monkeypatch):
        """Test that URL-valued photo properties are still forwarded unchanged."""
        received_properties = None

        class TestHandler(InMemoryMicropubHandler):
            def create_entry(self, properties, user):
                nonlocal received_properties
                received_properties = properties
                return super().create_entry(properties, user)

        monkeypatch.setattr("indieweb.views.get_micropub_handler", lambda: TestHandler())
        auth_header = f"Bearer {token.key}"
        data = {
            "h": "entry",
            "content": "Check out this photo!",
            "photo": "https://example.com/photo.jpg",
        }

        response = client.post(micropub_url, data=data, Authorization=auth_header)

        assert response.status_code == 201
        assert received_properties is not None
        assert received_properties["photo"] == ["https://example.com/photo.jpg"]

    @pytest.mark.django_db
    def test_query_config(self, client, token, micropub_url):
        """Test querying Micropub configuration."""
        auth_header = f"Bearer {token.key}"

        response = client.get(f"{micropub_url}?q=config", Authorization=auth_header)

        assert response.status_code == 200
        assert response["Content-Type"] == "application/json"

        config = json.loads(response.content)
        assert "post-types" in config
        assert isinstance(config["post-types"], list)
        assert config["post-types"] == [
            {"type": "note", "name": "Note", "properties": ["content"]},
            {"type": "article", "name": "Article", "properties": ["name", "content"]},
            {"type": "photo", "name": "Photo", "properties": ["photo", "content", "category"]},
            {"type": "audio", "name": "Audio", "properties": ["audio", "content", "category"]},
            {"type": "video", "name": "Video", "properties": ["video", "content", "category"]},
            {"type": "reply", "name": "Reply", "properties": ["in-reply-to", "content"]},
            {"type": "bookmark", "name": "Bookmark", "properties": ["bookmark-of", "name", "content"]},
            {"type": "like", "name": "Like", "properties": ["like-of"]},
            {"type": "repost", "name": "Repost", "properties": ["repost-of"]},
            {
                "type": "event",
                "name": "Event",
                "properties": [
                    "name",
                    "summary",
                    "description",
                    "start",
                    "end",
                    "location",
                    "category",
                    "url",
                    "published",
                ],
            },
            {"type": "rsvp", "name": "RSVP", "properties": ["rsvp", "in-reply-to", "name", "content"]},
        ]

    @pytest.mark.django_db
    def test_query_syndicate_to(self, client, token, micropub_url):
        """Test querying syndication targets."""
        auth_header = f"Bearer {token.key}"

        response = client.get(f"{micropub_url}?q=syndicate-to", Authorization=auth_header)

        assert response.status_code == 200
        assert response["Content-Type"] == "application/json"

        data = json.loads(response.content)
        assert "syndicate-to" in data
        assert isinstance(data["syndicate-to"], list)

    @pytest.mark.django_db
    def test_missing_scope(self, client, user, micropub_url):
        """Test that a token without create/post scope returns 403."""
        # Create token without the create scope or legacy post alias
        token = models.Token.objects.create(
            me="https://example.org", client_id="https://client.example.org", scope="read", owner=user
        )

        auth_header = f"Bearer {token.key}"
        data = {
            "h": "entry",
            "content": "Should fail",
        }

        response = client.post(micropub_url, data=data, Authorization=auth_header)

        assert response.status_code == 403

    @pytest.mark.django_db
    def test_handler_receives_normalized_properties(self, client, token, micropub_url, monkeypatch):
        """Test that handler receives properly normalized properties."""
        received_properties = None

        class TestHandler(InMemoryMicropubHandler):
            def create_entry(self, properties, user):
                nonlocal received_properties
                received_properties = properties
                return super().create_entry(properties, user)

        # Monkey patch the handler getter
        monkeypatch.setattr("indieweb.views.get_micropub_handler", lambda: TestHandler())

        auth_header = f"Bearer {token.key}"
        data = {
            "h": "entry",
            "content": "Test content",
            "category": "test,micropub",
        }

        response = client.post(micropub_url, data=data, Authorization=auth_header)

        assert response.status_code == 201
        assert received_properties is not None
        assert "content" in received_properties
        assert isinstance(received_properties["content"], list)
        assert received_properties["content"] == ["Test content"]
        assert "category" in received_properties
        assert isinstance(received_properties["category"], list)
        assert received_properties["category"] == ["test", "micropub"]

    @pytest.mark.django_db
    @pytest.mark.parametrize(
        ("payload", "expected_properties"),
        [
            (
                {"h": "entry", "bookmark-of": "https://example.com/bookmarked", "name": "Worth reading"},
                {"bookmark-of": ["https://example.com/bookmarked"], "name": ["Worth reading"]},
            ),
            ({"h": "entry", "like-of": "https://example.com/liked"}, {"like-of": ["https://example.com/liked"]}),
            (
                {"h": "entry", "repost-of": "https://example.com/reposted"},
                {"repost-of": ["https://example.com/reposted"]},
            ),
            (
                {"h": "entry", "audio": "https://example.com/audio.mp3", "video": "https://example.com/video.mp4"},
                {"audio": ["https://example.com/audio.mp3"], "video": ["https://example.com/video.mp4"]},
            ),
        ],
    )
    def test_form_create_forwards_additional_post_type_properties(
        self, client, token, micropub_url, monkeypatch, payload, expected_properties
    ):
        """Test that form-encoded create forwards advertised post-type properties."""
        received_properties = None

        class TestHandler(InMemoryMicropubHandler):
            def create_entry(self, properties, user):
                nonlocal received_properties
                received_properties = properties
                return super().create_entry(properties, user)

        monkeypatch.setattr("indieweb.views.get_micropub_handler", lambda: TestHandler())

        response = client.post(micropub_url, data=payload, Authorization=f"Bearer {token.key}")

        assert response.status_code == 201
        assert received_properties is not None
        for property_name, values in expected_properties.items():
            assert received_properties[property_name] == values

    @pytest.mark.django_db
    def test_form_create_forwards_array_media_properties(self, client, token, micropub_url, monkeypatch):
        """Test that array notation works for URL-valued media properties."""
        received_properties = None

        class TestHandler(InMemoryMicropubHandler):
            def create_entry(self, properties, user):
                nonlocal received_properties
                received_properties = properties
                return super().create_entry(properties, user)

        monkeypatch.setattr("indieweb.views.get_micropub_handler", lambda: TestHandler())

        response = client.post(
            micropub_url,
            data={
                "h": "entry",
                "audio[]": ["https://example.com/one.mp3", "https://example.com/two.mp3"],
                "video[]": ["https://example.com/one.mp4", "https://example.com/two.mp4"],
            },
            Authorization=f"Bearer {token.key}",
        )

        assert response.status_code == 201
        assert received_properties is not None
        assert received_properties["audio"] == ["https://example.com/one.mp3", "https://example.com/two.mp3"]
        assert received_properties["video"] == ["https://example.com/one.mp4", "https://example.com/two.mp4"]

    @pytest.mark.django_db
    @pytest.mark.parametrize(
        ("name", "values"),
        [
            ("in-reply-to", ["https://one.example/post", "https://two.example/post"]),
            ("like-of", ["https://one.example/post"]),
            ("repost-of", ["https://one.example/post"]),
            ("bookmark-of", ["https://one.example/post"]),
            ("syndication", ["https://one.example/copy", "https://two.example/copy"]),
            ("name", ["Title"]),
            ("published", ["2026-12-29T01:00:00+01:00"]),
        ],
    )
    def test_form_create_reads_array_notation_of_every_property(
        self, client, token, micropub_url, monkeypatch, name, values
    ):
        """``name[]`` reaches the handler for every form property instead of vanishing behind a 201."""
        handler = InMemoryMicropubHandler()
        monkeypatch.setattr("indieweb.views.get_micropub_handler", lambda: handler)

        response = client.post(
            micropub_url,
            data={"h": "entry", "content": "Text", f"{name}[]": ["", *values]},
            Authorization=f"Bearer {token.key}",
        )

        assert response.status_code == 201
        (entry,) = handler.entries.values()
        assert entry.properties[name] == values

    @pytest.mark.django_db
    def test_form_create_ignores_empty_array_notation(self, client, token, micropub_url, monkeypatch):
        """An empty form field stays absent, like the plain spelling."""
        handler = InMemoryMicropubHandler()
        monkeypatch.setattr("indieweb.views.get_micropub_handler", lambda: handler)

        response = client.post(
            micropub_url,
            data={"h": "entry", "content": "Text", "in-reply-to[]": ""},
            Authorization=f"Bearer {token.key}",
        )

        assert response.status_code == 201
        (entry,) = handler.entries.values()
        assert "in-reply-to" not in entry.properties

    @pytest.mark.django_db
    def test_form_create_with_array_url_is_validated(self, client, token, micropub_url, monkeypatch):
        """The array spelling passes the same URL check as the plain one."""
        handler = InMemoryMicropubHandler()
        monkeypatch.setattr("indieweb.views.get_micropub_handler", lambda: handler)

        response = client.post(
            micropub_url,
            data={"h": "entry", "content": "Text", "in-reply-to[]": "javascript:alert(1)"},
            Authorization=f"Bearer {token.key}",
        )

        assert response.status_code == 400
        assert not handler.entries

    @pytest.mark.django_db
    def test_form_create_refuses_html_content(self, client, token, micropub_url, monkeypatch):
        """HTML content needs JSON: a form with ``content[html]`` must not create an empty post."""
        handler = InMemoryMicropubHandler()
        monkeypatch.setattr("indieweb.views.get_micropub_handler", lambda: handler)

        response = client.post(
            micropub_url,
            data={"h": "entry", "name": "Title", "content[html]": "<p>Text</p>"},
            Authorization=f"Bearer {token.key}",
        )

        assert response.status_code == 400
        assert response.json()["error"] == "invalid_request"
        assert "JSON" in response.json()["error_description"]
        assert not handler.entries

    @pytest.mark.django_db
    def test_form_create_forwards_single_command_properties(self, client, token, micropub_url, monkeypatch):
        """Test that single-value command properties are forwarded as arrays without execution."""
        received_properties = None

        class TestHandler(InMemoryMicropubHandler):
            def create_entry(self, properties, user):
                nonlocal received_properties
                received_properties = properties
                return super().create_entry(properties, user)

        monkeypatch.setattr("indieweb.views.get_micropub_handler", lambda: TestHandler())

        response = client.post(
            micropub_url,
            data={
                "h": "entry",
                "content": "Publish later",
                "photo": "https://example.com/photo.jpg",
                "mp-slug": "my-suggested-slug",
                "mp-channel": "notes",
                "mp-photo-alt": "A text alternative",
                "mp-syndicate-to": "https://social.example/@user",
                "post-status": "draft",
            },
            Authorization=f"Bearer {token.key}",
        )

        assert response.status_code == 201
        assert received_properties == {
            "content": ["Publish later"],
            "photo": ["https://example.com/photo.jpg"],
            "mp-slug": ["my-suggested-slug"],
            "mp-channel": ["notes"],
            "mp-photo-alt": ["A text alternative"],
            "mp-syndicate-to": ["https://social.example/@user"],
            "post-status": ["draft"],
        }
        assert "slug" not in received_properties
        assert "channel" not in received_properties
        assert "syndication" not in received_properties

    @pytest.mark.django_db
    def test_form_create_sanitizes_mp_slug_before_handler(self, client, token, micropub_url, monkeypatch):
        """Path separators, controls, and leading dots are stripped from submitted slug hints."""
        received_properties = None

        class TestHandler(InMemoryMicropubHandler):
            def create_entry(self, properties, user):
                nonlocal received_properties
                received_properties = properties
                return super().create_entry(properties, user)

        monkeypatch.setattr("indieweb.views.get_micropub_handler", lambda: TestHandler())

        response = client.post(
            micropub_url,
            data={"h": "entry", "content": "Slug test", "mp-slug": "../bad/path\x1fname"},
            Authorization=f"Bearer {token.key}",
        )

        assert response.status_code == 201
        assert received_properties is not None
        assert received_properties["mp-slug"] == ["badpathname"]

    @pytest.mark.django_db
    def test_form_create_collapses_interior_dot_runs_in_mp_slug(self, client, token, micropub_url, monkeypatch):
        received_properties = None

        class TestHandler(InMemoryMicropubHandler):
            def create_entry(self, properties, user):
                nonlocal received_properties
                received_properties = properties
                return super().create_entry(properties, user)

        monkeypatch.setattr("indieweb.views.get_micropub_handler", lambda: TestHandler())

        response = client.post(
            micropub_url,
            data={"h": "entry", "content": "Slug test", "mp-slug": "foo..bar/..baz"},
            Authorization=f"Bearer {token.key}",
        )

        assert response.status_code == 201
        assert received_properties is not None
        assert received_properties["mp-slug"] == ["foo.bar.baz"]

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("foo..bar", "foo.bar"),
            ("foo...bar", "foo.bar"),
            ("a./.b", "a.b"),
            ("a.\x1f.b", "a.b"),
            ("foo..", "foo."),
            ("..foo..bar..", "foo.bar."),
            (".. ..", None),
            (" . foo ", "foo"),
            ("v1.2-notes", "v1.2-notes"),
            ("single.dot", "single.dot"),
        ],
    )
    def test_sanitize_slug_value_leaves_no_dot_dot(self, raw, expected):
        from indieweb.micropub_requests import _sanitized_slug

        sanitized = _sanitized_slug(raw)

        assert sanitized == expected
        assert sanitized is None or ".." not in sanitized

    @pytest.mark.django_db
    def test_form_create_omits_empty_sanitized_mp_slug(self, client, token, micropub_url, monkeypatch):
        received_properties = None

        class TestHandler(InMemoryMicropubHandler):
            def create_entry(self, properties, user):
                nonlocal received_properties
                received_properties = properties
                return super().create_entry(properties, user)

        monkeypatch.setattr("indieweb.views.get_micropub_handler", lambda: TestHandler())

        response = client.post(
            micropub_url,
            data={"h": "entry", "content": "Slug test", "mp-slug": "../\x1f"},
            Authorization=f"Bearer {token.key}",
        )

        assert response.status_code == 201
        assert received_properties is not None
        assert "mp-slug" not in received_properties

    @pytest.mark.django_db
    @pytest.mark.parametrize(
        "property_name",
        ["photo", "audio", "video", "in-reply-to", "like-of", "repost-of", "bookmark-of", "syndication"],
    )
    def test_form_create_rejects_invalid_url_properties_before_handler(
        self, client, token, micropub_url, monkeypatch, property_name
    ):
        create_called = False

        class TestHandler(InMemoryMicropubHandler):
            def create_entry(self, properties, user):
                nonlocal create_called
                create_called = True
                return super().create_entry(properties, user)

        monkeypatch.setattr("indieweb.views.get_micropub_handler", lambda: TestHandler())

        response = client.post(
            micropub_url,
            data={"h": "entry", "content": "Bad URL", property_name: "javascript:alert(1)"},
            Authorization=f"Bearer {token.key}",
        )

        assert response.status_code == 400
        assert response.content == b"invalid_request"
        assert create_called is False

    @pytest.mark.django_db
    def test_form_create_forwards_valid_url_properties(self, client, token, micropub_url, monkeypatch):
        received_properties = None

        class TestHandler(InMemoryMicropubHandler):
            def create_entry(self, properties, user):
                nonlocal received_properties
                received_properties = properties
                return super().create_entry(properties, user)

        monkeypatch.setattr("indieweb.views.get_micropub_handler", lambda: TestHandler())
        payload = {
            "h": "entry",
            "photo": "https://media.example/photo.jpg",
            "audio": "https://media.example/audio.mp3",
            "video": "https://media.example/video.mp4",
            "in-reply-to": "https://example.com/reply",
            "like-of": "https://example.com/liked",
            "repost-of": "https://example.com/reposted",
            "bookmark-of": "https://example.com/bookmarked",
            "syndication": "https://social.example/post/1",
        }

        response = client.post(micropub_url, data=payload, Authorization=f"Bearer {token.key}")

        assert response.status_code == 201
        assert received_properties == {key: [value] for key, value in payload.items() if key != "h"}

    @pytest.mark.django_db
    def test_form_create_forwards_array_command_properties(self, client, token, micropub_url, monkeypatch):
        """Test that array notation works for list-shaped command properties."""
        received_properties = None

        class TestHandler(InMemoryMicropubHandler):
            def create_entry(self, properties, user):
                nonlocal received_properties
                received_properties = properties
                return super().create_entry(properties, user)

        monkeypatch.setattr("indieweb.views.get_micropub_handler", lambda: TestHandler())

        response = client.post(
            micropub_url,
            data={
                "h": "entry",
                "mp-channel[]": ["notes", "articles"],
                "mp-photo-alt[]": ["First alt", "Second alt"],
                "mp-syndicate-to[]": ["https://social.example/@user", "https://news.example/list"],
            },
            Authorization=f"Bearer {token.key}",
        )

        assert response.status_code == 201
        assert received_properties == {
            "mp-channel": ["notes", "articles"],
            "mp-photo-alt": ["First alt", "Second alt"],
            "mp-syndicate-to": ["https://social.example/@user", "https://news.example/list"],
        }

    @pytest.mark.django_db
    def test_json_create_preserves_additional_post_type_properties(self, client, token, micropub_url, monkeypatch):
        """Test that JSON create keeps the additional h-entry properties unchanged."""
        received_properties = None

        class TestHandler(InMemoryMicropubHandler):
            def create_entry(self, properties, user):
                nonlocal received_properties
                received_properties = properties
                return super().create_entry(properties, user)

        monkeypatch.setattr("indieweb.views.get_micropub_handler", lambda: TestHandler())
        payload = {
            "type": ["h-entry"],
            "properties": {
                "bookmark-of": ["https://example.com/bookmarked"],
                "like-of": ["https://example.com/liked"],
                "repost-of": ["https://example.com/reposted"],
            },
        }

        response = client.post(
            micropub_url,
            data=json.dumps(payload),
            content_type="application/json",
            Authorization=f"Bearer {token.key}",
        )

        assert response.status_code == 201
        assert received_properties == payload["properties"]

    @pytest.mark.django_db
    def test_json_create_preserves_command_properties_and_post_status(self, client, token, micropub_url, monkeypatch):
        """Test that Microformats2 JSON command properties remain handler-owned."""
        received_properties = None

        class TestHandler(InMemoryMicropubHandler):
            def create_entry(self, properties, user):
                nonlocal received_properties
                received_properties = properties
                return super().create_entry(properties, user)

        monkeypatch.setattr("indieweb.views.get_micropub_handler", lambda: TestHandler())
        payload = {
            "type": ["h-entry"],
            "properties": {
                "content": ["Publish later"],
                "photo": ["https://example.com/photo.jpg"],
                "mp-slug": ["my-suggested-slug"],
                "mp-channel": ["notes"],
                "mp-photo-alt": ["A text alternative"],
                "mp-syndicate-to": ["https://social.example/@user"],
                "post-status": ["draft"],
            },
        }

        response = client.post(
            micropub_url,
            data=json.dumps(payload),
            content_type="application/json",
            Authorization=f"Bearer {token.key}",
        )

        assert response.status_code == 201
        assert received_properties == payload["properties"]
        assert "slug" not in received_properties
        assert "channel" not in received_properties
        assert "syndication" not in received_properties

    @pytest.mark.django_db
    def test_json_create_accepts_content_type_with_charset(self, client, token, micropub_url, monkeypatch):
        received_properties = None

        class TestHandler(InMemoryMicropubHandler):
            def create_entry(self, properties, user):
                nonlocal received_properties
                received_properties = properties
                return super().create_entry(properties, user)

        monkeypatch.setattr("indieweb.views.get_micropub_handler", lambda: TestHandler())
        payload = {"type": ["h-entry"], "properties": {"content": ["JSON charset"]}}

        response = client.post(
            micropub_url,
            data=json.dumps(payload),
            content_type="application/json; charset=utf-8",
            Authorization=f"Bearer {token.key}",
        )

        assert response.status_code == 201
        assert received_properties == payload["properties"]

    @pytest.mark.django_db
    def test_json_create_sanitizes_mp_slug_before_handler(self, client, token, micropub_url, monkeypatch):
        received_properties = None

        class TestHandler(InMemoryMicropubHandler):
            def create_entry(self, properties, user):
                nonlocal received_properties
                received_properties = properties
                return super().create_entry(properties, user)

        monkeypatch.setattr("indieweb.views.get_micropub_handler", lambda: TestHandler())
        payload = {"type": ["h-entry"], "properties": {"content": ["Slug"], "mp-slug": ["../bad\\path"]}}

        response = client.post(
            micropub_url,
            data=json.dumps(payload),
            content_type="application/json",
            Authorization=f"Bearer {token.key}",
        )

        assert response.status_code == 201
        assert received_properties is not None
        assert received_properties["mp-slug"] == ["badpath"]

    @pytest.mark.django_db
    @pytest.mark.parametrize(
        "properties",
        ["mp-slug", "photo audio", "", None, ["content"], [], 42, 0, True, 1.5],
    )
    def test_json_create_rejects_non_object_properties_before_handler(
        self, client, token, micropub_url, monkeypatch, properties
    ):
        """A microformats2 ``properties`` value that is not an object is a 400, never a 500."""
        create_called = False

        class TestHandler(InMemoryMicropubHandler):
            def create_entry(self, properties, user):
                nonlocal create_called
                create_called = True
                return super().create_entry(properties, user)

        monkeypatch.setattr("indieweb.views.get_micropub_handler", lambda: TestHandler())
        payload = {"type": ["h-entry"], "properties": properties}

        response = client.post(
            micropub_url,
            data=json.dumps(payload),
            content_type="application/json",
            Authorization=f"Bearer {token.key}",
        )

        assert response.status_code == 400
        assert response.content == b"invalid_request"
        assert create_called is False

    @pytest.mark.django_db
    def test_json_create_without_properties_key_still_reaches_handler(self, client, token, micropub_url, monkeypatch):
        """An absent ``properties`` key keeps its earlier meaning: an empty property map."""
        received_properties = None

        class TestHandler(InMemoryMicropubHandler):
            def create_entry(self, properties, user):
                nonlocal received_properties
                received_properties = properties
                return super().create_entry(properties, user)

        monkeypatch.setattr("indieweb.views.get_micropub_handler", lambda: TestHandler())

        response = client.post(
            micropub_url,
            data=json.dumps({"type": ["h-entry"]}),
            content_type="application/json",
            Authorization=f"Bearer {token.key}",
        )

        assert response.status_code == 201
        assert received_properties == {}

    @pytest.mark.django_db
    @pytest.mark.parametrize(
        "property_name",
        ["photo", "audio", "video", "in-reply-to", "like-of", "repost-of", "bookmark-of", "syndication"],
    )
    def test_json_create_rejects_invalid_url_properties_before_handler(
        self, client, token, micropub_url, monkeypatch, property_name
    ):
        create_called = False

        class TestHandler(InMemoryMicropubHandler):
            def create_entry(self, properties, user):
                nonlocal create_called
                create_called = True
                return super().create_entry(properties, user)

        monkeypatch.setattr("indieweb.views.get_micropub_handler", lambda: TestHandler())
        payload = {"type": ["h-entry"], "properties": {property_name: ["notaurl"]}}

        response = client.post(
            micropub_url,
            data=json.dumps(payload),
            content_type="application/json",
            Authorization=f"Bearer {token.key}",
        )

        assert response.status_code == 400
        assert response.content == b"invalid_request"
        assert create_called is False

    @pytest.mark.django_db
    def test_json_create_preserves_empty_url_property_arrays(self, client, token, micropub_url, monkeypatch):
        """Empty Microformats2 arrays remain valid; only submitted URL values are validated."""
        received_properties = None

        class TestHandler(InMemoryMicropubHandler):
            def create_entry(self, properties, user):
                nonlocal received_properties
                received_properties = properties
                return super().create_entry(properties, user)

        monkeypatch.setattr("indieweb.views.get_micropub_handler", lambda: TestHandler())
        payload = {
            "type": ["h-entry"],
            "properties": {
                "content": ["No photo yet"],
                "photo": [],
            },
        }

        response = client.post(
            micropub_url,
            data=json.dumps(payload),
            content_type="application/json",
            Authorization=f"Bearer {token.key}",
        )

        assert response.status_code == 201
        assert received_properties == payload["properties"]

    @pytest.mark.django_db
    @pytest.mark.parametrize("property_name", ["uid", "author"])
    def test_json_create_rejects_server_managed_properties(
        self, client, token, micropub_url, monkeypatch, property_name
    ):
        """JSON create must not let clients submit properties owned by the server."""
        create_called = False

        class TestHandler(InMemoryMicropubHandler):
            def create_entry(self, properties, user):
                nonlocal create_called
                create_called = True
                return super().create_entry(properties, user)

        monkeypatch.setattr("indieweb.views.get_micropub_handler", lambda: TestHandler())
        payload = {
            "type": ["h-entry"],
            "properties": {
                "content": ["Client content"],
                property_name: ["client-supplied"],
            },
        }

        response = client.post(
            micropub_url,
            data=json.dumps(payload),
            content_type="application/json",
            Authorization=f"Bearer {token.key}",
        )

        assert response.status_code == 400
        assert response.content == b"invalid_request"
        assert create_called is False

    @pytest.mark.django_db
    def test_json_flat_create_rejects_server_managed_property(self, client, token, micropub_url, monkeypatch):
        """The simple JSON create shape gets the same server-managed property gate."""
        create_called = False

        class TestHandler(InMemoryMicropubHandler):
            def create_entry(self, properties, user):
                nonlocal create_called
                create_called = True
                return super().create_entry(properties, user)

        monkeypatch.setattr("indieweb.views.get_micropub_handler", lambda: TestHandler())
        payload = {"content": "Client content", "uid": "client-supplied"}

        response = client.post(
            micropub_url,
            data=json.dumps(payload),
            content_type="application/json",
            Authorization=f"Bearer {token.key}",
        )

        assert response.status_code == 400
        assert response.content == b"invalid_request"
        assert create_called is False

    @pytest.mark.django_db
    @pytest.mark.parametrize("property_name", ["uid", "author", "uid[]", "author[]"])
    def test_form_create_rejects_server_managed_properties(
        self, client, token, micropub_url, monkeypatch, property_name
    ):
        """Form creates cannot bypass the server-managed property deny-list."""
        create_called = False

        class TestHandler(InMemoryMicropubHandler):
            def create_entry(self, properties, user):
                nonlocal create_called
                create_called = True
                return super().create_entry(properties, user)

        monkeypatch.setattr("indieweb.views.get_micropub_handler", lambda: TestHandler())

        response = client.post(
            micropub_url,
            data={"h": "entry", "content": "Client content", property_name: "client-supplied"},
            Authorization=f"Bearer {token.key}",
        )

        assert response.status_code == 400
        assert response.content == b"invalid_request"
        assert create_called is False

    @pytest.mark.django_db
    def test_json_create_rejects_configured_extra_server_managed_property(
        self, client, token, micropub_url, monkeypatch, settings
    ):
        """Hosts can extend the deny-list via INDIEWEB_MICROPUB_SERVER_MANAGED_PROPERTIES; JSON create honors it."""
        settings.INDIEWEB_MICROPUB_SERVER_MANAGED_PROPERTIES = ("_owner",)
        create_called = False

        class TestHandler(InMemoryMicropubHandler):
            def create_entry(self, properties, user):
                nonlocal create_called
                create_called = True
                return super().create_entry(properties, user)

        monkeypatch.setattr("indieweb.views.get_micropub_handler", lambda: TestHandler())
        payload = {"type": ["h-entry"], "properties": {"content": ["x"], "_owner": ["other-user"]}}

        response = client.post(
            micropub_url,
            data=json.dumps(payload),
            content_type="application/json",
            Authorization=f"Bearer {token.key}",
        )

        assert response.status_code == 400
        assert response.content == b"invalid_request"
        assert create_called is False

    @pytest.mark.django_db
    def test_form_create_rejects_configured_extra_server_managed_property(
        self, client, token, micropub_url, monkeypatch, settings
    ):
        """The form path also honors INDIEWEB_MICROPUB_SERVER_MANAGED_PROPERTIES extensions."""
        settings.INDIEWEB_MICROPUB_SERVER_MANAGED_PROPERTIES = ["_owner"]
        create_called = False

        class TestHandler(InMemoryMicropubHandler):
            def create_entry(self, properties, user):
                nonlocal create_called
                create_called = True
                return super().create_entry(properties, user)

        monkeypatch.setattr("indieweb.views.get_micropub_handler", lambda: TestHandler())

        response = client.post(
            micropub_url,
            data={"h": "entry", "content": "x", "_owner": "other-user"},
            Authorization=f"Bearer {token.key}",
        )

        assert response.status_code == 400
        assert response.content == b"invalid_request"
        assert create_called is False

    @pytest.mark.django_db
    def test_form_create_forwards_event_properties(self, client, token, micropub_url, monkeypatch):
        """Test that form-encoded h-event fields are forwarded as property arrays."""
        received_properties = None

        class TestHandler(InMemoryMicropubHandler):
            def create_entry(self, properties, user):
                nonlocal received_properties
                received_properties = properties
                return super().create_entry(properties, user)

        monkeypatch.setattr("indieweb.views.get_micropub_handler", lambda: TestHandler())

        response = client.post(
            micropub_url,
            data={
                "h": "event",
                "name": "IndieWeb Meetup",
                "summary": "Monthly meetup",
                "description": "Talks and demos",
                "start": "2026-06-01T18:00:00+02:00",
                "end": "2026-06-01T20:00:00+02:00",
                "location": "https://example.org/venue",
                "category": "indieweb,events",
                "url": "https://example.org/events/meetup",
                "published": "2026-05-03T12:00:00+02:00",
                "content": "Bring questions.",
            },
            Authorization=f"Bearer {token.key}",
        )

        assert response.status_code == 201
        assert received_properties == {
            "content": ["Bring questions."],
            "name": ["IndieWeb Meetup"],
            "summary": ["Monthly meetup"],
            "description": ["Talks and demos"],
            "category": ["indieweb", "events"],
            "location": ["https://example.org/venue"],
            "start": ["2026-06-01T18:00:00+02:00"],
            "end": ["2026-06-01T20:00:00+02:00"],
            "url": ["https://example.org/events/meetup"],
            "published": ["2026-05-03T12:00:00+02:00"],
        }

    @pytest.mark.django_db
    def test_form_create_forwards_rsvp_properties(self, client, token, micropub_url, monkeypatch):
        """Test that form-encoded RSVP fields are forwarded as property arrays."""
        received_properties = None

        class TestHandler(InMemoryMicropubHandler):
            def create_entry(self, properties, user):
                nonlocal received_properties
                received_properties = properties
                return super().create_entry(properties, user)

        monkeypatch.setattr("indieweb.views.get_micropub_handler", lambda: TestHandler())

        response = client.post(
            micropub_url,
            data={
                "h": "entry",
                "rsvp": "yes",
                "in-reply-to": "https://events.example.org/meetup",
                "name": "RSVP to IndieWeb Meetup",
                "content": "I will be there.",
                "category": "events,indieweb",
                "published": "2026-05-03T12:00:00+02:00",
            },
            Authorization=f"Bearer {token.key}",
        )

        assert response.status_code == 201
        assert received_properties == {
            "content": ["I will be there."],
            "name": ["RSVP to IndieWeb Meetup"],
            "category": ["events", "indieweb"],
            "in-reply-to": ["https://events.example.org/meetup"],
            "rsvp": ["yes"],
            "published": ["2026-05-03T12:00:00+02:00"],
        }

    @pytest.mark.django_db
    def test_json_create_preserves_h_event_payload(self, client, token, micropub_url, monkeypatch):
        """Test that JSON h-event create keeps properties untouched for the handler."""
        received_properties = None

        class TestHandler(InMemoryMicropubHandler):
            def create_entry(self, properties, user):
                nonlocal received_properties
                received_properties = properties
                return super().create_entry(properties, user)

        monkeypatch.setattr("indieweb.views.get_micropub_handler", lambda: TestHandler())
        payload = {
            "type": ["h-event"],
            "properties": {
                "name": ["IndieWeb Meetup"],
                "start": ["2026-06-01T18:00:00+02:00"],
                "location": [{"type": ["h-card"], "properties": {"name": ["Venue"]}}],
            },
        }

        response = client.post(
            micropub_url,
            data=json.dumps(payload),
            content_type="application/json",
            Authorization=f"Bearer {token.key}",
        )

        assert response.status_code == 201
        assert received_properties == payload["properties"]

    @pytest.mark.django_db
    def test_create_returns_400_for_value_error(self, client, token, micropub_url, monkeypatch):
        """Handler ``ValueError`` -> 400 ``invalid_request`` plain-text body, no exception leak."""

        class FailingHandler(InMemoryMicropubHandler):
            def create_entry(self, properties, user):
                raise ValueError("invalid h-entry")

        monkeypatch.setattr("indieweb.views.get_micropub_handler", lambda: FailingHandler())

        response = client.post(
            micropub_url,
            data={"h": "entry", "content": "x"},
            Authorization=f"Bearer {token.key}",
        )

        assert response.status_code == 400
        assert response.content == b"invalid_request"

    @pytest.mark.django_db
    def test_create_returns_500_for_unexpected_exception(self, client, token, micropub_url, monkeypatch, caplog):
        """Unexpected handler exception -> 500 with empty body. Exception text logged, not returned."""

        class CrashingHandler(InMemoryMicropubHandler):
            def create_entry(self, properties, user):
                raise RuntimeError("internal db error: secret_token=abc")

        monkeypatch.setattr("indieweb.views.get_micropub_handler", lambda: CrashingHandler())

        with caplog.at_level("ERROR", logger="indieweb.views"):
            response = client.post(
                micropub_url,
                data={"h": "entry", "content": "x"},
                Authorization=f"Bearer {token.key}",
            )

        assert response.status_code == 500
        assert b"secret_token" not in response.content
        assert b"internal db error" not in response.content
        # Exception text should appear in server logs.
        assert "secret_token" in caplog.text


class TestInMemoryHandler:
    """Test the in-memory Micropub handler."""

    def test_create_entry(self):
        """Test creating an entry with the in-memory handler."""
        handler = InMemoryMicropubHandler()
        user = None  # In-memory handler doesn't use user

        properties = {
            "content": ["Hello, world!"],
            "category": ["test", "hello"],
        }

        entry = handler.create_entry(properties, user)

        assert entry.url == "/entries/1/"
        assert entry.properties == properties
        assert entry.type == ["h-entry"]

    def test_get_entry(self):
        """Test retrieving an entry."""
        handler = InMemoryMicropubHandler()
        user = None

        # Create an entry
        properties = {"content": ["Test"]}
        entry = handler.create_entry(properties, user)

        # Retrieve it
        retrieved = handler.get_entry(entry.url, user)

        assert retrieved is not None
        assert retrieved.url == entry.url
        assert retrieved.properties == properties

    def test_update_entry_replace(self):
        """Test updating an entry with replace operation."""
        handler = InMemoryMicropubHandler()
        user = None

        # Create an entry
        properties = {
            "content": ["Original content"],
            "category": ["original"],
        }
        entry = handler.create_entry(properties, user)

        # Update it
        updates = {
            "replace": {
                "content": ["Updated content"],
            }
        }
        updated = handler.update_entry(entry.url, updates, user)

        assert updated.properties["content"] == ["Updated content"]
        assert updated.properties["category"] == ["original"]  # Unchanged

    def test_update_entry_add(self):
        """Test updating an entry with add operation."""
        handler = InMemoryMicropubHandler()
        user = None

        # Create an entry
        properties = {
            "content": ["Original content"],
            "category": ["original"],
        }
        entry = handler.create_entry(properties, user)

        # Update it
        updates = {
            "add": {
                "category": ["new-tag"],
            }
        }
        updated = handler.update_entry(entry.url, updates, user)

        assert updated.properties["category"] == ["original", "new-tag"]

    def test_delete_and_undelete(self):
        """Test deleting and undeleting entries."""
        handler = InMemoryMicropubHandler()
        user = None

        # Create an entry
        properties = {"content": ["Test"]}
        entry = handler.create_entry(properties, user)
        url = entry.url

        # Delete it
        handler.delete_entry(url, user)
        assert handler.get_entry(url, user) is None

        # Undelete it
        restored = handler.undelete_entry(url, user)
        assert restored.url == url
        assert handler.get_entry(url, user) is not None

    def test_entry_helper_methods(self):
        """Test MicropubEntry helper methods."""
        handler = InMemoryMicropubHandler()
        user = None

        properties = {
            "content": ["First content", "Second content"],
            "name": ["Test Post"],
            "category": ["tag1", "tag2", "tag3"],
        }
        entry = handler.create_entry(properties, user)

        # Test get_property (returns first value)
        assert entry.get_property("content") == "First content"
        assert entry.get_property("name") == "Test Post"
        assert entry.get_property("missing") is None
        assert entry.get_property("missing", "default") == "default"

        # Test get_properties (returns all values)
        assert entry.get_properties("content") == ["First content", "Second content"]
        assert entry.get_properties("category") == ["tag1", "tag2", "tag3"]
        assert entry.get_properties("missing") == []

    def test_create_and_update_copy_nested_property_inputs(self):
        handler = InMemoryMicropubHandler()
        content = {"html": "<p>Original</p>"}
        category = {"properties": {"name": ["Example"]}}
        entry = handler.create_entry({"content": [content]}, None)
        url = entry.url

        content["html"] = "changed outside the handler"
        assert handler.get_entry(url, None).properties["content"] == [{"html": "<p>Original</p>"}]

        replacement = {"html": "<p>Edited</p>"}
        handler.update_entry(url, {"replace": {"content": [replacement]}, "add": {"category": [category]}}, None)
        replacement["html"] = "changed outside the handler"
        category["properties"]["name"].append("extra")
        assert handler.get_entry(url, None).properties == {
            "content": [{"html": "<p>Edited</p>"}],
            "category": [{"properties": {"name": ["Example"]}}],
        }

    def test_entry_results_are_independent_of_stored_state(self):
        handler = InMemoryMicropubHandler()
        created = handler.create_entry({"content": [{"html": "<p>Original</p>"}]}, None)
        url = created.url
        created.properties["content"][0]["html"] = "changed create result"

        source = handler.get_entry(url, None)
        assert source.properties["content"] == [{"html": "<p>Original</p>"}]
        source.type.append("h-event")
        source.properties["content"][0]["html"] = "changed source result"

        listed = handler.list_entries(None).entries[0]
        assert listed.type == ["h-entry"]
        assert listed.properties["content"] == [{"html": "<p>Original</p>"}]
        listed.url = "/changed/"
        listed.properties["content"][0]["html"] = "changed list result"
        assert handler.get_entry(url, None).properties["content"] == [{"html": "<p>Original</p>"}]

        updated = handler.update_entry(url, {"replace": {"content": [{"html": "<p>Edited</p>"}]}}, None)
        updated.properties["content"][0]["html"] = "changed update result"
        handler.delete_entry(url, None)
        restored = handler.undelete_entry(url, None)
        assert restored.properties["content"] == [{"html": "<p>Edited</p>"}]
        restored.properties["content"].clear()
        assert handler.get_entry(url, None).properties["content"] == [{"html": "<p>Edited</p>"}]


class TestMicropubPhotoObjects:
    """Photos sent as ``{"value": url, "alt": text}`` (Micropub section 3.3.2)."""

    @pytest.fixture
    def handler(self, monkeypatch):
        handler = InMemoryMicropubHandler()
        monkeypatch.setattr("indieweb.views.get_micropub_handler", lambda: handler)
        return handler

    def _post(self, client, token, micropub_url, payload):
        return client.post(
            micropub_url,
            data=json.dumps(payload),
            content_type="application/json",
            Authorization=f"Bearer {token.key}",
        )

    @pytest.mark.django_db
    def test_create_and_update_forward_photo_with_alt_text(self, client, user, token, micropub_url, handler):
        photo = {"value": "https://media.example/a.jpg", "alt": "A cat"}
        token.scope = "create update"
        token.save()
        photos = [photo, "https://media.example/b.jpg"]

        response = self._post(client, token, micropub_url, {"type": ["h-entry"], "properties": {"photo": photos}})

        assert response.status_code == 201
        url = urlparse(response["Location"]).path
        assert handler.get_entry(url, user).properties["photo"] == photos

        for operation in ("replace", "add"):
            response = self._post(
                client, token, micropub_url, {"action": "update", "url": url, operation: {"photo": [photo]}}
            )
            assert response.status_code == 204
        assert handler.get_entry(url, user).properties["photo"] == [photo, photo]

    @pytest.mark.django_db
    @pytest.mark.parametrize(
        "properties",
        [
            {"photo": [{"value": "javascript:alert(1)", "alt": "x"}]},
            {"photo": [{"value": "https://user:pass@media.example/a.jpg", "alt": "x"}]},
            {"photo": [{"alt": "no address"}]},
            {"photo": [{"value": ["https://media.example/a.jpg"]}]},
            {"photo": [{"value": "https://media.example/a.jpg", "alt": ["list"]}]},
            {"photo": [{"value": "https://media.example/a.jpg", "html": "javascript:alert(1)"}]},
            {"video": [{"value": "https://media.example/a.mp4", "alt": "x"}]},
            {"in-reply-to": [{"value": "https://media.example/a.jpg"}]},
        ],
    )
    def test_create_rejects_other_objects(self, client, token, micropub_url, handler, properties):
        response = self._post(client, token, micropub_url, {"type": ["h-entry"], "properties": properties})

        assert response.status_code == 400
        assert response.content == b"invalid_request"


@pytest.mark.django_db
@pytest.mark.parametrize(
    "payload",
    [
        {"type": ["h-entry"], "properties": {"content": "Hello"}},
        {"type": ["h-entry"], "properties": {"content": {"html": "<p>Hello</p>"}}},
        {"type": ["h-entry"], "properties": {"content": None}},
        {"type": ["h-entry"], "properties": {"content": ["Hello"], "mp-slug": "hello"}},
        {"properties": {"content": ["Hello"], "post-status": ["draft"]}},
        {"type": "h-entry", "properties": {"content": ["Hello"], "post-status": ["draft"]}},
        {"type": None, "properties": {"content": ["Hello"]}},
    ],
)
def test_json_create_rejects_a_malformed_microformats_body(client, token, micropub_url, monkeypatch, payload):
    """Such a body used to create a wrong or empty public post."""

    class RefusingHandler(InMemoryMicropubHandler):
        def create_entry(self, properties, user):
            raise AssertionError("a malformed body reached the handler")

    monkeypatch.setattr("indieweb.views.get_micropub_handler", lambda: RefusingHandler())

    response = client.post(
        micropub_url,
        data=json.dumps(payload),
        content_type="application/json",
        Authorization=f"Bearer {token.key}",
    )

    assert response.status_code == 400
    assert response.content == b"invalid_request"
