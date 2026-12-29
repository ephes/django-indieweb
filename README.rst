===============
django-indieweb
===============

.. image:: https://img.shields.io/readthedocs/django-indieweb?style=for-the-badge
   :target: https://django-indieweb.readthedocs.io/en/latest/

.. image:: https://img.shields.io/pypi/v/django-indieweb.svg?style=for-the-badge
   :target: https://pypi.org/project/django-indieweb/

.. image:: https://img.shields.io/badge/prek-enabled-brightgreen?style=for-the-badge
   :target: https://github.com/j178/prek
   :alt: prek

A Django application that provides IndieAuth, Micropub, Webmention, and WebSub support for IndieWeb integration

Documentation
-------------

The full documentation is at https://django-indieweb.readthedocs.io/.

Features
--------

* IndieAuth authentication endpoint
* IndieAuth token endpoint
* Micropub endpoint with content creation, source query, update, delete, undelete, and media upload support
* Webmention sending and receiving
* WebSub publisher helpers for topic discovery links and hub notifications
* Minimal WebSub subscriber callback support with lease tracking and delivery hooks
* Pluggable content handler system for Micropub
* Pluggable interfaces for Webmention URL resolution and spam checking
* Support for both form-encoded and JSON Micropub requests
* Microformats2 parsing for rich webmention content
* Micropub query endpoints (config with media-endpoint discovery, syndicate-to, source)
* Django integration

Installation
------------

Requires Python 3.11.5 or newer. The runtime HTML parsing dependencies are
Beautiful Soup 4.15.0 or newer and Soup Sieve 4.1 or newer.

Install django-indieweb using pip::

    pip install django-indieweb

Or with uv::

    uv pip install django-indieweb

Quick Start
-----------

1. Add "indieweb" and Django's sites framework to your INSTALLED_APPS setting,
   and choose the current site::

    INSTALLED_APPS = [
        ...
        'django.contrib.sites',
        'indieweb',
    ]

    SITE_ID = 1

2. Include the indieweb URLconf in your project urls.py::

    path('indieweb/', include('indieweb.urls')),

3. Run migrations::

    python manage.py migrate

   Then set the domain of the site to your own, without a scheme, in the admin
   under *Sites*. It starts as ``example.com``. Incoming Webmentions for any
   other domain than the configured one are refused. Restart the server after
   the change, because every process caches the site.

   IndieAuth asks for a logged-in user before it shows its consent page, so
   your project needs a login page at ``LOGIN_URL``. ``LOGIN_URL = 'admin:login'``
   uses the login of the Django admin, which only lets staff users in.

4. Visit the IndieWeb endpoints at:

   * ``/indieweb/auth/`` - Authentication endpoint
   * ``/indieweb/token/`` - Token endpoint
   * ``/indieweb/micropub/`` - Micropub endpoint
   * ``/indieweb/media/`` - Micropub media endpoint
   * ``/indieweb/webmention/`` - Webmention endpoint

5. To use Micropub for content creation and editing, create a custom content handler::

    from indieweb.handlers import MicropubContentHandler, MicropubEntry

    class MyContentHandler(MicropubContentHandler):
        # Refuse drafts and private posts until your handler keeps them back.
        supported_post_statuses = ('published',)
        supported_visibilities = ('public',)

        def create_entry(self, properties, user):
            # Create your content here
            post = MyBlogPost.objects.create(
                author=user,
                content=properties.get('content', [''])[0]
            )
            return MicropubEntry(
                url=post.get_absolute_url(),
                properties=properties
            )
        # ... implement other methods

   Then configure it in settings::

    INDIEWEB_MICROPUB_HANDLER = 'myapp.handlers.MyContentHandler'

   Without a configured handler, content writes return HTTP 500. Custom handlers
   are instantiated per operation and should use a persistent store. The bundled
   in-memory example is an explicit testing opt-in and keeps entries across
   requests handled by the same process.

Production Deployment
~~~~~~~~~~~~~~~~~~~~~

The bundled defaults favour protocol compatibility (PKCE optional, ``me``
not bound to the logged-in user, rate limits disabled). For an
internet-facing IndieAuth/Micropub deployment, see the *Production
hardening* section of the configuration guide for a copyable settings
snippet:
https://django-indieweb.readthedocs.io/en/latest/configuration.html#production-hardening

Adapter Responsibilities
~~~~~~~~~~~~~~~~~~~~~~~~

Micropub handlers are host-owned authorization boundaries. After
django-indieweb authenticates the bearer token and checks the requested scope,
your ``MicropubContentHandler`` must verify that the authenticated ``user`` is
allowed to create, update, delete, undelete, read source content, list content
or media, and manage media for the submitted URL or storage object. The bundled
``InMemoryMicropubHandler`` is an unsafe development/testing example only; it
keeps entries in process memory and performs no ownership checks.

Development
-----------

Setting up development environment::

    git clone https://github.com/ephes/django-indieweb.git
    cd django-indieweb
    uv sync

Handy Just commands (install `just` first) ::

    just install      # sync dependencies via uv
    just test         # run the pytest suite
    just typecheck    # run mypy
    just test-one path/to/test.py::TestCase::test_method

Running Tests
~~~~~~~~~~~~~

Run the test suite with coverage and the configured coverage gate::

    uv run pytest

Generate an HTML coverage report::

    uv run pytest --cov-report=html
    open htmlcov/index.html

Run tests for the supported Python/Django matrix using tox::

    tox

The supported tox matrix covers Django 5.2 LTS on Python 3.11 through 3.14 and
Django 6.0 and 6.1 on Python 3.12 through 3.14.

Run tests once with Django migrations enabled using tox::

    tox -e py313-django52-migrations

The local ``client.py`` authentication smoke-test helper and its credential
origin/redirect restrictions are documented in ``docs/development.rst``.
Use synthetic credentials against a trusted development server.

Contributing
------------

Contributions are welcome! Please feel free to submit a Pull Request.

License
-------

BSD License

Operator safeguards
-------------------

Auth/Token admin inspection is view-only, with deletion separately authorized.
Webmention admin edits save only deliberate fields under a current-row lock;
competing receive/content decisions require a reload. Profile edits use signed
content revisions and show the current profile on conflict for explicit review
and resubmission. Both h-card and derived fields save atomically.
WebSub admin edits preserve current callback secrets and delivery diagnostics.
Only deliberately changed WebSub fields are saved; conflicting lease/state
changes require reloading the form. The profile admin JSON editor accepts at
most 256 KiB of UTF-8 text and reports decoding resource failures as field errors.
It rejects duplicate JSON members at any depth and nonfinite numbers. All
h-card extensions must contain portable JSON values with finite numbers.

Lease inspection streams metadata in chunks of 500 rows and prints URL
origin/path descriptions without credentials, queries, fragments or terminal
controls. With ``INDIEWEB_LOG_REDACTION = "redact"``, valid topic and hub URLs
appear as stable keyed digests. Delivery-attempt pruning caps each transaction
at 1,000 IDs and the write database's SQL parameter limit. If a later batch
fails, the command reports the committed attempt count and a retry processes
the remaining expired attempts. The count excludes cascaded records. If the
command cannot write its receipt, the error includes the count and retention cutoff.
