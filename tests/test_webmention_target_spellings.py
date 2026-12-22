"""A verified Webmention shows on its page however the sender spelled the target."""

from datetime import timedelta
from html import escape

import httpx
import pytest
from django.utils import timezone

from indieweb.models import Webmention, WebmentionNestedResponse
from indieweb.processors import WebmentionProcessor, process_queued_webmention
from indieweb.templatetags.webmention_tags import prepare_webmention_counts, show_webmentions, webmention_count

pytestmark = pytest.mark.django_db

SOURCE = "https://source.example/reply"
PAGE = "https://target.example/blog/post/"
UMLAUT_PAGE = "https://target.example/blog/f%C3%BCr-alle/"


def _client(link: str) -> httpx.Client:
    html = (
        f'<article class="h-entry"><a class="u-in-reply-to" href="{escape(link, quote=True)}">post</a>'
        '<p class="e-content">Synthetic reply</p></article>'
    )
    return httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, headers={"content-type": "text/html"}, text=html)
        )
    )


def _shown(page: str) -> list[int]:
    return [row.pk for row in show_webmentions(page)["webmentions"]]


SAME_PAGE = [
    (UMLAUT_PAGE, UMLAUT_PAGE),
    (UMLAUT_PAGE, "https://target.example/blog/f%c3%bcr-alle/"),
    (UMLAUT_PAGE, "https://target.example/blog/für-alle/"),
    (UMLAUT_PAGE, "https://target.example/blog/für-alle"),
    ("https://target.example/blog/für-alle/", UMLAUT_PAGE),
    (PAGE, "https://target.example/blog/post"),
    (PAGE, PAGE + "#comments"),
    (PAGE, "https://target.example/blog/post#comments"),
    (PAGE, "http://target.example/blog/post/"),
    (PAGE, "https://www.target.example/blog/post/"),
    (PAGE + "?page=2", "http://target.example/blog/post?page=2#comments"),
    ("https://target.example/f%C3%BCr?q=%C3%A9", "https://target.example/für?q=%C3%A9"),
    ("https://target.example/post;lang=f%C3%BCr", "https://target.example/post;lang=f%C3%BCr"),
    ("http://localhost:8000/post/", "http://localhost:8000/post#top"),
]


@pytest.mark.parametrize(
    "page,submitted", [*SAME_PAGE, ("https://xn--bcher-kva.example/post/", "https://bücher.example/post/")]
)
@pytest.mark.parametrize("queued", [False, True])
def test_verified_mention_is_shown_and_counted(page, submitted, queued):
    with _client(submitted) as client:
        processor = WebmentionProcessor(client=client)
        mention = processor.process_webmention(SOURCE, submitted)
        if queued:
            # A queue worker only knows the stored spelling of the target.
            mention = process_queued_webmention(mention.pk, client=client)

    assert mention.status == "verified"
    assert mention.mention_type == "reply"
    assert _shown(page) == [mention.pk]
    assert webmention_count({}, page) == 1
    assert prepare_webmention_counts([page]) == {page: {"reply": 1}}


@pytest.mark.parametrize("page,stored", [*SAME_PAGE, ("https://target.example/", "https://target.example")])
def test_rows_stored_as_submitted_are_found_with_their_nested_responses(page, stored):
    now = timezone.now()
    mention = Webmention.objects.create(source_url=SOURCE, target_url=stored, status="verified", mention_type="reply")
    child = WebmentionNestedResponse.objects.create(
        webmention=mention, identity="https://source.example/child", first_seen_at=now, last_seen_at=now
    )

    [row] = show_webmentions(page)["webmentions"]

    assert row.pk == mention.pk
    assert [response.pk for response in row.displayable_nested_responses] == [child.pk]


@pytest.mark.parametrize(
    "stored",
    [
        "https://target.example/blog/Post/",
        "https://target.example/blog/post/2/",
        "https://target.example/blog/",
        "https://target.example/blog/post/?page=2",
        "https://target.example/blog/post%2F",
        "https://target.example:8443/blog/post/",
        "https://other.example/blog/post/",
        "https://other.example/#https://target.example/blog/post/",
    ],
)
def test_other_pages_stay_separate(stored):
    Webmention.objects.create(source_url=SOURCE, target_url=stored, status="verified")

    assert _shown(PAGE) == []
    assert webmention_count({}, PAGE) == 0


def test_one_source_counts_once_per_page_with_its_latest_state():
    """A source that sent several spellings of one page is one mention, not several."""
    old = Webmention.objects.create(
        source_url=SOURCE, target_url="http://target.example/blog/post/", status="verified", mention_type="mention"
    )
    new = Webmention.objects.create(source_url=SOURCE, target_url=PAGE, status="verified", mention_type="reply")
    other = Webmention.objects.create(
        source_url="https://other.example/", target_url=PAGE, status="verified", mention_type="like"
    )
    Webmention.objects.filter(pk=old.pk).update(modified=timezone.now() - timedelta(days=1))

    assert set(_shown(PAGE)) == {new.pk, other.pk}
    assert prepare_webmention_counts([PAGE]) == {PAGE: {"reply": 1, "like": 1}}

    Webmention.objects.filter(pk=old.pk).update(modified=timezone.now() + timedelta(days=1))
    assert set(_shown(PAGE)) == {old.pk, other.pk}
    assert prepare_webmention_counts([PAGE]) == {PAGE: {"mention": 1, "like": 1}}


def test_spam_does_not_come_back_through_another_spelling():
    old = Webmention.objects.create(source_url=SOURCE, target_url=PAGE.rstrip("/"), status="verified")
    new = Webmention.objects.create(source_url=SOURCE, target_url=PAGE, status="spam")

    assert _shown(PAGE) == []
    assert webmention_count({}, PAGE) == 0

    # A queued repeat changes the row before the mention is processed.
    old.vouch_url = "https://vouch.example/"
    old.save()
    assert _shown(PAGE) == []
    assert webmention_count({}, PAGE) == 0

    # A spelling the source does not link fails; it must not hide the mention.
    for status in ("failed", "pending"):
        Webmention.objects.filter(pk=new.pk).update(status=status)
        assert _shown(PAGE) == [old.pk]
        assert webmention_count({}, PAGE) == 1


def test_similar_unicode_host_is_not_taken_for_the_target():
    """Browsers open ``faß.example`` and ``fass.example`` as different sites."""
    with _client("https://faß.example/post") as client:
        mention = WebmentionProcessor(client=client).process_webmention(SOURCE, "https://fass.example/post")

    assert mention.status == "failed"


def test_prepared_counts_answer_every_requested_spelling(django_assert_num_queries):
    Webmention.objects.create(source_url=SOURCE, target_url=PAGE, status="verified")
    urls = [PAGE, PAGE.rstrip("/"), PAGE + "#comments", "https://target.example/other/"]

    with django_assert_num_queries(1):
        counts = prepare_webmention_counts(urls)

    assert counts == {**{url: {"mention": 1} for url in urls[:3]}, urls[3]: {}}


@pytest.mark.parametrize(
    "url",
    ["post", "/blog/post/", "https://", "https://[broken/", "https://user:pw@target.example/"],
)
def test_unusual_page_addresses_match_nothing_and_do_not_fail(url):
    Webmention.objects.create(source_url=SOURCE, target_url=PAGE, status="verified")

    assert show_webmentions(url)["webmentions"] == []
    assert webmention_count({}, url) == 0
