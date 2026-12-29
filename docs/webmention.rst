===========
Webmentions
===========

Webmention is a W3C recommendation that enables cross-site conversations. When you link to someone else's content, you can send them a webmention to notify them. Similarly, when others link to your content, they can send you webmentions that you can display as comments, likes, or reposts.

Features
========

* **Receiving webmentions**: Accept and validate incoming webmentions
* **Sending webmentions**: Automatically discover and notify linked sites
* **Microformats2 parsing**: Extract semantic content from webmentions
* **Spam protection**: Pluggable spam checker interface
* **Display templates**: Show webmentions as comments, likes, and reposts
* **Management commands**: Send webmentions from the command line

Quick Start
===========

Receiving needs Django's sites framework: ``django.contrib.sites`` in
``INSTALLED_APPS``, a ``SITE_ID``, and the domain of that site set to your own.
A new site starts as ``example.com``, and Webmentions for any other domain than
the configured one are refused.

1. Add the webmention endpoint to your base template:

.. code-block:: django

    {% load webmention_tags %}
    <head>
        {% webmention_endpoint_link %}
    </head>

2. Display webmentions on your pages:

.. code-block:: django

    {% load webmention_tags %}

    {% show_webmentions request.build_absolute_uri %}

3. Send webmentions when you publish content:

.. code-block:: bash

    python manage.py send_webmentions https://mysite.com/new-post/

Configuration
=============

Add these settings to your Django settings:

.. code-block:: python

    # Optional: Spam checker (unset means no spam classification)
    INDIEWEB_SPAM_CHECKER = 'indieweb.interfaces.NoOpSpamChecker'

    # Optional: Queue incoming Webmention processing outside the request path
    INDIEWEB_WEBMENTION_ENQUEUE = 'myproject.webmention_config.enqueue_webmention'

    # Optional: Verify submitted Vouch URLs from approved voucher domains
    INDIEWEB_WEBMENTION_VOUCH_TRUSTED_DOMAINS = ('trusted.example',)

    # Optional: Use custom receiver-side Vouch trust logic
    INDIEWEB_WEBMENTION_VOUCH_TRUST_POLICY = 'myproject.webmention_config.trust_vouch'

    # Optional: Tune explicit Salmention resend policy
    INDIEWEB_SALMENTION_RESEND_COOLDOWN_SECONDS = 86400
    INDIEWEB_SALMENTION_SUCCESS_CUTOFF_SECONDS = 2592000
    INDIEWEB_SALMENTION_MAX_CONSECUTIVE_FAILURES = 5

``INDIEWEB_URL_RESOLVER`` and ``INDIEWEB_COMMENT_ADAPTER`` appeared in older
versions of this guide, but django-indieweb never reads them: the package does
not map targets to content objects or create comments. Projects that keep such
a setting own it themselves and load it from their own code. It can be removed
from settings when no project code reads it.

Implementing URL Resolution
===========================

``indieweb.interfaces.URLResolver`` is an optional base class for project code
that maps Webmention target URLs to content objects, for example in a
``webmention_received`` signal receiver. django-indieweb does not call it.

.. code-block:: python

    # myproject/webmention_config.py
    from typing import Any
    from urllib.parse import urlparse

    from indieweb.interfaces import URLResolver
    from myapp.models import BlogPost

    class MyURLResolver(URLResolver):
        def resolve(self, target_url: str) -> Any | None:
            """Resolve a URL to a content object."""
            parsed = urlparse(target_url)
            path = parsed.path

            # Example: match /blog/post-slug/
            if path.startswith('/blog/'):
                slug = path.strip('/').split('/')[-1]
                try:
                    return BlogPost.objects.get(slug=slug)
                except BlogPost.DoesNotExist:
                    pass

            return None

        def get_absolute_url(self, content_object: Any) -> str:
            """Get the absolute URL for a content object."""
            if hasattr(content_object, 'get_absolute_url'):
                return content_object.get_absolute_url()
            return ''

Implementing Spam Protection
============================

Create a custom spam checker:

.. code-block:: python

    # myproject/webmention_config.py (append below the resolver, or use separately)
    from typing import Any

    from indieweb.interfaces import SpamChecker
    from indieweb.models import Webmention

    class MySpamChecker(SpamChecker):
        def check(self, webmention: Webmention) -> dict[str, Any]:
            """Check if a webmention is spam."""
            # Implement your spam detection logic
            spam_keywords = ['casino', 'viagra', 'lottery']
            content_lower = webmention.content.lower()

            is_spam = any(kw in content_lower for kw in spam_keywords)

            return {
                'is_spam': is_spam,
                'confidence': 0.9 if is_spam else 0.1,
                'details': 'Keyword-based detection'
            }

To use this checker, set
``INDIEWEB_SPAM_CHECKER = 'myproject.webmention_config.MySpamChecker'``.

After copying the classes into ``myproject/webmention_config.py`` and adapting
the model lookup, check that Django can import and instantiate them locally:

.. code-block:: bash

    python manage.py shell -c "from django.utils.module_loading import import_string; from django.conf import settings; print(import_string('myproject.webmention_config.MyURLResolver')()); print(import_string(settings.INDIEWEB_SPAM_CHECKER)())"

The resolver is imported by its dotted path because django-indieweb has no
resolver setting; the spam checker is read from ``INDIEWEB_SPAM_CHECKER``.
This checks adapter loading, not the accuracy of your URL or spam policy. The
resolver above illustrates path-to-slug mapping; keep your receiver's target
host validation enabled and adapt the lookup to your routes. The keyword
checker is only an example policy, not comprehensive spam protection.

Spam checker safety contract
----------------------------

``INDIEWEB_SPAM_CHECKER`` is imported with ``import_string`` and its ``check()``
method runs in-process, inside Webmention processing, after the source was
fetched and parsed and before the result is stored. The ``webmention`` it
receives carries attacker-controlled data: the source URL, author fields and
content parsed from a remote page. The package's outbound safeguards (SSRF
checks, address pinning, size and time limits, parse isolation) cover only the
package's own requests; a spam checker inherits none of them. A spam checker
must therefore:

* not fetch URLs from the Webmention itself (source, author or photo URLs, or
  links in the content). If it must make outbound requests, call a fixed,
  operator-configured service, and set strict timeouts and response size
  limits. Use ``indieweb.http_client.validate_safe_http_url()`` and
  ``request_with_safe_redirects()`` if a remote URL is unavoidable;
* never pass Webmention data to a shell, ``eval``/``exec``, a template engine,
  raw SQL, or a filesystem path;
* return quickly and return a mapping with a required ``is_spam`` value that
  is exactly ``True`` or ``False``. Strings, integers, missing decisions and
  non-mapping results are rejected. Optional ``confidence`` must be a finite
  integer or float between 0 and 1 inclusive; booleans are rejected. Other
  JSON-serializable metadata (for example ``details``) without NUL characters
  or unpaired UTF-16 surrogates in keys or strings (PostgreSQL ``jsonb`` cannot
  store either) is retained;
* treat the data as untrusted in its own logs: log URLs through
  ``indieweb.log_redaction.safe_url()`` or ``redact_url()``, exceptions by
  class name, and remote text through ``text_fingerprint()`` (see
  :ref:`log-free-text`).

No configured checker (``INDIEWEB_SPAM_CHECKER`` unset, ``None`` or the empty
string) means no spam classification. A configured policy is loaded afresh on
each processing attempt. Import or construction failures, an unusable checker,
or malformed results mark the Webmention ``failed`` and clear ``verified_at``.
They never publish a verified result or emit ``webmention_received``. The
processor logs a fixed diagnostic without policy exception text or results.
An exception raised by ``check()`` also fails processing through the existing
"unexpected error" outcome.

Failure preserves previously stored parsed content, spam diagnostics, source
snapshots and nested responses; a new row receives none of those values from
the failed attempt. Correct the configuration or checker result, then explicitly
reprocess the same source/target pair (or call ``process_queued_webmention(pk)``
for a worker retry). No automatic retry is scheduled. A successful retry can
verify the existing row and emit its normal post-commit notification.

Receiving and Queued Processing
===============================

By default, ``POST /indieweb/webmention/`` preserves the historical synchronous
behavior: after validating ``source`` and ``target``, it calls
``WebmentionProcessor.process_webmention()`` in the request path and returns
``201 Created`` with a ``Location`` header pointing to the status endpoint.

A page cannot mention itself. If ``source`` and ``target`` name the same page,
the answer is ``400`` and nothing is stored, queued or fetched. A fragment, one
trailing slash, ``www.``, ``http`` instead of ``https`` and the spelling of
percent escapes make no difference; the query string does. Other pages of the
same site stay valid sources.

The same holds after redirects: if ``source`` redirects to the target page, for
example because the page was renamed, processing ends with the status
``failed``. This also applies when a mention that was verified before is
received again.

For production deployments that use a task queue, set
``INDIEWEB_WEBMENTION_ENQUEUE`` to a dotted path for a callable with this
contract:

.. code-block:: python

    def enqueue_webmention(webmention_id: int) -> None:
        ...

When this setting is configured, the receive endpoint still performs the
normal form validation, URL validation, and configured Django ``Site`` domain
check before any persistence or enqueueing happens. For a valid request, it
creates or reuses the ``Webmention`` row for the submitted ``source`` and
``target`` pair, calls the configured enqueue hook with that row's primary key,
and returns ``202 Accepted`` with a ``Location`` header pointing to
``/indieweb/webmention/<status-token>/``. The request path does not fetch the
source URL, parse microformats2, run spam checks, or send
``webmention_received``; those steps remain owned by ``WebmentionProcessor``
in the worker process.

Queue integrations should call ``process_queued_webmention()`` from the worker:

.. code-block:: python

    # myproject/webmention_config.py
    from myproject.tasks import process_webmention_task

    def enqueue_webmention(webmention_id: int) -> None:
        process_webmention_task.delay(webmention_id)

.. code-block:: python

    # myproject/tasks.py
    from indieweb.processors import process_queued_webmention

    def process_webmention_task(webmention_id: int) -> None:
        process_queued_webmention(webmention_id)

``process_queued_webmention(webmention_id)`` loads and processes the existing
row by primary key. If the row is missing at lookup or is deleted before
settlement, it raises ``Webmention.DoesNotExist`` so the queue's retry or
failure policy can decide what to do. A row created for the same source and
target afterward needs its own processing job.

If ``INDIEWEB_WEBMENTION_ENQUEUE`` cannot be imported, is not callable, or the
callable raises, the receive endpoint returns HTTP ``500`` and does not fall
back to inline processing. This fail-closed behavior avoids claiming a
Webmention was queued when processing cannot be scheduled. Missing parameters,
malformed URLs, JSON bodies, pages that mention themselves, and targets outside
the configured ``Site`` domain still return HTTP ``400`` before the enqueue hook is loaded or called.
Import and non-callable configuration failures happen before a row is persisted.
If the callable itself raises, the ``Webmention`` row has already been created
or reused and remains ``pending``; operators should rely on their queue retry
path or manual cleanup to reconcile those rows.

Receive Endpoint Rate Limits
----------------------------

Configure the ``webmention`` key in ``INDIEWEB_RATE_LIMITS`` to bound requests
per client and HTTP method (see :doc:`configuration`). A rule of 60 requests
per 300 seconds uses a fixed window starting at the client's first request.
Continued requests do not extend it, including with Django's file-based cache;
a sender is admitted again when the deadline passes. HTTP 429 responses carry
``Retry-After`` for the remaining window, rounded up and at least 1 second.
Counts are best-effort: simultaneous requests can undercount because cache
reads and writes are non-atomic. Exact counts require an atomic shared-cache
limiter. Proxy-aware client selection remains opt-in through
``INDIEWEB_RATE_LIMIT_TRUSTED_PROXY_HOPS``.

Receive-Side Network and Resource Limits
----------------------------------------

Incoming ``source``, ``target``, and optional ``vouch`` values must be absolute
``http`` or ``https`` URLs. Source and Vouch fetches use the shared outbound
HTTP safety checks: loopback, private, link-local, multicast, reserved,
metadata-service, and other non-global IP destinations are rejected after DNS
resolution and again after each redirect. Redirects remain bounded. The
shared HTTP layer also pins each connection to the resolved IP address while
preserving the original ``Host`` header and TLS SNI, so a DNS rebinding host
that resolves to a public address during validation and to a private address
during the connect cannot bypass the safety check.

Receive-side source and Vouch fetches also have a total time budget,
``INDIEWEB_WEBMENTION_FETCH_TOTAL_TIMEOUT_SECONDS`` (default 15 seconds), so a
source that sends its body a few bytes at a time is cut off. The budget is a
check between the steps of a fetch, not a hard limit on how long a worker can
be held: see :ref:`webmention-fetch-total-timeout` for what it covers and what
it does not.

.. _webmention-injected-client-warning:

.. warning::

   Leave ``client`` unset in production. When you pass an ``httpx.Client``
   instance, the project trusts the transport: DNS-based SSRF blocking and
   IP pinning are *not* applied to that client's requests. Injected clients
   are intended for tests and tightly controlled integrations only.

   This applies to every django-indieweb API that accepts an injected
   ``httpx.Client``, including ``WebmentionProcessor(client=...)``,
   ``process_queued_webmention(..., client=...)``,
   ``WebmentionSender.discover_endpoint``,
   ``WebmentionSender.send_webmention``, and
   ``WebmentionSender.fetch_content``. Source-side docstrings in
   ``src/indieweb/processors.py`` and ``src/indieweb/senders.py`` carry the
   same warning.

Synchronous receiving is still available for compatibility, but production
deployments should use ``INDIEWEB_WEBMENTION_ENQUEUE`` so source fetching,
target-link verification, microformats parsing, spam checks, Vouch checks,
snapshot persistence, and nested response persistence happen in a worker
instead of the public request path.

Fetched source and Vouch responses are streamed and capped by
``INDIEWEB_WEBMENTION_FETCH_MAX_BYTES`` while identity body chunks are read.
Guarded fetches request identity encoding and refuse compressed responses before
reading or decoding them; see :ref:`guarded-http-encoding` for compatibility and
allocation limits.
Oversized responses mark the Webmention ``failed`` and are not stored as
source snapshots. Nested response extraction is bounded by
``INDIEWEB_WEBMENTION_NESTED_RESPONSE_MAX_DEPTH`` and
``INDIEWEB_WEBMENTION_NESTED_RESPONSE_MAX_CANDIDATES``; mentioning-entry
search is bounded by ``INDIEWEB_WEBMENTION_SEARCH_MAX_ITEMS``. Pair these
application limits with endpoint rate limits, worker time limits, and
deployment-level request/body limits. Parsing of the fetched documents is
bounded separately; see :ref:`webmention-isolated-parsing`.

Receiver fetch/storage byte caps, nested depth/candidate/search counts, and sender
byte/fanout/failure counts accept positive integral numbers or integer strings. Booleans, fractions, nonfinite and malformed values use the documented
default. Only settings documented with ``None`` as a disabling value accept it.
Salmention integer timers also fall back to defaults when they cannot fit in a
Python ``timedelta``.

Unexpected source collection errors log only a fixed diagnostic category
(``transport error`` or ``unexpected error``), never exception text or traceback.
Source URLs use the existing ``INDIEWEB_LOG_REDACTION`` policy; select ``redact``
to replace URLs with correlation digests.

.. _webmention-isolated-parsing:

Isolated Parsing of Fetched Documents
-------------------------------------

A fetched source or Vouch document is untrusted, and what it costs to parse is
not bounded by its size: a few hundred bytes of nested microformats can expand
into gigabytes of parse result, and the HTML5 tree construction itself can need
minutes of CPU time for a small document. django-indieweb therefore does not
parse fetched HTML in the process that received the Webmention. Target-link
verification, microformats parsing (``mf2py`` with its ``html5lib`` tree
builder, unchanged), sanitization of the content that is stored, and Vouch
link verification run in a short-lived child process, ``python -m indieweb.webmention_parse_worker``, one per fetched
document, with these limits:

* memory: ``INDIEWEB_WEBMENTION_PARSE_MEMORY_BYTES`` (``RLIMIT_AS`` and
  ``RLIMIT_DATA``; see the platform note below);
* CPU time: ``INDIEWEB_WEBMENTION_PARSE_CPU_SECONDS`` (``RLIMIT_CPU``);
* wall-clock time: ``INDIEWEB_WEBMENTION_PARSE_WALL_SECONDS`` covers request
  encoding, worker launch and execution, and receipt decoding, starting
  after slot acquisition;
* result size: ``INDIEWEB_WEBMENTION_PARSE_MAX_RESULT_BYTES`` (checked by the
  child, by the kernel as ``RLIMIT_FSIZE``, and by the receiving process
  against both the file size and the bytes read before decoding);
* stored size: ``INDIEWEB_WEBMENTION_MAX_STORED_BYTES`` for the parsed data
  that would be written to the database.

When any limit is hit, or the child fails in any other way, the Webmention is
marked ``failed`` and the log has a warning ``source too expensive to process
(<reason>)``. Nothing parsed from that document is stored, and an earlier
verified snapshot of the same source is left as it was. The receive endpoint
answers as for any other processed Webmention; it never returns details of the
failure.

At most ``INDIEWEB_WEBMENTION_PARSE_MAX_CONCURRENT`` children (default 2,
integer range 1–64) run concurrently across threads and processes on one host.
A receive waits up to ``INDIEWEB_WEBMENTION_PARSE_SLOT_WAIT_SECONDS`` (default 1 second)
for a slot. Configuration is admitted before filesystem work: booleans,
strings, floats and integers outside 1–64 use the default of 2. Directory setup,
every scanned slot and the final acquired slot are charged to one monotonic
wait budget; an expired attempt starts no child. Exhaustion raises
``WebmentionParseCapacityError`` with reason
``parse capacity`` without changing stored state. Synchronous receives return
HTTP 503 with ``Retry-After: 1``. Queued hosts should retry the exception using
their task backend's policy. Slots use POSIX advisory file locks. After the
worker finishes, cleanup attempts to close both the slot and lock-directory
descriptors even if one close fails. A close error preserves any existing
parser rejection or reports ``parse capacity unavailable`` after a successful
parse. The child inherits its slot lock, so a receiver crash keeps that slot
occupied until the child exits. Capacity is unavailable on platforms without
POSIX file locks, even if OS resource limits are disabled.

``INDIEWEB_WEBMENTION_PARSE_LOCK_DIR`` optionally selects a private directory
owned by the application user (mode 0700). Each slot must be a regular file
owned by that user, with exactly mode 0600 and a single hard link. Slots are
opened without following symlinks and nonblocking; suspicious objects are
refused without changing their permissions or contents. After acquiring a
lock, admission rechecks the named directory and slot against the open
descriptors, including private permissions, ownership, type and link count.
A replaced directory or slot is refused as ``parse capacity unavailable``;
all descriptors close without starting a worker. This is an admission-time
fence, not permission to replace live locks: keep names intact for the entire
worker lifetime. The process umask must retain owner read/write bits (for example, 0077). The default is a directory in the
system temporary directory, scoped by user ID and a digest of ``SECRET_KEY``.
All workers must share that directory and the same concurrency setting;
set an explicit shared directory for different ``TMPDIR`` or private temporary
namespaces. Keep
lock files in place while workers run; deleting them defeats coordination.
Separate containers or hosts need queue-level limits as well. A queue
(``INDIEWEB_WEBMENTION_ENQUEUE``) and ``INDIEWEB_RATE_LIMITS`` remain useful to
bound incoming work. Starting a child costs a few hundred milliseconds.

Platform notes:

* **Linux:** all limits are enforced by the kernel.
* **macOS:** the kernel refuses the memory limits. The child then watches its
  own peak resident set size and exits when it is over the limit. This is a
  backstop that can overshoot: the daemon Python thread runs only between
  interpreter switches, so a long C call holding the GIL can delay its next
  check. It samples peak RSS every 20 milliseconds and exits only above the
  configured limit. CPU, parent-enforced wall-clock and size limits are
  enforced as on Linux. Use macOS for development, not for a public receiver.
* **Windows** and other platforms without POSIX ``fcntl`` locks: parsing is
  rejected even when ``INDIEWEB_WEBMENTION_PARSE_REQUIRE_OS_LIMITS=False``.

When OS limit setup fails and ``INDIEWEB_WEBMENTION_PARSE_REQUIRE_OS_LIMITS``
is explicitly ``False``, the child uses the same RSS watchdog if the
``resource`` module is available. The default policy rejects the document
before parsing when required OS limits cannot be applied.

The child is started with ``subprocess``, so it also works inside daemonic
worker processes that cannot use ``multiprocessing``. Set
``INDIEWEB_WEBMENTION_PARSE_PYTHON`` if ``sys.executable`` is not a Python
interpreter in your deployment.

This isolation covers documents fetched while *receiving* a Webmention and
HTML passed to ``indieweb.h_card.parse_h_card()``. H-card extraction shares
these limits and admission slots; refusal raises ``invalid_h_card`` validation
errors. The private helpers ``WebmentionProcessor._verify_target_link()`` and
``_content_links_to_target()`` parse in the calling process; use them only for
HTML you trust. Stored ``content_html`` is sanitized again when it is
displayed; that input is bounded by ``INDIEWEB_WEBMENTION_MAX_STORED_BYTES``.

Source Link Verification
------------------------

Receive-side verification requires the fetched source HTML to contain a
rendered ``href`` that matches the submitted target URL under django-indieweb's
conservative canonical URL matching policy. HTML comments do not count as
source links, and neither do links inside these non-rendered ancestors:

* ``<template>`` and ``<noscript>``;
* ``<svg>`` and ``<math>`` foreign content, including ``<foreignObject>``;
* ``<iframe>``, ``<textarea>``, ``<title>``, ``<script>`` and ``<style>``,
  whose content a browser treats as text, not markup;
* the metadata part of ``<head>``: an ``<a>`` written in ``<head>`` among (or
  before) its ``<base>``, ``<link>``, ``<meta>``, ``<noscript>``,
  ``<script>``, ``<style>``, ``<template>`` and ``<title>`` children.

The source is parsed with Python's ``html.parser``, which does not build the
implied elements a browser does: when a page omits ``</head>``, the rest of the
document ends up inside ``<head>``. A browser ends the head at the first
element that is not metadata, so django-indieweb does the same: the first child
of ``<head>`` that is neither metadata nor ``<a>`` (``<body>``, ``<p>``,
``<div>``, ``<article>``, ...) ends the head, and it and every later child count
as rendered. A browser would also move an ``<a>`` written in the head into the
body; such links are rejected anyway, because a link placed among the page
metadata is not a visible mention the author meant to make. A page that omits
both ``</head>`` and the ``<body>`` start tag and whose first content after the
metadata is a bare ``<a>`` therefore does not verify through that link.

After building the HTML tree, target and Vouch checks walk it in document
order and stop at the first matching rendered link.

The list is kept short on purpose: CSS-hidden content and the ``hidden``
attribute are not checked, because deciding what CSS hides needs a browser,
and the narrower list rejects fewer legitimate mentions.

Microformats URL properties such as ``in-reply-to``, ``like-of``,
``repost-of``, ``bookmark-of``, and ``mention-of`` can still identify the
mentioning ``h-entry`` after the page-level source link has been verified.
Plain-text URL tokens in ``content.value`` are not accepted as standalone
source-link proof; content matching needs a rendered link in ``content.html``.

Vouch Support
=============

Vouch is a backwards-compatible Webmention extension for spam and moderation
signals. A sender may include an optional third form parameter, ``vouch``,
whose value is an ``http`` or ``https`` URL on a site the receiver trusts. The
voucher page should link to the source page's domain. That link must be a
rendered ``<a href>`` under the same rules as a source link (see
`Source Link Verification`_): a link in ``<head>``, ``<svg>``, ``<math>``,
``<template>``, ``<noscript>`` and the other listed places does not count.

django-indieweb accepts ``vouch`` on incoming Webmention POSTs, validates it as
a URL when present, and stores it on ``Webmention.vouch_url`` for processor and
admin use. Public status endpoint responses do not expose stored Vouch URLs or
Vouch verification timestamps. Missing ``vouch`` values do not affect ordinary
Webmentions unless ``INDIEWEB_WEBMENTION_VOUCH_REQUIRED`` is enabled.

The default Webmention status response at
``/indieweb/webmention/<status-token>/`` echoes the stored ``source`` and
``target`` URLs along with ``status`` and (when verified) ``verified_at``.
That shape is intended as token-holder diagnostics so the original sender can
confirm which URL pair the row records. For deployments where a leaked status
URL must not reveal the stored URL pair, set
``INDIEWEB_WEBMENTION_STATUS_PUBLIC = True`` to restrict the response body to
``status`` and ``verified_at``; see :doc:`configuration` for details.

Queued receiving preserves the async boundary: the request path validates and
stores the optional ``vouch`` URL, calls the configured enqueue hook, and
returns ``202`` without fetching the source or voucher URL. Voucher fetching
and verification happen only in ``WebmentionProcessor`` or the worker helper
that calls it.

Repeat submissions preserve any currently verified Vouch URL and timestamp,
even when verification commits after submission lookup or during source fetching.
A replacement may supersede verified metadata only when that exact replacement
URL has successfully verified; source outcome freshness alone is insufficient.

By default, submitted Vouch URLs are stored but not enforced. To verify
submitted vouchers with the built-in domain allowlist policy, configure
``INDIEWEB_WEBMENTION_VOUCH_TRUSTED_DOMAINS``:

.. code-block:: python

    INDIEWEB_WEBMENTION_VOUCH_TRUSTED_DOMAINS = ("trusted.example", "events.example")

When verification is enabled and a Webmention includes ``vouch``,
django-indieweb checks that the submitted voucher URL is on the configured
Django ``Site`` domain or one of the trusted domains, fetches the voucher URL
with the same bounded redirect policy used for Webmention source fetches,
requires the final voucher URL to remain on a trusted domain, requires an HTTP
``200`` ``text/html`` response, and verifies that the voucher page contains an
HTTP(S) HTML ``href`` whose domain matches the source URL's domain. A failed
Vouch check marks the Webmention ``failed`` without clearing previously parsed
fields.

For deployments that need a richer receiver-side trust model, configure
``INDIEWEB_WEBMENTION_VOUCH_TRUST_POLICY`` with a dotted path to a callable:

.. code-block:: python

    def trust_vouch(
        *,
        webmention,
        source_url: str,
        target_url: str,
        vouch_url: str,
        final_vouch_url: str | None = None,
    ) -> bool:
        ...

When a policy is configured, it owns Vouch URL trust decisions and the domain
allowlist is not applied by django-indieweb. The processor calls the policy
before fetching the voucher with ``final_vouch_url=None`` and again after
allowed redirects with ``final_vouch_url`` set to the final URL; both calls
must return a truthy value. Import failures, non-callable policy values, and
policy exceptions fail closed. The policy is evaluated only in
``WebmentionProcessor`` or queued worker paths, never in the async receive
request path.

Set ``INDIEWEB_WEBMENTION_VOUCH_REQUIRED = True`` to require a verifiable
voucher for incoming Webmentions. When this is enabled, a Webmention with no
stored ``vouch`` is marked ``failed`` by the processor. The endpoint still
validates and queues quickly; required-mode failures happen in processor-owned
logic. If required mode is enabled without a trust policy or trusted domains,
submitted vouchers fail closed; most deployments should configure one of those
trust sources before requiring Vouch.

Outgoing Webmentions can include Vouch metadata explicitly:

.. code-block:: python

    from indieweb.senders import WebmentionSender

    sender = WebmentionSender()
    sender.send_webmention(
        "https://mysite.com/post",
        "https://example.com/article",
        "https://example.com/webmention",
        vouch="https://trusted.example/vouch-for-mysite",
    )

The ``send_webmentions`` management command also accepts ``--vouch`` to include
the same voucher URL with each delivered Webmention.

``WebmentionSender.send_webmentions()`` and Salmention resend/preview workflows
bound outbound fanout before endpoint discovery starts. By default they attempt
at most 50 external targets per source page and at most 5 targets per
destination host (``INDIEWEB_WEBMENTION_MAX_TARGETS_PER_SOURCE`` and
``INDIEWEB_WEBMENTION_MAX_TARGETS_PER_HOST``). This keeps multi-author or
user-influenced content from turning one source page into an unbounded outbound
HTTP amplifier, including later ``resend_salmentions()`` re-fanout cycles.
Trusted-author deployments can raise these caps or set either value to
``None`` when an external queue supplies equivalent throttling.
Endpoint discovery also caps decoded ``HEAD`` responses at 64 KiB
(``INDIEWEB_WEBMENTION_HEAD_MAX_BYTES``) before confirming with ``GET`` discovery.

``WebmentionSender`` methods such as ``discover_endpoint``,
``send_webmention``, and ``fetch_content`` accept an optional ``client``
keyword for tests and tightly controlled integrations. See the injected-client
warning under :ref:`Receive-Side Network and Resource Limits
<webmention-injected-client-warning>`; production callers should leave it
unset so DNS-based SSRF blocking and IP pinning apply.

Salmention Support Status
=========================

Salmention is a Webmention extension for propagating downstream replies and
other interactions upstream. For example, if Bob replies to Alice and later
displays Carol's reply to Bob, Bob's site can resend a Webmention to Alice so
Alice can re-check Bob's page and display Carol's nested response.

django-indieweb now stores processor-owned source snapshots and stable nested
child response rows for successfully verified incoming ``Webmention`` sources,
and the bundled ``show_webmentions`` template tag renders verified children
inline under verified parent replies. Duplicate submissions for the same
``source``/``target`` pair still reprocess the existing ``Webmention`` row.
During that verified reprocessing, the processor compares the current nested
response identities with the previous stored source snapshot before overwriting
it, creates or updates child rows for stable nested ``h-entry`` responses, and
marks children that disappeared from the latest verified source as missing.

This does **not** mean fully automatic Salmention support is implemented.
django-indieweb does not automatically infer when a host application has
incorporated a downstream response into an original permalink. Host
applications and operators still trigger outbound Salmention resends
explicitly.

Outbound Salmention sender support now has package-managed outbound target
history and an explicit sender API. The protocol expects a site to resend
Webmentions to everything the original post previously sent Webmentions to
after a newly received response has been incorporated into that original post's
permalink. Ordinary ``WebmentionSender.send_webmentions()`` calls record
outbound target history by default while still sending only links found in the
current source page. Host applications can call
``WebmentionSender.resend_salmentions()`` after they update the rendered source
permalink to notify the union of current links and previously recorded targets.
Operators can trigger the same sender workflow with
``python manage.py send_webmentions SOURCE --salmention-resend``.

Source snapshots and child response storage are always owned by verified
processor/worker processing, bundled nested rendering is part of the default
``show_webmentions`` template path, and outbound target-history storage plus
sender and management-command resend support are package behavior. Host
applications and operators still own the explicit signal that a source
permalink changed and should use the sender API or the management command
rather than expecting automatic receive-side resends.

Salmention resend policy has operator-tunable settings for historical-only
targets: ``INDIEWEB_SALMENTION_RESEND_COOLDOWN_SECONDS`` defaults to ``86400``,
``INDIEWEB_SALMENTION_SUCCESS_CUTOFF_SECONDS`` defaults to ``2592000`` (30
days), and ``INDIEWEB_SALMENTION_MAX_CONSECUTIVE_FAILURES`` defaults to ``5``.
Set ``INDIEWEB_SALMENTION_SUCCESS_CUTOFF_SECONDS = None`` to disable the
successful-target cutoff.

Outbound Target Tracking
------------------------

Outbound Salmention support uses a hybrid ownership model: django-indieweb owns
durable outbound Webmention target-history storage, while the host application
owns source rendering and the signal that an accepted downstream response has
actually changed an original permalink.

Target history lives in the django-indieweb-managed
``WebmentionOutboundTarget`` model. Each row represents one original source URL
and one target URL that django-indieweb can use as outbound delivery history
for that source. The row is history for resend decisions, not a received
Webmention and not a nested response. It is therefore separate from
``Webmention``, ``WebmentionSourceSnapshot``, and
``WebmentionNestedResponse``.

The persisted fields are:

* ``source_url``: the original post permalink whose outbound Webmentions were
  sent.
* ``target_url``: the exact target URL that was previously sent a Webmention.
  Rows should be unique by ``source_url`` and ``target_url`` so repeated sends
  update history instead of widening the resend set.
* ``endpoint_url`` and ``endpoint_discovered_at``: the last endpoint discovered
  for that target, retained for diagnostics only. Resend workflows must
  rediscover the endpoint before delivery because Webmention update sends need
  current endpoint discovery.
* ``first_sent_at`` and ``last_sent_at``: timestamps for the first and latest
  outbound attempt.
* ``last_attempted_at``: timestamp for the latest policy-relevant resend or
  delivery attempt, including no-endpoint outcomes where no Webmention POST was
  made.
* ``last_status_code``, ``last_success``, and ``last_error``: the latest
  delivery outcome in the same spirit as ``WebmentionSender`` result
  dictionaries.
* ``consecutive_failures``: failure count used by the Salmention historical
  resend drop policy. Successful deliveries reset this counter.
* ``last_vouch_url``: the voucher URL used on the latest attempt, blank when no
  Vouch URL was sent.
* ``last_seen_in_source_at``: the last time the target was discovered in the
  current source content. This is diagnostic and may support future retention
  or cleanup policy; resend workflows must still determine current versus
  historical provenance by extracting links from the latest source content at
  resend time.

The outbound history schema stores the exact absolute HTTP(S) ``source_url``
and ``target_url`` strings used for delivery and uniqueness. It does not
silently apply the receive-side target matching canonicalization policy to
those keys, because outgoing Webmention updates are sent with the specific
source and target URLs supplied by the host application. Host applications
should pass stable canonical public permalinks for source URLs so one post's
history is not fragmented across variants.

An implementation may later add detailed attempt rows, final redirected
endpoint URLs, or retry metadata, but those are not required for the first
resend-capable slice. The history set used for Salmention resends should be
bounded to rows for the same ``source_url`` plus current links extracted from
that source. It should not send to unrelated URLs from other posts or arbitrary
operator-provided historical lists. A future import or migration helper could
explicitly record older targets for a source, but no such backfill tool is
required for the first resend-capable implementation.

Ordinary sends populate and refresh target history by default. The default
behavior of ``WebmentionSender.send_webmentions(source_url, html_content=None,
vouch_url=None, record_history=True)`` still returns per-target delivery
dictionaries with the ordinary ``success``, ``status_code``, ``target``,
``endpoint``, and optional ``error`` keys, and it still sends only current
external absolute HTTP(S) links. Relative URLs, same-domain URLs, and targets
without a discovered endpoint do not produce ordinary send results or outbound
history rows. A target that could not be reached is different: it produces a
failed result with ``endpoint=None``, see :ref:`unreachable targets
<webmention-unreachable-target>`.
Recording target history is an additional durable side effect,
not a change to which ordinary targets are delivered. Same-domain means the
same host after lowercasing, IDNA encoding and dropping the scheme's default
port, so a link to ``https://Example.COM:443/x`` from a source on
``https://example.com/`` is skipped; a link to another port of the same host
(``https://example.com:8443/``) is still sent.

Callers that need the earlier no-write behavior for tests or unusual
integrations can pass ``record_history=False``:

.. code-block:: python

    sender.send_webmentions(
        "https://mysite.example/post/",
        html_content=rendered_html,
        record_history=False,
    )

Outbound Resend Workflow
------------------------

Sender support exposes an explicit resend workflow instead of trying to infer
Salmention timing from incoming Webmention processing. A host application knows
whether a received response was accepted, moderated, rendered, and incorporated
into an original post permalink; django-indieweb does not.

Use ``WebmentionSender.resend_salmentions()`` after the source permalink has
been updated:

.. code-block:: python

    from indieweb.senders import WebmentionSender

    sender = WebmentionSender()
    results = sender.resend_salmentions(
        source_url,
        html_content=rendered_source_html,
        vouch_url=vouch_url,
    )

``resend_salmentions()`` requires the source URL and either caller-provided HTML
or fetchable source content, then:

1. Extract the source's current external links using the same rules as ordinary
   sending.
2. Load previously recorded target history for exactly that ``source_url``.
3. Attempts Webmentions for the union of current targets and historical
   targets.
4. Applies the historical-only resend policy before rediscovery.
5. Rediscover each eligible target's endpoint before delivery.
6. Marks each result with ``provenance`` set to ``current``, ``history``, or
   ``both``.
7. Refresh outbound target history for each attempted target, including targets
   that are no longer linked from the current source.

Every resend result includes at least ``target``, ``endpoint``, ``success``,
``status_code``, and ``provenance``. When a union target has no discoverable
endpoint, the result reports ``success=False``, ``status_code=None``, and an
``error`` explaining that no endpoint was found, or that the target could not
be reached, so callers can see historical targets that could not be delivered. No-endpoint resend results refresh the
latest outcome fields, increment ``consecutive_failures``, and update
``last_attempted_at`` but do not overwrite previously discovered endpoint
diagnostics or advance sent timestamps because no Webmention POST was made.
Successful deliveries reset ``consecutive_failures``. Resend attempts refresh
``WebmentionOutboundTarget`` diagnostics for current and historical targets.
For historical-only targets, ``last_seen_in_source_at`` is not advanced because
the target was not present in the latest source content.

Current targets are always attempted because they are linked from the latest
source content. Historical-only targets are subject to three policy checks:

* Historical-only rows with a recent ``last_attempted_at`` or ``last_sent_at``
  inside ``INDIEWEB_SALMENTION_RESEND_COOLDOWN_SECONDS`` are skipped without
  endpoint discovery or history mutation.
* Historical-only rows whose latest result was successful are skipped after
  ``INDIEWEB_SALMENTION_SUCCESS_CUTOFF_SECONDS`` has elapsed since
  ``last_seen_in_source_at`` (falling back to send/attempt/create timestamps
  for older rows). This prevents successful removed links from being re-pinged
  forever.
* Historical-only rows whose ``consecutive_failures`` reaches
  ``INDIEWEB_SALMENTION_MAX_CONSECUTIVE_FAILURES`` are deleted. A failure that
  reaches the threshold is recorded and then drops the row; a row already at
  the threshold is dropped before rediscovery. Dry-run reports the drop but
  does not delete the row.

This helper is not called automatically by ``WebmentionProcessor``.
Receive-side verification, source snapshots, nested response storage, Vouch
verification, and async queue behavior must stay focused on receiving. A host
application should call the helper only after it has accepted a downstream
response and updated the rendered original permalink to include that response
as nested ``h-entry`` content or otherwise changed the permalink output. Queue-
based deployments can call the helper from an application task after the render
or publish step; synchronous deployments can call it directly after saving the
rendered page. Operators should also be able to trigger the same workflow
manually through a management command.

The management command keeps its current behavior by default:

.. code-block:: bash

    python manage.py send_webmentions https://mysite.example/post/

That default remains an ordinary current-link send. It extracts links from the
current source content, skips relative and same-domain URLs, discovers current
endpoints, and sends only ordinary current outbound Webmentions.

Use ``--salmention-resend`` to switch the command to the explicit resend
workflow:

.. code-block:: bash

    python manage.py send_webmentions https://mysite.example/post/ --salmention-resend

In resend mode, the command calls
``WebmentionSender.resend_salmentions(source_url, html_content,
vouch_url=vouch_url)``. Output includes each target, discovered endpoint when
available, success or error, and a provenance label:

* ``current`` means the target is linked from the latest source content only.
* ``history`` means the target is recorded in outbound history for exactly
  that source URL but is no longer linked from the latest source content.
* ``both`` means the target is both currently linked and present in outbound
  history.

Resend and dry-run selection read history from the database alias Django
routes outbound target writes to. Claims, completions and pruning use that
same alias, so replica lag cannot hide a historical target or its provenance.

No-endpoint union targets remain visible in resend output as failures with an
``Error: No endpoint found`` message. Policy skips are shown separately as
``skipped`` or ``dropped`` rows and are not counted as sent Webmentions in the
summary when no attempt was made. A failed historical attempt that reaches the
failure threshold and is then dropped has ``attempted=True`` alongside its
policy flags; it counts as a failure in the command summary and exit status.

Both ordinary and Salmention sends report all results, then raise
``CommandError`` (nonzero shell exit) if any attempted delivery failed,
including no-endpoint failures in Salmention resend mode. Ordinary sends
retain their existing discovery behavior: targets without endpoints are
omitted from delivery results and do not cause a failure exit. A target that
could not be reached is a failed delivery in both modes. All-success
and policy-skipped-only batches exit successfully. Partial successes are
still delivered and recorded.

In resend mode, ``--dry-run`` shows the union of current and historical targets
for exactly the provided source URL, labels each target with the same
``current``/``history``/``both`` provenance, applies the historical-only policy
for display, and rediscovers endpoints for eligible targets without sending
Webmentions or writing outbound target history.
Without resend mode, ``--dry-run`` keeps showing only current targets and
uses ``WebmentionSender.select_target_urls()`` just like ordinary sending:
canonical same-host exclusion (case, IDNA and default ports), safe URLs and
per-source/per-host fanout caps apply before endpoint discovery. The preview
reports the selected count after policy exclusions and performs no POSTs or
outbound history writes; endpoint discovery can still fetch remote pages. The
existing ``--content`` option, including ``--content -`` for stdin, and
``--vouch`` work in both modes.

Examples:

.. code-block:: bash

    # Preview ordinary current-link sends only
    python manage.py send_webmentions https://mysite.example/post/ --dry-run

    # Preview a Salmention resend to current plus exact-source historical targets
    python manage.py send_webmentions https://mysite.example/post/ \
        --salmention-resend --dry-run

    # Pipe rendered source HTML after a publish task updates the permalink
    render-post https://mysite.example/post/ | \
        python manage.py send_webmentions https://mysite.example/post/ \
            --salmention-resend --content -

Deleted or removed links should follow ordinary Webmention update semantics.
When a target was previously sent from ``source_url`` but no longer appears in
the latest source HTML, it stays in outbound target history and is included in
resend mode so the receiver can update or remove its display. New current links
that are not in history are included and then recorded. The resend target set is
therefore ``current links for this source`` plus ``recorded historical targets
for this source``, not every URL that ever appeared in the database.

Receiving Persistence
---------------------

The receive-side design for Salmention support is intentionally separate
from the current flattened ``Webmention`` row. The ``Webmention`` model should
continue to represent a submitted Webmention from one ``source_url`` to one
``target_url``. Receiving Salmentions needs additional related state because a
nested response found inside a previously received source page is not itself a
submitted Webmention to the original target, and storing it as another
``Webmention`` row would misrepresent the protocol relationship.

Receive processing stores a ``WebmentionSourceSnapshot`` row related
one-to-one to each submitted ``Webmention`` after normal verified processor
processing succeeds. The snapshot stores the latest fetched source HTML, the
final URL after redirects, a SHA-256 content digest, the fetch time, a
normalized parsed representation of the mentioning parent ``h-entry``, and the
set of known nested response identities found inside that entry. Raw HTML is
stored so a Salmention receiver can compare a newly fetched source with
previously stored source contents; the normalized parsed snapshot is stored so
comparisons do not depend only on byte-for-byte HTML changes.

Snapshot writes are intentionally non-destructive. A later source failure,
``410 Gone`` response, non-HTML response, missing target link, Vouch failure, or
spam classification marks the parent ``Webmention`` failed or spam as before
but does not clear or replace the last successful source snapshot or create
child rows from the failed source. A later verified reprocessing updates the
same snapshot row rather than creating a second submitted ``Webmention`` row.
If a source snapshot cannot be stored after otherwise successful verification,
the processor leaves the parent Webmention verified and attempts to log a
redacted diagnostic after the receive transaction commits. A logging handler failure leaves verification, successful
child writes, and the post-commit notification intact. The snapshot can still
describe the earlier source. Retrying a successful receive rewrites the
snapshot and upserts every current child, retaining stable identities and
retiring children absent from the latest source.

Receive database routing
~~~~~~~~~~~~~~~~~~~~~~~~

The processor resolves the ``Webmention`` write database once before loading
or creating the submitted pair. The parent lock, freshness check, Vouch and
outcome saves, previous-snapshot lookup, child batches and snapshot writes all
use that alias explicitly. ``process_queued_webmention()`` also loads the
queued row, including its stored Vouch URL, from that write database and
uses the same alias through settlement. This keeps worker processing on the
admitted row even if routing changes during processing.
Read-replica routing and later router changes cannot redirect part of the
receive to another database. Hosts must keep the
``Webmention``, ``WebmentionNestedResponse`` and ``WebmentionSourceSnapshot``
tables together and permit their model relations on that database.

Fetching, parsing and spam/Vouch checks remain outside the processor's
persistence transaction. The parent is then reloaded with ``select_for_update``
inside an atomic block on its writer. SQLite reserves the writer before the
reload so a competing receive cannot commit between the reload and the outcome
write. Older outcomes cannot replace a newer committed receive. Child
synchronization and snapshot storage each have their own savepoint on this
same connection: an isolated helper failure rolls back its complete partial
write set while allowing the verified parent and the other helper to persist.
The redacted diagnostic for a failed, spam or verified outcome runs after the
writer commits. A logging handler failure leaves the committed outcome and
Vouch intact and allows the success notification to run. An outer transaction
failure rolls back the attempt and discards both callbacks. No schema migration
is required.

A nested response's ``is_currently_displayable`` check reads verification from
its own database. A cached parent is used only when its database identity
matches the child's; a parent prefetched from another database is rechecked on
the child's alias. Lazy, joined and prefetched loading therefore agree even
when an unrelated database contains a parent with the same primary key.
Nonverified children and missing parents are not displayable.

Because snapshots store the raw HTML from the last successful source fetch,
database storage grows with the size of those source documents. Operators that
receive large volumes of Webmentions should account for that table in normal
database retention and backup planning.

Verified processing also stores ``WebmentionNestedResponse`` rows for stable
nested ``h-entry`` descendants found inside the mentioning parent ``h-entry``.
The processor reads the previous snapshot's nested identity set before storing
the current snapshot, then creates or updates one child row per stable current
identity. Existing children for the same parent and identity are updated in
place rather than duplicated. Children that were previously stored but no
longer appear in the latest verified source are marked ``missing`` without
deleting historical author/content fields. Child synchronization happens only
after the parent ``Webmention`` has been saved as ``verified``.

Child writes follow the same non-destructive failure stance as source
snapshots. If child response synchronization fails after otherwise successful
parent verification, all writes from that child-sync attempt roll back
together, preserving the previous complete child set. The processor attempts
to log a redacted diagnostic and continues with source snapshot persistence
and the post-commit notification even if logging raises. A subsequent
successful receive reconciles all current children and retirements, including
when the snapshot already contains the latest identities.

When a stable child is seen again, its stored display fields are refreshed from
the latest parsed nested ``h-entry``. If the latest verified parse omits
content, author, ``published``, or reply/like/repost properties, the stored
child fields are cleared or fall back to ``mention`` rather than preserving
older current values. Child rows therefore represent the latest verified nested
snapshot, not a historical maximum of every field ever seen.

Queued processing keeps the async receive boundary. When
``INDIEWEB_WEBMENTION_ENQUEUE`` is configured, the receive endpoint validates
the request, creates or reuses the submitted ``Webmention`` row, enqueues the
row ID, and returns without fetching the source, parsing microformats2, running
spam or Vouch checks, writing source snapshots, comparing nested identities, or
writing child response rows. Snapshot and child writes happen only when
``WebmentionProcessor`` runs synchronously or through worker paths such as
``process_queued_webmention()``.

Nested response identity extraction is conservative in this foundation slice.
Nested ``h-entry`` descendants inside the mentioning parent ``h-entry`` are
recorded only when a stable identity is available: URL-valued ``uid`` is
preferred, then URL-valued ``url``, then an HTML ``id`` resolved against the
final fetched source URL. Entries without a stable identity are not stored in
the identity set, and no child response rows are created for them.

Nested responses are stored in ``WebmentionNestedResponse``, a child model
related to the submitted parent ``Webmention``. Each child row captures the
stable identity key, a response URL when one can be extracted, author fields,
content fields, published date, mention type, first-seen/last-seen timestamps,
a ``verified_at``-equivalent timestamp, current status, a compact parsed
snapshot of the nested ``h-entry``, and a digest of that parsed snapshot for
change detection. Child mention types use the same ``mention``, ``like``,
``reply``, and ``repost`` vocabulary as top-level ``Webmention`` rows. Child
rows are unique per parent Webmention and stable response key. Reusing
``Webmention`` for these child responses is not appropriate because the nested
source normally links to the intermediate source, not necessarily to the
original target URL, and should not share the ``source_url``/``target_url``
uniqueness contract for submitted Webmentions.

Response identity should be derived conservatively. Prefer an explicit
microformats2 identity such as a URL-valued ``uid`` or ``url`` property, then an
HTML ``id`` resolved against the parent source's final fetched URL. A content
digest can be stored for change detection, but it should not be the primary
deduplication key because edits to a nested reply would otherwise create a new
child response. Entries without a stable identity should not be promoted to
durable child rows until the implementation defines an operator-visible policy
for unstable responses. Malformed identity URL candidates (including broken
IPv6 references) are skipped individually: later values, the other identity
property, or the HTML ``id`` can still supply an identity. A child with no usable
identity is skipped without invalidating its verified parent or valid siblings.
Discarded identity URL candidates are not logged. The same applies to author URLs and
photos: a malformed ``author`` URL reference, h-card ``url`` or ``photo`` (on a
child, on the parent, or in a ``rel="author"`` link) is dropped on its own, so
the remaining author fields, the child, its siblings and the parent are still
stored. A malformed ``rel="author"`` link falls through to the single page-level
h-card fallback.

Status, spam, and moderation are stored independently for child responses, but
current displayability still depends on the parent ``Webmention`` remaining
verified. A child found inside a verified parent source starts as verified, but
if it later disappears from the parent source snapshot it stops being currently
verified without deleting historical author/content fields. If the parent later
becomes ``failed`` or ``spam`` because the source is gone, no longer links to
the target, fails Vouch, or is reclassified by the spam checker, child
``is_currently_displayable`` returns false until a later verified parent
reprocessing confirms the child again. Child rows are created or updated only
after the parent source has passed target-link verification, required Vouch
checks, and spam classification.

For bulk rendering or moderation queries, prefer filtering on both child and
parent state, for example ``WebmentionNestedResponse.objects.filter(status="verified",
webmention__status="verified").select_related("webmention")``. The bundled
``show_webmentions`` path loads verified parents and children in one ``UNION ALL``
statement so templates avoid checking parent status one child at a time.

Child spam classification does not call the configured parent
``SpamChecker.check(webmention)`` API in this slice. A future implementation
should either pass a temporary ``Webmention``-shaped value populated from the
child's parsed fields to that API, or introduce and document a child-aware spam
checker hook before using child rows for moderation. Vouch metadata remains
attached to the submitted parent Webmention only. A submitted ``vouch`` proves
trust for the Webmention source; it does not directly verify every nested
response embedded inside that source.

Display/query support exposes verified child responses as inline responses under
their parent reply Webmention. ``show_webmentions`` queries the verified
top-level ``Webmention`` rows of the page (see `Target URL Matching`_) and loads
verified children of candidate reply parents from the same statement snapshot. Top-level Webmentions with a
``published`` timestamp appear newest first, followed by those without one.
Within a tie (including missing timestamps), newer ``created`` timestamps come
first, then lower primary keys. Child responses render under their parent
ordered by their own ``published`` timestamp, falling back to
``first_seen_at``. ``webmention_count`` keeps its current top-level counting
semantics for backwards compatibility. If nested-inclusive counts are needed,
they should be added through an explicit new API rather than changing this tag.

Rendering deduplicates a nested child that is also represented by a top-level
``Webmention`` to the same target. Storage may keep the child row as evidence of
the parent's nested source snapshot, but display prefers the direct top-level
Webmention row and suppresses the duplicate inline child when the child
``identity`` or ``response_url`` matches a verified top-level ``source_url`` for
the same target. This suppression is type-agnostic: a direct top-level response
can suppress a duplicate inline child even when ``show_webmentions`` is filtered
to a different mention type. For inline copies, ``show_webmentions`` compares
each verified child’s identity and nonempty response URL with those of
children already selected for display. If any key matches, only the first
copy in the existing parent and child order renders.

Queued processing must keep the existing async receive boundary. The endpoint
should continue to validate, create or reuse the submitted ``Webmention`` row,
enqueue the row ID, and return without fetching the source, parsing
microformats2, running spam or Vouch checks, or comparing Salmention snapshots.
Nested-response comparison lives in ``WebmentionProcessor`` and therefore in
``process_queued_webmention()``, management commands, or explicit worker helper
APIs that call the processor.

This design deliberately keeps outbound Salmention changes in focused
implementation slices so ordinary Webmention behavior, Vouch verification,
duplicate reprocessing semantics, and existing template output remain stable
unless those primitives are added together with tests and documentation.

Target URL Matching
===================

When receiving a Webmention, django-indieweb fetches the source page and
verifies that it links to the submitted ``target`` URL before marking the
Webmention as verified. Target verification parses HTML ``href`` attributes
from the source page and compares them with a conservative canonical URL
matching policy.

The stored ``Webmention.source_url`` and ``Webmention.target_url`` are the
submitted values in a storage form that keeps repeat submissions on one row:
scheme, host and percent escapes are lowercased, the host is IDNA-encoded, a
default port is dropped and an empty path becomes ``/``. Everything else,
including a fragment, is stored as submitted.

The same matching policy is also used when parsing microformats2 target
properties such as ``u-in-reply-to``, ``u-like-of``, and ``u-repost-of``, so
reply/like/repost classification still works when the source page uses a
common URL variant.

Supported matching variants:

* URL fragments are ignored, so ``https://mysite.com/post#comments`` matches
  ``https://mysite.com/post``.
* URL scheme and host case are ignored, while path case remains significant.
  The Unicode and the IDNA form of a host are equivalent.
* The case of percent escapes in the path is ignored, and a literal non-ASCII
  character matches its UTF-8 escape: ``/f%C3%BCr``, ``/f%c3%bcr`` and
  ``/für`` are one path.
* A leading ``www.`` hostname is treated as equivalent to the bare hostname.
* One trailing slash on non-root paths is treated as equivalent.
* Distinct query keys are compared independent of order. Values for each
  repeated key (including blank keys and values) keep their original order;
  duplicates must still match. Encoded separators remain part of their value.
* Valid UTF-8 query escapes are decoded strictly, so percent-encoded Unicode
  and its literal spelling can match. If query decoding fails, only exact URL
  equality is accepted; malformed byte sequences never collapse through
  replacement decoding.

Relative, root-relative and protocol-relative source links are resolved against
the final fetched source URL (after redirects) before matching, both for the
document's links and for links in embedded entry content. This lets posts on
one site mention each other with relative links.

A source document that contains the text ``<base`` anywhere, including in a
comment, a script or an inactive element, is matched on absolute links only,
as before. The receiver does not try to work out which ``<base>`` element a
browser would honour, so a ``<base>`` can never make a link count that a
browser would follow somewhere else. Microformats URL properties are resolved
by the microformats parser as before.

Matching does not follow redirects or broaden endpoint domain validation. The
submitted ``target`` must still pass the
Webmention endpoint's domain check before processing begins. Userinfo and
explicit ports, if present, must match exactly; default ports are not
normalized away.

``show_webmentions``, ``webmention_count`` and ``prepare_webmention_counts``
find the mentions of a page under every spelling a sender may have used: with
or without a fragment, ``www.``, one trailing slash, and with any of the
percent-escape forms above. ``http`` and ``https`` are equivalent here as well.
Path case, explicit ports and the query string, including the order of its
keys, stay significant, so a target with an added ``?utm_source=...`` belongs
to a different address. If one source sent several spellings of the same page,
only the verified row that changed last is shown and counted. If one of the
rows is marked as spam, the source is not shown on that page at all. Pending
and failed rows do not hide a verified one, because anybody can submit a
spelling that the source does not link.

HTTP Redirects
==============

django-indieweb follows HTTP redirects explicitly for Webmention network
requests. The shared guarded HTTP helper handles each redirect itself, even
when the supplied HTTPX client or request options enable automatic following.
Redirect handling is bounded to 5 redirects per request and only
continues to ``http`` and ``https`` URLs. Redirect chains that exceed the
limit, redirect to another scheme, loop until the limit is reached, or raise a
network/client error are treated as request failures.
When a redirect response has no ``Location`` value, the helper returns it as
the terminal response and reads its body under any configured byte limit
and total timeout.

Receive-side source fetches follow redirects before validating the source
document. The stored ``Webmention.source_url`` and ``Webmention.target_url``
do not change through a redirect, but the final fetched source URL is used as
the microformats2 parsing base URL. This means relative author and photo URLs
from a redirected source page resolve against the page that actually returned
the HTML.

After redirects, the receive-side source response must still be HTTP ``200``
with a ``text/html`` content type and must link to the submitted target under
the target matching policy above. A final ``410 Gone``, non-``200`` response,
non-HTML response, missing target link, unsupported redirect, or excessive
redirect chain marks the Webmention ``failed`` through the same failed-state
path described below.

Text encoding: a charset in the HTTP ``Content-Type`` header decides how a
fetched HTML page is read. Without one, the encoding named in the first 1024
bytes of the page (``<meta charset>`` or ``http-equiv``) is used, with
``iso-8859-1`` read as ``windows-1252`` like in browsers. UTF-8 is used
otherwise.

Send-side endpoint discovery follows redirects for both the initial ``HEAD``
request and the confirming ``GET`` request. GET runs even when HEAD advertises
an endpoint and is authoritative: its ``Link`` header takes precedence over
HTML. If GET advertises a different endpoint, that endpoint is used; if GET
fails or advertises none, no HEAD-only endpoint is used. The same safety,
response-size and shared total-timeout limits apply to confirmation. As before,
an unsafe or unresolvable endpoint advertised by a successful HEAD response
ends discovery before GET, even if GET would advertise a safe endpoint.
Relative Webmention endpoints found
in ``Link`` headers or HTML ``<link rel="webmention">`` / ``<a
rel="webmention">`` elements are resolved against the final target page URL
after redirects, not the originally requested URL.

A ``HEAD`` request that ends in a connection error or a timeout does not end
discovery; ``GET`` is still tried within the same total budget.

.. _webmention-unreachable-target:

If the target could not be reached, it is unknown whether it accepts
Webmentions. That applies when ``GET`` ends in a connection error or a timeout,
when the host name cannot be resolved, and for HTTP ``429`` and ``5xx``.
``send_webmentions()`` and ``resend_salmentions()`` then return a failed result
with ``endpoint=None``, ``status_code=None`` and an ``error`` such as
``Endpoint discovery failed (HTTP 503)``, and record it in the outbound history.
Nothing is retried automatically; send again later. ``discover_endpoint()``
still returns ``None`` unless it is called with ``raise_on_outage=True``, which
raises ``WebmentionDiscoveryError``. Every failed discovery request, including a
``404`` or an oversized page, is logged as a warning with the redacted target.

``Link`` headers are tokenized as RFC 8288 link-values. A comma or semicolon
inside the ``<...>`` target or inside a quoted parameter value (for example
``title="hello, world"``) does not end the link-value, so the endpoint is
always taken from the link-value that carries the ``rel``. ``rel`` may be
quoted or a bare token (``rel=webmention``), may appear at any position, and
must contain the exact ``webmention`` token; only the first ``rel`` parameter
of a link-value is considered.

When sending outgoing Webmentions, source-content fetches also follow the same
bounded redirect policy. Endpoint delivery ``POST`` requests follow redirects
with the original ``POST`` method and ``source``/``target`` form payload
preserved for every followed redirect status (``301``, ``302``, ``303``,
``307``, and ``308``). The final endpoint response is considered successful
when it returns any HTTP ``2xx`` status; redirect errors return the existing ``{"success": False, ...}`` result shape.

By default the endpoint ``POST`` is replayed to another origin when the endpoint
redirects there; each hop is still SSRF-screened. Set
``INDIEWEB_WEBMENTION_STRICT_REDIRECTS = True`` to fail such a delivery
instead, so the form payload (``source``, ``target`` and ``vouch``) only goes
to the origin (scheme, host and port) that was discovered. Same-origin
redirects are still followed. Discovery and source-content fetches send no
payload and are not affected by this setting.

Outbound timeouts
-----------------

Every outbound request uses layered per-operation timeouts: discovery
(``HEAD`` and ``GET``) and source-content fetches allow 3 seconds to connect,
5 seconds per read or write and 2 seconds to get a pooled connection; endpoint
delivery ``POST`` allows 15 seconds per read for endpoints that process the
Webmention before they answer. On top of that, each discovery (``HEAD`` and
the ``GET`` confirmation together), each delivery and each source-content fetch
has a total budget across all redirects and body reads,
``INDIEWEB_WEBMENTION_SEND_TOTAL_TIMEOUT_SECONDS`` (default 30 seconds).
Discovery checks the deadline before creating an HTTP client and again after
parsing and validating the endpoint advertised by the ``GET`` response. If
the budget has expired, the target counts as unreachable. A delivery
over the budget returns ``{"success": False, "status_code": None, "error": ...}``.
The budget is a check, not an interrupt, with the same limits as the receive-side
:ref:`fetch budget <webmention-fetch-total-timeout>`.

``discover_endpoint`` and ``fetch_content`` attempt to close the clients they
create. A close failure triggers a warning without request or exception
details. The discovery or fetch result is preserved even if logging fails.
Callers are responsible for closing any client they supply.

``send_webmention`` checks an optional ``vouch`` URL only syntactically (it must
be an absolute ``http``/``https`` URL that is not a literal private or local
address). The sender never fetches the Vouch URL, so it does not resolve its
host; the receiving site fetches it with its own checks.

Authorship Extraction
=====================

When a received Webmention source page contains microformats2, django-indieweb
extracts author details for the selected ``h-entry`` with a local/same-page
authorship fallback chain:

* Explicit ``author`` data on the ``h-entry`` has priority. Nested ``h-card``
  author data is used directly, and URL-valued ``author`` references are
  resolved to matching ``h-card`` items already present in the fetched source
  document. Same-page author ``h-card`` URL matching uses the same
  conservative URL policy described in `Target URL Matching`_, so common
  variants such as fragments, scheme/host case, a leading ``www.``, one
  non-root trailing slash, and query-parameter ordering do not prevent a local
  h-card match.
* If the ``h-entry`` has no explicit author, ``rel=author`` links are resolved
  against the final fetched source URL and matched to ``h-card`` items already
  present in the same parsed document using that same conservative URL policy.
  Same-page fragment links such as ``href="#author"`` can match an ``h-card``
  with the corresponding HTML ``id``.
* A fragment is only looked up by HTML ``id`` when the reference, without its
  fragment, identifies the fetched document itself (for example ``#author`` or
  the final source URL plus ``#author``). A reference to another document such
  as ``/about#author`` or ``https://other.example/#author`` never selects a
  local ``h-card`` by ``id``; it can still match an ``h-card`` by URL, and
  otherwise the usual fallbacks apply.
* If neither explicit author data nor ``rel=author`` yields an author, a single
  unambiguous page-level ``h-card`` outside the ``h-entry`` is used as a
  fallback author. If multiple page-level ``h-card`` items are present, no
  fallback author is guessed.
* If an explicit URL-valued author reference has no matching ``h-card``, the
  resolved author URL is stored as both the author URL and display name for
  backwards compatibility.

Author URLs and photo URLs longer than 200 characters are dropped and longer
author names are cut to 200 characters, on Webmentions and nested responses, so
one overlong value does not keep a mention from being stored.

Relative author URLs and photo URLs resolve against the final fetched source
URL, not the originally submitted source URL when redirects occurred. If the
resulting author URL matches a local ``Profile`` URL on the configured Django
``Site`` domain, the local profile's name, URL, and photo override the parsed
source-page author fields. Only source pages on the ``Site`` domain get this
override.

A unique exact stored profile URL takes precedence. The canonical fallback
streams only profile IDs/URLs in chunks of 500, retaining at most one matching
ID and stopping as soon as a second match proves ambiguity. Ambiguity keeps the
remote parsed author data; diagnostics do not count or list matching profiles.
A unique match or no match can still require a complete catalog scan.

The match ignores the case of the scheme and host, IDNA versus Unicode host
spelling, a default port (``:443`` for ``https``, ``:80`` for ``http``) and a
trailing slash, so ``https://Example.COM:443/me/`` matches a profile stored as
``https://example.com/me``. Path case, query and fragment must match, and
``www.`` is significant. A unique exact match on ``Profile.url`` wins; otherwise
the normalised URLs are compared in Python (no extra database field). If more
than one profile matches, no profile is used, a warning is logged, and the
parsed author fields are kept.

Published Dates
---------------

The ``dt-published`` value of the selected ``h-entry`` (and of nested
responses) is parsed as an ISO 8601 timestamp. ``Z`` and offsets without a colon
such as ``+0100`` are accepted. A value that parses but whose UTC instant lies
outside the calendar or within one day of its edges, such as
``0001-01-01T00:30:00+01:00`` or ``9999-12-31T23:30:00Z``, is dropped and
logged, so ``published`` stays empty while the mention is still verified. The
margin keeps every stored value displayable in any time zone.
Timestamps without an offset keep their existing meaning: with ``USE_TZ`` they
are read in the default time zone, and they are dropped when that reading
falls outside the calendar or within one day of its edges.

django-indieweb does not fetch remote author pages during Webmention receiving.
``rel=author`` support is limited to author ``h-card`` data already available in
the fetched source document.

Reprocessing and Source Removal
===============================

Incoming Webmentions are keyed by the submitted ``source`` and ``target`` URLs.
When the same pair is processed again, django-indieweb updates the existing
``Webmention`` row rather than creating a duplicate.

If a previously verified source returns ``410 Gone`` during reprocessing, the
row is marked ``failed`` and ``verified_at`` is cleared. The submitted
``source_url`` and ``target_url`` are preserved, and previously parsed fields
such as author, content, HTML content, mention type, and published date are
left intact so applications can keep historical display or moderation context.

The same failed-state update is used when a source fetch succeeds with
``text/html`` but the source page no longer links to the submitted target. This
represents a removed Webmention: it is no longer considered currently verified,
but the stored parsed fields are not destructively cleared.

Other processing failures, including non-``200`` responses, non-HTML responses,
and fetch errors, also mark the Webmention ``failed`` and clear ``verified_at``.
Those failures are not treated as explicit source-removal signals in the
documentation because they may be transient. If the source later returns valid
HTML that links to the target again, reprocessing can mark the existing row
``verified`` and assign a fresh ``verified_at`` timestamp.

Spam reclassification also clears ``verified_at``. The source may still link to
the target, but a ``spam`` row is not advertised as currently verified, and
previously parsed author, content, published, and mention-type fields are
preserved.

Using Webmention.io Alongside django-indieweb
=============================================

Webmention.io can be useful for host projects that want an external
collection/display service, but it is an optional host integration choice. It
is not a missing django-indieweb core endpoint and it does not replace the
built-in receive/send Webmention support described above.

If a site wants package-managed receiving, keep advertising django-indieweb's
``/indieweb/webmention/`` endpoint. That endpoint validates submitted
``source`` and ``target`` values, can process synchronously or enqueue via
``INDIEWEB_WEBMENTION_ENQUEUE``, fetches and verifies source pages in
``WebmentionProcessor``, parses Microformats2, classifies ``mention``,
``like``, ``reply``, and ``repost`` rows, runs configured spam/Vouch checks,
stores source snapshots and nested responses, and exposes status URLs. The
bundled sender workflows are unaffected.

A host project that wants Webmention.io collection instead can advertise
Webmention.io's endpoint on selected pages instead of rendering
``{% webmention_endpoint_link %}`` for those pages. That means incoming
Webmentions for those pages are collected by Webmention.io, not processed by
django-indieweb's receiver. The host owns any Webmention.io account setup,
token storage, API client, polling, caching, moderation, display templates, and
documentation. django-indieweb does not ship a Webmention.io endpoint, API
client, token setting, import command, dashboard, scheduled sync, model, parser,
queue integration, or display tag.

Hosts may also fetch Webmention.io JF2 data from their own code and display it
alongside verified django-indieweb ``Webmention`` rows. Keep that display layer
separate unless you deliberately choose an import policy. A common host-owned
shape is:

.. code-block:: python

    # myapp/webmention_io.py
    from indieweb.models import Webmention

    def webmention_io_items_for_target(target_url: str) -> list[dict]:
        """Fetch/cache Webmention.io JF2 in host code, then filter by target."""
        ...

    def responses_for_template(target_url: str) -> dict[str, list]:
        return {
            "django_indieweb": Webmention.objects.filter(
                target_url=target_url,
                status="verified",
            ),
            "webmention_io": webmention_io_items_for_target(target_url),
        }

If a host imports Webmention.io data into django-indieweb's built-in
``Webmention`` model, it owns deduplication against rows created by the
built-in endpoint, target ownership checks, moderation, status assignment,
source/author URL validation, sanitization, and reconciliation when Webmention.io
data changes. Imported rows should not be presented as verified by
django-indieweb's processor unless the host has a clear verification policy or
has reprocessed them through the built-in receive/processor flow. A separate
host-owned model is often cleaner when the site wants to preserve Webmention.io
metadata or distinguish service-originated display data from processor-verified
``Webmention`` rows.

JF2 Mapping Guidance
--------------------

Webmention.io JF2 fields are external display/import inputs, not a
django-indieweb storage contract. Hosts should tolerate missing fields and map
only the values their UI or import policy needs.

Common mappings:

* ``url`` is the canonical source URL; ``wm-source`` may also be present as a
  meta field.
* ``wm-target`` can be treated as the target URL concept.
* ``author.name``, ``author.url``, and ``author.photo`` can feed author display
  fields after validation and escaping.
* ``content.text`` can feed plain-text display.
* ``content.html`` can feed HTML display only after host sanitization.
* ``published`` and ``wm-received`` can feed display ordering, with a host-owned
  fallback policy when either value is missing or malformed.

For ``wm-property`` values, use django-indieweb's built-in vocabulary only when
it fits:

* ``in-reply-to`` -> ``reply``
* ``like-of`` -> ``like``
* ``repost-of`` -> ``repost``
* unknown values -> ``mention`` or a host-owned type

``bookmark-of`` and ``rsvp`` need explicit host-owned handling if the site
wants to preserve them distinctly. The built-in ``Webmention.mention_type`` and
``WebmentionNestedResponse.mention_type`` choices do not include ``bookmark`` or
``rsvp``. These values fall under the unknown bucket above; falling back to
``mention`` is lossy, while preserving them requires a separate host model,
separate display field, or another host-owned extension.

Safety and Trust
----------------

Treat Webmention.io JF2 as untrusted external content. In particular,
``content.html`` must be sanitized before rendering, and before storing it in
any field that a template later renders as trusted HTML. The bundled
django-indieweb processor sanitizes verified incoming Webmention
``content_html`` and nested-response ``content_html`` before storing it, and
the bundled ``show_webmentions`` tag sanitizes those fields again before
rendering so older stored rows cannot bypass the display policy. Hosts that
import external JF2 into built-in ``content_html`` fields directly should still
sanitize first so non-bundled queries, APIs, admin views, or custom rendering
paths do not encounter unsafe stored HTML. Links and citation URLs inside
sanitized remote HTML are kept only when they are absolute ``http://`` or
``https://`` URLs; relative URLs are dropped so remote content cannot render
same-origin-looking links.

The public ``sanitize_webmention_html`` cleaner preserves paragraphs, line
breaks, nested lists (``ul``, ``ol``, ``li``), quotations (``blockquote``, ``q``,
``cite``), preformatted text and code (``pre``, ``code``), and inline formatting
(``a``, ``abbr``, ``b``, ``strong``, ``em``, ``i``, ``s``, ``del``, ``span``).
Unicode text, entity meanings and preformatted whitespace survive cleaning.
Allowed attributes are ``href`` and ``title`` on links, ``title`` on
abbreviations, and ``cite`` on quotations. Links receive
``rel="nofollow noopener ugc"``. URL attributes use
``sanitize_remote_webmention_url``: only valid absolute HTTP(S) URLs without
userinfo are kept. Comments, event handlers and other attributes are stripped;
active and foreign content such as scripts, styles, forms, SVG and MathML is
removed with its contents. Repeated cleaning preserves the safe fragment's
text, structure and allowed attributes.

Validate source URLs, author URLs, author photos, and target URLs before
storing or linking them. Processor-owned Webmention author URLs and author
photos are restricted to absolute ``http://`` and ``https://`` values; unsafe
or malformed remote values are stored and rendered as blank. The bundled
Webmention templates render external author/source links with
``rel="nofollow noopener ugc"`` and ``referrerpolicy="no-referrer"``, and
load author photos with ``referrerpolicy="no-referrer"`` so visitors' page URLs
are not sent to the photo host. Keep
moderation decisions explicit. Webmention.io collection confirms that the
service collected a
mention for the domain; it does not mean django-indieweb fetched the source,
verified the target link, ran configured spam/Vouch checks, stored processor
snapshots, or synchronized nested response rows.

Template Usage
==============

Basic Usage
-----------

.. code-block:: django

    {% load webmention_tags %}

    {# Add endpoint discovery to your base template #}
    {% webmention_endpoint_link %}

    {# Show all webmentions for current page #}
    {% show_webmentions request.build_absolute_uri %}

    {# Verified nested child responses render inline under verified parent replies #}

    {# Show only replies #}
    {% show_webmentions request.build_absolute_uri mention_type="reply" %}

    {# Get top-level webmention count #}
    {% webmention_count request.build_absolute_uri as count %}
    <p>This post has {{ count }} responses.</p>

Custom Templates
----------------

You can override the default templates by creating your own:

* ``indieweb/webmentions.html`` - Main container
* ``indieweb/webmention_types/like.html`` - Like template
* ``indieweb/webmention_types/reply.html`` - Reply template
* ``indieweb/webmention_types/nested_response.html`` - Nested child response template
* ``indieweb/webmention_types/repost.html`` - Repost template
* ``indieweb/webmention_types/mention.html`` - Generic mention template

Custom templates that render built-in ``Webmention.content_html`` or
``WebmentionNestedResponse.content_html`` should use rows prepared by
``show_webmentions`` or apply the same sanitizer before marking HTML safe.
Custom outbound links to Webmention authors, source pages, and nested response
URLs should preserve the bundled ``rel="nofollow noopener ugc"`` and
``referrerpolicy="no-referrer"`` attributes, and custom author-photo ``<img>``
tags should keep ``referrerpolicy="no-referrer"``, unless the host has a stricter
site policy.

Management Commands
===================

send_webmentions
----------------

The command applies the sender's HTTP(S) URL checks to the source before
resolving content in every mode. This preflight checks URL syntax and rejects
userinfo, localhost and blocked IP literals without a DNS lookup. A refused
source raises a fixed ``CommandError`` without printing the source. A source
fetch still applies the sender's network checks. A successful fetch with an
empty body supplies zero current links. A Salmention resend can still
select eligible historical targets for that source. A failed fetch raises
``CommandError``.

``--content`` and ``--content -`` (stdin) are admitted before HTML parsing,
endpoint discovery or delivery, in ordinary, Salmention and dry-run modes.
The UTF-8 byte limit uses ``INDIEWEB_WEBMENTION_FETCH_MAX_BYTES`` (default
1 MiB). Unlike network fetching, command input always has a finite limit:
``None`` or an invalid setting falls back to 1 MiB. Exact-limit and empty
content are accepted. Oversized or invalid UTF-8 content raises
``CommandError`` without parsing or sending any part of it.

Pipe rendered HTML as UTF-8. The command reads stdin incrementally and waits
for pipe/terminal input only within the remaining
``INDIEWEB_WEBMENTION_SOURCE_TOTAL_TIMEOUT_SECONDS`` budget (default 120
seconds), which starts before content acquisition. Each readiness wait lasts
at most one second, even with a large configured timeout. A stalled pipe or
input that finishes after the deadline fails before parsing or sending. Descriptor
readiness must be supported by the platform; unsupported stdin streams fail
with a fixed error (use direct ``--content`` instead).

Each invocation gets its own source deadline, including when callers reuse
a command instance. Content acquisition, discovery and delivery share that
invocation's deadline.

The command parses the source HTML once. The reported URL count includes all
distinct nonempty link hrefs in document order, before URL safety, same-host
and fanout filtering. Both preview and delivery use those same links for
selection. Salmention modes also consider the source's recorded history.
In ordinary send mode, an empty selection that reaches the source deadline
is reported as a deadline failure. The ordinary dry run checks the deadline
after each discovery, including the final target. If the deadline expires,
the command raises ``CommandError`` and keeps the output from targets already
reported. A completed discovery without an endpoint still prints
``no endpoint found``.

All command URL output, including fetch errors and both dry-run modes, uses
the configured ``INDIEWEB_LOG_REDACTION`` policy. In ``passthrough`` mode,
userinfo, query, fragment and path parameters are removed and unsafe URL
characters are percent-encoded. Paths remain visible: use ``redact`` mode if
paths carry private data. In ``redact`` mode, URLs become keyed digests.
Delivery counts, HTTP statuses, fixed policy/no-endpoint/deadline categories
and transport failure classes (such as ``ConnectError``, ``ReadTimeout`` or
``response too large (HTTPResponseTooLarge)``) remain visible; other error
text is shown only as a byte count and keyed digest, including Salmention
selection failures. Results without an endpoint omit the ``->`` endpoint part
in every redaction mode. Remote error messages and terminal controls are never
printed verbatim. These display changes do not
alter the URLs used for delivery or history lookup.

Send webmentions for all links in a post:

.. code-block:: bash

    # Send webmentions for a URL
    python manage.py send_webmentions https://mysite.com/new-post/

    # Provide content directly
    python manage.py send_webmentions https://mysite.com/new-post/ \
        --content '<p>Check out <a href="https://example.com">this site</a>!</p>'

    # Include a Vouch URL
    python manage.py send_webmentions https://mysite.com/new-post/ \
        --vouch https://trusted.example/vouch-for-mysite

    # Dry run to see what would be sent
    python manage.py send_webmentions https://mysite.com/new-post/ --dry-run

    # Resend Salmentions to current and exact-source historical targets
    python manage.py send_webmentions https://mysite.com/new-post/ \
        --salmention-resend

    # Preview the Salmention resend target union with provenance labels
    python manage.py send_webmentions https://mysite.com/new-post/ \
        --salmention-resend --dry-run

Signals
=======

The ``webmention_received`` signal is sent when a webmention is processed:

.. code-block:: python

    from django.dispatch import receiver
    from indieweb.processors import webmention_received

    @receiver(webmention_received)
    def handle_webmention(sender, webmention, **kwargs):
        if webmention.status == 'verified':
            # Send notification, update cache, etc.
            print(f"New webmention from {webmention.source_url}")

Post-commit notification failures
---------------------------------

Verified receives dispatch ``webmention_received`` after the database commit
using Django's ``Signal.send_robust`` and a robust ``transaction.on_commit``
callback. A receiver exception does not change committed status, parsed data,
nested responses or the source snapshot, does not fail the receive, and does
not prevent later receivers from running. Hosts should make receiver effects
idempotent; this notification is not a durable queue or an automatic retry.

Receiver failures are reported at ERROR by ``django.dispatch`` with the bounded
exception class only. Exception messages, receiver names and tracebacks are
omitted for these notifications, including in passthrough mode, because they
can contain private submitted content. Monitor that logger to detect integration
failures; notification exceptions are not propagated to the caller.

Models
======

The ``Webmention`` model stores all webmention data:

.. code-block:: python

    from indieweb.models import Webmention

    # Get all verified webmentions for a URL
    webmentions = Webmention.objects.filter(
        target_url='https://mysite.com/post/',
        status='verified'
    )

    # Get webmentions by type
    likes = webmentions.filter(mention_type='like')
    replies = webmentions.filter(mention_type='reply')

Fields:

* ``source_url`` - The URL that links to your content
* ``target_url`` - Your URL that was linked to
* ``vouch_url`` - Optional Vouch URL submitted with the Webmention
* ``status`` - pending, verified, failed, or spam
* ``mention_type`` - mention, like, reply, or repost
* ``author_name``, ``author_url``, ``author_photo`` - Author info. Processor-owned
  remote author URLs/photos are stored only when they are absolute HTTP(S) URLs.
* ``content``, ``content_html`` - The mention content. Processor-owned rich HTML
  is stored as an allowlist-sanitized fragment.
* ``published`` - When the mention was published
* ``created``, ``modified`` - Timestamps
* ``verified_at`` - When the mention was verified
* ``vouch_verified_at`` - When the configured Vouch check succeeded
* ``spam_check_result`` - JSON field with spam check details

``WebmentionNestedResponse`` stores stable nested ``h-entry`` responses found
inside a verified parent ``Webmention`` source. Rows are unique per parent
``Webmention`` and stable identity key, store extracted author/content/type
fields plus parsed child snapshots and digests, and use ``status`` plus the
parent ``Webmention.status`` to decide current displayability. The bundled
``show_webmentions`` tag renders verified child rows inline under verified
parent replies, while ``webmention_count`` remains top-level-only.

Testing Webmentions
===================

You can test your webmention implementation using webmention.rocks:

1. Visit https://webmention.rocks/
2. Follow the test suite to verify your implementation
3. Use the discovery tests to check endpoint detection
4. Use the receiving tests to verify your endpoint

Troubleshooting
===============

Common issues and solutions:

**Webmentions not being received**
  - Check that your webmention endpoint is discoverable
  - Verify the endpoint URL is correct in your Link header/tag
  - Check Django logs for any errors

**Target URL validation failing**
  - Ensure ``django.contrib.sites`` is configured correctly
  - Check that the Site domain matches your production domain. While it does not,
    the endpoint answers ``400`` with ``target is not on this site`` and logs a
    warning. Restart all server processes after changing the domain, because
    each of them caches the current site

**Microformats not being parsed**
  - Verify the source page has proper microformats2 markup
  - Use a validator like https://indiewebify.me/

**Author name shows as URL or profile picture is missing**
  - The source page may use URL references for author data (e.g., ``<data class="p-author" value="https://example.com/author"></data>``)
  - This is valid microformats2 markup following the authorship algorithm
  - Django-indieweb automatically looks for a matching h-card **on the same page** with the referenced URL
  - If the entry has no explicit author, same-page ``rel=author`` links and one unambiguous page-level h-card can also provide author data
  - Ensure the source page includes a same-page h-card whose ``u-url`` matches
    the referenced URL under the canonical matching policy above; name and
    photo properties are used when present
  - The h-card may be nested in structures like h-feeds - the parser searches recursively
  - Example services using this pattern: feed.city, some Mastodon webmention bridges
  - If no matching h-card is found, the URL will be displayed as the name (fallback behavior)
  - **Limitation**: Django-indieweb does not currently fetch remote author URLs; author data must be present in the fetched source document

**Spam checker rejecting valid webmentions**
  - Review your spam checker implementation
  - Check the ``spam_check_result`` field for details

API Reference
=============

See :doc:`api` for detailed API documentation of all webmention-related classes and functions.

Overlapping outbound history
----------------------------

Outbound history updates counters atomically on the unique source/target pair,
including first-row creation. Attempts are ordered by their start time (before
endpoint discovery); equal timestamps are resolved in database completion order.
The latest attempt owns outcome diagnostics. A late success advances the
success watermark and clears failures at or before its start while preserving
later failures and newer diagnostics. A failure completed after a success
counts if it started later, or if their start times are equal. The stored
streak drives the historical drop threshold. Aware failure start times are
stored in UTC. The next settlement combines existing buckets for the same
instant before applying the 32-bucket limit. Older failures fold into the
oldest kept start time, so the streak total stays exact and a success that
started at or after that time clears the folded failures. Endpoint, sent and
source-observation timestamps never move backwards.
Apply migrations to add the persisted failure timestamps. Existing failure
streaks carry forward as a group at the last recorded attempt (or the last
send or row creation when there is no attempt timestamp). When a restored
failure map is malformed or incomplete, settlement keeps valid buckets and
assigns any part of the stored streak they do not account for to that same
fallback timestamp. The success watermark still governs which failures count.
A repair emits one warning after commit without including URLs or bucket values.
Carrying a legacy aggregate forward from an empty failure map is not a repair
and does not warn.

These history timestamps now refer to attempt start rather than completion;
resend cooldown and successful-history cutoff windows therefore begin at
attempt start as well. Migration initializes existing successful rows' watermark
from their stored (completion-time) ``last_attempted_at``. Failure-drop deletion
is conditional on the inspected attempt still owning the failed history.

If failed history changes or disappears during pre-send pruning, that target is
skipped with ``history_changed`` for the current invocation. A later invocation
reads fresh history and reapplies cooldown/cutoff policy; the stale attempt never
recreates a concurrently dropped row or sends immediately after a newer success.

Page-level count batching and display queries
=============================================

For a page of cards, prepare counts once using a page-sized sequence of target
URL strings supplied by the view. Assign the result to ``webmention_counts``
in the same template context as the existing count tags:

.. code-block:: html+django

    {% load webmention_tags %}
    {% prepare_webmention_counts page_target_urls as webmention_counts %}
    {% for card in page_cards %}
      {% webmention_count card.url as total %}
      {% webmention_count card.url "reply" as replies %}
    {% endfor %}

The helper is also callable from Python. Preparation uses one query selecting
only URL, type and status scalars, then counts in Python. All
subsequent counts for prepared URLs use zero queries, including absent URLs
and types. Counts remain integers for verified top-level mentions only. URLs
outside the prepared page use the same counting path in a single query.
Existing context values with an incompatible shape are ignored. The mapping
is a request-local snapshot: prepare it again after writes rather than caching
it across requests.

Both prepared and standalone counts compare type and verified status exactly
and URLs by the spellings in `Target URL Matching`_, independent of database
collation on SQLite and PostgreSQL. Path case, accents, Unicode composition and
trailing spaces are not normalized. On upgrade,
hosts using a permissive collation may see smaller counts where distinct strings
previously compared equal. SQL filtering only selects candidate rows; no SQL
GROUP BY is used. This reads one small tuple per
candidate mention rather than one aggregate per type, without loading model
instances or ingestion payloads. Supply only the current page's target URLs.
Because a stored fragment is ignored, the query cannot use the index on
``target_url`` and scans the stored mentions once (about 6 ms for 20,000 rows
on PostgreSQL 17). Use the page-level helper on list pages.

``show_webmentions`` defers parent ``spam_check_result``, ``status_token``,
``vouch_url``, ``verified_at``, ``vouch_verified_at`` and ``last_received_at``,
and child ``parsed_h_entry`` and ``content_digest``. Bundled templates use only
loaded presentation fields and render with one ``UNION ALL`` query, including
with a type filter. Separate parent and child projections transfer each large
parent body once. The child projection selects rows under candidate reply
parents, and Python checks the parent's exact type before displaying children.
The result is consumed in chunks
of 100 without a QuerySet result cache; the final model lists still scale with
the displayed parents and children. All verified direct-source identities for
the page share that statement snapshot with parents and children, so a concurrent moderation
commit cannot mix generations during duplicate suppression. SQL equality only
selects candidates: URL spelling, status and requested mention type are checked
again in Python before display preparation, even with case-insensitive database
collations. Parent ordering uses primary key as a stable tie-breaker. Nested
ordering and duplicate suppression follow the rendering rules above. Custom
templates receive model instances. The tag resolves the read database once for
both projections and binds the returned parents and children to that alias.
Accessing a deferred field issues an extra query per instance using that
alias by default. Hosts displaying ingestion metadata should load it
explicitly in a host-owned queryset.

Nested-response write batches
================================

Verified parent processing loads current child identities once and writes new
and existing children in batches of at most 25 using Django's bulk ORM APIs.
This keeps statement size within conservative parameter limits on supported
databases. Duplicate identities use the last validated candidate. First-seen
and creation times survive updates/reappearance, current children refresh
last-seen/verified/modified times, and disappeared children become ``missing``
without deleting historical content. URL validation still precedes writes.
The existing parent row lock, freshness check and child-sync savepoint remain
in place: a failed child batch rolls back all child changes without demoting
an otherwise verified parent. Bulk writes do not emit per-child save signals;
notification hooks remain at the parent processing boundary.

Bounded source runs and history selection
=========================================

``INDIEWEB_WEBMENTION_SOURCE_TOTAL_TIMEOUT_SECONDS`` (default 120, positive
integer seconds) limits one ``send_webmentions`` or ``resend_salmentions`` run,
including its optional source fetch. Discovery and delivery receive the lesser
of their normal request budget and the remaining monotonic source budget.
Already accepted results remain in the returned receipts. Targets whose
delivery cannot start before the deadline return ``unattempted=True`` with
``Source deadline exceeded``. These outcomes do not increment failure counters
or remove history.
If ordinary send selection reaches the deadline and returns no targets, the
sender returns the same unattempted outcome with the source URL in
``target``.
Endpoint discovery that ends after the deadline, whatever its result, also
returns this unattempted outcome, because no delivery started. A delivery POST
that started but timed out without an HTTP response once the deadline passed
returns the same deadline outcome with ``unattempted=False``. Any other
delivery POST outcome (an HTTP status or a non-timeout transport error) that
finishes after the deadline is reported and recorded like any other attempt,
including failure counters and cooldown.
The optional ``deadline`` keyword on sender methods accepts an absolute
``time.monotonic()`` deadline so a host can share one budget across earlier work.
The existing transport budget is cooperative, not a hard process interrupt.

A close failure in an internally created HTTP client leaves the POST outcome
available for the receipt and outbound history. The sender attempts to log a
warning. Callers retain ownership of injected clients.

The sender's ``html_content`` argument accepts HTML or a sequence of already
extracted link hrefs. Supplied hrefs are deduplicated in order and go through
the same URL safety, same-host and fanout checks as hrefs extracted from HTML.

Salmention selection reads only policy fields in bounded chunks and keeps only
admitted historical rows. Current targets retain precedence; historical targets
retain URL order and both fanout caps. ``INDIEWEB_SALMENTION_HISTORY_SCAN_LIMIT``
(default 1000, positive integer) limits historical rows inspected to fill the
remaining slots. Reaching the fanout cap is normal. Exhausting the scan budget
before selection finishes raises ``ValueError`` with an explicit incomplete
selection message before network work. Previews use the same selector. Increase
the limit deliberately or reduce history before retrying; no partial selection
is silently sent.

Outbound history write failures
================================

If an outbound history write raises after an attempt, including the
historical failure drop of a resend, the affected receipt from
``send_webmentions`` or ``resend_salmentions`` includes
``history_error="Outbound history update failed"``. The receipt keeps the
original ``success``, ``status_code`` and any delivery ``error``. The sender
attempts to log a warning with the exception class only. It then processes
remaining targets within the source budget and sends no additional POST for
the affected receipt in that run. The management command prints the
delivery result and history failure and exits with an error. A later run can
deliver the Webmention again if history could not record the first attempt.
When the sender runs inside a caller's database transaction, the history
write and the best-effort claim release each use their own savepoint, so a
failure in either does not abort that transaction.

Historical resend reservations
==============================

Apply migration 0032 before starting updated workers. A historical-only target
is atomically reserved before discovery. The claim reloads cooldown, failure
and success-cutoff policy on the write database and compares that generation
when reserving. Other workers return ``skip_reason=claimed`` or
``history_changed`` without HTTP. No database lock spans network work.

A claim expires after the remaining source budget plus 30 seconds. A crashed
worker therefore permits a later retry without inventing a delivery failure or
cooldown timestamp. Completion records history and clears the claim only for
its live owner. A current-link attempt can update the shared history while
the historical owner retains its claim. A replacement claim or deletion
fences an older completion. If delivery is refused by the deadline, delivery
raises, or the history write raises, the worker makes a best-effort attempt
to release its own claim. The sender attempts to log cleanup failures without
URLs or exception details, and the lease can expire naturally. A deadline
refusal returns a deadline result and leaves delivery history untouched. If
delivery raised, the original exception propagates.
Completion checks the lease clock after acquiring the write reservation, so
a claim that expires while waiting cannot settle history.
The remote HTTP endpoint may already have accepted the request, so a retry
after expiry can deliver it again.

Migration 0029 still revokes duplicate no-scope credentials by keeping the
newest ``modified``/primary-key row unchanged. It now reconciles stable batches
of at most 100 duplicate identities on the migration database alias, within the
migration transaction. A later failure rolls back earlier deletions. Existing
installations that already applied 0029 need no data repair; migration 0030's
non-null uniqueness boundary remains unchanged.

Webmention admin edits
----------------------

The editorial form includes a signed baseline of editable values and the latest
receive timestamp. Display and change POSTs use the Webmention write database;
POSTs lock/reload the current row until validation and save complete (SQLite
reserves its writer first). Only deliberately changed editable fields and the
modification timestamp are saved. Unchanged submitted fields retain their
current values, and processor-owned verification, spam diagnostics, status tokens
and receive timestamps cannot be restored from an old instance. Processor
snapshots and nested results are left intact.

Set the status to ``spam`` to hide a Webmention for good. If the source sends it
again, the processor keeps the status and the stored content, whatever the new
result is. A row the spam checker classified itself (``is_spam`` is true in
``spam_check_result``) is still reprocessed and can become verified again. If
such a verdict is left over on a row that you set to ``spam``, the admin adds
``overruled_by_owner`` to it, so your decision counts. Other
statuses and edited content are not protected: the next receive overwrites them.
To accept repeats again, set the status to anything but ``spam``.

Any deliberate identity, content or status edit conflicts with changes to those
fields or a newer receive timestamp since display. Reload and review before
retrying; missing/invalid baselines also require a reload. A no-op submission
preserves current processor state. Source, target and Vouch URL changes must be
explicit edits, and use the same conflict check. New rows use the normal add form.
