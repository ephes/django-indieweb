Development
===========

This section covers development workflows for django-indieweb.

Python 3.11.5 or newer is required for the patched Soup Sieve runtime dependency
(``soupsieve>=4.1``), used through Beautiful Soup (``beautifulsoup4>=4.15.0``).
These floors are published as package metadata, so downstream installations
also receive the security fix instead of relying on this repository's lockfile.

Setting Up Development Environment
----------------------------------

Clone the repository and install dependencies using uv::

    git clone https://github.com/ephes/django-indieweb.git
    cd django-indieweb
    uv sync

This will create a virtual environment and install all dependencies including development tools.

Run ``uv sync --locked`` after pulling lockfile changes. The development
constraint ``filelock>=4.3.0`` applies to tox, virtualenv and python-discovery.
It does not add a runtime dependency. To check the oldest supported Python
line and inspect the dependency paths, run::

    uv lock --check
    uv sync --locked --python 3.11
    uv pip check
    uv tree --locked --invert --package filelock

``uv pip check`` reports that Sphinx requires an older docutils. That is
expected: a uv override in ``pyproject.toml`` locks docutils 0.23 for its
security fixes. Any other reported incompatibility is an error.

Debug authentication helper
---------------------------

``client.py`` walks a local development server's login, IndieAuth and Micropub
flow using ``BASE_URL``, ``USERNAME`` and ``PASSWORD`` from the environment.
It approves the consent page itself. With ``example_project.py`` running and a
user created by its ``createsuperuser`` command::

    env BASE_URL=http://localhost:8000/ USERNAME=synthetic PASSWORD=synthetic uv run python client.py

Keep the ``env``: ``USERNAME`` is a special variable in zsh, which would pass on
your own login name instead. The server needs a login page at
``accounts/login/`` and the endpoints below ``indieweb/``.

Use only a trusted development server and synthetic credentials. ``BASE_URL``
must be an absolute HTTP(S) URL without userinfo, query, fragment, whitespace
or backslashes. HTTP is intended for local development; use HTTPS whenever
credentials cross a network you do not control. Scheme, hostname and effective
port define the credential origin (an omitted port equals 80/443).

Every request stays on that origin. Credential-bearing POSTs never follow
redirects. Login/logout may finish with a same-origin 302/303 without fetching
the destination; other POST redirects, including 307/308, stop the flow.
GET navigation validates each redirect before sending the next request and
stops redirect loops. A different host, port or scheme is refused, including
an HTTP-to-HTTPS redirect: configure the final trusted URL directly instead.
On refusal, correct the server route or base URL and start a deliberate new
flow; no later credential request is made automatically.

Micropub sends ``Authorization: Bearer <access token>`` as an HTTP header;
the form contains only ``h=entry`` and the sample ``content``. The token never
becomes a content property. The helper ignores ``~/.netrc``/``NETRC`` and
proxy environment variables, so a stored netrc password can neither replace
the Bearer header nor reach the server. HTTPS verification stays on; a private
development CA (for example mkcert) is still honored through
``REQUESTS_CA_BUNDLE`` or ``CURL_CA_BUNDLE``. The real endpoint requires an active token owner
and ``create`` (or legacy ``post``) scope; missing/revoked tokens receive 401
and insufficient scope receives 403. The isolated helper regressions exercise
Requests serialization through Django's real authentication and create path::

    uv run pytest tests/test_debug_client.py --no-cov -q

The helper prints statuses, parameter names and short one-way fingerprints,
never cookies, passwords, authorization codes, access tokens or response bodies.
Redirect/configuration/transport errors use fixed diagnostics without destination
values, including failures while Requests prepares a disabled redirect.
This helper is a smoke-test aid, not a production client or grant-policy example.

Running Tests
-------------

Run the test suite using pytest::

    uv run pytest

The default pytest command measures coverage for the ``indieweb`` package and
enforces the configured coverage gate in ``pyproject.toml``. It uses
``--no-migrations`` for fast iteration.

New tests should use pytest function style with fixtures and plain ``assert``.
Use ``@pytest.mark.django_db`` or the ``db`` fixture for tests that need
database access. A few older ``django.test.TestCase`` files remain; do not mix
pytest parametrization into those classes. Convert them in focused maintenance
slices rather than during unrelated feature work.

``tests/settings.py`` uses Django's MD5 password hasher, because the default one
is slow on purpose and used to take most of the time of a whole run.

Tests must not fail because the host is busy. Do not compare elapsed time with a
bound. Move a clock the test controls, wait for an event such as a file the
child process writes, or, when the cost itself matters, compare CPU time
(``cpu_seconds()`` in ``tests/test_webmention_parse_isolation.py``). ``tests/conftest.py``
raises the wall-clock limits of the parse worker, so that only the tests of
these limits, which set their own values, run into them.

To generate an HTML coverage report::

    uv run pytest --cov-report=html
    open htmlcov/index.html

Standalone sanitizer security and content-preservation contracts use a fixed
synthetic HTML corpus, parsed as HTML5 fragments. Run them directly with::

    uv run pytest tests/test_sanitizers.py --no-cov

Parse Worker Protocol and Watchdog Tests
----------------------------------------

The settings-free parse child accepts one JSON object per invocation. The
internal ``source`` request requires exactly ``operation="source"``, ``html``,
``base_url`` and ``target_url``; ``vouch`` requires exactly
``operation="vouch"``, ``html`` and ``source_url``. Every document/URL field
must be a string (empty strings are allowed); missing, extra or non-string
fields and unsupported operations fail before analysis. Invalid request
errors report only the exception type, without echoing request data.

Run the focused protocol and RSS watchdog contracts with::

    uv run pytest tests/test_parse_worker_protocol.py tests/test_memory_watchdog.py --no-cov

The protocol suite fakes resource-limit setup and exercises ``main`` with
synthetic JSON. The watchdog suite drives the actual loop with fake RSS,
thread startup, sleep and exit boundaries, including below/equal/above-limit
samples. It never starts a real watchdog thread, sleeps, exhausts memory,
changes OS limits or exits the test process. The existing isolation suite
continues to exercise real child processes.

Current token authority and callback privacy
--------------------------------------------

Focused regressions cover authority changes during introspection policy hooks,
owner changes immediately before browser revocation, timestamp-tied inventory
pages and WebSub callbacks through Django's cache middleware::

    uv run pytest --no-cov tests/test_introspection_current_authority.py tests/test_token_management.py tests/test_websub_callback_privacy.py

Source GET regressions exercise all four entry/media handlers through real
middleware, including configured client/URL policy hooks and disposable
writer/replica aliases::

    uv run pytest --no-cov tests/test_micropub_read_authority.py

The two-connection tests require file SQLite or disposable PostgreSQL. They
pause a real request at the policy/SQL boundary, commit a synthetic authority
change on another connection, then resume the request. The required storage
lanes include these tests; run ``uv run tox -e storage-sqlite`` or the configured
``storage-postgres`` lane. In-memory SQLite skips these races during ordinary
runs and does not count as concurrency acceptance.

Running Tox
-----------

Tox is used to test the supported Python and Django version matrix:

- Django 5.2 LTS on Python 3.11, 3.12, 3.13, and 3.14
- Django 6.0 on Python 3.12, 3.13, and 3.14
- Django 6.1 on Python 3.12, 3.13, and 3.14

The runtime dependency is pinned to Django ``>=5.2.13,<6.2`` so supported
stable Django series are explicit. Django 4.2 is no longer included because its
extended support has ended.

To run tests for the full supported matrix::

    tox

The full matrix requires the corresponding Python interpreters to be available
locally. The default tox run also includes the required ``storage-sqlite`` lane
and the existing migrations lane. Run all checks locally before integration.

To run tests for a specific Python/Django combination::

    tox -e py313-django60

To run the suite once with Django migrations enabled::

    tox -e py313-django52-migrations

To run configured hooks::

    tox -e hooks

Continuous Integration
----------------------

GitHub Actions runs every tox Python/Django matrix environment, mypy, Ruff lint
and formatting checks, configured prek hooks, and Sphinx with warnings treated
as errors for pull requests and pushes to ``develop``.

Code Quality
------------

The project uses Ruff for linting and formatting.

Format code::

    uv run ruff format .

Run linting checks::

    uv run ruff check .

Fix linting issues automatically::

    uv run ruff check --fix .

Run all configured hooks::

    uv run prek run --all-files

Line Counts
-----------

To print repository line-count summaries by language, area, and directory::

    just loc

During the ``slopscope`` pre-release phase, the ``just loc`` recipe installs
``slopscope`` from PyPI with ``uv run --prerelease allow`` and explicit
``rich`` support. Override ``SLOPSCOPE_SPEC`` with a local path when developing
``slopscope`` from a sibling checkout. ``slopscope`` uses ``cloc`` when it is
available and otherwise falls back to its Python physical-line counter.

Type Checking
-------------

The project uses mypy for static type checking. Type annotations have been added to improve code quality and catch potential bugs early.

Run type checking::

    uv run mypy

To run mypy with more verbose output::

    uv run mypy --show-error-codes

To check a specific file::

    uv run mypy src/indieweb/views.py

The mypy configuration is defined in ``pyproject.toml`` and includes:

- Strict optional checking
- Disallowing untyped function definitions
- Django plugin for better Django support
- Type stubs for external libraries (django-stubs, types-requests)

Building Documentation
----------------------

To build and preview the documentation locally::

    just docs

The preview refreshes the generated management-command reference first. Run
``just docs-api`` to refresh that page on its own and commit its changes
when adding or removing a command. The recipe writes only
``docs/indieweb.management.commands.rst``.

Sphinx builds the preview in ``docs/_build/.html-stage`` with warnings treated
as errors. Each run takes the preview lock and discards any contents left in
that staging directory by an interrupted build. Sphinx holds the same lock
until it exits if the preview script is interrupted. A failed build prints its
diagnostics and leaves the previous preview at ``docs/_build/html/index.html``.
The preview helper returns Sphinx's exit status even if stage cleanup fails.
It reports the cleanup failure and retries cleanup under the lock on the next run.
A successful build replaces the preview and opens the new index only if
the staged ``index.html`` is a regular file. A missing index or a link leaves the
previous preview intact and the stage available for cleanup on the next run.

If publishing fails, the preview script attempts to restore the old build.
If restoration also fails, it reports the publication error with the
restoration error and the path to the retained build,
``docs/_build/.html-previous``. The next ``just docs`` attempts recovery
before building again.

For validation without opening a browser, build into a separate directory::

    uv run sphinx-build -W -b html docs docs/_build/check

Read the Docs installs both ``docs/requirements.txt`` and the project itself
from ``.readthedocs.yml``. Installing the project keeps the hosted build's
runtime dependencies aligned with ``pyproject.toml`` when documentation setup
imports the Django application.

Project Backlog
---------------

Planned and completed work are described in :doc:`backlog`.

Building and Publishing Releases
--------------------------------

1. Update the version number in:

   - ``pyproject.toml``
   - ``src/indieweb/__init__.py``
   - ``docs/conf.py``

2. Update the changelog in ``docs/changelog.rst``:

   - Move the prior ``Unreleased`` entries under a new
     ``X.Y.Z (YYYY-MM-DD)`` heading.
   - Leave a fresh ``Unreleased`` section above the new release entry.
   - Add a note when the published package version skips over a
     repository-local version that was never published to PyPI.

3. Run the release validation gates::

    uv run pytest
    uv run mypy
    uv run prek run --all-files
    uv run sphinx-build -W -b html docs docs/_build/check
    tox -p auto

4. Clean old package artifacts and build the package::

    just clean-build
    uv build

   This will create distribution files in the ``dist/`` directory.

5. Validate the built wheel and source distribution metadata::

    uvx twine check dist/django_indieweb-*.whl dist/django_indieweb-*.tar.gz

6. Generate a CycloneDX SBOM from the locked runtime dependency graph::

    just sbom

   ``uv.lock`` is tracked for reproducible release dependency review, and the
   SBOM is written to ``dist/django-indieweb-sbom.cdx.json``.

7. Upload to PyPI::

    uv publish --token your_token

   Replace ``your_token`` with your PyPI API token.

8. Create a git tag for the release. Current tags use plain version numbers::

    git tag -a 0.6.0 -m "Release version 0.6.0"
    git push origin 0.6.0

9. Create the GitHub release and attach the validated artifacts::

    gh release create 0.6.0 \
      dist/django_indieweb-0.6.0-py3-none-any.whl \
      dist/django_indieweb-0.6.0.tar.gz \
      dist/django-indieweb-sbom.cdx.json \
      --title "0.6.0" --generate-notes

Publishing packages, pushing refs, and creating GitHub releases require
explicit, in-conversation maintainer approval for the exact action and target.
Agents may perform those operations once approved; otherwise they stop after
validation and artifact generation and report the remaining commands.

Development Commands Summary
----------------------------

.. code-block:: bash

    # Install development environment
    uv sync

    # Run tests with coverage and the configured coverage gate
    uv run pytest

    # Generate an HTML coverage report
    uv run pytest --cov-report=html

    # Run type checking
    uv run mypy

    # Run tox for the supported Python/Django matrix
    tox

    # Run tests with Django migrations enabled
    tox -e py313-django52-migrations

    # Format code
    uv run ruff format .

    # Run linting
    uv run ruff check .

    # Run configured hooks
    uv run prek run --all-files

    # Count repository lines by language, area, and directory
    just loc

    # Build documentation
    uv run sphinx-build -W -b html docs docs/_build/check

    # Build package
    uv build

    # Generate release SBOM
    just sbom

    # Publish to PyPI
    uv publish --token your_token

State-transition regressions also run in CI against a disposable PostgreSQL 17
service on branch pushes and pull requests. The service contains only synthetic
rows. To run the same tests against your disposable local PostgreSQL instance::

    DJANGO_SETTINGS_MODULE=tests.settings_postgres uv run pytest --migrations --no-cov tests/test_outbound_state.py

The test settings use database ``indieweb_synthetic``, user/password ``synthetic``
and localhost port 5432 (override ``INDIEWEB_TEST_POSTGRES_PORT`` if needed).
Never point these settings at a database containing real data.

For overlapping SQLite connections use a disposable file-backed test database
(shared-cache in-memory tables do not wait for concurrent locks)::

    DJANGO_INDIEWEB_TEST_SQLITE_PATH=/tmp/indieweb-synthetic.sqlite3 uv run pytest --migrations --no-cov tests/test_outbound_state.py

Nested-response batches and routed WebSub diagnostics also run with migrations
on the synthetic PostgreSQL CI service, including an isolated second database::

    DJANGO_SETTINGS_MODULE=tests.settings_postgres uv run pytest --migrations --no-cov tests/test_nested_response_queries.py tests/test_delivery_diagnostic_atomicity.py

Routed Webmention receive regressions use conflicting synthetic rows in both
``default`` and ``other``. They exercise writer transaction ownership, routing
changes during collection, complete child/snapshot savepoint rollback, outer
rollback and post-commit notification. A PostgreSQL-only overlap test observes
``pg_blocking_pids`` to prove that an older outcome waits for the actual parent
writer lock before rejecting its stale result::

    DJANGO_SETTINGS_MODULE=tests.settings_postgres uv run pytest --migrations --no-cov tests/test_webmention_database_authority.py

The same file runs in both local storage lanes; SQLite covers routed atomicity
and stale-outcome refusal, while PostgreSQL additionally proves row-lock overlap.

Webmention count and display regressions run on both SQLite and the disposable
PostgreSQL service. Count tests temporarily apply case/accent/space-insensitive
collations to real columns and restore them after each test (PostgreSQL requires
ICU support, provided by the CI image)::

    DJANGO_SETTINGS_MODULE=tests.settings_postgres uv run pytest --migrations --no-cov tests/test_webmention_count_collations.py tests/test_webmention_display_queries.py tests/test_webmention_display_memory.py

Authorization contention tests
------------------------------

``tests/test_auth_contention.py`` complements deterministic stale-code rejection checks
with committed requests on independent connections. It covers token/token and
auth/token redemption of a scoped code, plus consent/exchange in both write
orders. Events pause a completed DELETE until the competing request reaches its
DELETE call; they do not assert scheduler-level lock-wait overlap. Every worker
result or exception is collected and connections are closed. PostgreSQL statement/lock timeouts and
bounded event waits prevent a deadlock from hanging the suite. Expiry cases
hold an independent writer across the consumption DELETE, then advance a
controlled clock to ages 59, 60 and 61 seconds before releasing it. Both
redemption endpoints must reject the expired code without changing an existing
token. Owner cases commit disablement after lookup on a separate connection.
``tests/test_auth_owner_eligibility.py`` also exercises stale related-object
caches and deletion; ``tests/test_auth_lifetime_settings.py`` checks strict
configuration admission and system checks. Routed issuance rollback and
replica-read fixtures live in ``tests/test_token_issuance_atomicity.py``.

Use a fresh temporary directory for file-backed SQLite::

    storage_dir=$(mktemp -d)
    DJANGO_INDIEWEB_TEST_SQLITE_PATH="$storage_dir/test.sqlite3" uv run pytest --migrations --no-cov tests/test_auth_contention.py

Run the same cases against a disposable synthetic PostgreSQL database::

    DJANGO_SETTINGS_MODULE=tests.settings_postgres uv run pytest --migrations --no-cov tests/test_auth_contention.py

The normal in-memory SQLite suite skips these cases because shared-cache
locking cannot reproduce the supported file-backed behavior. The regression
oracles reject a removed consume gate (two successful redemptions) and an owner
row lock before consent DELETE (PostgreSQL consent/exchange deadlock).

Required local storage lanes
----------------------------

The fast default pytest run uses in-memory SQLite and skips six real contention
cases plus two receive recovery journeys that require connection reopen. A local validation is complete only after the migration and storage
lanes also pass::

    uv run tox -e py313-django52-migrations,storage-sqlite
    INDIEWEB_TEST_POSTGRES_PORT=5432 uv run tox -e storage-postgres

``storage-sqlite`` owns a database under tox's temporary directory and recreates
it with ``--create-db`` on every run. Both storage lanes enable real migrations
and set ``DJANGO_INDIEWEB_REQUIRE_STORAGE_TESTS=1``: selecting an in-memory SQLite
database is a failure, never a successful skip. The PostgreSQL lane is opt-in
and uses only the disposable synthetic instance described above. No workflow
or hosted matrix jobs are added; these are required local checks.

Both lanes run authorization contention, outgoing-history concurrent writers,
fresh/reissued token persistence rollback, and receive persistence recovery
(``tests/test_receive_persistence_recovery.py``). Receive recovery injects real
constraint failures after snapshot/child writes, reopens the connection and
retries, checking exact rollback and eventual reconciliation. The rollback tests inject a
failure after a real token INSERT/UPDATE and after code deletion; code, bearer
hash, expiry and modification time must roll back together. A healthy retry
then succeeds once. Moving issuance outside the atomic block fails both tests.
A broken migration must fail the migration-enabled lane during database setup.

WebSub admission and display snapshots
--------------------------------------

The required ``storage-sqlite`` and ``storage-postgres`` lanes also run
``tests/test_websub_delivery_admission.py`` and
``tests/test_webmention_display_snapshot.py`` with real migrations. Delivery tests
commit secret rotation or unsubscribe confirmation on a second connection after
the first lookup, prove the current-authority reload, and hold signature
validation while a competing writer attempts to change authority. Host dispatch
must observe a committed acceptance, including with ``ATOMIC_REQUESTS`` enabled.
Lease tests cover immediately before, exactly at and after expiry, plus denied
and confirmed renewals and legacy unknown expiry.

The display oracle commits moderation on a second connection after the first
SELECT starts. It permits only a complete old or new parent/child/direct-source
generation, with one query for both filtered and unfiltered renders and for 1 or
20 children. File SQLite uses WAL in this test to allow that concurrent commit;
PostgreSQL uses its statement snapshot. Both use invented URLs and credentials.
Run these lanes against a disposable local database only; no hosted CI is needed.

The required ``storage-sqlite`` lane also includes the round 90 mutation and
outbound claim races and the bounded grant-reconciliation regression. These
use independent connections, barriers and synthetic history; normal in-memory
runs intentionally skip connection-race tests. Migration 0029 tests additionally
exercise the real migration graph in an isolated process. Run the migrations
lane to cover migrations explicitly before integration.

Round 92 admin and maintenance regressions
------------------------------------------

Both storage lanes include ``tests/test_round92_admin.py`` and
``tests/test_round92_maintenance.py``. Synthetic admin GET/POST journeys commit
renewal/secret rotation and delivery diagnostics on another connection, reject
conflicting state edits, and hold an admin POST while a competing renewal waits
for its lock. File SQLite uses its writer reservation; PostgreSQL uses row locks.
The pruning oracle lowers SQLite's actual variable limit (and the advertised
capability on older Django versions), preserves current/replay rows, injects a
failure after a real DELETE and checks current-batch rollback plus retry.
The CLI projection oracle checks one metadata-only SELECT, stable ordering and
500-row fetch chunks over 1,105 synthetic subscriptions.

Executable tutorial checks
--------------------------

The pytest suite executes the tutorial's JavaScript using Node.js (18 or newer)
and its Web Crypto implementation, with synthetic browser storage and network
responses. Install Node.js alongside Python before running the suite. These
checks also send the generated PKCE values through the real Django test
endpoints; no browser, external identity provider or real account is needed.
