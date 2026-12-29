"""Bounded source-run work and historical selection."""

from datetime import timedelta
from unittest.mock import Mock

import httpx
import pytest
from django.db import OperationalError, connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from indieweb import outbound_history, senders
from indieweb.models import WebmentionOutboundTarget
from indieweb.senders import WebmentionSender

SOURCE = "https://source.example/"


@pytest.mark.django_db
def test_history_selection_projects_and_stops_at_cap(settings):
    settings.INDIEWEB_WEBMENTION_MAX_TARGETS_PER_SOURCE = 2
    WebmentionOutboundTarget.objects.bulk_create(
        [
            WebmentionOutboundTarget(source_url=SOURCE, target_url=f"https://h{i:04}.example/", last_error="x" * 10000)
            for i in range(500)
        ]
    )
    with CaptureQueriesContext(connection) as queries:
        targets, current, rows, history = WebmentionSender()._salmention_target_context(SOURCE, "", connection.alias)
    assert targets == ["https://h0000.example/", "https://h0001.example/"]
    assert len(rows) == len(history) == 2
    assert all('"last_error"' not in query["sql"] for query in queries)


@pytest.mark.django_db
@pytest.mark.parametrize("preview", [False, True])
def test_history_scan_budget_refuses_before_network(settings, monkeypatch, preview):
    settings.INDIEWEB_SALMENTION_HISTORY_SCAN_LIMIT = 3
    settings.INDIEWEB_WEBMENTION_MAX_TARGETS_PER_SOURCE = 3
    settings.INDIEWEB_WEBMENTION_MAX_TARGETS_PER_HOST = 1
    WebmentionOutboundTarget.objects.bulk_create(
        [WebmentionOutboundTarget(source_url=SOURCE, target_url=f"https://same.example/{i}") for i in range(10)]
    )
    sender = WebmentionSender()
    discovery = Mock()
    monkeypatch.setattr(sender, "discover_endpoint", discovery)
    operation = sender.preview_salmention_resend_targets if preview else sender.resend_salmentions
    with pytest.raises(ValueError, match="history scan budget"):
        operation(SOURCE, "")
    discovery.assert_not_called()


@pytest.mark.django_db
@pytest.mark.parametrize("resend", [False, True])
def test_source_deadline_does_not_record_unattempted_targets(settings, monkeypatch, resend):
    settings.INDIEWEB_WEBMENTION_SOURCE_TOTAL_TIMEOUT_SECONDS = 5
    clock = [100.0]
    monkeypatch.setattr(senders.time, "monotonic", lambda: clock[0])
    sender = WebmentionSender()
    calls = []

    def discovery(target, **kwargs):
        calls.append(target)
        clock[0] += 3
        return "https://endpoint.example/"

    def send(*args, **kwargs):
        clock[0] += 1
        return {"success": True, "status_code": 202}

    monkeypatch.setattr(sender, "discover_endpoint", discovery)
    monkeypatch.setattr(sender, "send_webmention", send)
    targets = [f"https://t{i}.example/" for i in range(3)]
    html = "".join(f'<a href="{target}">link</a>' for target in targets)
    operation = sender.resend_salmentions if resend else sender.send_webmentions
    results = operation(SOURCE, html)
    assert results[0]["success"]
    assert all(result.get("unattempted") and result["error"] == "Source deadline exceeded" for result in results[1:])
    assert calls == targets[:2]
    assert list(WebmentionOutboundTarget.objects.values_list("target_url", flat=True)) == targets[:1]


@pytest.mark.django_db
@pytest.mark.parametrize("resend", [False, True])
@pytest.mark.parametrize(
    ("outcome", "deadline_outcome"),
    [
        ({"success": False, "status_code": 410, "error": "HTTP 410"}, False),
        ({"success": False, "status_code": None, "error": "ConnectError"}, False),
        ({"success": False, "status_code": None, "error": "HTTPTotalTimeoutExceeded"}, True),
        ({"success": False, "status_code": None, "error": "ReadTimeout"}, True),
    ],
)
def test_failure_finishing_after_deadline_keeps_genuine_outcome(
    settings, monkeypatch, resend, outcome, deadline_outcome
):
    settings.INDIEWEB_WEBMENTION_SOURCE_TOTAL_TIMEOUT_SECONDS = 5
    clock = [100.0]
    monkeypatch.setattr(senders.time, "monotonic", lambda: clock[0])
    sender = WebmentionSender()
    monkeypatch.setattr(sender, "discover_endpoint", lambda target, **kwargs: "https://endpoint.example/")

    def send(*args, **kwargs):
        clock[0] += 10
        return dict(outcome)

    monkeypatch.setattr(sender, "send_webmention", send)
    operation = sender.resend_salmentions if resend else sender.send_webmentions
    [result] = operation(SOURCE, '<a href="https://t.example/">link</a>')
    rows = WebmentionOutboundTarget.objects.filter(target_url="https://t.example/")
    if deadline_outcome:
        assert result["error"] == "Source deadline exceeded" and result["unattempted"] is False
        assert not rows.exists()
    else:
        assert result["status_code"] == outcome["status_code"] and result["error"] == outcome["error"]
        assert result["endpoint"] == "https://endpoint.example/"
        assert rows.get().consecutive_failures == 1


def test_remaining_source_budget_reaches_transport(monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(senders.time, "monotonic", lambda: clock[0])
    budgets = []

    def transport(client, method, url, **kwargs):
        budgets.append(kwargs["total_timeout"])
        clock[0] += 1
        return senders.RedirectedResponse(httpx.Response(200, request=httpx.Request(method, url)), url)

    monkeypatch.setattr(senders, "request_with_webmention_redirects", transport)
    monkeypatch.setattr(senders, "stream_with_safe_redirects", transport)
    with httpx.Client() as client:
        WebmentionSender().discover_endpoint("https://target.example/", client=client, deadline=102.5)
        WebmentionSender().send_webmention(
            SOURCE, "https://target.example/", "https://endpoint.example/", client=client, deadline=102.5
        )
    assert budgets == [2.5, 1.5, 0.5]


@pytest.mark.django_db(transaction=True)
def test_parallel_historical_resends_reserve_before_http(monkeypatch, concurrent_database):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier, Event

    from django.db import close_old_connections

    WebmentionOutboundTarget.objects.create(source_url=SOURCE, target_url="https://history.example/")
    barrier, entered, release = Barrier(2), Event(), Event()
    sends = []
    original = WebmentionSender._salmention_target_context

    def select(self, *args):
        result = original(self, *args)
        barrier.wait(timeout=10)
        return result

    def discover(self, target, **kwargs):
        entered.set()
        assert release.wait(10)
        return "https://endpoint.example/"

    def send(self, *args, **kwargs):
        sends.append(args)
        return {"success": True, "status_code": 202}

    monkeypatch.setattr(WebmentionSender, "_salmention_target_context", select)
    monkeypatch.setattr(WebmentionSender, "discover_endpoint", discover)
    monkeypatch.setattr(WebmentionSender, "send_webmention", send)

    def worker():
        close_old_connections()
        try:
            return WebmentionSender().resend_salmentions(SOURCE, "")
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(worker) for _ in range(2)]
        assert entered.wait(10)
        # The winning HTTP owner stays blocked until the other worker has skipped.
        from concurrent.futures import FIRST_COMPLETED, wait

        try:
            # Needs no timeout of its own: the owner gives up after ten seconds
            # and then fails the checks below.
            done, _ = wait(futures, return_when=FIRST_COMPLETED)
            assert len(done) == 1
            assert next(iter(done)).result()[0]["skip_reason"] in {"claimed", "history_changed"}
        finally:
            release.set()
        results = [future.result() for future in futures]
    assert len(sends) == 1
    assert sum(bool(result[0]["success"]) for result in results) == 1


@pytest.mark.django_db
@pytest.mark.parametrize("logging_fails", [False, True])
def test_delivery_error_survives_claim_cleanup_failure(monkeypatch, caplog, logging_fails):
    row = WebmentionOutboundTarget.objects.create(source_url=SOURCE, target_url="https://history.example/")
    sender = WebmentionSender()
    now = timezone.now()
    monkeypatch.setattr(senders.timezone, "now", lambda: now)
    delivery_error = RuntimeError("synthetic delivery failure")
    deliver = Mock(side_effect=delivery_error)
    release = Mock(side_effect=OSError("synthetic private cleanup detail"))
    monkeypatch.setattr(sender, "_deliver_source_target", deliver)
    monkeypatch.setattr(outbound_history, "_clear_claim", release)
    if logging_fails:
        monkeypatch.setattr(senders.logger, "warning", Mock(side_effect=OSError("synthetic log failure")))

    with pytest.raises(RuntimeError) as raised:
        sender.resend_salmentions(SOURCE, "")
    assert raised.value is delivery_error
    row.refresh_from_db()
    old_claim = row.resend_claim
    assert old_claim is not None
    assert release.call_args.args[0].pk == row.pk
    assert release.call_args.args[1] == old_claim
    assert row.last_attempted_at is None
    if not logging_fails:
        assert "Failed to release Salmention resend claim" in caplog.text
        assert "synthetic private cleanup detail" not in caplog.text

    _, skipped = outbound_history.claim_target(row, deadline=senders.time.monotonic() + 5)
    assert skipped is not None and skipped["skip_reason"] == "claimed"
    now = row.resend_claim_expires_at + timedelta(seconds=1)
    new_claim, skipped = outbound_history.claim_target(row, deadline=senders.time.monotonic() + 5)
    assert skipped is None and new_claim is not None and new_claim != old_claim


@pytest.mark.django_db
def test_unattempted_resend_survives_claim_cleanup_failure(monkeypatch, caplog):
    target = "https://history.example/"
    row = WebmentionOutboundTarget.objects.create(source_url=SOURCE, target_url=target)
    sender = WebmentionSender()
    outcome = {
        "target": target,
        "endpoint": None,
        "provenance": "history",
        "success": False,
        "status_code": None,
        "error": "Source deadline exceeded",
        "unattempted": True,
    }
    release = Mock(side_effect=OperationalError("synthetic private cleanup detail"))
    record = Mock()
    monkeypatch.setattr(sender, "_deliver_source_target", Mock(return_value=outcome))
    monkeypatch.setattr(outbound_history, "_clear_claim", release)
    monkeypatch.setattr(outbound_history, "_record_attempt", record)

    [result] = sender.resend_salmentions(SOURCE, "")

    assert result is outcome
    row.refresh_from_db()
    assert row.resend_claim is not None
    assert row.resend_claim_expires_at > timezone.now()
    release.assert_called_once_with(row, row.resend_claim)
    record.assert_not_called()
    assert row.last_attempted_at is None
    assert "Failed to release Salmention resend claim" in caplog.text
    assert "synthetic private cleanup detail" not in caplog.text


@pytest.mark.django_db
def test_expired_claim_recovery_fences_old_completion():
    row = WebmentionOutboundTarget.objects.create(source_url=SOURCE, target_url="https://history.example/")
    old, skipped = outbound_history.claim_target(row, deadline=senders.time.monotonic() + 5)
    assert skipped is None and old is not None
    WebmentionOutboundTarget.objects.filter(pk=row.pk).update(
        resend_claim_expires_at=timezone.now() - timedelta(seconds=1)
    )
    new, skipped = outbound_history.claim_target(row, deadline=senders.time.monotonic() + 5)
    assert skipped is None and new != old
    result = outbound_history._record_attempt(
        source_url=SOURCE,
        target_url=row.target_url,
        endpoint=None,
        result={"success": False},
        vouch_url=None,
        seen_in_source=False,
        sent=False,
        claim=old,
    )
    assert result is None
    row.refresh_from_db()
    assert row.resend_claim == new and row.consecutive_failures == 0
    result = outbound_history._record_attempt(
        source_url=SOURCE,
        target_url=row.target_url,
        endpoint="https://endpoint.example/",
        result={"success": True},
        vouch_url=None,
        seen_in_source=False,
        sent=True,
        claim=new,
    )
    assert result is not None
    assert result.last_success and result.resend_claim is None


@pytest.mark.django_db
def test_lease_expiring_during_write_reservation_cannot_settle(monkeypatch):
    row = WebmentionOutboundTarget.objects.create(source_url=SOURCE, target_url="https://history.example/")
    now = started = timezone.now()
    monkeypatch.setattr(senders.timezone, "now", lambda: now)
    claim, skipped = outbound_history.claim_target(row, deadline=senders.time.monotonic() + 5)
    assert claim is not None and skipped is None
    row.refresh_from_db()
    expiry = row.resend_claim_expires_at
    assert expiry is not None
    unchanged = WebmentionOutboundTarget.objects.values().get(pk=row.pk)
    reservation_waited = False

    def wait_for_writer(execute, sql, params, many, context):
        nonlocal now, reservation_waited
        if sql.startswith("UPDATE ") and not reservation_waited:
            # Simulate a writer holding the lock until expiry, after the
            # reservation SQL and any time parameters have been prepared.
            now = expiry
            reservation_waited = True
        return execute(sql, params, many, context)

    with connection.execute_wrapper(wait_for_writer):
        completed = outbound_history._record_attempt(
            source_url=SOURCE,
            target_url=row.target_url,
            endpoint="https://endpoint.example/",
            result={"success": True, "status_code": 202},
            vouch_url=None,
            seen_in_source=False,
            sent=True,
            attempt_started_at=started,
            claim=claim,
        )

    assert reservation_waited
    assert completed is None
    assert WebmentionOutboundTarget.objects.values().get(pk=row.pk) == unchanged


@pytest.mark.django_db(databases=["default", "other"])
@pytest.mark.parametrize("preview", [False, True])
def test_salmention_history_uses_writer_with_lagging_replica(settings, monkeypatch, preview):
    class HistoryRouter:
        def db_for_read(self, model, **hints):
            if model is WebmentionOutboundTarget:
                return "default"
            return None

        def db_for_write(self, model, **hints):
            if model is WebmentionOutboundTarget:
                return "default" if "instance" in hints else "other"
            return None

    settings.DATABASE_ROUTERS = [HistoryRouter()]
    current_url = "https://current.example/"
    history_url = "https://history.example/"
    writer = WebmentionOutboundTarget.objects.using("other")
    writer.bulk_create(
        [
            WebmentionOutboundTarget(source_url=SOURCE, target_url=current_url),
            WebmentionOutboundTarget(source_url=SOURCE, target_url=history_url),
        ]
    )

    sender = WebmentionSender()
    monkeypatch.setattr(sender, "discover_endpoint", Mock(return_value="https://endpoint.example/"))
    send = Mock(return_value={"success": True, "status_code": 202})
    monkeypatch.setattr(sender, "send_webmention", send)
    operation = sender.preview_salmention_resend_targets if preview else sender.resend_salmentions
    results = operation(SOURCE, f'<a href="{current_url}">link</a>')

    assert [(result["target"], result["provenance"]) for result in results] == [
        (current_url, "both"),
        (history_url, "history"),
    ]
    if preview:
        send.assert_not_called()
        assert writer.filter(last_attempted_at__isnull=True).count() == 2
    else:
        assert send.call_count == 2
        assert writer.filter(last_success=True, resend_claim__isnull=True).count() == 2
    assert not WebmentionOutboundTarget.objects.using("default").exists()
