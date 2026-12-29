# Done

Completed backlog items move here from `BACKLOG.md`. Keep entries concise, but include validation and documentation/changelog notes so future contributors can understand what changed.

## 2026-12-29

### Refuse Webmentions whose source redirects to the target

- After fetching the source, the processor compares its final address with the
  target the way the receive endpoint compares the submitted ones, and marks the
  row as failed when both name the same page. This covers synchronous and queued
  processing and rows that were verified before.
- Validation: `uv run ruff check .`, `uv run mypy`, `prek`, `sphinx-build -W`,
  `tests/test_webmention_processor.py`, `tests/test_webmention_endpoint.py`,
  `tests/test_webmention_target_spellings.py` and the other Webmention receive
  tests.
- Documentation: updated `docs/webmention.rst`. Changelog: added an Unreleased
  entry.

### Prepare the 0.8.0 release

- Moved the ``Unreleased`` changelog entries under ``0.8.0 (2026-12-29)`` with a
  note for PyPI users, because ``0.7.0`` and ``0.7.1`` were never published there.
  The entry about the longer IndieAuth ``state`` now names migration ``0033`` too.
- ``pyproject.toml``, ``src/indieweb/__init__.py``, ``docs/conf.py`` and the
  editable ``uv.lock`` entry say 0.8.0.
- Documentation: changelog only.
- Validation: the whole pytest suite and the storage lane on file SQLite, mypy,
  prek, Sphinx ``-W``, ``uv build``, ``twine check``, the SBOM export, wheel
  installs in fresh environments (Python 3.11 and 3.14) and an upgrade of a 0.6.2
  database. The rest of the tox matrix was not run.

### Fix what a walk through the package in real browsers turned up

- Followed the README and the tutorial word for word in a new project and used
  consent, tokens, Micropub, media, Webmention display and the admin in Chromium
  and WebKit at 390 and 1280 px, light and dark.
- Consent answers failed the CSRF check, because `Referrer-Policy: no-referrer`
  makes browsers send `Origin: null`. Django's test client sends no `Origin`, so
  the suite could not notice; the new test submits the form as a browser does.
- The quick start did not name `django.contrib.sites`, which the package needs.
  A test now builds a project from the apps that the README, the start page and
  the tutorial list.
- Long remote text widened the page, the token table was unreadable on phones,
  and refused Webmentions and stale revocations gave no reason.
- `example_project.py` and `client.py` could not complete the flow that the
  contributor guide describes. A test runs one against the other.
- Validation: the affected test files, mypy, all hooks and the strict Sphinx
  build.
- Documentation: `README.rst`, `CONTRIBUTING.rst`, `docs/index.rst`,
  `docs/tutorial.rst`, `docs/webmention.rst`, `docs/api.rst` and
  `docs/development.rst`. Changelog: added Unreleased entries.

### Update locked dependencies

- Ran `uv lock --upgrade-package soupsieve --upgrade-package urllib3`. Only
  soupsieve (4.1 to 4.1.6) and urllib3 (2.8.0 to 2.8.1) changed.
- Validation: `uv lock --check`, the whole pytest suite, mypy, all hooks and the
  strict Sphinx build.
- Documentation: no guide needed a change. Changelog: added an Unreleased entry.

### Make the test suite faster and independent of host load

- `tests/settings.py` uses Django's MD5 password hasher. The default PBKDF2
  hasher took about 0.14 s of CPU time per test user and most of a whole run.
- Four tests failed on a slowed-down host (macOS background band), because a
  child process had to start or finish within a fixed time: both h-card worker
  refusals, the memory limit and the slot that outlives its parent. They now
  wait for the child's marker, and `tests/conftest.py` keeps the wall-clock
  limits of the parse worker out of reach of tests that check something else.
- Other checks of elapsed time compare CPU time or use a clock the test moves:
  expensive sources, the shared parse capacity and the stalled pipe. The token
  lifetime tests compare with the time just before and after the request.
- No test was removed, skipped or relaxed, and no product code changed. One new
  case covers the default slot wait of one second.
- Validation: the whole pytest suite, the storage lane on file SQLite, the
  changed tests five times in a row and the load-sensitive ones once in the
  background band of a busy host.
- Documentation: `docs/development.rst` and `AGENT_LEARNINGS.md`. Changelog: no
  entry, because only tests changed.

### Lock patched sqlparse for development

- Ran `uv lock --upgrade-package sqlparse`. Only sqlparse changed, from 0.6.0 to
  0.6.1.
- Compared both versions with the OSV database. 0.6.0 matches
  `GHSA-xmww-55xg-h3vc` (code injection through generated PHP snippets, which
  this project does not use); 0.6.1 matches none.
- Validation: `uv lock --check` and the whole pytest suite. `uv pip check`
  reports only the overridden Sphinx cap.
- Documentation: no guide needed a change. Changelog: added an Unreleased entry.

### Correct the Micropub handler examples in the guides

- The examples in the README, the start page and the tutorial name
  `supported_post_statuses` and `supported_visibilities`, so a copied handler
  refuses drafts and private posts instead of publishing them.
- The django-cast example called `Post.objects.create()` with fields that do not
  exist on its Wagtail pages. A short list of the real steps replaces it.
- The home page template of the tutorial failed with `TemplateSyntaxError`,
  because it did not load `webmention_tags`. A test compiles the template
  examples of the guides.
- Validation: `sphinx-build -W`, `tests/test_documentation_snippets.py`.
- Documentation: `README.rst`, `docs/index.rst`, `docs/tutorial.rst` and
  `docs/micropub.rst`. Changelog: added an Unreleased entry.

### Stop losing values of Micropub form creates

- `name[]` is read for every property the form create knows, not only for the
  list-shaped ones. The other properties ignore empty values, like the plain
  spelling. The array spelling still wins over the plain one.
- `content[html]` without other text is refused with a Micropub JSON error
  before storage and handler calls.
- Validation: `uv run ruff check .`, `uv run mypy`, `sphinx-build -W`, the
  Micropub test files.
- Documentation: updated `docs/micropub.rst` and `docs/api.rst`. Changelog:
  added Unreleased entries.

### Refuse Webmentions from a page to itself

- The receive endpoint answers `400` before storing, queueing or fetching
  anything when `source` and `target` name the same page. The comparison uses
  the spellings that display and counts already treat as one page. Other pages
  of the site stay valid sources.
- Validation: `uv run ruff check .`, `uv run mypy`, `sphinx-build -W`,
  `tests/test_webmention_endpoint.py`.
- Documentation: updated `docs/webmention.rst` and `docs/api.rst`. Changelog:
  added an Unreleased entry.

## 2026-12-22

### Split the largest modules by responsibility

- `views.py` keeps the views and their wire format. IndieAuth client, redirect
  and PKCE rules moved to `indieauth.py`, the body cap to `body_limit.py`,
  Micropub uploads to `micropub_media.py`, and Micropub request parsing and
  property validation to `micropub_requests.py`. `action` and `url` are read in
  one place for both Micropub views, and update, delete and undelete share one
  path through URL check, policy, authority and handler errors.
- `processors.py` keeps fetching, verdicts and storage. URL spellings moved to
  `webmention_urls.py`, and reading an entry, its author, date and replies to
  `webmention_microformats.py`, with one implementation of the bounded tree walk
  instead of four; every search keeps its own item budget. The unused plain-text
  link check is gone.
- `websub.py` keeps publishing, subscriptions, leases and retention. Receiving a
  delivery, from the size check to the host hook, moved to `websub_delivery.py`;
  `websub_common.py` holds what both need. Loading the two host callables and
  reading the two byte limits exists once.
- `senders.py` keeps discovery, delivery and target selection. Attempts, failure
  streaks, resend claims and the resend policy moved to `outbound_history.py`,
  the only place that changes `WebmentionOutboundTarget` rows.
- All package-managed HTTP clients come from `http_client.new_outbound_client`,
  and `number_settings.py` reads positive integer settings for receiving and
  sending.
- Order, rules and what stays as it is: `specs/2026-12-22_module_boundaries.md`.
- Validation: `uv run ruff check .`, `uv run mypy`, `sphinx-build -W`, the
  affected test files, `uv run pytest` once at the end, and a comparison of old
  and new code on generated input.
- Documentation: API reference in `docs/indieweb.rst`, one reference in
  `docs/micropub.rst`. Changelog: added an Unreleased entry.

### Keep spam decisions, report unreachable targets, refuse malformed Micropub JSON

- Webmention receive: a row the owner set to `spam` keeps its status and
  content on every later receive. Verdicts of the spam checker itself can
  still change. HTML without a charset header is decoded with the encoding it
  declares in its first 1024 bytes.
- Webmention sending: an unreachable target is a failed, recorded and logged
  result instead of being dropped like a target without an endpoint. A `HEAD`
  connection error no longer prevents `GET`. Every 2xx answer is a success.
- Micropub: general MP4 signatures are accepted for `audio/mp4`. JSON creates
  with `properties` need a `type` array and array values, else `400`.
- Validation: `uv run ruff check .`, `uv run mypy`, `sphinx-build -W` and the
  affected test files passed.
- Documentation: updated `docs/webmention.rst` and `docs/micropub.rst`.
  Changelog: added Unreleased entries.

### Refuse Micropub statuses and visibilities a site does not honour

- `MicropubContentHandler.supported_post_statuses` and
  `supported_visibilities` name the values a handler honours. The endpoint
  refuses all others in creates and in `replace`/`add` updates before storage
  and handler calls, with a Micropub JSON error. The default `None` keeps the
  previous behaviour. Form creates forward `visibility`, and two different
  values for one property are refused.
- The bundled blog and static-site examples declare what they support.
- Validation: `uv run ruff check .`, `uv run mypy`, `sphinx-build -W` and the
  Micropub test files passed.
- Documentation: updated `docs/micropub.rst` and `docs/api.rst`. Changelog:
  added Unreleased entries.

### Let sites clean Micropub media uploads before storage

- `INDIEWEB_MEDIA_SANITIZER` names an optional callable that returns the file
  to store or refuses it with `ValueError` (HTTP 415). It covers the media
  endpoint and `photo` files of multipart creates. Any other failure is HTTP
  500 and stores nothing. The default stays unset, so nothing changes without
  the setting.
- Validation: `uv run ruff check .`, `uv run mypy`, `sphinx-build -W` and the
  media test files passed.
- Documentation: updated `docs/configuration.rst`, `docs/micropub.rst` and
  `docs/api.rst`. Changelog: added an Unreleased entry.

### Fix Micropub uploads, Webmention display, delivery and long IndieAuth states

- Micropub: `photo[]` file parts are stored, files in other fields are refused
  before storage, `photo` accepts `{"value", "alt"}` objects, and four common
  audio/video type names pass the upload check.
- Webmention: display and counts find every spelling of the page address that
  target verification accepts, plus `http`/`https`. Matching ignores percent
  escape case and IDNA form, so queued mentions of non-ASCII targets verify.
  Overlong author data is cut or dropped instead of blocking the row on
  PostgreSQL.
- Outbound HTTP keeps the resolver order and falls back to at most two more
  checked addresses on connection errors.
- IndieAuth `state` is stored with up to 1024 characters (migration
  `0034_auth_state_length`).
- Validation: `uv run ruff check .`, `uv run mypy`, `sphinx-build -W` and the
  affected test files passed on SQLite; the Webmention and authorization tests
  also passed with real migrations on a disposable PostgreSQL 17.
- Documentation: updated `docs/micropub.rst`, `docs/webmention.rst`,
  `docs/api.rst`, `docs/indieauth.rst` and `docs/configuration.rst`.
- Changelog: added Unreleased entries, including the migration note.

### Lock patched docutils for documentation builds

- Added the uv override `docutils>=0.23.1,<0.24` and ran
  `uv lock --upgrade-package docutils`. Only docutils changed, from 0.21.2 to
  0.23.2. The override is needed because the locked Sphinx caps docutils, and
  Sphinx 9.2, the first release that accepts 0.23, needs Python 3.13.
- Compared both versions with the OSV database. 0.21.2 matches two advisories
  (`GHSA-c3cf-rq9c-2hg9`, `GHSA-v94f-35v7-v735`), both fixed in 0.23.1; 0.23.2
  matches none.
- Validation: `uv lock --check`, `sphinx-build -W` on Python 3.11, 3.12 and
  3.14, and `tests/test_docs_workflow.py` and `tests/test_project_metadata.py`
  on 3.11 and 3.14 passed. `uv pip check` reports only the overridden Sphinx
  cap.
- Documentation: `docs/development.rst` explains that report. Changelog: added
  an Unreleased entry.

### Lock patched Django versions for development

- Ran `uv lock -P django`. Only Django changed: 5.2.18 to 5.2.20 (Python
  3.11) and 6.1.2 to 6.1.4 (Python 3.12 and newer).
- Compared both versions with the OSV database. The old Django versions
  matched the same 11 advisories (one critical); 5.2.20 and 6.1.4 match none.
- Validation: `uv lock --check`, `uv pip check` and the whole pytest suite
  passed on Python 3.11 with Django 5.2.20 and on Python 3.14 with Django
  6.1.4, as did mypy, Ruff and `sphinx-build -W`.
- Documentation: no guide needed a change. Changelog: added an Unreleased
  entry.

## 2026-12-12

### Update the development filelock constraint

- Ran `uv lock --python 3.11 --upgrade-package filelock`. Only filelock
  changed, from 4.2.9 to 4.5.2. The new constraint requires at least 4.3.0.
- Compared both versions with the open GitHub Dependabot ranges for
  `uv.lock` using `packaging.specifiers.SpecifierSet`. All 30 matched
  4.2.9 and none matched 4.5.2. The ranges were `<4.3.0` (26),
  `>=4.2.1,<=4.2.12` (3) and `>=3.13.2,<=4.2.11` (1).
- On Python 3.11.13, `uv lock --check --python 3.11`,
  `uv sync --locked --python 3.11` and `uv pip check` passed with tox 4.32.0,
  virtualenv 21.15.5 and python-discovery 1.6.1. Verified the interpreter
  with `tox config -e py311-django52 -k base_python` and created a working
  environment with `virtualenv --no-seed --python python3.11`.
- `uv run --locked pytest --no-cov -q tests/test_project_metadata.py` passed
  (9 tests), as did Ruff and mypy. Documented the sync and verification
  steps in `docs/development.rst` and the update in the Unreleased changelog.

## 2026-12-09

### Secure IndieAuth tutorial and adapter examples (round 68 B12, integrated)

- Tutorial validates issued raw bearer keys through `Token.get_for_raw_key`
  (active owner, expiry, malformed headers and storage hashes rejected) and
  uses Web Crypto state plus S256 PKCE that is consumed once; credentials are
  saved only after a validated token exchange. Host adapter examples in the
  Micropub, Webmention and configuration docs are complete and executable.
- Ported from the parked branch `park/r68-indieweb-doc-examples` onto
  `develop`; executable RST/JS example tests run in the normal pytest suite.

## 2026-11-30

### Check static-site staging length before linking (round 242 B02)

- Refuse to publish a staging file whose length differs from the rendered
  UTF-8 document. Preserve the size error if stage cleanup also fails.
- `uv run pytest --no-cov -q tests/test_static_site_micropub_examples.py`
  covers short writes, cleanup errors and successful Unicode publication.
- Updated the Micropub guide and changelog Unreleased.

### Keep confirmed static-site publication results after directory close failures (round 242 B02)

- Log directory close failures after successful stage cleanup and directory
  syncing. Return the published post URL.
- `uv run pytest --no-cov -q tests/test_static_site_micropub_examples.py`
  covers the close regression, collisions and uncertain publication outcomes.
- Updated the Micropub guide and changelog Unreleased.

### Refresh the generated management-command API reference (round 237 B33)

- Generate stubs in a temporary directory and install the command reference.
- The focused docs workflow test reproduced the stale index and now checks
  both command entries, preservation of other pages, and stable regeneration.
- Updated the development guide and changelog Unreleased.

### Keep the last successful docs preview (round 237 B33)

- Build strict Sphinx HTML in a separate directory and replace the local
  preview after the build succeeds.
- `uv run pytest --no-cov -q tests/test_docs_workflow.py` checks both slices.
  The preview test reproduced a late warning overwriting the previous build
  and now checks recovery and opening the new index on retry.
- Updated the development guide and changelog Unreleased.

### Preserve the Sphinx preview promotion error (round 243 B09)

- Attach the restoration error and retained build path to the original
  promotion error. The next invocation attempts to recover the retained build.
- `uv run pytest --no-cov -q tests/test_docs_workflow.py` covers the two rename
  failures and proves recovery on retry.
- Updated the development guide and changelog Unreleased.

### Reclaim interrupted Sphinx preview staging (round 243 B09)

- Reuse one staging path under the preview lock and keep the lock held while
  Sphinx can still write to the stage.
- `uv run pytest --no-cov -q tests/test_docs_workflow.py` covers parent and
  child interruption, inherited lock ownership, and a clean retry.
- Updated the development guide and changelog Unreleased.

## 2026-11-26

### Webmention metadata admission (round 224 B07)

- `reject-unrepresentable-microformat-published-instants`: `_extract_published`
  drops a parsed timestamp whose UTC instant (or, for a naive value, its
  default-zone reading) is outside the calendar or within a day of its edges, so the mention verifies with
  an empty `published` instead of an `OverflowError` on save.
- `resolve-author-fragments-only-against-their-document`: the local `id`
  lookup for an author fragment runs only when the defragmented reference
  matches the final fetched source URL; URL matching and fallbacks are
  unchanged.
- `uv run pytest --no-cov -q tests/test_webmention_processor.py` — the nine
  new regression cases failed before the fix and pass afterward.
- Updated the Webmention guide (authorship, published dates) and changelog
  Unreleased.

### Reject incomplete Micropub upload spool writes (round 222 B05)

- A partial spool write now returns HTTP 500 before publishing any file in the request.
- `uv run pytest --no-cov -q tests/test_micropub_media.py::test_micropub_create_rejects_short_spool_write_before_storage`
  reproduced HTTP 201 before the fix and passed afterward.
- Updated the Micropub guide and changelog Unreleased.

### Restore earlier WebSub verification after failed retries (round 222 B05)

- Restore a valid pending mode, staged secret, and lease data after a failed
  hub request. Keep the newer generation and failure diagnostics.
- `uv run pytest --no-cov -q tests/test_outbound_state.py -k 'failed_subscription_retry or failed_unsubscribe_retry or old_subscription_result'`
  passed after all five new regression cases failed before the fix.
- Merge review follow-up: restore only an earlier request whose POST
  completed, because preparation clears `last_request_at` while a request is in
  flight. Keep lease edits saved during the failed request. A request that
  fails after its own callback verified it still records its diagnostics
  (`test_failed_request_after_callback_records_completion`).
  `test_failed_retry_does_not_restore_overlapping_in_flight_retry` and
  `test_failed_retry_keeps_lease_edits_saved_while_in_flight` failed before this
  follow-up and pass afterward. The shared staged secret across overlapping
  subscribe retries predates this round and is tracked in `BACKLOG.md`.
- Updated the WebSub guide and changelog Unreleased.

### Isolate lease warnings and count committed prune batches (round 220 review)

- Compute WebSub lease bounds without logging and log each warning in its own
  atomic block, so a handler's failed database write or commit cannot break
  verification on the subscription's write database.
- Count a committed prune batch through the first `on_commit` callback, so a
  host callback's database error cannot hide it.
- New regression tests failed before the repair; full pytest and
  `tox -e storage-postgres` passed.

### Preserve WebSub verification when lease-bound warnings fail (round 220 B19)

- Keep the existing lease defaults and clamping when a warning handler raises.
- All four warning-failure cases failed before the fix and passed with
  `uv run pytest --no-cov tests/test_websub_subscriber.py`.
- Updated the WebSub guide and changelog Unreleased.

### Preserve the WebSub prune outcome when receipt output fails (round 220 B19)

- Report the cutoff and the committed, pending, or dry-run count on receipt
  write or flush failure.
- All four receipt-failure cases failed before the fix and passed with
  `uv run pytest --no-cov tests/test_prune_websub_delivery_attempts.py`.
- Updated the README, WebSub guide and changelog Unreleased.

### Settle WebSub requests when the subscription was removed (round 216 B02)

- Return a failure result if the prepared row disappears during the hub
  request. Keep the hub HTTP status when available.
- The regression reproduced `DoesNotExist` after HTTP acceptance, rejection
  and a transport failure. All three cases passed after the fix, including
  with migrations and file-backed SQLite. `just check`, `just hooks` and the
  strict Sphinx build passed.
- Updated the WebSub guide and changelog Unreleased.

### Report committed WebSub delivery-attempt pruning after failure (round 216 B02)

- Count deletions after each batch commits on the write database. The command
  reports the committed count when a later batch fails.
- The focused commit-failure regression failed before the fix and passed after
  it. Validated with `just check`, `just hooks` and
  `uv run sphinx-build -W -b html docs docs/_build/html`.
- Updated the README, WebSub guide and changelog Unreleased.

### Preserve WebSub results on client close failure (round 213 B11)

- Keep settled publisher results and an active notification error when
  closing an owned client raises. Callers keep ownership of injected clients.
- Both new regressions reproduced the close error before the fix.
  `uv run pytest --no-cov -q tests/test_websub.py tests/test_notify_websub_command.py`
  passed after the fix. `just check` passed with 95.05% coverage, and the
  configured hooks and strict Sphinx build passed.
- Updated the WebSub guide and changelog Unreleased.

### Keep WebSub hub failures local when logging raises (round 213 B11)

- Record the failed hub before attempting the warning and continue notifying
  the remaining hubs in order if a logging handler raises.
- The focused pytest regression reproduced the handler exception before the
  fix and passed after it. `just check` passed with 95.04% coverage.
- Updated the WebSub guide and changelog Unreleased.

### Preserve Webmention POST outcomes on client close failure (round 209 B40)

- Apply the owned-client cleanup policy to POST delivery and keep the resulting
  success or failure available for outbound history.
- Four focused pytest cases reproduced the cleanup error before the fix.
  Also checked that injected clients stay open. The full `uv run pytest -q`
  suite, Ruff, mypy and Sphinx passed.
- Updated the Webmention guide and changelog Unreleased.

### Return Webmention receipts on local history write failures (round 209 B40)

- Preserve delivery outcomes and continue sending to other eligible targets
  when recording an outcome raises. Use the existing exact-claim cleanup
  for affected historical resends.
- Focused pytest cases reproduced the lost receipts and missing command
  diagnostics before the fix. They cover continued delivery and claim fencing.
  `uv run pytest -q` and all twelve default `uv run tox` lanes passed.
- Run the history write and the best-effort claim release in savepoints
  when the caller is already inside a transaction. PostgreSQL storage
  regressions showed the swallowed errors aborting the caller's transaction
  before the fix.
- Updated the Webmention guide and changelog Unreleased.

### Bound Webmention stdin readiness waits (round 211 B05)

- Limit each readiness wait to one second within the source deadline.
- The new pipe test reproduced an `OverflowError` with a large timeout
  before the fix. All 59 tests in `tests/test_send_webmentions_admission.py`
  passed after it, including the real stalled-pipe deadline check.
- `uv run pytest` passed with 4,091 tests. Ruff and mypy passed.
- Updated the Webmention guide and changelog Unreleased.

### Capture the Webmention command deadline per invocation (round 211 B05)

- Pass the same invocation-local deadline through source admission,
  discovery and delivery in each command mode.
- The overlap regression reproduced delivery with the other invocation's
  deadline. Its sequential control and both command test modules passed
  after the fix (`uv run pytest --no-cov -q tests/test_send_webmentions_command.py
  tests/test_send_webmentions_admission.py`).
- `uv run pytest -q` passed with 4,093 tests and 95.04% coverage.
  Ruff, mypy, the configured hooks and the strict Sphinx build passed.
- All 12 default `uv run tox -p 2` lanes passed, including migrations and
  file-backed SQLite. The sandbox blocked PostgreSQL startup at `shmget`.
- Updated the Webmention guide and changelog Unreleased.

### Preserve WebSub notification totals on output failure (round 215 B02)

- Report settled delivery totals if writing or flushing the command output
  fails. The WebSub guide and changelog Unreleased document the result.
- The write and flush regressions failed before the fix. Validated with
  `uv run --frozen pytest --no-cov -q tests/test_notify_websub_command.py`.

### Restore WebSub subscription state before failure logging (round 215 B02)

- Record the failure and restore the active subscription before warning about
  a failed hub request. The WebSub guide and changelog Unreleased cover it.
- The warning regression failed before the fix. Validated with
  `uv run --frozen pytest --no-cov -q tests/test_websub_subscriber.py`.

### Reserve the SQLite writer before WebSub preparation (round 215 B03)

- Pin subscription preparation and request result writes to one write
  alias. Take the SQLite writer reservation before reading the row.
  Updated the WebSub guide and changelog Unreleased.
- The two-connection file SQLite regression failed with a lock upgrade
  error before the fix and passed afterward with file SQLite and
  `uv run pytest --migrations --no-cov -q tests/test_outbound_state.py`.

### Commit WebSub subscription preparation before the hub POST (round 215 B03)

- Refuse enclosing write transactions before preparation or transport.
  The WebSub guide covers autocommit and transactional request wrappers.
  Updated changelog Unreleased.
- Both transaction-ownership regressions failed before the fix. A separate
  connection verifies the committed pending request during the hub POST.
  Validated with file SQLite and
  `uv run pytest --migrations --no-cov -q tests/test_outbound_state.py`.

## 2026-11-25

### Make Webmention display null ordering portable (round 204 B12)

- Put dated parents before undated parents while keeping creation-time and
  primary-key ties deterministic in the single display query.
- The display query regression failed on SQLite before the fix because the
  UNION omitted explicit null placement. It now passes in `uv run pytest`.
  PostgreSQL SQL compilation also emits `NULLS LAST`.
- Updated the Webmention guide and changelog Unreleased.

### Skip child payloads under non-reply parents (round 204 B12)

- Filter the child projection by parent reply type in the single display
  query while keeping exact type checks and all verified direct suppression URLs.
- The reclassification regression previously received twelve extra child rows.
  It now passes in `uv run pytest`, checking child transfer and suppression
  by the reclassified parent's direct source URL.
- Updated the Webmention guide and changelog Unreleased.

### Refuse unsupported drafts in the Micropub blog examples (round 198 B16)

- Refuse draft creates before writing a row and remove the draft configuration.
- `uv run pytest --no-cov -q tests/test_micropub_blog_examples.py` covers both
  handlers at the HTTP endpoint. Both published the draft before the fix.
- Updated the Micropub guide and changelog Unreleased.

### Sync static-site publication after staging cleanup errors (round 198 B16)

- Attempt the full directory sync chain after a successful link and keep
  additional failures on the cause of the publication uncertainty error.
- The `cleanup` and `cleanup_and_leaf` cases of
  `test_local_publication_failure_distinguishes_safe_retry_and_uncertainty`
  failed before the fix and pass afterward.
- Updated the Micropub guide and changelog Unreleased.

### Preserve the static-site Micropub publication refusal (round 198 B16)

- Keep the original pre-publication exception and attach stage cleanup details.
- Both `preserves_refusal` cases in `tests/test_static_site_micropub_examples.py`
  failed before the fix and pass afterward.
- Updated the Micropub guide and changelog Unreleased.

### Check the static-site Micropub staging identity (round 198 B15)

- Hold the file descriptor through linking and cleanup and compare its identity
  with the staging name before either operation.
- Both `replaced_stage` cases in `tests/test_static_site_micropub_examples.py`
  failed before the fix and pass afterward.
- Updated the Micropub guide and changelog Unreleased.

### Close the static-site Micropub staging descriptor (round 198 B15)

- Keep ownership of the descriptor across buffered stream setup.
- The `fdopen_fails` regression in `tests/test_static_site_micropub_examples.py`
  detected the leak before the fix and passes afterward.
- Updated the Micropub guide and changelog Unreleased.

### Recheck the Webmention discovery deadline after parsing (round 195 B11)

- Check the shared deadline after parsing and validating the endpoint from
  the GET response's Link header or HTML.
- `uv run pytest --no-cov -q tests/test_webmention_sender.py -k rechecks_budget_after_parsing`
  passed all six cases. Four reproduced the expired results before the fix.
- Updated the outbound timeout docs, Webmention usage and changelog Unreleased.

### Preserve Webmention discovery results during client cleanup (round 195 B11)

- Attempt one close for the discovery client's resources. Preserve the result
  if closing or logging fails. Injected clients remain caller-owned.
- `uv run pytest --no-cov -q tests/test_webmention_sender.py -k 'owned_close_fails or discovery_close_fails or from_link_header'`
  covered discovery results, continued sending and injected client ownership.
  All five new close-failure cases failed before the fix.
- Updated Webmention usage and changelog Unreleased.

### Preserve Salmention deadline outcomes during claim cleanup (round 191 B08)

- Release historical claims best-effort after a deadline outcome or delivery
  exception, keeping delivery history intact and preserving finite claim expiry
  when cleanup fails.
- Validation: outbound deadline and claim regression tests, the default suite
  with Ruff and mypy, and local SQLite storage checks.
- Documentation: updated `docs/webmention.rst` and the Unreleased changelog.

### Preflight the Webmention command source URL (round 191 B08)

- Apply the sender's HTTP(S) admission before resolving command content in
  ordinary, Salmention and dry-run modes.
- Validation: command admission, delivery and display regression tests;
  ``uv run ruff check .``, ``uv run ruff format . --check``,
  ``uv run mypy``, and ``uv run pytest``.
- Documentation: updated `docs/webmention.rst` and the Unreleased changelog.

## 2026-11-17

### Prepare the 0.7.1 release

- Tag ``0.7.0`` was pushed from the validated release commit while the
  authorization redirect confinement fix below landed on ``develop``. 0.7.1
  merges that fix on top of 0.7.0 and moves its two changelog entries under
  ``0.7.1 (2026-11-17)``; the version files and the editable ``uv.lock`` entry
  say 0.7.1.
- Documentation: changelog only.
- Validation: the same release gates as 0.7.0 on the merged tree (pytest,
  mypy, prek, Sphinx ``-W``, ``tox p -p 4``, ``uv build``, ``twine check``,
  ``just sbom`` and a fresh-environment wheel install).

### Prepare the 0.7.0 release

- Moved the ``Unreleased`` changelog entries under ``0.7.0 (2026-11-17)`` and
  bumped the version in ``pyproject.toml``, ``src/indieweb/__init__.py``,
  ``docs/conf.py`` and the editable ``uv.lock`` entry. 0.7.0 is a minor
  release because the entries include breaking changes (Python 3.10 dropped,
  signed WebSub deliveries required by default, stricter IndieAuth and
  Micropub validation).
- Documentation: changelog only; the release process in
  ``docs/development.rst`` is unchanged.
- Validation: ``uv run pytest`` (3867 passed, 77 skipped), ``uv run mypy``,
  ``uv run prek run --all-files``,
  ``uv run sphinx-build -W -b html docs docs/_build/html``, ``tox p -p 4``
  (12 environments), ``uv build``, ``uvx twine check`` and ``just sbom``; the
  built wheel installs and migrates in a fresh Python 3.13 environment.

### Authorization redirect confinement (security audit 2026-11-17; scout round 123 B07)

- Allowlist matching uses ``urlsplit`` so exact entries compare the complete
  path including ``;`` parameters; prefix entries reject ``..;``/``.;``
  segments. ``_append_redirect_params`` drops pre-existing reserved response
  keys (``code``, ``state``, ``me``, ``iss``, ``error``,
  ``error_description``, ``error_uri``) before adding the server's values.
- New regression file ``tests/test_redirect_uri_confinement.py`` against the
  unfixed code: 10 failed, 5 passed (the passing cases are positive controls);
  after the fix: 15 passed. Review round 1 found that ``urlunparse`` dropped an
  empty trailing ``;`` from the delivered path; redirects now use
  ``urlsplit``/``urlunsplit`` (4 more cases, 19 passed).
- Validation: `just lint`; `just typecheck`; `just test`; `uv run prek run --all-files`.
- Documentation: `docs/indieauth.rst` (allowlist path identity, reserved
  response keys) and `docs/configuration.rst` (allowlist). Changelog: two
  Unreleased entries.

### Webmention receive writer transaction (round 128 B12: 23)

- Resolve the parent write alias once; pin its lookup, lock, Vouch/outcome
  saves and refreshes, snapshot reads/writes, child batches and helper
  savepoints to that connection. Keep collection outside the transaction and
  notifications after the writer commit. Preserve stale-outcome refusal and
  independent helper rollback.
- Fresh develop baseline: `8e47b4c6e9ad3cf7efbe462546270cc9affe254d`.
  New regression file against the unfixed processor: 10 failed, 3 passed and
  one PostgreSQL-only skip. Focused processor, child-query and routed tests
  after the fix: 203 passed, one PostgreSQL-only skip.
- Validation: `just lint`; `just typecheck`;
  `uv run pytest --no-cov tests/test_webmention_database_authority.py tests/test_webmention_processor.py tests/test_nested_response_queries.py`.
  Full shared gates are recorded with the following round 128 slice.
- Added the routed regression file to both existing local storage lanes.
  PostgreSQL could not start inside the sandbox (`shmget: Operation not
  permitted`). Attempted routed gate, blocked during DB setup:
  `DJANGO_SETTINGS_MODULE=tests.settings_postgres INDIEWEB_TEST_POSTGRES_PORT=55428 uv run pytest --migrations --no-cov tests/test_webmention_database_authority.py`.
  Merge validation outside the sandbox against disposable Docker
  PostgreSQL 17: `INDIEWEB_TEST_POSTGRES_PORT=55428 uv run tox -e storage-postgres`
  (611 passed, no skips) and the focused routed/nested/processor files on
  PostgreSQL (256 passed, no skips), so the `pg_blocking_pids` row-lock oracle
  ran and passed.
- Merge review follow-up: `process_queued_webmention()` now loads the queued
  row from the Webmention write database, so a lagging read replica cannot
  hide it or pass an older stored Vouch URL. Regression
  `test_queued_processing_loads_row_from_writer_not_read_replica` failed
  (2 of 2) before the fix.
- Docs: `docs/webmention.rst` receive routing/failure isolation and
  `docs/development.rst` gate recipe; `docs/changelog.rst` Unreleased and
  `BACKLOG.md` synchronized. No schema or version change.

### Nested display parent database identity (round 128 B12: 24)

- Use the child's database identity for lazy parent verification. Trust cached
  parents only on that same alias; recheck a cross-database prefetch on the
  child's database. Missing parents and nonverified children remain hidden.
- Regression proof before the fix: 10 failed and 40 passed. After the fix,
  all 50 new cases pass (lazy/joined/prefetched loading, opposite same-PK
  parent states, nonverified children and missing-parent controls).
  Focused model/routing tests: 96 passed, one PostgreSQL-only skip.
- Added these display regressions to both existing local storage lanes.
  Docs: `docs/webmention.rst`; `docs/changelog.rst` Unreleased and
  `BACKLOG.md` synchronized. No schema migration or version bump.
- Shared round 128 validation: `uv sync --frozen --python 3.13`;
  `just lint`; `just typecheck`; `just test` (3,803 passed, 77 expected
  skips, 94.61% coverage against the 88% gate); `uv run ruff check .`;
  `uv run ruff format --check .`; `uv run prek run --all-files`
  with workspace-local caches; `uv run sphinx-build -W -b html docs docs/_build/html`;
  `uv run python -m django check --settings=tests.settings`;
  `uv run python -m django makemigrations --check --dry-run --settings=tests.settings`.
- All twelve configured tox environments passed: ten supported Python/Django
  combinations plus real migrations and required file SQLite storage. Each
  full suite passed 3,803 tests with 77 expected skips; SQLite storage passed
  607 with two expected PostgreSQL-only skips. Parallel execution used a
  private copy of `tox.ini` with only `COVERAGE_FILE={env_dir}/.coverage`
  added, keeping per-environment coverage data separate. Invocation:
  `uv run tox -c /Users/jochen/workspaces/ws-work-planning/coordination/codex/logs/cx-r128-django-indieweb/tox-parallel.ini --root /Users/jochen/workspaces/ws-cx-cx-r128-django-indieweb/django-indieweb --workdir /Users/jochen/workspaces/ws-cx-cx-r128-django-indieweb/django-indieweb/.tox -p 4 --parallel-no-spinner`.
- PostgreSQL storage gate attempted but blocked at database connection setup
  by the sandbox: `INDIEWEB_TEST_POSTGRES_PORT=55428 uv run tox -e storage-postgres`.
  The targeted routed-lock gate recorded above is also blocked; both must
  run against disposable synthetic PostgreSQL outside the sandbox before merge.

### Strict profile JSON admission (round 122 B12: 29)

- Reject exact duplicate JSON members at every depth and nonfinite constants
  in the profile admin decoder. The shared h-card envelope rejects nonfinite
  floats (including overflowing literals) and non-JSON Python values before
  normalization, serialization or field derivation. Existing byte/tree limits
  and normalized-name collision checks remain in force.
- Pre-fix regression: 22 failures; valid Unicode and nested extension JSON
  already passed. Admin refusal preserves both the stored card and derived
  fields. Focused profile/admin/h-card validation: 93 passed, two expected
  in-memory SQLite concurrency skips.
- Docs: `README.rst` and `docs/h-card.rst`; `docs/changelog.rst` Unreleased
  and backlog synchronized, no version bump. Shared validation below.

### Current source-read bearer authority (round 122 B12: 30)

- Reuse the existing exact bearer authority fence immediately before all four
  entry/media source handlers, after handler construction and URL/client
  policy hooks. Refresh identity, owner activity, expiry and required scope
  from the writer; give successful handlers the current writer-side owner.
  Retain mutation fences and hold no database locks across host code.
- Pre-fix regression: 148 failures, including stale replica grants and active
  grants returning the replica owner. Middleware-level regressions cover
  revocation, rotation, expiry, owner transfer/deactivation, changed client/me
  identity and removed scope during setup and configured policies. Eight
  two-connection cases cover a committed change while host setup/policy waits.
- Include the new regressions in existing SQLite/PostgreSQL storage lanes.
  Docs: `docs/micropub.rst` and `docs/development.rst`;
  `docs/changelog.rst` Unreleased and backlog synchronized, no version bump.
- Shared validation: `uv sync --frozen --python 3.13`; `uv run pytest`
  (3,740 passed, 76 skipped; 94.60% coverage against the 88% gate);
  `uv run mypy`; `uv run ruff check .`; `uv run ruff format --check .`;
  `uv run prek run --all-files` with workspace-local `PREK_HOME`;
  `uv run sphinx-build -W -b html docs docs/_build/html`;
  `uv run python -m django check --settings=tests.settings` and
  `uv run python -m django makemigrations --check --dry-run --settings=tests.settings`.
- Full configured tox matrix passed all twelve environments: ten supported
  Python/Django combinations, the real-migration suite and required file
  SQLite storage. An identical private `tox.ini` added only per-environment
  coverage paths for parallel execution. Every full suite passed 3,740 tests
  with 76 expected skips; SQLite storage passed 544 with one PostgreSQL-only
  skip, including all eight new two-connection source-read cases.
- PostgreSQL storage lane (run at merge, outside the sandbox, against a
  disposable synthetic `postgres:17` server):
  `INDIEWEB_TEST_POSTGRES_PORT=<port> uv run tox -e storage-postgres`
  passed 545 tests, including all eight two-connection source-read cases and
  the writer/replica regressions. No live database was used.
- No stored-row migration is needed: Django's SQLite `JSON_VALID` column
  check and PostgreSQL `jsonb` both refuse `NaN`/`Infinity`, so such values
  previously failed at the database (verified with a throwaway SQLite probe)
  and are now refused as a field error before saving.

## 2026-11-16

### Bounded Webmention command input (round 105 B21: 43)

- Admit direct HTML and incremental UTF-8 stdin before parsing, using the
  existing fetch byte limit with a finite default and the shared source
  deadline. Wait for descriptor readiness within that deadline so a stalled
  pipe cannot hold the command indefinitely. Empty and exact-limit inputs
  remain valid; oversized, invalid and late inputs never reach discovery/send.
- Pre-fix regression: 14 failing cases, including oversized/multibyte input,
  late trickle, stalled pipe, invalid UTF-8 and disabled network byte cap.
- Shared validation for B21 is recorded below.
- Docs: command input/admission contract in `docs/webmention.rst`;
  `docs/changelog.rst` Unreleased updated; backlog synchronized, no version bump.

### Private Webmention command diagnostics (round 105 B21: 44)

- Apply configured URL redaction to fetch messages, ordinary delivery and
  dry-run output, Salmention results and previews. Display numeric HTTP
  statuses and fixed categories; fingerprint arbitrary error text and
  selection exceptions. Allowlist provenance labels and suppress raw
  exception chains in controlled command errors.
- Pre-fix regression: 16 failing privacy cases in passthrough/redact modes,
  with synthetic userinfo/query/fragment/path-parameter credentials and
  hostile control text. Final command/admission/privacy/maintenance suite:
  88 passed, including absent endpoints in redact mode and policy-drop labels.
- Shared validation: `uv sync --frozen --python 3.13`; `uv run pytest`
  (3,498 passed, 68 skipped, 94.50% coverage against the 88% gate);
  `uv run mypy`; `uv run ruff check .`; `uv run ruff format --check .`;
  `uv run prek run --all-files` with private `PREK_HOME`;
  `uv run sphinx-build -W -b html docs docs/_build/html`;
  `uv run python -m django check --settings=tests.settings` and
  `uv run python -m django makemigrations --check --dry-run --settings=tests.settings`.
- Full configured tox matrix passed all twelve environments: ten supported
  Python/Django combinations (3.11–3.14 / Django 5.2 and 3.12–3.14 /
  Django 6.0 and 6.1), the real-migration suite and required SQLite storage.
  Each full suite passed 3,498 tests with 68 expected skips; SQLite storage
  passed 363 with one PostgreSQL-only skip. The parallel run used an identical
  private copy of `tox.ini` with only per-environment coverage paths added.
- Required PostgreSQL gate
  `INDIEWEB_TEST_POSTGRES_PORT=55491 uv run tox -e storage-postgres`
  could not connect to a disposable server. Local `initdb` is blocked by the
  sandbox (`shmget: Operation not permitted`). Merge validation then ran it
  against a disposable PostgreSQL 17 container: 364 passed.
- Merge review follow-up: transport failure class names (`ConnectError`,
  `ReadTimeout`, `response too large (...)`) and the remaining fixed
  Salmention policy strings stay visible instead of being fingerprinted, the
  historical-drop marker is reported once, and ordinary send rows without an
  endpoint omit the `->` part instead of printing a digest of an empty URL in
  redact mode. Regression tests fail on the pre-review code.
- Docs: command privacy/status contract in `docs/webmention.rst`;
  `docs/changelog.rst` Unreleased updated; backlog synchronized, no version bump.

## 2026-11-15

### WebSub empty field selection (round 101 B17: 34)

- Return before passive encryption when `WebSubSubscription.save` receives
  explicitly empty `update_fields`. Active/pending ciphertext, in-memory
  timestamps and the database remain unchanged; real partial saves still
  migrate both secrets to the primary key. The locked diagnostic path is
  unchanged.
- Pre-fix regression: empty set/list/tuple each issued an unexpected UPDATE.
  Focused persistence/subscriber/diagnostic tests: 124 passed.
- Shared validation: `uv sync --frozen --python 3.13`; `uv run pytest`
  (3,464 passed, 68 skipped, 94.43% coverage against the 88% gate);
  `uv run mypy`; `uv run ruff check .`; `uv run ruff format . --check`;
  `uv run prek run --all-files` with private `PREK_HOME`;
  `uv run sphinx-build -W -b html docs docs/_build/html`;
  `uv run python -m django check --settings=tests.settings` and
  `uv run python -m django makemigrations --check --dry-run --settings=tests.settings`.
- Required real-migration/storage lanes:
  `uv run tox -e py313-django52-migrations,storage-sqlite` passed (3,464 passed,
  68 skipped in the migration suite; 363 passed and one PostgreSQL-only skip
  in the file-backed SQLite storage suite).
- Full `uv run tox` passed all ten supported Python/Django combinations
  (Python 3.11–3.14 / Django 5.2; Python 3.12–3.14 / Django 6.0 and 6.1),
  plus the migration and SQLite storage lanes. Each matrix suite passed
  3,464 tests with 68 skips and exceeded the configured coverage gate.
- PostgreSQL gate `INDIEWEB_TEST_POSTGRES_PORT=55491 uv run tox -e storage-postgres`
  could not connect to a disposable server. Local PostgreSQL 17 initialization
  was blocked by the sandbox (`shmget: Operation not permitted`); this is not
  a passing PostgreSQL result.
- Docs: no-op/key-rotation contract in `docs/websub.rst`; Unreleased note in
  `docs/changelog.rst`; backlog status synchronized. No version/schema bump.
  Cross-family review and merge are deferred to the external reviewer.

### WebSub historical encryption-prefix collision (round 101 B17: 35)

- Migration 0021 recognizes reserved-prefix ciphertext only after authenticated
  decryption with the primary/fallback keys. Other prefix-looking legacy text
  is encrypted intact; reverse migration restores its exact text. Empty values
  stay empty, authenticated tokens are not encrypted twice, and existing
  routed/atomic rollback behavior and value-free errors are preserved.
- Pre-fix historical MigrationExecutor journeys failed on both database aliases:
  literal-prefix secrets were unreadable after upgrade. The fixed journeys
  cover active/pending normal, prefix-only, malformed-token, Unicode and empty
  values, HMAC verification, authenticated fallback tokens, retry idempotence,
  untouched other databases and real reverse migrations.
- Focused prefix/database-boundary/security-migration tests: 10 passed.
  Shared full validation and PostgreSQL restriction are recorded above.
- Docs: migration semantics, required keys and explicit recovery for already
  affected rows in `docs/websub.rst`; Unreleased note in `docs/changelog.rst`;
  backlog status synchronized. Already applied migrations are not rerun;
  no automatic reinterpretation of unreadable runtime ciphertext or version bump.

## 2026-11-14

### Current token authority (round 91 B21: 54, 55)

- Introspection captures immutable caller/target authority before host policy,
  rechecks client policy, then reloads both grants with owners in one statement
  on the token write database. Changed credentials/metadata, owner transfers,
  inactive owners and expiry fail closed without active metadata. No lock is
  held across the hook; existing no-store/CORS behavior is retained.
- Browser revocation locks the owned row (`select_for_update`) on the token
  write database, then deletes with the current owner predicate; the lock also
  covers non-fast-delete paths caused by host `Token` delete signals or
  relations. Foreign, missing and transferred grants return the same private
  404.
- Pre-fix regressions returned active metadata after hook-time revocation,
  expiry, rotation, transfer, deactivation or metadata changes, and deleted a
  transferred grant. Deterministic two-connection hook/DELETE races also prove
  the old failures and pass with the fix on file SQLite.
- Validation shared with B22: `uv sync --frozen --python 3.13`; `uv run pytest`
  with `DJANGO_INDIEWEB_TEST_SQLITE_PATH` pointing to a private file database:
  3,257 passed, 94.14% coverage (88% gate), four SQLite ResourceWarnings.
  `uv run tox -e storage-sqlite`: 200 passed with migrations on Django 5.2;
  main suite used Python 3.13 / Django 6.1. `uv run mypy`, `uv run ruff check .`,
  `uv run ruff format --check .`, `uv run prek run --all-files`, strict
  `uv run sphinx-build -W -b html docs docs/_build/html`, Django system check
  and `makemigrations --check --dry-run` passed.
- PostgreSQL was first blocked in the sandbox (`shmget: Operation not
  permitted`), then validated outside it against disposable PostgreSQL 17:
  `INDIEWEB_TEST_POSTGRES_PORT=55491 uv run tox -e storage-postgres` 203 passed,
  plus every PostgreSQL step of `.github/workflows/state-transitions.yml`.
- Review follow-up: revocation now takes the row lock described above;
  `test_revoke_locks_grant_on_collector_delete_path` (PostgreSQL, also in the
  state-transitions workflow) connects a `Token` `pre_delete` receiver and
  proves a concurrent transfer waits for the revocation.
  `test_introspection_rechecks_client_policy_after_authorizer` covers client
  policy that starts refusing the caller (401) or target (`active: false`)
  during the authorizer hook. Both fail on the pre-fix code. Final local run:
  3,197 passed, 63 skipped, 94.00% coverage; `storage-sqlite` 202 passed,
  1 PostgreSQL-only skip.
- Docs: `docs/indieauth.rst`, concurrency instructions in
  `docs/development.rst`; Unreleased notes in `docs/changelog.rst`.
  Backlog status updated; no schema/version changes. Cross-family review and
  merge are deferred to the external reviewer.

### Bounded private browser protocols (round 91 B22: 56, 57)

- Token inventory renders at most 50 owned grants per page, ordered by descending
  creation time and primary key. Django pagination supplies invalid-page
  fallback and accessible Previous/Next links; every page and revoke response
  retains its private policy.
- WebSub callback dispatch applies private/no-store and no-referrer headers to
  challenge/denial success, stale/unknown/malformed refusals and rate limits.
  Preserve CSRF exemption and all-database request-transaction opt-out.
- Pre-fix regressions failed for unbounded inventory and reusable/missing-private
  challenge responses. Timestamp-tied grants now traverse without duplicates
  or omissions with one COUNT and one bounded SELECT per page. Real Django cache
  middleware cannot replay a consumed challenge or denial acknowledgement.
- Validation: shared full gates and blocked PostgreSQL lane recorded under B21;
  focused authority/browser/WebSub suites: 160 passed on file SQLite.
  New tests are included in both existing local storage lanes.
- Docs: `docs/indieauth.rst`, `docs/websub.rst`, `docs/development.rst`;
  Unreleased notes in `docs/changelog.rst`. Backlog status updated;
  no schema/version changes.

### Admin current-state ownership (round 93 I1: 33–35)

- `indieweb-credential-admin-view-only-write-boundary`: Auth/Token change
  permission is disabled, including forged superuser save POSTs. Inspection
  cannot save consumed/revoked/rotated credentials; view and delete permissions
  remain independent.
- `indieweb-webmention-admin-background-write-fence`: reuse the signed-baseline
  and current-row locking mechanism from the WebSub admin. Save only deliberate
  editorial fields; identity/content/status edits conflict with newer editorial
  or receive state. No-op forms preserve current processor fields and diagnostics.
- `indieweb-profile-admin-stale-card-conflict`: signed content revisions fence
  the locked profile save. Conflicts display current content for explicit review
  and resubmission; h-card derivation and quick-access fields remain atomic.
- Regression coverage includes real admin clients, two profile editors,
  deleted/rotated grants, a real processor failure, invalid/foreign signatures,
  explicit URL edits and independent-connection writer serialization. Eight
  original-source regressions failed before the fixes.
- Validation shared with I2 below. Documentation: README, IndieAuth, Webmention
  and h-card admin contracts updated. Changelog: Unreleased; no version bump
  or schema migration. External review/merge remains pending on the parked branch.

### Bounded authoritative lookup (round 93 I2: 36–38)

- `indieweb-rate-config-finite-integer-admission`: reject nonfinite, fractional,
  boolean and out-of-range settings through the existing ignore-invalid policy.
  Exact positive integers/string integers remain supported up to 2,147,483,647.
- `indieweb-browser-token-inventory-database-affinity`: use the token write
  database for inventory and pagination, matching issuance and owner-fenced
  revocation. A real two-alias client test uses colliding owner/grant IDs and
  different replica/authority inventories; replica and foreign grants survive.
- `indieweb-canonical-profile-lookup-retained-match-bound`: stop canonicalization
  on the second match with one retained ID and 500-row streaming chunks. Exact
  precedence and unique/no-match behavior remain intact. Log ambiguity without
  counting the catalog or enumerating identities.
- Twelve original-source regressions failed before the fixes. With I1, all 40
  new focused tests pass on file SQLite. New tests also join the existing local
  storage lanes; no workflow or matrix changes.
- Validation: `uv sync --frozen --python 3.13`; `just check` with
  `DJANGO_INDIEWEB_TEST_SQLITE_PATH` set to a private synthetic file database:
  3,325 passed, one PostgreSQL-only skip, 94.29% coverage (88% gate), four SQLite
  ResourceWarnings. `uv run tox -e storage-sqlite`: 257 passed, one PostgreSQL-only
  skip, with migrations and Django 5.2. `just check` includes Ruff, mypy (66
  source files) and the full tests. `uv run prek run --all-files`, strict
  `uv run sphinx-build -W -b html docs docs/_build/html`, Django system checks
  and `makemigrations --check --dry-run` passed.
- PostgreSQL local setup was blocked by sandbox `shmget: Operation not permitted`
  during disposable `initdb`; the PostgreSQL lane could not run. No hosted CI
  was used as a substitute. Caches were redirected into the workspace.
- Documentation: rate configuration, authoritative browser routing, canonical
  fallback and README contracts updated; BACKLOG points to both completed
  bundles. Changelog: Unreleased; no version bump. External review/merge pending.


## 2026-11-13

### WebSub current delivery authority and secret recovery (round 87 B08: 24, 21, 22, 23)

- Normalize non-ASCII active/pending ciphertext to the existing decryption error;
  passive saves preserve it. Callback and admin recovery tests use invented data.
- Reload current subscription authority and validate signatures, topic and known
  lease expiry in the replay-acceptance transaction. SQLite reserves its writer
  before reading; the endpoint opts out of request-wide transactions so host
  hooks run after commit. Positional-only and variadic positional digest names
  retain the legacy hook/enqueue call; keyword-capable signatures opt in.
- Regression proofs failed before fixes for corrupt secrets, committed rotation
  and unsubscribe on another connection, exact lease expiry and real callable
  signatures. Tests also cover routed rows, deletion, concurrent writer blocking,
  denied/confirmed renewal and host dispatch outside transactions.
- Validation: `just check`, `uv run prek run --all-files`, warning-clean Sphinx
  build, Django system/migration-drift checks, real-migration focused SQLite run,
  and `uv run tox -e py313-django52-migrations,storage-sqlite`. Full suite:
  3,070 passed, 16 skipped, 94.21% coverage (Django 6.1); migration suite:
  3,070 passed, 16 skipped (Django 5.2); required SQLite storage lane: 52 passed.
  Focused migration-enabled SQLite admission/recovery/display run: 53 passed.
- PostgreSQL gate: first blocked in the sandbox (`shmget: Operation not
  permitted`); re-run before integration on a disposable synthetic PostgreSQL 17
  instance: `INDIEWEB_TEST_POSTGRES_PORT=55487 uv run tox -e storage-postgres`
  52 passed, PostgreSQL collation/display tests 15 passed.
- Integration review: the callback's request-transaction opt-out kept only one
  database alias when stacked through `method_decorator`, so a routed alias
  with `ATOMIC_REQUESTS` still wrapped host dispatch. The callback now opts out
  of every configured alias, including aliases configured after import; a
  regression with a routed atomic alias failed before the fix.
- Docs: WebSub callback, lease, recovery and callable contracts in
  `docs/websub.rst`; local storage lanes in `docs/development.rst` and `tox.ini`.
  Changelog: Unreleased in `docs/changelog.rst`. No schema/version changes.

### Outbound WebSub numeric and pinned TLS contracts (round 87 B09: 25, 28)

- Reject boolean/fractional lease/count inputs, non-finite/overflowing timeouts,
  timeouts over one day and requested leases beyond portable database integers
  before pending state or hub requests. Preserve integer strings and confirmed
  lease clamping. Invalid replay limits keep default protection. Integer
  settings sharing these parsers now also refuse float values (warning plus
  default), documented in the changelog and configuration docs.
- Override conflicting supplied SNI with the validated URL hostname on each
  pinned HTTPS hop; retain unrelated extensions and caller mappings.
- Regression proofs failed before the fixes through public subscription,
  publication and streaming/non-streaming safe HTTP helpers. Validation uses the
  same full local gates recorded above; targeted WebSub/HTTP tests also pass.
- Docs: numeric preflight and pinned HTTPS authority in `docs/websub.rst`
  and timeout bounds in `docs/configuration.rst`.
  Changelog: Unreleased in `docs/changelog.rst`.

### Exact, coherent Webmention display selection (round 87 B10: 26, 27)

- Apply exact target, status and mention-type identity after SQL candidate
  filtering. Load parent/child/direct-source presentation data in one joined
  statement snapshot, retaining ordering, duplicate suppression and deferred
  ingestion fields; add a primary-key tie-breaker for parent ordering.
- Real permissive-collation regressions failed before the fix. A separate
  connection commits moderation after SELECT starts: filtered/unfiltered renders
  with 1 or 20 children must match a complete generation and use one query.
  The file SQLite lane uses WAL for this oracle; the PostgreSQL lane recorded
  above also passed.
- Validation: full local gates above and focused migration-enabled SQLite display
  regressions. Docs: `docs/webmention.rst` and `docs/development.rst`.
  Changelog: Unreleased in `docs/changelog.rst`. Existing backlog items are
  unrelated and remain queued.

## 2026-11-12

### Nested author URL parsing isolation (round 77 I3 follow-up)

Completes the backlog item "Nested author URL parsing isolation".

- Author URL references, h-card `url`/`photo` values and `rel="author"` links
  are resolved through `_resolve_author_url` in `src/indieweb/processors.py`;
  malformed syntax (unbalanced IPv6 bracket, bad port) drops only that value
  instead of raising. Malformed string authors are no longer used as names.
  Applies to nested children and the parent author path.
- Validation: the eight new synthetic regressions in
  `tests/test_nested_malformed_author_urls.py` all fail against the original
  code; full `uv run pytest` with coverage, `uv run mypy`,
  `uv run prek run --all-files`, strict Sphinx build.
- Docs: `docs/webmention.rst`; changelog: Unreleased in `docs/changelog.rst`.

## 2026-11-09

### Security review hardening: action URLs, signed WebSub, no free text in logs

- Micropub action URLs (entry update/delete/undelete, media delete) now pass a
  locality check in `indieweb.micropub_urls`: absolute paths only for relative
  references, no dot segments/backslashes/control characters (also encoded),
  and optional `INDIEWEB_MICROPUB_CANONICAL_ORIGINS` instead of the request
  host. `INDIEWEB_MICROPUB_URL_POLICY` also gates the entry actions
  (`kind="entry"`). Handler URL contract documented. No corresponding backlog
  item.
- `INDIEWEB_WEBSUB_REQUIRE_SIGNED_DELIVERIES` defaults to `True` (owner
  decision). Unsigned subscribe requests log a warning; admin column/filter and
  system checks `indieweb.E001`/`indieweb.W001` via the new `IndieWebConfig`.
- Exception text, hub response bodies, hub denial reasons and parse-worker
  stderr are no longer logged or stored, in both log modes: exceptions become
  their class name, URLs `scheme://host[:port]/path` (`safe_url()`), bodies,
  reasons and stderr a length plus keyed digest (`text_fingerprint()`), and
  logged tracebacks keep the stack without messages
  (`exc_info_without_messages()`). Fixed-message exceptions keep their text:
  the new `WebSubRejection` and `WebmentionSourceRejected`. This replaced a
  free-text secret scrubber that failed review six times (there was always
  another encoding to hide a credential in); the scrubber, its decoding layer
  and its rule tests were removed (coordinator decision).
- Test suite: the collation regression test now collects garbage and pauses
  the cyclic collector while its Python collation is installed. Leftover
  in-memory SQLite connections from threaded tests could otherwise be
  finalized inside the collation and deadlock the suite.
- Webmention guide: `INDIEWEB_URL_RESOLVER`/`INDIEWEB_COMMENT_ADAPTER` marked as
  never read by the package; spam checker safety contract added.
- Validation: `uv run pytest` with coverage (twice), `uv run mypy`,
  `uv run prek run --all-files`, strict Sphinx build, `makemigrations
  --check`, and the downstream homepage test suite against the branch.
- Docs: `docs/configuration.rst` ("Free text in logs and stored
  diagnostics"), `docs/micropub.rst`, `docs/websub.rst`, `docs/webmention.rst`,
  and the SQLite collector lesson in `AGENT_LEARNINGS.md`; changelog:
  Unreleased in `docs/changelog.rst` (three behaviour-change entries).

## 2026-11-08

### Round 83: bounded h-card admission

- Validate property list containers and supported name/URL/email/photo items
  before deriving profile fields. Reject malformed values with errors on
  `h_card`, preserving database state, explicit empty-list clearing and supported
  structured photos. No corresponding backlog item.
- Bound normalization across mappings and nested lists to depth 32 and 10,000
  visited values. Preflight profile input before JSONField serialization;
  over-limit bypass-written legacy cards render empty.
- Validation: synthetic regressions failed against the original implementation;
  focused tests, `just check`, tox matrix/migrations/storage-SQLite, configured
  hooks and strict Sphinx build. Exact-limit and ordinary nested-data tests cover
  retained behavior.
- Docs: `docs/h-card.rst`; changelog: Unreleased in `docs/changelog.rst`.

### Round 81 I4: partial receive persistence recovery

- Added real constraint-failure journeys after snapshot update and after child
  insert/update, followed by connection reopen and a successful retry. They
  assert stable IDs, source/child digests, exact child rollback and retirements.
- Existing production recovery was correct; these coverage gaps needed no
  implementation changes. Skipping snapshot repair writes or removing the child
  savepoint fails the corresponding regression; unmutated tests pass first.
- Validation: file-backed SQLite and disposable local PostgreSQL with migrations,
  recovery tests, full coverage suites, mypy, Ruff, hooks and Sphinx; required
  tox migration/storage lanes passed. The combined file-SQLite run exposed an
  existing collation fixture's closed-connection assumption; explicitly opening
  that fixture's connection makes it compatible with connection-reopen journeys.
- Docs: corrected snapshot/child failure contract in `docs/webmention.rst`;
  changelog: Unreleased. No matching backlog item.


### Round 81 I3: parser admission capability

- Validate slot type, owner, exact mode and link count on the opened descriptor;
  open nonblocking and close descriptors on refusal without mutating objects.
- Three-process parent-death regression retains admission until worker exit;
  removing descriptor inheritance fails the regression. Unsafe object tests
  fail on the old implementation; regular private files remain usable.
- Validation: pytest with coverage, mypy, Ruff, hooks and Sphinx; synthetic
  subprocess fixtures only, with capability-based skips on unsupported systems.
- Docs: `docs/webmention.rst`; changelog: Unreleased. No matching backlog item.


### Round 81 I2: safe receive failure boundaries

- Receiver fetch/storage/nested/search and sender byte/fanout/failure counts
  reject nonfinite, fractional and boolean settings; timers handle overflow.
- Collection failures log redacted URLs and fixed categories without raw errors.
- Validation: original-code regressions, pytest with coverage, mypy, Ruff,
  hooks and Sphinx. Disposable local PostgreSQL checks also passed.
- Docs: `docs/webmention.rst`; changelog: Unreleased. No matching backlog item.


### Round 81 I1: concurrent verified Vouch preservation

- Submission conditionally updates only unverified rows; processor preservation
  uses the locked row and the exact verified replacement URL.
- Regressions commit competing verification through independent connections and
  fail against the original implementation.
- Validation: pytest with coverage, mypy, Ruff checks, hooks and Sphinx.
  Transaction regressions passed with migrations on file-backed SQLite and
  disposable local PostgreSQL (container storage avoids native shared-memory
  denial in the sandbox).
- Docs: `docs/webmention.rst`; changelog: Unreleased. No matching backlog item.


### Round 77 I3: nested identity URL isolation and bounded Accept qualities

Completes the backlog item "Round 77 I3 integration".

- Malformed nested Webmention `uid`/`url` identities are skipped individually
  (`src/indieweb/processors.py`); IndieAuth JSON/form negotiation admits only
  bounded HTTP quality values and uppercase `Q` (`src/indieweb/views.py`).
- Validation: the PostgreSQL run that was blocked in the sandbox passed against
  a disposable synthetic PostgreSQL 17 database
  (`tests/test_nested_malformed_urls.py`, `tests/test_accept_quality.py`, 48
  passed; full suite on PostgreSQL 2501 passed), plus `tox -e storage-postgres`
  and all tox environments.
- Docs: `docs/webmention.rst`, `docs/indieauth.rst`; changelog Unreleased.

## 2026-11-06

### Housekeeping hardening (priority-4 bundle)

Completes the backlog items "Strip interior `..` from Micropub slugs",
"Add clickjacking middleware to `example_project.py`", "Move
`example_project.py` runtime template into a real template file", "Validate
h-card mailto email shape before rendering" and "Document or backfill
migration `0026` replay-state drop".

- `MicropubView._sanitize_slug_value` collapses every run of dots to one after
  removing control characters and slashes, then strips leading dots and
  whitespace together, so no `..` reaches the handler.
- `example_project.py` adds `XFrameOptionsMiddleware` and renders
  `examples/templates/example_project/test_page.html` with `render()`; a
  subprocess smoke test (`tests/test_example_project.py`) migrates a temporary
  SQLite database and checks the page, the template and `X-Frame-Options: DENY`.
- New `h_card_safe_emails` filter (Django `EmailValidator`, the same check as
  `Profile.full_clean`); the bundled `h-card.html` renders only emails that
  pass it.
- Migration `0026`: documented instead of backfilled. WebSub and migrations
  `0016`-`0026` first shipped together in 0.6.0, so no released version
  wrote the dropped column; only unreleased development snapshots with `0022`
  but not `0025` are affected.
- Validation: `uv run pytest`, `uv run mypy`, `uv run ruff check .`,
  `uv run ruff format --check .`, `uv run prek run --all-files`,
  `uv run sphinx-build -W -b html docs docs/_build/html`, `git diff --check`.
- Documentation: `docs/h-card.rst` (email rendering), `docs/websub.rst`
  (Content Distribution: migration `0025`/`0026` upgrade note),
  `CONTRIBUTING.rst` (example project middleware and template).
- Changelog: Unreleased "Housekeeping hardening" entry in `docs/changelog.rst`.

## 2026-11-05

### Received Webmention verification hardening (priority-4 bundle)

Completes the backlog items "Tighten `NON_RENDERED_LINK_ANCESTORS` (and Vouch
proof location)" and "`_get_local_profile` profile URL canonical lookup".

- `NON_RENDERED_LINK_ANCESTORS` adds `svg`, `math`, `iframe`, `textarea`,
  `title`, `script` and `style`; `<head>` hides its metadata children
  (`HEAD_METADATA_ELEMENTS`) and any `<a>` among them until the first other
  child ends the head, mirroring the browser's implied `</head>` (needed
  because `html.parser` nests the rest of the page in an unclosed `<head>`).
  Source links and Vouch proof links share `_rendered_link_tags`, so both are
  covered. CSS-hidden content and the `hidden` attribute stay out of scope.
- `_get_local_profile` uses `_canonical_profile_url` (scheme/host case, IDNA,
  default port, trailing slash; path case, query and fragment kept, `www.`
  significant) in Python, no migration. A unique exact match wins; more than
  one canonical match returns no profile and logs a warning. The author-host
  same-site gate uses the same host normalisation.
- Validation: `uv run pytest`, `uv run mypy`, `uv run ruff check .`,
  `uv run ruff format --check .`, `uv run prek run --all-files`,
  `uv run sphinx-build -W -b html docs docs/_build/html`, `git diff --check`.
- Documentation: `docs/webmention.rst` (Source Link Verification ancestor
  list, Vouch link rule, local-profile matching).
- Changelog: Unreleased "Received Webmention verification hardening" entry in
  `docs/changelog.rst`.

### Outbound Webmention sender hardening (priority-4 bundle)

Completes the backlog items "Layered `httpx.Timeout` for `WebmentionSender`",
"Opt-in `INDIEWEB_WEBMENTION_STRICT_REDIRECTS`",
"`_extract_external_target_urls` case-insensitive same-domain compare" and
"`send_webmention` vouch URL: comment intent or pass `default_address_resolver`".

- `WebmentionSender` uses layered `httpx.Timeout`s (discovery 3/5/5/2 s,
  delivery 3/15/5/2 s) plus a total budget per discovery (HEAD and GET
  fallback share it), delivery and source fetch:
  `INDIEWEB_WEBMENTION_SEND_TOTAL_TIMEOUT_SECONDS` (default 30).
  `request_with_safe_redirects` accepts `total_timeout` and streams when it
  is set, so the budget also applies with the response cap disabled.
- `INDIEWEB_WEBMENTION_STRICT_REDIRECTS = True` passes
  `cross_origin_strip=True` for the delivery POST; default unchanged.
- Same-domain skip compares `_canonical_destination_host` (lowercase, IDNA,
  default port dropped).
- Vouch URL: kept `resolver=None` on purpose (never fetched by the sender);
  documented in code and docs, with a test that its host is not resolved.
- Validation: `uv run pytest`, `uv run mypy`, `uv run ruff check .`,
  `uv run ruff format --check .`, `uv run prek run --all-files`,
  `uv run sphinx-build -W -b html docs docs/_build/html`, `git diff --check`.
- Documentation: `docs/configuration.rst` (two new settings),
  `docs/webmention.rst` (strict redirects, outbound timeouts, Vouch check,
  same-domain rule).
- Changelog: Unreleased "Outbound Webmention hardening" entry in
  `docs/changelog.rst`.

## 2026-10-14

### IndieAuth endpoints parse multipart bodies before authentication

- Decision: keep accepting `multipart/form-data` (HTML forms and Django's test
  client send it) and cap the body instead of rejecting multipart.
- `AuthView` and `TokenView` gain `IndieAuthBodyLimitMixin` (after CORS and
  rate limiting, before any body access): `413` for a `Content-Length` above
  `INDIEWEB_INDIEAUTH_MAX_BODY_BYTES` (default 64 KiB, `None` disables,
  malformed values fall back to the default), a `Content-Length`
  that is not plain ASCII digits or has more digits than the limit (leading
  zeros count; empty counts as absent per PEP 3333), any `Transfer-Encoding` (chunked bodies are rejected, not
  read up to the cap), or an already buffered (ASGI) body above the limit.
- The consent form's CSRF check moved from `AuthView.dispatch` into `post`, so
  no body is parsed before the limit. Django's `CsrfViewMiddleware` skips these
  CSRF-exempt views; sites must keep other body-reading middleware off them.
- Validation: `uv run pytest`, `uv run mypy`, `uv run ruff check .`,
  `uv run ruff format --check .`, `uv run prek run --all-files`,
  `uv run sphinx-build -W -b html docs docs/_build/html`; new
  `tests/test_indieauth_body_limit.py` (over/under limit, malformed and missing
  length, chunked, buffered ASGI body, multipart and urlencoded under the limit,
  setting override/disable/fallback, oversized consent POST before CSRF).
- Documentation: `docs/configuration.rst` (`INDIEWEB_INDIEAUTH_MAX_BODY_BYTES`,
  middleware and ASGI note), `docs/api.rst`.
- Changelog: Unreleased security-hardening entry (behavior change).

### Priority-3 hardening bundle

- `_check_redirect_uri`: a submitted `redirect_uri` for a code without a stored
  one is a mismatch (shared helper, so authorization-code redemption too).
- WebSub: negative `Content-Length` is rejected early; `X-Hub-Signature-256`
  only accepts `sha256=` (regression test for `sha1=` there with sha1 enabled).
- WebSub callback token oracle: every rejected `GET` returns `404`, matching
  unknown tokens. `POST` already answered `404` for unknown or inactive
  tokens; signature failures stay `403` per the existing delivery contract.
- Nested responses: `full_clean` on the URL fields before save; an invalid
  identity drops the candidate, invalid optional URLs are blanked.
- Micropub: multipart POSTs need `create`/`post` scope before the body is
  parsed (the action is in the body, so this is the pre-parse gate). The media
  endpoint already checks the `media` scope before parsing and is unchanged.
  The IndieAuth endpoints' multipart parsing is a new Priority-3 item.
- `log_redaction`: case-insensitive mode, non-canonical values fail closed to
  `redact` with a one-time warning; passthrough token prefix trimmed to 4.
- Validation: `uv run pytest`, `uv run mypy`, `uv run ruff check .`,
  `uv run ruff format --check .`, `uv run prek run --all-files`,
  `uv run sphinx-build -W -b html docs docs/_build/html`; new regression tests
  per item; token tests now post the `redirect_uri` real codes always store,
  and Micropub action tests use form encoding.
- Documentation: `docs/api.rst`, `docs/websub.rst`, `docs/configuration.rst`.
- Changelog: Unreleased security-hardening entry with behavior changes.

### Webmention discovery HEAD fallback and document order

- Fall back to `GET` when `HEAD` returns an error status, read the `GET`
  `Link` header before HTML, pick the first `<link>`/`<a>` in document order,
  and resolve an empty `href` to the target page. SSRF, redirect and size
  failures on `HEAD` stay fail-closed.
- Validation: `uv run pytest`, `uv run mypy`, `uv run ruff check .`,
  `uv run ruff format --check .`, `uv run prek run --all-files`,
  `uv run sphinx-build -W -b html docs docs/_build/html`; MockTransport
  regressions for HEAD 4xx/5xx, GET Link precedence, document order, empty
  href and no GET retry after unsafe redirect or oversized HEAD.
- Documentation: discovery order in `docs/configuration.rst`
  (`INDIEWEB_WEBMENTION_HEAD_MAX_BYTES`).
- Changelog: Unreleased fix entry; no matching backlog item.

## 2026-10-13

### Preserve query parameters across login

- Use Django redirect_to_login for IndieAuth and browser token-management views.
- Validation: pytest, mypy, Ruff, prek and Sphinx; multi-parameter next URLs
  and existing login query parameters are preserved for both views.
- Documentation: login continuation contract in `docs/indieauth.rst`.
- Changelog: Unreleased redirect correction; no matching backlog item.

### Proxy-aware rate-limit client identity

- Select a validated IP from the right end of X-Forwarded-For with an opt-in
  trusted-hop count; retain REMOTE_ADDR for disabled or malformed input.
- Validation: `uv run pytest`, `uv run mypy`, `uv run ruff check .`,
  `uv run ruff format --check .`, `uv run prek run --all-files`,
  `uv run sphinx-build -W -b html docs docs/_build/html`; bucket separation, left-side
  spoofing and invalid/missing/short-chain fallback regressions.
- Documentation: trusted proxy deployment requirements in `docs/configuration.rst`.
- Changelog: Unreleased setting entry; no matching backlog item.

### Webmention parse capacity and relative target links

- Limit host-local parse children with private POSIX file locks and bounded waiting;
  resolve relative source links against the final URL; documents with a
  `<base` tag keep absolute-only matching.
- Validation: `uv run pytest`, `uv run mypy`, `uv run ruff check .`,
  `uv run ruff format --check .`, `uv run prek run --all-files`,
  `uv run sphinx-build -W -b html docs docs/_build/html`; regressions
  cover cross-process contention, timeout/error/kill release, relative replies,
  content and documents with base tags. Capacity exhaustion preserves existing verified
  data, returns synchronous HTTP 503 and propagates to queued callers.
- Documentation: updated isolated parsing and target matching in `docs/webmention.rst`.
- Changelog: added both behavior changes under Unreleased; no matching backlog item.

### Total time budget for received Webmention fetches

- Add a monotonic budget across redirects and raw body chunks for receive-side
  source and Vouch fetches (`INDIEWEB_WEBMENTION_FETCH_TOTAL_TIMEOUT_SECONDS`),
  checked between operations; per-operation timeouts are unchanged.
- Validation: pytest, mypy, Ruff, prek and Sphinx; fake clocks exercise dripping
  bodies, compressed chunks without decoded output and redirect exhaustion.
- Documentation: setting and its limits (waits inside the HTTP client for
  headers, chunk framing and trailers; DNS; sender side) in
  `docs/configuration.rst`, summary in `docs/webmention.rst`.
- Changelog: Unreleased entry; no matching backlog item.

## 2026-10-12

### Isolated parsing of fetched Webmention documents

- Fetched source and Vouch documents are no longer parsed in the receiving
  process. `indieweb.parse_isolation` starts
  `python -m indieweb.webmention_parse_worker` (Django-free) per document. The
  child limits itself with `RLIMIT_AS`/`RLIMIT_DATA`, `RLIMIT_CPU` and
  `RLIMIT_FSIZE`; the parent enforces a wall-clock timeout and the result size
  cap. Where the kernel refuses the memory limits (macOS) the child watches
  its peak resident set size instead. Without the `resource` module the
  receiver fails closed unless `INDIEWEB_WEBMENTION_PARSE_REQUIRE_OS_LIMITS`
  is `False`.
- Any limit or worker failure marks the Webmention `failed` ("source too
  expensive to process"); nothing from the document is stored. The parsed
  data stored per Webmention is capped by `INDIEWEB_WEBMENTION_MAX_STORED_BYTES`.
- `mf2py` still parses with `html5lib`; parsing semantics are unchanged.
  Content is sanitized in the child as well; the receiving process only reads
  the size-capped result.
- Link verification marks hidden elements in one pass in document order
  instead of walking the ancestors of every link (was quadratic).
- New settings: `INDIEWEB_WEBMENTION_PARSE_MEMORY_BYTES`,
  `INDIEWEB_WEBMENTION_PARSE_CPU_SECONDS`,
  `INDIEWEB_WEBMENTION_PARSE_WALL_SECONDS`,
  `INDIEWEB_WEBMENTION_PARSE_MAX_RESULT_BYTES`,
  `INDIEWEB_WEBMENTION_MAX_STORED_BYTES`,
  `INDIEWEB_WEBMENTION_PARSE_REQUIRE_OS_LIMITS`,
  `INDIEWEB_WEBMENTION_PARSE_PYTHON`.
- Tests: `tests/test_webmention_parse_isolation.py` runs the real child with
  small limits (expensive documents are rejected within the limits and store
  nothing, ordinary Webmentions work, worker failures are handled, fail-closed
  platform handling). `tests/conftest.py` analyses in-process for the rest of
  the suite.
- Validation: `just check`, `uv run prek run --all-files`, `uv lock --check`,
  `uv run sphinx-build -W -b html docs docs/_build/html`; the isolation tests
  also on Linux (Python 3.10 and 3.14) in a container.
- Documentation: `docs/webmention.rst` (Isolated Parsing of Fetched
  Documents, platform notes) and `docs/configuration.rst` (new settings).
- Changelog: added Unreleased notes.

### WebSub delivery-attempt retention policy

- Added `indieweb.websub.prune_websub_delivery_attempts()` and the
  `prune_websub_delivery_attempts` management command. They delete
  `WebSubDeliveryAttempt` rows received before the cutoff in primary-key
  batches, support `--dry-run`, and report the cutoff and row count. All
  queries run on the model's write database, so a read replica is never
  consulted.
- Added `INDIEWEB_WEBSUB_DELIVERY_ATTEMPT_RETENTION_DAYS` (default `None`,
  positive integer). Without it and without `--days`, or with an invalid
  value, the command fails and deletes nothing. No scheduler was added and
  nothing is deleted automatically, so the retention window stays a host
  decision.
- `WebSubAcceptedDelivery` replay rows, subscriptions and their
  `last_delivery_*` summary fields are not touched. The existing
  `examples/websub_workflows.py` example is unchanged.
- Tests: `tests/test_prune_websub_delivery_attempts.py` uses a fixed clock
  around the cutoff and covers deletion, the kept boundary row, dry run,
  batch draining, untouched replay rows and subscriptions, setting and option
  validation, and the command output.
- Documentation: `docs/websub.rst` (Delivery Attempt Retention, with a cron
  recipe and the distinction from replay protection) and
  `docs/configuration.rst` (new setting section and model notes).
- Changelog: added an Unreleased note.
- Validation: `just check`; `uv run prek run --all-files`; `uv lock --check`;
  `uv run sphinx-build -W -b html docs docs/_build/html`.

### Rate-limit method buckets and eviction-safe counter

- Closes "Per-method rate-limit counter multiplies effective allowance" and
  "Rate-limit cache increment fallback can lose increments".
- `RateLimitMixin` now gives a counter of its own only to methods the view
  implements. All other methods share one `OTHER` bucket per endpoint and
  client, so invented methods no longer multiply the allowance or create a
  cache key each. This is the backlog item's second option ("normalize all
  non-allowed methods to a single bucket"). The method was deliberately not
  dropped from the key: `docs/configuration.rst` documents the limit as a
  per-method budget, and merging `GET`, `POST` and CORS preflight `OPTIONS`
  into one counter would tighten existing deployments' limits.
- `check_rate_limit` no longer resets an evicted counter with an
  unconditional `cache.set(..., 1)`. It repeats `cache.add` / `cache.incr` up
  to three times, the request that creates the counter writes the reset
  time, and when the cache cannot keep a counter the request is rejected with
  HTTP 429 (fail closed) and a warning. `DummyCache` still disables limiting.
- Tests: `tests/test_rate_limiting.py` covers the shared bucket, unchanged
  per-method budgets, a scripted eviction interleaving, reset-time coherence,
  the fail-closed path and `DummyCache`.
- Documentation: `docs/configuration.rst` (`INDIEWEB_RATE_LIMITS`).
- Changelog: added an Unreleased note.
- Validation: `just check`; `uv run prek run --all-files`; `uv lock --check`;
  `uv run sphinx-build -W -b html docs docs/_build/html`.

### No-scope grant uniqueness under concurrency (`Auth` and `Token`)

- Closes "`Token.objects.get_or_create(scope=None)` row proliferation on
  Postgres/MySQL" and "`Auth` uniqueness does not collapse `NULL` scopes on
  PostgreSQL/MySQL". The first title overstated the problem: sequential
  exchanges never proliferated rows, because Django looks up `scope=None` with
  `IS NULL` and reuses the row. The real gap was two concurrent first
  issuances or approvals, where `NULL` scopes do not collide in the unique
  constraint.
- `Auth.scope` and `Token.scope` are now `CharField(blank=True, default="")`.
  `save()` stores `None` as `""`, and `AuthView._replace_auth_code` and
  `TokenView.send_token` use `""` as the storage key. The unique constraint
  now covers no-scope grants on every database; the existing
  `IntegrityError` retry (consent) and `get_or_create` (token) resolve the
  conflict. No owner-row lock was added.
- Migration `0029_reconcile_no_scope_grants` keeps the most recently modified
  no-scope row per `(me, client_id, owner)` unchanged (highest primary key on
  a tie), deletes the other duplicates (which revokes them; nothing is
  revived and no key is rotated), logs a warning with the count, and stores
  `NULL` as `""`. Migration `0030_scope_not_null` then alters the columns. The
  two are separate so PostgreSQL does not alter a table with pending trigger
  events.
- Tests: `tests/test_no_scope_grants.py` covers storage, the constraint,
  independent identities, the consent retry and token reuse under a simulated
  insert race, sequential reuse, the reconciliation policy on a legacy-shaped
  table, and the real `0028 -> latest` migration path in a fresh process.
  There is no PostgreSQL barrier test because the suite runs on SQLite only;
  SQLite also treats `NULL` as distinct, so the constraint tests fail without
  the change.
- Documentation: `docs/indieauth.rst` (Scope Issuance Semantics).
- Changelog: added an Unreleased note with the migration and compatibility
  details.
- Validation: `just check`; `uv run prek run --all-files`; `uv lock --check`;
  `uv run python manage.py makemigrations --check --dry-run`;
  `uv run sphinx-build -W -b html docs docs/_build/html`.

### WebSub denial and verification state updates should lock rows

- `confirm_websub_verification` and `record_websub_denial` now run in
  `transaction.atomic()` and first reload the subscription with
  `refresh_from_db(from_queryset=...select_for_update())`. They branch on the
  stored row, so a stale denial cannot demote a just-confirmed subscription, a
  stale confirmation cannot revive a denied one or defeat the renewal lease
  ratchet, and a duplicate renewal confirmation is rejected. Stale callbacks
  raise `ValueError` (HTTP 400 from the callback view) and write nothing; a
  deleted row is rejected the same way.
- SQLite has no row locks. A two-connection probe (rollback-journal and WAL)
  showed that the second writer of two overlapping read-then-write
  transactions gets `database is locked`, so the stale write is refused rather
  than applied; `transaction_mode = "IMMEDIATE"` serializes without the error.
  No PostgreSQL concurrency test was added because the suite runs on SQLite
  only.
- Tests: `tests/test_websub_callback_state.py` loads two instances before
  either callback and covers confirm-then-deny, deny-then-confirm,
  unsubscribe, duplicate renewal, the lease ratchet, deleted rows, the
  lock-inside-transaction call, the no-write guarantee and a subscription
  stored in a second database (`tests/settings.py` gained an `other` alias).
- Documentation: `docs/websub.rst` (Callback Verification) defines the stale
  callback outcomes and the SQLite behavior.
- Changelog: added an Unreleased fix note.
- Validation: `just check`; `uv run prek run --all-files`; `uv lock --check`;
  `uv run sphinx-build -W -b html docs docs/_build/html`.

### Webmention Link header parser should be quote-aware

- `WebmentionSender._parse_link_header` now tokenizes RFC 8288 link-values
  instead of stopping each parameter section at the first comma. Commas and
  semicolons inside `<...>` or a quoted parameter value are data. Previously
  `<https://example.test/mention>; title="hello, world"; rel="webmention"`
  advertised no endpoint, and a quoted value could pair a `rel` with the wrong
  target.
- A bare-token `rel=webmention` is now accepted, and only the first `rel`
  parameter of a link-value counts (RFC 8288 section 3.3). Relative-URL
  resolution and endpoint safety validation are unchanged.
- Tests: `tests/test_webmention_sender.py` covers quoted commas, escaped
  quotes, commas in URLs, multiple link-values, rel ordering and case,
  misleading quoted values and malformed headers.
- Documentation: `docs/webmention.rst` (send-side endpoint discovery).
- Changelog: added an Unreleased fix note.
- Validation: `just check`; `uv run prek run --all-files`; `uv lock --check`;
  `uv run sphinx-build -W -b html docs docs/_build/html`.

### Micropub JSON properties must be a mapping

- `MicropubView._parse_json_request` now rejects a microformats2 JSON create
  whose `properties` value is not an object. `post()` answers
  `400 invalid_request` before validation or the content handler runs.
  Previously `{"type": ["h-entry"], "properties": "mp-slug"}` raised
  `TypeError` and returned HTTP 500. An absent `properties` key still means an
  empty property map.
- Update operations (`replace`, `add`, `delete`) were already validated as
  mappings by `_validate_update_operations`; no change was needed there.
- Tests: `tests/test_micropub_create.py` covers string, `null`, list, number
  and boolean values, including the exact `mp-slug` reproduction.
- Documentation: `docs/micropub.rst` states the object requirement.
- Changelog: added an Unreleased fix note.
- Validation: `just check`; `uv run prek run --all-files`; `uv lock --check`;
  `uv run sphinx-build -W -b html docs docs/_build/html`.

### Log redaction policy parity for auth codes, client ids, owners and hub errors

- Closes three backlog items: "`_redact_auth_code` should honor
  `INDIEWEB_LOG_REDACTION`", "Unredacted `client_id` / `token.owner` in logger
  sites" and "`notify_websub` management command: redact `result.error`".
- With `INDIEWEB_LOG_REDACTION = "redact"`, `_redact_auth_code` returns the
  `redact_token` digest instead of a six-character prefix; the token-exchange
  and client-validator log lines digest `client_id` (and print a raising
  validator's exception message as `<redacted:DIGEST>`); the two "token owner
  is not active" lines digest the username. These apply at every log level.
  Passthrough output is unchanged.
- `notify_websub` prints a request error without an HTTP status through the new
  `log_redaction.redact_text` helper (`<redacted:DIGEST>` in redact mode). The
  backlog text said the command printed the hub response body; it prints the
  error only when there is no HTTP status, so the value is an exception
  message.
- Tests: `tests/test_log_redaction.py` and
  `tests/test_notify_websub_command.py` cover redact and passthrough output and
  absent values.
- Documentation: `docs/configuration.rst` (`INDIEWEB_LOG_REDACTION`) lists the
  values digested at every level and the command behavior.
- Changelog: added an Unreleased security note.
- Validation: `just check`; `uv run prek run --all-files`; `uv lock --check`;
  `uv run sphinx-build -W -b html docs docs/_build/html`.

### Token and cookie debug prints in `client.py`

- The root `client.py` debug helper no longer prints cookie jars, the auth
  redirect query, the authorization code or the access token. It prints HTTP
  status codes, parameter names and 12-character SHA-256 fingerprints instead;
  the protocol values still flow in memory between the steps. No raw-secret
  opt-in was added.
- Tests: `tests/test_debug_client.py` runs the whole flow against a mocked
  session and asserts that no secret reaches stdout or stderr while each value
  still reaches the next request.
- Documentation: `CONTRIBUTING.rst` (Debugging) describes the safe output.
- Changelog: added an Unreleased security note.
- Validation: `just check`; `uv run prek run --all-files`; `uv lock --check`;
  `uv run sphinx-build -W -b html docs docs/_build/html`.

## 2026-10-06

### No-store and no-referrer headers on OAuth responses

- `TokenView.send_token` (201 and 200, form and JSON) and both
  `TokenIntrospectionView` responses (active and inactive) now send
  ``Cache-Control: no-store`` and ``Pragma: no-cache``. This closes the backlog
  item "Token endpoint and introspection: `Cache-Control: no-store` on
  success".
- The consent GET and the approve and deny redirects from `_handle_consent`
  now send ``Cache-Control: no-store``, ``Pragma: no-cache`` and
  ``Referrer-Policy: no-referrer`` (the client callback page remains the
  client's responsibility). This closes "Consent screen:
  `Cache-Control: no-store` and `Referrer-Policy: no-referrer`".
- CORS preflight rejections (disallowed origin and unsupported method) always
  send ``Vary: Origin``, also in wildcard mode. This closes "CORS preflight:
  emit `Vary: Origin` on wildcard rejection".
- The five bundled Webmention author-photo ``<img class="u-photo">`` tags now
  carry ``referrerpolicy="no-referrer"``. ``crossorigin="anonymous"`` was not
  added, because it would break photos from hosts that do not send CORS
  headers. This closes "Webmention templates: no-referrer image loads".
- Documentation: ``docs/api.rst`` (token, introspection, consent and CORS
  headers) and ``docs/webmention.rst`` (author-photo referrer policy).
- Changelog: added Unreleased security notes and a CORS note.
- Validation: ``uv run pytest``; ``uv run mypy``; ``uv run prek run
  --all-files``; ``uv run sphinx-build -W -b html docs docs/_build/html``; and
  ``git diff --check``.

### Patch vulnerable locked dependencies

- Upgraded ``uv.lock`` only, to clear Dependabot and ``pip-audit`` findings:
  ``anyio`` 4.11.0 -> 4.14.2 (critical and medium advisories; ``sniffio`` is
  no longer needed), ``Django`` 6.1 -> 6.1.2 and 5.2.17 -> 5.2.18,
  ``urllib3`` 2.7.0 -> 2.8.0, and ``virtualenv`` 21.2.4 -> 21.14.5 (with
  ``python-discovery`` 1.6.1). No major version bumps.
- Documentation: no update needed; behavior and usage are unchanged.
- Changelog: added an Unreleased security note.
- Validation: ``uvx pip-audit`` on the exported lock (no findings);
  ``uv run pytest``; ``uv run mypy``; ``uv run prek run --all-files``.

### Bind and consume codes redeemed at the authorization endpoint

- The authorization-endpoint code redemption (POST without ``action``) now
  shares the token endpoint's ``redirect_uri`` and PKCE checks through
  module-level helpers. A mismatch returns ``invalid_grant`` and deletes the
  code. A malformed ``redirect_uri`` is rejected before lookup.
- A successful redemption consumes the code through the same row-lock plus
  delete-count gate the token endpoint uses, so a code proves identity at most
  once. This closes the backlog item "Legacy code-verification POST should
  consume the auth code on success".
- The consent approval replaces any pending code in a transaction and retries
  once on ``IntegrityError``, so concurrent approvals no longer return HTTP
  500. No owner-row lock is taken, because it could deadlock against a
  concurrent token exchange. Concurrent no-scope approvals on PostgreSQL or
  MySQL can therefore still leave two short-lived pending codes (tracked in
  ``BACKLOG.md``).
- Both the consume gate and the consent upsert issue the ``DELETE`` as the
  first statement of their transaction, avoiding SQLite lock-upgrade errors
  under contention. The token endpoint's consume step no longer takes a
  separate ``select_for_update`` before the delete-count gate. This closes the backlog item "``_handle_consent`` upsert should be
  atomic".
- Documentation: ``docs/api.rst`` (authorization endpoint POST parameters and
  errors) and ``docs/indieauth.rst`` (security considerations, PKCE).
- Changelog: added Unreleased security and fix notes, including the
  compatibility note for clients that omit ``redirect_uri`` or
  ``code_verifier`` at redemption.
- Validation: ``uv run pytest``; ``uv run mypy``; ``uv run prek run
  --all-files``; ``uv run sphinx-build -W -b html docs docs/_build/html``; and
  ``git diff --check``.

## 2026-09-02

### Restore Read the Docs builds

- Updated ``.readthedocs.yml`` to install the project itself after the
  documentation requirements, keeping hosted builds aligned with runtime
  dependencies declared in ``pyproject.toml``.
- Added a metadata regression test that requires the Read the Docs project
  installation step.
- Documentation: updated ``docs/development.rst`` with the hosted-build
  dependency behavior.
- Changelog: added an Unreleased note for the restored documentation builds.
- Validation: clean Python 3.13 environment following the Read the Docs
  install order with Sphinx 9.1.0 (build succeeded); ``uv run pytest`` (1,479
  passed, 91.84% coverage); ``uv run mypy``; ``uv run prek run --all-files``;
  ``uv run sphinx-build -W -b html docs docs/_build/html``; and
  ``git diff --check``.

### Allow explicitly approved remote release actions

- Replaced the blanket agent push/publication prohibition with scoped,
  current-conversation approval for commits, branch and tag pushes, package
  publication, pull-request creation, and GitHub release creation.
- Kept force pushes, remote deletion, and pull-request merges behind separate
  explicit approval, and require read-only ref/artifact checks before remote
  actions.
- Documentation: updated ``AGENTS.md`` and the release process in
  ``docs/development.rst``, including the GitHub release artifact command.
- Changelog: no package changelog entry was needed because this changes
  repository agent governance, not installed-package behavior.
- Validation: ``uv run sphinx-build -W -b html docs docs/_build/html`` and
  ``uv run prek run --all-files``.

### Prepare the 0.6.2 Django 6.1 compatibility release

- Added Django 6.1 support to the package metadata and tox matrix, including
  Python 3.12 through 3.14 coverage, and added the matching environments to
  the GitHub Actions matrix.
- Updated the Django 6.1 WebSub malformed-``Content-Length`` regression
  expectation to match Django's new request parsing behavior.
- Raised the minimum ``cryptography`` version to 50.0.0 and refreshed the
  locked runtime dependency graph to patched releases for all open dependency
  advisories.
- Bumped the package, runtime, and documentation versions to 0.6.2 and prepared
  the dated release notes; package metadata now includes ``README.rst`` as the
  rendered PyPI description.
- Validation: ``uv sync --frozen``; ``uv run pytest`` (1,478 passed, 91.84%
  coverage); ``uv run mypy``; ``uv run prek run --all-files``;
  ``uv run sphinx-build -W -b html docs docs/_build/html``; ``tox -p auto``;
  explicit managed-interpreter tox runs for ``py311-django52`` and all Python
  3.12 environments; a frozen-runtime ``pip-audit`` (no known
  vulnerabilities); ``uv build``; ``uvx twine check --strict``; ``just sbom``;
  Python 3.10 wheel installation/import smoke test; and ``git diff --check``.
- Documentation: ``README.rst``, ``CONTRIBUTING.rst``,
  ``docs/development.rst``, ``docs/changelog.rst``, and the supported version
  metadata describe Django 6.1 support; no additional usage documentation
  changes were needed.
- Changelog: added the 0.6.2 Django compatibility and dependency-security
  notes.
- Independent review: Pi with ``openai-codex/gpt-5.6-sol`` found two release
  warnings in the first round (stale support documentation and the old
  cryptography floor in its regression guard); both were fixed, and the
  targeted second round returned clean with no remaining findings.

## 2026-05-11

### Fix PostgreSQL migration 0020 status-token index creation

Adjusted migration ``0020`` so the temporary ``Webmention.status_token``
column is added without ``db_index=True`` before the data backfill. The final
``unique=True`` field definition still creates the required index, but
PostgreSQL no longer attempts to create the varchar pattern-ops index twice in
one migration.

Validation: ``uv run python -m django sqlmigrate indieweb 0020 --settings tests.settings``
(temporary ``status_token`` add emits no index; final unique field emits the
index); ``uv run pytest --migrations --no-cov tests/test_models.py -q``
(9 passed); ``uv run ruff check src/indieweb/migrations/0020_hash_token_keys_and_webmention_status_tokens.py``
(clean).
Documentation: ``docs/changelog.rst`` updated.
Changelog: added an Unreleased bugfix note for PostgreSQL upgrades from
``0.6.0``.

## 2026-05-10

### Close fourth-pass medium security residuals

Resolved the four Medium findings from the 2026-05-10 later fourth-pass
security review:

- Remote Webmention source pages no longer trigger local ``Profile`` author
  rewrites by claiming a local author ``u-url``; local profile metadata is
  used only for source documents on the current Django ``Site`` domain.
- ``WebmentionSender.send_webmentions()`` and Salmention resend/preview
  workflows now apply per-source and per-host target caps before outbound
  endpoint discovery, with trusted-content opt-out settings.
- ``WebmentionSender.discover_endpoint()`` now applies a decoded byte cap to
  ``HEAD`` discovery responses so hostile targets cannot force unbounded
  buffering before the ``GET`` fallback.
- WebSub delivery callbacks now require ``Link: <topic>; rel="self"`` by
  default before replay acceptance or host hook/enqueue dispatch; trusted
  non-conforming hubs can opt out with
  ``INDIEWEB_WEBSUB_REQUIRE_TOPIC_LINK = False``.
- Review follow-up: Salmention resend and dry-run preview now share the same
  capped target-context construction as ordinary sends, so the fanout limits
  cannot be bypassed through re-fanout workflows.

Validation: ``uv run pytest`` (1485 passed, coverage 92.08%);
``uv run mypy`` (no issues); ``uv run ruff check .`` (clean);
``uv run ruff format --check .`` (clean); ``uv run prek run --all-files``
(clean); ``uv run sphinx-build -W -b html docs docs/_build/html``
(succeeded); ``uv run python -m django makemigrations --check --dry-run --settings tests.settings``
(no changes detected). Focused regression runs:
``uv run pytest tests/test_webmention_processor.py tests/test_webmention_sender.py tests/test_websub_subscriber.py tests/test_documentation_snippets.py -q --no-cov``
(323 passed before review follow-up);
``uv run pytest tests/test_webmention_sender.py tests/test_documentation_snippets.py -q --no-cov``
(85 passed after review follow-up).
Documentation: ``docs/changelog.rst``, ``docs/configuration.rst``,
``docs/webmention.rst``, ``docs/websub.rst``, ``BACKLOG.md``, and
``SECURITY_ANALYSIS.md`` updated.
Changelog: security bullets added for author attribution, sender fanout/HEAD
limits, and WebSub topic binding.

### Close third-pass medium security residuals

Resolved the two Medium findings from the 2026-05-09 later third-pass
security review:

- ``WebmentionNestedResponse`` now applies HTTP(S)-only validators to
  ``identity``, ``response_url``, ``author_url``, and ``author_photo``.
  Migration ``0028`` mirrors the parent ``Webmention`` validator
  hardening from migration ``0027``.
- ``MicropubMediaView._handle_delete`` now enforces the same structural
  same-host action URL gate as entry delete before consulting
  ``INDIEWEB_MICROPUB_URL_POLICY`` or the host adapter.
- Review follow-up: the same-host parser/comparison logic now lives in
  shared module-level helpers used by entry and media action paths; the
  media-delete test host override is scoped to tests that need it, and
  the nested-response validator test wording was narrowed.

Validation: ``uv run pytest`` (1477 passed, coverage 92.26%);
``uv run mypy`` (no issues); ``uv run ruff check .`` (clean);
``uv run prek run --all-files`` (clean after formatting);
``uv run python -m django makemigrations --check --dry-run --settings tests.settings``
(no changes detected); ``uv run pytest tests/test_webmention_models.py::TestWebmentionNestedResponseModel tests/test_micropub_media.py -q --no-cov``
(104 passed after formatting);
``uv run pytest tests/test_micropub_actions.py tests/test_micropub_endpoint.py tests/test_micropub_media.py -q --no-cov``
(293 passed after review follow-up); ``uv run sphinx-build -W -b html docs docs/_build/html``
(succeeded).
Documentation: ``docs/changelog.rst`` and ``SECURITY_ANALYSIS.md`` updated.
Changelog: security bullets added for nested-response URL validator parity
and media-delete same-host enforcement.

### Migrate line counts to ``slopscope``

- ``just loc`` now runs ``slopscope`` from PyPI by default through
  ``uv run --prerelease allow --with "{{SLOPSCOPE_SPEC}}" --with rich``,
  with ``SLOPSCOPE_SPEC`` available for local checkout overrides.
- Removed the package-local ``count-lines-of-code`` console script, the
  ``src/indieweb/loc.py`` implementation, and its unit tests.
- Added ``[tool.slopscope]`` configuration to keep generated Sphinx output out
  of fallback discovery.
- Validation: ``just loc``; ``just check`` (1286 passed); ``just docs``.
- Documentation: updated ``docs/development.rst`` and this DONE entry.
- Changelog: added an Unreleased developer-workflow entry.

## 2026-05-09

### Address 2026-05-09 batch review feedback (round 2)

Second-pass review surfaced three more residuals; all closed:

- **Dot-segment iteration bound fail-open.** ``_path_has_dot_segments``
  now uses a ``for/else`` so when 8 unquote passes finish without
  reaching decode stability the function fails closed (returns
  ``True``) instead of accepting the partially decoded path. Regression
  in
  ``tests/test_auth_endpoint.py::test_authorize_allowlist_prefix_fails_closed_on_deeply_encoded_dot_segments``.
- **Direct processor canonicalizer dropped userinfo.**
  ``canonicalize_webmention_storage_url`` now raises a new
  ``WebmentionCanonicalizationError`` when ``value`` carries userinfo,
  so direct callers of ``WebmentionProcessor.process_webmention`` cannot
  conflate ``alice@example`` and ``bob@example``. The
  ``WebmentionEndpoint.post`` guard from round 1 still rejects userinfo
  earlier on the public path. Regressions in
  ``tests/test_webmention_processor.py``.
- **Stale ``SECURITY_ANALYSIS.md`` claims.** Cookie residual now
  references ``disable_client_cookies`` instead of the inaccurate
  ``cookies=None`` claim. ``Documentation Impact`` rewritten to
  acknowledge the empty residual backlog.

Validation: ``uv run pytest`` (1471 passed); ``uv run mypy`` (no issues);
``uv run ruff check .`` (clean); ``uv run prek run --all-files`` (clean).

### Address 2026-05-09 batch review feedback

Independent review of the P1+P2+P3+P4 batch flagged five real residuals;
all are now closed:

- **Cookie-jar persistence.** ``httpx.Client(cookies=None)`` still
  constructs a real jar and re-wraps any ``Cookies`` subclass passed in,
  so the original "explicit empty cookies" claim was inaccurate. Replaced
  the ``cookies=None`` argument across ``processors.py``, ``senders.py``,
  and ``websub.py`` with a new
  ``http_client.disable_client_cookies(client)`` helper that monkey-patches
  ``client.cookies.extract_cookies`` to a no-op on the live jar.
  Regression in ``tests/test_http_client.py::test_disable_client_cookies_drops_set_cookie_responses``.
- **Multi-layer percent-encoded ``..``.** Updated
  ``views._path_has_dot_segments`` to iteratively unquote (bound at 8
  iterations) so ``%252e%252e`` can no longer bypass the allowlist
  rejection. Regression in
  ``tests/test_auth_endpoint.py::test_authorize_allowlist_prefix_rejects_double_encoded_dot_segments``.
- **Userinfo collapse on Webmention pair.** ``WebmentionEndpoint.post``
  now rejects submitted ``source`` / ``target`` / ``vouch`` URLs that
  carry userinfo before canonicalization, so
  ``alice@example.com/post`` and ``bob@example.com/post`` no longer
  collapse to one canonical row. Regression in
  ``tests/test_webmention_endpoint.py::TestWebmentionEndpoint::test_userinfo_in_pair_is_rejected``.
- **Missing settings docs.** ``docs/configuration.rst`` now documents
  ``INDIEWEB_WEBMENTION_PAIR_COOLDOWN_SECONDS``, ``INDIEWEB_USER_AGENT``,
  and ``INDIEWEB_LEGACY_PLAINTEXT_KEY_LOOKUP``.
- **Stale ``SECURITY_ANALYSIS.md`` sections.** "Remaining Fix Order"
  rewritten to reflect 2026-05-09 closure; "Current Backlog Coverage"
  notes the empty backlog state.

Validation: ``uv run pytest`` (1468 passed); ``uv run mypy`` (no issues);
``uv run ruff check .`` (clean); ``uv run prek run --all-files`` (clean).
Coverage 92.26%.

### Land 2026-05-09 backlog (P1+P2+P3+P4)

Eight backlog items landed in a single slice, addressing every open
2026-05-09 finding in `SECURITY_ANALYSIS.md`:

- **P1 token exchange identity binding.** `TokenView.post` now binds the
  issued token's `me` to `auth.me`. A request-supplied `me` that does
  not match `auth.me` after the redirect-URI normalization policy
  consumes the auth code and returns `invalid_grant`. Regression
  coverage in `tests/test_token_endpoint.py` and
  `tests/test_micropub_endpoint.py` proves introspection and the
  Micropub default config response echo the consent-bound identity.
- **P2 canonicalize and throttle Webmention pairs.** Added
  `processors.canonicalize_webmention_storage_url` and applied it in
  `_store_webmention_submission` and `WebmentionProcessor.process_webmention`
  before `get_or_create`. Cosmetic URL variants now collapse to a single
  row. New `INDIEWEB_WEBMENTION_PAIR_COOLDOWN_SECONDS` setting (default
  `0`) gates the synchronous fetch pipeline for repeat submissions.
- **P2 redirect allowlist normalization.** `_redirect_uri_allowlist_match`
  rejects candidates whose path carries literal or percent-encoded
  `.`/`..` segments. Existing prefix-boundary semantics preserved.
- **P2 example surfaces.** `example_project.py` rewritten to load
  `SECRET_KEY` from env (with sentinel guard), bind to localhost, and
  drop auto-`admin/admin`. `examples/custom_consent_template.html`
  carries the missing PKCE hidden inputs. `handlers_example.py` moved
  out of `src/indieweb/` into `examples/`; `pyproject.toml` mypy
  override removed; `CONTRIBUTING.rst` updated with the new run
  procedure.
- **P2 SECRET_KEY_FALLBACKS for Auth/Token.** New
  `_candidate_token_hashes` helper iterates `[SECRET_KEY] +
  SECRET_KEY_FALLBACKS`. `Auth.get_for_raw_key` and
  `Token.get_for_raw_key` look up by `key__in=candidates`. New
  `INDIEWEB_LEGACY_PLAINTEXT_KEY_LOOKUP` setting (default `True`) gates
  the plaintext fallback.
- **P3 WebSub residuals.** Lease-shrink ratchet added in
  `_ratchet_renewal_lease`. `confirm_websub_verification` truncates
  `hub.challenge` to the declared `last_challenge.max_length` (200).
  Migration `0026` drops the retired
  `WebSubSubscription.recent_accepted_delivery_digests` JSON field.
  Callback-token preservation across successful resubscribes is
  documented as an intentional design choice.
- **P3 endpoint cache, frame, URL-property hardening.**
  `WebmentionStatusView` emits `Cache-Control: no-store` and `Vary:
  Cookie`. `TokenRevokeView` emits `xframe_options_deny` plus
  `frame-ancestors 'none'`. `MicropubView._valid_http_url` rejects
  userinfo. `webmention_endpoint_link` falls back to the configured
  endpoint when the argument is not HTTP(S) or same-origin.
  `Webmention.author_url` and `Webmention.author_photo` carry an
  HTTP(S) scheme validator at the model layer (migration `0027`).
- **P3 outbound HTTP and operational hardening.**
  `_blocked_ip_address` rejects IPv6 `fec0::/10` site-local addresses.
  `_canonical_host` rejects empty-label hosts. New `outbound_user_agent`
  helper and `INDIEWEB_USER_AGENT` setting; default `httpx.Client`
  instances in `processors.py`, `senders.py`, and `websub.py` configure
  `httpx.Limits` plus explicit empty cookies and consistent
  `User-Agent`. The `notify_websub` command routes topic/hub URLs
  through `redact_url`. `client.py` no longer writes login HTML to
  `/tmp/blubber.html`.
- **P4 Micropub multipart upload-count documentation.** Deployment
  guidance for `DATA_UPLOAD_MAX_NUMBER_FILES` added to
  `docs/micropub.rst`; documentation snippet test guards the setting
  name against drift.

Validation: `uv run pytest` (1465 passed); `uv run mypy` (no issues);
`uv run ruff check .` (clean); `uv run prek run --all-files` (clean).
Documentation: `docs/changelog.rst` carries one bullet per security
fix; `docs/micropub.rst` documents `DATA_UPLOAD_MAX_NUMBER_FILES`;
`CONTRIBUTING.rst` documents the hardened `example_project.py` run
procedure. `SECURITY_ANALYSIS.md` updated to mark the 2026-05-09
findings as resolved.

### Tighten Webmention URL parsing and display URL sanitization

Five defense-in-depth changes harden the Webmention sender, target
validation, sanitizer, and bundled display templates:

- ``src/indieweb/senders.py`` ``_parse_link_header`` now captures the
  ``<url>`` and ``rel`` parameter separately, splits ``rel`` on
  whitespace, and requires an exact ``webmention`` token. The previous
  ``\bwebmention\b`` regex matched ``not-webmention`` and
  ``webmention-foo`` because ``-`` is a non-word boundary. Matching is
  also case-insensitive so ``rel="WEBMENTION"`` is honored.
- ``_parse_html_for_endpoint`` routes both ``<link>`` and ``<a>`` rel
  filtering through a new ``_rel_attribute_includes_webmention``
  classmethod that requires an exact ``webmention`` token whether
  BeautifulSoup parsed ``rel`` as a list or a raw string.
- ``src/indieweb/sanitizers.py`` ``sanitize_remote_webmention_url``
  drops any URL containing userinfo (``user:pass@host``).
  ``https://attacker.example@trusted.example/`` is a known phishing
  vector that previously passed validation because the host portion is
  syntactically a valid HTTP URL.
- ``src/indieweb/views.py`` ``WebmentionEndpoint.is_valid_target`` now
  compares a normalized authority — lowercased scheme/host,
  IDNA-encoded host, and explicit default ports (``:80`` for ``http``,
  ``:443`` for ``https``) dropped — against an equally normalized
  ``Site.domain``. Without this normalization a sender could spoof
  targets like ``https://EXAMPLE.com:443/p`` against a configured
  ``example.com``.
- ``src/indieweb/templatetags/webmention_tags.py``
  ``_prepare_nested_response_for_display`` now also routes
  ``identity`` and ``response_url`` through
  ``sanitize_remote_webmention_url``. The bundled
  ``nested_response.html`` template renders ``firstof response_url
  identity`` into the response link's ``href``; sanitizing at display
  time defends latent rows and any future code path that bypasses
  ingestion validation.

Tests: ``tests/test_webmention_sender.py`` adds parametrized
regressions covering substring rel rejection (``not-webmention``,
``webmention-foo``, ``foo-webmention-bar``), exact-token acceptance
(including ``WEBMENTION`` and multi-token rel values), and the same
substring-rejection check for HTML ``<link>`` and ``<a>`` discovery.
``tests/test_webmention_endpoint.py`` adds ``is_valid_target``
regressions for default-port normalization, non-default-port mismatch,
and non-HTTP schemes. ``tests/test_webmention_processor.py`` adds a
parametrized regression covering userinfo rejection in
``sanitize_remote_webmention_url``.
``tests/test_webmention_templatetags.py`` adds
``test_show_webmentions_sanitizes_nested_response_identity_and_response_url``
asserting that latent ``javascript:`` / ``data:`` values in
``identity`` / ``response_url`` never reach the rendered HTML.

Documentation: no documentation needed updating because the public
HTTP and rendering contracts are unchanged; the changes are
defensive narrowings of values the spec already required to be
HTTP(S) URLs. ``docs/changelog.rst`` records the change.

Validation: ``uv run pytest`` (1449 passed, coverage 90.80%);
``uv run mypy`` (no issues); ``uv run prek run --all-files`` (clean).

### Close log-redaction gaps for Webmention outcomes and bearer tokens

``INDIEWEB_LOG_REDACTION="redact"`` previously left two INFO/WARNING
paths open: Webmention outcome log strings interpolated raw
``source_url`` / ``target_url`` values, and token-auth failure logs in
``TokenAuthMixin`` / ``TokenIntrospectionView`` echoed the first eight
bytes of submitted bearer tokens. Both paths now route through the
existing redaction helpers (with a new ``redact_token`` helper that
truncates in passthrough and digests in redact mode), so rotating
``SECRET_KEY`` invalidates digests and operators can run with
``INDIEWEB_LOG_REDACTION="redact"`` without leaking URLs or token
prefixes.

- ``src/indieweb/log_redaction.py`` adds ``redact_token``: in
  passthrough mode it returns ``{value[:8]}...`` (matching the existing
  diagnostic shape) and in redact mode a stable 12-hex HMAC digest
  keyed with ``SECRET_KEY``. Empty input returns ``""``.
- ``src/indieweb/views.py`` ``TokenAuthMixin.authenticated`` and
  ``TokenIntrospectionView._token_for_key`` now log via
  ``redact_token(key)`` for token-not-found / expired-token /
  duplicate-token / introspection-not-found / introspection-expired
  paths.
- ``src/indieweb/processors.py`` wraps every INFO/WARNING ``source_url``
  / ``target_url`` interpolation in the ``_WebmentionOutcome`` log
  strings (410 Gone, fetch failure, target-not-in-source, vouch
  verification failure, spam, success, size-limit warning) with
  ``redact_url``. ERROR-level log lines retain raw URLs intentionally
  for incident response.
- ``tests/test_log_redaction.py`` adds: three pure-helper tests for
  ``redact_token`` (passthrough truncates, redact digests stably,
  empty value); two end-to-end token-auth tests asserting the
  submitted token's first eight bytes never appear in INFO/WARNING
  logs in redact mode (one for ``TokenAuthMixin``, one for
  ``TokenIntrospectionView``); and two Webmention-outcome tests
  exercising the 410 Gone path with an injected ``httpx.MockTransport``
  to assert the source URL is absent in redact mode and present in
  passthrough mode.
- ``docs/configuration.rst`` extends the ``INDIEWEB_LOG_REDACTION``
  section to document Webmention outcome coverage and the new
  ``redact_token`` behavior across both modes. ``docs/changelog.rst``
  records the change.

Validation: ``uv run pytest`` (suite passes); ``uv run mypy``
(no issues); ``uv run prek run --all-files`` (clean).

### Add a WebSub secret encryption rotation path

WebSub shared secrets are encrypted at rest with key material derived
from Django's ``SECRET_KEY``. Rotating ``SECRET_KEY`` previously
required re-subscribing every feed. The model now also accepts keys
listed in ``SECRET_KEY_FALLBACKS`` for decryption, mirroring how Django
itself handles cookie signing and password hashing across rotations.
New encryption always uses the primary key. Crucially, every save of a
``WebSubSubscription`` row also passively re-encrypts a
fallback-bound ciphertext under the primary, so subscriptions migrate
to the new key on the next save — including renewals that omit
``secret`` (where ``set_secret`` is never called).

- ``src/indieweb/models.py`` extracts ``_websub_secret_fernet_for_key``
  (single Fernet from one ``SECRET_KEY`` value) plus a new
  ``_websub_secret_keys()`` helper that returns the primary and any
  ``SECRET_KEY_FALLBACKS``. ``_websub_secret_fernet()`` now returns the
  primary Fernet only (used for new encryption) and a sibling
  ``_websub_secret_multifernet()`` returns a ``MultiFernet`` over
  primary + fallbacks for decryption. ``WebSubSubscription.decrypt_secret``
  uses the multi-fernet so existing rows remain readable across
  rotations.
- ``WebSubSubscription.save`` now routes any
  already-encrypted ``secret`` / ``pending_secret`` through a new
  ``_maybe_reencrypt_under_primary`` classmethod. The fast path tries
  to decrypt with the primary Fernet only; on success the input is
  returned unchanged so saves are idempotent for already-migrated
  rows. On primary failure the helper round-trips through the
  multi-fernet to recover the plaintext and re-encrypts under the
  primary. When the save mutated either column it adds the affected
  field name(s) plus ``modified`` to ``update_fields`` if the caller
  passed one — without this, renewal saves
  (``request_websub_subscription`` calls ``save(update_fields=[...])``
  without ``secret``) would mutate the in-memory object but never
  persist the migrated ciphertext. This is the mechanism that makes
  the documented "rotation completes after every active subscription
  has been saved at least once" behavior accurate.
- ``tests/test_websub_subscriber.py`` adds seven focused regression
  tests covering: decrypt-with-fallback, fail-when-no-key,
  encrypt-uses-primary-after-rotation, ``set_secret``-after-rotation
  binding, save-without-``set_secret``-call-still-migrates,
  ``save(update_fields=...)``-still-persists-migration, and
  save-is-idempotent-for-already-migrated-rows.
- ``docs/websub.rst`` and ``docs/configuration.rst`` replace the
  "rotating ``SECRET_KEY`` requires re-subscribing" caveat with
  instructions for using ``SECRET_KEY_FALLBACKS`` for staged rotation
  and note that operators can remove the old key once every active
  subscription has been saved at least once under the new primary
  (any successful renewal, callback verification, or lease/state
  bookkeeping save triggers a save).

Validation: ``uv run pytest`` (suite passes); ``uv run mypy``
(no issues); ``uv run prek run --all-files`` (clean).

### Enforce authorization-code expiry in legacy IndieAuth code verification

The legacy ``code`` / ``client_id`` verification POST on the authorization
endpoint now enforces the same ``INDIWEB_AUTH_CODE_TIMEOUT`` window the
token-exchange path has always applied. A stale code is rejected with
``400 Invalid authorization code`` and the matched ``Auth`` row is deleted
so the same code cannot be reused for verification or exchange.

- ``src/indieweb/views.py`` extracts the expiry check into a module-level
  ``_auth_code_is_expired`` helper used by both ``TokenView.post`` and
  ``AuthView._verify_auth_code``. The helper preserves the historical
  ``INDIWEB`` setting-name typo for backward compatibility.
- ``tests/test_auth_endpoint.py`` adds
  ``test_post_verify_auth_code_rejects_expired_code`` (asserts 400 and that
  the row is gone) and
  ``test_post_verify_auth_code_accepts_fresh_code_within_window``
  (asserts 200 with the row still present, since verification is
  non-destructive on success).
- ``docs/indieauth.rst`` updates the security-considerations entry on
  auth-code timeout to note that both the token-exchange POST and the
  legacy verification POST enforce the same window and delete the row
  on rejection. ``docs/changelog.rst`` records the change.

Validation: ``uv run pytest`` (suite passes); ``uv run mypy``
(no issues); ``uv run prek run --all-files`` (clean).

### Harden Micropub JSON parsing against deeply nested bodies

``json.loads`` raises ``RecursionError`` (not ``JSONDecodeError``) for
JSON objects or arrays nested beyond the interpreter's recursion limit.
The previous Micropub create, action, and media JSON paths only caught
``JSONDecodeError`` / ``UnicodeDecodeError``, so a nested-bomb body
bypassed validation and surfaced as an authenticated HTTP 500. The
shared loader now catches ``RecursionError`` and treats it the same as
any other malformed body: ``400 invalid_request``.

- ``src/indieweb/views.py`` introduces ``_load_micropub_json_object``,
  a module-level helper that parses each ``application/json`` request
  body once, caches the result on the request, and returns either the
  parsed ``dict`` or a sentinel indicating malformed/non-object JSON.
  ``MicropubView._parse_json_request``, ``_post_action``,
  ``_reject_invalid_json``, ``_action_payload``, and
  ``MicropubMediaView._json_payload`` all delegate to the helper, so
  each authenticated body is parsed at most once. The catch list now
  includes ``RecursionError`` alongside ``JSONDecodeError``,
  ``UnicodeDecodeError``, and the existing defensive
  ``AttributeError``.
- ``tests/test_micropub_actions.py`` adds
  ``test_recursion_error_in_json_loads_returns_400_not_500`` and
  ``test_recursion_error_on_action_post_returns_400_not_500`` to
  ``TestMicropubMalformedJsonBody``.
  ``tests/test_micropub_media.py`` adds
  ``test_media_post_with_recursion_error_in_json_loads_returns_400_not_500``.
  All three deterministically force ``json.loads`` in the views
  module to raise ``RecursionError`` via a thin ``_ProxyJson`` shim,
  rather than relying on a deeply nested payload — interpreter stack
  budgets and the C-accelerated ``_json`` module's recursion
  accounting vary across the supported Python matrix (a 4_000-deep
  payload decoded fine on Python 3.13.12 in this repo, missing the
  catch path entirely). Each test asserts ``400`` with no entries
  created or hook calls observed.
- ``docs/changelog.rst`` records the change. No other documentation
  needed updating because the public response shape is unchanged.

Validation: ``uv run pytest`` (1449 passed, coverage 90.80%);
``uv run mypy`` (no issues); ``uv run prek run --all-files`` (clean).

### Security residuals review follow-up

Independent review of the recently-landed security-residuals work surfaced
three Warning-level findings; all three are addressed in a single change.

- ``src/indieweb/views.py`` ``AuthView._handle_consent`` now applies the
  same ``_first_length_error`` guard used by ``AuthView.get`` and
  ``TokenView.post`` (P4.2 gap). Overlong ``client_id``, ``redirect_uri``,
  ``state``, ``me``, and ``scope`` on the consent POST are rejected with
  ``400 invalid_request`` before any ``Auth.objects.create``.
  ``tests/test_auth_endpoint.py`` adds three consent-POST regressions
  covering overlong ``state``, ``client_id``, and ``redirect_uri``.
- ``src/indieweb/websub.py`` ``accept_websub_delivery`` now short-circuits
  when ``_delivery_replay_window_seconds()`` returns ``None`` (operator set
  ``INDIEWEB_WEBSUB_DELIVERY_REPLAY_WINDOW_SECONDS`` to ``0`` or unset to
  disable). Disabling the window again means duplicates are accepted
  unconditionally and the configured hook fires for every delivery, with
  no row inserted into ``WebSubAcceptedDelivery``. This restores the
  documented "disable replay detection" semantics.
  ``tests/test_websub_subscriber.py``: the prior
  ``test_accept_websub_delivery_window_disabled_still_blocks_concurrent_duplicate``
  codified the wrong behavior and was rewritten as
  ``test_accept_websub_delivery_window_disabled_accepts_all_duplicates``;
  a new HTTP-level regression
  ``test_replay_window_disabled_accepts_all_duplicates`` confirms the
  callback view accepts duplicate POSTs and dispatches the hook twice.
- ``tests/test_documentation_snippets.py`` ``KNOWN_SETTINGS`` now lists
  ``INDIEWEB_REDIRECT_URI_VALIDATOR`` (it is documented in
  ``docs/configuration.rst`` alongside ``INDIEWEB_REDIRECT_URI_ALLOWLIST``,
  but was missing from the documentation snippet sanity-check). The
  assertion message is also relaxed from "hardening snippet" to
  "configuration.rst" to match the actual file-wide check.

Validation: ``uv run pytest -q`` (1410 passing), ``uv run mypy`` (no
issues), and ``uv run prek run --all-files`` (all hooks pass).

## 2026-05-08

### P4.2 — Validate inbound protocol field lengths

Public and protocol-facing views now reject overlong input fields with
``400 invalid_request`` before any database write or queue enqueue,
using the backing ``Auth`` and ``Webmention`` model ``max_length``
values as the source of truth. This is a backlog hardening item rather
than a security residual from ``SECURITY_ANALYSIS.md``: the prior
behavior would surface as ``DataError`` at model save (or silent
truncation depending on the storage backend) instead of a clean
protocol error.

- ``src/indieweb/views.py`` derives module-level constants from
  ``Webmention._meta.get_field("source_url")`` etc. so the limits stay
  in sync with the model. New helper ``_length_error_response`` shapes
  a uniform 400 ``invalid_request: <field> exceeds maximum length``
  response and logs the field name and observed/limit lengths;
  ``_first_length_error`` returns the first error across an ordered
  tuple of ``(field_name, value, max_length)`` triples so each view
  guards its inputs in one place.
- ``WebmentionEndpoint.post`` validates ``source``, ``target``, and
  ``vouch`` URL lengths after the missing-parameter check and before
  ``URLValidator``. ``AuthView.get`` validates ``client_id``,
  ``redirect_uri``, ``state``, ``me``, and ``scope`` after the
  required-parameter check and before scope normalization.
  ``TokenView.post`` checks the same fields via a new
  ``_check_input_lengths`` method, chained with the existing
  ``_token_grant_type_error`` and ``_token_client_id_error`` guards.
- ``tests/test_webmention_endpoint.py`` adds three regressions
  exercising overlong ``source``, ``target``, and ``vouch`` URLs and
  asserts no ``Webmention`` row is created.
  ``tests/test_auth_endpoint.py`` adds five regressions covering
  overlong ``state``, ``client_id``, ``redirect_uri``, ``me``, and
  ``scope`` on the authorization GET.
  ``tests/test_token_endpoint.py`` adds four regressions covering
  overlong ``client_id``, ``redirect_uri``, ``me``, and ``scope`` on
  the token POST and asserts no ``Token`` row is created.
- ``docs/changelog.rst`` records the change.

Validation: ``uv run pytest -q`` (1406 passed); ``uv run mypy`` (no
issues); ``uv run prek run --all-files`` (clean).

### P4.1 — Privacy-oriented logging redaction

Added an opt-in log redaction mode that replaces privacy-sensitive
URL/state values with stable HMAC-SHA256 digests in INFO/WARNING log
lines emitted by the IndieAuth, Micropub, Webmention, and WebSub code
paths. Authorization codes and bearer tokens were already redacted, but
logs still echoed ``client_id``, ``redirect_uri``, ``state``, ``me``,
Webmention source/target URLs, and WebSub hub URLs verbatim.

- ``src/indieweb/log_redaction.py`` is a new module providing
  ``redact_url``, ``redact_url_origin`` (digests scheme+host so multiple
  paths under the same origin collapse together), and ``redact_state``.
  All three accept an explicit ``mode=`` argument and otherwise read
  ``INDIEWEB_LOG_REDACTION`` (default ``"passthrough"``). Unknown values
  fall back to ``"passthrough"``. Digests are 12 hex chars from
  HMAC-SHA256 keyed with ``SECRET_KEY``: one-way, stable per input,
  invalidated by ``SECRET_KEY`` rotation.
- ``src/indieweb/views.py`` wraps INFO/WARNING log calls covering the
  authorization GET, consent verification, token exchange, resource
  server client gating, ``me`` mismatch, and Micropub entry/media
  rejections. ``src/indieweb/processors.py`` wraps the Webmention
  processing INFO line and the stale-outcome / vouch-preservation logs.
  ``src/indieweb/websub.py`` wraps the subscription request failure and
  hub notification failure WARNING lines. ERROR-level logs are left
  intact so operators retain full URLs for incident response.
- ``docs/configuration.rst`` documents the setting under a new
  ``INDIEWEB_LOG_REDACTION`` section anchored at ``log-redaction`` and
  adds ``INDIEWEB_LOG_REDACTION = "redact"`` to the ``Production
  hardening`` snippet.
- ``tests/test_log_redaction.py`` is new. Helper-level tests cover both
  modes, the stable-digest property, origin collapsing, fixed-length
  output, mode resolution from settings, and unknown-value fallback. Two
  Django integration tests exercise the auth GET handler and assert the
  raw ``redirect_uri`` and ``state`` values do not appear in INFO logs
  in redact mode while remaining present in passthrough mode.
- ``tests/test_documentation_snippets.py`` adds
  ``INDIEWEB_LOG_REDACTION`` to ``KNOWN_SETTINGS`` so removing it from
  the hardening snippet fails CI.
- ``docs/changelog.rst`` records the change. ``SECURITY_ANALYSIS.md``
  marks the matching residual resolved.

Validation: ``uv run pytest -q`` (1394 passed); ``uv run mypy`` (no
issues); ``uv run prek run --all-files`` (clean).

### P3.3 — Public-safe Webmention status mode

Added an optional minimal response mode for the Webmention status endpoint.
Status URLs at ``/indieweb/webmention/<status-token>/`` already use opaque,
high-entropy tokens, but the default response body echoes the stored
``source`` and ``target`` URLs alongside ``status`` and ``verified_at``.
That shape is intended as token-holder diagnostics; deployments where a
leaked status URL must not reveal the URL pair can now opt into a minimal
public-safe mode.

- ``src/indieweb/views.py`` (``WebmentionStatusView``) reads
  ``INDIEWEB_WEBMENTION_STATUS_PUBLIC`` (default ``False``). When ``True``,
  the JSON body contains only ``status`` and, when set, ``verified_at``;
  ``source``, ``target``, and any other fields are omitted. Default
  behavior is unchanged.
- ``docs/configuration.rst`` documents the new setting and adds it to the
  ``Production hardening`` snippet (anchored at ``production-hardening``).
  ``docs/webmention.rst`` and ``docs/api.rst`` describe the default
  response as token-holder diagnostics and cross-reference the setting.
- ``tests/test_webmention_endpoint.py`` adds three regressions:
  ``test_webmention_status_public_mode_returns_minimal_fields`` checks that
  ``source``, ``target``, and any vouch fields are dropped (and that none of
  those URLs leak as substrings); ``test_webmention_status_public_mode_pending_omits_verified_at``
  confirms unverified rows return ``{"status": "pending"}``;
  ``test_webmention_status_default_mode_returns_full_fields`` pins the
  default diagnostic shape.
- ``tests/test_documentation_snippets.py`` adds
  ``INDIEWEB_WEBMENTION_STATUS_PUBLIC`` to ``KNOWN_SETTINGS`` so removing
  the setting from the hardening snippet fails CI.
- ``docs/changelog.rst`` records the change. ``SECURITY_ANALYSIS.md`` marks
  the matching residual resolved.

Validation: ``uv run pytest -q`` (1387 passed); ``uv run mypy`` (no
issues); ``uv run prek run --all-files`` (clean).

### P3.2 — Document injected HTTP-client trust

Doc-only change. Several django-indieweb APIs accept an optional
``client`` keyword that takes an ``httpx.Client``. When a caller provides
one, the project trusts the transport: DNS-based SSRF blocking and IP
pinning are not applied to that client's requests. The source docstrings
in ``src/indieweb/processors.py``, ``src/indieweb/senders.py``, and
``src/indieweb/websub.py`` already warned about this; the public docs now
mirror the warning so production callers do not enable the test/integration
escape hatch by accident.

- ``docs/webmention.rst`` adds a ``.. warning::`` block under
  ``Receive-Side Network and Resource Limits`` (anchored at
  ``webmention-injected-client-warning``) covering
  ``WebmentionProcessor(client=...)``, ``process_queued_webmention``,
  ``WebmentionSender.discover_endpoint``,
  ``WebmentionSender.send_webmention``, and
  ``WebmentionSender.fetch_content``. The Vouch sender example
  cross-references the warning.
- ``docs/websub.rst`` upgrades the existing brief ``notify_hubs()`` mention
  into a ``.. warning::`` block (anchored at
  ``websub-injected-client-warning``) covering ``notify_hubs()`` and
  ``request_websub_subscription()``. The subscription helper section
  cross-references the warning.
- ``docs/configuration.rst`` adds an ``Injected HTTP Clients`` subsection
  under ``Security Configuration`` that names every API and points readers
  at the prominent warnings and source docstrings.
- ``docs/api.rst`` adds a brief paragraph under ``WebSub Publisher Helpers``
  pointing at the same prominent warnings and source docstrings.
- ``tests/test_documentation_snippets.py`` adds
  ``test_injected_client_warning_present`` so removing the warning from
  ``docs/webmention.rst`` or ``docs/websub.rst`` fails CI.
- ``docs/changelog.rst`` records the doc-only change.
- ``SECURITY_ANALYSIS.md`` marks the corresponding lower-priority residual
  resolved.

Validation: ``uv run pytest tests/test_documentation_snippets.py -v
--no-cov`` (2 passed); ``uv run pytest -q`` (1381 passed); ``uv run mypy``
(no issues); ``uv run prek run --all-files`` (all hooks passed).

### P3.1 — Optional Micropub URL policy hook

``INDIEWEB_MICROPUB_URL_POLICY`` is a new optional dotted-path setting that
gates submitted URLs for the Micropub entry source query
(``GET /indieweb/micropub/?q=source&url=...``), the media source-by-URL query
(``GET /indieweb/media/?q=source&url=...``), and the media delete action
(``POST /indieweb/media/`` with ``action=delete``) before the URL is forwarded
to the configured ``INDIEWEB_MICROPUB_HANDLER``. The setting is unset by
default; existing deployments are unaffected. Returning ``True`` permits the
request; any other return value yields ``400 invalid_request``. Callable
exceptions, import failures, and non-callable resolutions fail closed with
``500`` and are logged. The hook intentionally avoids a hard same-host rule
because media may legitimately live on storage or CDN hosts.

- ``src/indieweb/views.py`` adds ``_resolve_micropub_url_policy``,
  ``_policy_unavailable``, and ``_enforce_micropub_url_policy`` near the
  other dotted-path resolvers. The three call sites
  (``MicropubView._handle_source_query``,
  ``MicropubMediaView._handle_source_by_url_query``,
  ``MicropubMediaView._handle_delete``) consult the gate after URL extraction
  and before any handler call. ``kind`` is ``"entry"`` for entry source and
  ``"media"`` for both media surfaces so a single callable can apply
  different rules per surface.
- ``tests/micropub_policies.py`` adds reusable fixture callables
  (``reject_all``, ``allow_all``, ``allow_only_https``, ``raise_runtime``).
  ``tests/test_micropub_source.py`` and ``tests/test_micropub_media.py`` add
  rejection, runtime-error, and import-error coverage for each surface, plus
  an assertion that the media delete handler is not called when policy
  rejects.
- ``docs/configuration.rst`` documents the setting, fail-closed semantics,
  and an example dotted path. The ``Production hardening`` snippet is
  extended with the new setting and an explanatory bullet; the trailing
  "future settings" note no longer mentions the URL policy hook.
- ``docs/micropub.rst`` adds an "Optional URL policy hook" subsection under
  the media source/delete documentation describing the callable signature,
  ``kind`` values, and fail-closed semantics, with a cross-reference to the
  hardening section.
- ``tests/test_documentation_snippets.py`` adds
  ``INDIEWEB_MICROPUB_URL_POLICY`` to ``KNOWN_SETTINGS`` so the snippet
  guard fails CI if the setting name drifts.

### P2.6 — WebSub replay-history cap "unbounded by count" semantics

``INDIEWEB_WEBSUB_DELIVERY_REPLAY_HISTORY_MAX`` now accepts ``0`` as an
explicit "disable count-based eviction" opt-in. When set to ``0``,
``accept_websub_delivery`` skips the cap-maintenance branch entirely and
pruning happens purely by ``INDIEWEB_WEBSUB_DELIVERY_REPLAY_WINDOW_SECONDS``;
every accepted delivery body within the window is retained against replay.
The previous behavior (raising on ``0`` and falling back to the default cap)
silently re-enabled count-based eviction for operators who wanted unbounded
retention; the new behavior matches the documented intent.

- ``src/indieweb/websub.py`` ``_delivery_replay_history_max`` recognizes an
  explicit ``0`` before delegating to ``_positive_int`` and returns the same
  ``None`` "disabled" sentinel that ``= None`` produces. The cap-maintenance
  branch in ``accept_websub_delivery`` skips entirely when the helper returns
  ``None``. Empty/malformed values still fall back to the default ``64`` and
  are logged.
- ``tests/test_websub_subscriber.py`` adds
  ``test_replay_history_cap_zero_means_unbounded_by_count`` covering 100
  distinct accepted deliveries with the cap at ``0`` and a generous replay
  window; the existing
  ``test_accept_websub_delivery_evicts_oldest_history_when_cap_exceeded`` and
  ``test_accept_websub_delivery_treats_empty_history_max_as_default`` lock in
  the count-based and default-fallback paths.
- ``docs/websub.rst`` and ``docs/configuration.rst`` document the ``0``
  opt-in alongside the high-volume eviction caveat for the default cap.
- ``SECURITY_ANALYSIS.md`` marks the residual resolved.

No migrations or other settings changes.

### P2.5 — Prevent unauthenticated Vouch metadata downgrade on existing Webmentions

A repeat Webmention submission for an existing source/target row no longer
replaces a previously verified Vouch with an unverified one. Both the queued
receive path (``_store_webmention_submission``) and the synchronous processor
path (``WebmentionProcessor.process_webmention``) now preserve a row's
``vouch_url`` and ``vouch_verified_at`` when a newly submitted Vouch URL
fails verification or when verification is not performed. Verified Vouch
metadata is replaced only after the new Vouch successfully verifies.

- ``src/indieweb/views.py`` ``_store_webmention_submission`` skips the
  ``vouch_url`` / ``vouch_verified_at`` write when the row already has
  ``vouch_verified_at`` set; the submitted URL is stashed on a non-persisted
  ``_submitted_vouch_url`` attribute for in-memory callers (the queued worker
  reloads the row by id and therefore silently discards the new URL when a
  prior verified Vouch is in place — preserving the verified state is the
  intended semantics).
- ``src/indieweb/processors.py`` ``WebmentionProcessor.process_webmention``
  records whether the row had a prior verified Vouch before mutating the
  in-memory ``vouch_url`` for verification, and in the persistence phase
  preserves the prior verified metadata when the newly submitted Vouch did
  not verify. Rows without a prior verified Vouch keep the existing behavior
  of accepting the submitted URL with a cleared timestamp.
- ``tests/test_webmention_endpoint.py`` adds
  ``test_async_repeat_submission_does_not_downgrade_verified_vouch``.
- ``tests/test_webmention_processor.py`` adds
  ``test_repeat_submission_with_failing_vouch_keeps_previous_verified_metadata``
  and ``test_repeat_submission_with_succeeding_vouch_replaces_verified_metadata``.
- Validation: ``uv run pytest -q`` (1370 passed), ``uv run mypy``,
  ``uv run prek run --all-files``.
- Docs: ``docs/changelog.rst`` notes the behavior change; ``SECURITY_ANALYSIS.md``
  marks the residual resolved.

### P2.4 — Preserve staged WebSub secret rotations on denied callbacks

`record_websub_denial` no longer clears the staged secret rotation
(`pending_secret`, `pending_secret_set`) when the denied callback
corresponds to an active renewal. The active subscription stays in
`STATE_ACTIVE`, the active `secret` continues to validate hub
deliveries, and the staged rotation remains available for an explicit
operator retry. Fresh-subscribe denials (state `pending_subscribe`)
still transition to `STATE_DENIED` and clear the pending secret state
so a follow-up subscribe starts from a clean slate.

- `src/indieweb/websub.py` gates the secret-clearing branch on
  `subscription.state != WebSubSubscription.STATE_ACTIVE` and only
  includes `pending_secret` / `pending_secret_set` in the
  `update_fields` list when those fields actually change.
- `tests/test_websub_subscriber.py` adds
  `test_denied_renewal_preserves_active_secret_and_staged_rotation`
  and `test_denied_initial_subscribe_clears_pending_secret_state`,
  and updates
  `test_callback_denial_for_active_renewal_preserves_current_subscription`
  to assert the staged rotation is retained.
- Validation: `uv run pytest -q` (1367 passed), `uv run mypy`,
  `uv run prek run --all-files`.
- Docs: `docs/changelog.rst` notes the behavior change;
  `SECURITY_ANALYSIS.md` marks the residual resolved.

### P2.3 — Production hardening profile for public IndieWeb endpoints

Added a copyable production-hardening settings snippet so internet-facing
IndieAuth/Micropub deployments can opt in to strict PKCE, ``me`` binding,
client/redirect URI allowlists, and per-endpoint rate limits without
deriving the setting names by reading source. No behaviour change.

- ``docs/configuration.rst`` adds a new ``Production hardening`` section
  (with a ``production-hardening`` reST label) containing a single
  copyable settings block covering ``INDIEWEB_REQUIRE_PKCE``,
  ``INDIEWEB_REQUIRE_PKCE_S256``, ``INDIEWEB_BIND_ME_TO_USER``,
  ``INDIEWEB_ALLOWED_CLIENT_IDS``, ``INDIEWEB_REDIRECT_URI_ALLOWLIST``,
  and concrete ``INDIEWEB_RATE_LIMITS`` entries for the bundled ``auth``,
  ``token``, ``token_introspection``, ``micropub``, ``media``,
  ``webmention``, ``webmention_status``, and ``websub_callback`` keys
  (verified against ``rate_limit_key`` declarations in
  ``src/indieweb/views.py``). The section flags compatibility defaults
  as deliberate protocol-interop choices rather than recommended
  internet-facing settings, and notes that future P3/P4 hardening
  settings (logging redaction, public-safe Webmention status mode,
  Micropub URL policy hook) will be folded into the same section as they
  land.
- ``docs/indieauth.rst`` and ``docs/api.rst`` add ``.. seealso::``
  cross-references at the top pointing at the new section. ``README.rst``
  gains a short ``Production Deployment`` paragraph linking to the
  rendered docs page so the snippet is discoverable from the project
  landing page.
- ``tests/test_documentation_snippets.py`` is a new sanity test that
  reads ``docs/configuration.rst`` and asserts the section header plus
  the six setting names exist verbatim, so renaming or removing a
  setting in code without updating the snippet fails CI. Settings
  introduced by later P3/P4 tasks are intentionally omitted from the
  asserted set until those settings exist.

Validation: ``uv run pytest -q`` (1365 passed), ``uv run mypy``
(no issues), ``uv run prek run --all-files`` (all hooks passed).
``SECURITY_ANALYSIS.md`` marks the residual resolved.

### P2.2 — Stop leaking Micropub create handler exception details to clients

Aligned the Micropub create error path with the rest of the action handlers so
unexpected exceptions no longer flow through to authenticated clients.

- ``src/indieweb/views.py`` ``MicropubView.post`` create branch now catches
  ``ValueError`` separately and returns ``400 invalid_request`` (logged at
  warning level, exception text not echoed to the client). Any other
  exception is logged via ``logger.exception("Unexpected error in
  create_entry")`` and the response is ``500`` with an empty body, matching
  ``update_entry``, ``delete_entry``, ``undelete_entry``, ``get_entry``, and
  the media handler error semantics.
- ``tests/test_micropub_create.py`` adds two regression tests:
  ``test_create_returns_400_for_value_error`` (handler ``ValueError`` →
  ``400 invalid_request`` plain-text body) and
  ``test_create_returns_500_for_unexpected_exception`` (``RuntimeError``
  with secret-shaped text → ``500`` with empty body, secret text never
  appears in response, but does appear in server logs).
- Documentation: ``docs/micropub.rst`` documents the create error semantics
  alongside the existing update/delete/undelete description.
  ``docs/api.rst`` adds explicit ``400 invalid_request`` and ``500`` rows to
  the create-action response section. ``docs/changelog.rst`` records the
  change. ``SECURITY_ANALYSIS.md`` marks the residual resolved.

Validation: ``uv run pytest tests/test_micropub_create.py --no-cov`` passes.

### P2.1 — Harden WebSub delivery replay atomicity and side-effect ordering

Reworked the WebSub delivery replay-detection path so two concurrent
identical deliveries cannot both succeed, and dispatched the host hook with an
at-most-once-per-digest contract within the configured replay window.

- Added ``WebSubAcceptedDelivery`` in ``src/indieweb/models.py`` with a unique
  constraint on ``(subscription, body_digest)`` and a
  ``(subscription, accepted_at)`` index. Migration
  ``0025_websubaccepteddelivery`` creates the table; deployments must run
  ``manage.py migrate`` before serving traffic on the upgraded code. No
  backfill: replay history is bounded to a small window, so a brief
  post-deploy gap during which recently accepted digests are not protected
  against replay is acceptable.
- ``src/indieweb/websub.py`` adds ``accept_websub_delivery`` (the atomic
  prune-and-insert gate around the new model) and ``_hook_accepts_body_digest``
  (an ``inspect.signature``-based probe that tolerates ``TypeError`` and
  ``ValueError`` and falls back to the legacy keyword set). The legacy
  ``delivery_is_replay`` helper now reads from the new table and emits a
  ``DeprecationWarning``. ``record_websub_delivery`` no longer writes to the
  ``recent_accepted_delivery_digests`` JSON column. ``process_websub_delivery``
  and ``enqueue_websub_delivery`` accept an optional ``body_digest`` keyword
  argument and forward it to host callables that advertise it.
- ``src/indieweb/views.py`` ``WebSubCallbackView.post`` now computes the body
  digest, calls ``accept_websub_delivery`` for the atomic gate, and dispatches
  the hook only after the gate commits. The 409 replay response and 500
  failure responses keep the existing ``record_websub_delivery`` semantics.
  ``_dispatch_delivery`` carries the digest through to both the hook and the
  enqueue callable for opt-in idempotency keys.
- ``src/indieweb/admin.py`` registers ``WebSubAcceptedDeliveryAdmin`` with
  read-only fields for operator visibility into accepted-delivery state.
- Tests in ``tests/test_websub_subscriber.py`` rewrite the JSON-list
  history/eviction/window-prune coverage against the new
  ``WebSubAcceptedDelivery`` table; new coverage exercises the at-most-once
  hook contract on retry, the ``body_digest`` kwarg propagation across
  ``**kwargs``/explicit/legacy hook signatures, ``_hook_accepts_body_digest``
  edge cases, the ``DeprecationWarning`` from the legacy helper, the
  window-disabled unique-constraint gate, and a sequential proxy for two
  concurrent identical acceptances. ``tests/websub_hooks.py`` gains
  ``capture_delivery_with_digest`` and ``capture_delivery_legacy`` fixtures.
- Documentation: ``docs/websub.rst`` adds an "Idempotency contract" section
  and notes the atomic gate and ``body_digest`` propagation;
  ``docs/changelog.rst`` records the migration and the new contract;
  ``SECURITY_ANALYSIS.md`` marks the residual resolved.

The ``recent_accepted_delivery_digests`` JSON field on ``WebSubSubscription``
is no longer read or written by any code path. It remains in place on the
model for migration compatibility; a follow-up cleanup commit will drop the
field.

Validation: ``uv run pytest tests/test_websub_subscriber.py tests/test_websub.py
--no-cov`` passes.

### P1.4 — Bind IndieAuth ``redirect_uri`` values to ``client_id``

The IndieAuth authorization endpoint now binds the submitted ``redirect_uri``
to the submitted ``client_id`` so a trusted client identifier can no longer be
paired with an attacker-controlled redirect target.

- ``src/indieweb/views.py`` adds ``_origin_tuple``,
  ``_redirect_uri_origin_match``, ``_redirect_uri_allowlist_match``,
  ``_redirect_uri_allowed``, and a shared
  ``_auth_request_client_redirect_error`` helper. ``AuthView.get`` and
  ``AuthView._handle_consent`` now apply the layered policy:
  ``INDIEWEB_REDIRECT_URI_VALIDATOR`` (dotted path
  ``(client_id, redirect_uri) -> bool``) short-circuits both other layers and
  fails closed on import error, callable exception, non-callable values, and
  non-bool returns; ``INDIEWEB_REDIRECT_URI_ALLOWLIST`` (mapping of
  ``client_id`` to a list/tuple of allowlist entries) replaces the default
  rule for keyed clients with trailing-slash prefix entries and exact
  origin+path+query entries (fragments rejected); otherwise the
  ``redirect_uri`` *origin* (scheme, host, port after IDNA encoding and
  default-port collapsing) must equal the ``client_id`` origin. Host-only
  equality is not enough.
- ``src/indieweb/templates/indieweb/consent.html`` now shows a clearly
  labeled ``Redirect URI`` row so the user can verify the destination before
  approving.
- Added regression coverage in ``tests/test_auth_endpoint.py``
  (``test_authorize_rejects_cross_origin_redirect_by_default``,
  ``test_authorize_accepts_same_origin_redirect``,
  ``test_authorize_allowlist_overrides_same_origin``,
  ``test_authorize_allowlist_prefix_boundary``,
  ``test_authorize_validator_hook_overrides_allowlist``,
  ``test_authorize_validator_failure_fails_closed``) and
  ``tests/test_consent_screen.py``
  (``test_consent_screen_displays_redirect_uri``). New
  ``tests/test_redirect_validators.py`` provides ``allow_all`` and
  ``broken_path`` callables for the validator-hook tests. Existing tests that
  intentionally exercised cross-origin ``client_id``/``redirect_uri`` pairs
  while testing client-policy normalization now configure
  ``INDIEWEB_REDIRECT_URI_ALLOWLIST`` or
  ``INDIEWEB_REDIRECT_URI_VALIDATOR`` so the new binding does not block their
  scenario.
- Documented the layered policy in ``docs/indieauth.rst`` (new "Redirect URI
  Binding" section), the two new settings in ``docs/configuration.rst``, and
  the change in ``docs/changelog.rst`` with the explicit
  backwards-incompatibility note. ``SECURITY_ANALYSIS.md`` records the
  residual as resolved.

This change is a backwards-incompatible default for deployments that
previously relied on cross-origin ``client_id``/``redirect_uri`` pairs without
configuring a custom validator. Such deployments must add the necessary
entries to ``INDIEWEB_REDIRECT_URI_ALLOWLIST`` or set
``INDIEWEB_REDIRECT_URI_VALIDATOR`` before upgrading; otherwise the
authorization endpoint returns HTTP 400 ``invalid redirect_uri for
client_id``.

### P1.3 — Serialize authorization-code exchange under a database lock

The token endpoint now wraps the consume-and-issue sequence for matched
authorization codes in ``transaction.atomic()`` so two concurrent exchanges
for one code cannot both succeed.

- ``src/indieweb/views.py`` (``TokenView.post``) now opens a
  ``transaction.atomic()`` block once an ``Auth`` row has been validated.
  Inside the block the view evaluates
  ``Auth.objects.select_for_update().filter(pk=auth.pk).first()`` (defense in
  depth on Postgres/MySQL; a no-op on SQLite) and then runs the
  authoritative single-use gate: ``deleted, _ =
  Auth.objects.filter(pk=auth.pk).delete()``. If ``deleted == 0`` a competing
  exchange already consumed the code and the view returns the existing
  ``invalid_grant`` response without issuing a token. ``send_token`` now runs
  inside the same atomic block, and the reissue branch acquires
  ``Token.objects.select_for_update().filter(pk=token.pk).first()`` before
  rotating ``Token.key`` so a concurrent reissue cannot interleave another
  rotation between read and save on row-locking backends. A new
  ``_invalid_grant_response`` helper keeps the failure path consistent with
  the existing ``_consume_invalid_grant`` shape.
- Added regression coverage in ``tests/test_token_endpoint.py``:
  ``test_concurrent_authorization_code_exchange_single_use`` patches
  ``QuerySet.first`` to delete the row mid-exchange (simulating a competing
  consumer between the row lock and the gated delete) and asserts the
  exchange returns 400 ``invalid_grant`` with no token issued;
  ``test_authorization_code_cannot_be_exchanged_twice`` exercises the
  serial single-use invariant; and
  ``test_token_exchange_acquires_row_lock_on_matched_auth`` spies on
  ``select_for_update`` to confirm the lock call site survives future
  refactors. The threading-based variant the spec hinted at was rejected
  because the test suite runs on SQLite ``:memory:`` where connections are
  not shared between threads and ``select_for_update`` is a no-op; the
  delete-count gate is what enforces single-use on every backend, and the
  patch-driven test exercises that gate deterministically.
- Validation: ``uv run pytest -q`` (1345 passed; +3 new tests over the prior
  1342 baseline), ``uv run mypy`` (no issues), ``uv run prek run
  --all-files`` (all hooks pass).
- Docs: ``docs/changelog.rst`` records the auth-code single-use lock under
  the existing Unreleased entry, this DONE entry replaces the
  ``BACKLOG.md`` Priority 1 item, and ``SECURITY_ANALYSIS.md`` Finding 5
  marks the concurrent exchange race resolved.

### P1.2 — Complete outbound HTTP hardening for protocol clients and secret-bearing redirects

All four sub-tasks of the P1.2 backlog item are now resolved across two
commits. The first commit (P1.2a) delivered the IP-block tightening and
``trust_env=False`` defaults; the second commit (P1.2b) adds the strict
cross-origin redirect mode and the ``hub.secret`` HTTPS gate.

- (P1.2a) Tightened ``_blocked_ip_address`` in ``src/indieweb/http_client.py``
  so it rejects multicast, reserved, unspecified, loopback, link-local, and
  private destinations regardless of whether ``ipaddress.is_global`` already
  covered them, and added explicit handling for NAT64 well-known
  (``64:ff9b::/96``) and local-use (``64:ff9b:1::/48``) prefixes by recursing
  on the embedded IPv4 address. This blocks NAT64 carriers of ``127.0.0.1``,
  ``169.254.169.254``, and similar dangerous v4 destinations.
- (P1.2a) Instantiated default ``httpx.Client(...)`` constructors in
  ``src/indieweb/processors.py``, ``src/indieweb/senders.py``, and
  ``src/indieweb/websub.py`` with ``trust_env=False`` so ambient
  ``HTTP(S)_PROXY``, ``NO_PROXY``, and CA bundle environment variables cannot
  redirect or downgrade the screened connection path. Injected client branches
  are unchanged; callers that supply their own client retain full control.
- (P1.2b) Added a strict cross-origin redirect mode to
  ``request_with_safe_redirects`` and ``stream_with_safe_redirects`` via a new
  ``cross_origin_strip`` keyword argument (default ``False``). When enabled,
  a redirect whose target origin (scheme/host/port) differs from the URL that
  produced the redirect raises ``WebmentionRedirectError`` before any network
  call to the new origin is made. The Webmention sender path
  (``request_with_webmention_redirects``) keeps the default permissive
  behavior because Webmention POST compatibility intentionally preserves the
  method/body across origins.
- (P1.2b) Wired ``cross_origin_strip=True`` into the WebSub subscribe path
  (new ``_post_subscription_request`` helper used by
  ``request_websub_subscription``) and the publish path (``notify_hubs``).
  ``hub.secret``-bearing subscribe requests, hub redirects, and publish
  redirects can no longer cross origins with the original POST body.
- (P1.2b) Added a typed ``WebSubSecretRequiresHTTPSError`` (a ``ValueError``
  subclass) and gated ``_post_subscription_request`` on the hub URL scheme
  before any network call. Sending ``hub.secret`` to a plain-HTTP hub now
  raises immediately and is recorded as a subscription request failure
  through the existing ``_save_subscription_request_failure`` path.
- Added regression tests in ``tests/test_http_client.py`` covering both the
  expanded IP-block table (NAT64, CGNAT, IPv6 discard prefix, multicast,
  unspecified, broadcast) and a static check that every default
  ``httpx.Client(...)`` construction in the protocol clients sets
  ``trust_env=False``, plus new
  ``test_strict_redirect_rejects_cross_origin`` and
  ``test_safe_redirect_allows_same_origin_when_strict`` tests for the new
  helper mode. ``tests/test_websub_subscriber.py`` gains
  ``test_subscription_with_secret_rejects_http_hub`` covering the new
  HTTPS-required gate. ``tests/test_websub.py`` was updated to assert the
  cross-origin error string for the existing private-redirect rejection test.
- Validation: ``uv run pytest -q`` (1342 passed), ``uv run mypy`` (no issues),
  ``uv run prek run --all-files`` (all hooks pass).
- Docs: ``docs/changelog.rst`` records the full P1.2 hardening; this DONE
  entry and ``SECURITY_ANALYSIS.md`` reflect all four sub-tasks as resolved.

### Restrict Webmention and Vouch source proof to rendered anchor links

- ``_html_links_to_target`` and ``_html_links_to_source_domain`` in
  ``src/indieweb/processors.py`` now iterate ``soup.find_all("a", href=True)``
  instead of any element carrying an ``href`` attribute. Non-rendered carriers
  such as ``<link rel="canonical">``, ``<base>``, and ``<area>`` no longer
  satisfy Webmention target verification or Vouch source-domain verification.
  ``_html_links_to_source_domain`` also gained the existing
  ``_has_non_rendered_ancestor`` guard for parity with target verification, so
  anchors inside ``<template>``, ``<script>``, ``<style>``, ``<noscript>``,
  ``<iframe>``, ``<svg>``, or HTML comments are skipped consistently.
- Added regression tests in ``tests/test_webmention_processor.py`` covering
  ``<link>``, ``<base>``, and ``<area>`` rejection plus ``<a>`` acceptance for
  both helpers, and updated the existing
  ``test_verify_target_link_*_non_anchor_href`` case to reflect the stricter
  policy.
- Validation: ``uv run pytest -q`` (1324 passed), ``uv run mypy`` (no issues),
  ``uv run prek run --all-files`` (all hooks pass).
- Docs: ``docs/changelog.rst`` records the security tightening; this DONE
  entry and ``SECURITY_ANALYSIS.md`` reflect the resolved residual.
- Changelog: see "Restrict Webmention and Vouch source proof to rendered
  anchor links" entry in ``docs/changelog.rst``.

### Tighten h-card render-time URL validation as defense-in-depth

- ``Profile._validate_h_card_urls`` now uses ``URLValidator(schemes=["http",
  "https"])``, and ``Profile._validate_quick_access_urls`` extends that
  restriction to the synced ``Profile.url`` and ``Profile.photo_url`` fields.
  The default ``URLField`` validator continues to run, so ``Profile.save()``
  rejects ``ftp``, ``ftps``, ``javascript``, ``data``, ``file``, and ``mailto``
  values via the existing ``full_clean()`` call.
- Added the ``h_card_safe_url`` and ``h_card_safe_urls`` template filters
  (``src/indieweb/templatetags/indieweb_tags.py``) wrapping
  ``sanitize_remote_webmention_url``. The bundled ``h-card.html`` template now
  passes every interpolated ``href``/``src`` (``h_card.url``, ``h_card.photo``,
  ``h_card.org.url``, ``profile.url``, ``profile.photo_url``) through the
  filters and skips emission when the result is empty. The list-form
  ``h_card_safe_urls`` filter is used to iterate ``h_card.url`` so
  ``forloop.first`` keys off the first *emitted* safe URL — preserving
  ``rel="me"`` for IndieAuth identity discovery even when an earlier raw entry
  was dropped by the sanitizer. This closes bypass paths like
  ``QuerySet.update``, ``bulk_update``, raw SQL, and ``loaddata`` fixtures that
  skip ``Profile.full_clean``.
- Outbound h-card links now carry ``rel="me noopener"`` (first profile URL,
  preserving IndieAuth identity discovery) or ``rel="nofollow noopener"``
  (subsequent profile URLs), and every ``<a class="u-url">`` / ``<img
  class="u-photo">`` element sets ``referrerpolicy="no-referrer"``. The org URL
  hardening from earlier work is preserved.
- ``mailto:`` email links now run the address through ``urlencode`` before
  splicing it into ``href``.
- Added regression tests in ``tests/test_profile_models.py`` covering ``ftp``,
  ``ftps``, ``javascript``, ``data``, and ``file`` rejection on
  ``h_card.url``/``h_card.photo``/``h_card.org.url``/``Profile.url``/
  ``Profile.photo_url``, and tests in ``tests/test_h_card_templatetags.py``
  asserting that bypass-path-injected unsafe URLs are not rendered, that the
  first profile URL keeps ``rel="me noopener"``, that subsequent URLs are
  ``rel="nofollow noopener"``, and that photos include
  ``referrerpolicy="no-referrer"``.
- Validation: ``uv run pytest`` (1316 passing); ``uv run mypy``; ``uv run ruff
  check .``; ``uv run ruff format --check .``; ``uv run prek run --all-files``;
  ``just docs``.
- Documentation: changelog gains an Unreleased entry. ``docs/h-card.rst``
  updated — rendered HTML example, IndieAuth ``rel="me"`` best-practice
  snippet, URL/email validation note, and custom-template override example all
  reflect the new filter usage and outbound link attributes so hosts copying
  the override do not reintroduce the unsafe rendering path.

### Add ``INDIEWEB_WEBSUB_DELIVERY_ENQUEUE`` for queued WebSub deliveries

- New optional setting ``INDIEWEB_WEBSUB_DELIVERY_ENQUEUE`` (dotted path to a
  callable) lets hosts hand accepted WebSub deliveries to a host-owned queue
  instead of running ``INDIEWEB_WEBSUB_DELIVERY_HOOK`` synchronously inside the
  callback request thread. The callable receives the same keyword arguments as
  the delivery hook (``subscription_id``, ``hub_url``, ``topic_url``, ``body``,
  ``headers``) so hosts can reuse one handler implementation for either mode.
- ``src/indieweb/websub.py`` adds ``WebSubDeliveryEnqueueError``,
  ``get_websub_delivery_enqueue()``, and ``enqueue_websub_delivery()`` mirroring
  the existing delivery-hook helpers.
- ``WebSubCallbackView.post`` (``src/indieweb/views.py``) invokes the enqueue
  callable after token, signature, size, content-type, and replay validation.
  On success, the view records a ``204`` delivery and skips the inline
  ``INDIEWEB_WEBSUB_DELIVERY_HOOK`` so the queued worker can run any host-side
  processing later. Import failures, non-callables, and exceptions raised by
  the enqueue callable are logged, recorded as ``delivery enqueue failed``, and
  returned as HTTP ``500`` so the hub retries.
- Tests in ``tests/test_websub_subscriber.py`` cover queued success (204,
  inline hook is **not** invoked), enqueue runtime failure, bad import path,
  and a non-callable enqueue setting. ``tests/websub_hooks.py`` gains
  ``capture_enqueue`` and ``failing_enqueue`` helpers plus an ``ENQUEUED``
  capture list.
- Validation: ``uv run pytest`` (full suite); ``uv run mypy``; ``uv run ruff
  check .``; ``uv run prek run --all-files``.
- Documentation: new ``INDIEWEB_WEBSUB_DELIVERY_ENQUEUE`` section in
  ``docs/configuration.rst`` next to the delivery-hook documentation, with an
  explicit note that the enqueue and inline hook are mutually exclusive at
  request time. Changelog: added an Unreleased entry describing the new
  setting and behavior.

### Drop ``unittest.mock`` module-name guards in ``http_client``

- ``request_with_safe_redirects`` and ``stream_with_safe_redirects``
  (``src/indieweb/http_client.py``) no longer detect ``unittest.mock`` clients
  by their ``__class__.__module__``. The previous guards silently disabled
  streaming size enforcement and IP pinning, which would have downgraded SSRF
  protection for any future caller wrapping a real ``httpx.Client`` in a
  ``unittest.mock.Mock`` (e.g. for tracing).
- ``WebmentionSender`` methods (``discover_endpoint``, ``send_webmention``,
  ``fetch_content``) now accept an optional ``client`` keyword argument, and
  ``WebmentionProcessor`` accepts ``client`` in ``__init__``. When a client is
  provided, the SSRF resolver is skipped (no DNS-based blocking, no IP
  pinning), mirroring the existing pattern in ``websub.request_websub_subscription``
  and giving tests a clean injection point for ``httpx.MockTransport``-backed
  clients. ``process_queued_webmention`` accepts the same kwarg and forwards it.
- Migrated all ``unittest.mock.Mock`` ``httpx.Client`` tests in
  ``tests/test_webmention_sender.py`` and ``tests/test_webmention_processor.py``
  to ``httpx.MockTransport``-backed real clients via the new injection point.
  A new ``_processor_client`` context manager mirrors the legacy ``return_value``
  / ``side_effect`` semantics on top of ``MockTransport`` to keep per-test
  changes mechanical.
- Validation: ``uv run pytest`` (1293 passing, 90% coverage); ``uv run mypy``
  (no issues); ``uv run ruff check .``; ``uv run prek run --all-files``.
- Changelog: added an Unreleased entry describing the public API addition
  (optional ``client`` kwarg) and the SSRF posture cleanup. No user-facing
  behavior change for production callers — ``client`` defaults to ``None``,
  preserving the previous DNS-and-pinning safety pipeline.

## 2026-05-07

### Restore Python 3.10 Webmention published-date parsing

- ``WebmentionProcessor._extract_published`` now normalizes ISO 8601 timezone
  offsets such as ``+0000`` to ``+00:00`` before calling
  ``datetime.fromisoformat``. This fixes nested Webmention response
  ``dt-published`` parsing on Python 3.10, where the compact offset form raised
  ``ValueError`` and left ``published`` empty.
- Added regression test
  ``tests/test_webmention_processor.py::TestWebmentionProcessor::test_extract_published_parses_compact_timezone_offset``.
- Validation: ``uv run tox -e py310-django52`` (1288 passing); ``uv run ruff
  check src/indieweb/processors.py tests/test_webmention_processor.py``;
  ``just docs``.
- Changelog: added an Unreleased bugfix entry. No additional documentation was
  needed because no public API or configuration changed.

### Decorate the token management view with ``xframe_options_deny``

- ``TokenManagementView`` (``src/indieweb/views.py``) is now decorated with
  ``@method_decorator(xframe_options_deny, name="dispatch")`` and the rendered
  response sets ``Content-Security-Policy: frame-ancestors 'none'``, mirroring
  the consent screen's posture. The default ``XFrameOptionsMiddleware`` would
  otherwise leave the revoke page at ``SAMEORIGIN``.
- Added regression test
  ``tests/test_token_management.py::test_token_management_blocks_framing``
  asserting ``X-Frame-Options: DENY`` and the matching CSP header.
- Validation: ``uv run pytest`` (full suite, 1286 passing).
- Changelog: added an Unreleased entry describing the new clickjacking
  protection.

### Serialize concurrent Webmention receives with ``select_for_update``

- ``WebmentionProcessor.process_webmention`` (``src/indieweb/processors.py``)
  now splits processing into two phases. Phase 1 runs every outbound HTTP
  call (source fetch, vouch fetch), microformat parsing, vouch verification,
  and spam scoring outside any DB lock and produces a typed
  ``_WebmentionOutcome`` that captures parsed fields and the vouch
  verification timestamp explicitly. Phase 2 enters ``transaction.atomic``,
  reloads the row with ``select_for_update().get(...)``, applies the
  pre-computed outcome onto that locked instance with tightly scoped
  ``update_fields``, and exits — so a slow source can no longer keep a row
  lock open, and a concurrent receive that committed changes between the
  initial ``get_or_create`` and the lock cannot have its unrelated field
  updates clobbered by a stale full save.
- ``_verify_vouch_for_webmention`` no longer writes ``vouch_verified_at``
  itself; it returns ``(allowed, verified_at)`` so the caller can persist the
  timestamp under the row lock alongside any pending ``vouch_url`` change.
  ``_WebmentionOutcome`` records the URL Phase 1 actually verified
  (``verified_vouch_url``); Phase 2 writes ``vouch_verified_at`` only when
  the locked row still holds that URL, so a concurrent ``vouch_url`` swap
  between phases cannot have a stale timestamp applied to its unverified
  URL. Spam outcomes carry ``vouch_verified_at`` and ``verified_vouch_url``
  as well, mirroring the previous behavior in which a successful Vouch
  verification followed by a spam classification still persisted the
  verification timestamp.
- Added a freshness gate so a slow older receive cannot overwrite a newer
  outcome that has already been committed. Every ``_WebmentionOutcome``
  carries the wall-clock ``received_at`` captured at the *start* of Phase
  1, before any outbound IO — so a request whose ``_fetch_source`` raises
  after a long timeout still reports a watermark from when the receive
  began rather than when the exception was caught, which would otherwise
  let an older request post-date a newer success. A new
  ``Webmention.last_received_at`` column (migration
  ``0024_webmention_last_received_at``) tracks the latest ``received_at``
  applied to the row. Under the row lock Phase 2 skips the outcome (and any
  pending ``vouch_url`` save) when
  ``locked.last_received_at >= outcome.received_at``. Every successful
  outcome write — failed, spam, or verified — now updates
  ``last_received_at`` via scoped ``update_fields``. ``fetched_at``
  continues to record the actual fetch-completion time on verified
  outcomes (used by ``WebmentionSourceSnapshot``); only the freshness
  watermark moved to start-of-phase-1.
- ``_store_source_snapshot_safely`` and ``_sync_nested_responses_safely`` now
  wrap their writes in nested ``transaction.atomic`` savepoints so a real
  database error in either is rolled back to its savepoint without poisoning
  the parent's verified save.
- ``webmention_received`` is dispatched via ``transaction.on_commit`` so
  receivers never observe state that the outer transaction later rolled back.
- Added regression tests in ``tests/test_webmention_processor.py``:
  ``test_processor_serializes_writes_and_fetches_outside_row_lock`` (asserts
  the source fetch precedes ``select_for_update``);
  ``test_processor_does_not_overwrite_concurrent_field_updates`` (simulates a
  concurrent ``vouch_url`` commit between the two phases and asserts it
  survives — verified to fail against the pre-fix code that saved the stale
  instance);
  ``test_processor_does_not_apply_vouch_timestamp_to_concurrently_changed_url``
  (verifies a different vouch URL, then a concurrent commit changes
  ``vouch_url`` between the phases — the verification timestamp must not be
  written onto the new, unverified URL; verified to fail against a
  URL-blind elif branch);
  ``test_processor_persists_vouch_verified_at_on_spam_outcome``
  (vouch verification succeeds, spam check then classifies the entry as
  spam, and the row must still record ``vouch_verified_at``; verified to
  fail when the spam outcome omits the vouch fields);
  ``test_processor_skips_stale_outcome_when_newer_outcome_already_committed``
  (pre-creates a row with a future ``last_received_at`` and a newer
  ``status='verified'`` payload, runs a stale receive whose source no longer
  links to the target, and asserts the row's verified state survives —
  verified to fail when the freshness gate is disabled);
  ``test_processor_freshness_watermark_uses_start_time_not_exception_time``
  (older receive's ``_fetch_source`` raises after a newer success has
  committed; pins ``timezone.now()`` so the start-time call lands before B
  and any later call lands after — asserts B's verified state survives,
  verified to fail with ``'failed' == 'verified'`` when the exception path
  stamps ``timezone.now()`` instead of the start-of-phase-1 watermark); and
  ``test_processor_preserves_verified_status_when_safe_helpers_raise_db_error``
  (raises ``IntegrityError`` from ``WebmentionSourceSnapshot.update_or_create``
  and asserts ``status='verified'`` is committed). Updated
  ``test_processor_emits_signal`` and
  ``test_processor_preserves_verified_status_when_source_snapshot_write_fails``
  to use ``django_capture_on_commit_callbacks`` since the signal now fires
  post-commit.
- Validation: ``uv run pytest`` (full suite, 1293 passing); ``uv run mypy
  src``; ``uv run ruff check .``.
- Changelog: refreshed the Unreleased entry to describe the IO-outside-lock
  refactor, the locked-instance reload with scoped ``update_fields``, the
  vouch persistence move into the lock, the savepoints in safe helpers, and
  the post-commit signal dispatch.

### Treat empty ``INDIEWEB_WEBSUB_DELIVERY_MAX_BYTES`` as the default cap

- ``_delivery_max_bytes()`` in ``src/indieweb/websub.py`` previously routed the
  configured value through ``_positive_int(...)``, which translated an empty
  string back to ``None``. Because ``None`` is the documented "disable cap"
  sentinel, an empty environment variable silently disabled the per-callback
  delivery body cap. The helper now mirrors the
  ``_hub_response_max_bytes()`` and ``_delivery_replay_history_max()``
  posture: ``None`` remains the explicit disable, and any malformed/empty
  value falls back to ``DEFAULT_WEBSUB_DELIVERY_MAX_BYTES`` (1 MiB) with a
  logged warning.
- Added a regression test
  ``test_callback_post_treats_empty_string_max_bytes_as_default`` that posts
  one byte over the default to the WebSub callback with
  ``INDIEWEB_WEBSUB_DELIVERY_MAX_BYTES=""`` and asserts the request fails
  closed with HTTP 413, mirroring
  ``test_notify_hubs_treats_empty_string_max_bytes_as_default`` for the
  hub-response cap and
  ``test_record_websub_delivery_treats_empty_history_max_as_default`` for the
  replay-history cap.
- Validation: ``uv run pytest`` (full suite); ``uv run mypy``; ``uv run ruff
  check .``.
- Documentation: tightened the
  ``INDIEWEB_WEBSUB_DELIVERY_MAX_BYTES`` entry in ``docs/configuration.rst``
  to describe the empty-string fallback explicitly.
- Changelog: added an Unreleased entry describing the empty/malformed
  fallback alignment.

### Clamp WebSub lease bounds to 60 seconds .. 90 days

- ``_confirmed_lease_bounds()`` in ``src/indieweb/websub.py`` validated each
  configured value individually but did not range-check the configured pair,
  so ``INDIEWEB_WEBSUB_MIN_LEASE_SECONDS=1`` and
  ``INDIEWEB_WEBSUB_MAX_LEASE_SECONDS=10**12`` were both accepted. New
  module-level constants ``WEBSUB_LEASE_BOUNDS_FLOOR_SECONDS`` (60) and
  ``WEBSUB_LEASE_BOUNDS_CEILING_SECONDS`` (90 days) bound the documented
  sane range. A new ``_clamp_to_lease_range`` helper pulls out-of-range
  values to the nearest in-range bound and logs a warning naming the
  setting and the original value. The existing inverted-pair fallback to
  defaults is preserved.
- Added integration tests in ``tests/test_websub_subscriber.py``
  (``test_confirmed_lease_bounds_clamps_min_below_floor``,
  ``test_confirmed_lease_bounds_clamps_max_above_ceiling``) that drive the
  callback verification path with out-of-range settings and assert the
  ``confirmed_lease_seconds`` is clamped to the floor / ceiling rather than
  to the unsafe configured value. The pre-existing
  ``test_callback_verification_clamps_confirmed_lease`` continues to cover
  the in-range default behavior.
- Validation: ``uv run pytest`` (full suite); ``uv run mypy``; ``uv run ruff
  check .``.
- Documentation: extended the lease-bounds paragraph in
  ``docs/configuration.rst`` to describe the floor/ceiling clamp and the
  inverted-pair fallback.
- Changelog: added an Unreleased entry describing the new clamp range and
  the warning behavior.

### Restore CI by pinning ``astral-sh/setup-uv`` to an existing tag

- ``.github/workflows/ci.yml`` previously pinned ``astral-sh/setup-uv@v8`` on
  both the ``tox`` matrix and the ``quality`` jobs. The upstream repository has
  no floating ``v8`` ref, only concrete ``v8.0.0`` / ``v8.1.0`` tags, so every
  CI job failed during GitHub Actions setup with ``Unable to resolve action
  'astral-sh/setup-uv@v8', unable to find version 'v8'`` before any project
  command could run.
- Both ``setup-uv`` references now pin to the concrete ``v8.1.0`` semver tag
  (latest available). No other workflow pins were touched.
- Validation: the change is workflow-only and exercised on the next CI run;
  YAML parses cleanly and there is no local equivalent to reproduce GitHub
  Actions resolver behavior.
- Documentation: no user-facing docs update needed for a workflow-only CI pin.
- Changelog: not updated; no package behavior changed.

### Hash IndieAuth authorization codes at rest and mask them in admin

- ``Auth.key`` is now stored as the same HMAC-SHA256 digest format used for
  ``Token.key`` (``hmac-sha256$<hex>``), keyed on ``settings.SECRET_KEY``. The
  raw authorization code is generated at issuance and surfaced once via
  ``Auth.raw_key`` (similar to ``Token.raw_key``); ``Auth.save()`` rehashes any
  caller-provided plaintext value before persisting. ``Auth.get_for_raw_key``
  performs the lookup-by-digest with a constant-time check against the stored
  hash and rejects submissions that already look like the at-rest digest, so a
  leaked DB row cannot be replayed into a token exchange.
- View paths that previously called ``Auth.objects.get(key=...)`` now route
  through ``Auth.get_for_raw_key`` (``ConsentView._verify_auth_code``,
  ``TokenView._get_auth_for_exchange``); the duplicate-row defensive delete also
  handles both the hashed and raw forms during the upgrade window.
- ``AuthAdmin`` exposes a non-secret ``masked_key`` accessor instead of the
  raw ``key`` field, mirroring the ``TokenAdmin`` posture, and replaces ``key``
  in the readonly fieldset.
- Migration ``0023_hash_auth_keys`` widens ``Auth.key`` to 80 chars and
  rehashes any plaintext rows in place, so deployments with in-flight auth
  codes upgrade without a manual data fix.
- Validation: ``uv run pytest`` (1281 passed, including new
  ``test_models.py`` coverage for hash/lookup/masking and a ``test_admin.py``
  end-to-end check that the change view does not render the raw key); ``uv run
  mypy`` (no issues); ``uv run ruff check .`` (all checks passed).
- Documentation: changelog entry covers the new at-rest hashing posture and
  notes that hosts running raw queries against ``Auth.key`` must switch to
  ``Auth.hash_key(raw)`` for lookups.

### Cap response size on the Webmention sender's outbound POST helper

- ``request_with_webmention_redirects`` now accepts a ``max_bytes`` keyword and
  forwards it to ``request_with_safe_redirects``, routing the request through
  the existing streaming/decoded-byte-budget path so a hostile Webmention
  endpoint cannot return an unbounded body.
- ``WebmentionSender.send_webmention()`` reads
  ``INDIEWEB_WEBMENTION_RESPONSE_MAX_BYTES`` (new setting; default 1 MB,
  ``None`` disables, malformed values fall back to the default) and threads
  it through to the helper. ``HTTPResponseTooLarge`` is caught and reported as
  a delivery failure (``success=False``, ``status_code=None``,
  ``error="response too large: ..."``), keeping the existing failure shape
  intact for downstream callers.
- Validation: ``uv run pytest`` (1281 passed, including new tests in
  ``tests/test_http_client.py`` that ``request_with_webmention_redirects``
  enforces the cap on real ``httpx.Client`` transports, and tests in
  ``tests/test_webmention_sender.py`` that the sender surfaces oversized
  responses as failures and forwards the configured cap to the helper);
  ``uv run mypy`` (no issues); ``uv run ruff check .`` (all checks passed).
- Documentation: changelog entry documents the new
  ``INDIEWEB_WEBMENTION_RESPONSE_MAX_BYTES`` setting and the failure-shape
  behavior for oversized endpoint replies.

### Pin SSRF-safe outbound HTTP connections to checked addresses

- Bound the SSRF safety decision to the actual socket connection: outbound
  helpers in ``http_client.py`` now resolve the URL host once with the
  configured resolver, validate every returned IP, and rewrite the request
  URL host to the chosen IP literal before handing it to ``httpx``. The
  original hostname is preserved as the ``Host`` header for HTTP correctness
  and forwarded as ``extensions["sni_hostname"]`` for HTTPS so TLS SNI and
  certificate verification still target the original hostname. This closes
  the DNS rebinding / TOCTOU bypass that allowed a host to resolve to a
  public address during validation and to a private address during the
  ``httpx`` connect.
- New helper: ``resolve_safe_http_url(url, *, resolver) -> (host, port, ip)``.
  ``request_with_safe_redirects`` and ``stream_with_safe_redirects`` gained a
  ``pin_to_resolved_ip`` kwarg (default ``True``) that enables the rewrite;
  callers that need the legacy hostname-on-the-wire behavior (for example
  test setups that assert on URL host) can pass ``pin_to_resolved_ip=False``.
  Pinning is reapplied on every redirect hop, and pin failures on redirect
  iterations are surfaced as ``WebmentionRedirectError`` for parity with the
  pre-flight ``validate_safe_http_url`` redirect-target check.
- The existing ``unittest.mock`` short-circuit in ``stream_with_safe_redirects``
  now also covers ``request_with_safe_redirects`` to keep the
  ``unittest.mock.Mock`` based sender/WebSub unit tests passing without
  rewriting URLs through them. The Priority 4 backlog item that tracks
  replacing those guards with an explicit kwarg was extended to cover both
  helpers.
- Added regression coverage in ``tests/test_http_client.py`` for: public
  resolver returning the safe IP; IP-literal URLs short-circuiting the
  rewrite; private IP literals being rejected; DNS-to-private addresses
  being rejected; redirect-to-private addresses being rejected on every
  hop; HTTPS pinning forwarding ``sni_hostname``; HTTP requests skipping
  the SNI override; the ``pin_to_resolved_ip=False`` opt-out preserving the
  legacy URL; and a DNS-rebinding scenario where the resolver returns a
  public address on the first call and a private address on a later call —
  the redirect hop's pinning step rejects the private rebind before the
  second connection is attempted.
- Validation: ``uv run pytest`` (1270 passed, including added regression
  tests for the strict authorizer return-type check, non-default-port Host
  preservation, and tightened DNS-rebinding assertions); ``uv run mypy`` (no
  issues found); ``uv run ruff check .`` (all checks passed); ``uv run prek
  run --all-files`` (all hooks passed).
- Documentation: noted the SSRF connection pinning + Host/SNI guarantees in
  ``docs/webmention.rst`` and ``docs/websub.rst``. The ``pin_to_resolved_ip``
  kwarg is described in the changelog and in ``http_client.py`` docstrings;
  it is a code-level kwarg rather than a deployment setting, so
  ``docs/configuration.rst`` was intentionally not changed for it.
- Changelog: added an Unreleased entry describing connection pinning,
  ``Host``/SNI preservation, and the ``pin_to_resolved_ip`` opt-out.

### Tighten token introspection with a same-`client_id` rule and configurable authorizer

- ``TokenIntrospectionView.post`` now applies an introspection authorization
  policy after the existing caller-bearer authentication and same-owner check.
  The default policy enforces RFC 7662 §2.1 narrowly: caller and target tokens
  must share a ``_normalize_client_id_for_policy`` value (scheme/host case and
  IDNA host normalization), so a same-owner caller can no longer introspect a
  different client's token at the same Django user as a validity oracle.
- Added ``INDIEWEB_TOKEN_INTROSPECTION_AUTHORIZER``: a dotted path to a
  callable ``(caller_token, target_token) -> bool``. When set, the hook
  replaces the same-``client_id`` default and runs after target validity
  checks. Import failures, callable exceptions, non-callable values, and
  non-bool return values fail closed (``{"active": false}``), so a
  misconfiguration cannot silently broaden access.
- Refactored the existing
  ``test_token_introspection_allows_same_owner_target_token`` test to cover
  the new same-client positive path; added regression tests for the
  case-/IDNA-normalized same-client match, the cross-client deny path, the
  hook-allow broadening path, the hook-deny tightening path, the
  truthy-non-bool fail-closed path, the falsy-non-bool fail-closed path,
  and the import-failure / raising-callable fail-closed paths.
- Validation: ``uv run pytest`` (1270 passed); ``uv run mypy`` (no issues
  found); ``uv run ruff check .`` (all checks passed); ``uv run prek run
  --all-files`` (all hooks passed).
- Documentation: added the ``INDIEWEB_TOKEN_INTROSPECTION_AUTHORIZER`` entry
  to ``docs/configuration.rst``; tightened the introspection narrative in
  ``docs/indieauth.rst`` to describe the same-``client_id`` default and the
  hook escape hatch.
- Changelog: added an Unreleased entry describing the same-``client_id``
  default and the new authorizer hook.

### Cap Webmention parser fallback traversals and track WebSub multi-digest replay history

- Slice 1: converted the four fallback microformats walks in
  ``WebmentionProcessor`` (``_search_for_any_h_entry``,
  ``_search_items_for_h_card``, ``_search_items_for_h_card_id``, and
  ``_collect_page_level_h_cards``) from recursion into iterative depth-first
  walks that share the existing
  ``INDIEWEB_WEBMENTION_NESTED_RESPONSE_MAX_DEPTH`` and
  ``INDIEWEB_WEBMENTION_SEARCH_MAX_ITEMS`` budgets with the primary scans, so
  a maliciously deep ``children`` chain or oversized microformats tree no
  longer reaches Python's recursion limit or starves the request worker. The
  walks return whatever they have found within the budget instead of raising,
  preserving authorship/source-selection behavior on normal pages.
- Slice 2: added a bounded per-subscription history of recently accepted
  WebSub delivery digests on ``WebSubSubscription`` (JSON field
  ``recent_accepted_delivery_digests``) and updated ``delivery_is_replay()`` to
  reject a captured payload that matches any retained digest within the
  configured replay window. This closes the A/B/A replay gap that the
  single-row ``last_accepted_delivery_digest`` field could not detect.
  ``record_websub_delivery()`` appends to the history, prunes entries older
  than ``INDIEWEB_WEBSUB_DELIVERY_REPLAY_WINDOW_SECONDS``, and caps the list at
  the new ``INDIEWEB_WEBSUB_DELIVERY_REPLAY_HISTORY_MAX`` setting (default 64).
  An empty environment variable falls back to the default cap rather than
  silently disabling pruning, mirroring the recent
  ``_hub_response_max_bytes()`` fix.
- Storage decision (slice 2): the history is stored as a JSON list of
  ``{"digest", "accepted_at"}`` entries on ``WebSubSubscription`` rather than
  as a separate ``WebSubAcceptedDeliveryDigest`` related model. Rationale:
  the existing model already denormalizes per-subscription delivery
  diagnostics (``last_*_delivery_*`` fields), pruning is straightforward in
  Python on every record, and a JSON column requires only a single
  forward-only ``AddField`` migration with an empty default rather than a
  second migration plus FK index management. The single-row
  ``last_accepted_delivery_at`` / ``last_accepted_delivery_digest`` fields
  stay for backwards-compatible diagnostics.
- Backlog: removed the two completed Priority 2 security residuals from
  ``BACKLOG.md`` and added a Priority 4 housekeeping follow-up to treat empty
  ``INDIEWEB_WEBSUB_DELIVERY_MAX_BYTES`` as the default rather than disabled,
  the same pattern as the recently-fixed ``_hub_response_max_bytes()`` /
  ``_delivery_replay_history_max()`` helpers. Migration ``0022`` adds the
  replay-history JSON field with an empty default.
- Documentation: updated ``docs/configuration.rst`` to describe the new
  ``INDIEWEB_WEBSUB_DELIVERY_REPLAY_HISTORY_MAX`` setting and to broaden the
  ``INDIEWEB_WEBMENTION_NESTED_RESPONSE_MAX_DEPTH`` /
  ``INDIEWEB_WEBMENTION_SEARCH_MAX_ITEMS`` entries to cover the fallback
  walks; updated ``docs/websub.rst`` to describe the replay history cache and
  A/B/A protection.
- Changelog: added two distinct Unreleased entries — one for the Webmention
  fallback traversal caps, one for the WebSub multi-digest replay history.
- Validation: ``uv run pytest tests/test_webmention_processor.py
  tests/test_websub_subscriber.py tests/test_websub.py -q --no-cov`` passed;
  ``uv run pytest`` passed with the configured coverage gate; ``uv run
  mypy``, ``uv run ruff check .``, ``uv run ruff format . --check``, ``just
  docs``, ``uv run python manage.py makemigrations --check --dry-run``, and
  ``uv run prek run --all-files`` all passed.

### Harden Micropub action input validation and bound WebSub hub responses

- Applied URL-property validation on Micropub ``action=update`` ``replace`` /
  ``add`` operations. The same set of URL-typed properties already gated on
  create (``photo``, ``audio``, ``video``, ``in-reply-to``, ``like-of``,
  ``repost-of``, ``bookmark-of``, ``syndication``) now rejects non-HTTP(S)
  values during update before ``MicropubContentHandler.update_entry()`` is
  called. ``delete`` operations intentionally skip the check.
- Made the Micropub server-managed property deny-list extendable through
  ``INDIEWEB_MICROPUB_SERVER_MANAGED_PROPERTIES``. Configured names extend
  rather than replace the spec-mandated ``uid``/``author`` defaults and apply
  consistently to create and update operations across both form-encoded and
  JSON paths so hosts can reject client-supplied values for internal property
  names such as ``_owner``.
- Added a ``max_bytes`` keyword to ``request_with_safe_redirects`` that
  delegates to ``stream_with_safe_redirects`` so the non-streaming helper now
  enforces decompression-bomb protection on the same code path. WebSub
  subscribe and publish requests now pass a configurable
  ``INDIEWEB_WEBSUB_HUB_RESPONSE_MAX_BYTES`` cap (default 256 KiB) and surface
  oversized hub responses as request failures rather than buffering the
  payload: ``request_websub_subscription()`` records the failure on the
  subscription's ``last_request_error`` diagnostics, while ``notify_hubs()``
  returns it on the ``WebSubNotificationResult.error`` field for the hub.
- Backlog: added Priority 3 follow-ups for token-introspection same-`client_id`
  authorization, hashing authorization codes at rest with admin masking, and a
  Webmention sender response cap; added Priority 4 follow-ups for replacing
  the ``stream_with_safe_redirects`` ``unittest.mock`` guard with an explicit
  kwarg, ``xframe_options_deny`` parity for the token management view,
  optional ``INDIEWEB_WEBSUB_DELIVERY_ENQUEUE`` and lease-bound clamping for
  WebSub, h-card render-time URL hardening, and serializing concurrent
  Webmention receives. No migrations were needed.
- Documentation: updated ``docs/configuration.rst`` with the new
  ``INDIEWEB_WEBSUB_HUB_RESPONSE_MAX_BYTES`` and
  ``INDIEWEB_MICROPUB_SERVER_MANAGED_PROPERTIES`` settings; updated
  ``docs/micropub.rst`` to document update-time URL validation and the
  configurable server-managed property policy; updated ``docs/websub.rst`` to
  describe the hub response cap and oversized-response handling.
- Changelog: added an Unreleased entry summarizing the Micropub update URL
  validation, the configurable server-managed property policy, the
  ``request_with_safe_redirects`` ``max_bytes`` keyword, and the WebSub hub
  response cap.
- Validation: ``uv run pytest tests/test_micropub_actions.py
  tests/test_micropub_create.py tests/test_websub.py tests/test_http_client.py
  -q --no-cov`` passed (197 passed); ``uv run pytest`` passed (1235 passed,
  coverage 90.22% above the 88% gate); ``uv run mypy`` passed; ``uv run ruff
  check .`` passed; ``uv run ruff format . --check`` passed; ``just docs``
  built clean; ``uv run python manage.py makemigrations --check --dry-run``
  reported no schema changes.
- Post-review follow-up: an empty
  ``INDIEWEB_WEBSUB_HUB_RESPONSE_MAX_BYTES`` value was previously translated
  to ``None`` by the shared ``_positive_int`` parser, which would have
  silently disabled the new cap. The helper now treats empty/whitespace
  configuration as malformed, logs a warning, and falls back to the 256 KiB
  default; ``None`` remains the explicit "disable" sentinel. Added
  ``test_notify_hubs_treats_empty_string_max_bytes_as_default`` and
  ``test_notify_hubs_disables_cap_when_setting_is_none`` regression tests, and
  tightened the WebSub configuration docs to distinguish persistent
  subscription ``last_request_error`` diagnostics from publish
  ``WebSubNotificationResult.error``. Validation reran:
  ``uv run pytest tests/test_micropub_actions.py
  tests/test_micropub_create.py tests/test_websub.py tests/test_http_client.py
  -q --no-cov`` (199 passed), ``uv run pytest`` (1237 passed, coverage 90.25%),
  ``uv run mypy``, ``uv run ruff check .``, ``uv run ruff format . --check``,
  ``just docs``, and ``uv run prek run --all-files`` all passed.

### Harden WebSub subscriber delivery security

- Encrypted ``WebSubSubscription.secret`` and ``pending_secret`` at rest with
  key material derived from Django's ``SECRET_KEY`` via the new
  ``cryptography`` runtime dependency and added a migration for existing
  plaintext rows. New ``hub.secret`` values must be non-empty, at least 20
  bytes, and at most 200 bytes.
- Added optional signed-delivery enforcement, disabled legacy ``sha1``
  signatures by default, preferred the strongest supplied signature algorithm,
  rejected duplicate accepted delivery bodies within the configurable replay
  window, and clamped confirmed WebSub leases to configurable minimum/maximum
  bounds.
- Masked callback tokens and WebSub secrets in Django admin and disabled
  admin deletion for ``WebSubDeliveryAttempt`` audit rows.
- Backlog: removed the completed Priority 3 API hardening item from
  ``BACKLOG.md``. Migration ``0021_encrypt_websub_secrets`` adds encrypted
  secret storage width and accepted-delivery replay metadata.
- Documentation: updated ``docs/api.rst``, ``docs/configuration.rst``, and
  ``docs/websub.rst`` for WebSub secret requirements, encryption,
  signature/replay/lease settings, and admin audit behavior.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased note for the
  WebSub hardening behavior.
- Validation: ``uv run pytest tests/test_websub_subscriber.py tests/test_admin.py
  tests/test_project_metadata.py -q --no-cov`` passed (71 passed);
  ``uv run pytest`` passed (1180 passed, coverage gate reached at 90.28%);
  ``uv run mypy`` passed; ``uv run ruff check .`` passed;
  ``uv run ruff format . --check`` passed; ``just docs`` passed;
  ``uv run python manage.py makemigrations --check --dry-run`` passed;
  ``uv lock --check`` passed; ``uv run prek run --all-files`` passed; and
  ``git diff --check`` passed.
- Post-review follow-up: changed the secret upper bound from 200 characters to
  200 UTF-8 bytes, rejected the encrypted-storage prefix as raw input, recorded
  local decryption failures distinctly from invalid hub signatures, and added
  a reverse-migration warning when encrypted values cannot be decrypted. The
  validation commands above were rerun after this follow-up.

### Tighten test/dev settings and dependency pinning

- Changed ``tests.settings`` to load ``SECRET_KEY`` from
  ``DJANGO_INDIEWEB_TEST_SECRET_KEY`` with the explicit
  ``insecure-test-key-do-not-use`` sentinel default, and made test ``DEBUG``
  env-overridable through ``DJANGO_INDIEWEB_TEST_DEBUG`` while preserving the
  existing default.
- Added runtime dependency lower bounds for ``httpx``, ``beautifulsoup4``, and
  ``mf2py`` while keeping the existing Django support range and tracked
  ``uv.lock`` release lockfile.
- Added ``py313-django52-migrations`` to tox so the suite can run once with
  Django migrations enabled despite the default pytest ``--no-migrations``
  setting. Added a ``just sbom`` recipe that exports a CycloneDX SBOM from the
  locked runtime dependency graph into ``dist/`` for releases.
- Backlog: removed the completed Priority 4 housekeeping item from
  ``BACKLOG.md``. No migrations were needed.
- Documentation: updated ``README.rst``, ``CONTRIBUTING.rst``, and
  ``docs/development.rst`` for the migration-enabled tox environment and
  release SBOM workflow.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased note for the
  test settings, dependency floor, tox, and SBOM workflow changes.
- Validation: ``uv lock`` passed; ``uv lock --check`` passed; ``uv run pytest
  tests/test_project_metadata.py -q --no-cov`` passed (5 passed); targeted
  ``uv run ruff check`` and ``uv run ruff format --check`` passed; ``just
  sbom`` passed; ``tox -e py313-django52-migrations`` passed (1168 passed with
  migrations enabled); ``uv run pytest`` passed (1168 passed, coverage gate
  reached at 90.29%); ``uv run mypy`` passed; ``uv run ruff check .`` passed;
  ``uv run ruff format . --check`` passed; ``uv run sphinx-build -W -b html
  docs docs/_build/html`` passed; ``uv run python manage.py makemigrations
  --check --dry-run`` passed; ``uv run prek run --all-files`` passed; and
  ``git diff --check`` passed. Post-review checks also passed after
  strengthening the project-metadata tests and adding the tox override comment:
  ``uv run pytest tests/test_project_metadata.py -q --no-cov``, targeted
  ``uv run ruff check``, targeted ``uv run ruff format --check``, and ``tox c
  -e py313-django52-migrations``.

### Harden rate-limit keys and document Micropub adapter ownership

- Changed endpoint rate-limit cache keys to HMAC-digest client identities with
  Django's ``SECRET_KEY`` instead of storing bare SHA-256 digests of
  ``REMOTE_ADDR`` values. Cache-key versioning moved to ``v2`` so existing
  deployments naturally start fresh windows after upgrade.
- Kept the optional built-in limiter disabled by default, but made exceeded
  limits fall back to the configured ``window`` for ``Retry-After`` when the
  cache reset marker has been evicted.
- Clarified that ``MicropubContentHandler`` implementations must enforce
  host-owned user/content/media ownership before source, update, delete,
  undelete, list, and media operations. Abstract operation bodies now raise
  ``NotImplementedError`` and the bundled in-memory handler is marked as an
  unsafe development/testing example that performs no ownership checks.
- Backlog: removed the completed Priority 3 Micropub adapter ownership and
  rate-limit hardening items from ``BACKLOG.md``. No migrations were needed.
- Documentation: updated ``README.rst``, ``docs/index.rst``,
  ``docs/configuration.rst``, ``docs/api.rst``, and ``docs/micropub.rst`` for
  adapter responsibilities, production rate-limit starting points,
  proxy-aware ``REMOTE_ADDR`` guidance, HMAC cache keying, best-effort cache
  primitive semantics, and ``Retry-After`` fallback behavior.
- Changelog: updated ``docs/changelog.rst`` with Unreleased notes for the
  rate-limit hardening and Micropub adapter ownership clarification.
- Review follow-up: aligned README, docs index, and handler docstring wording
  to explicitly include content/media listing in the host-owned ownership
  boundary; tightened the ``Retry-After`` fallback regression test to call the
  fallback helper with a known-missing reset key instead of patching the shared
  cache ``get`` method or relying on request-path cache eviction.
- Validation: ``uv run pytest tests/test_rate_limiting.py -q --no-cov`` passed
  (14 passed); targeted ``uv run ruff check`` passed; targeted ``uv run ruff
  format --check`` passed; ``uv run pytest`` passed (1163 passed, coverage
  gate reached at 90.29%); ``uv run mypy`` passed; ``uv run ruff check .``
  passed; ``uv run ruff format . --check`` passed; ``just docs`` passed; and
  ``uv run prek run --all-files`` passed; ``git diff --check`` passed.
  Post-review targeted checks also passed: ``uv run pytest
  tests/test_rate_limiting.py -q --no-cov``, targeted ``uv run ruff check``,
  targeted ``uv run ruff format --check``, and ``just docs``.

### Store bearer tokens hashed at rest and privatize Webmention status URLs

- Changed ``Token.key`` to store ``hmac-sha256$`` HMAC digests instead of raw
  bearer values. The token endpoint now returns the raw token only at issuance
  or reissue, authentication and introspection look up the derived digest and
  compare with ``hmac.compare_digest``, and migration ``0020`` hashes existing
  plaintext token rows in place.
- Masked token secrets in Django admin through ``TokenAdmin.masked_key`` and
  removed transient ``Auth.state`` values from ``AuthAdmin.search_fields``.
  The browser token-management UI continues to show only token metadata.
- Added opaque ``Webmention.status_token`` values via migration ``0020`` and
  changed Webmention receive ``Location`` headers plus the named status route
  to use ``/indieweb/webmention/<status-token>/`` instead of sequential
  primary-key URLs.
- Removed Vouch URLs and Vouch verification timestamps from public Webmention
  status JSON while preserving source, target, status, and ``verified_at``.
- Backlog: removed the completed Priority 3 token-at-rest and Webmention
  status privacy items from ``BACKLOG.md``.
- Documentation: updated ``docs/api.rst``, ``docs/indieauth.rst``,
  ``docs/webmention.rst``, ``docs/configuration.rst``, and ``docs/tutorial.rst``
  for hashed token storage, the ``SECRET_KEY`` token-hash dependency, opaque
  status URLs, and Vouch metadata no longer being exposed by status responses.
- Changelog: updated ``docs/changelog.rst`` with Unreleased security notes for
  hashed bearer-token storage and non-enumerable Webmention status URLs.
- Validation: ``uv run pytest tests/test_token_endpoint.py
  tests/test_token_management.py tests/test_admin.py
  tests/test_webmention_endpoint.py tests/test_rate_limiting.py -q --no-cov``
  passed (169 passed); ``uv run pytest`` passed (1161 passed, coverage gate
  reached at 90.12%); ``uv run mypy`` passed; ``uv run ruff check .`` passed;
  ``uv run ruff format . --check`` passed; ``just docs`` passed; ``uv run
  python manage.py makemigrations --check --dry-run`` passed; ``uv run prek
  run --all-files`` passed on rerun after hooks normalized files; and ``git
  diff --check`` passed.

### Strengthen Micropub media upload validation and serving guidance

- Sniffed Micropub media uploads with ``filetype`` before storage, compared
  sniffed type, submitted part content type, and filename suffix, and rejected
  unknown or mismatched uploads with the existing ``invalid_request`` media
  responses before any storage write.
- Changed stored media names to keep unguessable ``indieweb/media/`` keys
  while deriving the filename suffix from the validated media type rather than
  the client filename. Multipart create uploads still preserve URL-valued
  ``photo`` properties and clean up already-saved files when a later save
  fails.
- Added ``INDIEWEB_MEDIA_MAX_UPLOAD_COUNT`` and
  ``INDIEWEB_MEDIA_MAX_UPLOAD_TOTAL_BYTES`` so direct media uploads and
  multipart ``photo`` create uploads enforce request-level count and aggregate
  byte limits. Unknown-size uploads are rejected.
- Backlog: removed the completed Priority 3 Micropub media upload validation
  and serving guidance item from ``BACKLOG.md``. No migrations were needed.
- Documentation: updated ``docs/configuration.rst`` and ``docs/micropub.rst``
  for content sniffing, suffix derivation, count/aggregate limits, disabled
  allowlist semantics, and defensive serving guidance.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased Micropub input
  hardening security note.
- Review follow-up: documented the ``filetype`` sniff byte window and slug
  sanitization boundary in code comments.
- Validation: ``uv sync`` passed; ``uv run pytest
  tests/test_micropub_media.py tests/test_micropub_create.py
  tests/test_micropub_actions.py -q --no-cov`` passed (199 passed); ``uv run
  pytest`` passed (1157 passed, coverage gate reached at 90.14%); ``uv run
  mypy`` passed; ``uv run ruff check .`` passed; ``uv run ruff format .
  --check`` passed; ``uv run prek run --all-files`` passed; and ``just docs``
  passed.

### Strengthen Micropub property validation

- Validated URL-valued Micropub create properties before handler dispatch for
  JSON and form requests: ``photo``, ``audio``, ``video``,
  ``in-reply-to``, ``like-of``, ``repost-of``, ``bookmark-of``, and
  ``syndication`` now require absolute HTTP(S) URLs while generated local
  media URLs remain accepted.
- Sanitized ``mp-slug`` values before forwarding them to handlers by stripping
  path separators, control characters, and leading dots, omitting the property
  when sanitization leaves no value.
- Required update/delete/undelete action URLs to be relative/local or
  same-host absolute URLs before handler dispatch, while keeping relative
  in-memory handler URLs valid. JSON Micropub bodies with
  ``application/json`` parameters such as ``charset=utf-8`` are now parsed as
  JSON.
- Backlog: removed the completed Priority 3 Micropub property validation item
  from ``BACKLOG.md``. No migrations were needed.
- Documentation: updated ``docs/micropub.rst`` for create URL validation,
  ``mp-slug`` sanitization, same-host action URLs, and JSON content-type
  parameter handling. No separate configuration setting was added for this
  item.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased Micropub input
  hardening security note.
- Review follow-up: preserved empty Microformats2 arrays for URL-valued create
  properties instead of rejecting them, and normalized explicit default ports
  when comparing same-host action URLs.
- Validation: ``uv sync`` passed; ``uv run pytest
  tests/test_micropub_media.py tests/test_micropub_create.py
  tests/test_micropub_actions.py -q --no-cov`` passed (199 passed); ``uv run
  pytest`` passed (1157 passed, coverage gate reached at 90.14%); ``uv run
  mypy`` passed; ``uv run ruff check .`` passed; ``uv run ruff format .
  --check`` passed; ``uv run prek run --all-files`` passed; and ``just docs``
  passed.

### Refuse wildcard CORS credentials and harden CORS caching

- Changed built-in CORS so ``INDIEWEB_CORS_ALLOWED_ORIGINS = "*"`` combined
  with ``INDIEWEB_CORS_ALLOW_CREDENTIALS = True`` logs a warning, keeps
  ``Access-Control-Allow-Origin: *``, and never emits
  ``Access-Control-Allow-Credentials: true``.
- Added ``Vary: Origin`` for origin-dependent explicit-allowlist decisions,
  including disallowed-origin actual responses and rejected preflights, while
  preserving true wildcard responses without ``Vary``.
- Preserved downstream ``Access-Control-Allow-Origin`` headers instead of
  overwriting them, and avoided adding incoherent credential headers when a
  downstream CORS decision already exists.
- Backlog: removed the completed Priority 2 CORS wildcard-credentials item
  from ``BACKLOG.md``. No migrations were needed.
- Documentation: updated ``docs/configuration.rst`` and ``docs/api.rst`` for
  unsupported wildcard credentials, rejection ``Vary`` behavior, and
  downstream-header preservation.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased CORS hardening
  note.
- Validation: ``uv run pytest tests/test_cors.py -q --no-cov`` passed (32
  passed); targeted ``uv run ruff check`` passed; and final full-gate results
  are recorded below in this session's IndieAuth hardening entry.

### Add IndieAuth client identity, me-binding, and PKCE hardening options

- Normalized ``client_id`` policy inputs before
  ``INDIEWEB_CLIENT_ID_VALIDATOR`` and resource-server policy checks by
  lowercasing scheme/host and converting Unicode hostnames to IDNA ASCII form
  while preserving stored submitted values, path, query, and port semantics.
- Added ``INDIEWEB_ALLOWED_CLIENT_IDS`` as an exact normalized client allowlist
  for production deployments. Misconfigured allowlist entries fail closed.
- Added opt-in PKCE policy settings:
  ``INDIEWEB_REQUIRE_PKCE`` rejects omitted PKCE before issuing authorization
  codes, and ``INDIEWEB_REQUIRE_PKCE_S256`` rejects omitted or ``plain`` PKCE
  and updates metadata to advertise only ``S256``.
- Added consent-screen local identity context from
  ``user.indieweb_profile.url`` and a mismatch warning. Added
  ``INDIEWEB_BIND_ME_TO_USER`` to fail closed when submitted ``me`` does not
  match the configured profile URL or when strict binding is enabled without a
  profile URL.
- Backlog: removed the completed Priority 3 IndieAuth client identity /
  ``me`` / PKCE hardening item from ``BACKLOG.md``. No migrations were needed.
- Documentation: updated ``docs/configuration.rst``, ``docs/api.rst``, and
  ``docs/indieauth.rst`` for normalized client policy inputs, the new
  allowlist, PKCE policy settings, metadata behavior, consent context, and
  strict ``me`` binding.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased IndieAuth
  hardening note.
- Validation: ``uv run pytest tests/test_auth_endpoint.py -q --no-cov``
  passed (91 passed); ``uv run pytest tests/test_consent_screen.py -q
  --no-cov`` passed (25 passed); ``uv run pytest
  tests/test_token_endpoint.py -q --no-cov`` passed (96 passed); ``uv run
  pytest tests/test_micropub_endpoint.py -q --no-cov`` passed (95 passed);
  targeted ``uv run ruff check`` passed; ``uv run pytest`` passed (1116
  passed, coverage gate reached at 90.34%); ``uv run mypy`` passed; ``uv run
  ruff check .`` passed; ``uv run ruff format . --check`` passed; ``uv run
  prek run --all-files`` passed; ``uv run sphinx-build -W -b html docs
  docs/_build/html`` passed; and ``git diff --check`` passed.

### Authenticate token introspection and gate server-managed Micropub properties

- Hardened ``POST /indieweb/token/introspect/`` so callers must authenticate
  with a strict ``Authorization: Bearer <caller-token>`` header before active
  token metadata can be returned. Caller tokens must be active, unexpired,
  owned by an active Django user, and accepted by
  ``INDIEWEB_CLIENT_ID_VALIDATOR``.
- Preserved bearer-header self-introspection when no form ``token`` field is
  submitted. A valid caller token can introspect itself or another active
  token owned by the same Django user; cross-owner, unknown, deleted, expired,
  inactive-owner, disallowed-client, and duplicate target-token lookups return
  the stable inactive JSON response to authenticated callers.
- Added Micropub server-managed property gating for ``uid`` and ``author``.
  JSON, simple JSON, and form-encoded creates now reject those properties with
  ``400 invalid_request`` before ``create_entry()`` is called. ``action=update``
  rejects ``replace``, ``add``, delete-list, and delete-map operations naming
  those properties before ``update_entry()`` is called.
- Preserved ordinary Micropub properties and command/extension properties such
  as ``mp-slug``, ``mp-channel``, ``mp-photo-alt``, ``mp-syndicate-to``, and
  ``post-status`` as handler-owned values.
- Backlog: removed the completed Priority 2 token introspection
  authentication item and the completed Priority 2 Micropub server-managed
  property gating item from ``BACKLOG.md``. No migrations were needed.
- Documentation: updated ``docs/api.rst`` and ``docs/indieauth.rst`` for
  authenticated token introspection, self-introspection, same-owner target
  authorization, inactive no-leak semantics, and 401 response headers. Updated
  ``docs/api.rst`` and ``docs/micropub.rst`` for create/update rejection of
  ``uid`` and ``author`` while preserving command properties. No
  ``docs/configuration.rst`` update was needed because no new operator setting
  was added. Searched ``README.rst`` and docs for stale introspection and
  Micropub property wording.
- Changelog: updated ``docs/changelog.rst`` with Unreleased security notes for
  authenticated introspection and Micropub server-managed property rejection.
- Validation: ``uv run pytest tests/test_token_endpoint.py -q --no-cov``
  passed (92 passed); ``uv run pytest tests/test_micropub_create.py -q
  --no-cov`` passed (39 passed); ``uv run pytest tests/test_micropub_actions.py
  -q --no-cov`` passed (40 passed); ``uv run pytest
  tests/test_micropub_endpoint.py -q --no-cov`` passed (94 passed);
  targeted ``uv run ruff check`` passed; ``uv run pytest
  tests/test_rate_limiting.py -q --no-cov`` passed (12 passed); ``uv run
  pytest`` passed (1094 passed, coverage gate reached at 90.49%); ``uv run
  mypy`` passed; ``uv run ruff check .`` passed; ``uv run ruff format .
  --check`` passed; ``uv run sphinx-build -W -b html docs docs/_build/html``
  passed; ``uv run prek run --all-files`` passed; and ``git diff --check``
  passed.

## 2026-05-06

### Harden Webmention source verification and Salmention resend policy

- Hardened receive-side Webmention source-link verification so links inside
  non-rendered ``<template>`` and ``<noscript>`` ancestors, links hidden inside
  HTML comments, and plain-text URL tokens in microformats content no longer
  verify a source link. Rendered ``href`` links and microformats URL
  properties keep the existing conservative canonical target matching.
- Added Salmention resend policy state to ``WebmentionOutboundTarget`` via
  migration ``0019``: ``last_attempted_at`` and ``consecutive_failures``.
  ``WebmentionSender.resend_salmentions()`` now applies a historical-only
  resend cooldown, successful-target cutoff, and consecutive-failure
  drop/delete policy while current targets remain eligible for delivery.
- Updated resend history maintenance so no-endpoint outcomes count as failures,
  failures increment the consecutive counter, successful deliveries reset it,
  and historical-only rows are deleted when they reach the configured failure
  threshold. Dry-run preview reports skips/drops without sending or mutating
  history.
- Updated ``send_webmentions --salmention-resend`` dry-run and send output to
  surface policy skips/drops and to keep skipped targets out of sent-result
  counts.
- Backlog: removed the completed Priority 1 Webmention source-link hardening
  item and Salmention resend-policy item from ``BACKLOG.md``.
- Documentation: updated ``docs/webmention.rst`` for rendered-link
  verification, text-token rejection, Salmention policy semantics, command
  output, and dry-run behavior. Updated ``docs/configuration.rst`` for
  ``INDIEWEB_SALMENTION_RESEND_COOLDOWN_SECONDS``,
  ``INDIEWEB_SALMENTION_SUCCESS_CUTOFF_SECONDS``, and
  ``INDIEWEB_SALMENTION_MAX_CONSECUTIVE_FAILURES``. Searched ``README.rst``;
  no update was needed because it only has generic Webmention references.
- Changelog: updated ``docs/changelog.rst`` with Unreleased notes for the
  source-link verification hardening, new migration, Salmention policy
  settings, no-endpoint failure accounting, and command/dry-run output.
- Review follow-up: normalized historical-only post-attempt failure drops so
  the sender marks them with the same ``skipped``/``failure_drop``/``dropped``
  result fields as pre-attempt policy drops, keeping command summaries and
  output consistent. Removed the unused ``attempted`` argument from
  ``_record_outbound_target`` and clarified that the plain-text URL-token
  helper must not be used as standalone source-link proof.
- Validation: ``uv run pytest tests/test_webmention_processor.py -q
  --no-cov`` passed (125 passed); ``uv run pytest
  tests/test_webmention_sender.py -q --no-cov`` passed (62 passed); ``uv run
  pytest tests/test_send_webmentions_command.py -q --no-cov`` passed (18
  passed); ``uv run pytest tests/test_webmention_models.py -q --no-cov``
  passed (28 passed); targeted ``uv run ruff check`` passed; ``uv run python
  manage.py makemigrations --check --dry-run --settings=tests.settings``
  passed with no changes detected; ``uv run python manage.py migrate
  --settings=tests.settings`` applied all migrations including ``0019``;
  ``uv run pytest`` passed (1078 passed, coverage gate reached at 90.40%);
  ``uv run mypy`` passed; ``uv run ruff check .`` passed; ``uv run ruff format
  . --check`` passed; ``uv run sphinx-build -W -b html docs docs/_build/html``
  passed; ``uv run prek run --all-files`` passed; and ``git diff --check``
  passed.

### Restore consent CSRF protection and require redirect_uri-bound token exchange

- Restored CSRF enforcement for IndieAuth browser consent ``action=approve``
  and ``action=deny`` POSTs while preserving the legacy authorization-code
  verification POST as a CSRF-exempt protocol request.
- Moved the consent authentication gate before approve/deny redirect handling
  so unauthenticated denial submissions no longer redirect to client-provided
  ``redirect_uri`` values.
- Added clickjacking protection to the consent screen with
  ``X-Frame-Options: DENY`` and ``Content-Security-Policy: frame-ancestors
  'none'``. Moved bundled consent and token-management inline styles into
  ``src/indieweb/static/css/indieweb.css``.
- Hardened token exchange so a code issued with ``redirect_uri`` must be
  redeemed with one. Submitted and stored values are compared after
  normalizing scheme/host case, IDNA host forms, default ports,
  percent-encoded triplet case, and root empty-path/``/`` equivalence while
  preserving non-default ports, non-root paths, and query semantics.
- Backlog: removed the completed Priority 1 IndieAuth consent CSRF/open
  redirect item and the completed Priority 1 token-exchange
  ``redirect_uri`` matching item from ``BACKLOG.md``. No migrations were
  needed.
- Documentation: updated ``docs/api.rst``, ``docs/indieauth.rst``, and
  ``docs/configuration.rst`` for consent CSRF enforcement, frame protections,
  static bundled styles, and token-exchange ``redirect_uri`` matching.
  ``SECURITY_ANALYSIS.md`` now marks only the fixed consent CSRF/open redirect
  and token-exchange ``redirect_uri`` findings resolved while leaving
  unrelated findings open.
- Changelog: updated ``docs/changelog.rst`` with Unreleased security notes for
  the consent and token-exchange hardening.
- Review follow-up: hardened ``_normalize_redirect_uri`` so pathological
  historical stored values that fail URL parsing, IDNA encoding, or port
  parsing do not raise during token exchange; such rows now fail cleanly as
  mismatches and are consumed. Clarified the generic CSRF configuration docs
  and removed an over-specific inline-style assertion from the consent tests.
- Validation: ``uv run pytest tests/test_auth_endpoint.py -q --no-cov``
  passed (81 passed); ``uv run pytest tests/test_consent_screen.py -q
  --no-cov`` passed (21 passed); ``uv run pytest
  tests/test_token_endpoint.py -q --no-cov`` passed (91 passed); ``uv run
  ruff check src/indieweb/views.py tests/test_auth_endpoint.py
  tests/test_consent_screen.py tests/test_token_endpoint.py`` passed; ``uv
  run pytest`` passed (1063 passed, coverage gate reached at 90.67%); ``uv run
  mypy`` passed; ``uv run ruff check .`` passed; ``uv run ruff format .
  --check`` passed; ``uv run prek run --all-files`` passed; ``uv run
  sphinx-build -W -b html docs docs/_build/html`` passed; and ``git diff
  --check`` passed.

### Tighten IndieAuth bearer parsing and rotate unique token keys on reissue

- Tightened shared bearer-token parsing so token-protected resource views and
  token introspection accept only exactly two-part
  ``Authorization: Bearer <token>`` headers with a case-insensitive bearer
  scheme. Malformed bearer headers now fail closed instead of using the last
  whitespace-delimited fragment.
- Removed the Micropub/resource-server POST-body ``Authorization`` fallback.
  Access tokens remain unsupported in query strings.
- Added ``Cache-Control: no-store`` and ``WWW-Authenticate: Bearer`` to 401
  authentication failures from token-protected resource views while preserving
  the existing ``authentication error`` body and status.
- Added model and migration-level uniqueness for ``Auth.key`` and
  ``Token.key``. Migration ``0018_alter_auth_key_alter_token_key`` rotates
  accidental duplicate historical keys before adding the unique constraints so
  pathological existing databases can apply the migration.
- Added defensive ``MultipleObjectsReturned`` handling for token
  authentication, token introspection, token exchange auth-code lookup, and
  legacy Auth verification so duplicate-key races or pre-constraint rows fail
  as authentication/token-exchange failures instead of 500s.
- Changed token reissue to reuse the existing ``Token`` row, refresh
  ``expires_at``, rotate ``Token.key``, return HTTP 200, and return the new
  bearer key. The old bearer key stops authenticating immediately.
- Review follow-up: changed the defensive duplicate auth-code exchange path to
  delete all rows matching the submitted ``code`` and ``client_id`` before
  returning ``invalid_grant``, preserving one-time-use behavior for
  pathological pre-constraint data.
- Backlog: removed the completed Priority 1 bearer-parser/401-hygiene item and
  the completed Priority 1 unique-key/token-rotation item from
  ``BACKLOG.md``.
- Documentation: updated ``docs/api.rst``, ``docs/indieauth.rst``, and
  ``docs/micropub.rst`` for strict bearer headers, removal of POST-body
  ``Authorization``, 401 response headers, and token reissue rotation.
  ``SECURITY_ANALYSIS.md`` now marks the fixed bearer parsing, POST fallback,
  key uniqueness, duplicate-lookup, and token reissue issues resolved while
  leaving unrelated token hashing and admin-secret work open.
- Changelog: updated ``docs/changelog.rst`` with Unreleased security notes for
  strict bearer parsing, 401 hygiene, key uniqueness, duplicate-key handling,
  and token reissue rotation.
- Validation: ``uv run pytest tests/test_token_endpoint.py -q --no-cov``
  passed (81 passed); ``uv run pytest tests/test_auth_endpoint.py -q
  --no-cov`` passed (81 passed); ``uv run pytest
  tests/test_micropub_endpoint.py -q --no-cov`` passed (94 passed); ``uv run
  pytest tests/test_token_management.py -q --no-cov`` passed (9 passed);
  ``uv run ruff check src/indieweb/views.py src/indieweb/models.py
  tests/test_token_endpoint.py tests/test_auth_endpoint.py
  tests/test_micropub_endpoint.py tests/test_token_management.py`` passed;
  ``uv run python manage.py makemigrations --check --dry-run
  --settings=tests.settings`` passed with no changes detected; ``uv run
  python manage.py migrate --settings=tests.settings`` applied all migrations
  including ``0018`` successfully; ``uv run pytest`` passed (1046 passed,
  coverage gate reached at 90.68%); ``uv run mypy`` passed; ``uv run ruff
  check .`` passed; ``uv run ruff format . --check`` passed; ``uv run
  prek run --all-files`` passed; ``uv run sphinx-build -W -b html docs
  docs/_build/html`` passed; and ``git diff --check`` passed.

### Make IndieAuth authorization codes single-use on every failure path

- Updated ``TokenView.post`` so once a submitted authorization code resolves to
  an ``Auth`` row, every grant-validation failure consumes that row before
  returning the existing ``invalid_grant`` response.
- Preserved pre-lookup validation behavior for missing parameters, malformed
  ``redirect_uri`` values, invalid ``client_id`` values, and unknown codes so
  unrelated authorization-code rows are not deleted.
- Kept successful token exchange behavior intact while confirming success still
  deletes the authorization code.
- Redacted authorization codes in token endpoint logs, including missing
  parameter logs, unknown-code logs, and successful exchange logs, without
  changing existing token redaction.
- Added regression coverage proving PKCE, ``redirect_uri``, and ``scope``
  failures consume the matched authorization code and cannot be replayed for a
  token.
- Backlog: removed the completed Priority 1 IndieAuth authorization-code
  single-use item from ``BACKLOG.md``. No migrations were needed.
- Documentation: no user-facing docs beyond the changelog needed changes
  because response bodies, status codes, content types, settings, and public
  usage remain unchanged. ``SECURITY_ANALYSIS.md`` now marks the fixed
  authorization-code single-use finding resolved while leaving related token
  hardening issues open.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased security note.
- Validation: ``uv run pytest tests/test_token_endpoint.py -q --no-cov``
  passed (66 passed); ``uv run pytest tests/test_auth_endpoint.py -q
  --no-cov`` passed (80 passed); ``uv run ruff check src/indieweb/views.py
  tests/test_token_endpoint.py tests/test_auth_endpoint.py`` passed; ``uv run
  pytest`` passed (1026 passed, coverage gate reached at 90.56%); ``uv run
  mypy`` passed; ``uv run ruff check .`` passed; ``uv run ruff format .
  --check`` passed; ``uv run prek run --all-files`` passed; ``uv run
  sphinx-build -W -b html docs docs/_build/html`` passed; and ``git diff
  --check`` passed.

### Add shared SSRF-safe HTTP handling and synchronous Webmention/WebSub resource limits

- Added shared outbound HTTP safety helpers in ``src/indieweb/http_client.py``
  for absolute HTTP(S)-only validation, DNS-backed blocked-IP checks,
  redirect re-checking, explicit TLS verification on built-in clients, and
  decoded response byte limits.
- Routed Webmention source/Vouch fetching, Webmention sender discovery/content
  fetch/delivery, sender target filtering, Vouch payload validation, WebSub
  subscribe/unsubscribe requests, and WebSub publisher notifications through
  the shared safety path.
- Tightened ``POST /indieweb/webmention/`` URL validation so ``source``,
  ``target``, and ``vouch`` accept only HTTP(S).
- Added Webmention source/Vouch decoded-size limits, tighter fetch timeouts,
  nested response depth/candidate caps, and mentioning-entry search work caps.
- Hardened WebSub callback body handling by rejecting oversized
  ``Content-Length`` before reading the body where possible and preserving the
  existing body-size/content-type/signature/hook behavior for accepted bodies.
- Added regression coverage for private/loopback/metadata/IPv6/IPv4-mapped
  IPv6 URLs, DNS-to-private rejection, redirect-to-private rejection, allowed
  public mocked requests, endpoint scheme validation, oversized source
  handling, recursion caps, unsafe sender targets/Vouch, unsafe WebSub hubs,
  and WebSub callback content-length behavior.
- Backlog: removed the completed Priority 1 SSRF and synchronous DoS/resource
  limit items from ``BACKLOG.md``. Added a precise follow-up for Salmention
  resend cooldown/success-cutoff/failure-drop policy because that subpoint
  needs its own state/migration and command-output design.
- Documentation: updated ``docs/configuration.rst``, ``docs/webmention.rst``,
  and ``docs/websub.rst`` with new settings, HTTP(S)-only validation behavior,
  queue/rate-limit/body-size guidance, and operator-controlled WebSub hub
  guidance.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased security note.
- Validation: ``uv run pytest tests/test_webmention_processor.py
  tests/test_webmention_endpoint.py tests/test_webmention_sender.py
  tests/test_send_webmentions_command.py -q --no-cov`` passed (224 passed);
  ``uv run pytest tests/test_websub.py tests/test_websub_subscriber.py
  tests/test_notify_websub_command.py -q --no-cov`` passed (58 passed);
  ``uv run pytest tests/test_rate_limiting.py -q --no-cov`` passed
  (12 passed); ``uv run ruff check
  src/indieweb/http_client.py src/indieweb/processors.py
  src/indieweb/senders.py src/indieweb/websub.py src/indieweb/views.py
  tests/test_webmention_processor.py tests/test_webmention_endpoint.py
  tests/test_webmention_sender.py tests/test_websub.py
  tests/test_websub_subscriber.py`` passed; ``uv run pytest`` passed
  (1021 passed, coverage gate reached at 90.07%); ``uv run mypy`` passed;
  ``uv run ruff check .`` passed; ``uv run ruff format . --check`` passed;
  ``uv run prek run --all-files`` passed; ``uv run sphinx-build -W -b html
  docs docs/_build/html`` passed; and ``git diff --check`` passed.
- Follow-up risks: the helper performs DNS resolution and rejects unsafe
  resolved addresses before each request and redirect. It does not implement a
  custom transport that pins the already-validated IP address through the
  underlying TCP/TLS connection; deployments with strict DNS-rebinding threat
  models should combine this with egress firewalling or a dedicated outbound
  proxy.
- Review follow-up: changed Webmention source/Vouch and sender content fetches
  to use streamed decoded reads under the byte cap before materializing text,
  fixed IPv6 literal handling so public IPv6 literals can pass while blocked
  IPv6 ranges still fail, removed the hidden DNS-bypass branch from the
  non-streaming redirect helper, and made Webmention target host comparison
  case-insensitive. A Mock-client fallback remains only in the streaming helper
  for legacy unit-test compatibility; production callers instantiate real
  ``httpx.Client`` objects and use the resolver-backed streaming path.

### Sanitize remote Webmention HTML and Webmention author URL fields before display

- Added a shared Webmention sanitizer using ``nh3``. Processor-owned
  ``Webmention.content_html`` and ``WebmentionNestedResponse.content_html`` are
  allowlist-sanitized before persistence, while remote author URL/photo fields
  are blanked unless they are absolute HTTP(S) URLs.
- Applied the same sanitizer in ``show_webmentions`` before bundled templates
  render rows, so older stored Webmention and nested-response data is cleaned
  for bundled output without requiring a migration.
- Replaced ``webmention_endpoint_link`` f-string ``mark_safe`` usage with
  ``format_html`` and added regression coverage for escaping malicious custom
  endpoint arguments.
- Hardened bundled Webmention author/source links with
  ``rel="nofollow noopener ugc"`` and ``referrerpolicy="no-referrer"``; added
  the same outbound-link attributes to the h-card organization URL link.
- Added focused regression tests for script/event-handler/SVG/form/iframe/style
  payloads, unsafe ``javascript:``/``data:`` URL attributes, disallowed remote
  URL schemes, relative links inside remote HTML, nested response payloads,
  existing stored unsafe rows, and link attribute expectations.
- Backlog: removed the completed Priority 1 Webmention XSS item from
  ``BACKLOG.md``. No migrations were needed.
- Documentation: updated ``docs/webmention.rst`` with the sanitizer behavior,
  HTTP(S)-only remote author URL/photo policy, and custom-template guidance.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased security note.
- Review follow-up: fixed the ``ruff`` B018 report for the intentional malformed
  port probe and hardened sanitized remote HTML so relative ``href``/``cite``
  attributes are dropped instead of rendering same-origin-looking links.
- Validation: ``uv run pytest tests/test_webmention_processor.py
  tests/test_webmention_templatetags.py tests/test_h_card_templatetags.py -q``
  ran 155 selected tests successfully but exited non-zero because the
  repo-wide coverage gate reports 39.01% on this subset; ``uv run pytest
  tests/test_webmention_processor.py tests/test_webmention_templatetags.py
  tests/test_h_card_templatetags.py -q --no-cov`` passed (155 passed);
  ``uv run ruff check .`` passed; ``uv run ruff check src/indieweb/processors.py
  src/indieweb/templatetags/webmention_tags.py
  tests/test_webmention_processor.py tests/test_webmention_templatetags.py
  tests/test_h_card_templatetags.py`` passed; ``uv run ruff format . --check``
  passed after formatting; ``uv run sphinx-build -W -b html docs
  docs/_build/html`` passed; ``uv run pytest`` passed (997 passed, coverage
  gate reached at 90.60%); ``uv run mypy`` passed; ``uv run prek run
  --all-files`` passed; ``git diff --check`` passed; ``uv sync`` passed; and
  ``uv build`` passed.
- Follow-up risks: this slice intentionally did not change Webmention
  source/target SSRF handling, Webmention source-link verification, status URL
  privacy, or broader protocol endpoint hardening; those remain separate
  backlog items.

### Add curated agent learnings file

- Added ``AGENT_LEARNINGS.md`` as a small tracked guidance file for repeated,
  reviewed repo-specific agent lessons: backlog/DONE completion mechanics,
  Sphinx validation without staging ``docs/_build``, ``prek`` hook usage,
  pytest guidance for legacy ``django.test.TestCase`` files, and host-owned
  protocol boundary wording.
- Preserved the privacy boundary from the prior session-material evaluation:
  raw transcripts, prompts, command output, generated summaries, and private
  local context remain untracked and should not be promoted into the curated
  file.
- Backlog: removed the completed Agent Workflow Improvements item from
  ``BACKLOG.md``. No migrations were needed.
- Documentation: linked the curated file from ``AGENTS.md``. ``CLAUDE.md``
  already points to ``AGENTS.md``, so no separate Claude-specific duplication
  was needed. No generated docs under ``docs/_build`` were edited or staged.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased
  developer-agent workflow note for the curated guidance file.
- Compatibility: no production runtime behavior, dependencies, migrations,
  models, settings, templates, endpoint URLs, endpoint semantics, public APIs,
  package metadata, hooks, scripts, CI jobs, transcript scraping, or generated
  docs changed for this slice.
- Follow-up risks: future updates to ``AGENT_LEARNINGS.md`` should stay short
  and require reviewed repo-specific evidence; generic agent advice and raw
  session material should remain out of tracked files.
- Validation: ``git diff --check`` (passed), ``git ls-files docs/_build
  --modified --others --exclude-standard`` (no output), ``uv run ruff check .``
  (passed), ``uv run ruff format . --check`` (92 files already formatted),
  ``uv run sphinx-build -W -b html docs docs/_build/html`` (passed),
  ``uv run mypy`` (no issues), ``uv run pytest`` (980 passed, coverage gate
  passed at 90.54%), and ``uv run prek run --all-files`` (passed).

### Add Webmention.io import/display guidance without replacing built-in Webmention processing

- Documented Webmention.io as an optional host-owned integration choice, not a
  missing django-indieweb core endpoint and not a replacement for the built-in
  receive/send Webmention support.
- Added guidance for two host-owned patterns: advertising Webmention.io's
  external endpoint on selected pages instead of the built-in endpoint, and
  fetching Webmention.io JF2 from host code for display/import alongside
  verified django-indieweb ``Webmention`` rows.
- Documented conservative JF2 mapping guidance for ``wm-source``/``url``,
  ``wm-target``, author fields, content fields, timestamps, and common
  ``wm-property`` values. ``in-reply-to``, ``like-of``, and ``repost-of`` map
  to the built-in ``reply``, ``like``, and ``repost`` vocabulary; unknown
  values can fall back to ``mention`` or host-owned types.
- Clarified that ``bookmark-of`` and ``rsvp`` require host-owned handling or a
  lossy ``mention`` fallback because built-in ``Webmention`` and
  ``WebmentionNestedResponse`` mention-type choices do not include
  ``bookmark`` or ``rsvp``.
- Added safety guidance that Webmention.io JF2 and ``content.html`` are
  untrusted external content. Hosts must sanitize external HTML before
  rendering it or storing it in fields such as ``content_html`` that the
  bundled templates render with ``|safe``.
- Backlog: removed the completed Priority 4 Webmention.io guidance item from
  ``BACKLOG.md``. No migrations were needed.
- Documentation: updated ``docs/webmention.rst`` with the main guidance and
  updated ``docs/concepts.rst``, ``docs/configuration.rst``, and
  ``docs/api.rst`` with concise boundary notes. No generated docs under
  ``docs/_build`` were edited or staged.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased documentation
  note.
- Compatibility: built-in Webmention endpoint behavior, sender behavior,
  processor verification, spam/Vouch behavior, Salmention behavior, async queue
  behavior, models, migrations, settings, templates, template tags, response
  shapes, dependencies, and tests are unchanged. No Webmention.io endpoint, API
  client, token setting, dashboard, model, import command, parser, scheduler,
  queue integration, or display tag was added.
- Follow-up risks: host projects that use Webmention.io still need their own
  account/token management, endpoint advertisement policy, API client, polling
  or webhook strategy, cache, moderation, sanitization, deduplication, target
  ownership checks, unsupported-type modeling, and reconciliation with
  processor-verified django-indieweb rows.
- Validation: ``uv run sphinx-build -W -b html docs docs/_build/html``
  (passed), ``git ls-files docs/_build --modified --others
  --exclude-standard`` (no output), ``uv run ruff check .`` (passed), ``uv run
  ruff format . --check`` (92 files already formatted), ``git diff --check``
  (passed), ``uv run mypy`` (no issues in 44 source files), ``uv run pytest``
  (980 passed, coverage gate passed at 90.54%), and ``uv run prek run
  --all-files`` (passed).

### Document Microsub and reader-side protocol non-goals

- Documented django-indieweb's protocol boundary: the package supports
  IndieAuth, Micropub publishing, Webmention, and WebSub publisher/subscriber
  helper workflows, but does not implement Microsub or other reader-side
  resource-server behavior.
- Clarified that reader-oriented IndieAuth extension scopes such as ``read``,
  ``follow``, ``mute``, ``block``, ``channels``, and similar strings may be
  requested, normalized, stored on auth codes and tokens, and returned by token
  issuance/introspection as opaque scope strings.
- Clarified that those reader scopes do not grant built-in django-indieweb
  behavior. The package still does not provide Microsub channels, feed
  fetching, following, muting, blocking, reader timelines, reader UI, a
  Microsub endpoint, a reader model, a parser, a scheduler, or a Microsub
  setting.
- Clarified that built-in IndieAuth metadata intentionally advertises only
  ``create``, ``update``, ``delete``, ``undelete``, and ``media`` because those
  are the bundled resource-server scopes. Reader scopes remain unadvertised.
- Clarified that Micropub ``q=channel`` and ``mp-channel`` are publishing-side
  configuration/command features, not Microsub channel support.
- Backlog: removed the completed Priority 4 Microsub and reader-side protocol
  non-goals item from ``BACKLOG.md``. No migrations were needed.
- Documentation: updated ``docs/concepts.rst``, ``docs/indieauth.rst``,
  ``docs/api.rst``, and ``docs/configuration.rst`` with concise non-goal,
  scope, metadata, endpoint inventory, and host-owned reader behavior
  guidance. No generated docs under ``docs/_build`` were edited or staged.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased documentation
  note.
- Compatibility: endpoint behavior, token issuance, token introspection, scope
  normalization, Micropub scope gates, built-in metadata response shape,
  models, migrations, settings, and dependencies are unchanged.
- Follow-up risks: host projects that want reader-side protocols still need
  their own Microsub or reader endpoints, authorization policy, channel/feed
  models, following/muting/blocking semantics, feed fetching, timeline storage,
  UI, metadata/discovery behavior, and documentation.
- Validation: ``uv run sphinx-build -W -b html docs docs/_build/html``
  (passed), ``git ls-files docs/_build --modified --others
  --exclude-standard`` (no output), ``uv run ruff check .`` (passed), ``uv
  run ruff format . --check`` (92 files already formatted), ``git diff
  --check`` (passed), ``uv run mypy`` (no issues in 44 source files), ``uv
  run pytest`` (980 passed, coverage gate passed at 90.54%), and ``uv run prek
  run --all-files`` (passed).

### Document host-owned WebSub workflow examples for delivery processing and lease renewal

- Added tested examples in ``examples/websub_workflows.py`` for host-owned
  WebSub subscriber workflows. The examples show a delivery hook shaped for
  ``INDIEWEB_WEBSUB_DELIVERY_HOOK``, compact queue payload handoff, worker-side
  delegation to host-owned feed parsing and persistence, explicit lease
  renewal, and delivery-attempt pruning.
- Kept django-indieweb's boundary unchanged. The examples do not add a WebSub
  hub, automatic topic discovery, hidden network calls, background scheduler,
  queue dependency, feed parser, feed-entry model, retry policy, raw delivery
  body storage, or automatic pruning.
- Added focused tests for delivery payload queueing, delivery hook queue
  resolution, worker delegation, missing-subscription handling, candidate
  renewal with an injected requester, renewal exception capture, delivery
  attempt pruning, and retention validation.
- Backlog: removed the completed Priority 4 WebSub workflow examples item from
  ``BACKLOG.md``. No migrations were needed.
- Documentation: updated ``docs/websub.rst`` with host-owned delivery queue,
  worker parsing boundary, explicit lease renewal, and pruning examples;
  updated ``docs/configuration.rst`` with links from the WebSub delivery hook
  and model/command settings; updated ``docs/concepts.rst`` to remove this
  slice from future work. No generated docs under ``docs/_build`` were edited
  or staged.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased
  documentation/examples note.
- Compatibility: WebSub endpoint behavior, callback validation, signature
  validation, model fields, migrations, settings contracts, and public helper
  signatures are unchanged. The new examples are opt-in host code.
- Follow-up risks: hosts still need their own queue implementation, worker
  retry policy, feed parsing, entry persistence, subscription ownership model,
  lease-renewal schedule, secret rotation policy, hub allowlist, and retention
  window.
- Validation: ``uv run pytest tests/test_websub_workflow_examples.py -q
  --no-cov`` (10 passed), ``uv run pytest tests/test_websub_subscriber.py
  tests/test_notify_websub_command.py -q --no-cov`` (40 passed), ``uv run
  ruff check .`` (passed), ``uv run ruff format . --check`` (92 files already
  formatted), ``uv run mypy`` (no issues in 44 source files), ``uv run
  sphinx-build -W -b html docs docs/_build/html`` (passed), ``git ls-files
  docs/_build --modified --others --exclude-standard`` (no output), ``git
  diff --check`` (passed), ``uv run pytest`` (980 passed, coverage gate passed
  at 90.54%), and ``uv run prek run --all-files`` (passed).

### Add static-site and storage-boundary Micropub handler examples

- Added tested examples in ``examples/static_site_micropub.py`` for host-owned
  static-site Micropub handlers. The examples map Micropub properties to
  Markdown paths, public URLs, YAML-compatible front matter, body content, and
  returned ``MicropubEntry`` values without changing endpoint behavior.
- Added conservative mapping helpers for ``mp-slug``/fallback slug generation,
  note/article/photo-like classification, published-date path segments, common
  front matter fields, and preservation of the original Micropub properties.
- Added storage-boundary examples for explicit local filesystem roots, explicit
  Django storage instances, and Git-backed repository adapters. The filesystem
  example rejects target collisions instead of silently overwriting an existing
  post. The Git example delegates to a host adapter only; it does not add
  credentials, network calls, commits, pushes, branch policy, or deploy
  automation.
- Added an ``IndexedMediaHooksMixin`` example that delegates ``list_media()``,
  ``get_media()``, and ``delete_media()`` to a durable host-owned media index
  so django-indieweb does not infer storage paths or deletion policy from
  submitted URLs.
- Added focused tests for property-to-document mapping, slug fallback,
  note/article/photo-like output, dict-shaped property values, local-root
  writes, collision rejection, escape rejection, explicit Django storage
  delegation, Git-adapter delegation, and media-index hook delegation.
- Backlog: removed the completed Priority 4 static-site/storage-boundary item
  from ``BACKLOG.md``. No migrations were needed.
- Documentation: updated ``docs/micropub.rst`` with static-site, filesystem,
  Django storage, Git-backed adapter, source-query/update/delete, and media
  index boundary guidance; updated ``docs/configuration.rst`` with
  ``INDIEWEB_MICROPUB_HANDLER`` guidance; updated ``docs/concepts.rst`` with
  the static-site boundary. No generated docs under ``docs/_build`` were
  edited or staged.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased
  documentation/examples note.
- Compatibility: Micropub endpoint behavior, scopes, auth, CORS, rate
  limiting, media uploads, handler method signatures, and response shapes are
  unchanged. The new examples are opt-in host code.
- Follow-up risks: hosts still need their own durable URL-to-path index,
  collision resolution policy, update/delete/undelete semantics,
  rendering/build/deploy workflow, repository credentials, media metadata
  index, media authorization, and storage deletion audit trail.
- Validation: ``uv run pytest tests/test_static_site_micropub_examples.py -q
  --no-cov`` (11 passed), ``uv run pytest tests/test_micropub_media.py
  tests/test_micropub_create.py tests/test_micropub_actions.py
  tests/test_micropub_source.py -q --no-cov`` (169 passed), ``uv run ruff
  check .`` (passed), ``uv run ruff format . --check`` (90 files already
  formatted), ``uv run mypy`` (no issues in 44 source files), ``uv run
  sphinx-build -W -b html docs docs/_build/html`` (passed), ``git ls-files
  docs/_build --modified --others --exclude-standard`` (no output), ``git
  diff --check`` (passed), ``uv run pytest`` (970 passed, coverage gate passed
  at 90.54%), and ``uv run prek run --all-files`` (passed).

## 2026-05-05

### Add Micropub media source and delete extension points

- Added optional host-owned media hooks on ``MicropubContentHandler``:
  ``list_media(user, limit=None, offset=0, filter=None)``,
  ``get_media(url, user)``, and ``delete_media(url, user)``. The default
  methods are unsupported and do not require existing custom handlers to
  change.
- Added ``MicropubMediaItem`` and ``MicropubMediaList`` result dataclasses for
  hook responses. django-indieweb normalizes successful media source responses
  to ``{"properties": ...}`` items and adds a ``url`` property from the media
  item URL when a hook omits it.
- Added ``GET /indieweb/media/?q=source`` with the existing bearer-token,
  expired-token, inactive-owner, ``INDIEWEB_CLIENT_ID_VALIDATOR``, rate-limit,
  CORS, and exact ``media`` scope behavior. List mode dispatches to
  ``list_media()`` with optional ``limit``, ``offset``, and ``filter``; by-URL
  mode dispatches to ``get_media(url, user)``.
- Added media ``POST action=delete`` dispatch before the upload-only validation
  path. Form-encoded delete requests and JSON object bodies are accepted when
  they include ``url``. Successful deletes return ``204 No Content``.
- Preserved direct media upload behavior: multipart ``file`` uploads still use
  the existing Django storage name generation, size limit, content-type
  allowlist, error mapping, and ``201 Created`` ``Location`` response. Multipart
  Micropub create ``photo`` uploads remain unchanged.
- Kept the storage boundary conservative. django-indieweb does not maintain a
  built-in media index, infer storage paths from arbitrary URLs, delete
  ``default_storage`` files without a host hook, add a media management UI,
  transform media, or add a non-Django storage abstraction.
- Error behavior: missing hooks return ``501 not_implemented``; missing/empty,
  unknown, or hook-rejected media URLs return ``400 invalid_request``;
  malformed media list ``limit``/``offset`` values return
  ``400 invalid_request``; unexpected hook exceptions return ``500`` and are
  logged with ``logger.exception``.
- Backlog: removed the completed Priority 4 media source/delete item from
  ``BACKLOG.md``. No migrations were needed.
- Documentation: updated ``docs/micropub.rst``, ``docs/api.rst``, and
  ``docs/configuration.rst`` with the host-owned hook boundary, response
  shapes, scope policy, errors, and the explicit no-new-setting/no-built-in-index
  behavior. No generated docs under ``docs/_build`` were edited or staged.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased media
  source/delete extension-point note.
- Compatibility: content Micropub ``q=config``, ``q=media-endpoint``,
  ``q=post-types``, ``q=source`` for posts, update/delete/undelete actions,
  direct media uploads, multipart create uploads, token authentication, client
  ID validation, CORS, rate limiting, and built-in IndieAuth metadata scopes are
  preserved apart from the additive media endpoint ``GET`` and delete branches.
- Follow-up risks: hosts still need to implement their own durable media
  index, metadata extraction, storage deletion policy, audit trail, thumbnails,
  transforms, and UI if they want those capabilities.
- Validation: ``uv run pytest tests/test_micropub_media.py -q --no-cov`` (79
  passed), ``uv run pytest tests/test_micropub_queries.py
  tests/test_micropub_endpoint.py -q --no-cov`` (181 passed), ``uv run pytest
  tests/test_cors.py tests/test_rate_limiting.py -q --no-cov`` (41 passed),
  ``uv run ruff check .`` (passed), ``uv run ruff format . --check`` (88 files
  already formatted), ``uv run mypy`` (no issues in 44 source files), ``uv run
  sphinx-build -W -b html docs docs/_build/html`` (passed), ``git ls-files
  docs/_build --modified --others --exclude-standard`` (no output), ``git
  diff --check`` (passed), ``uv run pytest`` (958 passed, coverage gate passed
  at 90.54%), and ``uv run prek run --all-files`` (passed).

### Preserve Micropub command properties and define draft-scope semantics

- Extended form-encoded Micropub create parsing so submitted ``mp-slug``,
  ``mp-channel``, ``mp-photo-alt``, ``mp-syndicate-to``, and ``post-status``
  values are preserved for ``MicropubContentHandler.create_entry()`` as
  normalized property arrays.
- Added ``mp-channel[]``, ``mp-photo-alt[]``, and ``mp-syndicate-to[]`` array
  notation support while preserving existing category comma-splitting and
  media upload behavior. Command properties are not comma-split.
- Kept JSON create behavior unchanged: Microformats2 JSON ``properties`` are
  still passed through unchanged, including command properties and
  ``post-status``.
- Kept command execution host-owned. django-indieweb preserves submitted
  command values but does not generate slugs, choose channels, write
  ``mp-photo-alt`` into files or media metadata, syndicate, enqueue
  syndication, store drafts, filter drafts, or add a draft workflow.
- Defined the conservative built-in ``draft`` scope policy. ``draft`` remains
  an opaque/host-owned extension scope that can be requested and stored but is
  not advertised in built-in IndieAuth metadata and does not satisfy
  ``create`` or ``update``. ``post-status=draft`` creates still require
  ``create`` or legacy ``post``; ``create draft`` succeeds because ``create``
  is present.
- Added parser and scope regression tests in ``tests/test_micropub_create.py``
  and ``tests/test_micropub_endpoint.py`` for single-value command
  properties, array command properties, ``post-status=draft``, JSON
  pass-through, and ``draft`` scope rejection.
- Backlog: removed the completed Priority 4 command-property/draft-scope item
  from ``BACKLOG.md``. No migrations were needed.
- Documentation: updated ``docs/micropub.rst``, ``docs/api.rst``, and
  ``docs/indieauth.rst`` with command-property shapes, form and JSON examples,
  host-owned execution boundaries, and conservative ``draft`` scope semantics.
  No generated docs under ``docs/_build`` were edited or staged.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased note for
  form-encoded command-property preservation, JSON pass-through compatibility,
  host-owned command execution, and ``draft`` scope semantics.
- Compatibility: existing Micropub create, update, delete, undelete,
  ``q=config``, ``q=source``, ``q=category``, ``q=channel``,
  ``q=media-endpoint``, ``q=post-types``, ``q=syndicate-to``, default ``GET``,
  media upload, token authentication, scope gating, CORS, rate limiting, and
  built-in IndieAuth metadata scopes remain unchanged beyond additive
  form-property preservation.
- Follow-up risks: media source/delete hooks, static-site/storage handler
  examples, actual syndication execution, draft-only permission policies,
  channel routing, slug generation, and alt-text persistence remain explicitly
  host-owned or separate backlog work.
- Validation: ``uv run pytest tests/test_micropub_create.py
  tests/test_micropub_endpoint.py tests/test_micropub_actions.py -q --no-cov``
  (155 passed), ``uv run pytest tests/test_micropub_queries.py
  tests/test_micropub_media.py -q --no-cov`` (129 passed), ``uv run pytest
  tests/test_cors.py tests/test_rate_limiting.py -q --no-cov`` (40 passed),
  ``uv run ruff check .`` (passed), ``uv run ruff format . --check`` (88
  files already formatted), ``uv run mypy`` (no issues in 44 source files),
  ``uv run sphinx-build -W -b html docs docs/_build/html`` (passed), ``git
  ls-files docs/_build --modified --others --exclude-standard`` (no output),
  ``git diff --check`` (passed), ``uv run pytest`` (918 passed, coverage gate
  passed at 90.56%), and ``uv run prek run --all-files`` (passed).

### Route Micropub syndication targets through handler configuration

- Updated ``GET /indieweb/micropub/?q=syndicate-to`` to read the configured
  ``MicropubContentHandler.get_config(user)`` ``syndicate-to`` list instead of
  returning an unconditional empty list.
- Kept the built-in/default handler behavior unchanged: no configured targets
  returns ``{"syndicate-to": []}``.
- Added defensive handling for custom handlers. Missing or non-list
  ``syndicate-to`` values return an empty list rather than raising, while
  ``q=config`` preserves a custom handler's configured ``syndicate-to`` value
  unchanged.
- Preserved authentication and scope behavior. ``q=syndicate-to`` remains
  token-required only and does not require ``create``, ``update``, ``delete``,
  ``undelete``, ``media``, or any other operation scope.
- Backlog: removed the completed Priority 4 syndication-target item from
  ``BACKLOG.md``. No migrations were needed.
- Documentation: updated ``docs/micropub.rst`` and ``docs/api.rst`` with the
  handler-backed response shape, default empty behavior, expected target fields
  (``uid``, ``name``, optional ``service`` metadata, optional ``checked``), and
  the host-owned syndication boundary. No generated docs under ``docs/_build``
  were edited or staged.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased note for the
  handler-backed ``q=syndicate-to`` response, defensive empty-list behavior,
  default-handler compatibility, no-scope-gate behavior, and explicit
  syndicator/plugin exclusions.
- Compatibility: existing Micropub create, update, delete, undelete,
  ``q=config``, ``q=source``, ``q=category``, ``q=channel``,
  ``q=media-endpoint``, ``q=post-types``, default ``GET``, media upload, token
  authentication, scope gating, CORS, and rate-limit behavior remains
  unchanged beyond the direct ``q=syndicate-to`` response now reflecting
  custom handler configuration.
- Follow-up risks: actual cross-posting, webhook-triggered syndication,
  syndicator credentials, syndicator plugins, ``mp-syndicate-to`` form
  forwarding, wider ``mp-*`` command-property preservation, and draft-scope
  semantics remain out of scope and are owned by separate backlog items or host
  code.
- Validation: ``uv run pytest tests/test_micropub_queries.py
  tests/test_micropub_endpoint.py tests/test_micropub_create.py -q --no-cov``
  (203 passed), ``uv run pytest tests/test_cors.py tests/test_rate_limiting.py
  -q --no-cov`` (40 passed), ``uv run ruff check .`` (passed), ``uv run ruff
  format . --check`` (88 files already formatted), ``uv run mypy`` (no
  issues), ``uv run sphinx-build -W -b html docs docs/_build/html`` (passed),
  ``git ls-files docs/_build --modified --others --exclude-standard`` (no
  output), ``git diff --check`` (passed), ``uv run pytest`` (908 passed,
  coverage gate passed at 90.56%), and ``uv run prek run --all-files``
  (passed).

### Advertise and document audio/video Micropub post types

- Added built-in ``audio`` and ``video`` post-type entries to the default
  ``MicropubContentHandler.get_config()`` ``post-types`` list. The advertised
  shapes are ``audio``/``video`` plus optional ``content`` and ``category``:
  ``{"type": "audio", "name": "Audio", "properties": ["audio", "content",
  "category"]}`` and ``{"type": "video", "name": "Video", "properties":
  ["video", "content", "category"]}``.
- Kept the behavior boundary narrow: django-indieweb continues to normalize
  and forward URL-valued ``audio`` and ``video`` form properties to the
  configured handler, while host code decides how submitted properties map to
  models, persistence, and rendering.
- Preserved custom handler authority. Handlers that override ``post-types``
  still control the exact ``q=config`` and direct ``q=post-types``
  advertisement.
- Backlog: removed the completed Priority 4 Micropub item from ``BACKLOG.md``.
  No migrations were needed.
- Documentation: updated ``docs/micropub.rst`` and ``docs/api.rst`` with the
  default audio/video post-type entries, direct-query behavior, host-owned
  persistence/rendering boundary, and explicit exclusions. No generated docs
  under ``docs/_build`` were edited or staged.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased note for the
  audio/video post-type advertisement, normalized property forwarding, custom
  handler authority, and explicit media-processing exclusions.
- Compatibility: existing Micropub create, update, delete, undelete,
  ``q=config``, direct ``q=post-types``, ``q=source``, ``q=category``,
  ``q=channel``, ``q=syndicate-to``, media upload, token authentication, scope
  gating, CORS, and rate-limit behavior remains unchanged beyond the additive
  default post-type advertisement.
- Follow-up risks: media source/delete hooks, command properties, draft-scope
  semantics, and syndication routing remain out of scope and are owned by
  separate backlog items. Advertising audio/video post types does not add
  transcoding, players, storage models, media processing, media-management UI,
  or media deletion semantics.
- Validation: ``uv run pytest tests/test_micropub_create.py
  tests/test_micropub_queries.py -q --no-cov`` (100 passed),
  ``uv run pytest tests/test_micropub_media.py -q --no-cov`` (39 passed),
  ``uv run ruff check .`` (passed), ``uv run ruff format . --check`` (88 files
  already formatted), ``uv run mypy`` (no issues), ``uv run sphinx-build -W -b
  html docs docs/_build/html`` (passed), ``git ls-files docs/_build --modified
  --others --exclude-standard`` (no output), ``git diff --check`` (passed),
  ``uv run pytest`` (889 passed, coverage gate passed at 90.54%), and
  ``uv run prek run --all-files`` (passed).

### Add Micropub supported-vocabulary and direct config subqueries

- Added direct ``GET /indieweb/micropub/?q=media-endpoint`` and
  ``GET /indieweb/micropub/?q=post-types`` configuration subqueries. The media
  endpoint query returns the same effective value as ``q=config``, preserving a
  truthy custom handler value and otherwise injecting the bundled media
  endpoint as an absolute URL. The post-types query returns the configured
  handler's ``post-types`` list under the ``post-types`` JSON key.
- Kept ``MicropubContentHandler.get_config(user)`` authoritative for custom
  config. The view now builds one copied effective config payload before
  injecting view-owned defaults, so direct subqueries and ``q=config`` share
  the same values without mutating handler-owned dicts.
- Added ``post-type`` filtering for ``q=post-types`` plus the same
  ``filter``/``limit``/``offset`` policy used by other list-valued config
  queries. Missing or non-list ``post-types`` config returns an empty list;
  unknown ``post-type`` or unmatched ``filter`` values return an empty list;
  malformed ``limit`` or ``offset`` returns ``400 invalid_request``.
- Updated ``q=config`` discovery to advertise ``media-endpoint`` and
  ``post-types`` in the ``q`` array, while documenting that standalone
  ``q=properties`` and unrelated extension query names such as ``q=contacts``
  remain unsupported.
- Backlog: removed the completed Priority 4 Micropub item from ``BACKLOG.md``.
  No migrations were needed.
- Documentation: updated ``docs/micropub.rst`` and ``docs/api.rst`` with direct
  query examples, response shapes, filtering behavior, scope behavior,
  custom-handler authority, and unsupported query boundaries. No generated docs
  under ``docs/_build`` were edited or staged.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased note for the
  direct config subqueries, query discovery update, filtering/error policy,
  custom-handler behavior, and explicit exclusions.
- Compatibility: existing Micropub create, update, delete, undelete,
  ``q=config`` aggregate shape, ``q=category``, ``q=channel``, ``q=source``,
  ``q=syndicate-to``, default ``GET``, media upload, token authentication,
  scope gating, CORS, and rate-limit behavior remains unchanged beyond the
  additive direct subqueries and expanded ``q`` advertisement.
- Follow-up risks: advertising audio/video post types, ``mp-*`` command
  properties, draft-scope semantics, media source/delete hooks, and syndication
  routing remain explicitly out of scope and are owned by separate backlog
  items.
- Validation: ``uv run pytest tests/test_micropub_queries.py
  tests/test_micropub_endpoint.py tests/test_micropub_media.py
  tests/test_micropub_create.py -q --no-cov`` (222 passed),
  ``uv run ruff check .`` (passed), ``uv run ruff format . --check`` (88 files
  already formatted), ``git diff --check`` (passed), ``uv run pytest`` (888
  passed, coverage gate passed at 90.54%), ``uv run mypy`` (no issues),
  ``uv run sphinx-build -W -b html docs docs/_build/html`` (passed),
  ``git ls-files docs/_build --modified --others --exclude-standard`` (no
  output), and ``uv run prek run --all-files`` (passed).

### Add Micropub source-list pagination and filtering

- Added ``GET /indieweb/micropub/?q=source`` list mode when no ``url`` parameter
  is supplied. The endpoint now calls the optional
  ``MicropubContentHandler.list_entries(user, limit=..., offset=..., filter=...)``
  hook and returns JSON shaped as ``{"items": [...], "paging": {...}}``. Items
  are Microformats-style source objects with ``type`` and ``properties``; list
  mode adds a ``url`` property from ``MicropubEntry.url`` when the handler did
  not already include one so clients can submit that URL to source-by-URL,
  update, delete, or undelete requests.
- Added ``MicropubEntryList`` as the list hook result. Existing custom handlers
  are not forced into a new abstract method: the base ``list_entries()`` method
  returns ``None``, and the view maps that unsupported capability to
  ``501 not_implemented``. Handler ``ValueError`` in list mode maps to
  ``400 invalid_request``; unexpected exceptions still map to ``500`` and are
  logged.
- Pagination/filtering policy: ``limit`` and ``offset`` are non-negative
  integers; malformed values return ``400 invalid_request``. Omitted ``limit``
  defaults to ``20`` to avoid unbounded source-list responses, and omitted
  ``offset`` defaults to ``0``. ``filter`` is passed through to the handler as a
  free-form string. The bundled in-memory handler supports accurate ``total``
  after filtering and before pagination, plus case-insensitive substring
  matching against a stable JSON serialization of each source item.
- Preserved existing ``GET ?q=source&url=...`` behavior: the endpoint still
  requires ``update`` scope, returns full source content as
  ``{"type": [...], "properties": {...}}``, returns selective
  ``properties[]`` responses as ``{"properties": {...}}``, returns
  ``400 invalid_request`` for empty or unknown submitted URLs and handler
  ``ValueError``, and returns ``500`` for unexpected handler exceptions.
- Backlog: removed the completed Priority 4 Micropub item from ``BACKLOG.md``.
  No migrations were needed.
- Documentation: updated ``docs/micropub.rst`` with source-list examples,
  response shape, default limit, filter/limit/offset policy, unsupported-handler
  behavior, and boundaries; updated ``docs/api.rst`` with endpoint reference
  details and error cases. No generated docs under ``docs/_build`` were edited
  or staged.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased note for the
  source-list hook, response shape, pagination/filtering policy,
  unsupported-handler behavior, compatibility guarantees, and explicit
  exclusions.
- Compatibility: existing Micropub create, update, delete, undelete,
  source-by-URL, ``properties[]`` filtering, ``q=config``, ``q=category``,
  ``q=channel``, ``q=syndicate-to``, default ``GET``, media upload, scope
  gating, token authentication, CORS, and rate-limit behavior remains unchanged
  apart from the additive list-mode branch for ``GET ?q=source`` without
  ``url``.
- Follow-up risks: cursor ``after``/``before`` pagination, bundled post
  storage/search, direct configuration subqueries (``q=media-endpoint``,
  ``q=post-types``, supported vocabulary), media source/delete hooks,
  ``mp-*`` command properties, draft-scope semantics, and syndication routing
  remain explicitly out of scope and are owned by separate backlog items.
- Validation: ``uv run pytest tests/test_micropub_source.py
  tests/test_micropub_endpoint.py tests/test_micropub_queries.py -q --no-cov``
  (149 passed), ``uv run pytest tests/test_micropub_create.py
  tests/test_micropub_actions.py tests/test_micropub_media.py -q --no-cov``
  (100 passed), ``uv run pytest tests/test_cors.py tests/test_rate_limiting.py
  -q --no-cov`` (40 passed), ``uv run ruff check .`` (passed),
  ``uv run ruff format . --check`` (88 files already formatted),
  ``uv run mypy`` (no issues), ``uv run sphinx-build -W -b html docs
  docs/_build/html`` (passed), ``git ls-files docs/_build --modified --others
  --exclude-standard`` (no output), ``git diff --check`` (passed),
  ``uv run pytest`` (857 passed, coverage gate passed at 90.51%), and
  ``uv run prek run --all-files`` (passed).

### Add Micropub category, channel, and query-discovery support

- Added ``GET /indieweb/micropub/?q=category`` and ``?q=channel`` using the configured
  ``MicropubContentHandler.get_config(user)`` as the authoritative data source. ``q=category``
  returns the handler's ``categories`` list under the JSON key ``categories``; ``q=channel``
  returns the handler's ``channels`` list under ``channels``. Missing ``categories`` or
  ``channels`` keys in a custom handler config return an empty list rather than raising.
- Added ``filter``, ``limit``, and ``offset`` support for both list-valued queries. ``filter``
  is matched case-insensitively as a substring against string items, or against a stable JSON
  serialization of dict items so common fields such as ``uid`` and ``name`` are searchable
  without per-handler configuration. ``limit`` and ``offset`` must be non-negative integers;
  malformed values (non-integers, negative numbers, or floats) return ``400 invalid_request``
  rather than being silently coerced to zero. The order of operations is filter → offset →
  limit.
- Added query discovery to ``GET /indieweb/micropub/?q=config``. The response now includes a
  ``q`` array advertising only the query names django-indieweb implements
  (``config``, ``source``, ``syndicate-to``, ``category``, ``channel``); direct configuration
  subqueries such as ``q=media-endpoint`` and ``q=post-types`` are intentionally not advertised
  because they are owned by a separate backlog item. The bundled handler now also includes
  default empty ``categories`` and ``channels`` keys, and the view copies the handler config
  before injecting ``media-endpoint`` and ``q`` so cached or shared handler-owned dicts are not
  mutated across requests.
- ``q=category`` and ``q=channel`` are token-required only (no scope gate), matching existing
  ``q=config`` and ``q=syndicate-to`` behavior. Existing Micropub create, update, delete,
  undelete, ``q=source``, ``q=config``, ``q=syndicate-to``, ``GET`` with no ``q``, media
  upload, CORS, and rate-limit semantics remain unchanged.
- Backlog: removed the completed Priority 4 Micropub item from ``BACKLOG.md``. No migrations
  were needed.
- Documentation: updated ``docs/micropub.rst`` with category/channel query behavior, examples,
  filter/limit/offset policy, and query discovery in ``q=config``; updated ``docs/api.rst``
  with endpoint reference details for ``q=category`` and ``q=channel``, the new ``q``
  advertisement in ``q=config``, the no-scope-gate listing, and the ``400 invalid_request``
  listing for malformed ``limit``/``offset``. No generated docs under ``docs/_build`` were
  edited or staged.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased note for category/channel
  queries, the ``q`` advertisement, default empty ``categories``/``channels`` config, the
  filter/limit/offset policy, the malformed-input behavior, the no-scope-gate guarantee, and
  the explicit out-of-scope items.
- Compatibility: existing Micropub endpoint behavior (create, update, delete, undelete,
  ``q=source``, ``q=config`` aggregate response shape, ``q=syndicate-to``, default ``GET``,
  media uploads, scope gating, token authentication, CORS, and rate limiting) is unchanged
  beyond the additive ``q``/``categories``/``channels`` keys and the two new query branches.
  Custom handlers that already returned ``categories``/``channels`` keys continue to work
  unchanged.
- Follow-up risks: Indiekit-style channel routing on create/update, ``mp-channel`` command
  property forwarding, ``GET ?q=source`` post-list pagination, direct configuration subqueries
  (``q=media-endpoint``, ``q=post-types``, supported-vocabulary), and host-owned syndication
  target routing remain explicitly out of scope and are owned by separate backlog items.
- Validation: ``uv run pytest tests/test_micropub_endpoint.py tests/test_micropub_create.py
  tests/test_micropub_source.py tests/test_micropub_actions.py tests/test_micropub_media.py
  tests/test_micropub_queries.py -q --no-cov`` (232 passed),
  ``uv run pytest tests/test_cors.py tests/test_rate_limiting.py -q --no-cov`` (passed),
  ``uv run ruff check .`` (passed), ``uv run ruff format . --check`` (88 files already
  formatted), ``uv run mypy`` (no issues), ``uv run sphinx-build -W -b html docs
  docs/_build/html`` (passed), ``git ls-files docs/_build --modified --others
  --exclude-standard`` (no output), ``git diff --check`` (passed), ``uv run pytest`` (full
  suite passed with coverage gate), and ``uv run prek run --all-files`` (passed).

### Add IndieAuth token introspection

- Added the bundled ``POST /indieweb/token/introspect/`` endpoint with the stable URL name
  ``token-introspection``. The endpoint accepts a form ``token`` value or falls back to
  ``Authorization: Bearer <token>`` as the token being checked, and always returns JSON.
- Active introspection responses include ``active``, ``me``, ``client_id``, ``scope``, ``iat``, and ``exp`` when the
  token has an expiration. Inactive responses are the stable shape ``{"active": false}`` for missing, unknown,
  deleted/revoked, expired, inactive-owner, and ``INDIEWEB_CLIENT_ID_VALIDATOR``-disallowed tokens, without disclosing
  which condition applied.
- Updated server metadata to advertise the absolute ``introspection_endpoint`` only now that the endpoint exists. The
  endpoint is CSRF-exempt, participates in configured CORS for ``POST``, and uses the optional
  ``token_introspection`` rate-limit key.
- Backlog: removed the completed Priority 3 API Hardening item from ``BACKLOG.md``. No migrations were needed.
- Documentation: updated IndieAuth, API, and configuration docs with token introspection request/response behavior,
  metadata advertisement, CORS/rate-limit behavior, and boundaries. No generated docs under ``docs/_build`` were edited
  or staged.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased note for token introspection, metadata advertisement,
  CORS/rate-limit support, and intentional exclusions.
- Compatibility: existing authorization-code issuance and exchange behavior remains intact, including legacy
  ``response_type``/``grant_type`` omissions, ``token_type=Bearer``, JSON/form success negotiation, PKCE, scope
  matching, one-time auth code use, token expiration, CORS, rate limiting, and the browser token-management UI. The
  introspection endpoint does not create tokens, refresh expiration, delete rows, mutate token state, or expose full
  bearer token keys.
- Follow-up risks: protocol token revocation, refresh tokens, and user-info/profile claims remain out of scope and are
  not advertised. The existing ``/indieweb/tokens/`` pages remain authenticated browser UI for users to delete their own
  token rows, not an OAuth/IndieAuth revocation endpoint.
- Validation: ``uv run pytest tests/test_token_endpoint.py tests/test_auth_endpoint.py -q --no-cov`` (143 passed),
  ``uv run pytest tests/test_cors.py tests/test_rate_limiting.py -q --no-cov`` (40 passed),
  ``uv run pytest tests/test_token_endpoint.py tests/test_token_management.py tests/test_auth_endpoint.py -q --no-cov``
  (152 passed), ``uv run ruff check .`` (passed), ``uv run ruff format . --check`` (87 files already formatted),
  ``uv run mypy`` (no issues), ``uv run sphinx-build -W -b html docs docs/_build/html`` (passed),
  ``git ls-files docs/_build --modified --others --exclude-standard`` (no output), ``git diff --check`` (passed),
  ``uv run pytest`` (801 passed, coverage gate passed at 90.28%), and ``uv run prek run --all-files`` (passed).

### Tighten IndieAuth authorization and token wire compatibility

- Added backwards-compatible IndieAuth/OAuth wire handling: authorization GET accepts omitted ``response_type`` for
  legacy clients, accepts ``response_type=code``, and rejects any other present value; token POST accepts omitted
  ``grant_type`` for legacy clients, accepts ``grant_type=authorization_code``, and rejects any other present value.
- Added explicit JSON success negotiation for profile-code verification and token exchange. JSON is returned only when
  ``Accept: application/json`` is explicitly preferred; default and wildcard-only requests keep the legacy
  ``application/x-www-form-urlencoded`` body. Access-token responses now include ``token_type=Bearer`` in both form and
  JSON formats, while preserving the existing ``201`` newly-created and ``200`` reissued-token status semantics.
- Added ``iss`` to successful authorization approval redirects using the same request-derived issuer policy as bundled
  metadata, such as ``https://example.com/indieweb/`` for the standard mount. Denial redirects intentionally omit
  ``iss`` because the IndieAuth spec says clients must not assume error responses came from the intended authorization
  server.
- Added read-only CORS support to the public IndieAuth metadata view for configured ``GET`` requests. The endpoint
  remains public and is not covered by ``INDIEWEB_RATE_LIMITS``.
- Backlog: removed the completed Priority 3 API Hardening item from ``BACKLOG.md``. Token introspection remains the
  next API hardening item and still owns adding a real introspection endpoint plus any ``introspection_endpoint``
  metadata advertisement.
- Documentation: updated IndieAuth, API, and configuration docs with the compatibility policy, JSON negotiation,
  ``token_type=Bearer``, authorization-response ``iss`` behavior, denial behavior, issuer guidance, and metadata CORS
  behavior. No generated docs under ``docs/_build`` were edited or staged.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased note for the compatibility changes and metadata CORS
  follow-up.
- Compatibility: existing auth-code, state, legacy ``me``, redirect-uri query merging, PKCE, scope normalization, scope
  matching, one-time auth code use, token expiration, CORS, and rate-limit behavior remains intact. This slice did not
  add token introspection, protocol token revocation, refresh tokens, user-info/profile claims beyond the existing
  profile-code verification response, Pushed Authorization Requests, password setup, or Indiekit's signed-JWT
  authorization-code model.
- Follow-up risks: future introspection work should update metadata only when the real endpoint exists. Protocol
  revocation, richer user-info/profile claims, refresh tokens, and client-facing canonical issuer choices for
  host-level well-known deployments remain separate decisions.
- Validation: ``uv run pytest tests/test_auth_endpoint.py tests/test_consent_screen.py tests/test_token_endpoint.py -q
  --no-cov`` (147 passed), ``uv run pytest tests/test_cors.py tests/test_rate_limiting.py -q --no-cov`` (38 passed),
  ``uv run ruff check .`` (passed), ``uv run ruff format . --check`` (87 files already formatted), ``uv run mypy`` (no
  issues), ``uv run sphinx-build -W -b html docs docs/_build/html`` (passed),
  ``git ls-files docs/_build --modified --others --exclude-standard`` (no output), ``git diff --check`` (passed),
  ``uv run pytest`` (789 passed, coverage gate passed at 90.18%), and ``uv run prek run --all-files`` (passed).

## 2026-05-03

### Add IndieAuth server metadata and discovery endpoints

- Added the public ``/indieweb/auth/metadata/`` IndieAuth authorization-server metadata endpoint. The response is JSON
  with absolute issuer, authorization endpoint, token endpoint, ``code`` response type, ``authorization_code`` grant
  type, current PKCE methods (``plain`` and ``S256``), built-in Micropub scopes (``create``, ``update``, ``delete``,
  ``undelete``, and ``media``), and service documentation.
- Added the reusable ``IndieAuthMetadataView`` so host projects can route the same view at
  ``/.well-known/oauth-authorization-server`` without django-indieweb assuming root URL ownership. The mounted
  endpoint derives the issuer from the common app mount prefix; the well-known route derives it from the site root.
- Backlog: removed the completed Priority 3 API Hardening item from ``BACKLOG.md``. The follow-up IndieAuth wire
  compatibility item still owns authorization-response ``iss`` work, and the introspection item still owns adding and
  advertising ``introspection_endpoint``.
- Review follow-up: added ``grant_types_supported`` to match the token endpoint's authorization-code exchange behavior,
  pointed ``service_documentation`` at the human-readable IndieAuth docs, cleaned up the bearer-header public-access
  regression test, documented canonical metadata URL selection before future ``iss`` work, and clarified that
  script-prefix well-known deployments are handled by the common-prefix issuer branch. Re-review follow-up renamed the
  new configuration section to avoid duplicating the existing ``URL Configuration`` heading.
- Documentation: updated IndieAuth, API, and configuration docs with metadata response fields, profile-page discovery
  guidance, host URLconf guidance for well-known publication, and canonical metadata URL guidance. No generated docs
  under ``docs/_build`` were edited or staged.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased note for the new public metadata endpoint and its
  intentional exclusions.
- Compatibility: existing IndieAuth authorization, token exchange, token management, Micropub, Webmention, WebSub,
  CORS, and rate-limit behavior remains unchanged. The metadata endpoint is public and does not require login or a
  bearer token. This slice intentionally did not add token introspection, protocol revocation, refresh tokens,
  user-info/profile claims, Indiekit password setup, Pushed Authorization Requests, or Indiekit's signed-JWT auth-code
  model.
- Follow-up risks: future ``iss`` redirect behavior should remain sequenced after this issuer work; future token
  introspection should update metadata only when a real endpoint exists. The metadata advertises preferred built-in
  scopes and does not advertise legacy ``post`` or unsupported reader-side scopes such as ``read``, ``follow``,
  ``mute``, ``block``, or ``channels``.
- Validation: ``uv run pytest`` (776 passed, coverage gate passed at 90.30%),
  ``uv run pytest tests/test_auth_endpoint.py tests/test_token_endpoint.py -q --no-cov`` (122 passed),
  ``uv run pytest tests/test_cors.py tests/test_rate_limiting.py -q --no-cov`` (36 passed),
  ``uv run ruff check .`` (passed), ``uv run ruff format . --check`` (87 files already formatted), ``uv run mypy``
  (no issues), ``uv run prek run --all-files`` (passed),
  ``uv run sphinx-build -W -b html docs docs/_build/html`` (passed),
  ``git ls-files docs/_build --modified --others --exclude-standard`` (no output), and ``git diff --check`` (passed).

### Fill Indiekit comparison backlog

- Completed the four Indiekit comparison tracks against the local Indiekit checkout at ``1ee20d06`` and the example
  config checkout at ``b11b749``. The comparison covered IndieAuth/token metadata and wire behavior, Micropub/media
  extension queries and command properties, storage/preset/syndication architecture, and Webmention/WebSub/reader-side
  boundaries.
- Replaced the temporary ``BACKLOG.md`` comparison scaffold with concrete django-indieweb follow-up items under API
  Hardening, Micropub Enhancements and Extensions, WebSub Enhancements, Syndication and Storage Examples, and
  Webmention and Reader Boundaries.
- Backlog: added implementable slices for IndieAuth metadata/discovery, IndieAuth token wire compatibility, token
  introspection boundaries, Micropub category/channel/query discovery, source-list pagination/filtering, direct config
  subqueries, ``mp-*``/draft semantics, media source/delete hooks, audio/video post-type advertisement, handler-backed
  syndication targets, static-site/storage examples, WebSub host workflow examples, Webmention.io guidance, and
  Microsub/reader-side non-goal documentation.
- Review follow-up: tightened the broad IndieAuth wire-compatibility item to make ``iss`` sequencing depend on server
  metadata work, clarified that the WebSub renewal/delivery slice is documentation/example work, and noted that
  audio/video post-type advertisement should follow the direct ``q=post-types`` query decision.
- Documentation: no Sphinx docs were changed in this slice. ``BACKLOG.md`` and ``DONE.md`` are the project-planning
  records updated for the completed comparison.
- Changelog: no ``docs/changelog.rst`` update was needed because this slice changed backlog/planning bookkeeping only;
  it did not change runtime behavior, public APIs, settings, endpoint semantics, examples, or user-facing Sphinx docs.
- Compatibility: no protocol behavior, models, migrations, endpoint URLs, settings, templates, tests, or generated docs
  were changed. The new backlog items distinguish real gaps from intentional non-goals so future implementation slices
  can preserve django-indieweb's host-owned storage and rendering boundaries.
- Follow-up risks: the backlog intentionally does not propose copying Indiekit's all-in-one content-store, publication
  preset, syndicator, password-auth, Webmention.io dashboard, WebSub hub, or Microsub reader architecture into core.
  Future implementation slices still need to choose exact URL names and compatibility modes for IndieAuth metadata,
  token introspection, Micropub extension queries, and media listing/deletion hooks.
- Validation: ``git diff --check`` (passed). Final staging/status checks are recorded in the implementer report.

### Harden WebSub subscriber denial, lease maintenance, and delivery diagnostics

- Added ``hub.mode=denied`` callback handling for tokenized WebSub subscriber verification ``GET`` requests. Denials
  validate the exact topic URL, record bounded ``hub.reason`` diagnostics, clear pending state, and return
  ``204 No Content`` when accepted. Initial subscribe denials move rows to ``denied``; active renewal denials preserve
  the current active lease and secret while dropping staged renewal state; unsubscribe denials restore the row to
  ``active`` so deliveries can continue.
- Added denial diagnostics on ``WebSubSubscription`` plus metadata-only ``WebSubDeliveryAttempt`` history rows for
  recorded delivery attempts. The delivery history stores received time, content type, byte size, SHA-256 digest,
  signature algorithm, status code, and bounded error text, but never raw hub delivery bodies or parsed feed content.
- Added read-only lease/operator workflows: ``get_websub_expired_subscriptions()``,
  ``get_websub_renewal_candidates()``, ``summarize_websub_leases()``, and
  ``python manage.py websub_subscriptions``. These list expired subscriptions and renewal candidates without background
  jobs or hidden hub network calls.
- Review follow-up: kept inbound denial reasons separate from outbound request diagnostics, tightened lease-helper
  typing and reuse, removed tautological summary fields, documented delivery-attempt retention expectations, documented
  that renewal candidates include expired subscriptions, and made delivery-attempt admin rows non-editable while still
  allowing operator deletion for retention.
- Backlog: added the bundled WebSub follow-up item to ``BACKLOG.md`` before implementation, then removed it after
  completion.
- Documentation: updated WebSub, API, configuration, and concepts docs. No generated docs under ``docs/_build`` were
  edited or staged.
- Changelog: updated ``docs/changelog.rst`` with Unreleased notes for denial handling, delivery-attempt history,
  lease-inspection helpers, and the read-only management command.
- Compatibility: publisher-side WebSub helpers and ``notify_websub`` semantics remain backward-compatible. Subscriber
  callback URLs, CSRF exemption, CORS exclusion, rate-limit key behavior, signed delivery validation, and staged-secret
  renewal semantics are preserved. Intentional additions are one migration, denial fields on ``WebSubSubscription``,
  the ``WebSubDeliveryAttempt`` model/admin, lease helper APIs, and the ``websub_subscriptions`` command.
- Follow-up risks: lease renewal remains intentionally host/operator-owned; django-indieweb still does not provide a
  hub service, automatic discovery, background scheduler, feed parser, content persistence, or raw delivery archive.
- Validation: ``uv run pytest tests/test_websub_subscriber.py -q --no-cov`` (35 passed),
  ``uv run pytest tests/test_websub.py tests/test_websub_templatetags.py tests/test_notify_websub_command.py -q
  --no-cov`` (22 passed), ``uv run pytest tests/test_cors.py tests/test_rate_limiting.py -q --no-cov`` (36 passed),
  ``DJANGO_SETTINGS_MODULE=tests.settings uv run python -m django makemigrations indieweb --check --dry-run`` (no
  changes), ``uv run ruff check .`` (passed), ``uv run ruff format . --check`` (87 files already formatted), and
  ``uv run mypy`` (no issues). Full final gate results are recorded in the implementer report.

### Add WebSub subscriber callback support

- Added ``WebSubSubscription`` persistence for host-level subscriber state keyed by hub URL, topic URL, and an
  unguessable callback token. The model tracks pending verification mode, requested/confirmed lease seconds, lease
  expiration, optional ``hub.secret`` material, request diagnostics, latest delivery metadata, and timestamps.
- Added ``request_websub_subscription()`` for explicit subscribe/unsubscribe requests using WebSub form fields
  ``hub.mode``, ``hub.callback``, ``hub.topic``, optional ``hub.lease_seconds``, and optional ``hub.secret``. Hub
  network failures and non-2xx responses are captured in the result and on the subscription row.
- Review follow-up: active subscription renewals now remain ``active`` while verification is pending, preserve existing
  lease metadata on renewal request failure, and keep the active ``hub.secret`` in place until a renewal with a new
  secret is verified. Rejected or failed renewal requests restore the previous pending-secret state. Renewals that omit
  ``secret`` clear any stale staged secret, and ``secret=""`` can stage removal of the active secret after verification.
  Overlong secrets are rejected before a subscription row or hub request is created.
- Review follow-up: malformed WebSub delivery size/content-type settings are logged and fall back to the documented
  defaults instead of raising from the callback path; docs now call out that hub/topic URL validation is syntactic and
  host applications should apply their own allowlist for user-influenced hub URLs.
- Added the CSRF-exempt ``/indieweb/websub/<token>/`` subscriber callback. Verification ``GET`` requests echo
  ``hub.challenge`` only for matching pending subscribe/unsubscribe rows, record hub lease metadata for confirmed
  subscribes, and mark confirmed unsubscribes as unsubscribed. Delivery ``POST`` requests require active subscriptions,
  enforce delivery size/content-type settings, validate HMAC signatures when a secret is stored, record delivery
  metadata, and optionally call ``INDIEWEB_WEBSUB_DELIVERY_HOOK`` without parsing or storing feed content.
- Backlog: removed the completed WebSub subscriber callback item from ``BACKLOG.md``.
- Documentation: updated WebSub, API, configuration, concepts, README, and index docs. No generated docs under
  ``docs/_build`` were edited or staged.
- Changelog: updated ``docs/changelog.rst`` with Unreleased notes for the new model/migration, callback endpoint,
  settings, helper API, signed delivery validation, CSRF/CORS/rate-limit behavior, and host-hook contract.
- Compatibility: existing publisher-side WebSub helpers and ``notify_websub`` command semantics remain
  backward-compatible. Intentional additions are one model/migration, one tokenized callback URL, subscriber helper
  APIs, subscriber settings, and the optional ``websub_callback`` rate-limit key. No WebSub hub service, automatic
  discovery, background lease renewal, or host content-storage semantics were added.
- Follow-up risks: lease renewal/cleanup workflows and richer delivery processing remain host-owned or future slices;
  the first callback slice records only latest delivery diagnostics rather than keeping a delivery history table.
- Validation: ``uv run pytest tests/test_websub.py tests/test_websub_templatetags.py tests/test_notify_websub_command.py
  -q --no-cov`` (22 passed), ``uv run pytest tests/test_websub_subscriber.py -q --no-cov`` (16 passed),
  ``uv run pytest tests/test_cors.py tests/test_rate_limiting.py -q --no-cov`` (36 passed),
  ``DJANGO_SETTINGS_MODULE=tests.settings uv run python -m django makemigrations indieweb --check --dry-run`` (no
  changes), ``uv run ruff check .`` (passed), ``uv run ruff format . --check`` (85 files already formatted),
  ``uv run mypy`` (no issues), ``uv run sphinx-build -W -b html docs docs/_build/html`` (passed), plus the full final
  gate results recorded in the implementer report.

### Support Micropub event and RSVP post types

- Expanded the default ``MicropubContentHandler.get_config()`` ``post-types`` advertisement with ``event`` and
  ``rsvp`` shapes. RSVP is advertised as a separate post type because clients commonly expose RSVP as its own create
  mode, while the wire format remains handler-owned h-entry properties.
- Expanded form-encoded create parsing to forward event properties ``summary``, ``description``, ``start``, ``end``,
  and ``url`` plus RSVP ``rsvp`` as normalized property arrays. Existing common h-entry properties still pass through,
  including h-entry-style ``content`` on event-like posts.
- Preserved JSON create pass-through, including ``type: ["h-event"]`` payloads and nested Microformats2 objects, and
  did not add event/RSVP models, templates, calendar feeds, timezone normalization, Webmention RSVP display, or host
  storage semantics.
- Backlog: removed the completed Micropub event/RSVP item from ``BACKLOG.md``.
- Documentation: updated Micropub, API, concepts, README/index feature language, and changelog docs. No generated docs
  under ``docs/_build`` were edited or staged.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased Micropub event/RSVP note.
- Compatibility: existing note/article/photo/reply/bookmark/like/repost behavior, JSON create behavior, media uploads,
  source query, update/delete/undelete, token scopes, CORS, rate limiting, models, and endpoint URLs remain unchanged.
- Follow-up risks: host applications still need explicit storage/rendering policies for event and RSVP semantics.
- Validation: ``uv run pytest tests/test_micropub_create.py tests/test_micropub_endpoint.py -q --no-cov`` (113 passed),
  ``uv run ruff check .`` (passed), ``uv run ruff format . --check`` (85 files already formatted), ``uv run mypy`` (no
  issues), ``uv run sphinx-build -W -b html docs docs/_build/html`` (passed), plus the full final gate results recorded
  in the implementer report.

### Refresh product backlog planning

- Refilled the now-empty Priority 4 product/protocol backlog with two concrete next slices: WebSub subscriber callback
  support and Micropub event/RSVP post types. The WebSub item is explicitly a staged subscriber design and
  implementation slice, not a publisher helper change or hub-service implementation.
- Review follow-up: split the WebSub subscriber item under its own WebSub backlog subheading and tightened event
  vocabulary wording around ``h-event`` ``summary``/``description`` versus h-entry ``content`` forwarding.
- Tightened docs so completed publisher-side WebSub support and common Micropub post-type advertisement are described as
  available, while subscriber callbacks, hub roles, and event/RSVP Micropub support remain future backlog work.
- Backlog: added future items only. No completed product implementation item was removed from ``BACKLOG.md`` in this
  slice; this ``DONE.md`` entry records the completed roadmap/backlog reset task itself.
- Documentation: updated Concepts, Micropub, and WebSub docs. No generated docs under ``docs/_build`` were edited or
  staged.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased documentation/planning note.
- Compatibility: no runtime code, models, migrations, endpoint URLs, settings, templates, public APIs, endpoint
  semantics, or protocol behavior changed.
- Validation: ``uv run ruff check .`` (passed), ``uv run ruff format . --check`` (82 files already formatted),
  ``uv run sphinx-build -W -b html docs docs/_build/html`` (passed), ``git ls-files docs/_build --modified --others
  --exclude-standard`` (no output), ``git diff --check`` (passed), and final staged checks are recorded in the
  implementer report for this slice.

### Add WebSub support

- Added publisher-side WebSub support, which is the WebSub role appropriate for this reusable Django app because host
  projects own the topic resources and feeds. The package now exposes typed helpers in ``indieweb.websub`` for validated
  hub configuration, ``rel=hub``/``rel=self`` discovery links, HTTP ``Link`` headers, and explicit hub notifications.
- Added ``websub_link_tags`` so templates can render WebSub discovery links for host-owned topic pages or feeds.
- Added ``notify_websub`` as an operator/deployment command for explicit topic-change notifications. Notifications use
  the WebSub publisher form fields ``hub.mode=publish`` and ``hub.url=<topic>`` and return/report per-hub results
  without raising for network failures or non-2xx hub responses.
- Review follow-up: added a direct empty-hub regression test, short-circuited ``notify_hubs()`` before opening an HTTP
  client when no hubs are configured, and documented that injected clients are trusted to control their own redirect
  policy.
- Backlog: removed the completed ``Add WebSub support`` Priority 4 item from ``BACKLOG.md``. This slice intentionally
  does not add a WebSub hub service, subscriber callback endpoint, models, migrations, lease tracking, signature
  validation, or automatic network calls.
- Documentation: added ``docs/websub.rst`` and updated API, configuration, module, index, README, concepts, Micropub,
  and management/template-tag documentation. No generated docs under ``docs/_build`` were edited or staged.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased WebSub publisher-support note.
- Compatibility: no existing IndieAuth, Micropub, media, Webmention, token, CORS, rate-limit, template, model,
  migration, endpoint URL, or endpoint semantic behavior changed. Network calls happen only when a host explicitly
  calls ``notify_hubs()`` or runs ``notify_websub``.
- Validation: ``uv run pytest tests/test_websub.py tests/test_websub_templatetags.py tests/test_notify_websub_command.py
  -q --no-cov`` (22 passed), ``DJANGO_SETTINGS_MODULE=tests.settings uv run python -m django makemigrations indieweb
  --check --dry-run`` (no changes), ``uv run ruff check .`` (passed), ``uv run ruff format . --check`` (82 files
  already formatted), ``uv run mypy`` (no issues), ``uv run pytest`` (730 passed; required 88.0%, total 89.80%),
  ``uv run sphinx-build -W -b html docs docs/_build/html`` (passed), ``uv run prek run --all-files`` (passed),
  ``git ls-files docs/_build --modified --others --exclude-standard`` (no output), and ``git diff --check`` (passed).

### Support additional Micropub post types

- Expanded the default ``MicropubContentHandler.get_config()`` ``post-types`` list to advertise note, article, photo,
  reply, bookmark, like, and repost shapes while keeping the existing handler contract intact.
- Expanded form-encoded create parsing so ``bookmark-of``, ``like-of``, ``repost-of``, URL-valued ``audio``, and
  URL-valued ``video`` properties are forwarded as normalized property arrays to the configured handler. JSON create,
  source query, update/delete/undelete actions, direct media upload, and multipart ``photo`` upload behavior are
  preserved.
- Backlog: removed the completed ``Support additional Micropub post types`` Priority 4 item from ``BACKLOG.md``.
- Documentation: updated Micropub and API docs with the advertised post types and forwarded h-entry properties. No
  generated docs under ``docs/_build`` were edited or staged.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased Micropub post-type note.
- Compatibility: no host storage semantics were added for these post types; host applications continue to decide how
  their configured handler persists the forwarded properties. No models, migrations, endpoint URLs, token scopes, media
  storage rules, CORS behavior, or rate-limit behavior changed.
- Validation: ``uv run pytest tests/test_micropub_create.py tests/test_micropub_endpoint.py tests/test_micropub_media.py
  tests/test_micropub_source.py -q --no-cov`` (157 passed), ``uv run ruff check .`` (passed),
  ``uv run ruff format . --check`` (82 files already formatted), ``uv run mypy`` (no issues), ``uv run pytest`` (730
  passed; required 88.0%, total 89.80%), ``uv run sphinx-build -W -b html docs docs/_build/html`` (passed),
  ``uv run prek run --all-files`` (passed), and ``git diff --check`` (passed).

### Add a `just loc` line-counting workflow

- Added ``src/indieweb/loc.py`` and exposed it through the ``count-lines-of-code`` project script, so
  ``uv run count-lines-of-code`` works from this package without importing from the sibling ``kptncook`` checkout.
  The command prefers ``cloc`` when it is installed and otherwise falls back to a package-local Python counter over
  tracked text files. Both paths print language, repository-area, and directory summaries.
- Added the ``just loc`` recipe as the stable developer workflow entry point.
- Added focused tests for the package-local fallback, ``cloc`` CSV aggregation, path bucketing, and subprocess error
  handling.
- Review follow-up: tightened generated-directory exclusion matching for nested single-name directories, made equal
  line/file-count sorting deterministic by name, and documented that the ``cloc`` summary parser intentionally keeps
  the ``SUM`` row supplied by ``cloc``.
- Backlog: removed the completed ``just loc`` Priority 3 tooling item from ``BACKLOG.md``.
- Documentation: documented ``just loc`` in ``docs/development.rst`` and the development command summary. No generated
  docs under ``docs/_build`` were edited or staged.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased developer-tooling note for the new line-count workflow.
- Compatibility: no production runtime behavior, dependencies, migrations, models, settings, templates, endpoint URLs,
  endpoint semantics, or public APIs changed. The new module is only exposed as a developer console script.
- Follow-up: no follow-up remains for the line-count workflow. ``uv lock`` confirmed the project metadata remained
  resolvable; adding the script did not require a lockfile content change.
- Validation: ``uv lock`` (resolved 74 packages), ``uv run ruff format src/indieweb/loc.py tests/test_loc.py`` (2 files
  reformatted), ``just loc`` (passed; used the installed ``cloc`` path and printed language, area, and directory
  tables), ``uv run count-lines-of-code`` (passed with the same output shape),
  ``uv run pytest tests/test_loc.py -q --no-cov`` (7 passed), ``uv run ruff check .`` (passed),
  ``uv run ruff format . --check`` (76 files already formatted), ``uv run mypy`` (no issues),
  ``uv run pytest`` (703 passed; required 88.0%, total 89.52%),
  ``uv run sphinx-build -W -b html docs docs/_build/html`` (passed), ``uv run prek run --all-files`` (passed),
  ``git ls-files docs/_build --modified --others --exclude-standard`` (no output), and ``git diff --check`` (passed).

### Evaluate local, gitignored agent session summaries

- Decided not to add an automated hook or committed script for Codex or Claude Code session summaries. Raw transcripts,
  prompts, command output, and generated summaries can contain secrets or unrelated private context, so scraping or
  storing them automatically from a tracked workflow would be too risky by default.
- Reserved private local paths in ``.gitignore`` for optional user-authored summaries or transcript exports:
  ``.agent-summaries/``, ``.agent-transcripts/``, ``codex-session-*.md``, and ``claude-session-*.md``.
- Documented the policy in ``AGENTS.md`` and ``CLAUDE.md``: local session material stays untracked, hooks must not
  scrape transcripts into tracked files by default, and only concise reviewed repo-specific guidance should be promoted
  into tracked documentation.
- Backlog: removed the completed evaluation item from ``BACKLOG.md``. The separate ``Add a curated agent learnings
  file if repeated repo-specific mistakes emerge`` item remains open because this evaluation did not identify reviewed
  repo-specific learnings that should be committed now.
- Documentation: updated repository agent guidance only. No raw transcripts, prompts, command output, generated
  summaries, or private session material were added.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased note because this changes the documented developer-agent
  workflow and gitignore policy.
- Compatibility: no production runtime behavior, dependencies, migrations, models, settings, templates, endpoint URLs,
  endpoint semantics, public APIs, or package metadata changed for this slice.
- Follow-up: keep the curated learnings backlog item open and use it only for concise, reviewed guidance if repeated
  repo-specific mistakes appear.
- Validation: ``rg -n "agent|summary|session|codex|claude|transcript|learnings" .gitignore AGENTS.md CLAUDE.md
  BACKLOG.md DONE.md docs README.rst CONTRIBUTING.rst`` (confirmed the prior state and final policy locations),
  ``uv run ruff check .`` (passed), ``uv run ruff format . --check`` (76 files already formatted),
  ``uv run mypy`` (no issues), ``uv run pytest`` (703 passed; required 88.0%, total 89.52%),
  ``uv run sphinx-build -W -b html docs docs/_build/html`` (passed), ``uv run prek run --all-files`` (passed),
  ``git ls-files docs/_build --modified --others --exclude-standard`` (no output), and ``git diff --check`` (passed).

### Remove the django-model-utils runtime dependency safely

- Replaced the historical ``model_utils.fields.AutoCreatedField`` and ``AutoLastModifiedField`` usages in
  ``src/indieweb/migrations/0001_initial.py`` with Django-native ``models.DateTimeField`` definitions using the same
  ``default=django.utils.timezone.now``, ``editable=False``, and verbose-name arguments those fields deconstructed to.
  The existing ``0005`` migration still transitions ``Auth`` and ``Token`` timestamp state to
  ``auto_now_add=True``/``auto_now=True``, matching the current models.
- Removed ``django-model-utils`` from ``pyproject.toml`` runtime dependencies and refreshed ``uv.lock`` so the package
  entry and ``django-indieweb`` dependency metadata no longer include it. ``uv sync`` removed
  ``django-model-utils==5.0.0`` from the local environment.
- Backlog: removed the completed dependency-cleanup item from ``BACKLOG.md``.
- Documentation: removed the stale ``model_utils`` autodoc mock from ``docs/conf.py`` and removed
  ``django-model-utils`` from the ``CLAUDE.md`` key-dependencies list. No generated docs under ``docs/_build`` were
  edited or staged.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased dependency note for removing
  ``django-model-utils`` after replacing the historical migration field references with Django-native fields.
- Compatibility: no production runtime behavior, models, endpoint URLs, templates, settings, public APIs, endpoint
  semantics, or current migration behavior changed. The migration edit preserves the historical initial schema shape
  while removing the import-time dependency on ``model_utils`` for fresh installs.
- Follow-up: no follow-up remains for this dependency-removal slice. The unrelated ``just loc`` backlog item remains
  open.
- Validation: ``uv lock`` (resolved 74 packages; removed ``django-model-utils v5.0.0``), ``uv sync`` (removed
  ``django-model-utils==5.0.0`` from the local environment),
  ``uv run python - <<'PY' ... importlib.util.find_spec('model_utils') ... PY`` (printed ``None``), the
  ``DJANGO_SETTINGS_MODULE=tests.settings`` migration import proof with ``django.setup()`` and
  ``import_module('indieweb.migrations.0001_initial')`` (printed ``Migration``),
  ``DJANGO_SETTINGS_MODULE=tests.settings uv run python -m django makemigrations indieweb --check --dry-run`` (no
  changes), ``DJANGO_SETTINGS_MODULE=tests.settings uv run python -m django migrate --database default --run-syncdb
  --noinput --verbosity 1`` (fresh in-memory SQLite migration application passed through
  ``indieweb.0015_webmention_outbound_target``), ``uv run ruff check .`` (passed),
  ``uv run ruff format . --check`` (74 files already formatted), ``uv run mypy`` (no issues),
  ``uv run pytest`` (696 passed; required 88.0%, total 89.34%),
  ``uv run sphinx-build -W -b html docs docs/_build/html`` (passed), ``uv run prek run --all-files`` (passed),
  ``git ls-files docs/_build --modified --others --exclude-standard`` (no output), and ``git diff --check`` (passed).

### Pin Django to a supported version range and test supported Django versions

- Pinned the runtime Django dependency to ``Django>=5.2.13,<6.1`` and added Django 5.2/6.0 framework classifiers so
  the package policy names the currently supported stable Django series instead of allowing future untested major/minor
  releases.
- Verified the policy against official Django documentation on 2026-05-03: Django 5.2 LTS supports Python 3.10, 3.11,
  3.12, 3.13, and 3.14; Django 6.0 supports Python 3.12, 3.13, and 3.14; Django 4.2 is listed as an unsupported
  previous release after extended support ended on April 7, 2026.
- Replaced the broad tox Python-only envlist with explicit ``py310-django52``, ``py311-django52``,
  ``py312-django52``, ``py313-django52``, ``py314-django52``, ``py312-django60``, ``py313-django60``, and
  ``py314-django60`` environments. Each tox env constrains Django to the intended series and prints the active Python
  and Django versions before running ``pytest`` inside tox's own virtualenv, preserving the configured pytest-cov
  coverage gate from ``pyproject.toml``.
- Review follow-up: tightened the Django 6.0 tox floor to ``Django>=6.0.4,<6.1`` to mirror the explicit Django 5.2
  patch floor, simplified the shared tox description, and documented that tox's explicit test dependencies must stay
  aligned with the ``pyproject.toml`` dev group.
- Updated GitHub Actions to run each supported tox environment with the matching ``actions/setup-python`` version,
  including Python 3.14 rows for both supported Django series.
- Backlog: removed the completed Django support-matrix item from ``BACKLOG.md``.
- Documentation: updated ``docs/development.rst``, ``CONTRIBUTING.rst``, ``README.rst``, and ``CLAUDE.md`` with the
  supported Python/Django matrix and tox guidance. No generated docs under ``docs/_build`` were edited or staged.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased support-policy/tooling note.
- Compatibility: no production behavior, migrations, models, settings, templates, endpoint URLs, endpoint semantics,
  runtime features, or public APIs changed. Dependency changes were limited to the Django support-policy range and
  lockfile metadata.
- Follow-up: full Python 3.10, 3.11, and 3.12 matrix coverage is expected to run on GitHub Actions because those
  interpreters were not installed locally. Local tox validation covered Python 3.13 and Python 3.14 across both
  supported Django series.
- Validation: ``uv lock`` (resolved 75 packages), ``uv run tox -e py313-django52,py313-django60`` (both passed; each
  printed Python 3.13.12 with Django 5.2.13 or 6.0.4; 696 passed; required 88.0%, total 89.34%),
  ``uv run tox -e py314-django52,py314-django60`` (both passed; each printed Python 3.14.4 with Django 5.2.13 or
  6.0.4; 696 passed; required 88.0%, total 89.34%), ``uv run ruff check .`` (passed),
  ``uv run ruff format . --check`` (74 files already formatted), ``uv run mypy`` (no issues), ``uv run pytest``
  (696 passed; required 88.0%, total 89.34%), ``uv run sphinx-build -W -b html docs docs/_build/html`` (passed),
  ``uv run prek run --all-files`` (passed, including YAML/TOML validation), ``git ls-files docs/_build --modified
  --others --exclude-standard`` (no output), ``git diff --check`` (passed), review follow-up
  ``uv run tox list`` (listed all eight supported envs), ``uv run tox -e py313-django60,py314-django60`` (both passed;
  printed Django 6.0.4), ``uv run prek run --all-files`` (passed), and ``git diff --check`` (passed).

### Add a GitHub Actions workflow for pull requests and pushes to develop

- Added ``.github/workflows/ci.yml`` with pull request and push triggers scoped to ``develop`` plus concurrency
  cancellation for superseded runs on the same ref.
- CI now has a tox matrix job for the existing ``py310``, ``py311``, ``py312``, and ``py313`` tox environments using
  matching ``actions/setup-python`` versions and ``uv run tox -e <env>``. The tox command delegates to the existing
  ``uv run pytest`` path, so the configured pytest-cov coverage gate remains enforced in CI.
- Added a Python 3.13 quality/docs job for ``uv run mypy``, ``uv run ruff check .``,
  ``uv run ruff format . --check``, ``uv run prek run --all-files``, and
  ``uv run sphinx-build -W -b html docs docs/_build/html``.
- Backlog: removed the completed GitHub Actions workflow item from ``BACKLOG.md``.
- Documentation: updated ``docs/development.rst`` and ``CONTRIBUTING.rst`` with a concise CI note for the PR/develop
  workflow. No generated docs under ``docs/_build`` were edited or staged.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased developer-tooling note because CI changes the project
  workflow.
- Compatibility: no production behavior, dependencies, migrations, models, settings, templates, endpoint URLs, endpoint
  semantics, runtime feature behavior, or public APIs changed.
- Follow-up: full Python 3.10-3.13 tox coverage is expected to run on GitHub Actions. Locally, only Python 3.13 was
  available on PATH, so the local tox validation covered ``py313`` and did not run ``py310``, ``py311``, or ``py312``.
  The remaining Priority 3 tooling slices are the Django support matrix, ``just loc`` workflow, and safe
  ``django-model-utils`` dependency cleanup.
- Validation: ``uv run ruff check .`` (passed), ``uv run ruff format . --check`` (74 files already formatted),
  ``uv run mypy`` (no issues), ``uv run pytest`` (696 passed; required 88.0%, total 89.34%),
  ``uv run sphinx-build -W -b html docs docs/_build/html`` (passed), ``uv run prek run --all-files`` (passed,
  including YAML validation), ``uv run tox -e py313`` (passed; 696 passed; required 88.0%, total 89.34%),
  ``git diff --check`` (passed), and ``git ls-files docs/_build --modified --others --exclude-standard``
  (no output).

### Add a coverage gate

- Added pytest-cov coverage collection to the default ``uv run pytest`` workflow with ``--cov=indieweb`` and
  ``--cov-report=term-missing`` while keeping the existing coverage source, omit, and exclude configuration.
- Measured the current full-suite baseline with ``uv run pytest --cov=indieweb --cov-report=term-missing``: 696 tests
  passed with 89% total coverage over ``src/indieweb``. Configured ``fail_under = 88`` as a conservative floor based on
  that baseline so harmless local rounding/noise should not fail the suite.
- Backlog: removed the completed coverage-gate item from ``BACKLOG.md``.
- Documentation: updated ``AGENTS.md``, ``CLAUDE.md``, ``docs/development.rst``, ``CONTRIBUTING.rst``, and
  ``README.rst`` so the standard test workflow and HTML coverage-report command match the enforced gate. No generated
  docs under ``docs/_build`` were edited or staged.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased developer-tooling note because the default test workflow
  now enforces coverage.
- Compatibility: no production behavior, dependencies, migrations, models, settings, templates, endpoint URLs, endpoint
  semantics, runtime feature behavior, or public APIs changed.
- Follow-up: local coverage enforcement is complete; the remaining Priority 3 tooling slices are the CI workflow,
  Django support matrix, ``just loc`` workflow, and safe ``django-model-utils`` dependency cleanup. CI wiring for the
  coverage gate remains part of the separate GitHub Actions backlog item.
- Validation: ``uv run pytest --cov=indieweb --cov-report=term-missing`` measured the baseline (696 passed, 89%
  total coverage), ``uv run pytest`` enforced the configured gate (696 passed; required 88.0%, total 89.34%),
  ``uv run mypy`` (no issues), ``uv run ruff check .`` (passed), ``uv run ruff format . --check`` (74 files already
  formatted), ``uv run sphinx-build -W -b html docs docs/_build/html`` (passed), and ``git diff --check`` (passed).

### Update Ruff target version to Python 3.10

- Updated ``tool.ruff.target-version`` in ``pyproject.toml`` from ``py39`` to ``py310`` so Ruff's lint and formatting
  rules match the package's declared ``requires-python = ">=3.10"`` compatibility floor.
- Added the explicit ``strict=True`` argument to the fixed-length auth-view ``zip()`` that Ruff now requires under the
  corrected target version.
- Backlog: removed the completed Ruff target-version item from ``BACKLOG.md``.
- Documentation: no project documentation page update was needed because contributor/development docs describe the Ruff
  commands and Python support range without naming the internal Ruff target-version setting. No generated docs under
  ``docs/_build`` were edited or staged.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased developer-tooling note because this changes project
  tooling configuration.
- Compatibility: no dependencies, migrations, models, settings, templates, endpoint URLs, endpoint semantics, runtime
  behavior, or public APIs changed. The single production-code edit is a lint-required explicit ``zip(strict=True)``
  on same-length internal auth-view parameter lists, preserving existing behavior while staying Python 3.10-compatible.
  The change keeps Ruff rewrites compatible with the existing Python 3.10 minimum rather than raising the package
  support floor.
- Follow-up: the remaining Priority 3 tooling slices are the CI workflow, Django support matrix, coverage gate,
  ``just loc`` workflow, and safe ``django-model-utils`` dependency cleanup.
- Validation: ``uv run ruff check .`` (passed), ``uv run ruff format . --check`` (74 files already formatted),
  ``uv run pytest tests/test_auth_endpoint.py -q`` (71 passed), ``uv run mypy`` (no issues), ``uv run pytest`` (696
  passed), ``uv run sphinx-build -W -b html docs docs/_build/html`` (passed), ``git diff --check`` (passed), and
  ``git diff --cached --check`` (passed).

### Convert Webmention template tag legacy TestCase tests to pytest style

- Converted ``tests/test_webmention_templatetags.py`` from a ``django.test.TestCase`` class to pytest fixtures and
  module-level test functions with plain ``assert`` statements.
- Preserved Webmention template-tag coverage for endpoint link tags, ``show_webmentions`` rendering and type filtering,
  nested response display rules, duplicate suppression, nested ordering, top-level-only counts, count ``as`` variables,
  template-specific markup, DEBUG error handling, integer/count template behavior, and the prefetch query-count
  assertion. The former ``subTest`` status loop now uses pytest parametrization.
- This completes the remaining legacy ``TestCase`` cleanup thread from the pytest-standardization work; no legacy
  ``django.test.TestCase`` test files remain after verification.
- Backlog: removed the completed Webmention template-tag conversion item from ``BACKLOG.md``.
- Documentation: no project documentation update was needed because this was a test-only maintenance refactor with no
  behavior, workflow, public API, configuration, or user-facing usage change. No generated docs under ``docs/_build``
  were edited or staged.
- Changelog: no changelog update was needed because no behavior, bug fix, feature, configuration, workflow, or
  user-facing change shipped in this slice.
- Compatibility: no production code, dependencies, migrations, models, settings, templates, endpoint URLs, endpoint
  semantics, template tag behavior, or public APIs changed.
- Follow-up: no remaining test-style cleanup is known for legacy ``django.test.TestCase`` files; the next open tooling
  slices remain the CI, Django support matrix, Ruff target-version, coverage gate, ``just loc``, and dependency cleanup
  items in ``BACKLOG.md``.
- Validation: ``uv run pytest tests/test_webmention_templatetags.py -q`` (28 passed),
  ``uv run pytest tests/test_webmention_templatetags.py tests/test_webmention_models.py -q`` (56 passed),
  ``uv run pytest tests/test_h_card_templatetags.py tests/test_h_card_integration.py
  tests/test_webmention_templatetags.py -q`` (40 passed), ``uv run pytest tests/test_admin.py
  tests/test_profile_admin.py tests/test_admin_json_widget.py tests/test_webmention_sender.py
  tests/test_send_webmentions_command.py tests/test_webmention_templatetags.py -q`` (120 passed),
  ``uv run pytest`` (696 passed), ``uv run mypy`` (no issues), ``uv run ruff check .`` (passed),
  ``uv run ruff format . --check`` (74 files already formatted),
  ``rg "django\.test import TestCase|TestCase\(" tests`` (no matches), ``git diff --check`` (passed), and
  ``git diff --cached --check`` (passed).

## 2026-05-02

### Convert Webmention sender and command legacy TestCase tests to pytest style

- Converted ``tests/test_webmention_sender.py`` and ``tests/test_send_webmentions_command.py`` from
  ``django.test.TestCase`` classes to pytest fixtures and module-level test functions with plain ``assert`` statements.
- Preserved Webmention sender coverage for URL extraction, duplicate handling, endpoint discovery from headers and HTML,
  redirect handling, send success/failure/network errors, bulk send flow, outbound target history writes/updates,
  Vouch propagation, ``record_history=False``, no-endpoint behavior, and Salmention resend current/history/both union
  behavior. The endpoint redirect subtest and success-code loop now use pytest parametrization.
- Preserved ``send_webmentions`` command coverage for invalid source/Vouch URLs, provided/fetched/stdin content,
  fetch failures, dry-run output and no-send behavior, ordinary send summaries, Salmention resend sender calls, Vouch
  pass-through, provenance/no-endpoint output, no-results output, and dry-run union/no-history-write behavior.
- Remaining legacy ``TestCase`` file is ``tests/test_webmention_templatetags.py``; the focused backlog item for that
  follow-up remains in ``BACKLOG.md``.
- Backlog: removed the completed sender/command conversion item from ``BACKLOG.md``.
- Documentation: no project documentation update was needed because this was a test-only maintenance refactor with no
  behavior, workflow, public API, configuration, or user-facing usage change. No generated docs under ``docs/_build``
  were edited or staged.
- Changelog: no changelog update was needed because no behavior, bug fix, feature, configuration, workflow, or
  user-facing change shipped in this slice.
- Compatibility: no production code, dependencies, migrations, models, settings, templates, endpoint URLs, endpoint
  semantics, management-command behavior, sender behavior, or public APIs changed.
- Validation: ``uv run pytest tests/test_webmention_sender.py tests/test_send_webmentions_command.py -q`` (68 passed),
  ``uv run pytest tests/test_webmention_models.py tests/test_webmention_sender.py tests/test_send_webmentions_command.py
  -q`` (96 passed), ``uv run pytest tests/test_admin.py tests/test_profile_admin.py tests/test_admin_json_widget.py
  tests/test_webmention_sender.py tests/test_send_webmentions_command.py -q`` (92 passed), ``uv run pytest`` (694
  passed), ``uv run mypy`` (no issues), ``uv run ruff check .`` (passed), ``uv run ruff format . --check`` (74 files
  already formatted), ``git diff --check`` (passed), and ``git diff --cached --check`` (passed).

### Convert admin legacy TestCase tests to pytest style

- Converted ``tests/test_admin.py`` from ``django.test.TestCase`` classes to pytest fixtures and module-level test
  functions with plain ``assert`` statements.
- Preserved admin coverage for ``Webmention``, ``Token``, and ``Auth`` registration; Webmention changelist columns,
  filters, search, and change view; Token changelist, readonly fields, and no-add permission; and Auth changelist,
  readonly-all-fields behavior, and no-add permission. Explicit ``response.status_code == 200`` assertions now preserve
  the status checks previously implied by ``assertContains``.
- Remaining legacy ``TestCase`` files are ``tests/test_send_webmentions_command.py``,
  ``tests/test_webmention_sender.py``, and ``tests/test_webmention_templatetags.py``. Focused backlog items remain for
  those follow-up slices.
- Backlog: removed the completed admin conversion item from ``BACKLOG.md``.
- Documentation: no project documentation update was needed because this was a test-only maintenance refactor with no
  behavior, workflow, public API, configuration, or user-facing usage change. No generated docs under ``docs/_build``
  were edited or staged.
- Changelog: no changelog update was needed because no behavior, bug fix, feature, configuration, workflow, or
  user-facing change shipped in this slice.
- Compatibility: no production code, dependencies, migrations, models, settings, templates, endpoint URLs, endpoint
  semantics, or public APIs changed.
- Validation: ``uv run pytest tests/test_admin.py tests/test_profile_admin.py tests/test_admin_json_widget.py -q``
  (24 passed), ``uv run pytest tests/test_h_card_extra_classes.py tests/test_h_card_templatetags.py
  tests/test_h_card_integration.py tests/test_profile_admin.py tests/test_admin_json_widget.py tests/test_admin.py -q``
  (40 passed), ``uv run pytest`` (688 passed), ``uv run mypy`` (no issues), ``uv run ruff check .`` (passed),
  ``uv run ruff format . --check`` (74 files already formatted), ``git diff --check`` (passed), and
  ``git diff --cached --check`` (passed).

### Standardize test style on pytest

- Documented pytest function/fixture style as the preferred style for new tests in ``AGENTS.md``, ``CLAUDE.md``, ``CONTRIBUTING.rst``, and ``docs/development.rst``. The guidance explicitly says not to mix ``pytest.mark.parametrize`` into legacy ``django.test.TestCase`` classes and to convert existing legacy files in focused maintenance slices.
- Audited the remaining legacy ``django.test.TestCase`` inventory. Converted the low-risk h-card/profile-admin group to pytest style: ``tests/test_h_card_extra_classes.py``, ``tests/test_h_card_templatetags.py``, ``tests/test_h_card_integration.py``, ``tests/test_profile_admin.py``, and ``tests/test_admin_json_widget.py``. The conversions replaced class ``setUp`` methods with fixtures and Django ``TestCase`` assertions with plain ``assert`` while preserving behavior.
- Remaining legacy ``TestCase`` files are ``tests/test_admin.py``, ``tests/test_send_webmentions_command.py``, ``tests/test_webmention_sender.py``, and ``tests/test_webmention_templatetags.py``. ``tests/test_webmention_processor.py``, ``tests/test_webmention_endpoint.py``, ``tests/test_rate_limiting.py``, and ``tests/test_cors.py`` still import ``unittest.mock`` helpers only; they are not legacy ``TestCase`` files.
- Backlog: removed the completed broad standardization item from ``BACKLOG.md`` and added focused follow-ups for admin tests, Webmention sender/command tests, and Webmention template tag tests.
- Documentation: updated repository instructions, contributor docs, and development docs for pytest preferred style. No generated docs under ``docs/_build`` were edited or staged.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased developer-workflow note for the pytest style guidance and focused conversion.
- Validation: ``uv run pytest tests/test_h_card_extra_classes.py tests/test_h_card_templatetags.py tests/test_h_card_integration.py tests/test_profile_admin.py tests/test_admin_json_widget.py -q`` (26 passed), ``uv run pytest tests/test_cors.py tests/test_rate_limiting.py -q`` (34 passed), ``uv run pytest`` (688 passed), ``uv run mypy`` (no issues), ``uv run ruff check .`` (passed), ``uv run ruff format . --check`` (74 files already formatted), ``uv run sphinx-build -W -b html docs docs/_build/html`` (passed), ``git diff --check`` (passed), and ``git diff --cached --check`` (passed).
- Compatibility: no production code, dependencies, migrations, models, settings, templates, endpoint URLs, endpoint semantics, or public APIs changed.

### Add configurable CORS header support

- Added optional built-in CORS support backed by a package-local ``CorsMixin`` and ``indieweb.cors`` helper. ``INDIEWEB_CORS_ALLOWED_ORIGINS`` is disabled by default, accepts exact origin allowlists or the explicit ``"*"`` allow-all value, and covers the public protocol endpoint keys/classes ``auth``, ``token``, ``micropub``, ``media``, ``webmention``, and ``webmention_status``.
- Allowed origins receive ``Access-Control-Allow-Origin`` on actual endpoint responses without changing the existing status, body, content type, authentication behavior, scope checks, rate limiting, Micropub handler flow, media upload validation/storage, Webmention processing, async enqueueing, token expiration, Salmention behavior, or endpoint URLs. Explicit allow-all without credentials sends ``*``; allow-all with ``INDIEWEB_CORS_ALLOW_CREDENTIALS=True`` echoes the request origin and sends ``Vary: Origin``. Disallowed origins receive no permissive CORS headers.
- Added configured preflight ``OPTIONS`` support with ``204 No Content``, ``Allow``, ``Access-Control-Allow-Methods``, ``Access-Control-Allow-Headers``, optional ``Access-Control-Max-Age``, and optional credentials headers. Preflights short-circuit before rate limiting, token DB lookup/authentication, Micropub handler calls, media storage, Webmention processing, and Webmention enqueue hooks.
- Preserved implementation boundary: CORS is opt-in, browser token-management UI views remain excluded, no dependency was added, no model/schema/migration change was added, endpoint URLs are unchanged, and authentication, authorization, scope, token expiration, PKCE, Vouch, Micropub handler, media upload, Webmention processing, async queue, Salmention, template, model, sender, and rate-limit semantics are unchanged except for configured CORS headers/preflight responses.
- Documentation: updated ``docs/api.rst`` with built-in CORS behavior, endpoint coverage, preflight shape, wildcard/credentials behavior, and token UI exclusion; updated ``docs/configuration.rst`` with ``INDIEWEB_CORS_ALLOWED_ORIGINS``, ``INDIEWEB_CORS_ALLOW_CREDENTIALS``, ``INDIEWEB_CORS_ALLOWED_HEADERS``, ``INDIEWEB_CORS_MAX_AGE``, and deployment-level middleware guidance. No generated docs under ``docs/_build`` were edited or staged.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased entry for optional built-in endpoint CORS support.
- Backlog: removed the completed configurable CORS item from ``BACKLOG.md`` and marked API hardening as having no current items. No follow-up remains for this slice.
- Validation: ``uv run pytest tests/test_cors.py -q`` (24 passed), ``uv run pytest tests/test_rate_limiting.py tests/test_cors.py -q`` (34 passed), ``uv run pytest tests/test_auth_endpoint.py tests/test_token_endpoint.py tests/test_micropub_endpoint.py tests/test_micropub_media.py tests/test_webmention_endpoint.py tests/test_rate_limiting.py tests/test_cors.py -q`` (308 passed), ``uv run pytest`` (688 passed), ``uv run mypy`` (no issues), ``uv run ruff check .`` (passed), ``uv run sphinx-build -W -b html docs docs/_build/html`` (passed), ``DJANGO_SETTINGS_MODULE=tests.settings uv run python -m django makemigrations indieweb --check --dry-run`` (no changes), ``uv build`` (passed), ``uv run prek run --all-files`` (passed after ``ruff format`` reformatted one existing rate-limit log line), and ``git diff --check`` (passed).

### Add configurable rate limiting for IndieWeb endpoints

- Added optional ``INDIEWEB_RATE_LIMITS`` support backed by Django's cache framework. The setting is disabled by default, accepts per-endpoint ``limit``/``window`` mappings, and covers the public protocol endpoint keys ``auth``, ``token``, ``micropub``, ``media``, ``webmention``, and ``webmention_status``.
- Counters are scoped by endpoint key, HTTP method, and the request ``REMOTE_ADDR`` client identity, with the identity hashed before use in cache keys. ``X-Forwarded-For`` is not trusted directly; proxy deployments must arrange a trusted ``REMOTE_ADDR`` before enabling IP-based limits.
- Exceeded configured limits return HTTP ``429`` with plain-text body ``rate limit exceeded`` and include ``Retry-After`` when the cache-backed window reset can be computed. Requests below the limit continue through the existing response paths unchanged.
- Preserved implementation boundary: rate limiting is opt-in, browser token-management UI views are not included, no dependency was added, no model/schema/migration change was added, endpoint URLs are unchanged, and authentication, authorization, scope, token expiration, Micropub handler, media upload, Webmention processing, async enqueueing, Salmention, template, sender, CORS, and global abuse-scoring semantics are unchanged except for configured ``429`` responses.
- Documentation: updated ``docs/api.rst`` with built-in rate-limit behavior and endpoint keys, updated ``docs/configuration.rst`` with ``INDIEWEB_RATE_LIMITS`` configuration, cache/client-identity notes, and removed the stale custom ``TokenView`` rate-limit workaround. No generated docs under ``docs/_build`` were edited or staged.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased entry for optional cache-backed endpoint rate limiting.
- Backlog: removed the completed configurable endpoint rate-limiting item from ``BACKLOG.md``. No follow-up remains for this slice; configurable CORS remains a separate API hardening backlog item.
- Validation: ``uv run pytest tests/test_rate_limiting.py -q`` (10 passed), ``uv run pytest tests/test_token_endpoint.py tests/test_micropub_endpoint.py tests/test_micropub_media.py tests/test_webmention_endpoint.py tests/test_rate_limiting.py -q`` (213 passed), ``uv run ruff check src/indieweb/rate_limit.py src/indieweb/views.py tests/test_rate_limiting.py`` (passed), ``uv run mypy`` (no issues), ``uv run sphinx-build -W -b html docs docs/_build/html`` (passed), ``uv run pytest`` (664 passed), ``uv run ruff check .`` (passed), ``DJANGO_SETTINGS_MODULE=tests.settings uv run python -m django makemigrations indieweb --check --dry-run`` (no changes), ``uv build`` (passed), ``uv run prek run --all-files`` (passed), and ``git diff --check`` (passed).

### Add an explicit management-command workflow for outbound Salmention resends

- Added ``send_webmentions --salmention-resend`` as an opt-in management-command wrapper around ``WebmentionSender.resend_salmentions()``. The default command path remains the ordinary current-link-only ``send_webmentions()`` workflow and still preserves the existing dry-run current-link preview behavior.
- Resend mode resolves content through the existing command path, including caller-provided ``--content`` and stdin via ``--content -``, validates and passes ``--vouch`` through, prints provenance labels for ``current``, ``history``, and ``both`` targets, and displays no-endpoint union targets as visible failures without changing sender semantics.
- Added resend dry-run preview logic that loads ``WebmentionOutboundTarget`` rows for exactly the provided ``source_url``, unions them with current external targets from the latest source content, rediscovers endpoints for display, labels provenance, and does not send Webmentions or write outbound target history.
- Preserved implementation boundary: no sender semantics change, no model schema or migration change, no Salmention setting, and no receive endpoint, processor, async receive, Vouch receive, template, source snapshot, nested response, spam, or ordinary incoming Webmention behavior changes. No follow-up remains for the outbound Salmention management-command workflow itself.
- Documentation: updated ``docs/webmention.rst`` with the implemented command workflow, resend dry-run provenance output, stdin/content/Vouch behavior, and host/operator trigger examples; updated ``docs/configuration.rst`` so Salmention/model notes no longer describe the command wrapper as deferred. No generated docs under ``docs/_build`` were edited or staged.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased entry for ``send_webmentions --salmention-resend`` and noted that default command behavior remains unchanged.
- Backlog: removed the completed management-command workflow item from ``BACKLOG.md``.
- Validation: ``uv run pytest tests/test_send_webmentions_command.py -q`` (16 passed), ``uv run ruff check src/indieweb/management/commands/send_webmentions.py tests/test_send_webmentions_command.py`` (passed), ``uv run pytest tests/test_send_webmentions_command.py tests/test_webmention_sender.py tests/test_webmention_models.py -q`` (90 passed, 5 subtests passed), ``DJANGO_SETTINGS_MODULE=tests.settings uv run python -m django makemigrations indieweb --check --dry-run`` (no changes), ``uv run mypy`` (no issues), ``uv run ruff check .`` (passed), ``uv run pytest`` (654 passed), ``uv run sphinx-build -W -b html docs docs/_build/html`` (passed), ``uv build`` (passed), ``uv run prek run --all-files`` (passed), and ``git diff --check`` (passed).

### Record outbound target history from ordinary Webmention sends and add a Salmention resend sender API

- Updated ``WebmentionSender.send_webmentions()`` with a backwards-compatible ``record_history=True`` parameter. Ordinary sends still select only current external absolute HTTP(S) links, skip relative and same-domain URLs, return the existing per-target delivery shape, and omit ordinary results/history rows when no endpoint is discovered.
- Ordinary delivered attempts now create or refresh ``WebmentionOutboundTarget`` rows keyed by the exact ``source_url`` and ``target_url`` strings used in the send payload. Repeated sends update the existing row while preserving ``first_sent_at`` and refreshing endpoint diagnostics, ``last_sent_at``, latest status/success/error fields, latest Vouch URL, and diagnostic ``last_seen_in_source_at``.
- Added ``WebmentionSender.resend_salmentions(source_url, html_content=None, vouch_url=None)``. The helper fetches content when needed, sends to the exact-source union of current external links and stored historical targets, rediscovers endpoints before delivery, labels results with ``provenance`` as ``current``, ``history``, or ``both``, passes Vouch through, returns visible no-endpoint failures for union targets, and refreshes target history for attempted current and historical targets without marking historical-only targets as currently seen. Post-review refinement preserved existing endpoint diagnostics and avoided advancing sent timestamps when no endpoint is found and no Webmention POST is made.
- Preserved implementation boundary: no ``send_webmentions --salmention-resend`` flag, no management-command behavior/output change, no model schema or migration change, and no receive endpoint, processor, async receive, Vouch receive, template, settings, or incoming Webmention behavior changes.
- Documentation: updated ``docs/webmention.rst`` for ordinary history recording, ``record_history=False``, implemented ``resend_salmentions()``, no-endpoint resend result behavior, and the still-deferred command workflow; updated ``docs/configuration.rst`` so the Salmention/model notes describe sender usage rather than foundation-only storage. No generated docs under ``docs/_build`` were edited or staged.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased entry for ordinary outbound history recording and the new sender resend API, explicitly noting that the management-command resend workflow remains deferred.
- Backlog: removed this completed sender/history item from ``BACKLOG.md`` and kept ``Add an explicit management-command workflow for outbound Salmention resends`` open.
- Validation: ``uv run pytest tests/test_webmention_sender.py -q`` (46 passed, 5 subtests passed), ``uv run pytest tests/test_webmention_models.py tests/test_webmention_sender.py tests/test_send_webmentions_command.py -q`` (83 passed, 5 subtests passed), ``DJANGO_SETTINGS_MODULE=tests.settings uv run python -m django makemigrations indieweb --check --dry-run`` (no changes), ``uv run mypy`` (no issues), ``uv run sphinx-build -W -b html docs docs/_build/html`` (passed), ``uv run ruff check src/indieweb/senders.py tests/test_webmention_sender.py`` (passed after fixing one line-length issue), ``uv run pytest`` (647 passed), ``uv run ruff check .`` (passed), ``uv build`` (passed), ``git diff --check`` (passed), and ``uv run prek run --all-files`` (passed after ``ruff format`` reformatted the sender test file).

### Add outbound Webmention target-history storage

- Added ``WebmentionOutboundTarget`` as a django-indieweb-managed outbound Webmention target-history model, separate from incoming ``Webmention`` rows, receive-side source snapshots, and nested response rows.
- The model stores exact HTTP(S) ``source_url``/``target_url`` strings with a named uniqueness constraint, endpoint diagnostics, first/latest send timestamps, latest status/result/error fields, latest Vouch URL, diagnostic ``last_seen_in_source_at``, and created/modified timestamps. URL variants are preserved as distinct strings; no receive-side canonicalization policy is applied to outbound history keys.
- Added migration ``0015_webmention_outbound_target`` and focused model tests for creation, defaults, HTTP(S) URL validation, exact pair uniqueness, exact-string identity variants, result/timestamp persistence, and string representation.
- Preserved implementation boundary: no ordinary-send history recording, no ``WebmentionSender.resend_salmentions()``, no ``record_history`` parameter, no ``send_webmentions --salmention-resend`` flag, and no sender, command, receive endpoint, processor, async receive, Vouch, template, or Salmention setting behavior changes.
- Documentation: updated ``docs/configuration.rst`` to list seven models and describe the table as schema/storage foundation only; updated ``docs/webmention.rst`` so support status distinguishes available outbound target-history storage from still-deferred sender/command resend workflows. No generated docs under ``docs/_build`` were edited or staged.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased entry for the outbound target-history model/migration and explicitly scoped sender/command resend workflows as deferred.
- Backlog: removed the completed target-history storage item from ``BACKLOG.md`` and kept the sender API/history recording and management-command resend workflow follow-ups open.
- Validation: ``uv run pytest tests/test_webmention_models.py -q`` (28 passed), ``DJANGO_SETTINGS_MODULE=tests.settings uv run python -m django makemigrations indieweb --check --dry-run`` (no changes), ``uv run pytest`` (632 passed), ``uv run mypy`` (no issues), ``uv run ruff check .`` (passed), ``uv run sphinx-build -W -b html docs docs/_build/html`` (passed), ``uv run prek run --all-files`` (passed), ``uv build`` (passed), and ``git diff --check`` (passed).

### Design outbound target tracking for sending Salmentions

- Designed outbound Salmention sending as a hybrid responsibility: django-indieweb should own durable outbound target history for original source URL and target URL pairs, while host applications own the signal that an accepted downstream response has been incorporated into the rendered original permalink and should trigger a resend.
- Documented the future target-history contract: exact absolute HTTP(S) source URL and target URL strings used for delivery, endpoint diagnostics, first/last sent timestamps, latest status/result/error, latest Vouch URL, and diagnostic current-content last-seen tracking. Resend target sets are bounded to freshly extracted current links for the source plus recorded historical targets for that same source.
- Documented the explicit future resend workflow: a `WebmentionSender.resend_salmentions(...)` helper and an optional `send_webmentions --salmention-resend` command mode should resend to the union of current and prior targets after the host app or operator confirms the source permalink was updated. Existing ordinary `WebmentionSender.send_webmentions(...)` and default `send_webmentions` command behavior remain unchanged in this design slice.
- Added focused follow-up backlog items for the outbound target-history model/migration, sender API/history recording, and management-command resend workflow.
- Review follow-up clarified that receive-side source snapshot and nested-response models now support receive-side Salmention comparison/rendering, that `last_seen_in_source_at` is diagnostic rather than the source of current-versus-historical resend provenance, that a future `record_history` sender escape hatch should be preserved, and that old-target import/backfill tooling is not required for the first resend-capable implementation.
- Implementation deferred: no model, migration, sender, command, receive endpoint, processor, async receive, Vouch, or template code changed.
- Documentation: updated `docs/webmention.rst` with the outbound target-tracking and resend-workflow design, and updated `docs/configuration.rst` so the no-setting/model guidance remains accurate. No generated docs under `docs/_build` were edited or staged.
- Changelog: updated `docs/changelog.rst` with the outbound Salmention design/support-status entry.
- Validation: `uv run sphinx-build -W -b html docs docs/_build/html` (passed), `uv run prek run --all-files` (passed), `uv run ruff check .` (passed), and `git diff --check` (passed). Code was not changed, so sender/command tests, full pytest, mypy, and build were not required.

## 2026-05-01

### Expose nested Salmention responses in template queries and rendering

- Updated ``show_webmentions`` to keep querying verified top-level ``Webmention`` rows by target URL while prefetching verified ``WebmentionNestedResponse`` children for those rows. The tag attaches template-ready child lists without per-parent or per-child queries.
- Rendered verified nested children inline under verified parent replies through a child-specific template partial. Child rendering supports reply, like, repost, and mention wording, preserves ordinary top-level templates, and leaves ``webmention_count`` top-level-only.
- Added duplicate-display suppression so a verified direct top-level Webmention to the same target wins over an inline nested child with the same ``identity`` or ``response_url``. When the same child identity is discovered under multiple displayed parents, only the first parent in the existing top-level ordering renders it.
- Review follow-up optimized the unfiltered ``show_webmentions`` path to derive direct top-level source URLs from already materialized rows, keeping the common nested rendering path to two queries while preserving type-agnostic duplicate suppression for filtered views.
- Preserved endpoint, processor, async receive, Vouch, source snapshot, child storage, and outbound Salmention behavior. The outbound target-tracking backlog item remains open.
- Documentation: updated ``docs/webmention.rst`` and ``docs/configuration.rst`` with nested rendering, duplicate suppression, child ordering, and count semantics. No generated docs under ``docs/_build`` were edited or staged.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased nested rendering entry and removed stale wording that described nested rendering as still unsupported.
- Validation: ``uv run pytest tests/test_webmention_templatetags.py tests/test_webmention_models.py -q`` (43 passed, 3 subtests passed), ``uv run pytest tests/test_webmention_templatetags.py tests/test_webmention_processor.py tests/test_webmention_endpoint.py -q`` (165 passed, 3 subtests passed), ``uv run pytest`` (621 passed), ``uv run mypy`` (no issues), ``uv run ruff check .`` (passed), ``uv run sphinx-build -W -b html docs docs/_build/html`` (passed), ``uv run prek run --all-files`` (passed after ``ruff format`` reformatted one file on the first run), ``uv build`` (passed), and ``git diff --check`` (passed).

### Add nested response storage and duplicate comparison for receiving Salmentions

- Added ``WebmentionNestedResponse`` rows related to parent ``Webmention`` submissions, keyed uniquely by parent and stable nested response identity. Child rows store response URL when available, author/content/published/type fields, current status, first/last-seen and verified timestamps, a compact parsed nested ``h-entry`` snapshot, and a parsed snapshot digest.
- Updated ``WebmentionProcessor`` so successful verified parent processing reads the previous ``WebmentionSourceSnapshot`` nested identity set before overwriting it, extracts stable nested ``h-entry`` candidates from the current parsed parent source, upserts current child rows, and marks disappeared children ``missing`` without deleting historical fields. Entries without stable identity are not promoted to durable child rows.
- Review follow-up tightened duplicate child updates so current displayable fields are refreshed consistently with the latest parsed nested snapshot, skipped overlong stable identities that cannot fit the storage field, documented the previous-snapshot comparison hook, and added regression coverage for empty current child fields, all children disappearing, and overlong identities.
- Preserved ordinary Webmention, Vouch, spam, duplicate receive, source snapshot, and async receive semantics. Failed fetches, ``410 Gone``, non-HTML responses, missing target links, Vouch failures, and spam classifications do not create or update child rows from failed source content. Queued receive requests still do not instantiate the processor, fetch, parse, verify Vouch, spam-check, compare snapshots, or write child rows; worker processing through ``process_queued_webmention()`` performs those writes.
- Kept nested response rendering, template exposure, nested-inclusive counts, outbound Salmention sending, and outbound target tracking out of scope. The template rendering and outbound target-tracking backlog items remain open.
- Documentation: updated ``docs/webmention.rst`` with the implemented child persistence/comparison behavior and remaining Salmention gaps; updated ``docs/configuration.rst`` for the model list and no-setting note. No generated docs under ``docs/_build`` were edited or staged.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased nested response storage/comparison entry.
- Validation: ``uv run pytest tests/test_webmention_models.py tests/test_webmention_processor.py tests/test_webmention_endpoint.py -q`` (156 passed), ``uv run pytest`` (611 passed), ``uv run mypy`` (no issues), ``uv run ruff check .`` (passed), ``uv run sphinx-build -W -b html docs docs/_build/html`` (passed), ``uv run prek run --all-files`` (passed), ``uv build`` (passed), ``DJANGO_SETTINGS_MODULE=tests.settings uv run python -m django makemigrations indieweb --check --dry-run`` (no changes), and ``git diff --check`` (passed).

## 2026-04-30

### Add source snapshot persistence for receiving Salmentions

- Added a related ``WebmentionSourceSnapshot`` model for submitted ``Webmention`` rows, with the latest raw source HTML, final fetched source URL, SHA-256 digest, fetch timestamp, normalized parsed parent ``h-entry``, known nested response identities, and created/modified timestamps.
- Updated ``WebmentionProcessor`` so successful verified processing stores or updates the one-to-one source snapshot after source fetch, HTML/content checks, target-link verification, microformats2 parsing, Vouch checks, and spam checks have passed. Duplicate receives update the existing parent row and snapshot row.
- Preserved ordinary Webmention, Vouch, spam, duplicate receive, and async receive semantics. Failure paths do not clear or replace the last successful snapshot, snapshot storage failures do not demote an otherwise verified parent Webmention, Vouch success does not refresh away parsed fields, and queued receive requests still do not instantiate the processor, fetch, parse, spam-check, verify Vouch, or write snapshots.
- Kept full Salmention receiving out of scope: no nested child response rows, no nested comparison, no nested rendering, no outbound Salmention sending, and no Salmention setting were added. The nested response storage/comparison and rendering backlog items remain open.
- Documentation: updated ``docs/webmention.rst`` with implemented snapshot persistence and remaining Salmention gaps; updated ``docs/configuration.rst`` for the no-setting note and model list. No generated docs under ``docs/_build`` were edited or staged.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased source snapshot persistence entry.
- Validation: ``uv run pytest tests/test_webmention_processor.py::TestWebmentionProcessor::test_processor_preserves_verified_status_when_source_snapshot_write_fails tests/test_webmention_processor.py::TestWebmentionProcessor::test_processor_preserves_parsed_fields_after_successful_vouch_verification -q`` (2 passed), ``uv run pytest tests/test_webmention_models.py tests/test_webmention_processor.py tests/test_webmention_endpoint.py -q`` (142 passed), ``uv run pytest`` (597 passed), ``uv run mypy`` (no issues), ``uv run ruff check .`` (passed), ``uv run sphinx-build -W -b html docs docs/_build/html`` (passed), ``uv run prek run --all-files`` (passed), ``uv build`` (passed), and ``git diff --check`` (passed).

### Design persistence for receiving Salmentions

- Designed the receiving-side Salmention persistence/display model against the current Webmention architecture and deliberately deferred schema/protocol implementation. The current `Webmention` row remains the top-level submitted `source_url`/`target_url` notification; future receive support should add a related source snapshot model and a separate related child response model rather than reusing `Webmention` for nested replies.
- Documented the source snapshot contract: store latest raw source HTML, final fetched URL, a content digest, fetch timestamp, normalized parsed parent `h-entry`, and known nested response identities so duplicate receives can compare current source state against previously stored contents.
- Documented the nested response contract: key children by stable nested `h-entry` identity, prefer URL-valued `uid`/`url` and then HTML `id` resolved against the parent source final URL, store content/author/published/type/status/snapshot fields, keep spam/moderation independent, and keep Vouch metadata attached only to the submitted parent Webmention.
- Documented display/query semantics: verified child responses should render inline under their parent Webmention; child displayability depends on the parent remaining verified; direct top-level Webmentions should suppress duplicate inline children for the same response; `show_webmentions` can keep querying verified top-level rows by `target_url` and prefetch verified children; `webmention_count` should keep its current top-level count unless an explicit nested-inclusive API is added.
- Preserved ordinary Webmention behavior: no endpoint, processor, model, migration, template, Vouch, async receive, duplicate receive, or status-response code changed. Future Salmention fetch/parse/compare work remains assigned to `WebmentionProcessor`, worker paths, management commands, or explicit helper APIs outside the queued receive request path.
- Added follow-up backlog items for source snapshot persistence, nested response storage/duplicate comparison, and template query/rendering exposure. The separate outbound Salmention target-tracking design item remains open.
- Documentation: updated `docs/webmention.rst` with the receive-side persistence design and refined `docs/configuration.rst` to point to that design. No `docs/api.rst` update was needed because endpoint/status response shapes did not change. No generated docs under `docs/_build` were updated.
- Changelog: updated `docs/changelog.rst` with an Unreleased receive-side Salmention persistence design entry.
- Validation: `uv run sphinx-build -W -b html docs docs/_build/html`, `uv run prek run --all-files`, `uv run ruff check .`, `git diff --check`, `git diff --cached --check`, and `git diff --cached --stat` passed.

### Evaluate Salmentions support

- Evaluated the Salmention living specification against the current Webmention receive/send architecture and deliberately deferred implementation. Receiving Salmentions requires storing fetched source contents for later comparison, detecting newly nested response ``h-entry`` items on duplicate receives, and representing/displaying nested child responses; the current ``Webmention`` model stores one flattened parsed mention per submitted ``source``/``target`` pair and does not keep source snapshots or nested response identities.
- Sending Salmentions also requires state the current sender layer does not track: the prior outbound target set for an original post and a reliable application signal that a newly accepted downstream response has been incorporated into the original post permalink. The existing ``WebmentionSender`` and ``send_webmentions`` command can explicitly resend ordinary Webmentions for a source URL, but that is not enough to claim Salmention sending support.
- Preserved ordinary Webmention behavior: no endpoint, processor, model, sender, command, Vouch, async receive, duplicate receive, or template code changed.
- Added follow-up backlog items to design receiving-side source snapshot/nested-response persistence and sending-side outbound target tracking/resend workflow before implementing Salmentions.
- Documentation: updated ``docs/webmention.rst`` with the Salmention support status and rationale, and ``docs/configuration.rst`` to state that no Salmention setting exists today. No ``docs/api.rst`` update was needed because endpoint/status response shapes did not change. No generated docs under ``docs/_build`` were updated.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased Salmention support-status entry.
- Validation: ``uv run pytest tests/test_webmention_processor.py tests/test_webmention_endpoint.py -q``, ``uv run pytest tests/test_webmention_sender.py tests/test_send_webmentions_command.py -q``, ``uv run pytest``, ``uv run mypy``, ``uv run ruff check .``, ``uv run sphinx-build -W -b html docs docs/_build/html``, ``uv run prek run --all-files``, ``uv build``, ``git diff --check``, and ``git diff --cached --stat`` passed.

### Add Webmention Vouch trust-policy setting

- Added ``INDIEWEB_WEBMENTION_VOUCH_TRUST_POLICY`` for receiver-side Vouch trust decisions in ``WebmentionProcessor``. The configured callable receives keyword arguments for the ``Webmention`` row, submitted source/target, submitted Vouch URL, and optional final Vouch URL after redirects. It must accept both the submitted URL and final URL for verification to continue.
- Kept ``INDIEWEB_WEBMENTION_VOUCH_TRUSTED_DOMAINS`` as the default/simple policy when no callable is configured. When a callable is configured, it owns URL trust decisions; the built-in domain allowlist is not applied unless the callable chooses to read it.
- Hardened receiver behavior so policy import failures, non-callable policy values, callable exceptions, and required Vouch mode without any trust policy or trusted domains all fail Vouch verification closed. Ordinary Webmentions and optional Vouch storage remain unchanged when Vouch is not required and no trust settings are configured.
- Preserved the async receive boundary: the endpoint still validates and persists optional ``vouch`` metadata and queues the row without importing/calling the trust policy, instantiating ``WebmentionProcessor``, or fetching source/voucher URLs.
- Documentation: updated ``docs/configuration.rst`` and ``docs/webmention.rst`` with the callable contract, precedence, fail-closed behavior, async boundary, and required-mode guidance. No ``docs/api.rst`` update was needed because endpoint/status response shapes did not change. No generated docs under ``docs/_build`` were updated.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased Vouch trust-policy entry.
- Validation: ``uv run pytest tests/test_webmention_processor.py tests/test_webmention_endpoint.py -q``, ``uv run pytest tests/test_webmention_sender.py tests/test_send_webmentions_command.py -q``, ``uv run pytest``, ``uv run mypy``, ``uv run ruff check .``, ``uv run sphinx-build -W -b html docs docs/_build/html``, ``uv run prek run --all-files``, ``uv build``, ``git diff --check``, and ``git diff --cached --stat`` passed.

### Evaluate Webmention vouch support

- Evaluated the IndieWeb Vouch living specification and current Webmention receive/send architecture, and implemented a conservative support slice rather than deferring. The receive endpoint accepts an optional ``vouch`` form parameter, validates it as an HTTP(S) URL, persists it on ``Webmention.vouch_url``, and includes stored Vouch metadata in the status endpoint.
- Preserved the asynchronous receive boundary: queued mode validates and stores submitted Vouch metadata, calls the configured enqueue hook, and returns ``202 Accepted`` without fetching source or voucher URLs or instantiating ``WebmentionProcessor`` in the request path.
- Added processor-owned Vouch verification behind explicit receiver policy. ``INDIEWEB_WEBMENTION_VOUCH_TRUSTED_DOMAINS`` enables verification against the configured Django ``Site`` domain plus approved voucher domains; ``INDIEWEB_WEBMENTION_VOUCH_REQUIRED`` makes missing or unverifiable vouchers fail in processor/worker paths. Failed Vouch checks mark the row ``failed`` without clearing parsed fields.
- Added outgoing opt-in support via ``WebmentionSender.send_webmention(..., vouch=...)``, ``WebmentionSender.send_webmentions(..., vouch_url=...)``, and ``python manage.py send_webmentions --vouch ...``.
- Added focused tests for optional receive-side ``vouch`` validation, async persistence without processing, malformed Vouch rejection before enqueueing, duplicate receives preserving existing Vouch and parsed state, queued helper Vouch propagation, trusted/untrusted/missing Vouch processor behavior, outgoing sender payloads, and command-line ``--vouch`` handling.
- Documentation: updated ``docs/webmention.rst``, ``docs/api.rst``, and ``docs/configuration.rst`` with the support status, receive/send workflows, async behavior, model/status fields, and new settings. No generated docs under ``docs/_build`` were updated.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased Webmention Vouch support entry.
- Validation: ``uv run pytest tests/test_webmention_endpoint.py -q``, ``uv run pytest tests/test_webmention_processor.py tests/test_webmention_endpoint.py -q``, ``uv run pytest tests/test_webmention_sender.py -q``, ``uv run pytest``, ``uv run mypy``, ``uv run ruff check .``, ``uv run sphinx-build -W -b html docs docs/_build/html``, ``uv run prek run --all-files``, ``uv build``, ``git diff --check``, and ``git diff --cached --stat`` passed.

## 2026-04-29

### Make Webmention receiving asynchronous

- Added optional receive-side async queue integration with the ``INDIEWEB_WEBMENTION_ENQUEUE`` setting. When configured, ``POST /indieweb/webmention/`` validates the request, creates or reuses the submitted ``source``/``target`` ``Webmention`` row, calls the configured enqueue hook with the row's primary key, and returns ``202 Accepted`` with a status ``Location`` without fetching the source URL or calling ``WebmentionProcessor.process_webmention()`` in the request path.
- Preserved backwards-compatible synchronous receiving when the enqueue hook is unset: valid requests still call ``WebmentionProcessor`` inline and return ``201 Created`` with the existing status ``Location`` semantics.
- Added ``indieweb.processors.process_queued_webmention(webmention_id)`` so queue workers can load the existing row and run the existing processor behavior, keeping source fetching, target verification, parsing, spam checks, signals, and status transitions inside ``WebmentionProcessor``.
- Added focused tests for queued ``202`` responses, persisted-id enqueueing, duplicate-row reuse without clearing parsed/verified fields, validation failures before enqueueing, processor-not-called behavior in async mode, enqueue failure/misconfiguration handling, and the queued processing helper.
- Documentation: updated ``docs/webmention.rst``, ``docs/api.rst``, and ``docs/configuration.rst`` with the async receive flow, ``INDIEWEB_WEBMENTION_ENQUEUE`` callable contract, queued response semantics, worker helper, synchronous fallback, and fail-closed enqueue errors. No generated docs under ``docs/_build`` were updated.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased async Webmention receiving entry.
- Validation: ``uv run pytest tests/test_webmention_endpoint.py -q``, ``uv run pytest tests/test_webmention_processor.py tests/test_webmention_endpoint.py -q``, ``uv run pytest``, ``uv run mypy``, ``uv run ruff check .``, ``uv run sphinx-build -W -b html docs docs/_build/html``, ``uv run prek run --all-files``, ``uv build``, ``git diff --check``, and ``git diff --cached --stat`` passed.

### Document and test media uploads

- Added a focused end-to-end regression test proving the documented direct media upload flow: a token with ``create media`` uploads an image to ``POST /indieweb/media/``, receives an absolute ``Location`` with an empty ``201`` response body, and then uses that exact URL as the ``photo`` property in a JSON ``POST /indieweb/micropub/`` create request.
- The test captures the configured Micropub handler and asserts ``create_entry()`` receives ``photo: [media_location]`` from the direct media endpoint before the create response returns ``201`` with an absolute ``Location``.
- Documentation: checked ``docs/micropub.rst``, ``docs/api.rst``, ``docs/configuration.rst``, and ``docs/tutorial.rst``. No documentation changes were needed because they already describe the direct media endpoint flow, multipart create uploads, shared upload validation settings, scope distinction, deployment warnings, and error response shapes accurately. No generated docs under ``docs/_build`` were updated.
- Changelog: no changelog update was needed because this slice added regression coverage and backlog bookkeeping only, with no behavior, public API, configuration, or user-facing documentation change.
- Validation: ``uv run pytest tests/test_micropub_media.py -q``, ``uv run pytest tests/test_micropub_create.py tests/test_micropub_media.py -q``, ``uv run pytest``, ``uv run mypy``, ``uv run ruff check .``, ``uv run sphinx-build -W -b html docs docs/_build/html``, ``uv run prek run --all-files``, ``uv build``, and ``git diff --check`` passed.

### Handle multipart file uploads in Micropub form parsing

- Updated `POST /indieweb/micropub/` multipart create parsing so uploaded `photo` file parts are no longer ignored.
- Extracted shared private media upload helpers in `src/indieweb/views.py` so multipart create uploads and the direct `/indieweb/media/` endpoint use the same unguessable storage naming, `INDIEWEB_MEDIA_MAX_UPLOAD_BYTES` size limit, `INDIEWEB_MEDIA_ALLOWED_TYPES` content-type allowlist, Django storage backend, and absolute URL generation.
- Multipart create uploads validate all submitted `photo` files before saving any, and clean up already-saved files if a later storage save fails, so a rejected batch does not leave known partial-upload orphans.
- Preserved URL-valued `photo` form properties and appended stored upload URLs to the same `photo` property list before calling `MicropubContentHandler.create_entry()`. Multiple uploaded `photo` files are supported through `request.FILES.getlist("photo")`.
- Kept scope behavior operation-based: multipart create uploads require `create` or the legacy `post` alias, while direct `/indieweb/media/` uploads continue to require `media`.
- Added focused regression tests for one uploaded photo, multiple uploaded photos, mixed URL-valued and uploaded photos, URL-only photo create behavior, oversized uploads, disallowed content types, storage `OSError`, and create/post scope behavior.
- Documentation: updated `docs/micropub.rst`, `docs/api.rst`, `docs/concepts.rst`, `docs/configuration.rst`, and `docs/tutorial.rst`; checked `README.rst` and `docs/index.rst` and no update was needed because their summaries were already broad enough. No generated docs under `docs/_build` were updated.
- Changelog: updated `docs/changelog.rst` with an Unreleased multipart create upload entry.
- Validation: `uv run pytest tests/test_micropub_media.py -q`, `uv run pytest tests/test_micropub_create.py -q`, `uv run pytest tests/test_micropub_endpoint.py tests/test_micropub_create.py tests/test_micropub_media.py -q`, `uv run pytest`, `uv run mypy`, `uv run ruff check .`, `uv run sphinx-build -W -b html docs docs/_build/html`, `uv run prek run --all-files`, `uv build`, `git diff --check`, and `git diff --cached --stat` passed.

### Add a Micropub media endpoint

- Added `indieweb:media` at `/indieweb/media/` for Micropub media endpoint uploads.
- Reused the existing bearer-token authentication path, including expired-token rejection, inactive-owner rejection, and `INDIEWEB_CLIENT_ID_VALIDATOR` resource-server checks.
- Required the exact `media` scope for uploads, matching common Micropub client practice while keeping create/update/delete scopes separate.
- Accepted `multipart/form-data` requests with a `file` part, rejected uploads larger than `INDIEWEB_MEDIA_MAX_UPLOAD_BYTES` (default 10 MiB), rejected content types outside `INDIEWEB_MEDIA_ALLOWED_TYPES` (default common image/audio/video MIME types), stored accepted uploads through Django's configured storage backend under unguessable `indieweb/media/` keys, and returned `201 Created` with an absolute `Location` header.
- Updated `GET /indieweb/micropub/?q=config` to advertise an absolute `media-endpoint` URL at the view layer unless a custom `MicropubContentHandler.get_config()` implementation already provides one.
- Left multipart files sent directly to `/indieweb/micropub/` as follow-up work; regular Micropub create parsing still ignores uploaded files in this slice.
- Documentation: updated `README.rst`, `CONTRIBUTING.rst`, `docs/api.rst`, `docs/micropub.rst`, `docs/concepts.rst`, `docs/configuration.rst`, `docs/tutorial.rst`, `docs/index.rst`, and `docs/indieauth.rst`; no generated docs under `docs/_build` were updated.
- Changelog: updated `docs/changelog.rst` with an Unreleased media endpoint entry.
- Validation: `uv run pytest tests/test_micropub_media.py -q`, `uv run pytest tests/test_micropub_endpoint.py tests/test_micropub_create.py -q`, `uv run pytest`, `uv run mypy`, `uv run ruff check .`, `uv run sphinx-build -W -b html docs docs/_build/html`, `uv run prek run --all-files`, `uv build`, `git diff --check`, and `git diff --cached --stat` passed.

### Clean up TODO and future-enhancement notes after related changes ship

- Audited current TODO, limitation, unsupported-feature, future-enhancement, and "not yet implemented" notes across `README.rst`, `docs/`, `src/`, `tests/`, and `BACKLOG.md`, excluding generated docs under `docs/_build`.
- Clarified current support-status wording for the remaining Micropub media endpoint/upload gap, built-in rate limiting, and built-in CORS support so those notes map to open backlog work rather than shipped IndieAuth, Micropub, Webmention, or token-management behavior.
- Reworded the Micropub multipart upload inline comment to point at the media endpoint backlog work, and clarified tutorial/example handler `NotImplementedError` stubs as example-specific mappings.
- Updated stale test commentary around create/post scope requirements without changing test behavior.
- Left still-valid future work notes in place for open backlog items: Micropub media endpoint and multipart uploads, WebSub, Webmention vouch, Salmentions, rate limiting, CORS, additional Micropub post types, CI, dependency cleanup, and related tooling items. Also left current Webmention remote author-page fetching limitations in place because they still match implementation behavior.
- Documentation: updated `docs/concepts.rst`, `docs/micropub.rst`, `docs/api.rst`, and `docs/tutorial.rst`; checked `docs/indieauth.rst`, `docs/configuration.rst`, `docs/webmention.rst`, current historical `docs/changelog.rst` entries, `src/indieweb/views.py`, and `src/indieweb/handlers_example.py` in context. No generated docs under `docs/_build` were updated.
- Changelog: updated `docs/changelog.rst` with an Unreleased documentation-cleanup note because current user-facing support/status wording changed.
- Validation: `uv run sphinx-build -W -b html docs docs/_build/html`, `uv run prek run --all-files`, `uv run ruff check .`, `git diff --check`, `uv run pytest`, `uv run mypy`, and `uv build` passed.
- Staging check: `git diff --cached --stat` was reviewed after staging.

### Add Token Revocation UI

- Added an authenticated browser token management page at `indieweb:tokens` (`/indieweb/tokens/`) that lists only the current user's IndieAuth/Micropub access tokens with client, identity, scope, created/modified, expiration, and active/expired metadata while never displaying full bearer token keys.
- Added a CSRF-protected `POST` revoke action at `indieweb:token-revoke` (`/indieweb/tokens/<pk>/revoke/`) that deletes only tokens owned by the logged-in user. Missing or foreign token IDs return `404`, `GET` does not revoke, and deleting a token immediately stops that bearer token from authenticating Micropub requests.
- Added focused pytest coverage in `tests/test_token_management.py` for login redirects, owner-only listing, empty-state rendering, active/expired indicators, owned-token revocation, CSRF enforcement, revoked-token authentication failure, foreign-token protection, and GET safety.
- Documentation: updated `docs/indieauth.rst`, `docs/api.rst`, `docs/configuration.rst`, and `docs/concepts.rst` with the token management workflow, URL, CSRF POST revocation behavior, owner boundary, and distinction from the token endpoint protocol. No generated docs under `docs/_build` were updated.
- Changelog: updated `docs/changelog.rst` with an Unreleased entry for the new browser token management UI.
- Validation: `uv run pytest tests/test_token_endpoint.py tests/test_micropub_endpoint.py -q`, `uv run pytest tests/test_token_management.py -q`, `uv run pytest`, `uv run mypy`, `uv run ruff check .`, `uv run sphinx-build -W -b html docs docs/_build/html`, `uv run prek run --all-files`, `uv build`, `git diff --check`, and `git diff --cached --stat` passed.

### Close H-Card Utility Coverage Gaps and Confirm Support Status

- Added focused pytest coverage for h-card utility behavior in `tests/test_h_card.py`, covering recursive hyphen-to-underscore property normalization, scalar-to-list normalization, nested `adr`/`org` normalization, invalid top-level validation inputs, invalid nested `adr`/`org` list items, first top-level h-card selection, no-h-card parsing, base-URL resolution, and nested parsed `h-adr` property-name normalization.
- Reviewed `src/indieweb/h_card.py`, `src/indieweb/models.py`, `src/indieweb/templatetags/indieweb_tags.py`, and `src/indieweb/templates/indieweb/h-card.html` against the documented h-card support surface; no implementation changes were needed, and the existing consumer tests remained part of targeted validation.
- Documentation: checked `docs/h-card.rst`; no h-card documentation update needed because the support/status wording still matches current behavior.
- Changelog: no changelog update needed because this was test-only coverage and backlog bookkeeping, with no behavior, public API, configuration, or user-facing documentation change.
- Validation: `uv run pytest tests/test_h_card.py -q`, `uv run pytest tests/test_h_card.py tests/test_h_card_extra_classes.py tests/test_h_card_integration.py tests/test_h_card_templatetags.py tests/test_profile_models.py -q`, `uv run sphinx-build -W -b html docs docs/_build/html`, `uv run prek run --all-files`, and `git diff --check` passed.

### Audit IndieWeb Docs for Stale Settings, Commands, and Behavior Notes

- Audited the current development, contributor, README, Sphinx, IndieAuth, Micropub, Webmention, h-card, configuration, backlog, and changelog documentation against the current project workflow and recent endpoint behavior.
- Corrected current workflow guidance to prefer ``just docs`` for local preview and ``uv run sphinx-build -W -b html docs docs/_build/html`` for docs validation; updated ``just docs`` to run the same warning-as-error Sphinx build directly instead of shelling through ``make -C docs``.
- Corrected current contributor workflow notes to use the Markdown backlog/DONE workflow, ``prek`` hooks, local tox matrix validation, and the current docs build command.
- Corrected current behavior summaries and examples so README, index, API, concepts, Micropub, tutorial, and Webmention docs mention source query, update/delete/undelete, current Micropub query support, token expiration fields, PKCE fields, and canonical same-page author h-card URL matching where those summaries had lagged behind the detailed docs.
- No change needed after audit: ``docs/indieauth.rst`` already covered PKCE, ``client_id`` validation, token expiration, scope normalization, token-exchange scope matching, and per-operation Micropub scopes; ``docs/h-card.rst`` already matched current h-card model/template-tag/parser support; the token lifetime and ``INDIEWEB_CLIENT_ID_VALIDATOR`` sections in ``docs/configuration.rst`` already matched current behavior; current limitations in ``docs/concepts.rst`` and ``docs/micropub.rst`` still match open backlog items for token revocation UI, media endpoint/uploads, WebSub, and additional post types.
- Left open: the adjacent h-card utility coverage item and the broader TODO/future-enhancement cleanup item remain in ``BACKLOG.md`` because this slice did not add h-card tests or exhaustively resolve all future-enhancement notes.
- Documentation: updated ``README.rst``, ``CONTRIBUTING.rst``, ``docs/development.rst``, ``docs/index.rst``, ``docs/api.rst``, ``docs/concepts.rst``, ``docs/configuration.rst``, ``docs/micropub.rst``, ``docs/tutorial.rst``, and ``docs/webmention.rst``.
- Changelog: updated ``docs/changelog.rst`` with an Unreleased documentation-audit bullet.
- Validation: ``uv run sphinx-build -W -b html docs docs/_build/html``, ``just docs``, ``uv run prek run --all-files``, ``uv run pytest``, ``uv run mypy``, ``uv run ruff check .``, ``uv build``, and ``git diff --check`` passed.

### Align Webmention Author H-Card URL Matching with Canonical URL Matching

- Updated receive-side Webmention same-page author lookup in `src/indieweb/processors.py` so h-card `url` properties are compared with the existing `_urls_match()` conservative canonical URL policy instead of exact string membership.
- Matching policy: explicit URL-valued `p-author` references and local `rel=author` links resolve against the final fetched source URL, preserve same-document fragment `id` lookup first, then match same-page h-card `u-url` values with the existing target-verification policy. That policy ignores fragments, lowercases scheme and host, treats a leading `www.` hostname as equivalent, treats one trailing slash on non-root paths as equivalent, and compares query parameters independent of order while preserving duplicate key/value pairs. Non-string h-card URL property values are ignored defensively.
- Preserved behavior: unmatched explicit author URL references still fall back to URL-as-name, `rel=author` with no matching h-card can still fall through to a single page-level h-card, multiple page-level h-cards remain ambiguous, relative author/photo URLs continue to resolve against the final fetched source URL after redirects, and local `Profile` overrides still apply after an author is extracted.
- Out of scope: asynchronous Webmention receiving, remote author-page fetching, vouch support, Salmentions, and unrelated endpoint, target-link, redirect, source-removal, spam, or source/target storage behavior remain unchanged.
- Added focused regression tests in `tests/test_webmention_processor.py` for explicit author URL matches across trailing slash, leading `www.`, scheme/host case, ignored-fragment, and query-order variants; `rel=author` using the same canonical h-card URL matching path; malformed non-string h-card URL properties; unmatched URL-as-name fallback; fragment `id` matching; local `Profile` override after canonical h-card matching; and page-level h-card ambiguity behavior.
- Documentation: updated `docs/webmention.rst` with the canonical same-page author h-card matching policy. Checked `docs/api.rst`, `docs/concepts.rst`, and `docs/h-card.rst`; no changes were needed because endpoint/status response shapes, conceptual protocol wording, and local h-card model/template-tag usage did not change.
- Changelog: updated `docs/changelog.rst` with the receive-side author h-card URL matching fix.
- Validation: `uv run pytest tests/test_webmention_processor.py tests/test_webmention_endpoint.py -q`, `uv run pytest`, `uv run mypy`, `uv run ruff check .`, `uv run sphinx-build -W -b html docs docs/_build/html`, `uv run prek run --all-files`, `uv build`, and `git diff --check` passed.

### Complete the Webmention Authorship Fallback Chain

- Added receive-side Webmention authorship fallbacks in `src/indieweb/processors.py` without changing endpoint responses, storage semantics, or network behavior.
- Authorship policy: explicit `h-entry` author data remains highest priority. Nested author `h-card` data is extracted directly; string author URL references are resolved against the final fetched source URL and matched to same-page `h-card` items by URL or same-document fragment id. If no h-card matches an explicit URL-valued author reference, the resolved URL is still used as both author URL and display name for backwards compatibility. When an entry has no explicit author, `rel=author` links are resolved against the final fetched source URL and matched to h-cards already present in the parsed source document. If `rel=author` yields no author, a single unambiguous page-level h-card outside an h-entry is used as fallback; multiple page-level h-cards are treated as ambiguous and no fallback author is guessed.
- Relative author URLs and author photo URLs resolve against the final fetched source URL after redirects, preserving the redirect behavior from the previous slice. Extracted local author URLs still pass through the existing `Profile` override so local profile fields replace parsed author fields.
- Out of scope: asynchronous Webmention receiving, remote author-page fetching, vouch support, Salmentions, and unrelated target-link, endpoint-domain, redirect, source-removal, spam, or source/target storage behavior remain unchanged.
- Follow-up: added a Priority 2 backlog item to align same-page author h-card URL matching with the conservative canonical URL matcher already used for Webmention target verification.
- Added focused regression tests in `tests/test_webmention_processor.py` for relative unmatched author URL fallback, same-page fragment `rel=author`, explicit author precedence over `rel=author` and page-level h-cards, relative `rel=author`, redirected final-URL `rel=author` base handling, single page-level h-card fallback, unresolved `rel=author` falling through to page-level fallback, conservative ambiguous page-level h-card handling, and local `Profile` override through a `rel=author`-extracted local author URL. Existing nested `p-author h-card`, same-page author URL reference, unmatched URL-as-name, redirect, source-removal, and endpoint tests remain covered.
- Documentation: updated `docs/webmention.rst` with the authorship extraction policy and remote-fetch limitation. Checked `docs/api.rst`, `docs/concepts.rst`, and `docs/h-card.rst`; no changes were needed because endpoint/status response shapes, conceptual protocol wording, and local h-card model/template-tag usage did not change.
- Changelog: updated `docs/changelog.rst` with the receive-side authorship fallback improvement.
- Validation: `uv run pytest tests/test_webmention_processor.py tests/test_webmention_endpoint.py -q`, `uv run pytest`, `uv run mypy`, `uv run ruff check .`, `uv run sphinx-build -W -b html docs docs/_build/html`, `uv run prek run --all-files`, `uv build`, and `git diff --check` passed.

### Follow and Test HTTP Redirects in Webmention Receive and Send Paths

- Added shared Webmention HTTP redirect handling in `src/indieweb/http_client.py` with an explicit limit of 5 redirects per request. Redirects are followed only to `http` and `https` URLs after resolving relative `Location` values against the URL that produced the redirect; redirect loops and excessive chains fail through the same bounded limit.
- Receive-side policy: `WebmentionProcessor._fetch_source()` follows bounded redirects when fetching the submitted source URL, while `Webmention.source_url` and `Webmention.target_url` remain the submitted values. The final fetched URL is used as the microformats2 parsing base so relative author/photo URLs resolve against the actual source page. Final `410 Gone`, non-`200`, non-HTML, missing-target-link, unsupported redirect, and excessive-redirect outcomes use the existing failed-state path that clears `verified_at` and preserves parsed fields.
- Send-side policy: `WebmentionSender.discover_endpoint()` follows bounded redirects for both `HEAD` and fallback `GET`; relative `Link` and HTML endpoints discovered after redirects resolve against the final target page URL. `fetch_content()` follows the same bounded redirect policy. `send_webmention()` follows endpoint redirects for `301`, `302`, `303`, `307`, and `308` while preserving the original `POST` method and `source`/`target` form payload; final `200`, `201`, and `202` remain success, while redirect errors return the existing `{"success": False, ...}` shape.
- Out of scope: asynchronous Webmention receiving, authorship fallback changes, vouch support, Salmentions, and target-URL canonical redirect verification remain tracked separately in `BACKLOG.md` or intentionally unimplemented.
- Added focused regression tests in `tests/test_webmention_processor.py` for successful redirected source verification, preservation of submitted URLs, final-URL microformats base resolution, redirect-limit failure clearing stale `verified_at`, redirected non-HTML failure, and redirected non-`200` failure. Added focused tests in `tests/test_webmention_sender.py` for redirected endpoint discovery, final-URL relative endpoint resolution, redirected content fetches, preserved endpoint `POST` payloads, and safe failure shapes on redirect errors.
- Documentation: updated `docs/webmention.rst` with the receive/send redirect policy and endpoint `POST` behavior; checked `docs/api.rst` and `docs/concepts.rst` and no changes were needed because endpoint/status response shapes and conceptual IndieWeb wording did not change.
- Changelog: updated `docs/changelog.rst` with the explicit bounded Webmention redirect behavior fix.
- Validation: `uv run pytest tests/test_webmention_processor.py tests/test_webmention_sender.py tests/test_webmention_endpoint.py -q`, `uv run pytest`, `uv run mypy`, `uv run ruff check .`, `uv run sphinx-build -W -b html docs docs/_build/html`, `uv run prek run --all-files`, `uv build`, and `git diff --check` passed.

## 2026-04-28

### Handle Source Removal and `410 Gone` Semantics for Existing Webmentions

- Added a shared failed-state update path in `src/indieweb/processors.py` so receive-side Webmention reprocessing consistently marks rows `failed` and clears `verified_at` when the source can no longer be verified.
- Source-removal policy: if an existing Webmention source returns `410 Gone`, or returns `200 text/html` but no longer links to the submitted target, the existing row is marked `failed`, `verified_at` is set to `NULL`, and the submitted `source_url`/`target_url` plus previously parsed author/content/published/mention-type fields are preserved. Other processor failure paths that mark a row `failed` also clear `verified_at`, but are not documented as explicit removal signals because they may be transient. Spam reclassification also clears `verified_at` and preserves previously parsed fields when a row is marked `spam`. If the source later returns valid HTML that links to the target again, reprocessing can mark the same row `verified` with a fresh timestamp.
- Out of scope: asynchronous Webmention receiving, redirect following, authorship fallback changes, vouch support, and Salmentions remain tracked separately in `BACKLOG.md`.
- Added focused regression tests in `tests/test_webmention_processor.py` for existing verified `410 Gone` handling, HTML sources that no longer link to the target, new `410 Gone` rows, failed-fetch timestamp clearing, spam reclassification timestamp clearing and parsed-field preservation, and re-verifying an existing failed row when the source link returns.
- Documentation: updated `docs/webmention.rst` with the reprocessing/source-removal behavior and field-preservation policy; checked `docs/api.rst` and `docs/concepts.rst` and no changes were needed because endpoint status response shape and conceptual Webmention wording did not change.
- Changelog: updated `docs/changelog.rst` with the receive-side source-removal and stale timestamp behavior fix.
- Validation: `uv run pytest tests/test_webmention_processor.py tests/test_webmention_endpoint.py -q`, `uv run pytest`, `uv run mypy`, `uv run ruff check .`, `uv run sphinx-build -W -b html docs docs/_build/html`, `uv run prek run --all-files`, `uv build`, and `git diff --check` passed.

### Canonicalize URLs During Target-Link Verification

- Replaced receive-side Webmention target verification in `src/indieweb/processors.py` with parsed `href` extraction via BeautifulSoup and conservative canonical URL comparison, preserving the previous lenient "any `href` attribute" behavior while removing raw substring matching. The matching policy ignores fragments, lowercases scheme and host only, treats one leading `www.` hostname as equivalent, treats one trailing slash on non-root paths as equivalent, and sorts decoded query key/value pairs with `keep_blank_values=True` while preserving duplicate pairs. Userinfo and explicit ports must match exactly.
- Applied the same canonical URL comparison to microformats2 target matching for `in-reply-to`, `like-of`, `repost-of`, `bookmark-of`, and `mention-of`, plus parsed HTML `href` content and conservative plain-text URL-token fallback. Reply/like/repost classification now works when the source uses a supported target URL variant.
- Preserved storage semantics: `Webmention.source_url` and `Webmention.target_url` remain the submitted values. Endpoint domain validation in `WebmentionEndpoint.is_valid_target()` is unchanged.
- Out of scope: asynchronous receiving, redirect following, `410 Gone`/source-removal semantics beyond the existing behavior, and the full authorship fallback chain remain tracked separately in `BACKLOG.md`.
- Added focused regression tests in `tests/test_webmention_processor.py` for exact links, non-anchor `href` values, fragments in either source or submitted target, scheme/host case normalization, leading `www.`, trailing slash equivalence, root-path slash preservation, path case significance, query-parameter ordering, duplicate query pair preservation, different-path/query rejection, malformed href handling, process-level canonical target verification, dict-shaped microformats URL properties, plain-text URL-token fallback, and canonical microformats classification.
- Documentation: updated `docs/webmention.rst` with the receive-side target matching policy; checked `docs/api.rst` and `docs/concepts.rst` and no changes were needed because they do not document this target-link verification detail.
- Changelog: updated `docs/changelog.rst` with the Webmention target verification behavior fix.
- Validation: `uv run pytest tests/test_webmention_processor.py tests/test_webmention_endpoint.py -q`, `uv run pytest`, `uv run mypy`, `uv run ruff check .`, `uv run sphinx-build -W -b html docs docs/_build/html`, `uv run prek run --all-files`, `uv build`, and `git diff --check` passed.

## 2026-04-26

### Decide and Implement IndieAuth-Side Scope Handling and Token-Issuance Semantics

- Added deterministic scope normalization on the IndieAuth issuance side (`src/indieweb/views.py`): scope strings are split on whitespace, duplicate tokens are removed while preserving first-seen order, and the result is joined with single spaces. `None`, empty, and whitespace-only input becomes no scope.
- Authorization requests now render normalized `scope` and `scope_list`, consent approval stores the normalized scope on the `Auth` row, and duplicate-auth cleanup keys on that normalized scope. Unknown scopes such as `profile`, `media`, and site-specific values are intentionally preserved rather than rejected because IndieAuth/Micropub scopes are extension-defined.
- The token endpoint now issues exactly the normalized scope stored with the auth code. If a token exchange includes `scope`, the submitted value is normalized and must match the stored auth-code scope exactly; mismatches return HTTP 400 `invalid_grant` with content type `application/x-www-form-urlencoded`, create no new token, and do not refresh an existing token. An explicitly empty `scope=` parameter normalizes to no scope, so it only succeeds for a no-scope auth code. Scope mismatches do not delete the `Auth` row, matching the redirect URI mismatch behavior because this is a request mismatch rather than proof of auth-code compromise.
- Upgrade note: duplicate-auth cleanup keys on the newly normalized scope. A pre-existing `Auth` row with an un-normalized scope string can briefly coexist with a newly approved normalized row, but auth codes are short-lived under `INDIWEB_AUTH_CODE_TIMEOUT` (default 60 seconds) and token exchange re-normalizes stored scopes before comparison.
- Added regression tests in `tests/test_auth_endpoint.py` for authorization GET normalization, unknown-scope preservation, and normalized consent storage, and in `tests/test_token_endpoint.py` for omitted scope, no-scope auth-code exchange without a submitted scope, exact matches, normalized-equivalent matches, empty `scope=` behavior, mismatch rejection, no-scope override rejection, no token creation/reissue on mismatch, and normalized token response scope.
- Documentation: updated `docs/indieauth.rst`, `docs/api.rst`, and `docs/concepts.rst` to document scope normalization, unknown-scope pass-through, and token-exchange scope matching semantics.
- Changelog: updated `docs/changelog.rst` with the scope issuance behavior change.
- Validation: `uv run pytest` baseline passed before implementation; after implementation `uv run pytest tests/test_auth_endpoint.py tests/test_token_endpoint.py tests/test_micropub_endpoint.py -q`, `uv run pytest`, `uv run mypy`, `uv run ruff check .`, `uv run sphinx-build -W -b html docs docs/_build/html`, `uv run prek run --all-files`, `uv build`, and `git diff --check` passed.

### Implement Micropub Source Query

- Replaced the `501 Not Implemented` stub for `GET ?q=source` in `MicropubView.get` (`src/indieweb/views.py`) with dispatch into the configured `MicropubContentHandler.get_entry(url, user)`. The existing per-operation scope gate is unchanged: `GET ?q=source` still requires `update`, and scope failures still return HTTP 403 with the plain-text body `authorization error` before source-query dispatch.
- Wire formats and response codes:
  - Full source query: `GET /indieweb/micropub/?q=source&url=...` returns HTTP 200 with `Content-Type: application/json` and the Microformats-style body `{"type": entry.type, "properties": entry.properties}`.
  - Filtered source query: `GET /indieweb/micropub/?q=source&url=...&properties[]=content&properties[]=name` reads the W3C array form via `request.GET.getlist("properties[]")` and returns HTTP 200 with `{"properties": {requested_name: entry.properties[requested_name], ...}}`. Requested properties that are not present on the entry are omitted, not returned as empty arrays.
  - The filtered response intentionally omits `type`. W3C Micropub §3.7.2 says the full response includes all properties plus a `type` property when no properties are specified; its selective-properties examples return only the `properties` object. This slice follows that example shape.
  - Missing `url` returns HTTP 400 with body `invalid_request`. A handler `None` return (unknown URL or no permission as interpreted by the handler) also returns HTTP 400 `invalid_request` and logs a warning with the submitted URL repr. A handler `ValueError` also maps to HTTP 400 `invalid_request`, mirroring the action handlers for third-party handlers that use exceptions for "not found" despite the `get_entry` contract documenting `None`.
  - Unexpected handler exceptions other than `ValueError` return HTTP 500 and are logged with `logger.exception`.
- Added `tests/test_micropub_source.py` with source-query regression coverage for full source responses, filtered `properties[]` responses, multiple requested properties, omitted missing properties, all-requested-properties-unknown responses, missing/unknown URL handling, handler `ValueError`, JSON content type, and unexpected handler exceptions. Updated `tests/test_micropub_endpoint.py::test_get_source_query_accepts_update_scope` so it now expects the source handler's `400 invalid_request` path instead of the old `501`; the non-update-scope rejection test remains unchanged and continues to assert 403.
- Documentation: updated `docs/api.rst` (new Source Query subsection, source-query error cases, and scopes), `docs/micropub.rst` (quick-start query examples and error handling), `docs/concepts.rst` (removed source-query limitation/future-enhancement bullets), `docs/indieauth.rst` (security item #9 no longer says source is unimplemented), and `docs/tutorial.rst` (handler/source-query description and scope troubleshooting).
- Changelog: updated `docs/changelog.rst` with the source-query behavior and adjusted the earlier editing-support note so the Unreleased notes no longer describe source queries as a current 501 gap.
- Validation: `uv run pytest`, `uv run mypy`, `uv run ruff check .`, `uv run sphinx-build -W -b html docs docs/_build/html`, `uv run prek run --all-files`, `uv build`, and `git diff --check` all passed.

### Implement Micropub Update, Delete, and Undelete Actions

- Replaced the `501 Not Implemented` stub for `POST action=update`/`delete`/`undelete` in `MicropubView.post` (`src/indieweb/views.py`) with real dispatch into the configured `MicropubContentHandler`. Per-operation scope enforcement (`update`/`delete`/`undelete`, shipped in `697e21e`) is unchanged; the new code runs *after* the scope gate. This is *partial* editing support: the Micropub Recommendation also requires `GET ?q=source` for servers that support updates, and that query continues to return `501 Not Implemented` after the scope check (tracked separately in the backlog; superseded by `Implement Micropub Source Query` on 2026-04-26).
- Wire formats and response codes:
  - `POST action=update` is JSON-only (per W3C Micropub §3.7). The body must be an object containing a string `url` and at least one of `replace`, `add`, `delete`. Per Micropub §3.4, values inside `replace`/`add` MUST be arrays and `delete` MUST be either a list of property-name strings or a map of property names to arrays of values. The view validates the operation shape (`MicropubView._validate_update_operations`) before forwarding to the handler so spec-non-conformant payloads (empty body, scalar operation values, malformed `delete`) are rejected with `400 invalid_request` rather than papered over by the handler's normalization. Form-encoded update bodies are rejected with `400 invalid_request`.
  - `POST action=delete` and `POST action=undelete` accept either form-encoded or JSON bodies; both require `url`. The view forwards `url` and the token's `owner` to `handler.delete_entry` / `handler.undelete_entry`.
  - Success on update/undelete returns `204 No Content` when the handler-returned entry's `url` equals the submitted `url`. When the handler returns an entry whose URL differs (Micropub §3.7/§3.10 permit this on update and undelete), the view returns `201 Created` with a `Location` header — absolute when the handler's URL is already absolute, otherwise built from the request via `request.build_absolute_uri`. Delete cannot relocate (the handler interface returns `None`); delete success is always `204`.
  - The handler's `ValueError` (entry unknown, or undelete URL not in the deleted set) is mapped to `400` with the plain-text body `invalid_request` and logged at `WARNING` (with the URL repr but no token material). The W3C Micropub Recommendation does not pin a specific code for "entry not found"; some implementations use `404`, but we chose `400 invalid_request` so action client errors look consistent with the IndieAuth and token endpoint conventions and so we don't have to guess handler-specific permission semantics.
  - Other handler exceptions (e.g. database failures, handler bugs) are mapped to `500 Internal Server Error` and logged at `ERROR` via `logger.exception` so stack traces stay in the server log rather than the response body. (Initial implementation mapped these to `400` too, which would have signalled a non-retryable client error for a server fault; corrected after code review.)
  - Missing `url` (form-encoded or JSON), malformed JSON, and JSON that does not decode to an object all return `400 invalid_request`.
- Hardened the JSON body parsing: a `POST` with `Content-Type: application/json` whose body fails to parse, or whose body parses to anything other than a JSON object, is rejected with `400 invalid_request` *before* scope and action dispatch. The new `MicropubView._reject_invalid_json` helper runs at the top of `post()`. Without this guard a malformed JSON body could fall through to the create path (because `_post_action` returned `None` on JSON parse failure, which dispatches as "create") and silently create an empty entry when the token had `create` scope; the corresponding regression test is `TestMicropubMalformedJsonBody`. The except clause covers `json.JSONDecodeError`, `UnicodeDecodeError` (raised by `json.loads` on invalid UTF-8 bytes such as `b"\xff"` — distinct from `JSONDecodeError`), and `AttributeError` (defensive). `_action_payload` and `_post_action` have the same except shape so they are safe to call independently of the top-of-`post()` guard.
- The view's URL handling is intentionally pass-through. The submitted `url` is forwarded to the handler verbatim; URL canonicalization (e.g. host/path normalization, absolute vs. relative key conventions) is the handler's responsibility. `InMemoryMicropubHandler` keys by the relative URL it generated (e.g. `/entries/1/`), so test requests use that form; a real handler may key by absolute URL.
- Added small helpers on `MicropubView` so `post()` stays under the McCabe limit: `_reject_invalid_json` (top-of-`post` JSON guard), `_action_payload` (parses the JSON body and rejects non-object payloads), `_action_url` (extracts `url` from form-encoded or JSON), `_invalid_request` (the `400 invalid_request` factory), `_action_response` (builds `204` or `201+Location` for update/undelete), `_validate_update_operations` (Micropub §3.4 validation of `replace`/`add`/`delete` shapes), and `_handle_update`/`_handle_delete`/`_handle_undelete` (one per action). `post()` now dispatches on the action string and falls through to the existing create path; the create path is otherwise unchanged.
- Added `tests/test_micropub_actions.py` with 32 view-level integration tests using a shared `InMemoryMicropubHandler` injected via `monkeypatch.setattr("indieweb.views.get_micropub_handler", ...)`: 8 update tests (replace/add/delete-as-list/delete-as-dict/combined success; unknown URL; missing URL; form-encoded rejection); 4 delete tests (form & JSON success; unknown URL; missing URL); 4 undelete tests (form & JSON success; not-in-deleted-set; missing URL); 5 malformed-JSON tests covering the create-fall-through risk and the invalid-UTF-8 path that previously escaped as 500 (the most important regression cases from the reviews); 7 update body-shape validation tests covering the §3.4 violations (empty body, scalar replace/add values, non-dict replace, scalar delete, dict-with-scalar-values delete, list-with-non-string delete); 3 unexpected-handler-exception tests asserting `500` (one per action); and a relocating-handler case asserting `201`+`Location` on update.
- Updated the existing scope-acceptance tests in `tests/test_micropub_endpoint.py` (`test_post_action_update_accepts_update_scope`, `test_post_action_delete_accepts_delete_scope`, `test_post_action_undelete_accepts_undelete_scope`) so they now expect `400 invalid_request` (the URL submitted is unknown to the fresh in-memory handler) instead of `501`. Their docstrings were updated to make clear they assert the scope gate accepts the scope (no 403); the body assertion is proof we reached the action handler. The scope-rejection tests (`test_post_action_*_rejects_*_scope`) are unchanged and still assert `403 authorization error`.
- Documentation: updated `docs/api.rst` (added `Update Action`, `Delete Action`, `Undelete Action` subsections with §3.4 validation rules and `500` mapping; refreshed Scopes; expanded the `400 invalid_request` listing to cover malformed JSON and operation-shape failures; added a `500 Internal Server Error` listing); `docs/micropub.rst` (added an `Update, Delete, Undelete` examples block; rewrote Error Handling — `204`, `201+Location` for update/undelete relocation only, `400 invalid_request` for client errors, `500` for unexpected handler exceptions; kept the `501` note for `GET ?q=source` only); `docs/concepts.rst` (rewrote Scopes; tightened Limitations and Future Enhancements to leave only `q=source`); `docs/indieauth.rst` (security item #9 no longer claims update/delete/undelete return 501); `docs/tutorial.rst` (no longer claims update/delete/undelete return 501; clarified that the in-memory handler implements all three but does not persist).
- Changelog: updated `docs/changelog.rst` with the partial-editing-support framing the review asked for.
- Validation: `uv run pytest`, `uv run mypy`, `uv run ruff check .`, `uv run sphinx-build -W -b html docs docs/_build/html`, `uv run prek run --all-files`, `uv build`, and `git diff --check` all passed.

### Enforce Per-Operation Token Scopes on the Micropub Endpoint

- Operation-to-scope mapping. The W3C Micropub Recommendation (§5 Scope, https://www.w3.org/TR/micropub/#scope) allows servers to define their own granular scopes; it does not mandate this exact set of names. This mapping is the project's chosen policy, following Micropub's operation taxonomy and the conventional scope names that reference clients (Quill, Indigenous, Micropublish) request. The W3C Recommendation does not define a separate "read" scope, so `q=source` is gated on `update` here, matching the typical "read before update" use case used by reference implementations:
  - `POST` (no `action`) → `create`, with the legacy alias `post` still accepted
  - `POST action=update` → `update`
  - `POST action=delete` → `delete`
  - `POST action=undelete` → `undelete`
  - `GET ?q=source` → `update`
  - `GET ?q=config`, `GET ?q=syndicate-to`, `GET` (no `q`) → token-required, no scope gate
- Refactored `TokenAuthMixin.authorized` to take an optional `required_scope: str | None = None` parameter. With `required_scope=None` the call succeeds for any authenticated token; otherwise the stored `scope` is split on whitespace and the required scope must be present as an exact token. Substring matching is gone (the previous `"create" in scope` accepted `createXYZ`/`postscript`). Removed the scope check from `TokenAuthMixin.dispatch`, which now does authentication and the `client_id_allowed` check only — scope decisions live in the views that know which operation is being performed.
- Added `MicropubView._post_action`, `MicropubView._required_scope`, and `MicropubView._scope_authorized` helpers in `src/indieweb/views.py`. `_required_scope` returns the project-defined required scope for `(method, action, q)` (or `None` for "no gate"); `_scope_authorized` calls `self.authorized(...)` with that requirement and additionally accepts `post` whenever `create` is required (legacy alias). `MicropubView.get` and `MicropubView.post` call `_scope_authorized` first thing and return HTTP 403 with the unchanged plain-text body `authorization error` on failure. `_post_action` reads `action` from form-encoded POSTs *and* from JSON bodies (with type narrowing so the JSON branch satisfies mypy without `cast`s).
- The `update`/`delete`/`undelete` POST actions and the `q=source` GET query continue to return `501 Not Implemented` after the scope check passes; no Micropub handler bodies were added in this slice.
- `invalid_client` (the 403 added in the previous client_id slice) is unchanged. The new scope gate fires inside the view methods, after `TokenAuthMixin.dispatch` has already cleared authentication and the `client_id` policy.
- Existing scope tests in `tests/test_micropub_endpoint.py` (`test_create_scope_authorization`, `test_multiple_scopes_authorization`, `test_not_authorized`, `test_no_token`, `test_wrong_token`) and in `tests/test_micropub_create.py` (`test_missing_scope`) continue to pass without modification, confirming the `post`-as-`create`-alias and 403-body shape contracts.
- New regression tests in `tests/test_micropub_endpoint.py` cover every operation/scope pair: `POST` create accepts `create`/`post`/`create update delete`/`profile create` and rejects `update`/`delete`/`undelete`/`read`/empty/`createXYZ`/`postscript` (the substring-match negative case); `POST action=update` accepts `update`/`create update`/`update delete` and rejects `create`/`post`/`delete`/`undelete`/`read`/empty; `POST action=delete` accepts `delete`/`create delete`/`delete update` and rejects `create`/`post`/`update`/`undelete`/empty; `POST action=undelete` accepts `undelete`/`delete undelete`/`create undelete` and rejects `create`/`post`/`update`/`delete`/empty; `GET ?q=config`, `GET ?q=syndicate-to`, and `GET` with no `q` succeed for `create`/`post`/`update`/`delete`/`read`/empty/`None`; `GET ?q=source` accepts `update`/`create update`/`update delete` and rejects `create`/`post`/`delete`/`undelete`/`read`/empty.
- Documentation: updated `docs/api.rst` (rewrote the `Scopes` section to describe per-operation enforcement and exact-token matching; expanded the Micropub `403 Forbidden` listing with the per-operation requirements), `docs/indieauth.rst` (new Security Considerations item #9 covering the operation mapping, exact-token matching, the unchanged `authorization error` body, and the 501-after-scope-check behavior for unimplemented handlers), `docs/concepts.rst` (rewrote the `Scopes` listing and the Limitations list to match the now-enforced gates), and `docs/micropub.rst` (corrected the "post scope" claim in Quick Start and the testing section).
- Changelog: updated `docs/changelog.rst`.
- Validation: `uv run pytest`, `uv run mypy`, `uv run ruff check .`, `uv run sphinx-build -W -b html docs docs/_build/html`, `uv run prek run --all-files`, `uv build`, and `git diff --check` all passed.

### Implement `client_id` Access Control for Token Authorization

- Added module-level helpers `_validate_client_id`, `_client_id_allowed`, and `_token_client_id_error` in `src/indieweb/views.py`. Structural validation requires a syntactically valid URL (via Django's `URLValidator`) using a scheme from `ALLOWED_REDIRECT_URI_SCHEMES` (`http`, `https`), no fragment delimiter at all (so `https://x#` is rejected, not just `https://x#section`), and no userinfo component — mirroring the just-shipped `_validate_redirect_uri` rule.
- Added the optional `INDIEWEB_CLIENT_ID_VALIDATOR` setting (default `None`). When unset, every structurally-valid `client_id` is permitted and there is no behavior change relative to the previous commit. When set to a dotted path resolving to a `(client_id: str) -> bool` callable (loaded via `django.utils.module_loading.import_string`, mirroring the `_get_spam_checker` pattern in `src/indieweb/processors.py`), the callable runs on top of structural validation. A misconfigured path that fails to import, or a callable that raises, fails closed at every call site.
- Wired structural validation and the configured validator into `AuthView.get` (rejects with HTTP 400 plain text — `invalid client_id` for structural failures, `invalid_client` for validator failures — before rendering the consent screen), `AuthView._handle_consent` (same shape, before creating any `Auth` row), and `AuthView._verify_auth_code` (the IndieAuth code-verification POST that returns the authenticated `me` for an existing `Auth` row — same shape, before any DB lookup, so a misconfigured or revoked validator cannot leave this path as a back door).
- Wired both checks into `TokenView.post` via the new `_token_client_id_error` helper. Failures return HTTP 400 with body `invalid_request` and content type `application/x-www-form-urlencoded`, matching the existing missing-`code` case. Extracted the PKCE block into a new `TokenView._check_pkce` helper to keep `TokenView.post` under the McCabe complexity limit; behavior is unchanged.
- Wired the configured validator into `TokenAuthMixin.dispatch` (resource-server path). When the stored token's `client_id` is rejected, the request returns HTTP 403 with body `invalid_client` (new — the existing scope-failure response `authorization error` is unchanged). Removed the now-implemented `# TODO implement access control based on client_id` comment from `TokenAuthMixin.authorized`. Stored `client_id` values are not re-validated structurally on use (matching the `redirect_uri` rule); the operator policy hook, however, IS applied on use because operator policy can evolve and revoke previously-allowed clients.
- Logging: structural rejections log at `INFO`; validator rejections (including misconfigured-path fail-closed) log at `WARNING` or `ERROR`, with `client_id` repr but never the bearer token. Matches the auth-hardening series style.
- Added regression tests covering: structural rejection of malformed `client_id` at the authorization GET, the consent approval POST, the code-verification POST, and the token endpoint POST (parametrized over invalid URL, `ftp://`, fragment delimiter, bare `#`, userinfo, `javascript:` scheme); validator-driven rejection at all four authorization/token paths and on the Micropub resource-server path; validator acceptance at the four affirmative sites; and fail-closed behavior on a misconfigured (non-importable) dotted path at the authorization GET, the code-verification POST, the token endpoint, and the Micropub endpoint. Test-only validator callables live in the new `tests/client_id_validators.py` module.
- Documentation: updated `docs/configuration.rst` (new `INDIEWEB_CLIENT_ID_VALIDATOR` section), `docs/api.rst` (new `400 invalid_request` and `403 invalid_client` cases on the token and Micropub endpoints, new `400 invalid client_id` and `400 invalid_client` cases on the authorization endpoint), and `docs/indieauth.rst` (new Security Considerations item #7 covering both structural validation and the operator policy hook).
- Changelog: updated `docs/changelog.rst`.
- Validation: `uv run pytest`, `uv run mypy`, `uv run ruff check .`, `uv run sphinx-build -W -b html docs docs/_build/html`, `uv run prek run --all-files`, `uv build`, and `git diff --check` all passed.

### Add PKCE (RFC 7636) to IndieAuth Authorization and Token Exchange

- Added `Auth.code_challenge` (`CharField(max_length=128, null=True, blank=True)`) and `Auth.code_challenge_method` (`CharField(max_length=8, null=True, blank=True)`) plus migration `0011_auth_code_challenge`. Both fields are nullable so auth codes issued before this change keep working.
- Added module-level helpers `_validate_pkce_request` and `_verify_pkce` in `src/indieweb/views.py`. Validation enforces RFC 7636 character set (`[A-Za-z0-9._~-]`), the 43-128 character bounds for both challenge and verifier, defaults `code_challenge_method` to `plain` per RFC 7636 §4.3 when only `code_challenge` is sent, and rejects any method other than `S256` or `plain`. Verification implements `S256` as `BASE64URL-WITHOUT-PADDING(SHA256(verifier))` and `plain` as direct equality, with `hmac.compare_digest` for constant-time comparison.
- Wired validation into `AuthView.get` (rejects bad PKCE inputs with HTTP 400 before rendering the consent screen, and propagates the validated/defaulted `code_challenge` and `code_challenge_method` into the render context) and `AuthView.post` consent approval path (rejects bad inputs with HTTP 400 before creating the `Auth` row, persists `code_challenge` and the effective method otherwise).
- Updated the bundled `indieweb/consent.html` template so the consent form posts `code_challenge` and `code_challenge_method` back as hidden inputs whenever a challenge is present, and called this out in the consent-template-override example in `docs/indieauth.rst` so custom templates do not silently drop PKCE.
- Wired verification into `TokenView.post`. With a stored `code_challenge`, a missing or mismatched `code_verifier` is rejected as `invalid_grant`. A `code_verifier` submitted against a row with no stored challenge is also rejected as `invalid_grant`. A row with no stored challenge and no submitted verifier (legacy flow) continues to succeed. On any PKCE failure the auth row is deleted to preserve one-time-use semantics.
- Added regression tests covering: rejection of unsupported `code_challenge_method` values and malformed challenges at the authorization GET; default-to-`plain` behavior when only `code_challenge` is sent; the GET render context carrying PKCE values; the bundled consent template carrying the PKCE hidden inputs; an end-to-end GET → consent POST → token-exchange round-trip with a correct verifier; PKCE persistence on consent approve and rejection of bad PKCE inputs before the `Auth` row is created; legacy round-trip (no challenge, no verifier) at the token endpoint; rejection when the challenge is stored but the verifier is missing (with explicit assertion that the auth row is deleted); rejection when the verifier is submitted without a stored challenge; correct S256 and plain verifier acceptance; rejection of wrong verifiers for both methods; and rejection of verifiers outside the RFC unreserved set or length bounds.
- Documentation: updated `docs/indieauth.rst` (Security Considerations, consent-template override example, and the available-context-variables list) and `docs/api.rst` (authorization and token request parameters, IndieAuth flow diagram, and the error-response listings for `invalid_grant` and authorization-endpoint `invalid_request`).
- Changelog: updated `docs/changelog.rst`.
- Validation: `uv run pytest`, `uv run mypy`, `uv run ruff check .`, `uv run sphinx-build -W -b html docs docs/_build/html`, `uv run prek run --all-files`, `uv build`, and `git diff --check` all passed.

### Validate IndieAuth `redirect_uri` Values

- Added module-level helpers `_validate_redirect_uri`, `_normalize_redirect_uri`, and `_append_redirect_params` in `src/indieweb/views.py`. Validation requires a syntactically valid URL (via Django's `URLValidator`) using a scheme from `ALLOWED_REDIRECT_URI_SCHEMES` (`http`, `https`), no fragment delimiter at all (so `https://x/cb#` is rejected, not just `https://x/cb#section`), and no userinfo component.
- Wired validation into `AuthView.get`, `AuthView.post` (consent approve/deny path), and `TokenView.post`. The authorization endpoint now returns HTTP 400 (`invalid redirect_uri`) before creating any `Auth` row when the value is malformed; the token endpoint returns HTTP 400 (`invalid_grant`) for a malformed submitted value.
- Replaced the previous string-equality redirect-URI check in `TokenView.post` with a normalized comparison: scheme and host are lowercased, path and query are preserved verbatim. Already-stored `Auth.redirect_uri` values are compared defensively without re-validation, so auth codes issued before this change continue to work.
- Replaced naive `f"{redirect_uri}?{urlencode(...)}"` concatenation in the consent approve/deny paths with `_append_redirect_params`, which parses the existing query and merges new pairs so a `redirect_uri` containing its own query (e.g. `?next=/x`) no longer collapses `code` into the trailing value.
- Reduced log verbosity to avoid leaking sensitive `code` query parameters at INFO level.
- Added regression tests covering: rejection of fragment, bare `#`, userinfo, disallowed scheme, and syntactically invalid `redirect_uri` at the authorization GET and the consent approval POST; query-merging on approve and deny; rejection at the token endpoint with `invalid_grant`; acceptance of a case-only difference in scheme/host at the token endpoint; and rejection of a path-only difference.
- Documentation: updated `docs/indieauth.rst` (Security Considerations) and `docs/api.rst` (token endpoint parameter notes and the error-response listing).
- Changelog: updated `docs/changelog.rst`.
- Validation: `uv run pytest`, `uv run mypy`, `uv run ruff check .`, `uv run sphinx-build -W -b html docs docs/_build/html`, `uv run prek run --all-files`, `uv build`, and `git diff --check` all passed.

### Add Token Expiration Handling and Fix Auth-Code Timeout Calculation

- Added `Token.expires_at` (`DateTimeField(null=True, blank=True, db_index=True)`) plus migration `0010_token_expires_at` and a `Token.is_expired()` helper.
- Added the `INDIEWEB_TOKEN_EXPIRES_IN` setting (default 86400 seconds) and updated `TokenView.send_token()` to persist `expires_at` on create and reissue and to report the live remaining lifetime in `expires_in` instead of the previous hardcoded `10`.
- Updated `TokenAuthMixin.authenticated()` to reject tokens whose `expires_at` is in the past with HTTP 401. Legacy tokens with `expires_at=NULL` remain accepted for backwards compatibility until they are reissued.
- Replaced `(now - auth.created).seconds` with `total_seconds()` in `TokenView.post()` so auth codes older than one day are correctly rejected.
- Added regression tests covering: token response advertising the configured lifetime, persisted `expires_at`, reissue refresh, expired-token rejection on the Micropub endpoint, legacy null-expiry acceptance, and multi-day-old auth-code rejection.
- Documentation: updated `docs/api.rst`, `docs/configuration.rst`, and `docs/indieauth.rst` for the new setting and 24-hour default lifetime.
- Changelog: updated `docs/changelog.rst`.
- Validation: `uv run pytest`, `uv run mypy`, `uv run ruff check .`, `uv run sphinx-build -W -b html docs docs/_build/html`, `uv run prek run --all-files`, `uv build`, and `git diff --check` all passed.

### Triage and Resolve Open Dependabot Alerts

- Raised the runtime Django dependency floor to `Django>=5.2.13,<6.0`.
- Raised direct development dependency floors for `pytest>=9.0.3` and `requests>=2.33.0`.
- Refreshed `uv.lock` so vulnerable locked packages resolve to patched versions: Django `5.2.13`, pytest `9.0.3`, requests `2.33.1`, urllib3 `2.6.3`, sqlparse `0.5.5`, Pygments `2.20.0`, filelock `3.29.0`, and virtualenv `21.2.4`.
- Updated `TokenView.send_token()` to query by `owner_id` for compatibility with newer `django-stubs` while keeping the public type generic for custom user models.
- Documentation: no usage docs changed; dependency/security status is recorded in the changelog.
- Changelog: updated `docs/changelog.rst`.
- Validation: `uv sync`, `uv run pytest`, `uv run mypy`, `uv run ruff check .`, `uv run sphinx-build -W -b html docs docs/_build/html`, `uv run prek run --all-files`, `uv build`, and `git diff --check` passed.
- Dependabot verification: the GitHub API reports 0 open Dependabot alerts after GitHub rescanned the pushed `uv.lock`.

### Verify Micropub Create Flow End to End

- Confirmed Micropub create handles form-encoded and JSON bodies and returns `201 Created` with an absolute `Location` header.
- Coverage: `tests/test_micropub_create.py` and `tests/test_micropub_endpoint.py`.
- Implementation reference: `src/indieweb/views.py`, `src/indieweb/handlers.py`.
- Documentation: no changes needed; `docs/micropub.rst` already matches the current create behavior.
- Changelog: no entry needed; verification only, no behavior change.
- Validation: `uv run pytest tests/test_micropub_create.py tests/test_token_endpoint.py tests/test_auth_endpoint.py` and `uv run pytest tests/test_h_card.py tests/test_h_card_extra_classes.py tests/test_h_card_integration.py tests/test_h_card_templatetags.py --cov=indieweb.h_card --cov-report=term-missing` passed during the backlog audit.

### Add Backlog Page to Documentation Navigation

- Added `docs/backlog.rst` as a dedicated documentation page for the Markdown backlog workflow.
- Added the Backlog page to the Sphinx sidebar navigation.
- Documentation: updated `docs/index.rst` and `docs/development.rst`.
- Changelog: updated `docs/changelog.rst`.
- Validation: `uv run sphinx-build -W -b html docs docs/_build/html`, `uv run prek run --all-files`, `uv run pytest`, and `git diff --check` all passed.

### Switch Hook Runner to prek and Fix pyupgrade on Python 3.14

- Upgraded hook revisions, including `pyupgrade` from `v3.21.0` to `v3.21.2`, which fixes the observed Python 3.14 crash.
- Replaced the development dependency `pre-commit` with `prek`.
- Updated tox, contributor docs, agent instructions, and README references to use `prek`.
- Added `specs/2026-04-26_pyupgrade_issue.md` with the investigation notes and reproduction commands.
- Documentation: updated `README.rst`, `CONTRIBUTING.rst`, `docs/development.rst`, `AGENTS.md`, and `CLAUDE.md`.
- Changelog: updated `docs/changelog.rst`.
- Validation: `uv run prek run --all-files`, `uv run tox -e hooks`, `uv run tox -e pre-commit`, `uvx --python 3.14 prek run pyupgrade --all-files`, `uv run ruff check .`, `uv run mypy`, `uv run sphinx-build -W -b html docs docs/_build/html`, `uv run pytest`, `uv build`, and `git diff --check` all passed.

### Replace Beads with Markdown Backlog Workflow

- Removed Beads and Beadsflow as the project work-tracking system.
- Added `BACKLOG.md` for planned work and `DONE.md` for completed work.
- Linked the backlog from the project documentation.
- Updated agent instructions to use the Markdown workflow and to keep docs/changelog entries aligned with completed work.
- Documentation: updated `docs/development.rst` and `docs/index.rst`.
- Changelog: updated `docs/changelog.rst`.
- Validation: `uv run ruff check .`, `uv run mypy`, `uv run sphinx-build -W -b html docs docs/_build/html`, `uv run pytest`, `uv build`, `git diff --check`, and `uv run --python 3.13 pre-commit run --all-files` all passed.

## 2026-10-13

### Fixed rate-limit windows on file-based caches

- Store count and deadline together, reset at the deadline and use the remaining
  timeout; preserve client identity and method/endpoint buckets.
- Validation: pytest (including LocMemCache/FileBasedCache clock regressions),
  mypy, Ruff lint/format, prek hooks and Sphinx with warnings as errors.
- Documentation: fixed-window semantics and non-atomic counts in configuration,
  API and Webmention docs; exact counts need atomic shared-cache operations.
- Changelog: Unreleased bugfix and upgrade note; no matching backlog item.

## 2026-11-06

### Sanity-check HEAD-discovered Webmention endpoints against GET

- Endpoint discovery always confirms a successful HEAD probe with GET. GET's
  Link header, then HTML, selects the endpoint; no HEAD-only fallback is used.
  Existing SSRF checks, redirect limits, response caps and shared budget remain.
- Applied the configured DjHTML indentation to the example page so the
  all-files hook gate passes.
- Validation: six regression cases failed before the fix; 154 sender tests,
  full pytest (1,958 tests, 91.92% coverage), `uv run mypy`, Ruff lint/format,
  prek hooks and Sphinx with warnings as errors passed. All 10 supported tox
  CI matrix environments and the migration-enabled environment passed.
- Documentation: updated discovery behavior in `docs/webmention.rst` and
  `docs/configuration.rst`.
- Changelog: added the behavior change under Unreleased.

### Bound Micropub source and media list pages

- Added shared configurable default/maximum query limits (20/100), rejected zero
  and unsupported paging values before adapter calls, and fixed the offset
  domain at 0..2147483647 on every platform. Serialized pages also respect the
  effective limit; owner, filter and optional total semantics are preserved.
- Regression proof: 29 new pagination cases failed against the original views;
  focused pagination/source/media tests passed after the fix.
- Documentation: configuration and adapter migration guidance in
  `docs/configuration.rst`, `docs/micropub.rst` and handler docstrings.
- Changelog: Unreleased behavior change; no corresponding backlog item to remove.
- Validation: `uv run pytest`, `uv run mypy`, Ruff lint/format, configured prek
  hooks, Sphinx with warnings as errors, and the supported tox matrix including
  migrations.

### Keep Micropub adapter failure logs private

- Applied the configured URL privacy policy to source/media lookup, listing and
  media-delete failures at WARNING and ERROR. Redact mode digests free-form
  exception/filter text and omits tracebacks; operation and exception class
  remain available. Passthrough diagnostics and 400/500 responses are preserved.
- Regression proof: 30 synthetic handler-failure cases failed before the fix;
  all 40 privacy cases pass, covering chained exceptions and normalized/invalid
  redaction settings without external services or personal data.
- Documentation: precise call-site policy in `docs/configuration.rst` and
  `docs/micropub.rst`.
- Changelog: Unreleased fix; no corresponding backlog item to remove.
- Validation: `uv run pytest`, `uv run mypy`, Ruff lint/format, configured prek
  hooks, Sphinx with warnings as errors, and the supported tox matrix including
  migrations.

## 2026-11-06

### WebSub input and preflight boundaries (round 46 B7)

Reject malformed HMAC digests, enforce finite per-hub total request budgets,
and validate/roll back subscription preparation before network I/O.
Validation: pytest with coverage, migration-enabled pytest, mypy, Ruff, prek,
and Sphinx warnings-as-errors. Added synthetic callback and streaming regressions.
Documentation: docs/websub.rst. Changelog: Unreleased. No matching backlog items.

### Outbound concurrent state (round 46 B8, 2026-11-06)

Bound WebSub preparation/completion to request generations and updated
Webmention history atomically, ordering diagnostics by attempt start time.
Added migrations and synthetic overlapping/concurrent regressions on SQLite
and a disposable PostgreSQL CI service. Local PostgreSQL initialization is
blocked by sandbox shared-memory permissions; its CI gate must pass before merge.
Validation commands: pytest/coverage, migration-enabled pytest, mypy, Ruff,
prek, Sphinx. Docs: WebSub, Webmention and development. Changelog: Unreleased.
No matching backlog items.

### Micropub publication lifecycle (round 46 B9, 2026-11-06)

Unified single/multi-upload ownership through URL construction; retained inline
photo ownership until successful entry creation. Exposed Location for configured
CORS origins while merging prior exposure headers. Regression tests use synthetic
uploads and storage, preserving unrelated objects and successful entries' photos.
Validation commands: pytest/coverage, migration-enabled pytest, mypy, Ruff,
prek and Sphinx. Documentation: Micropub and configuration; changelog: Unreleased.
No matching backlog items. Round 47 selected no django-indieweb slices.

### IndieWeb private protocol boundaries (security scout round 49, B17)

- `indieweb-http-predecode-memory-ceiling`: capped HTTP fetches advertise
  identity encoding on every hop and reject other content encodings before
  reading/decoding. Synthetic single-chunk and stacked gzip streams are never
  consumed; identity bodies retain size, deadline and SSRF/IP-pinning checks.
- `indieweb-policy-hook-error-log-redaction`: introspection, redirect, client-ID
  and Vouch policy import/call diagnostics redact paths, URLs and exception
  messages while preserving operation/type context and fail-closed results.
  Synthetic endpoint/processor tests cover import, non-callable and raising
  hooks in redact and passthrough modes.
- `indieweb-micropub-source-private-cache-policy`: the token-authenticated
  resource boundary adds private/no-store controls and Authorization Vary to
  entry/media responses, including authentication and handler errors. Synthetic
  draft source/source-list tests exercise cache middleware and token revocation.
- Validation: `uv run pytest` (coverage gate), `uv run mypy`,
  `uv run ruff check .`, `uv run ruff format --check .`,
  `uv run prek run --all-files`,
  `uv run sphinx-build -W -b html docs docs/_build/html`, `git diff --check`,
  file-backed SQLite state regressions with migrations. PostgreSQL startup was
  blocked by OS shared-memory exhaustion; the branch CI PostgreSQL check is
  required before merge. Each slice's new regressions failed before its fix.
- Documentation: HTTP compatibility and privacy guidance in
  `docs/configuration.rst`, `docs/webmention.rst` and `docs/micropub.rst`.
  Changelog: three Unreleased security entries; no version bump. No matching
  pending entries existed in `BACKLOG.md`; its unrelated follow-ups stay open.
- Adoption requires an updated package in consuming applications; no deployment,
  release or publication is part of this change.

## 2026-11-07

### Credential migration isolation and streaming (round 51 I1)

- Completed `indieweb-security-data-migrations-database-alias` and
  `indieweb-key-hashing-migration-streamed-rows`; all historical security
  transforms use the schema editor alias, and credential hashing avoids the
  QuerySet result cache. No matching pending BACKLOG items existed.
- Validation: real two-alias historical migration regression (1005 credentials
  per model/database), repeat-transform identity checks; pytest/coverage, mypy,
  Ruff, configured prek hooks, Sphinx, migration-enabled tox.
- Documentation: configuration guide explains applicability, database isolation
  and remaining status-token set cost. Changelog: Unreleased entry.

### Secret rollback and replay atomicity (round 51 I2)

- Completed `indieweb-websub-secret-rollback-key-fallbacks` and
  `indieweb-websub-replay-transaction-database-alias`. Reverse encryption tries
  configured fallback keys and aborts atomically on unrecoverable values;
  replay queries and savepoints consistently use the routed write alias.
  No matching pending BACKLOG items existed.
- Validation: real rollback migrations (current/fallback/unknown keys, corrupt
  and non-ASCII ciphertext), routed replay rollback and duplicate savepoints;
  pytest/coverage, mypy, Ruff, prek, Sphinx and migration-enabled tox.
- Documentation: WebSub and configuration guides describe rollback failures
  and replay alias guarantees. Changelog: Unreleased entry.

### Receive lifecycle and admission (round 53 I1)

- Verified `indieweb-receive-outcome-observation-order` is already fixed on
  develop: the locked freshness fence rejects older start-time outcomes before
  Vouch/status/parsed/nested/snapshot changes; existing freshness tests pass.
- Completed `indieweb-receive-signal-failure-contract` and
  `indieweb-introspection-body-admission-limit`. Notifications use Django robust
  APIs with context-local redaction of Django's own dispatch diagnostics;
  introspection reuses the existing admission mixin in its documented MRO.
  No matching pending BACKLOG entries existed.
- Validation: real post-commit three-receiver regression, unparsed body-cap
  cases and authenticated introspection schema; pytest/coverage, mypy, Ruff,
  prek, Sphinx and migration-enabled tox. PostgreSQL receive checks run in
  branch CI because local initdb cannot allocate shared memory.
- Documentation: Webmention integration and configuration guides describe
  notification failure and endpoint admission. Changelog: Unreleased entries.

### Persisted profiles and mutation log privacy (round 53 I2)

- Completed, in order, `indieweb-profile-partial-save-derived-fields`,
  `indieweb-profile-explicit-empty-field-clearing`, and
  `indieweb-mutation-handler-diagnostic-redaction`. H-card partial saves include
  only derived fields, explicit empty arrays clear values, and omitted keys /
  unrelated partial updates / empty-update no-ops retain their contracts.
  Mutation handlers reuse the redaction-aware diagnostic helper with bounded
  rendered fields and preserved response status/passthrough tracebacks.
  No matching pending BACKLOG items existed.
- Validation: failing-before-fix persisted-profile and four-operation privacy
  regressions, including large/chained exceptions; pytest/coverage, mypy, Ruff,
  configured prek hooks, Sphinx and migration-enabled tox.
- Documentation: h-card persistence and configuration logging contracts updated.
  Changelog: Unreleased entries.

### Public Webmention display costs (round 57 I1)

This initial attempt is historical and superseded by the
“Collation-independent Webmention card counts (round 57 I1 repair)” entry below.
Its grouped query and pending review/backlog status do not describe the repaired
bundle.

- Implemented `indieweb-bulk-card-mention-counts` then
  `indieweb-display-defers-ingest-payloads`. Counts use one grouped lookup for
  a supplied page and no further queries for prepared targets/types. Display
  defers ingestion fields while preserving model instances and bundled output.
  No matching pending BACKLOG entries existed; existing work remains unchanged.
- Validation: new regressions fail on the original code; exact query budgets
  for 1/20 URLs and children, selected-column exclusions, full-output parity,
  template deduplication tests, migration-enabled display tests, pytest/coverage,
  mypy, Ruff/format, configured prek hooks and warning-free Sphinx build.
- Documentation: Webmention batch integration and custom-template lazy-loading
  caveat documented. Changelog: Unreleased entries; no schema/version change.
- Review gate: unmerged. The second review found a remaining grouped-count
  collation-equivalence defect; stop-on-recurrence rule applied. Follow-up is
  recorded in BACKLOG; the display projection itself has no review findings.

### Efficient, atomic protocol persistence (round 57 I2)

- Completed `indieweb-bulk-nested-response-upsert` then
  `indieweb-delivery-diagnostic-write-atomicity`. Nested sync loads identities
  once and bulk creates/updates at most 25 rows per statement; preserves URL
  validation, first observations, current/retired state and modified times.
  Diagnostic summary/attempt writes share the subscription's routed alias and
  atomic block. Replay ledger and parent freshness/locking are unchanged.
  No matching pending BACKLOG items existed.
- Validation: failing-before-fix query and rollback/routing regressions;
  exact fresh/unchanged/changed 1/50-child budgets, parent isolation,
  reappearance, malformed URLs, production-caller rollback and deterministic
  stale/newer receive interleaving; two-database diagnostic success/rollback;
  pytest/coverage, mypy, Ruff/format, prek, Sphinx and migration-enabled tests.
- Documentation: nested bulk write semantics and WebSub diagnostic transactions
  documented. Changelog: Unreleased entries; no schema or version changes.
- PostgreSQL verification: local initdb was blocked by shared-memory exhaustion;
  new nested/routed diagnostic tests run in the branch PostgreSQL CI job with
  migrations and two synthetic databases before merge.

### Collation-independent Webmention card counts (round 57 I1 repair)

- Replaced SQL grouping and collation fallback with one scalar-row query and
  exact Python counting, shared by prepared and standalone tags. URL, type and
  status comparisons no longer depend on database collation. This intentionally
  replaces permissive legacy comparisons; no normalization or schema change.
- Validation: real SQLite collations reproduce the old merged-group defect;
  default and permissive SQLite/PostgreSQL regression cases cover case, accents,
  Unicode composition, trailing spaces, missing spellings, status/type filtering,
  template callers and prepared/fallback parity. PostgreSQL runs in CI because
  local initdb cannot allocate shared memory. CI also exercises deferred display.
- Documentation: updated count semantics, upgrade note and scalar-row tradeoff
  in Webmention docs and Unreleased changelog; removed resolved BACKLOG item.

## 2026-11-07

### Current WebSub diagnostic writes (scout round 61)

- `indieweb-diagnostic-save-preserves-rotated-secrets`: diagnostics use explicit
  column updates, preserving concurrently rotated active/pending credentials.
- `indieweb-delivery-summary-observation-fence`: independent conditional
  observation watermarks preserve latest/accepted summaries and every attempt.
- Regression tests reproduce stale-key writes and gated out-of-order commits
  in both routed/default databases, all success/failure permutations and ties.
- Validation: all 11 new regression cases failed before the fixes; 19 focused
  cases and full pytest passed (2235 passed, 2 skipped; coverage 93.02%). Mypy,
  Ruff, hooks, strict docs and all 11 supported tox/migrations environments
  passed. Local PostgreSQL initialization is blocked by exhausted macOS shared
  memory; the branch PostgreSQL CI gate must pass before merge.
- Documentation: updated `docs/websub.rst`; changelog: Unreleased.
  No corresponding pending BACKLOG items existed.

### Browser response privacy and variation (scout round 62)

- `indieweb-token-management-private-response-policy`: reuse Django's
  never-cache resource policy for browser inventory/revoke outcomes, including
  login, missing/foreign IDs and unsupported methods; owner and CSRF checks remain.
- `indieweb-cors-vary-for-originless-responses`: allowlist responses always vary
  on Origin, preserving existing Vary values and wildcard semantics.
- Validation: 11 regression cases failed on original source; all 56 focused
  token-management/CORS tests passed after the fixes. Full pytest passed
  (2236 passed, 2 skipped; coverage 93.04%). Mypy, Ruff, hooks and strict docs
  passed, as did all 11 supported tox/migrations environments.
  Shared-cache tests cover inventory changes and originless/allowed/denied variants.
- Documentation: `docs/api.rst`, `docs/configuration.rst`; changelog: Unreleased.
  No corresponding pending BACKLOG items existed.

### Actual authorization contention (scout round 64 I1)

- Completed `indieweb-real-cross-endpoint-code-consumption-tests` and
  `indieweb-consent-exchange-lock-order-tests`; supplemented deterministic stale-code
  response checks with real transaction races and removed a call-spy assertion.
  Scoped exchange/exchange and verification/exchange return exactly one grant;
  consent/exchange exercises both write orderings and checks surviving state.
- Validation: file-backed SQLite and disposable PostgreSQL with migrations;
  consume-gate mutation fails both redemption cases; owner-lock mutation exposes
  the PostgreSQL deadlock. Full pytest/coverage, supported tox matrix, mypy,
  Ruff/format, hooks and strict Sphinx passed. Full suite: 2246 passed,
  6 expected in-memory skips, 93.25% coverage; all 11 tox environments passed.
  Review: two rounds, final CLEAN (zero findings).
- Documentation: `docs/development.rst`; changelog: Unreleased. No corresponding
  pending BACKLOG items existed. Production behavior and schema are unchanged.

### Issuance durability and required storage lanes (scout round 64 I2)

- Completed `indieweb-token-issuance-rollback-tests` and
  `indieweb-required-storage-test-lanes`. Real INSERT/UPDATE failure after code
  deletion restores the code and prior bearer hash/expiry/modified together;
  healthy retry redeems once. No production or schema changes were necessary.
- Added required local `storage-sqlite` and opt-in `storage-postgres` tox lanes
  covering authorization races, issuance rollback and outgoing-history writers
  with real migrations. Required concurrency guards fail instead of skipping;
  SQLite uses a fresh tox-owned test database. No hosted workflow changes.
- Validation: SQLite/PostgreSQL storage cases, full pytest/coverage, supported
  tox/migrations matrix, mypy, Ruff/format, hooks and strict Sphinx. Mutations
  moving issuance outside atomic fail both rollback cases; a broken migration
  fails setup; an in-memory required storage lane fails rather than skipping.
  Full suite: 2248 passed, 6 expected in-memory skips, 93.02% coverage.
  Both 20-case storage lanes passed without skips; all 12 default tox
  environments passed. Review: CLEAN in one round.
- Documentation: `docs/development.rst`; changelog: Unreleased. No corresponding
  pending BACKLOG items existed. Existing fast matrix and version are unchanged.

## 2026-11-07

### Strict Micropub numeric and PKCE input boundaries (scout round 70 A1)

- Completed `indieweb-micropub-integer-decoder-failure-envelope` and
  `indieweb-pkce-unreserved-full-string-match`. Numeric decoder ValueError now
  uses the cached invalid-payload sentinel; PKCE checks require the entire
  unreserved string, retaining existing method and length policy.
- Reproduced both bugs on develop: 10 focused endpoint cases fail without the
  fixes; all 38 focused cases pass with them. Fixtures are synthetic and the
  integer digit limit is explicitly controlled and restored.
- Validation: full pytest/coverage, supported tox matrix and migration/storage
  lanes, mypy, Ruff, configured prek hooks and strict Sphinx build.
- Review: CLEAN, zero findings. Full suite: 2286 passed, six expected
  in-memory skips, 93.27% coverage; PostgreSQL storage: 20 passed, additional
  PostgreSQL protocol/query cases: 221 passed.
- Documentation: `docs/micropub.rst`, `docs/indieauth.rst`; changelog: Unreleased.
  No corresponding pending BACKLOG items existed.

### Honest maintenance command outcomes and previews (scout round 71 I1)

- Completed `indieweb-webmention-command-failure-exit`,
  `indieweb-websub-notify-failure-exit`, `indieweb-maintenance-window-range-errors`
  and `indieweb-dry-run-send-target-policy-parity`. Delivery commands finish
  reporting batches before raising CommandError for attempted failures; policy
  skips alone succeed. Nonfinite/overflowing windows fail before queries.
  Ordinary previews share the sender's public target-selection policy.
- Reproduced all four bugs against develop with 20 failing focused cases.
  Synthetic tests cover all/mixed/no failures, redaction, complete hub attempts,
  read-only previews, canonical hosts, fanout caps and datetime range edges.
- Validation: full pytest/coverage, supported tox matrix and migration/storage
  lanes, mypy, Ruff, configured prek hooks and strict Sphinx build.
- Review: two accepted warnings repaired (post-attempt Salmention drops and
  ordinary discovery documentation); scoped re-review CLEAN, zero findings.
  Real-sender drop regressions fail before the repair and pass afterward.
  Full suite: 2322 passed, six expected in-memory skips, 93.10% coverage.
- PostgreSQL portability: malformed submitted NUL verifiers use a representable
  stored challenge; other legacy malformed challenges retain lexical coverage.
  The portability review was suggestion-only; its suggestion to narrow the
  substitute to NUL was implemented. Both new boundary suites pass all 74 cases
  on SQLite and migrated PostgreSQL. All 12 tox environments passed.
- Documentation: `docs/webmention.rst`, `docs/websub.rst`; changelog: Unreleased.
  No corresponding pending BACKLOG items existed.

## 2026-11-08

### Conservative Webmention query identity (round 77, I1)

- Strict UTF-8 query decoding falls back to exact URL equality; stable key-only
  ordering preserves repeated values while allowing distinct-key reordering.
- Validation: new source/content/classification regressions fail on the old
  matcher (21 failures); full pytest/coverage, mypy, Ruff, hooks and warning-strict
  Sphinx build pass. Fixtures are synthetic and independent of platform.
- Documentation: target matching policy in `docs/webmention.rst`.
- Changelog: `docs/changelog.rst` Unreleased. No matching backlog item existed.

### Remote content sanitizer contracts (round 77, I2)

- Add an HTML5-parsed adversarial corpus and positive preservation checks for
  the public HTML/URL cleaners, including repeated cleaning and mandatory rel.
  The existing nh3 allowlist passes all 37 new cases; no cleaner fix was needed.
- Validation: full pytest/coverage, mypy, Ruff, hooks and warning-strict Sphinx.
- Documentation: supported tags/attributes in `docs/webmention.rst` and focused
  test command in `docs/development.rst`.
- Changelog: `docs/changelog.rst` Unreleased. No matching backlog item existed.

### Parse child protocol and RSS backstop (round 77, I4)

- Require exact operation-specific string fields before source/Vouch analysis;
  reject missing, extra and non-string fields with type-only diagnostics.
- Add direct main/protocol and deterministic watchdog-loop contracts with fake
  limits/RSS/time/thread/exit boundaries, plus a settings-free import check.
- Validation: invalid request regressions fail on old coercion (32 failures);
  full pytest/coverage, mypy, Ruff, hooks and warning-strict Sphinx pass.
- Documentation: protocol/testing in `docs/development.rst` and cooperative
  C-call/watchdog limits in `docs/webmention.rst`.
- Changelog: `docs/changelog.rst` Unreleased. No matching backlog item existed.

## 2026-11-08

### Round 80 B40: cache outage envelope and default content write refusal

- Cache IO exceptions return bounded rate-limit denials with sanitized logging
  and the endpoint CORS envelope. Missing content handlers refuse all writes;
  the memory example is explicitly configured in test settings.
- Regressions cover all cache IO seams across protocol views, recovery, denied
  handler calls, absent/None handler writes and inline-upload cleanup. A
  temporary file-backed adapter proves persistence across separate requests.
  The new outage/missing-handler regressions failed on the original source.
- Validation: frozen pytest, mypy, read-only Ruff, hooks, Sphinx and local
  migration/file-SQLite/PostgreSQL storage lanes. No matching BACKLOG item.
- Docs: README, docs/configuration.rst and docs/micropub.rst;
  docs/changelog.rst Unreleased.

### Round 80 B39: issued grant saves and h-card collisions

- Preserve rotated Auth/Token credentials when stale issuing instances save
  unrelated data; retain explicit replacement and one-time delivery support.
- Reject normalized h-card property collisions recursively without mutating
  input. No matching planned item remains in BACKLOG.md.
- Validation: new stale-issuer and collision regressions failed on the original
  code; focused and full frozen pytest, mypy, read-only Ruff, configured hooks,
  Sphinx, migration/file-SQLite and synthetic PostgreSQL storage checks.
- Docs: docs/indieauth.rst and docs/h-card.rst; docs/changelog.rst Unreleased.

- Rebased onto current develop; reject even empty non-mapping h-card values
  consistently in model validation and rendering. Preserve issuing-instance
  state after failed saves so retries cannot recreate consumed grants.
- Regression evidence: current develop fails the stale-issuer, collision and
  malformed-input tests; the rebased parked fix fails seven expanded cases
  covering empty malformed values and failed-save instance state.

## 2026-11-13

### Round 88 B23: database-affine serialized code redemption

- Completed `indieweb-code-issue-transaction-database-affinity` and
  `indieweb-code-expiry-after-consumption-lock-wait`, in that order. No matching
  pending BACKLOG item existed.
- Resolve one Auth/Token write alias, reject split-database grants/owners, and
  bind consent replacement, lookup, consumption, issuance and rotation to it.
  Routed second-database rollback tests preserve both the code and prior token
  after an injected real persistence failure; replica routing cannot hide the
  authoritative code or owner.
- Recheck expiry after the consumption DELETE waits for its lock, retaining
  DELETE as the first transaction statement. Independent connections and a
  controlled clock cover ages 59, 60 and 61 seconds on both redemption paths,
  including preservation of an existing token on refusal.
- Regression proof: original code failed both routed rollback cases and the
  cross-database refusal; the pre-expiry fix failed both post-wait expiry cases.
- Validation: focused pytest, full pytest/coverage, mypy, Ruff, configured hooks,
  supported tox matrix, migrations and required file-SQLite storage lane.
  Full pytest: 3,139 passed, 24 expected skips, coverage gate met. All 12
  configured tox environments passed. PostgreSQL validation is blocked by the sandbox: disposable `initdb` fails
  with `shmget: Operation not permitted`; the attempted
  `INDIEWEB_TEST_POSTGRES_PORT=58988 uv run tox -e storage-postgres` cannot
  connect to that disposable server. This gate remains for external validation.
- Merge validation (outside the sandbox): `storage-postgres` against a
  disposable PostgreSQL 17 (69 passed), the CI PostgreSQL state-transition
  commands and the auth/token suites on PostgreSQL all passed.
- Review follow-up: consent compared `request.user._state.db` with the grant
  alias, so a primary/replica router (user read from the replica) made every
  approval fail. The owner check now compares the user model's write alias;
  `test_consent_accepts_replica_loaded_owner` failed before the fix. The
  model is taken from `owner._meta.model`, so the middleware's lazy
  `request.user` reaches app-label routers as the real user model
  (`test_consent_routes_lazy_request_user_by_concrete_model` failed with
  `type()`).
- Documentation: auth/router/redemption contracts in `docs/indieauth.rst` and
  storage regression guidance in `docs/development.rst`; changelog: Unreleased.

### Round 88 B24: current credential issuance eligibility

- Completed `indieweb-auth-lifetime-config-domain` and
  `indieweb-code-exchange-current-owner-eligibility`, in that order. No matching
  pending BACKLOG item existed.
- Admit only integer lifetimes in 1..2,147,483,647 seconds with safe datetime
  arithmetic, before grant mutation. Add security checks and the correctly
  spelled timeout setting while retaining the historical alias.
- Reload current owner eligibility after serialized code consumption on both
  paths; never trust a cached consent-time owner. Keep owner reads unlocked and
  document their admission boundary so consent/exchange lock order is retained.
- Regression proof: original lifetime admission failed the invalid-setting
  corpus; disabled-owner tests failed for both paths, including disablement
  committed on an independent connection after code lookup. Deleted-owner and
  stale-owner-cache controls also cover refusal without token rotation.
- Validation: focused pytest and shared B23 full local gates; PostgreSQL remains
  blocked as recorded above. No external review or merge was performed.
- Documentation: `docs/configuration.rst`, `docs/indieauth.rst` and
  `docs/development.rst`; changelog: `docs/changelog.rst` Unreleased.

## 2026-11-14

### Failed media ownership and current mutation authority (round 90 I1)

- Retain requested upload ownership before storage save, compensate partial
  writes and returned alternate keys, and refuse collisions without deletion.
- Reload the exact bearer generation, owner, expiry, client policy and required
  scopes after handler setup at each entry/media mutation handoff.
- Validation: failing-before/fixed-after regression proofs; 33 new tests passed
  with independent file-SQLite connections, plus existing Micropub tests.
- Documentation: `docs/micropub.rst` describes compensation limits and the public
  mutation authority helper/host transaction boundary.
- Changelog: recorded under Unreleased; no version bump.

### Bounded outbound history and complete-source work (round 90 I2)

- Project and stream historical policy fields, retain admitted rows only, and
  refuse incomplete history scans before network work; previews share policy.
- Share one monotonic source-run deadline through fetch/discovery/delivery and
  command prefetch, preserving accepted outcomes and avoiding synthetic failures
  for deadline refusals.
- Review follow-up: a delivery POST that times out without an HTTP response after
  the deadline is a deadline outcome; other POST outcomes finishing later are
  recorded. Discovery past the deadline stays unattempted. Media ownership moves
  to a returned alternate key.
- Validation: all six new regressions failed before implementation and passed
  afterward; sender, command and history suites are included in the full gates.
- Documentation: `docs/webmention.rst` and `docs/configuration.rst` document
  history scan limits, deadline configuration and incomplete-run outcomes.
- Changelog: recorded under Unreleased; no version bump.

### Concurrent cooldown and bounded historical reconciliation (round 90 I3)

- Migration 0032 adds expiring historical-resend claims. Policy is rechecked
  before atomic reservation; completion and release are fenced by owner, with
  no database lock spanning HTTP and finite recovery after worker death.
- Migration 0029 reconciles stable batches of 100 duplicate grant identities,
  retaining newest modified/pk credentials and full transactional rollback.
- Validation: race, expiry/replacement fence and late-batch rollback regressions
  failed before implementation; 247 focused tests passed with migrations enabled
  and independent file-SQLite connections. New tests join `storage-sqlite`.
- Documentation: configuration/Webmention/development guides cover migrations,
  lease recovery, non-exactly-once HTTP delivery and bounded reconciliation.
- Changelog: recorded under Unreleased; no version bump. No related planned
  backlog item remains; existing unrelated backlog entries are preserved.

### Round 90 shared local validation

- `just check`: 3,152 passed, 55 expected in-memory/optional skips; 93.92%
  coverage (88% required); Ruff and mypy passed.
- `just hooks` and `uv run sphinx-build -W -b html docs docs/_build/html`: passed.
- `uv run python -m django makemigrations --check --dry-run --settings=tests.settings`:
  no missing migrations.
- `uv run tox -p 2`: all ten later environments passed, including real
  migrations and `storage-sqlite` (132 tests). The first Python 3.11/3.12
  Django 5.2 runs caught two old discovery test doubles lacking the new deadline
  keyword. After updating those doubles, both complete environments passed via
  `uv run tox --workdir .tox-recheck -e py311-django52,py312-django52 -p 2`.
  Thus all twelve supported local tox environments passed on the final files.
- No local gate was blocked. Cross-family review and integration are external
  follow-up steps; this change is parked without merging.

## 2026-11-14

### Admin saves and JSON admission (round 92 B21: 53, 54)

- Subscription admin POSTs lock/reload the current row on its write database
  (SQLite reserves its writer before reading). Signed editable-field baselines
  distinguish intentional edits from unchanged stale values and reject current
  field/lease/state/request-generation conflicts as form errors. Only edited
  fields are saved; current secrets and diagnostics survive concurrent renewal.
- Profile admin JSON decoding admits at most 256 KiB of UTF-8 input, including
  padding, and normalizes decoder recursion/integer/resource errors without
  echoing submitted values or saving. Existing 32-level/10,000-node h-card
  validation remains in force; ordinary profile and subscription edits work.
- Pre-fix real admin POST regressions failed for stale renewal restoration,
  conflicting state changes, decoder resource failures and an unprotected
  concurrent renewal. Tests use synthetic data, two database connections and
  a paused admin POST; malformed/missing/foreign baselines also fail closed.
- Validation: shared local gates and the PostgreSQL limitation are recorded
  below. Docs: README, `docs/websub.rst`, `docs/h-card.rst` and concurrency
  instructions in `docs/development.rst`; Unreleased in `docs/changelog.rst`.
  Backlog status updated; no migration or version change.

### Delivery verification and safe inspection (round 92 B22: 55, 56)

- Cache expected HMACs by admitted strongest algorithm for each verification.
  100 synthetic SHA-256 candidates over a 1-MiB body hash once; strongest-only
  validation, constant-time comparisons and order-independent success remain.
- Lease CLI output retains row ID/status/expiry and origin/path descriptions,
  omitting URL userinfo, query and fragment regardless of logging settings.
  Invalid authorities or terminal controls produce a value-free placeholder.
- Pre-fix operation-count and stdout/stderr sentinel regressions failed;
  valid/invalid candidates, no downgrade, IPv6/ports and malformed URLs are
  covered. Validation: shared gates below. Docs: README and `docs/websub.rst`;
  Unreleased in `docs/changelog.rst`; no migration or version change.

### Lease maintenance scaling (round 92 B23: 57, 58)

- Cap prune batches by the write connection's public parameter capability and
  1,000 IDs. A transaction covers each selected/deleted batch; injected failure
  after a real DELETE rolls back only its current batch and retry converges.
  Dry-run counts, cutoff semantics and current/replay rows are preserved.
- Add `iter_websub_lease_summaries()` with eager window validation and one
  ordered metadata-only projection, fetched in 500-row chunks. The CLI streams
  it; `summarize_websub_leases()` remains a compatible list-returning wrapper.
- Pre-fix regressions produced SQLite "too many SQL variables", lost a failing
  delete batch and loaded full models without an iterator. The new tests lower
  SQLite's real variable limit and inspect selection/output over 1,105 rows.
- Validation: shared gates below. Docs: README, maintenance/API contracts in
  `docs/websub.rst` and local storage instructions in `docs/development.rst`;
  Unreleased in `docs/changelog.rst`; no migration or version change.

### Round 92 shared local validation and parked handoff

- `uv sync --frozen --python 3.13`; `just check` (Ruff, mypy, full pytest with
  the 88% coverage gate); `PREK_HOME=<workspace>/.cache/prek uv run prek run
  --all-files`; `uv run sphinx-apidoc -o docs/ src/indieweb '**/migrations/*'`
  and `uv run sphinx-build -W -b html docs docs/_build/html`.
- Required migration/storage gates: `uv run tox -e
  py313-django52-migrations,storage-sqlite`; Django system check and
  `makemigrations --check --dry-run`; no schema/version changes.
- PostgreSQL BLOCKED in this sandbox: `/opt/homebrew/opt/postgresql@17/bin/initdb
  --no-locale --encoding=UTF8 -A trust -U synthetic -D
  /Users/jochen/workspaces/ws-cx-cx-r92-django-indieweb/.cache/pg92` fails with
  `shmget: Operation not permitted`. Consequently
  `INDIEWEB_TEST_POSTGRES_PORT=55492 uv run tox -e storage-postgres` fails at DB
  setup with connection refused. This required gate must run outside the
  sandbox before integration; it is not a passing storage check.
- No Claude command, hosted Actions, deployment, release or merge. Changes are
  parked together for the external cross-family review and integration clerk.

- Final result: `just check` passed on Python 3.13 / Django 6.1 with 3,220
  passed, 66 skipped and 94.05% coverage (88% gate). The Django 5.2 migrations
  lane also passed 3,220 tests with 66 in-memory-only skips; required file
  SQLite storage passed 217 tests with one PostgreSQL-only skip. Ruff/mypy,
  all configured hooks, strict Sphinx, Django system/schema checks and diff
  whitespace checks passed. PostgreSQL remains blocked as recorded above.


### Patched Soup Sieve runtime dependency

- Updated the lock with `uv lock --upgrade-package soupsieve --upgrade-package
  beautifulsoup4`: Soup Sieve 2.9.2 to 4.1 and Beautiful Soup 4.14.2 to 4.15.0.
  Published `soupsieve>=4.1` and `beautifulsoup4>=4.15.0` runtime floors so
  downstream installations receive the CVE-2026-126190 fix as well.
- Raised `requires-python` from `>=3.11` to `>=3.11.5`: Soup Sieve is used at
  runtime through Beautiful Soup, not only by development tools. Wheel metadata
  and a Beautiful Soup CSS-selector smoke check confirmed the combination.
- Three metadata/security regressions failed before the fix. Final locked
  `uv run pytest`: 3,222 passed, 66 skipped, 94.05% coverage (88% gate).
  The full local tox matrix (Python 3.11–3.14 / Django 5.2, 6.0, 6.1) passed
  all ten environments, each with 3,222 passed and 66 skipped. The migrations
  lane also passed 3,222 tests; `storage-sqlite` passed 217 with one
  PostgreSQL-only skip. Tox coverage output was isolated per environment.
- Local gates passed: frozen uv sync, mypy, Ruff lint/format, all prek hooks,
  strict Sphinx, Django system check, `makemigrations --check --dry-run`, package
  build and wheel metadata validation. `pip-audit` on the exported full lock
  with both Python 3.11 and 3.13 reported no known vulnerabilities.
- PostgreSQL remains BLOCKED: disposable PostgreSQL 17 `initdb` failed with
  `shmget: Operation not permitted`. The separate `storage-postgres` tox attempt
  on synthetic localhost port 55499 failed at database setup (connection
  refused: 215 errors, 3 non-database tests passed). Run this lane and the
  PostgreSQL state-transition workflow commands outside the sandbox before
  integration; this is not a passing PostgreSQL gate.
- Docs: README, contributor Python requirement in `AGENTS.md`, and
  `docs/development.rst`; Unreleased entry in `docs/changelog.rst`.
  No existing backlog item applied; no schema or package-version change.
  Parked for external cross-family review; no Claude/hosted Actions run or merge.


### Replay integrity and retention scale (round 96 B16: 27, 28)

- Confirmed both defects on fresh `origin/develop` 0fa246a. Replay acceptance
  checks for a retained matching digest on the write alias after savepoint
  rollback; unrelated integrity failures propagate and roll back pruning.
  Count retention uses the ordered, sliced queryset as a subquery.
- Before the fix, the synthetic and real NOT NULL failures were swallowed,
  and retaining 1,100 digests exceeded a lowered SQLite 999-variable ceiling.
  Regressions cover missing foreign keys, true duplicates, usable enclosing
  transactions, authoritative alias, ties and inclusive time/count boundaries.
- Added replay regressions to the required SQLite/PostgreSQL storage lanes.
- Documentation: `docs/websub.rst`; release notes: `docs/changelog.rst` Unreleased.

### WebSub Link and Micropub wire grammar (round 96 B17: 29, 30)

- Link splitting respects angle-bracket targets as well as quoted parameters,
  rejects unbalanced delimiters and preserves exact subscribed-topic identity.
- The once-per-request JSON decoder rejects duplicate keys at every depth,
  before content handlers or media storage; repeated array values still work.
- Before the fixes, delimiter-bearing topic URLs were refused and raw duplicate
  action/URL/properties/text/html members reached host processing. Regression
  tests cover both endpoints, malformed Links and decode caching.
- Documentation: `docs/websub.rst`, `docs/micropub.rst`; release notes:
  `docs/changelog.rst` Unreleased.

### CORS configuration and media snapshots (round 96 B18: 31, 32)

- Credentials require explicit booleans; nonfinite/fractional max-age values
  omit the header safely. Configured response values require printable ASCII;
  advertised request-header names require token grammar, with safe fallback.
- Media uploads are copied once into owned spooled files. Actual per-file and
  aggregate byte limits apply while copying; validation and storage consume
  that same snapshot. All snapshots close on every exit, with existing owned
  storage-key compensation retained.
- Before the fixes, invalid settings enabled credentials or raised, declared
  sizes bypassed byte limits, and a rewound stream published changed bytes.
  Regressions also cover short reads, exact limits, disk spooling, later-file
  refusal and read/storage failure cleanup.
- Documentation: `docs/configuration.rst`, `docs/micropub.rst`; release notes:
  `docs/changelog.rst` Unreleased. No version bump or migration.

### Round 96 shared validation and handoff

- `uv sync --locked --python 3.13`; `just check` passed. Final `just check`
  with `DJANGO_INDIEWEB_TEST_SQLITE_PATH` pointing to a private workspace file:
  3,381 passed, one PostgreSQL-only skip, 94.53% coverage (88% required), four
  existing SQLite ResourceWarnings. Focused round-96 regressions: 54 passed.
- Full local tox matrix passed: Django 5.2 on Python 3.11/3.12/3.13/3.14,
  Django 6.0 and 6.1 on Python 3.12/3.13/3.14, each 3,314 passed with 68
  in-memory storage skips. `py313-django52-migrations`: 3,314 passed, 68
  skips. `storage-sqlite` with migrations and required storage tests:
  262 passed, one PostgreSQL-only row-lock skip.
- `uv run mypy`, Ruff lint/format, configured `uv run prek run --all-files`,
  `uv run sphinx-build -W -b html docs docs/_build/html`, Django system check
  and `makemigrations --check --dry-run` passed. Caches were directed into
  the workspace where needed; check output is retained in the round-96
  worker's private coordination log directory.
- PostgreSQL setup is blocked by sandbox `shmget: Operation not permitted`:
  `/opt/homebrew/opt/postgresql@17/bin/initdb -D /Users/jochen/workspaces/ws-cx-cx-r96-django-indieweb/.cache/postgres96 -U synthetic -A trust`.
  Consequently `uv run tox -e storage-postgres` and the PostgreSQL commands in
  `.github/workflows/state-transitions.yml` require an external disposable DB.
- Park on `codex-q/r96-django-indieweb` for external Claude review and merge.
  No Claude CLI/review loop, Actions, PR, trunk push or merge was invoked.
  No owner policy decisions are required. No additional agents were used.

## 2026-11-15

### Configured spam screening fails closed (round 97 B31: 65, 66)

- Completed `indieweb-configured-spam-policy-load-failure` and
  `indieweb-spam-decision-strict-result-contract` on fresh `origin/develop`.
  Both boundaries remained applicable after round 96.
- Load configured spam policies inside each processing attempt's controlled
  outcome boundary. Import/constructor failures and unusable checkers fail
  processing instead of silently disabling screening. Explicit retries reload
  the policy and can recover on the same row; falsy checker instances still run.
- Require a mapping with an exact boolean decision and optional finite numeric
  confidence in [0, 1], excluding booleans. Copy accepted mappings to a dict,
  retain valid JSON metadata and reject malformed metadata before persistence.
  Failed attempts clear verification without publishing snapshots/children or
  success signals, and preserve previous parsed fields and spam diagnostics.
- Regression proof: six load-failure cases failed before slice 65's fix;
  62 malformed-decision/mapping cases failed before slice 66's fix.
  Local HTTP/checker doubles exercise the real processor, outcome persistence,
  post-commit notification boundary and correction/retry path.
- Documentation: `docs/webmention.rst` and the `SpamChecker.check` contract;
  security guidance in `AGENTS.md`, completion pointer in `BACKLOG.md` and
  pending release notes in `docs/changelog.rst` Unreleased. No version/schema
  change. Cross-family review and merge remain with the external reviewer;
  no review agent, Claude CLI, GitHub Actions or work-app writes were invoked.
- Validation: `uv sync --frozen --python 3.13`; `just check` passed (Ruff,
  mypy: 66 source files; full pytest: 3,405 passed, 68 configured skips under
  default in-memory settings, 94.41% coverage against the 88% gate, 10 SQLite
  ResourceWarnings). `just hooks` and strict
  `uv run sphinx-build -W -b html docs docs/_build/html` passed.
- Migration-enabled validation: `uv run pytest --migrations --no-cov
  tests/test_webmention_spam_policy.py -q`: 90 passed;
  `uv run tox -e storage-sqlite`: 263 passed, one PostgreSQL-only row-lock skip.
  `uv run python -m django check --settings=tests.settings` and
  `uv run python -m django makemigrations --check --dry-run
  --settings=tests.settings` passed. No required local gate was sandbox-blocked.
  Check logs remain outside the clone in the worker's private coordination
  log directory. No additional agents were used.

## 2026-11-15

### Micropub decoded paths and exclusive local publication (round 100 B14)

- Recheck local absolute-path shape at every percent-decoding round and use
  strict UTF-8 decoding before passing update/delete/undelete URLs to handlers.
  Preserve ordinary encoded characters and the original handler URL.
- The filesystem example stages, flushes and syncs complete post bytes, then
  publishes with an exclusive hardlink. Concurrent slug collisions preserve
  one complete winner; Python interruptions clean only the caller's stage.
- Before the fixes, 18 endpoint regressions forwarded invalid paths and the
  synchronized two-writer test reported two successful publications. They
  pass after the fixes, together with the staged-interruption regression.
- Documentation: `docs/micropub.rst` explains decoding, hardlink requirements,
  permissions, trusted-directory assumptions and abandoned-stage recovery.
  Release notes: `docs/changelog.rst` Unreleased; no version/schema change.

### Storage compensation and h-card byte admission (round 100 B15)

- The storage example deletes only the alternate object named by that call's
  successful save. A cleanup failure raises an explicit uncertainty error with
  the returned name and chains the cause, leaving the original target intact.
  A real local `FileSystemStorage` collision also retains the original bytes.
- Admit aggregate UTF-8 key/scalar bytes (256 KiB) before normalization and raw
  HTML bytes (1 MiB) before mf2py. Retain shared depth/node budgets, controlled
  `invalid_h_card` errors, model admission and unchanged ordinary nested cards.
- Before the fixes, both storage compensation cases and 12 byte-budget
  regressions failed. Boundary tests count multibyte keys/values and scalars;
  oversized values/keys are refused before normalization and HTML before parsing.
- Documentation: storage ownership/backend requirements in `docs/micropub.rst`,
  resource budgets in `docs/h-card.rst`, completion pointer in `BACKLOG.md`;
  release notes in `docs/changelog.rst` Unreleased. No version/schema change.
- Shared validation: locked dependencies, Python 3.13 / Django 6.1; `just test`
  passed (3,456 passed, 68 configured skips, 10 SQLite ResourceWarnings;
  94.43% coverage against 88%). After adding the real-storage regression,
  `uv run pytest tests/test_static_site_micropub_examples.py --no-cov -q`
  passed all 16 example tests. `just typecheck`, `uv run ruff check .`,
  `uv run ruff format --check .`, `uv run prek run --all-files` and strict
  `uv run sphinx-build -W -b html docs docs/_build/html` passed.
  No required local gate was sandbox-blocked. Review and merge remain with
  the external reviewer; no Claude CLI, review agent or GitHub Actions run.

## 2026-11-16

### Bound parser and display memory (round 107 B39)

- `hcard-parser-resource-isolation`: extract HTML h-cards in the existing
  bounded child protocol and share Webmention admission slots. Translate worker
  refusal to value-free `invalid_h_card`; preserve first-card selection,
  relative URLs, normalization and existing property admission. Six new tests
  failed before the fix; the focused h-card suite passes 102 cases, including
  a real hanging/expanding child and unchanged synthetic stored profile data.
- `webmention-display-join-amplification-removal`: stream a standard ORM
  `UNION ALL` of parent/child projections. Transfer each parent body once,
  preserve one-statement moderation consistency, exact-string admission,
  ordering, deferred ingestion fields and duplicate suppression. The pre-fix
  transfer regression observed 40 copies for 40 children; it now observes one.
- Validation: `just check` (3,525 passed, 68 skipped, 94.52% coverage);
  `uv run tox -e py313-django52-migrations,storage-sqlite` (both passed;
  required file-SQLite moderation snapshot races included);
  `PREK_HOME=/Users/jochen/workspaces/ws-cx-cx-r107-django-indieweb/.cache/prek uv run prek run --all-files`;
  `uv run sphinx-build -W -b html docs docs/_build/html`.
- PostgreSQL blocked: `INDIEWEB_TEST_POSTGRES_PORT=55427 uv run tox -e storage-postgres`
  cannot connect to the disposable server. Both plain `initdb` and explicit
  mmap initialization failed at `shmget` with exhausted shared memory IDs
  (`No space left on device`). The outside clerk must rerun this lane.
- Merge follow-up: the clerk ran `uv run tox -e storage-postgres` against a
  disposable Docker PostgreSQL 17 (host SysV shared memory was exhausted).
  It first failed 6 display tests: PostgreSQL renders the snapshot as
  `(SELECT ...) UNION ALL (SELECT ...)`, so the SELECT-prefix probes saw no
  statement. With parenthesis-tolerant probes the lane passed 375 tests
  (one statement, one parent-body transfer, snapshot consistency).
- Docs: h-card and Webmention resource/display contracts and development
  test commands updated; Unreleased changelog and backlog synchronized;
  no schema change or version bump. Existing storage lanes include the new
  display transfer/query regressions; no new matrix entries or workflows.

### Fence parser admission slots (round 107 B40)

- `parse-slot-named-directory-authority`: after nonblocking flock, recheck
  the directory's named identity and private ownership/type, then the slot's
  named identity, permissions, ownership, regular type and single link.
  Refuse displaced ownership before starting a worker and close descriptors.
  Three pre-fix regressions admitted a worker after directory/slot replacement
  or permission changes. Existing process-death capacity inheritance passes.
- `parse-slot-configuration-work-ceiling`: accept only integer concurrency
  settings from 1 through 64, with a default of 2 for all invalid types/ranges
  before filesystem work. Charge directory setup, every scan and final
  acquisition to one monotonic deadline; close even an acquired late slot.
  Seven new cases failed before this fix; the complete focused parser/slot
  suite passes 153 tests, including synthetic filesystem cost and contention.
- Validation: `just check` (3,542 passed, 68 skipped, 94.53% coverage);
  `uv run tox -e py313-django52-migrations,storage-sqlite` (both passed,
  storage lane 374 passed, 1 skipped); configured hooks with private
  `PREK_HOME`; strict `uv run sphinx-build -W -b html docs docs/_build/html`;
  Django system checks and `makemigrations --check --dry-run` (no changes).
  PostgreSQL was blocked in the sandbox; the clerk's merge rerun passed (see B39).
- Docs: parser admission resource contract and configuration domain updated;
  Unreleased changelog and backlog synchronized; no schema or version change.
- Final supported matrix: all ten environments passed with
  `uv run tox -p 2 -e py311-django52,py312-django52,py313-django52,py314-django52,py312-django60,py313-django60,py314-django60,py312-django61,py313-django61,py314-django61`.
  Each completed 3,542 tests with 68 conditional skips and passed the 88%
  coverage gate. Together with the migration and storage lanes above, all
  twelve default tox environments passed. PostgreSQL was not available.

### Hold static-site publication directories (round 113 B26, slice 51)

- `static-site-publication-held-directory-authority`: walk/create the root and
  post parents with no-follow directory descriptors; stage, exclusively link
  and clean up relative to the held publication directory. Directory swaps
  cannot redirect writes or cleanup; ordinary slug collisions remain exclusive.
- Regression proof: all five new directory-swap tests failed on unchanged
  develop (root/post-parent swaps at link, successful/failed link cleanup,
  symlink substitution during descent).
- Validation: `uv run pytest tests/test_static_site_micropub_examples.py --no-cov -q`;
  full bundle gates are recorded with slice 52 below.
- Docs: static-site platform, directory authority and recovery contract in
  `docs/micropub.rst`; release notes in `docs/changelog.rst` Unreleased.
  Backlog synchronized; no version or schema change.

### Persist static-site publication directories (round 113 B26, slice 52)

- `static-site-publication-directory-durability`: after file fsync, exclusive
  link and stage removal, fsync the held publication directory and all parents
  in child-to-parent order, covering newly created roots/post directories.
  Post-link filesystem failures preserve the post and raise a distinct
  `StaticSitePublicationUncertainError` with its path and inspection/retry advice.
- Merge review follow-up: traverse-only ancestors above the content root (for
  example a 0711 home directory) are descended with a search-only descriptor
  (`O_PATH`/`O_SEARCH`) and left unsynced instead of failing every publication;
  two new traverse-only regressions failed before this follow-up.
- Merge review follow-up: directory syncing is limited to the content root tree
  and the parents of root directories the call created, so pre-existing
  ancestors on other mounts (for example squashfs, which rejects directory
  fsync) cannot turn every publication uncertain; one new ancestor regression
  and the updated sync-order test failed before this follow-up.
- Regression proof: four durability/cleanup cases failed before this fix.
  The focused example suite passes 30 tests (with the merge review follow-ups), including safe pre-link retry,
  post-link leaf/ancestor sync failures, cleanup failure, descriptor closure,
  no-clobber retry and the existing synchronized two-writer collision test.
- Docs: static-site durability/platform and uncertain-outcome recovery in
  `docs/micropub.rst`; release notes in `docs/changelog.rst` Unreleased.
  Backlog synchronized; no version or schema change.
- Validation: `just check` (3,552 passed, 68 conditional skips, 94.53%
  coverage against 88%; Ruff and MyPy passed);
  `MYPYPATH=src uv run mypy examples/static_site_micropub.py`;
  `uv run ruff format --check .`;
  `PREK_HOME=/Users/jochen/workspaces/ws-cx-cx-r113-django-indieweb/.cache/prek uv run prek run --all-files`;
  strict `uv run sphinx-build -W -b html docs docs/_build/html`.
- Supported matrix: `uv run tox -p 2` passed all twelve default environments
  (Python 3.11–3.14 / Django 5.2, Python 3.12–3.14 / Django 6.0 and 6.1,
  real migrations and required file-SQLite storage regressions).
  No required local gate was sandbox-blocked. PostgreSQL is opt-in and is
  unrelated to these filesystem-only example changes.

## 2026-11-17

### Confine debug-client credentials (round 131 B06, slice 12)

- Validate the configured HTTP(S) origin and reject userinfo, query/fragment,
  malformed ports and ambiguous URL characters. Compare scheme, hostname and
  effective port before each request and GET redirect. Never follow POST
  redirects; same-origin login/logout 302/303 completion needs no navigation.
- Regression proof: 46 cases failed on unchanged develop. The expanded
  `uv run pytest tests/test_debug_client.py --no-cov -q` passes 54 tests,
  using real Requests redirect machinery over a socket-free adapter.
  Cross-host/port/scheme 307/308 cannot replay passwords, codes or tokens;
  refused login stops the flow and fixed diagnostics contain no canaries.
- Validation: Ruff, mypy, configured hooks (private `PREK_HOME`) and strict
  `uv run sphinx-build -W -b html docs docs/_build/html` passed. Shared full
  suite/matrix results are recorded with the following slice.
- Docs: debug-helper usage/security in `docs/development.rst`, README pointer,
  `docs/changelog.rst` Unreleased and BACKLOG completion pointer. No version
  bump, schema change or owner decision; external review/integration follows.

### Match the debug-client bearer wire contract (round 131 B06, slice 13)

- Send the Micropub token as `Authorization: Bearer ...`, keeping it out of
  form/content properties. Replace the incorrect form-field assertion and
  route real Requests-prepared bytes/headers through Django middleware and
  the real authentication/create view to an isolated host content handler.
- Regression proof: six assertions failed before the header fix, including
  the real endpoint returning 401 for the active create-scoped token. The
  final `uv run pytest tests/test_debug_client.py --no-cov -q` passes 61 tests:
  valid create reaches the handler with 201; missing/revoked credentials and
  inactive owners receive 401, wrong scope 403. Stored properties and stdout
  contain no credential; redirect confinement remains covered after the fix.
- Also reproduced value-bearing errors in Requests' preparation of a disabled
  POST redirect (307/308 with a malformed port). Catch transport/preparation
  errors with fixed diagnostics and suppress their private exception context;
  two additional regressions cover this boundary without a second request.
- Shared validation: `just check` passed (Ruff, mypy; 3,863 tests passed,
  77 conditional skips, 94.61% coverage against the 88% gate; 10 existing
  SQLite ResourceWarnings). Configured `uv run prek run --all-files` with
  workspace `PREK_HOME`, strict `uv run sphinx-build -W -b html docs
  docs/_build/html`, `uv run python -m django check --settings=tests.settings`
  and `uv run python -m django makemigrations --check --dry-run
  --settings=tests.settings` passed.
- Docs: bearer transport and regression command in `docs/development.rst`,
  release notes in `docs/changelog.rst` Unreleased; BACKLOG synchronized.
  No version bump, schema change or owner decision. Local branch only;
  external cross-family review and integration remain with the merge clerk.
- Supported matrix: all twelve existing environments passed across
  `uv run tox -p 2` and the final `uv run tox -e py314-django61` retry.
  The initial Python 3.14/Django 6.1 run collected an intermediate test
  expectation while the final diagnostics regression was being refined;
  its clean full rerun passed 3,863 tests with 77 conditional skips.
  The other full Python/Django lanes and migrations lane passed 3,861 tests
  with 77 skips; required file-SQLite storage passed 609 with two skips.
  After the final diagnostics guard, all nine other Python/Django combinations
  also passed all 61 helper tests using `uv run tox -p 2 -e
  py311-django52,py312-django52,py313-django52,py314-django52,py312-django60,py313-django60,py314-django60,py312-django61,py313-django61
  -x 'testenv.commands=pytest tests/test_debug_client.py --no-cov -q'`.
- Parallel coverage files were temporarily isolated per environment;
  `tox.ini` is unchanged in the delivered branch. The full retry used
  `-x 'testenv.setenv+=COVERAGE_FILE=/Users/jochen/workspaces/ws-cx-cx-r131-django-indieweb/django-indieweb/.tox/py314-django61/.coverage'`.
  Tool caches were private to the workspace where needed. No required local
  gate was sandbox-blocked; optional PostgreSQL storage is unrelated to this
  helper-only change. Check receipts are outside the clone in the private
  coordination log directory. No review agent or remote mutation was run.

### Keep netrc and proxy settings away from the debug client (round 131 B06, merge review)

- Merge review found that Requests' default `trust_env` let a `~/.netrc` /
  `NETRC` entry for the development host replace the Micropub Bearer header
  with HTTP Basic auth and send the stored netrc password. The helper session
  now sets `trust_env = False`, which also ignores proxy environment
  variables, and keeps HTTPS verification on while still honoring an explicit
  private CA from `REQUESTS_CA_BUNDLE` or `CURL_CA_BUNDLE`.
- Regression proof: `test_netrc_cannot_replace_bearer_or_leak_its_password`
  failed without the `trust_env` line; it also asserts that no proxy reaches
  the transport. Two further tests cover the CA-bundle variables and the
  verification default. `uv run pytest tests/test_debug_client.py --no-cov -q`
  now passes 65 tests.
- Validation after the fix: `just check` passed (3,867 tests, 77 conditional
  skips, 94.60% coverage); `uv run prek run --all-files` and strict
  `uv run sphinx-build -W -b html docs ...` passed; the helper tests passed in
  all ten Python/Django tox environments with
  `-x 'testenv.commands=pytest tests/test_debug_client.py --no-cov -q'`.
  The earlier slice 12/13 counts (54/61 helper tests, 3,863 suite tests)
  describe the state before this follow-up.
- Docs: `docs/development.rst` and `docs/changelog.rst` Unreleased.

## 2026-11-19

### Keep pinned TLS connection identity per origin (round 148 B16)

- Disable keep-alive for owned pinned transports so each HTTPS connection
  verifies the intended hostname even when several origins share an IP.
- Validation: `uv run --frozen pytest --no-cov -q tests/test_http_client.py tests/test_websub.py`.
  The publisher regression first failed on the idle connection limit. It
  exercises the HTTP pool with a fake network stream and checks that each
  connection starts TLS with hostname and certificate verification enabled.
- Docs: `docs/configuration.rst`, `docs/websub.rst`, and `docs/changelog.rst` Unreleased.

### Resolve once per guarded redirect hop (round 148 B16)

- Let request preparation validate and pin each redirect target and each
  initial publisher request. Preserve strict origin checks and redirect
  error handling.
- Validation: `uv run --frozen pytest --no-cov -q tests/test_http_client.py
  tests/test_websub.py tests/test_websub_boundaries.py`. Three lookup-count
  cases failed before the fix. The suite also checks that rejected destinations
  never reach transport.
- Docs: `docs/websub.rst` and `docs/changelog.rst` Unreleased.

### Notify each configured WebSub hub once (round 148 B17)

- Deduplicate identical validated hub URLs in first-seen order for discovery
  and publisher requests. Keep distinct URLs on the same host.
- Validation: `uv run --frozen pytest --no-cov -q tests/test_websub.py
  tests/test_notify_websub_command.py tests/test_websub_templatetags.py
  tests/test_maintenance_boundaries.py`. All six command cases failed before
  deduplication and verify counts for successful and failed responses.
- Docs: `docs/configuration.rst` and `docs/changelog.rst` Unreleased.

### Bound configured WebSub hub inventory (round 148 B17)

- Admit up to 16 publisher entries before rendering discovery links or
  opening a client for notifications. Count entries before deduplication and
  consume at most 17 items from an oversized iterable.
- Validation: `uv run --frozen pytest --no-cov -q tests/test_http_client.py
  tests/test_websub*.py tests/test_notify_websub_command.py
  tests/test_maintenance_boundaries.py` passed (377 passed, 4 skipped).
  Both oversized-inventory cases failed before enforcing the limit.
- Docs: `docs/configuration.rst` and `docs/changelog.rst` Unreleased.

### Preserve live historical resend claims (round 150 B10)

- A current-target completion updates outbound history without clearing a live
  resend claim. The historical owner still settles its claimed attempt.
- Validation: `uv run pytest --no-cov -q tests/test_outbound_state.py
  tests/test_round90_outbound.py` (28 passed, 3 skipped). The interleaved
  resend test failed before the fix.
- Docs: `docs/webmention.rst` and `docs/changelog.rst` Unreleased.

### Advance the outbound success watermark independently (round 150 B10)

- A late success advances the success watermark while keeping newer outcome
  diagnostics and failure counts. A failure older than that success cannot add
  a pruning strike.
- Validation: `uv run pytest --no-cov -q tests/test_outbound_state.py
  tests/test_round90_outbound.py tests/test_webmention_sender.py`
  (183 passed, 3 skipped). The pruning regression failed before the fix.
- Docs: `docs/webmention.rst` and `docs/changelog.rst` Unreleased.

### Share one WebSub lease observation time (round 150 B11)

- The CLI uses its header timestamp for selection and expiry classification even
  when a query returns after a lease expires.
- Validation: `uv run pytest --no-cov -q tests/test_round92_maintenance.py
  tests/test_round92_delivery.py tests/test_maintenance_boundaries.py
  tests/test_websub_subscriber.py` (152 passed). The query-clock regression
  failed before the fix.
- Docs: `docs/websub.rst` and `docs/changelog.rst` Unreleased.

### Read legacy WebSub replay history on the writer (round 150 B11)

- The deprecated replay check and atomic acceptance use the same routed write
  database and agree at the exact expiry boundary and just after it.
- Validation: `uv run pytest --no-cov -q tests/test_round96_replay.py
  tests/test_websub_database_boundaries.py tests/test_websub_delivery_admission.py
  tests/test_websub_subscriber.py` (139 passed, 4 skipped). The split-routing
  regression failed before the fix.
- Docs: `docs/websub.rst` and `docs/changelog.rst` Unreleased.

## 2026-11-19

### Keep guarded redirects and terminal bodies consistent (round 152 B08)

- The shared HTTP helper controls each redirect hop and keeps terminal
  redirect bodies under the configured byte limit and deadline.
- Validation: `uv run --frozen pytest --no-cov -q tests/test_http_client.py`
  (80 passed). Both regressions failed before their fixes.
- Docs: `docs/webmention.rst`, `docs/websub.rst` and
  `docs/changelog.rst` Unreleased.

### Decode WebSub signature and length headers consistently (round 152 B09)

- Compare valid hexadecimal HMAC digests independently of letter case and
  reject oversized decimal lengths before the callback reads the body.
- Validation: `uv run --frozen pytest --no-cov -q tests/test_websub_subscriber.py
  tests/test_websub_boundaries.py tests/test_websub_signed_deliveries.py`
  (170 passed). Both regressions failed before their fixes.
- Docs: `docs/websub.rst`, `docs/configuration.rst` and `docs/changelog.rst`
  Unreleased.

## 2026-11-24

### Report invalid endpoint rate limits (round 181 B06)

- The Django security check reports unknown endpoint keys and uses the same
  settings parser as the endpoints without accessing the cache.
- Validation: `uv run --frozen pytest --no-cov -q tests/test_rate_limiting.py
  tests/test_round93_lookup.py` passed (88 tests). Both new invalid-setting
  cases failed before the fix. `just check` passed (3918 tests, 77 skipped).
- Review follow-up: `INDIEWEB_RATE_LIMITS = False` disables limits like
  `None`, and a test keeps the check's endpoint keys in step with the
  `rate_limit_key` values of the built-in views.
- Docs: `docs/configuration.rst` and `docs/changelog.rst` Unreleased.

### Require a boolean WebSub signature policy (round 181 B06)

- Django reports malformed signature settings and WebSub still requires
  signatures. A boolean `False` explicitly opts out for subscriptions
  without a secret.
- Validation: `uv run --frozen pytest --no-cov -q
  tests/test_websub_signed_deliveries.py tests/test_websub_delivery_admission.py`
  passed (51 tests, 4 skipped). All seven new malformed-setting cases failed
  before the fix. `just check` passed (3926 tests, 77 skipped).
- Docs: `docs/configuration.rst`, `docs/websub.rst` and `docs/changelog.rst`
  Unreleased.

### Retain Micropub example state across requests (round 182 B07)

- The explicitly configured example keeps entries in the current process.
  Its local create location works with source and mutation requests. Django
  settings overrides and the explicit reset hook clear the example state.
- Validation: the request round trip failed before the fix. The handler
  configuration tests and source scope regressions passed together (16
  tests). Ruff and mypy passed.
- Docs: README, Micropub, configuration, tutorial and changelog Unreleased.

### Copy Micropub example entries at state boundaries (round 182 B07)

- The example takes ownership of nested property values and returns
  independent snapshots from create, source, list, update, and undelete.
- Validation: both new tests failed before the fix. The Micropub creation,
  configuration, and endpoint tests passed together (202 tests).
  Ruff and mypy passed.
- Docs: Micropub guide and changelog Unreleased.

### Reject empty Micropub canonical origin delimiters (round 182 B25)

- The shared parser rejects query and fragment markers before URL
  normalization, including markers with empty values.
- Validation: all three delimiter cases failed before the fix. The
  Micropub action URL tests passed (111 tests), as did Ruff and mypy.
- Docs: configuration and changelog Unreleased.

### Keep invalid Micropub origins fail-closed when logging fails (round 182 B25)

- Absolute actions keep their ordinary refusal when the diagnostic sink
  raises. The process attempts one value-free diagnostic and Django still
  reports the invalid configuration.
- Validation: both diagnostic failure cases failed before the fix. The
  Micropub action URL tests passed (113 tests), as did Ruff and mypy.
- Docs: configuration and changelog Unreleased.

### Validate WebSub prune reference time awareness (round 184 B11)

- Reject naive reference times before querying delivery attempts when timezone
  support is enabled. Keep naive times usable with timezone support disabled.
- Validation: both rejection cases failed before the fix. All 38 pruning tests
  passed with `uv run --no-sync pytest --no-cov tests/test_prune_websub_delivery_attempts.py`.
- Docs: WebSub retention guide and changelog Unreleased.

### Report invalid WebSub delivery type configuration (round 184 B11)

- Register the value-free Django security error `indieweb.E006` for malformed
  WebSub delivery type allowlists.
- Validation: seven new diagnostic cases failed before the fix.
  `uv run --no-sync pytest --no-cov tests/test_websub_delivery_types.py
  tests/test_websub_subscriber.py tests/test_websub_signed_deliveries.py` passed
  all 148 tests.
- Docs: configuration guide and changelog Unreleased.

## 2026-11-24

### Settle outbound failure streaks in attempt order (round 186 B11)

- Persist failure timestamps and remove failures that precede the latest
  accepted success before applying the historical drop threshold.
- Validation: the six completion orders exposed two incorrect counts before
  the fix. The SQLite sender and outbound state regressions pass.
- Bound the stored failure start times to 32 per target. Older failures fold
  into the oldest kept start time without changing the streak total.
- Docs: overlapping outbound history and changelog Unreleased.

### Use the outbound writer for Salmention history (round 186 B11)

- Resolve the write alias for both preview and resend selection, and keep
  historical claims, completion and pruning on that alias.
- Validation: the split-alias tests failed before the fix and pass for dry-run
  and real resends with a lagging replica.
- Docs: resend provenance and changelog Unreleased.

## 2026-11-25

### Stream rendered link checks (round 188 B24)

- Walk the parsed HTML tree in document order so target and Vouch checks can
  stop at the first matching rendered anchor.
- Validation: both early-stop regressions failed on the previous traversal.
  All 21 focused tests passed after the fix, including malformed-head and
  hidden-ancestor cases.
- Docs: Webmention source link verification and changelog Unreleased.

### Run the parser memory watchdog in compatibility mode (round 188 B24)

- Start the RSS backstop when OS limit setup fails in compatibility mode and
  the resource module can measure RSS. The default policy still refuses
  before parsing.
- Validation: the compatibility regression with RSS available failed before
  the fix. All 14 focused worker entry point and watchdog tests passed after
  the fix.
- Shared bundle gates on Python 3.13: `just check` (3972 passed, 78 skipped,
  94.83% coverage), `just hooks` (with a workspace `PREK_HOME`), and
  `uv run sphinx-build -W -b html docs docs/_build/html` passed.
- Docs: parser resource limits in the Webmention and configuration guides,
  plus changelog Unreleased.

### Preserve Salmention delivery errors when claim cleanup fails (round 190 B02)

- Attempt owner-checked cleanup after a delivery exception and emit a fixed
  warning if cleanup fails. The original exception propagates and the lease
  remains eligible for takeover after expiry.
- `uv run pytest --no-cov -q tests/test_round90_outbound.py -k delivery_error_survives`
  reproduced the masked exception before the fix and passed both cases after it.
- Updated historical resend reservations and changelog Unreleased.

### Bind queued Webmentions to the admitted row (round 190 B02)

- Load the row by primary key on the selected writer and settle on that alias.
  A missing row raises `Webmention.DoesNotExist` at lookup or settlement.
- `uv run pytest --no-cov -q tests/test_webmention_database_authority.py tests/test_webmention_processor.py -k queued`
  passed all seven cases. The replacement-row regression failed before the fix.
- Updated Webmention queue integration, receive database routing, and changelog
  Unreleased.

### Preserve parent verification when child error logging fails (round 190 B03)

- Roll back the child savepoint, guard the redacted diagnostic, and continue
  with the parent snapshot and post-commit notification.
- `uv run pytest --no-cov -q tests/test_nested_response_queries.py -k processor_nested_failure`
  reproduced the log sink failure before the fix. Both cases passed afterward,
  including the committed parent and notification.
- Updated nested response write failures and changelog Unreleased.

### Recheck Salmention expiry after reserving the completion write (round 190 B03)

- Reserve the claim owner's row with a no-op write, then check the current
  lease expiry before settling any history or clearing the claim.
- `uv run pytest --no-cov -q tests/test_round90_outbound.py -k lease_expiring_during_write`
  reproduced the stale settlement before the fix. The regression passed
  after it, including the comparison of every stored field.
- Updated historical resend reservations and changelog Unreleased.

### Admit outbound discovery budgets before opening a client (round 192 B21)

- Use the default for timeout settings outside the finite float range and
  refuse expired discovery deadlines before creating an HTTP client.
- `uv run pytest --no-cov -q tests/test_webmention_sender.py -k 'total_timeout or falls_back_before_creating_owned_client or expired_deadline_does_not_create_client'`
  passed. Both new ownership tests failed before the fix.
- Updated outbound timeout configuration, Webmention usage and changelog Unreleased.

### Retire both Webmention parse-slot descriptors (round 192 B21)

- Attempt both closes, preserve the worker rejection and report a cleanup
  fault after a successful parse as unavailable capacity.
- `uv run pytest --no-cov -q tests/test_parse_slot_capabilities.py tests/test_parse_slot_limits.py`
  passed. All three injected slot-close cases failed before the fix.
- Updated parse isolation documentation and changelog Unreleased.

### Count worker launch and decoding in the parse wall limit (round 197 B11)

- Start one monotonic deadline after slot acquisition. Give the child only
  the time remaining after launch and reject results decoded at or after expiry.
- The three launch, remaining-budget and decode cases failed before the fix.
  They pass with the existing timeout and slot-release tests via
  `uv run pytest --no-cov -q tests/test_webmention_parse_isolation.py -k 'worker_wall_deadline_covers_launch_and_decode or wall_clock_limit_ends_the_analysis or parse_capacity_released_after_worker_failure'`.
- Updated the Webmention and configuration guides and changelog Unreleased.

### Recheck the Webmention parse result size after reading (round 197 B11)

- Reject oversized receipts and receipts that differ from the measured file
  size before decoding.
- Growth past the cap, growth within the cap and shrinkage failed before
  the fix and pass via
  `uv run pytest --no-cov -q tests/test_webmention_parse_isolation.py -k 'result_size or result_larger or receipt_must_match_admitted_size'`.
- Updated the Webmention and configuration guides and changelog Unreleased.

### Preserve static Micropub errors through directory teardown (round 201 B07)

- Close all held directory descriptors in reverse order. Preserve the
  initiating exception and attach close failures as diagnostics.
- `uv run pytest --no-cov -q tests/test_static_site_micropub_examples.py -k retires_all_directories`:
  the collision regression failed before the fix and both cases passed after it.
- Updated the Micropub publication recovery guide and changelog Unreleased.

### Validate static Micropub paths before adapter writes (round 201 B07)

- Reject absolute, parent-relative and empty document paths in all three
  example handlers before writing.
- `uv run pytest --no-cov -q tests/test_static_site_micropub_examples.py`
  passed. All eight invalid-path cases failed before the fix.
- Updated the Micropub storage examples guide and changelog Unreleased.

### Bind Webmention display rows to the statement database (round 201 B08)

- Resolve the read alias once and bind both projections and hydrated model
  types to it, keeping the single-statement moderation snapshot.
- `uv run pytest --no-cov --migrations -q tests/test_webmention_display_snapshot.py -k deferred_fields_use_the_statement_database`
  failed before the fix because both deferred fields read the wrong replica.
  The same test passed after the fix.
- Updated the Webmention display query guide and changelog Unreleased.

### Deduplicate nested Webmention display by URL alias (round 201 B08)

- Compare each verified child's identity and response URL with the same keys
  from earlier displayed children. Keep direct Webmention suppression and
  render order.
- `uv run pytest --no-cov --migrations -q tests/test_webmention_templatetags.py`
  passed, including first-render priority and direct-source suppression.
  The shared-response-URL case rendered twice before the fix.
- Updated the Webmention rendering guide and changelog Unreleased.

### Reserve the SQLite writer before reloading a Webmention (round 202 B05)

- Acquire the writer reservation before reading the current row on SQLite.
  Preserve receipt ordering and keep outcome collection outside the transaction.
- The two-connection WAL regression failed with a locked database before the
  change and passed in `tests/test_webmention_database_authority.py` with
  `DJANGO_INDIEWEB_TEST_SQLITE_PATH` set to a temporary file.
- Updated the receive database routing guide and changelog Unreleased.

### Reserve the SQLite writer before selecting WebSub prune batches (round 202 B05)

- Reserve the writer with a zero-row update before each batch read. Keep the
  same retention cutoff and batch size limit.
- The two-connection WAL regression failed with a locked database before the
  change. It passed with the surrounding tests in
  `tests/test_round92_maintenance.py` and `tests/test_prune_websub_delivery_attempts.py`
  with `DJANGO_INDIEWEB_TEST_SQLITE_PATH` set to a temporary file.
- Updated the WebSub maintenance limits guide and changelog Unreleased.

### Log primary Webmention outcomes after commit (round 202 B05)

- Send the redacted diagnostic after commit on the selected writer. A failing
  log handler leaves the committed status, receipt watermark, Vouch and success
  notification intact.
- A raising handler reproduced the failure for failed, spam and verified
  outcomes. Those cases pass with the rollback and redaction checks in
  `tests/test_webmention_database_authority.py` and `tests/test_log_redaction.py`.
- Updated the receive database routing guide and changelog Unreleased.

### Reuse command link extraction during Webmention selection (round 205 B11)

- Parse the source once for the URL count and selection in all four command
  modes. Apply the same safety, same-host and fanout policy to the extracted
  hrefs and preserve current-before-history ordering.
- The four cases in `test_command_parses_source_once_for_count_and_selection`
  failed on the second parse before the change. The focused command,
  admission, privacy and sender suites then passed (282 tests).
- `uv run pytest` passed with 4,068 tests and 94.50% coverage.
- Updated `docs/webmention.rst` and changelog Unreleased.

### Report an exhausted source budget after empty Webmention selection (round 205 B11)

- Return the existing source deadline result when ordinary send selection
  exhausts the budget and finds no targets. Keep target-specific deadline
  receipts for nonempty selections.
- `test_command_reports_deadline_when_selection_returns_no_targets` failed
  when the command returned success before the fix.
- `uv run --no-sync pytest --no-cov -q tests/test_send_webmentions_command.py
  tests/test_round90_outbound.py` passed (44 passed, one storage-only test skipped).
- The `py313-django52-migrations` tox lane passed with 4,069 tests.
- Updated `docs/webmention.rst` and changelog Unreleased.

### Admit successfully fetched empty Webmention sources (round 208 B07)

- Treat an empty fetched body as zero current links so Salmention resends
  can still select historical targets. A failed fetch still raises a command error.
- The empty-fetch preview regression failed before the fix and passed after
  it alongside the failed-fetch check in `tests/test_send_webmentions_command.py`.
- Updated the management command guide in `docs/webmention.rst` and changelog Unreleased.

### Report a deadline exceeded during the final dry-run discovery (round 208 B07)

- Check the ordinary preview's budget again after discovery. A late result
  raises a command error and preserves earlier target lines.
- The expired-budget case failed before the fix. Both it and the ordinary
  missing-endpoint case passed in the 26-test command suite.
- Updated the management command guide in `docs/webmention.rst` and changelog Unreleased.

### Preserve Webmention source fetch results on client close failure (round 208 B07)

- Keep the HTML or failure result when closing a sender-owned client raises.
  Emit a fixed warning and preserve the result even if the log sink fails.
- All four close-failure cases raised before the fix. The source-fetch and
  discovery cleanup checks passed after it, including caller-owned clients.
- Updated the sender guide in `docs/webmention.rst` and changelog Unreleased.

## 2026-11-27

### Preserve verification when snapshot error logging fails (round 232 B07)

- Isolate a failing snapshot diagnostic from the writer transaction so the
  verified parent, synchronized children, and receive notification survive.
- The new transactional regression raised the logging handler's error before
  the fix. It passed with the receive notification and ordinary snapshot
  failure tests using `uv run pytest --no-cov -q tests/test_receive_notifications.py tests/test_webmention_processor.py::TestWebmentionProcessor::test_processor_preserves_verified_status_when_source_snapshot_write_fails`.
- Updated the snapshot recovery guide in `docs/webmention.rst` and changelog Unreleased.

### Keep the WebSub prune receipt after a host commit hook fails (round 232 B07)

- Report the committed deletion count when an ordinary exception escapes a
  host commit hook and chain the original exception. A runtime error before
  the current batch commits still propagates directly.
- The new runtime-error callback case raised without a receipt before the
  fix. `uv run pytest --no-cov -q tests/test_prune_websub_delivery_attempts.py`
  passed all 47 cases after the fix, including rollback and committed-count checks.
- Updated the pruning guide in `docs/websub.rst` and changelog Unreleased.
- Review follow-up: the snapshot diagnostic now runs in a robust commit hook
  after the receive commits, so a handler that writes to the same database
  cannot roll back verification. A batch that committed with zero deletions
  also reports its count when its host callback raises. Both regressions failed
  before the follow-up.

## 2026-11-30

### Count only WebSub delivery attempts in prune receipts (round 240 B10)

- Count deleted attempt rows using Django's per-model totals. Host diagnostics
  still cascade, and the receipt still tracks batch commits.
- The new regression deleted two diagnostic rows and one attempt before the
  fix but reported three attempts. It reports one after the fix. The pruning
  suite passed with `uv run pytest --no-cov -q tests/test_prune_websub_delivery_attempts.py`.
  The cascade regression also passed on PostgreSQL with migrations enabled.
- Updated the operator notes in `README.rst` and `docs/websub.rst` and the
  Unreleased changelog.

### Canonicalize outbound failure clocks (round 245 B08)

- Store equivalent aware attempt starts in the same UTC bucket before folding
  older failures.
- `uv run pytest --no-cov -q tests/test_outbound_state.py -k 'clocks_at_the_same_instant or failure_streak or stay_bounded'`
  covers offset coalescing, late success, and the bucket limit.
- Updated the Webmention guide and changelog Unreleased.

### Repair restored outbound failure buckets (round 245 B08)

- Validate restored buckets and recover the unrepresented aggregate at the
  last known attempt before settling new outcomes.
- `uv run pytest --no-cov -q tests/test_outbound_state.py -k repairs_restored`
  covers malformed and partial histories, late success, and subsequent failure.
- Legacy rows that only carry an aggregate settle without the repair warning.
- Updated the Webmention guide and changelog Unreleased.

### Preserve Sphinx failure status during stage cleanup (round 245 B09)

- Report failed stage cleanup while returning the builder's exit status.
- `uv run pytest --no-cov -q tests/test_docs_workflow.py` covers exit status,
  the retained preview, and a clean retry.
- Updated the development guide and changelog Unreleased.

### Reject linked Sphinx preview indexes (round 245 B09)

- Check the staged index file type before moving the current preview.
- `uv run pytest --no-cov -q tests/test_docs_workflow.py` covers linked index
  rejection, stage reclamation, and promotion of a regular index.
- Updated the development guide and changelog Unreleased.

### Honor WebSub log redaction in lease inspection (round 240 B10)

- Show keyed digests for valid topic and hub URLs in redact mode. Preserve
  readable URLs in passthrough mode, the invalid URL placeholder, and lease
  metadata in the command output.
- The new redact-mode regression exposed both URL paths before the fix.
  Both modes passed with `uv run pytest --no-cov -q tests/test_round92_delivery.py tests/test_websub_subscriber.py::test_websub_subscriptions_command_lists_lease_attention`.
- Updated the operator notes in `README.rst`, the WebSub and configuration
  guides, and the Unreleased changelog.

## 2026-12-01

### Preserve confirmed static-site creates when warning handlers fail (round 246 B36)

- Report directory close failures through best-effort logging after publication.
- `uv run pytest --no-cov -q tests/test_static_site_micropub_examples.py`
  verifies that a raising host logger leaves the returned URL and post intact.
- Updated the Micropub guide and changelog Unreleased.

### Distinguish stage retirement failures from uncertain publication (round 246 B36)

- Report the stage name after a confirmed create if stage retirement failed.
  A directory sync failure remains the cause of an uncertain publication.
- `uv run pytest --no-cov -q tests/test_static_site_micropub_examples.py`
  covers stage cleanup and sync failures alone and in combination.
- Updated the Micropub guide and changelog Unreleased.

### Avoid empty SQLite WebSub prune write reservations (round 246 B36)

- Probe for expired attempts before reserving the SQLite writer. Recheck
  candidates in the write transaction and preserve provisional match counts.
- `uv run pytest --no-cov -q tests/test_prune_websub_delivery_attempts.py`
  covers an independent SQLite writer and a candidate refreshed after probing.
- Updated the WebSub guide and changelog Unreleased.
