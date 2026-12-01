WebSub Support
==============

Overview
--------

django-indieweb provides publisher-side WebSub helpers for Django applications
that own their own feeds or topic resources. It also provides a minimal
subscriber callback implementation for host applications that want to receive
hub deliveries for external topics. It does not run a WebSub hub.

This shape fits reusable Django apps: your project decides which pages or feeds
are WebSub topics, renders those resources, and calls django-indieweb helpers to
advertise hub discovery links and notify hubs after content changes.

WebSub publisher flow
---------------------

1. Configure one or more hub URLs with ``INDIEWEB_WEBSUB_HUBS`` or pass hub URLs
   explicitly to the helper you call.
2. Add WebSub discovery links to each topic response:

   - one ``rel="hub"`` link for each hub
   - exactly one ``rel="self"`` link for the canonical topic URL

3. Notify each hub after the topic changes.

Discovery in Templates
----------------------

Load ``websub_tags`` and place the generated links in the HTML ``head`` of the
topic page or feed template:

.. code-block:: django

   {% load websub_tags %}
   {% websub_link_tags "https://example.com/feed/" %}

With ``INDIEWEB_WEBSUB_HUBS = ("https://hub.example/",)`` this renders:

.. code-block:: html

   <link rel="hub" href="https://hub.example/">
   <link rel="self" href="https://example.com/feed/">

You can also pass hubs explicitly:

.. code-block:: django

   {% load websub_tags %}
   {% websub_link_tags "https://example.com/feed/" "https://hub.example/" %}

If no hub is configured or passed, the tag raises ``ValueError``. That prevents
a template from silently rendering an invalid WebSub publisher advertisement.

Discovery in HTTP Headers
-------------------------

Use ``add_websub_link_header()`` when you control the view response:

.. code-block:: python

   from django.http import HttpResponse
   from indieweb.websub import add_websub_link_header

   def feed(request):
       topic_url = request.build_absolute_uri("/feed/")
       response = HttpResponse(render_feed(), content_type="application/atom+xml")
       add_websub_link_header(response, topic_url)
       return response

The helper appends to an existing ``Link`` header if one is already present.
Use ``websub_link_header(topic_url)`` if you need the combined header value
without mutating a response.

Notifying Hubs
--------------

Call ``notify_hubs(topic_url)`` after publishing, updating, or deleting content
that changes a topic:

.. code-block:: python

   from indieweb.websub import notify_hubs

   results = notify_hubs("https://example.com/feed/")
   for result in results:
       if not result.success:
           logger.warning("WebSub notification failed: %s", result)

The helper sends ``application/x-www-form-urlencoded`` POST requests with
``hub.mode=publish`` and ``hub.url=<topic_url>`` to each configured hub. This is
the publisher notification shape documented by the WebSub Recommendation for
existing public hubs.

``notify_hubs()`` returns one result per attempted hub. Network failures and
non-2xx hub responses are captured in the result instead of being raised, so
host applications can log, retry, or ignore individual failures without
crashing their publish workflow. Configuration and validation errors, such as
malformed topic or hub URLs, raise ``ValueError`` before any network request is
made.

If a warning about a hub's request failure cannot be logged, the failed result
is still returned and the remaining hubs are notified in order.

When no hubs are configured or passed, ``notify_hubs()`` returns an empty list
without opening an HTTP client. The shared HTTP helper handles redirects for
both package-created and injected clients, and refuses redirects to a
different origin.

If an internally created client fails to close, ``notify_hubs()`` attempts to
log a warning and keeps the hub results available to callers. An exception
already raised during notification still propagates. Callers are responsible
for closing any client they supplied.

.. _websub-injected-client-warning:

.. warning::

   Leave ``client`` unset in production. When you pass an ``httpx.Client``
   instance, the project trusts the transport: DNS-based SSRF blocking and
   IP pinning are *not* applied to that client's requests. Injected clients
   are intended for tests and tightly controlled integrations only.

   This applies to every django-indieweb WebSub API that accepts an injected
   ``httpx.Client``, including ``notify_hubs()`` and
   ``request_websub_subscription()``. The source docstrings in
   ``src/indieweb/websub.py`` carry the same warning.

Hub responses are bounded to ``INDIEWEB_WEBSUB_HUB_RESPONSE_MAX_BYTES``
(default 256 KiB). Both ``notify_hubs()`` and ``request_websub_subscription()``
stream the response and surface oversized replies as a request failure rather
than buffering the payload: ``notify_hubs()`` returns the failure on the
``WebSubNotificationResult.error`` field for the hub, while
``request_websub_subscription()`` additionally persists it on the
subscription's ``last_request_error`` diagnostics. These fields hold the
exception class name for a request failure (``HTTPResponseTooLarge``,
``ConnectError``) and ``HTTP <status>; body <N> bytes, digest <hex>`` for a
non-2xx hub response, never the hub's body text (see :ref:`log-free-text`).

Set the value to ``None`` to disable the cap when your deployment already
enforces an equivalent limit. Malformed values, including an empty
environment variable that resolves to ``""``, are ignored with a warning and
the helper falls back to the 256 KiB default.

Management Command
------------------

You can notify hubs from a deployment hook, cron job, or manual operation:

.. code-block:: bash

   python manage.py notify_websub https://example.com/feed/

Pass hubs explicitly with repeated ``--hub`` options:

.. code-block:: bash

   python manage.py notify_websub https://example.com/feed/ \
       --hub https://hub.example/ \
       --hub https://backup.example/websub

The command exits with a Django ``CommandError`` for invalid URLs or when no
hub is configured. All hubs are attempted and every redacted result is
printed before any delivery error is raised. If any notification failed,
the command then raises ``CommandError`` (nonzero shell exit), including
partially successful batches. Successful empty-body 2xx responses still count
as successes. The command bases its output and exit status on the delivery
outcomes even if closing the notification client fails. If writing or flushing
stdout fails, the command raises ``CommandError`` with the number of accepted
and failed notifications from the completed batch.

Subscriber Lease Inspection
---------------------------

Subscriber lease maintenance is explicit and operator-driven. django-indieweb
does not run background renewal jobs and does not contact hubs unless your
application calls ``request_websub_subscription()`` itself.

Use ``websub_subscriptions`` to list active subscriptions whose confirmed
lease has expired or expires within a configurable renewal window:

.. code-block:: bash

   python manage.py websub_subscriptions
   python manage.py websub_subscriptions --renewal-window-hours 6

The command streams the subscription ID, status, ``lease_expires_at``, and
topic and hub URL descriptions. The header reports the observation time used
for every row. A lease expiring at or before that instant is marked expired.
By default, URL descriptions show the origin and path and omit userinfo,
query strings and fragments. With ``INDIEWEB_LOG_REDACTION = "redact"``, each
valid URL is shown as a stable keyed digest. URLs containing terminal controls
or invalid authorities are shown as ``[invalid URL]`` in either mode. Full URLs
remain available in authenticated admin/data surfaces. It selects only lease metadata
in chunks of 500 rows, ordered by lease expiry then primary key, without loading
secrets, callback tokens or delivery diagnostics. It does not send renewal or unsubscribe requests.
Applications that want to renew a listed subscription should make an explicit
call to ``request_websub_subscription()`` from their own operator workflow.
Use ``--renewal-window-hours 0`` to list expired subscriptions only. The window
must be finite and non-negative, and adding it to the current time must stay
within Python's datetime range (through year 9999). Invalid or overflowing
windows raise ``CommandError`` before any database query.

The same lease-inspection behavior is available through
``get_websub_expired_subscriptions()``, ``get_websub_renewal_candidates()``,
and ``summarize_websub_leases()`` in ``indieweb.websub``. The latter remains a
list-returning compatibility wrapper over ``iter_websub_lease_summaries()``,
which streams the same summaries and eagerly validates the window. These Python
APIs retain complete URLs for callers; apply the CLI's privacy policy when
rendering them in operator logs. Renewal candidates
include already-expired active subscriptions, so callers do not need to union
the candidate set with ``get_websub_expired_subscriptions()``.

Subscriber Flow
---------------

django-indieweb can keep host-level subscriber state in
``WebSubSubscription`` rows. A subscription is keyed by its hub URL, topic URL,
and an unguessable callback token. The callback endpoint is:

.. code-block:: text

   /indieweb/websub/<callback-token>/

Use ``request_websub_subscription()`` when your application explicitly decides
to subscribe or unsubscribe from a topic:

.. code-block:: python

   from indieweb.models import WebSubSubscription
   from indieweb.websub import request_websub_subscription

   result = request_websub_subscription(
       "https://source.example/feed",
       "https://hub.example/sub",
       callback_base_url="https://example.com/indieweb/websub",
       lease_seconds=86400,
       secret="shared-delivery-secret-32-bytes",
   )

   if result.success:
       # The hub accepted the request. It still needs to verify the callback.
       assert result.subscription.state == WebSubSubscription.STATE_PENDING_SUBSCRIBE

The helper sends WebSub-compatible form fields to the hub:
``hub.mode``, ``hub.callback``, ``hub.topic``, and optional
``hub.lease_seconds``/``hub.secret``. A ``2xx`` hub response records the
request and leaves the row pending until callback verification completes.
Network failures and non-``2xx`` responses are captured in the returned result
and on the subscription row. The helper saves the request failure before
logging it and returns the result even if the warning handler raises.

If the subscription is removed while the hub request is in flight, the row
stays absent. The result has ``success=False`` and
``error="WebSub subscription was removed during the request"``. Its
``subscription`` is the in-memory instance prepared for the request, and
``status_code`` holds the hub's HTTP status when a response was received.
A ``2xx`` status in this result means the hub accepted the request before
local finalization found the row missing.

Calling ``request_websub_subscription()`` for an already-active subscription is
a renewal request. The row stays ``active`` while verification is pending so
current deliveries remain accepted until the existing lease expires. If the
hub rejects a renewal request or the request fails, the row remains active and
keeps its current lease metadata. A stored ``hub.secret`` remains in effect
until the hub verifies the renewal. If you pass a new ``secret`` value, it is
staged and only replaces the current delivery secret after successful
``subscribe`` verification; rejected or failed renewal requests keep the
previously stored secret. Omit ``secret`` on renewal when you want to keep the
current delivery secret and clear any earlier unverified staged secret.
Secrets must be non-empty, at least 20 bytes when UTF-8 encoded, and at most
200 bytes when UTF-8 encoded. Stored active and pending secrets are encrypted
at rest.

Set ``mode=WebSubSubscription.MODE_UNSUBSCRIBE`` to ask the hub to cancel an
existing subscription. Unknown subscriptions are rejected before any network
request is made. Preparation uses the subscription's routed write database
and reserves the SQLite writer before reading the row. Preparation commits
before the hub POST, allowing a verification callback on another connection
to see the pending request.

Call this helper with autocommit enabled on the routed write database. It
raises ``RuntimeError`` before changing subscription state or contacting the
hub if that database is already in a transaction. In a view that uses
``ATOMIC_REQUESTS``, schedule the call with
``transaction.on_commit(..., using=write_alias)`` and consume the hub result
inside the callback. If the view needs the result synchronously, call from
outside the transaction, for instance from a view marked
``@transaction.non_atomic_requests(using=write_alias)``.

``request_websub_subscription()`` also accepts an optional ``client`` keyword
for tests and tightly controlled integrations. See the injected-client warning
under :ref:`WebSub publisher client safety warning
<websub-injected-client-warning>`; production callers should leave it unset so
DNS-based SSRF blocking and IP pinning apply.

Callback Verification
---------------------

The callback ``GET`` accepts WebSub verification requests only when the token,
``hub.mode``, and ``hub.topic`` match a pending subscription row. Accepted
verification requests echo ``hub.challenge`` with HTTP ``200``.

For ``subscribe`` verification, django-indieweb marks the row ``active``,
records ``hub.lease_seconds`` when supplied by the hub, and computes
``lease_expires_at``. Confirmed lease durations are clamped to
``INDIEWEB_WEBSUB_MIN_LEASE_SECONDS`` and
``INDIEWEB_WEBSUB_MAX_LEASE_SECONDS`` (defaults: 300 seconds and 30 days).
Both bounds are themselves clamped to a range of 60 seconds to 90 days.
An out-of-range value is pulled to the nearest in-range value. If a value
cannot be parsed as a positive integer, verification uses its default. If the
resulting bounds are reversed, verification uses both defaults. These
configuration warnings are best effort. The bounds are computed without
logging, and each warning is logged before the verification transaction in its
own atomic block on the subscription's write database. Verification still
applies the clamped or default bounds if a logging handler fails, also when its
database write on that database fails or fails at the commit of the warning's
own block. Inside a host transaction, a handler write on another database, or
one whose deferred constraint is only checked at the host transaction's commit,
is outside this guarantee: such writes belong to the host's transactions, and
their failures surface there as for any other write in them.

For ``unsubscribe`` verification, it marks the row ``unsubscribed`` and clears
active lease fields. Missing, mismatched, or out-of-state verification
requests are rejected with HTTP ``404`` (the WebSub "not confirmed" answer)
and do not mutate the row. An unknown callback token gets the same ``404``, so
the response does not reveal whether a token exists.

The callback also accepts WebSub denial callbacks with ``hub.mode=denied``
and a matching ``hub.topic``. ``hub.challenge`` is not required for denial.
The optional ``hub.reason`` value is not stored as text: ``last_denial_reason``
records its length and keyed digest (``hub.reason 21 bytes, digest ...``, see
:ref:`log-free-text`), and the callback returns ``204 No Content``. A denied
initial subscribe request moves the row to ``denied`` and clears pending
lease/secret staging. A denied renewal for an already-active subscription
keeps the row ``active``, preserves the current lease and secret, and clears
only the staged renewal state. A denied pending unsubscribe request restores
the row to ``active`` and clears only the pending unsubscribe state,
preserving the current lease metadata so deliveries can continue. Denials
without a matching pending request return HTTP ``404`` and do not mutate the
row.

All callback responses carry private, no-store cache directives and
``Referrer-Policy: no-referrer``, including successful verification challenges,
denial acknowledgements, unknown/stale capability refusals and rate-limit
refusals. Shared caches must not reuse a challenge response in place of the
current subscription checks, or expose the capability-bearing callback URL
through a referrer. Status codes and challenge bodies retain their WebSub
semantics.

Verification and denial callbacks are serialized per subscription.
``confirm_websub_verification`` and ``record_websub_denial`` open a
transaction, reload the row with ``select_for_update()`` and decide on that
stored row, never on the instance the caller loaded earlier. The pending mode,
the state, the renewal lease ratchet and the staged secret therefore always
come from the committed row, and unsaved changes on the passed instance are
discarded. The first callback for a pending request wins. A later, stale
callback finds no matching pending request, is rejected with HTTP ``404`` and
changes nothing: a late denial cannot demote a subscription that was just
confirmed, a late confirmation cannot revive a denied one, and a duplicate
renewal confirmation cannot replace the lease that the first one stored. A
callback for a row deleted in the meantime is rejected the same way. With
several databases, the transaction, the locked reload and the save all use the
database the subscription is written to (``router.db_for_write``).

PostgreSQL and MySQL/MariaDB serialize transitions with row locks. On SQLite,
these transitions reserve the writer before reloading the row (a no-op update
of ``modified``), since ``select_for_update()`` alone does not lock rows.
Normal database lock timeouts still apply; hubs can retry a failed request.

Content Distribution
--------------------

The callback ``POST`` accepts deliveries for active subscriptions only. A known
``lease_expires_at`` must be strictly later than the admission time; an expired
active row returns ``404`` without accepting a digest or invoking host code.
Legacy rows without a known expiry retain state-based eligibility. A denied
renewal keeps the previous lease deadline; operators must arrange renewal.

After body-size and content-type checks, the callback reloads the subscription
on its write database under the same short transaction that validates the
current signature/topic and accepts the replay digest. A secret rotation or
unsubscribe committed before that reload governs the decision. Changes after
acceptance do not revoke work already admitted. Subscription and replay rows
must be routed to the same database. The endpoint opts out of ``ATOMIC_REQUESTS``
for every configured database alias (including aliases added after import) so
its explicit transaction commits before a hook or enqueue callable runs; hosts
must not wrap the endpoint in another transaction.

The callback records latest-delivery metadata including content type, byte size, SHA-256
digest, status code, delivery time, signature algorithm, and the latest
accepted delivery digest. Each accepted delivery is recorded as a
``WebSubAcceptedDelivery`` row used for replay detection; each recorded
delivery attempt also creates a ``WebSubDeliveryAttempt`` row with the same
bounded metadata for operator diagnostics. The subscription summary and attempt
are written atomically on the subscription's routed write database; an attempt
write failure rolls back the summary too. A failed call can leave the passed
Python instance modified in memory; refresh it before reuse. This diagnostic
transaction is separate from the accepted-delivery replay ledger and does not
change callback response/failure handling. Duplicate bodies matching any
retained accepted digest within the replay window are rejected with HTTP
``409`` for 300 seconds by default, so a captured payload A is rejected even
after a different legitimate payload B has been accepted in between. Set
``INDIEWEB_WEBSUB_DELIVERY_REPLAY_WINDOW_SECONDS`` to tune or disable the
window and ``INDIEWEB_WEBSUB_DELIVERY_REPLAY_HISTORY_MAX`` to bound the
history (default 64 entries; the oldest row is evicted once the cap is
reached). Set ``INDIEWEB_WEBSUB_DELIVERY_REPLAY_HISTORY_MAX`` to ``0`` to
disable count-based eviction entirely; pruning is then purely time-based by
the replay window. The default cap of 64 suits most subscriptions, but a
high-volume topic that receives more than 64 distinct delivery bodies inside
the configured replay window can evict older accepted digests before the
window closes — leaving room for an attacker who has captured one of those
bodies to replay it. Signed deployments that retain every accepted body for
the full window should set the cap to ``0``. Entries older than the replay
window are pruned on every accepted delivery regardless of the cap. django-indieweb deliberately does not parse feeds or persist
delivered content; host applications own those semantics.

Replay detection is atomic. The ``WebSubAcceptedDelivery`` table carries a
unique constraint on ``(subscription, body_digest)``; the callback wraps the
prune-and-insert step in ``transaction.atomic()`` with an inner savepoint
around ``create()`` so two concurrent identical deliveries cannot both
record an acceptance, regardless of whether the database backend supports
``SELECT FOR UPDATE``. The losing concurrent delivery sees the same HTTP
``409`` response as a sequential replay.

Migration ``0026_drop_recent_accepted_delivery_digests`` drops the old
``WebSubSubscription.recent_accepted_delivery_digests`` JSON column without
copying its digests into ``WebSubAcceptedDelivery`` rows, and migration
``0025_websubaccepteddelivery`` creates that table empty. No released version
wrote the JSON column: WebSub support and migrations ``0016`` to ``0026``
first shipped together in 0.6.0, so upgrading from 0.5.x or any 0.6 release
loses no replay history. Only a deployment that ran an unreleased development
snapshot with migration ``0022`` but not ``0025`` had digests in that column.
For such a deployment, a hub that retries an already-accepted delivery within
the replay window (default 300 seconds) right after the migrations run is
accepted again. Run the migrations during a quiet period, or wait one replay
window after stopping deliveries before migrating.

Subscribe with a strong ``hub.secret`` whenever possible. Deliveries for rows
with a stored secret must include a valid SHA-256-or-stronger HMAC signature.
``X-Hub-Signature-256`` is preferred over legacy ``X-Hub-Signature`` when both
are present. Legacy ``sha1`` signatures are rejected by default; enable
``INDIEWEB_WEBSUB_ALLOW_SHA1_SIGNATURES`` only for hubs that cannot send
SHA-256. Deliveries for rows without a stored secret are rejected by default
(``INDIEWEB_WEBSUB_REQUIRE_SIGNED_DELIVERIES = True``); set it to ``False`` only
if you accept unauthenticated content for those rows.

Delivery ``POST`` requests must also carry a ``Link`` header containing
``rel="self"`` for the subscribed topic URL. This default
(``INDIEWEB_WEBSUB_REQUIRE_TOPIC_LINK = True``) follows WebSub's topic-binding
guidance and rejects misrouted shared-hub deliveries before host hooks or
enqueue callables run. Disable it only for a non-conforming hub that you trust
to route callback deliveries correctly.

Configure ``INDIEWEB_WEBSUB_DELIVERY_HOOK`` to receive accepted deliveries:

.. code-block:: python

   # myapp/websub.py
   def process_delivery(*, subscription_id, hub_url, topic_url, body, headers):
       enqueue_feed_processing.delay(subscription_id, body)

.. code-block:: python

   # settings.py
   INDIEWEB_WEBSUB_DELIVERY_HOOK = "myapp.websub.process_delivery"

The hook is called with keyword arguments ``subscription_id``, ``hub_url``,
``topic_url``, raw ``body`` bytes, and request ``headers``. When the hook
signature advertises a ``body_digest`` keyword argument or accepts
``**kwargs``, the SHA-256 hex digest of the delivery body is also passed as
``body_digest``. Explicit parameters must be positional-or-keyword or keyword-only;
a positional-only or ``*body_digest`` parameter uses the legacy call. Decorated
callables follow the signature exposed by ``inspect.signature``.
Hook failures are logged, recorded on the subscription row,
and returned as HTTP ``500`` so the hub can retry. When no hook is configured,
accepted deliveries return ``204 No Content`` after metadata is recorded.

Idempotency contract
~~~~~~~~~~~~~~~~~~~~

Hooks are invoked at-most-once per accepted delivery digest within the
configured replay window. The replay-check and acceptance gate is atomic:
the ``WebSubAcceptedDelivery`` row is created inside a transaction, and the
hook is dispatched only after that transaction commits. A crash between
the commit and hook execution leaves an accepted-and-recorded delivery whose
hook may not have run; on retry the unique-constraint conflict returns the
same HTTP ``409`` replay response, and the hook is *not* re-invoked. This
trades exactly-once delivery for at-most-once-per-digest hook invocation in
exchange for eliminating duplicate side effects.

Hooks should be idempotent. The optional ``body_digest`` keyword argument is
the recommended idempotency key for host-side dedupe: hosts that opt in by
declaring it in the hook signature receive a stable per-body identifier they
can carry into queue payloads or downstream side-effect tracking. Operators
who require at-least-once host-side processing should make their hook a
queue producer (cheap, idempotent on the host side) rather than the
side-effecting work directly so the queue worker can retry safely.

Host-Owned Delivery Workflows
-----------------------------

The delivery hook is intended to hand work to your application quickly. Keep
feed parsing, entry persistence, retry policy, and queue configuration in host
code so the WebSub callback path remains small and hub retries stay meaningful.

The tested examples in ``examples/websub_workflows.py`` are copy-and-adapt
host code. They show a hook shaped for ``INDIEWEB_WEBSUB_DELIVERY_HOOK`` that
builds a compact queue payload:

.. code-block:: python

   # myapp/websub_workflows.py
   from examples.websub_workflows import queue_websub_delivery
   from myapp.tasks import websub_delivery_queue

   def process_delivery(*, subscription_id, hub_url, topic_url, body, headers):
       queue_websub_delivery(
           subscription_id=subscription_id,
           hub_url=hub_url,
           topic_url=topic_url,
           body=body,
           headers=headers,
           queue=websub_delivery_queue,
       )

.. code-block:: python

   # settings.py
   INDIEWEB_WEBSUB_DELIVERY_HOOK = "myapp.websub_workflows.process_delivery"

The queue adapter only needs an ``enqueue_websub_delivery(payload)`` method.
That method can call Celery, RQ, a database-backed job table, or another
host-owned worker system. django-indieweb does not import those packages,
create queues, start workers, or retry deliveries itself.

Worker code can later load the subscription metadata and delegate the raw feed
body to your parser and persistence layer:

.. code-block:: python

   from examples.websub_workflows import process_queued_websub_delivery
   from myapp.feeds import feed_delivery_processor

   def process_websub_delivery_task(payload):
       result = process_queued_websub_delivery(
           payload,
           processor=feed_delivery_processor,
       )
       if not result.processed:
           logger.info("Skipped WebSub delivery: %s", result.error)

The processor owns feed parsing and storage. It might use ``feedparser``,
``xml.etree.ElementTree``, a Microformats parser, or a custom reader pipeline,
but those choices stay in the host application. django-indieweb records bounded
delivery metadata and passes raw bytes to the hook; it does not store delivery
bodies or parsed feed entries.

Explicit Lease Renewal
----------------------

Lease renewal is also host-owned. The examples include
``renew_websub_candidates()`` as a pattern for a management command, cron job,
Celery beat task, or manual operator action:

.. code-block:: python

   from datetime import timedelta

   from examples.websub_workflows import renew_websub_candidates

   attempts = renew_websub_candidates(
       callback_base_url="https://example.com/indieweb/websub",
       within=timedelta(hours=24),
       lease_seconds=86400,
       secret_for_subscription=lambda subscription: None,
   )
   for attempt in attempts:
       if not attempt.success:
           logger.warning("WebSub renewal failed: %s", attempt)

The helper selects rows with ``get_websub_renewal_candidates()`` and calls
``request_websub_subscription()`` for each candidate. That means it sends hub
network requests only when your host job explicitly invokes it. The optional
``secret_for_subscription`` callable is where your application can keep,
rotate, or remove delivery secrets according to operator policy.

.. _websub-delivery-attempt-retention:

Delivery Attempt Retention
--------------------------

Callback deliveries write one ``WebSubDeliveryAttempt`` row, accepted or
rejected, except opaque ``404`` refusals for unavailable subscriptions. The rows are metadata-only diagnostics, but nothing removes them, so
a noisy hub or a leaked callback URL can grow the table without bound. Prune
them with the ``prune_websub_delivery_attempts`` management command:

.. code-block:: bash

   # Report the cutoff and the number of matching rows; delete nothing
   python manage.py prune_websub_delivery_attempts --days 90 --dry-run

   # Delete attempts received more than 90 days ago
   python manage.py prune_websub_delivery_attempts --days 90

``--days`` defaults to ``INDIEWEB_WEBSUB_DELIVERY_ATTEMPT_RETENTION_DAYS``.
Without either, or with a value that is not a positive integer, the command
exits with an error and deletes nothing. The cutoff is the current time minus
the retention days; an attempt received exactly at the cutoff is kept. The
retention must keep the cutoff within Python's datetime range (year 1 or
later), so the maximum whole-day retention depends on the reference date.
Out-of-range values raise ``ValueError`` in the helper or ``CommandError``
in the command before any query or deletion, including in dry-run mode. Rows
are deleted in primary-key batches (``--batch-size``, default 1000) until none
is left, so a single run drains a large backlog without one unbounded
``DELETE``. On SQLite, the command checks for expired attempts before
reserving a writer for each batch. An empty check takes no write reservation.
The batch is selected again inside the write transaction after a positive
check. The command prints the cutoff and the number of delivery attempts
it deleted or, with ``--dry-run``, would delete. Django still cascades deletions
to related host records according to their model definitions. The deleted
counts in command receipts, API results and errors include only attempt rows.
If a database error follows committed deletions, the command exits with an
error that reports how many deletions committed before the failure. A batch
counts as committed as soon as its transaction commits. When an ``on_commit``
callback that a delete signal handler registered raises any exception after its
batch commits, the command also exits with an error that reports the committed
count (possibly zero, when concurrent deletes removed the batch's rows first).
An exception other than a database error raised before the current batch
commits, for example from a delete signal handler, carries no count: the
command turns a ``ValueError`` into a plain ``CommandError`` and lets any other
exception propagate, even when earlier batches committed.
A retry processes the remaining expired attempts.
If writing or flushing the receipt fails, the command raises ``CommandError``
with the retention cutoff and the number of committed deletions. When the
caller owns the transaction, the error reports the count pending the caller's
commit. In dry-run mode, the error reports how many rows matched.

django-indieweb does not schedule the command and never deletes attempts on
its own. Run it from your scheduler, for example daily from cron:

.. code-block:: text

   15 3 * * * cd /srv/site && python manage.py prune_websub_delivery_attempts

Host code can call ``indieweb.websub.prune_websub_delivery_attempts()``
directly; it takes ``retention_days``, ``now``, ``batch_size`` and ``dry_run``
and returns the cutoff with the ``matched`` and ``deleted`` counts. The result's
``committed`` flag is true for an apply run that committed its own batches. With
``USE_TZ=True``, pass a timezone-aware ``now`` or omit it to use Django's
current time. A naive ``now`` raises ``ValueError`` before any database query,
including in dry-run mode. With ``USE_TZ=False``, naive reference times are
accepted. With database routers, it counts, selects and deletes on the write
database of ``WebSubDeliveryAttempt``, so a lagging read replica cannot
influence a run. In autocommit mode on that database, a database error after
committed deletions or an exception from a host ``on_commit`` callback after a
batch commits raises ``WebSubDeliveryAttemptPruneError`` with the committed
count in ``deleted`` and the original exception as its cause. Inside a host
transaction, the host controls the commit and receives its callback errors.
The older ``examples.websub_workflows.prune_websub_delivery_attempts()``
example still works for hosts that keep the retention window in their own code.

Pruning is independent of replay protection. ``WebSubAcceptedDelivery`` rows,
which reject replayed bodies, are bounded separately by
``INDIEWEB_WEBSUB_DELIVERY_REPLAY_WINDOW_SECONDS`` and
``INDIEWEB_WEBSUB_DELIVERY_REPLAY_HISTORY_MAX`` during delivery handling, and
this command never touches them. It also leaves subscriptions and their
``last_delivery_*`` summary fields unchanged, so the latest delivery status
stays visible after its attempt row is pruned.

Delivery diagnostics write only diagnostic columns, so a callback holding an old
subscription instance cannot restore credentials after a secret/key rotation.
Summary and attempt writes remain atomic on the subscription's routed write
database. Every attempt is retained; latest-delivery and latest-accepted
summaries advance independently only for a strictly newer observation timestamp.
An older attempt finishing later (or an equal timestamp) cannot replace a newer
summary. Rejections never clear the last accepted delivery. Diagnostic recording
does not re-encrypt secrets under a new primary key. During key rotation,
keep fallback keys until subscriptions have been saved through renewal or
callback verification under the new primary, as described below.

Signed Deliveries
-----------------

If a subscription was initiated with ``hub.secret``, the callback requires a
valid HMAC signature before accepting delivery. It supports
``X-Hub-Signature-256`` and ``X-Hub-Signature`` headers with SHA-256 or
stronger digest labels by default. ``X-Hub-Signature-256`` only carries
``sha256=``; any other label in that header is ignored. ``sha1`` is accepted
only in ``X-Hub-Signature`` and only when
``INDIEWEB_WEBSUB_ALLOW_SHA1_SIGNATURES`` is enabled. When multiple supported
signatures are present, the strongest supplied algorithm must validate.
Uppercase and lowercase hexadecimal digits are equivalent in the digest.
Missing, malformed, unsupported, or mismatched signatures return HTTP ``403``
and are recorded without invoking the host hook.

Signed deliveries are required by default: a delivery for a subscription
without a stored secret returns ``403`` and is recorded as
``invalid signature``. ``request_websub_subscription()`` logs a warning when a
subscribe request has no ``secret`` and none is stored, and the admin's
"Signed deliveries" column and filter list such subscriptions. To migrate an
unsigned subscription, subscribe again with a secret; it is used once the hub
verifies the request. To keep accepting unsigned deliveries instead (for
example from a hub reachable only over plain HTTP, which never receives a
``hub.secret``), set ``INDIEWEB_WEBSUB_REQUIRE_SIGNED_DELIVERIES = False``; the
``indieweb.W001`` system check then warns while a delivery hook or queue is
configured. The setting accepts Python booleans. Malformed values trigger
``indieweb.E005`` and keep signatures required.
Empty secrets, secrets shorter than 20 bytes, and secrets longer than 200
bytes when UTF-8 encoded are rejected before a subscription request is sent to
the hub.

Security and Compatibility Notes
--------------------------------

WebSub is server-to-server. Prefer HTTPS topic and hub URLs, and avoid leaking
private or draft topic URLs to public hubs. Subscriber callback URLs include an
unguessable token and should be served over HTTPS. django-indieweb performs no
WebSub network calls unless your application explicitly calls
``notify_hubs()``, runs ``notify_websub``, or calls
``request_websub_subscription()``.

``request_websub_subscription()`` and ``notify_hubs()`` validate that hub and
topic values are syntactically valid ``http`` or ``https`` URLs. Hub network
requests use the shared outbound HTTP safety checks: loopback, private,
link-local, multicast, reserved, metadata-service, and other non-global IP
destinations are rejected after DNS resolution. The publisher resolves and
pins the initial hub and each allowed redirect once per request hop.
Each connection is pinned to the resolved IP literal while the original ``Host``
header and TLS SNI are preserved, so a DNS rebinding hub host cannot resolve
to a public address during validation and a private address during the connect.
Treat hub URLs as trusted operator configuration and do not build them from
request data or user-editable templates.

The subscriber callback is CSRF-exempt because hubs are server-to-server
senders. It is not included in django-indieweb's opt-in CORS mixin; browsers do
not need cross-origin access to this callback. The optional
``websub_callback`` rate-limit key can be configured with
``INDIEWEB_RATE_LIMITS``.

The callback checks an oversized or negative decimal ``Content-Length`` before
reading the request body. It compares significant ASCII digits to the cap
without converting the header to an integer, so leading zeroes and Python's
integer digit limit do not affect the check. The callback then applies
``INDIEWEB_WEBSUB_DELIVERY_MAX_BYTES`` to the body that is actually read.
Production deployments should also set a tight Django
``DATA_UPLOAD_MAX_MEMORY_SIZE`` and matching proxy/CDN body-size limit. Keep
``INDIEWEB_WEBSUB_DELIVERY_HOOK`` small and enqueue accepted deliveries for
host-owned workers when feed parsing or persistence is non-trivial.

Raw ``hub.secret`` values are encrypted at rest with key material derived from
Django's ``SECRET_KEY``. To rotate ``SECRET_KEY`` without re-subscribing every
feed, list the previous value in ``SECRET_KEY_FALLBACKS``: WebSub secret
decryption tries the primary key first and then each fallback in declaration
order, mirroring how Django itself handles cookie signing and password hashing
across rotations. New encryption always uses the primary key. Every real save of a
``WebSubSubscription`` row also passively re-encrypts a fallback-bound
ciphertext under the primary, so subscriptions migrate to the new key on the
next save — including renewals that omit ``secret`` and lease/state
bookkeeping saves that go through nonempty ``update_fields``. An explicitly
empty ``update_fields`` (list, tuple or set) is a no-op: it neither changes
in-memory ciphertext nor writes secrets or ``modified``. Such calls do not
advance key rotation. The locked delivery-diagnostic path also does not rotate
secrets. Keep the old value in
``SECRET_KEY_FALLBACKS`` until every active subscription has been saved at
least once under the new primary (any successful renewal or callback
verification triggers a save); once removed, ciphertexts still bound to the
old key can no longer be decrypted. The reverse
``0021_encrypt_websub_secrets`` migration also tries the primary key and each
fallback. If any nonempty encrypted secret (including a pending secret) cannot
be recovered, rollback raises a value-free error before narrowing the columns
and leaves stored values unchanged. Restore the required keys before retrying.

Migration ``0021`` authenticates values starting with ``fernet$`` using the
primary and configured fallback keys before recognizing them as existing
ciphertext. A legacy shared secret that merely starts with this prefix is
encrypted in full, including the prefix; rollback restores its exact text.
Empty active and pending secrets remain empty. Configure all required fallback
keys before running or retrying this migration so genuine ciphertext can be
recognized.

This correction does not rerun migration ``0021`` for databases that already
applied it. If an earlier migration left a known literal-prefix secret
unreadable, recover the original value from a trusted source and explicitly
stage it through the subscription workflow (``request_websub_subscription``
with ``secret=...``), then complete hub verification. The existing lease uses
its old active secret until confirmation. If the original is unavailable,
subscribe with a new shared secret. Do not strip the prefix or reinterpret
unreadable stored ciphertext as plaintext: it may instead need a missing key.
No automatic rewrite of already migrated rows is performed.

django-indieweb does not auto-discover feeds, auto-subscribe to arbitrary
topics, renew leases in the background, parse delivered feeds, create calendar
or post models, or run a WebSub hub. Publisher helper APIs retain their
per-hub result contract; the ``notify_websub``
command reports failed batches with a nonzero exit as described above.

Request validation and budgets
------------------------------

Subscriber requests validate timeout, lease, secret transport and callback
configuration before committing pending state. Invalid configuration raises
``ValueError`` without changing subscriptions or contacting the hub. This also
applies to a secret submitted to an HTTP hub: earlier versions returned a
failure result and recorded the rejection instead.
``INDIEWEB_WEBSUB_TIMEOUT`` must be finite, positive and at most 86,400 seconds. It also supplies the
shared HTTP helper's total budget per hub, across redirects and streamed body
chunks, for both subscription and publication requests. The budget is checked
when HTTPX yields control; it does not interrupt a socket read. Inactivity
timeouts remain in effect. An expired hub does not prevent notifying later hubs.
Malformed signature digests (including non-ASCII, nonhexadecimal or wrong-length
values) return ``403``. The strongest supplied supported algorithm must still
validate, even when weaker signatures are valid.

Outgoing request results own a unique pending generation. A late error cannot
undo callback verification or a newer staged request; a late HTTP success cannot
replace a newer request's diagnostics. A request that fails after its own
callback verified it still records its failure diagnostics. Preparation locks the current subscription
row, and completion uses a conditional database update. Network I/O runs outside
these transactions. Apply migrations before using this behavior.

If a new hub request fails while an earlier request still awaits verification,
the subscriber restores the earlier pending mode and its staged lease and
secret data. The original callback can still complete verification, and
the latest request diagnostics record the failure. Only an earlier request
whose hub POST completed is restored. Preparing a request clears
``last_request_at`` until that request completes, so an overlapping retry that
is still in flight is never restored. With two or more overlapping retries,
a failed retry therefore cannot restore an earlier accepted request. When that
failure clears the pending mode, the earlier callback is refused, as it was
before this restore existed. While a newer retry still has a matching pending
verification, the shared callback token lets any callback for that mode
complete it against the newer retry's staged lease and secret. Lease values changed while the failed
request was in flight, for example by an admin save, are kept. A legacy pending
state with no matching verification mode settles to ``denied`` on a failed
request.

Replay transactions and multiple databases
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``accept_websub_delivery`` resolves the replay model's write database once with
Django's router and the subscription instance as a hint. Expiry pruning, insert,
count maintenance, and both atomic/savepoint boundaries use that same alias.
A duplicate insert does not poison an enclosing transaction on that database;
a later failure rolls back pruning and insertion together. Count caps remain
best-effort under concurrent distinct deliveries. The deprecated
``delivery_is_replay`` helper reads the same write database, including when
ordinary reads use a replica. Use ``accept_websub_delivery`` for atomic
replay checking and acceptance.

Malformed restored ciphertext
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

An encrypted-prefixed secret with malformed or non-ASCII ciphertext raises
``WebSubSecretDecryptionError`` on access. Delivery validation returns ``403``
with the fixed ``secret decryption failed`` diagnostic. Passive saves retain
unrecoverable active and pending ciphertext exactly; admin displays only whether
a secret is configured. Restore the appropriate key or explicitly replace the
secret through the normal subscription workflow. No secret value is logged.

Numeric request arguments
~~~~~~~~~~~~~~~~~~~~~~~~~

Subscription requests and hub notifications require a finite timeout greater
than zero and at most 86,400 seconds (one day). Numeric strings are accepted;
booleans, non-finite values and conversion overflow raise ``ValueError`` before
pending subscription state or network requests are created. Lease/count helpers accept integers and integer strings, rejecting booleans and
floats (including fractional values). Requested leases and replay window/history
counts must fit the range through 2,147,483,647. Confirmed hub leases and operator
lease bounds retain the documented clamping to the supported lease range. Optional empty/``None`` values retain their
existing default semantics; lease values must be positive and replay-window
counts may be zero. Configured invalid limits retain their documented fallback.

Pinned HTTPS authority
~~~~~~~~~~~~~~~~~~~~~~

The safe HTTP request helpers connect to the admitted public IP while setting
``Host`` and HTTPS ``extensions["sni_hostname"]`` from the validated URL authority.
A supplied conflicting Host or SNI value is replaced on every redirect hop.
Other transport extensions are preserved, and the caller's argument mappings
are left intact. SNI excludes the port and Host includes non-default ports.
Package-managed clients open a fresh connection per request. A custom
transport used with pinning must either do the same or isolate reuse by
logical origin and pinned destination.

Subscription admin edits
------------------------

The change form includes a signed baseline of editable values and request
generation (no secrets). A POST locks/reloads the current subscription on its
write database until validation and saving finish; SQLite reserves its writer
before reading. Unchanged submitted fields retain current values, and saves
write only deliberately edited fields plus the modification timestamp. Callback
secrets, request generations and delivery diagnostics cannot be restored from a
stale form. Concurrent edits of the same field, or lease/state edits following a
changed lease/state/request generation, return a form error: reload and retry.
Unrelated URL or requested-lease edits can proceed after a renewal. Old forms
without a valid signed baseline must also be reloaded. Creating subscriptions
continues to use the ordinary add form.

Maintenance work limits
-----------------------

Delivery HMAC verification hashes the body once for each admitted strongest
algorithm, then compares candidate digests using constant-time comparisons.
Multiple signatures and strongest-algorithm/no-downgrade behavior are unchanged.

``prune_websub_delivery_attempts(batch_size=...)`` treats the positive requested
batch size as an upper bound, additionally capped at 1,000 and the selected
write connection's public ``features.max_query_params`` capability when set.
Every select/delete batch is transactional. SQLite reserves the writer before
selecting attempt IDs. Delivery imports can commit between batches, and each
batch keeps a valid read snapshot. A failed batch rolls back while previous
batches remain committed (unless enclosed in a host transaction).
Retrying drains the remaining expired attempts. The cutoff, dry-run count,
subscription summaries and replay rows are unchanged.

Replay integrity and Link target grammar
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

An insert integrity error is classified as a duplicate only if the matching
accepted digest still exists inside the replay window on the selected write
database after savepoint rollback. Other storage integrity failures propagate;
they do not authorize delivery hooks. Count retention reads the first row beyond
the cap in newest-first order (accepted time, then primary key as tie-breaker)
and deletes it and every older row, so large history caps neither expand into
one SQL parameter per retained row nor need a ``LIMIT`` inside an ``IN``
subquery (which MySQL and MariaDB reject). The time cutoff is inclusive:
only rows strictly older than the window are removed.

Topic Link parsing preserves commas and semicolons inside angle-bracket URL
targets and delimiters inside quoted parameters. Unbalanced or nested target
delimiters are rejected. The ``rel=self`` target must still match the subscribed
topic exactly; no URL normalization or topic-policy relaxation is applied.
