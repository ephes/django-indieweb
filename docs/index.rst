.. django-indieweb documentation master file

Welcome to django-indieweb's documentation!
============================================

**django-indieweb** provides IndieAuth, Micropub, Webmention, WebSub, and h-card support for Django applications.

.. toctree::
   :maxdepth: 2
   :caption: Contents:

   concepts
   tutorial
   indieauth
   micropub
   webmention
   websub
   h-card
   api
   configuration
   development
   backlog
   changelog
   modules

Features
--------

* **IndieAuth authentication endpoint** - For logging into IndieWeb sites
* **IndieAuth authorization endpoint with consent screen** - For granting permissions to apps
* **IndieAuth token endpoint** - For exchanging auth codes for access tokens
* **Micropub endpoint with content creation, source query, update, delete, undelete, and media upload support**
* **Webmention support** - Send and receive cross-site conversations
* **WebSub support** - Advertise topic/hub discovery links, notify hubs, and receive tokenized subscriber callbacks
* **H-card profiles** - Store and display user profiles with microformats2
* Pluggable content handler system for Micropub integration
* Pluggable interfaces for Webmention URL resolution and spam checking
* Support for both form-encoded and JSON Micropub requests
* Microformats2 parsing for rich webmention content and h-cards
* Micropub query endpoints (config with media-endpoint discovery, syndicate-to, source)
* Django integration

.. note::
   The Micropub endpoint now includes content creation, source query, update,
   delete, and undelete actions through a pluggable handler architecture. A
   dedicated media endpoint stores direct uploads through Django storage and
   is advertised through Micropub config. See :doc:`micropub` for
   implementation details.

Project Planning
----------------

Planned work is tracked in the project backlog. See :doc:`backlog`.

Installation
------------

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

5. To enable content creation and editing via Micropub, create a content handler::

    from indieweb.handlers import MicropubContentHandler, MicropubEntry

    class MyContentHandler(MicropubContentHandler):
        # Refuse drafts and private posts until your handler keeps them back.
        supported_post_statuses = ("published",)
        supported_visibilities = ("public",)

        def create_entry(self, properties, user):
            # Your content creation logic here
            pass

   See :doc:`micropub` for detailed implementation examples.

6. To publish WebSub-enabled topics, configure ``INDIEWEB_WEBSUB_HUBS``, add
   discovery links to your topic responses, and call ``notify_hubs()`` after
   content changes. See :doc:`websub`.

Adapter Responsibilities
~~~~~~~~~~~~~~~~~~~~~~~~

Micropub handlers are host-owned authorization boundaries. After
django-indieweb authenticates the bearer token and checks the requested scope,
your ``MicropubContentHandler`` must verify that the authenticated ``user`` is
allowed to create, update, delete, undelete, read source content, list content
or media, and manage media for the submitted URL or storage object. The bundled
``InMemoryMicropubHandler`` is an unsafe development/testing example only; it
keeps entries in process memory and performs no ownership checks.

Indices and tables
==================

* :ref:`genindex`
* :ref:`modindex`
* :ref:`search`
