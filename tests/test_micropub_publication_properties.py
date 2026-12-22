"""``post-status`` and ``visibility`` are honoured, refused or forwarded, never dropped."""

import json

import pytest
from django.contrib.auth import get_user_model
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from indieweb.handlers import InMemoryMicropubHandler, MicropubEntry
from indieweb.models import Token
from tests.test_micropub_media import PNG_BYTES

pytestmark = pytest.mark.django_db


class UndeclaredHandler(InMemoryMicropubHandler):
    """A handler written before the two attributes existed."""

    def __init__(self):
        super().__init__()
        self.created = []
        self.updated = []

    def create_entry(self, properties, user):
        self.created.append(properties)
        return super().create_entry(properties, user)

    def update_entry(self, url, updates, user):
        self.updated.append(updates)
        return MicropubEntry(url=url, properties={})


class DeclaredHandler(UndeclaredHandler):
    supported_post_statuses = ("published", "draft")
    supported_visibilities = ("public",)


@pytest.fixture
def handler(request, monkeypatch):
    instance = getattr(request, "param", DeclaredHandler)()
    monkeypatch.setattr("indieweb.views.get_micropub_handler", lambda: instance)
    return instance


@pytest.fixture
def post(client):
    user = get_user_model().objects.create_user(username="writer")
    token = Token.objects.create(
        me="https://writer.example.org/", client_id="https://client.example.org/", scope="create update", owner=user
    )

    def send(data, **kwargs):
        if not kwargs:
            data = {"h": "entry", "content": "Synthetic", **data}
        return client.post(
            reverse("indieweb:micropub"), data, headers={"Authorization": f"Bearer {token.key}"}, **kwargs
        )

    return send


def send_json(post, body):
    return post(json.dumps(body), content_type="application/json")


def mf2(properties):
    return {"type": ["h-entry"], "properties": {"content": ["Synthetic"], **properties}}


def assert_refused(response, handler, *, names):
    assert response.status_code == 400
    assert response["Content-Type"] == "application/json"
    body = response.json()
    assert body["error"] == "invalid_request"
    assert names in body["error_description"]
    assert "Location" not in response
    assert handler.created == handler.updated == []


REFUSED = [
    ("visibility", "private"),
    ("visibility", "unlisted"),
    ("visibility", "friends"),
    ("visibility", "Public"),
    ("post-status", "deleted"),
]


@pytest.mark.parametrize(("name", "value"), REFUSED)
def test_unsupported_value_is_refused_in_every_encoding(post, handler, name, value):
    for response in (
        post({name: value}),
        post({f"{name}[]": value}),
        send_json(post, mf2({name: [value]})),
        send_json(post, {"h": "entry", "content": "Synthetic", name: value}),
    ):
        assert_refused(response, handler, names=name)
        assert value not in response.json()["error_description"]


@pytest.mark.parametrize("value", ["public", {"value": "public"}, ["public", "public"], [None], [["public"]], None])
def test_malformed_json_value_is_refused(post, handler, value):
    assert_refused(send_json(post, mf2({"visibility": value})), handler, names="visibility")


def test_refused_create_stores_no_photo(post, handler, monkeypatch):
    saved = []
    monkeypatch.setattr(default_storage, "save", lambda name, *args, **kwargs: saved.append(name) or name)

    photo = SimpleUploadedFile("a.png", PNG_BYTES, content_type="image/png")
    assert_refused(post({"visibility": "private", "photo": photo}), handler, names="visibility")

    assert saved == []


@pytest.mark.parametrize("operation", ["replace", "add"])
def test_unsupported_value_is_refused_in_updates(post, handler, operation):
    body = {"action": "update", "url": "/entries/1/", operation: {"visibility": ["private"]}}
    assert_refused(send_json(post, body), handler, names="visibility")


def test_supported_values_reach_the_handler(post, handler):
    assert post({"post-status": "draft", "visibility": "public"}).status_code == 201
    assert post({"post-status[]": "draft"}).status_code == 201
    assert send_json(post, mf2({"post-status": ["draft"], "visibility": []})).status_code == 201
    assert [entry["post-status"] for entry in handler.created] == [["draft"]] * 3
    assert handler.created[0]["visibility"] == ["public"]

    body = {"action": "update", "url": "/entries/1/", "replace": {"post-status": ["draft"]}}
    assert send_json(post, body).status_code == 204
    assert handler.updated == [{"replace": {"post-status": ["draft"]}}]


def test_missing_and_empty_form_values_keep_the_default(post, handler):
    assert post({}).status_code == 201
    assert post({"post-status": "", "visibility": ""}).status_code == 201
    assert handler.created == [{"content": ["Synthetic"]}] * 2


@pytest.mark.parametrize("handler", [UndeclaredHandler, DeclaredHandler], indirect=True)
def test_contradictory_form_values_are_refused(post, handler):
    assert_refused(post({"post-status": ["draft", "published"]}), handler, names="post-status")
    assert_refused(post({"visibility": "private", "visibility[]": "public"}), handler, names="visibility")


@pytest.mark.parametrize("handler", [UndeclaredHandler], indirect=True)
def test_handler_without_declaration_receives_every_value(post, handler):
    assert post({"visibility": "private", "post-status": "queued"}).status_code == 201
    assert send_json(post, mf2({"visibility": ["private", "x"]})).status_code == 201
    assert handler.created == [
        {"content": ["Synthetic"], "visibility": ["private"], "post-status": ["queued"]},
        {"content": ["Synthetic"], "visibility": ["private", "x"]},
    ]
