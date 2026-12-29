Micropub Implementation Guide
=============================

Overview
--------

django-indieweb provides a Micropub endpoint that can create, query, update,
delete, and undelete content in your Django application, plus a Micropub media
endpoint for direct media uploads. The content endpoint uses a pluggable
handler system that allows you to integrate Micropub with any Django content
model; the media endpoint stores uploads through Django's configured storage
backend and can delegate media listing, metadata, and deletion to optional
host-owned hooks.

Quick Start
-----------

1. Basic Setup
~~~~~~~~~~~~~~

The Micropub endpoint is available at ``/indieweb/micropub/`` by
default. It requires authentication via IndieAuth tokens. Scopes are
enforced per operation: ``POST`` entry create requires ``create`` (the
legacy alias ``post`` is still accepted), ``POST action=update`` requires
``update``, ``POST action=delete`` requires ``delete``,
``POST action=undelete`` requires ``undelete``, and ``GET ?q=source``
requires ``update``. The media endpoint is available at ``/indieweb/media/``
and requires ``media``. See :doc:`api` for the full mapping.

2. Opting Into the In-Memory Example
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

For tests and development only, explicitly configure the in-memory example:

.. code:: python

   INDIEWEB_MICROPUB_HANDLER = "indieweb.handlers.InMemoryMicropubHandler"

The example keeps entries across requests in the same process. Use the create
response's ``Location`` for source queries and actions when its origin is allowed.
Processes keep separate state and lose it on restart. In tests, Django
overrides of ``INDIEWEB_MICROPUB_HANDLER`` reset the example on entry and exit.
Call ``indieweb.handlers.reset_in_memory_micropub_handler()`` to reset it
explicitly. This example performs no ownership checks and is unsuitable for durable
publishing. With no handler configured, content writes return empty HTTP
``500`` responses. Use a persistent custom adapter for real content.

3. Creating a Custom Content Handler
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

To integrate Micropub with your Django models, create a custom content
handler:

.. code:: python

   # myapp/micropub_handler.py
   import re
   from urllib.parse import urlsplit

   from django.db import router, transaction

   from indieweb.handlers import MicropubContentHandler, MicropubEntry
   from myapp.models import BlogPost

   class BlogPostMicropubHandler(MicropubContentHandler):
       # Set this to your canonical public origin, without a trailing slash.
       public_origin = 'https://blog.example'
       # The endpoint refuses every other value, such as drafts and private posts.
       supported_post_statuses = ('published',)
       supported_visibilities = ('public',)

       def _get_post_from_url(self, url, user, posts=None):
           try:
               path = urlsplit(url).path
           except ValueError as exc:
               raise ValueError('Invalid post URL') from exc
           match = re.fullmatch(r'/blog/([A-Za-z0-9_-]+)/', path)
           if not match or url not in (path, self.public_origin + path):
               raise ValueError('Invalid post URL')
           if posts is None:
               posts = BlogPost.objects.all()
           try:
               return posts.get(slug=match[1], author=user)
           except BlogPost.DoesNotExist as exc:
               raise ValueError('Post not found or not owned') from exc

       def create_entry(self, properties, user):
           # Extract properties
           content = properties.get('content', [''])[0]
           name = properties.get('name', [''])[0]
           categories = properties.get('category', [])

           # Create your model instance
           post = BlogPost.objects.create(
               author=user,
               title=name or 'Untitled',
               content=content,
               status='published'
           )

           # Add categories/tags
           for category in categories:
               post.tags.add(category)

           # Return MicropubEntry with the URL
           return MicropubEntry(
               url=post.get_absolute_url(),
               properties=properties
           )

       def get_entry(self, url, user):
           try:
               post = self._get_post_from_url(url, user)
           except ValueError:
               return None
           return MicropubEntry(url=post.get_absolute_url(), properties=self._properties(post))

       def _properties(self, post):
           return {
               'name': [post.title],
               'content': [post.content],
               'published': [post.created.isoformat()],
           }

       def update_entry(self, url, updates, user):
           # Validate everything before writing; ValueError becomes HTTP 400.
           if set(updates) != {'replace'}:
               raise ValueError('Only replace updates are supported')
           fields = {'content': 'content', 'name': 'title'}
           changes = {}
           for key, values in updates['replace'].items():
               if key not in fields or len(values) != 1 or not isinstance(values[0], str):
                   raise ValueError(f'Unsupported replacement for {key!r}')
               changes[fields[key]] = values[0]
           if not changes:
               raise ValueError('No supported replacement given')
           db = router.db_for_write(BlogPost)
           # Lock the owned row on the write database until the write commits.
           with transaction.atomic(using=db):
               post = self._get_post_from_url(url, user, self._locked(db))
               for field, value in changes.items():
                   setattr(post, field, value)
               post.save(using=db, update_fields=list(changes))
           # Return the accepted URL unchanged so the endpoint answers 204.
           return MicropubEntry(url=url, properties=self._properties(post))

       def delete_entry(self, url, user):
           db = router.db_for_write(BlogPost)
           with transaction.atomic(using=db):
               self._get_post_from_url(url, user, self._locked(db)).delete(using=db)

       def _locked(self, db):
           return BlogPost.objects.using(db).select_for_update()

       def undelete_entry(self, url, user):
           # Implement if you support soft deletes
           raise NotImplementedError("Undelete not supported")

This example assumes your ``BlogPost`` model generates a unique slug on creation,
has the fields and tag manager shown above, and returns ``/blog/<slug>/`` from
``get_absolute_url()``. Set ``public_origin`` to your canonical HTTPS origin.
The shared lookup accepts only that exact absolute URL or the root-relative
path, with an ASCII letter/digit/underscore/hyphen slug and trailing slash.
Queries, fragments, encoded paths, other origins and other routes are rejected;
all reads and mutations filter by the authenticated author before accessing the
post. Missing and foreign-owned posts share the same failure response.

The update example supports only ``replace`` with exactly one string value for
``name`` or ``content``. It validates the whole request before saving and raises
``ValueError`` (HTTP 400) for ``add``, ``delete``, other properties, empty or
multi-valued replacements, so a rejected update changes nothing. Update and
delete look the post up with ``select_for_update()`` inside
``transaction.atomic()``, all on the model's write database
(``router.db_for_write``), so the owned row stays locked from the ownership
check through the write (including the cascading delete of its tag links), and
updates write only the replaced columns. SQLite has no row locks; there a
concurrent writer makes the transaction fail instead. A successful update
returns the submitted URL and answers HTTP 204. Extend it for other
properties and operations your model supports. Delete is permanent.
Undelete is deliberately unsupported and raises ``NotImplementedError``; clients
must not request it for this handler. Use a soft-delete model and implement
owned-object restoration if your application needs undelete.

4. Configure Your Handler
~~~~~~~~~~~~~~~~~~~~~~~~~

In your Django settings:

.. code:: python

   # settings.py
   INDIEWEB_MICROPUB_HANDLER = 'myapp.micropub_handler.BlogPostMicropubHandler'

5. Static-Site and Storage-Boundary Examples
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Static-site projects can use the same ``MicropubContentHandler`` interface.
django-indieweb only parses the Micropub request, checks the token and scope,
and calls your handler. Host code still owns persistence, path and URL
mapping, front matter format, static-site rendering, build/deploy commands,
repository credentials, commits, pushes, media indexing, and media deletion
policy.

The repository includes tested copy-and-adapt source in
``examples/static_site_micropub.py``. That directory is not installed as a
public Python package when django-indieweb is installed from PyPI, so copy the
parts you need into your Django project, for example
``myapp/static_site_examples.py``, and configure your copied handler from
there. The example mapper turns Micropub properties into Markdown files with
front matter. It uses ``mp-slug`` when present, falls back to
title/content-derived slugs, stores common fields such as title, date, tags,
post status, photos, channel and syndication requests in front matter, and
preserves the original Micropub properties for host code that wants to
reconstruct source responses later. A draft gets ``status: draft``, which your
site generator must leave out; other visibilities than ``public`` are refused.

For a Jekyll- or Eleventy-style layout, configure the mapper with a posts
directory such as ``_posts`` and a date-prefixed filename. For Hugo-style
content, use a directory such as ``content/posts``. The example deliberately
does not run Jekyll, Hugo, Eleventy, Git, or deployment commands:

.. code:: python

   from pathlib import Path

   from myapp.static_site_examples import LocalFilesystemStaticSiteHandler

   class MyStaticSiteMicropubHandler(LocalFilesystemStaticSiteHandler):
       def __init__(self):
           super().__init__(
               content_root=Path("/srv/example-site"),
               public_base_url="https://example.com/",
           )

   # settings.py
   INDIEWEB_MICROPUB_HANDLER = "myapp.micropub.MyStaticSiteMicropubHandler"

``LocalFilesystemStaticSiteHandler`` writes only below the explicit
``content_root`` passed by host code. Its default mapping creates paths such as
``content/posts/2026-05-06-my-note.md`` and public URLs such as
``https://example.com/posts/2026/05/06/my-note/``. Adapt the mapper when your
site uses a different permalink policy. The filesystem example rejects an
already-existing target path so hosts must choose their own slug-collision
policy instead of silently overwriting a post.
It stages the UTF-8 document in the target directory, flushes and syncs it,
then checks that the staged file has the expected byte length before
publishing with ``os.link``. A size mismatch raises a storage error and
triggers stage cleanup before any final post is created. The exclusive link lets
exactly one concurrent create win; a collision raises ``FileExistsError``.
Readers of the final path see a complete document. The handler owns the
staging descriptor even if opening the buffered stream fails. It holds the
descriptor through publication and cleanup and checks the staging name against
the opened file before linking or unlinking. If the name refers to a different
file, the handler leaves that replacement in place and reports a storage error.
The example requires POSIX directory descriptors, ``O_DIRECTORY``,
``O_NOFOLLOW`` and a local filesystem supporting hardlinks. Mapper paths must
be relative and contain no ``..`` segments. It resolves the host-configured
root once, then opens that root and each post directory without following
symlinks, and creates, links and removes stages relative to held directory
descriptors.
Replacing a named directory with a symlink cannot redirect publication or
cleanup. A directory renamed after opening remains the publication directory;
host code must control directory permissions and reconcile such moves before
serving the returned URL. POSIX name checks and hardlink or unlink operations
are separate calls, so the post directories must be writable only by trusted
writers. The handler requires these POSIX primitives for all writes. It
creates the stage exclusively with mode 0666 filtered through the process
umask (typically giving 0644), so the published post has the mode of a plain
file create. Set the umask for your build user.
After linking, the handler attempts to remove the stage and then syncs the
held publication directory and each parent up to and including the content
root. It attempts every required directory sync even if stage cleanup or an
earlier directory sync fails. Above the content root it syncs only
the parents of directories this call created; other pre-existing ancestors,
possibly on other mounts, are left alone. The content root and its post
directories must be readable by the writer. Ancestors above the content root
may be traverse-only (for example a 0711 home directory); the handler descends
through them with a search-only descriptor (``O_PATH`` or ``O_SEARCH``) and
cannot sync them. Provision the content root ahead of time when an ancestor is
traverse-only or several writers may start concurrently: a root created by
another writer is only durable once that writer has synced its parent. This
guarantee requires a filesystem that supports and honors file and directory
``fsync`` for the content root tree and the parents of root directories the
handler creates.

A failure before the exclusive link creates no final post and may be
retried after fixing storage (an existing-post collision still requires the
host's slug policy). The handler attempts to close every opened directory
descriptor. If stage cleanup or a directory close also fails, the handler
preserves the original error and adds a diagnostic note. If directory
syncing fails after the link, the post remains in place and
``StaticSitePublicationUncertainError`` identifies its relative path. The
sync error retains any additional failures as diagnostic notes. Stop the
writer, inspect the post and any ``.micropub-*.tmp`` stage, reconcile it with
the request, repair storage and sync the directory chain before deciding
whether to acknowledge or retry. Once all required directory syncs succeed,
the create returns the post URL. A stage retirement failure may leave a
hidden stage. The handler attempts to log its name and any directory
descriptor close failure, and still returns the URL if the host logger
raises.
A process kill can leave a complete post or hidden stage without an
acknowledgement. Inspect and remove abandoned stages only after ensuring
the writer has stopped.
The example does not roll back a published post, which readers may already
have observed. Hosts must add their own idempotency/recovery policy.

All three example handlers require a relative POSIX document path with a
filename and no parent (``..``) components. Relative subdirectories are
supported. Invalid paths raise ``ValueError`` before any write to the filesystem,
Django storage or the Git adapter.

If your publication workflow stores source files through Django storage, pass
an explicit storage instance instead of teaching django-indieweb a new storage
abstraction:

.. code:: python

   from django.core.files.storage import storages
   from myapp.static_site_examples import DjangoStorageStaticSiteHandler

   class MyStorageMicropubHandler(DjangoStorageStaticSiteHandler):
       def __init__(self):
           super().__init__(
               storage=storages["static_site_posts"],
               public_base_url="https://example.com/",
           )

Use storage whose ``save`` atomically creates a new object without replacing
an existing one, and whose returned name identifies the new object owned by
that call. Backends configured to overwrite are unsuitable. If storage chooses
an alternate name, the example deletes exactly that returned object and raises
``ValueError`` so the host can resolve the slug collision. It never deletes the
requested target. If deletion raises, ``RuntimeError`` reports cleanup as
uncertain and identifies the returned name for manual inspection; the original
cleanup error is chained. Publication and compensation are not transactional:
process death or a backend that fails after writing without returning its name
requires host recovery. Backends must also provide complete-object visibility
if readers require it; the generic Django storage API cannot guarantee that.

For Git-backed workflows, keep credentials, commits, pushes, branches, review
policy, and deployment triggers in a host adapter. The example handler only
calls the adapter boundary:

.. code:: python

   from myapp.static_site_examples import GitBackedStaticSiteHandler

   class RepositoryPostStore:
       def save_file(self, *, path, content, message):
           # Host-owned: write a worktree file, open a pull request, call a
           # private GitHub/GitLab client, or enqueue review. No network call
           # is hidden inside django-indieweb.
           raise NotImplementedError

   class MyGitMicropubHandler(GitBackedStaticSiteHandler):
       def __init__(self):
           super().__init__(
               store=RepositoryPostStore(),
               public_base_url="https://example.com/",
           )

Static-site source queries and editing actions usually require more than a
file write. To support ``GET ?q=source`` by URL, ``GET ?q=source`` list mode,
``action=update``, ``action=delete``, or ``action=undelete``, keep a durable
host index that maps public URLs to source paths and ownership. Without that
index, return ``None`` for optional source-list/media-list hooks or raise an
explicit host error rather than guessing paths from arbitrary URLs.

The same boundary applies to media. Direct media uploads can store files
through Django storage, but source listing, metadata lookup, and deletion need
a host-owned media index. The example ``IndexedMediaHooksMixin`` delegates
``list_media()``, ``get_media()``, and ``delete_media()`` to such an index so
django-indieweb never infers storage paths from submitted URLs. Assign the
index on the concrete handler, for example in ``__init__``, before enabling
those hooks.

Supported Features
------------------

Content Types
~~~~~~~~~~~~~

The Micropub endpoint supports both form-encoded and JSON requests:

**Form-encoded:**

.. code:: bash

   curl -X POST https://example.com/indieweb/micropub/ \
     -H "Authorization: Bearer YOUR_TOKEN" \
     -d "h=entry" \
     -d "content=Hello World!" \
     -d "category=indieweb,micropub"

**JSON:**

.. code:: bash

   curl -X POST https://example.com/indieweb/micropub/ \
     -H "Authorization: Bearer YOUR_TOKEN" \
     -H "Content-Type: application/json" \
     -d '{
       "type": ["h-entry"],
       "properties": {
         "content": ["Hello JSON!"],
         "category": ["indieweb", "json"]
       }
     }'

Supported Properties
~~~~~~~~~~~~~~~~~~~~

Common h-entry properties are supported:

- ``content`` - The main content
- ``name`` - Title/name of the entry
- ``category`` - Tags/categories (comma-separated or array)
- ``location`` - Geographic location (geo URI format)
- ``in-reply-to`` - URL this post is replying to
- ``bookmark-of`` - URL this post bookmarks
- ``like-of`` - URL this post likes
- ``repost-of`` - URL this post reposts
- ``rsvp`` - RSVP value for RSVP posts
- ``photo`` - Photo URL(s), in JSON also ``{"value": url, "alt": text}``, or
  uploaded photo files on multipart create requests
- ``audio`` - Audio URL(s)
- ``video`` - Video URL(s)
- ``published`` - Publication date
- ``summary`` - Event summary
- ``description`` - Event description
- ``start`` - Event start value
- ``end`` - Event end value
- ``url`` - Event URL
- ``mp-slug`` - Suggested slug for host code to interpret
- ``mp-channel`` - Requested host-defined channel UID(s)
- ``mp-photo-alt`` - Submitted text alternatives for photo values
- ``mp-syndicate-to`` - Requested host-defined syndication target UID(s)
- ``post-status`` - Submitted publication status such as ``draft`` or
  ``published``
- ``visibility`` - Submitted visibility: ``public``, ``unlisted`` or
  ``private``

URL-valued create properties are validated before handler dispatch. ``photo``,
``audio``, ``video``, ``in-reply-to``, ``like-of``, ``repost-of``,
``bookmark-of``, and ``syndication`` must contain absolute HTTP(S) URLs in
both form and JSON requests; invalid values return ``400 invalid_request``.
A JSON ``photo`` value may instead be an object with alternative text,
``{"value": "https://example.com/cat.jpg", "alt": "A cat"}``. Its ``value`` is
validated like a plain URL, ``alt`` is optional and must be a string, other
keys are rejected, and the handler receives the object unchanged. Handlers must therefore accept both
strings and objects in ``photo``.
Multipart ``photo`` file uploads are stored first and the generated local
absolute media URLs are allowed through this same gate.

The same URL validation is applied to ``action=update`` ``replace`` and
``add`` operations: a JSON update that asks the resource server to replace or
add one of these URL-typed properties with a non-HTTP(S) value (for example
``javascript:`` or ``data:``) is rejected with ``400 invalid_request`` before
``MicropubContentHandler.update_entry()`` is called. ``delete`` operations
intentionally skip this check because they remove existing values rather than
persist new ones.

For h-event-style form requests, django-indieweb forwards event properties
such as ``name``, ``summary``, ``description``, ``start``, ``end``,
``location``, ``category``, ``url``, and ``published`` unchanged as normalized
arrays. If a client also sends h-entry-style ``content`` for an event-like
post, that property is forwarded as ``content`` rather than remapped.

For RSVP posts, the form parser forwards ``rsvp``, ``in-reply-to``, ``name``,
``content``, ``category``, and ``published``. django-indieweb does not infer
attendance, event date, time-zone, calendar-feed, or persistence behavior.
Your configured handler owns those choices.

Create error semantics mirror the other action handlers. When
``MicropubContentHandler.create_entry()`` raises ``ValueError`` the request
is rejected with ``400 invalid_request`` and the rejection is logged at
warning level (the exception message is not sent to the client). Any other
exception is logged via ``logger.exception`` and the response is ``500`` with
an empty body — handler stack traces and internal error messages are never
returned to the client.

Command Properties and Draft Status
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

django-indieweb preserves common Micropub command-style properties on create
requests so your configured ``MicropubContentHandler.create_entry()`` can make
host-specific decisions. It does not execute those commands itself: it does
not generate slugs, choose or route channels, attach ``mp-photo-alt`` to stored
files, cross-post, enqueue syndication, or implement draft storage.

A handler that ignores ``post-status`` or ``visibility`` publishes a post its
author meant to keep back. Name the values your handler really honours; the
endpoint then refuses all others:

.. code:: python

   class MyMicropubHandler(MicropubContentHandler):
       supported_post_statuses = ("published", "draft")
       supported_visibilities = ("public",)

The check covers form and JSON creates and the ``replace`` and ``add``
operations of an update. It runs before an uploaded file is stored and before
the handler is called. The answer is ``400`` with a JSON body as in Micropub
section 3.8. It names the supported values, never the submitted one:

.. code:: json

   {
     "error": "invalid_request",
     "error_description": "The visibility value is not supported, nothing was saved. Supported: public"
   }

A request without the property, or with an empty value in a form, is not
refused: both properties then have their default, ``published`` and ``public``.
Both attributes are ``None`` in ``MicropubContentHandler``. The endpoint then
checks nothing and forwards the values, and the handler must look at them
itself. A form that sends two different values for one of the properties is
always refused.

The model-backed ``SimpleBlogHandler`` and ``DraftAwareBlogHandler`` examples
in ``examples/handlers_example.py`` support only published, public posts. To
accept drafts in an adapted handler, save them in a state that keeps them out
of public views, feeds, and syndication before naming ``draft`` as supported.

Form-encoded creates normalize submitted command values to property arrays.
Single values become one-item arrays:

.. code:: bash

   curl -X POST https://example.com/indieweb/micropub/ \
     -H "Authorization: Bearer YOUR_TOKEN" \
     -d "h=entry" \
     -d "content=Draft note" \
     -d "mp-slug=draft-note" \
     -d "mp-channel=notes" \
     -d "mp-photo-alt=A text alternative" \
     -d "mp-syndicate-to=https://social.example/@user" \
     -d "post-status=draft"

The handler receives:

.. code:: json

   {
     "content": ["Draft note"],
     "mp-slug": ["draft-note"],
     "mp-channel": ["notes"],
     "mp-photo-alt": ["A text alternative"],
     "mp-syndicate-to": ["https://social.example/@user"],
     "post-status": ["draft"]
   }

Clients can send several values with array notation:

.. code:: bash

   curl -X POST https://example.com/indieweb/micropub/ \
     -H "Authorization: Bearer YOUR_TOKEN" \
     -d "h=entry" \
     -d "mp-channel[]=notes" \
     -d "mp-channel[]=articles" \
     -d "mp-photo-alt[]=First image alt" \
     -d "mp-photo-alt[]=Second image alt" \
     -d "mp-syndicate-to[]=https://social.example/@user" \
     -d "mp-syndicate-to[]=https://news.example/list"

Only ``category`` keeps the historical comma-splitting behavior. Command
properties are not comma-split. Array notation works for every property the
endpoint reads from a form, for example ``in-reply-to[]`` and
``syndication[]``, and wins over the plain spelling of the same property.

Micropub defines HTML content for JSON requests only. A form create whose only
text is ``content[html]`` is refused with ``400`` and a JSON body, before a
file is stored or the handler is called, so the text is not lost behind a
successful answer.

Microformats2 JSON creates pass the submitted ``properties`` object to the
handler unchanged, including command properties and ``post-status``, except
for server-managed properties described below. ``properties`` must be a JSON
object whose values are all arrays, and ``type`` must be an array too. Anything
else, such as ``"content": "text"`` or a missing ``type``, returns
``400 invalid_request`` before any handler is called. An absent ``properties``
key is treated as an empty object. The ``replace``, ``add`` and ``delete``
operations of an update are shape-checked in the same way. A create example:

.. code:: json

   {
     "type": ["h-entry"],
     "properties": {
       "content": ["Draft note"],
       "mp-slug": ["draft-note"],
       "mp-channel": ["notes"],
       "mp-photo-alt": ["A text alternative"],
       "mp-syndicate-to": ["https://social.example/@user"],
       "post-status": ["draft"]
     }
   }

The ``draft`` IndieAuth scope is treated as an extension scope by
django-indieweb. It may be requested, displayed, stored, and returned on
tokens, but it is not advertised in built-in server metadata and does not
replace the normal operation scopes. A create request with
``post-status=draft`` still requires ``create`` or the legacy ``post`` alias;
``action=update`` still requires ``update``. A token with ``create draft``
can create because ``create`` is present, while a token with only ``draft`` is
rejected by the built-in Micropub resource-server scope gate. Hosts that want
draft-only permissions should add their own policy around token issuance,
handler behavior, or a custom resource-server layer.

Server-Managed Properties
~~~~~~~~~~~~~~~~~~~~~~~~~

django-indieweb owns a small set of Micropub properties that clients cannot
set or edit through the bundled resource server. Create requests that submit
``uid`` or ``author`` are rejected with ``400 invalid_request`` before
``MicropubContentHandler.create_entry()`` is called. This applies to
Microformats2 JSON, simple JSON, and form-encoded creates, including array
notation such as ``uid[]``.

``action=update`` applies the same gate before
``MicropubContentHandler.update_entry()`` is called. ``replace`` and ``add``
reject maps containing ``uid`` or ``author``. ``delete`` rejects both the list
form, such as ``"delete": ["uid"]``, and the value-specific map form, such as
``"delete": {"author": [...]}``.

Command and extension properties remain allowed and handler-owned:
``mp-slug``, ``mp-channel``, ``mp-photo-alt``, ``mp-syndicate-to``,
``post-status``, and ``visibility`` are preserved for host code rather than
denied by this gate.
``mp-slug`` values are sanitized before they reach the handler: path
separators, control characters, and leading dots are stripped, and an empty
result is omitted.

Hosts that key on internal property names — for example ``_owner`` or
``_status`` for host-owned ownership or workflow tracking — can extend the
deny-list through ``INDIEWEB_MICROPUB_SERVER_MANAGED_PROPERTIES``.
Configured names extend the built-in ``uid``/``author`` deny-list rather than
replacing it and are applied consistently to create and update operations
across both form and JSON paths. See :doc:`configuration` for the setting
syntax.

Media Endpoint
~~~~~~~~~~~~~~

``GET /indieweb/micropub/?q=config`` advertises the media endpoint as an
absolute ``media-endpoint`` URL. Custom ``MicropubContentHandler.get_config()``
overrides do not need to add this value themselves; the Micropub view injects
the configured endpoint URL into the response.

Upload media directly to ``/indieweb/media/`` with a token that has the
``media`` scope. The request must be ``multipart/form-data`` with one part
named ``file``:

.. code:: bash

   curl -X POST https://example.com/indieweb/media/ \
     -H "Authorization: Bearer YOUR_TOKEN" \
     -F "file=@sunset.jpg;type=image/jpeg"

Successful uploads are stored through Django's configured storage backend
using an unguessable key under ``indieweb/media/``. The endpoint returns
``201 Created`` with an absolute ``Location`` header and an empty body:

.. code:: http

   HTTP/1.1 201 Created
   Location: https://example.com/media/indieweb/media/ff176c461dd111e6b6ba3e1d05defe78.jpg

Use that URL as a later Micropub property value, for example:

.. code:: bash

   curl -X POST https://example.com/indieweb/micropub/ \
     -H "Authorization: Bearer YOUR_TOKEN" \
     -H "Content-Type: application/json" \
     -d '{
       "type": ["h-entry"],
       "properties": {
         "content": ["A photo post"],
         "photo": ["https://example.com/media/indieweb/media/ff176c461dd111e6b6ba3e1d05defe78.jpg"]
       }
     }'

Multipart create requests sent directly to ``/indieweb/micropub/`` can also
include ``photo`` or ``photo[]`` file parts. These are create requests, so they require
``create`` (or the legacy ``post`` alias), not ``media``. Each uploaded photo
is validated and stored with the same policy as the direct media endpoint, and
the resulting absolute media URL is appended to the entry's ``photo`` property
before ``MicropubContentHandler.create_entry()`` is called. Existing
HTTP(S)-valued ``photo`` form fields are preserved, so clients can send both
referenced and uploaded photos in one create request. A file in any other field,
such as ``audio`` or ``video``, is refused with ``400`` before anything is
stored; upload it to the media endpoint and send the returned URL instead:

.. code:: bash

   curl -X POST https://example.com/indieweb/micropub/ \
     -H "Authorization: Bearer YOUR_TOKEN" \
     -F "h=entry" \
     -F "content=A photo post" \
     -F "photo=https://photos.example.org/existing.jpg" \
     -F "photo=@sunset.jpg;type=image/jpeg"

The handler receives properties shaped like:

.. code:: json

   {
     "content": ["A photo post"],
     "photo": [
       "https://photos.example.org/existing.jpg",
       "https://example.com/media/indieweb/media/ff176c461dd111e6b6ba3e1d05defe78.jpg"
     ]
   }

The media endpoint and multipart create uploads share these safety settings:

- ``INDIEWEB_MEDIA_MAX_UPLOAD_BYTES`` defaults to 10 MiB. Larger uploads
  return ``413 invalid_request`` before storage is called.
- ``INDIEWEB_MEDIA_MAX_UPLOAD_COUNT`` defaults to 10 uploaded files per
  request. Requests over the count limit return ``413 invalid_request`` before
  storage is called. Direct ``/indieweb/media/`` uploads still accept exactly
  one ``file`` part.
- ``INDIEWEB_MEDIA_MAX_UPLOAD_TOTAL_BYTES`` defaults to 50 MiB across all
  uploaded files in one request. Requests over the aggregate limit, and
  uploads whose size is unknown, return ``413 invalid_request`` before storage
  is called.
- ``INDIEWEB_MEDIA_ALLOWED_TYPES`` defaults to common image, audio, and video
  MIME types. Other content types return ``415 invalid_request`` before
  storage is called.
- ``INDIEWEB_MEDIA_SANITIZER`` is unset by default, so files are stored with
  all their metadata, including the GPS position in a phone photo. Name a
  callable to clean or refuse uploads before they are stored, see
  :doc:`configuration`.

Media validation sniffs the actual file content before storage, compares the
sniffed type with the submitted part ``Content-Type`` and filename suffix, and
stores an unguessable key below ``indieweb/media/`` with a suffix derived from
the validated media type. HTML, SVG, PHP-like filenames, and mismatched
declared content are rejected before storage even when the configured allowlist
is disabled.

``audio/mp3`` and ``audio/x-m4a`` are treated as ``audio/mpeg`` and
``audio/mp4``, and ``audio/x-wav`` as ``audio/wav``. The signature of a WebM,
Ogg or general MP4 file does not tell audio from video, so a declared
``audio/webm``, ``video/ogg`` or ``audio/mp4`` is accepted for these containers
and is the type the allowlist is applied to.

Set media limits to ``None`` only when your web server, CDN, storage backend,
or application enforces equivalent limits. If you broaden accepted media
types, serve uploads defensively:

- Prefer a separate media origin so uploaded content cannot execute in the
  same origin as your authenticated application.
- Send ``X-Content-Type-Options: nosniff`` on media responses.
- Use ``Content-Disposition: attachment`` for non-image media or any type you
  do not intend browsers to render inline.
- Keep Django ``DATA_UPLOAD_MAX_MEMORY_SIZE``, web-server body limits, reverse
  proxy limits, CDN limits, and storage quotas tight enough for your
  deployment.
- Set Django's ``DATA_UPLOAD_MAX_NUMBER_FILES`` (see Django's settings docs)
  to a small value matching your application's expected per-request media
  count. Django parses the multipart body and counts uploaded files before
  the package's own media-count check runs, so a too-large or unset
  ``DATA_UPLOAD_MAX_NUMBER_FILES`` lets a hostile sender exhaust memory
  with thousands of file parts before that per-request cap fires.

Upload ownership and failed creation
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Media uploads retain request ownership until every storage URL and absolute
response URL is constructed. If storage or URL construction fails, all objects
created by that upload operation are deleted on a best-effort basis; pre-existing
objects are untouched.

Inline multipart photos remain owned by the create request until
``create_entry`` returns successfully. Validation rejection, handler
``ValueError`` and unexpected handler errors clean up the new inline uploads.
An adapter that raises must leave no committed entry referring to these photos.
Once the handler returns successfully, the entry owns its photos, including if
constructing the entry response later fails. Independently uploaded media URLs
are never owned by a subsequent create request and are not deleted on rejection.

Allowed cross-origin clients can read the ``Location`` response header from
successful content and media creation. Built-in CORS adds ``Location`` to
``Access-Control-Expose-Headers``, preserving existing exposed headers. CORS
must be enabled for the client's origin as described in the configuration guide.

Media Source and Delete Hooks
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Source/media handler failures follow :ref:`log-redaction`, including unexpected
ERROR-level failures: redact mode keeps operation and exception-class context
without exposing submitted URLs, filters, exception messages or tracebacks.
Passthrough mode retains full diagnostics. Handler ``ValueError`` still maps
to ``400 invalid_request`` and unexpected exceptions to an empty ``500``.

django-indieweb does not keep a bundled media index. Direct uploads are stored
through Django storage, but listing uploaded files, returning metadata for a
specific media URL, and deleting media remain host-owned operations. Host
projects can opt into those operations by implementing these optional
``MicropubContentHandler`` hooks:

- ``list_media(user, limit=None, offset=0, filter=None)``
- ``get_media(url, user)``
- ``delete_media(url, user)``

The default hooks are unsupported. When no hook is configured,
``GET /indieweb/media/?q=source`` and ``POST /indieweb/media/`` with
``action=delete`` return ``501 not_implemented`` after the token and ``media``
scope checks pass. django-indieweb never infers a storage path from a
submitted URL and never deletes from ``default_storage`` for this action
unless host code does so inside ``delete_media()``.

List media with ``q=source``:

.. code:: bash

   curl https://example.com/indieweb/media/?q=source \
     -H "Authorization: Bearer YOUR_TOKEN"

Successful list responses are JSON:

.. code:: json

   {
     "items": [
       {
         "properties": {
           "url": ["https://example.com/media/photo.jpg"],
           "name": ["photo.jpg"],
           "media-type": ["photo"]
         }
       }
     ],
     "paging": {"limit": 20, "offset": 0, "total": 1}
   }

``limit`` defaults to ``20`` and must be in ``1..100`` by default; zero is
rejected. ``offset`` defaults to ``0`` and must be in ``0..2147483647``.
Malformed or out-of-range values return ``400 invalid_request`` before the
hook runs. See :ref:`micropub-query-limits` for configuration and handler
migration notes. ``filter`` is passed through to the host hook as submitted
(empty values become ``None``). ``total`` is included only when the hook
returns a known total.

Fetch metadata for one URL by adding ``url``:

.. code:: bash

   curl "https://example.com/indieweb/media/?q=source&url=https://example.com/media/photo.jpg" \
     -H "Authorization: Bearer YOUR_TOKEN"

The response is a single media object:

.. code:: json

   {
     "properties": {
       "url": ["https://example.com/media/photo.jpg"],
       "name": ["photo.jpg"],
       "media-type": ["photo"]
     }
   }

An empty, unknown, or rejected ``url`` returns ``400 invalid_request``.
Unexpected hook exceptions return ``500`` and are logged.

Optional URL policy hook
^^^^^^^^^^^^^^^^^^^^^^^^

All responses that reach the token-authenticated Micropub resource boundary
(entry and media endpoints), including source/source-list successes,
authentication failures and handler errors, carry ``Cache-Control: private,
no-store, no-cache, max-age=0, must-revalidate`` and ``Vary: Authorization``.
Clients and caches must not store draft/source content or reuse it after token
revocation. Each source request rechecks authentication and handler permissions.
Public IndieAuth metadata and Webmention endpoints keep their separate policies.

The Micropub entry source query (``GET /indieweb/micropub/?q=source&url=...``),
the entry ``update``/``delete``/``undelete`` actions, the media source-by-URL
query, and the media delete action accept a submitted URL and forward it to
the configured handler. Hosts that need to gate those
URLs at the view layer — for example to reject cross-origin or storage-external
URLs that could otherwise be passed unchanged into a substring-keyed handler —
can set ``INDIEWEB_MICROPUB_URL_POLICY`` to a dotted path to a callable
``(url: str, kind: Literal["entry", "media"], request: HttpRequest) -> bool``.
The ``kind`` argument is ``"entry"`` for the Micropub entry source query and
the entry update/delete/undelete actions, and ``"media"`` for the media
endpoint's source and delete actions, so a single callable can apply different
rules per surface.

The hook runs *before* the URL is forwarded to the handler. Returning ``True``
permits the request; any other return value yields ``400 invalid_request``.
Exceptions, import failures, and non-callable resolutions fail closed with
``500``. When the setting is unset, behavior is unchanged. See
:ref:`production-hardening` for an example settings block.

Delete host-owned media by submitting ``action=delete`` and ``url`` to the
media endpoint with a ``media``-scoped token:

.. code:: bash

   curl -X POST https://example.com/indieweb/media/ \
     -H "Authorization: Bearer YOUR_TOKEN" \
     -d "action=delete" \
     -d "url=https://example.com/media/photo.jpg"

Successful deletes return ``204 No Content`` with an empty body. Missing,
empty, unknown, or hook-rejected URLs return ``400 invalid_request``.

Update, Delete, Undelete
~~~~~~~~~~~~~~~~~~~~~~~~

The endpoint also supports the Micropub update, delete, and undelete actions.
Updates are JSON-only (per Micropub §3.7); delete and undelete accept either
form-encoded or JSON bodies. Update bodies must contain at least one of
``replace``, ``add``, or ``delete``, and the values inside each operation
must be arrays (per Micropub §3.4) — empty bodies and scalar operation
values are rejected with ``400 invalid_request``.

Update and undelete return ``204 No Content`` on success, or ``201 Created``
with a ``Location`` header when the configured handler relocates the entry.
Delete always returns ``204 No Content`` (the handler interface does not
return an entry on delete, so a relocation response is not possible). All
three return ``400 invalid_request`` when the entry is unknown to the
handler or ``url`` is missing, and ``500`` when the handler raises an
unexpected exception.
Submitted action ``url`` values must be absolute paths (``/2026/my-post/``) or
absolute HTTP(S) URLs on a canonical origin. With
``INDIEWEB_MICROPUB_CANONICAL_ORIGINS`` set, the origin (scheme, host and port)
must be one of the configured origins; without it the host must match the
incoming request's host, which inherits the project's ``ALLOWED_HOSTS`` and
proxy ``Host`` handling. Path-relative or network-path references, ``.``/``..``
path segments (also percent-encoded), backslashes, control characters and
userinfo are rejected. Each percent-decoding round must still yield a local
absolute path: encoded leading double slashes (including mixed-case and nested
escapes) and malformed UTF-8 are refused. Valid encoded ordinary path characters
remain supported and handlers receive the original URL. Rejected URLs return
``400 invalid_request`` before the handler is called, and
``INDIEWEB_MICROPUB_URL_POLICY`` (``kind="entry"``) runs
next when it is configured. JSON action requests may include parameters such
as ``charset`` on the ``application/json`` content type.

.. _micropub-handler-url-contract:

.. rubric:: Handler URL contract

The locality check narrows what reaches the handler, but the handler remains
the authority for resolving URLs and for ownership. A handler's
``get_entry``, ``update_entry``, ``delete_entry``, ``undelete_entry``,
``get_media`` and ``delete_media`` methods must:

* resolve the submitted URL against the site's canonical origin (for example
  with ``urllib.parse.urljoin(CANONICAL_ORIGIN + "/", url)``) and compare the
  result with URLs it generated itself, such as ``get_absolute_url()``;
* look entries and media up by an exact identifier from that comparison (slug,
  primary key, stored URL), never by substring or prefix matching;
* never join a submitted URL or path to a filesystem path, storage root or
  shell command; delete only storage names the handler stored itself;
* check that the authenticated ``user`` owns, or may change, the resolved
  object, and raise ``ValueError`` when it is unknown or not owned, so the
  endpoint answers ``400 invalid_request``;
* treat the URL as untrusted input in logs and error messages.

Handlers that do not support an operation should raise ``ValueError`` (or not
override the optional media hooks) rather than accept the request.

**Update (replace, JSON):**

.. code:: bash

   curl -X POST https://example.com/indieweb/micropub/ \
     -H "Authorization: Bearer YOUR_TOKEN" \
     -H "Content-Type: application/json" \
     -d '{
       "action": "update",
       "url": "https://example.com/posts/123/",
       "replace": {"content": ["Updated content"]}
     }'

**Update (add and delete combined, JSON):**

.. code:: bash

   curl -X POST https://example.com/indieweb/micropub/ \
     -H "Authorization: Bearer YOUR_TOKEN" \
     -H "Content-Type: application/json" \
     -d '{
       "action": "update",
       "url": "https://example.com/posts/123/",
       "add": {"category": ["new-tag"]},
       "delete": ["draft"]
     }'

**Delete (form-encoded):**

.. code:: bash

   curl -X POST https://example.com/indieweb/micropub/ \
     -H "Authorization: Bearer YOUR_TOKEN" \
     -d "action=delete" \
     -d "url=https://example.com/posts/123/"

**Undelete (form-encoded):**

.. code:: bash

   curl -X POST https://example.com/indieweb/micropub/ \
     -H "Authorization: Bearer YOUR_TOKEN" \
     -d "action=undelete" \
     -d "url=https://example.com/posts/123/"

Query Endpoints
~~~~~~~~~~~~~~~

**Configuration:**

.. code:: bash

   curl https://example.com/indieweb/micropub/?q=config \
     -H "Authorization: Bearer YOUR_TOKEN"

Returns supported post types and features. The ``q`` array advertises the query
names django-indieweb actually implements today, so clients can discover
``q=category``, ``q=channel``, ``q=media-endpoint``, ``q=post-types``,
``q=source``, and ``q=syndicate-to`` without probing every
Micropub-extension query name. django-indieweb intentionally does not advertise
or implement unrelated extension query names such as ``q=contacts`` or a
standalone ``q=properties`` query.

Example response excerpt:

.. code:: json

   {
     "media-endpoint": "https://example.com/indieweb/media/",
     "syndicate-to": [],
     "categories": [],
     "channels": [],
     "post-types": [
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
         "properties": ["name", "summary", "description", "start", "end", "location", "category", "url", "published"]
       },
       {"type": "rsvp", "name": "RSVP", "properties": ["rsvp", "in-reply-to", "name", "content"]}
     ],
     "q": ["config", "source", "syndicate-to", "category", "channel", "media-endpoint", "post-types"]
   }

The built-in handler advertises common h-entry shapes and forwards normalized
properties to ``create_entry()``. RSVP is advertised as a distinct post type
because clients commonly expose RSVP as a creation mode, even though the
wire-format remains an ``h-entry`` with ``rsvp`` and ``in-reply-to``
properties. Audio and video are advertised for URL-valued ``audio`` and
``video`` properties that django-indieweb already normalizes and forwards to
the configured handler. django-indieweb does not infer storage semantics from
post-type names; your configured handler decides how to persist and render
bookmarks, likes, reposts, replies, articles, notes, photo posts, audio posts,
video posts, events, and RSVPs. Advertising audio and video post types does
not add transcoding, players, storage models, media processing, media-source
listing, or media-delete behavior.

**Media Endpoint:**

.. code:: bash

   curl https://example.com/indieweb/micropub/?q=media-endpoint \
     -H "Authorization: Bearer YOUR_TOKEN"

Returns the effective media endpoint under the ``media-endpoint`` JSON key:

.. code:: json

   {"media-endpoint": "https://example.com/indieweb/media/"}

The direct query uses the same value as ``q=config``. If your handler returns a
truthy ``media-endpoint`` value from ``get_config()``, django-indieweb preserves
it. Otherwise the view injects the bundled ``/indieweb/media/`` endpoint as an
absolute URL.

**Post Types:**

.. code:: bash

   curl https://example.com/indieweb/micropub/?q=post-types \
     -H "Authorization: Bearer YOUR_TOKEN"

Returns the configured handler's supported vocabulary under the ``post-types``
JSON key. The bundled handler configuration returns the same post-type objects
shown in ``q=config``. Custom handlers remain authoritative: override
``MicropubContentHandler.get_config()`` to change the advertised post types,
names, or property lists. The default audio and video entries advertise only
normalized ``audio``/``video`` URLs plus optional ``content`` and ``category``;
host code still owns persistence, rendering, and any media-processing workflow.

Clients can request a specific post type with ``post-type``:

.. code:: bash

   curl "https://example.com/indieweb/micropub/?q=post-types&post-type=note" \
     -H "Authorization: Bearer YOUR_TOKEN"

The response remains a ``post-types`` list containing only matching type
objects, or an empty list if the submitted type is not advertised. ``q=post-types``
also supports ``filter``, ``limit``, and ``offset`` with the same policy as the
category and channel queries; ``post-type`` is applied first, then those list
parameters operate on the narrowed list. django-indieweb does not infer storage
semantics from this advertisement; the configured handler still decides how
submitted properties map to host models.

**Categories:**

.. code:: bash

   curl https://example.com/indieweb/micropub/?q=category \
     -H "Authorization: Bearer YOUR_TOKEN"

Returns the configured handler's ``categories`` list under the ``categories``
JSON key. The bundled handler configuration advertises an empty list. Override
``MicropubContentHandler.get_config()`` in your handler to expose host-defined
categories:

.. code:: python

   def get_config(self, user):
       config = super().get_config(user)
       config["categories"] = ["indieweb", "micropub", "django"]
       return config

Example response:

.. code:: json

   {"categories": ["indieweb", "micropub", "django"]}

**Channels:**

.. code:: bash

   curl https://example.com/indieweb/micropub/?q=channel \
     -H "Authorization: Bearer YOUR_TOKEN"

Returns the configured handler's ``channels`` list under the ``channels`` JSON
key. The shape of each item is host-defined; clients commonly expect objects
with ``uid`` and ``name``:

.. code:: python

   def get_config(self, user):
       config = super().get_config(user)
       config["channels"] = [
           {"uid": "notes", "name": "Notes"},
           {"uid": "articles", "name": "Articles"},
       ]
       return config

Example response:

.. code:: json

   {
     "channels": [
       {"uid": "notes", "name": "Notes"},
       {"uid": "articles", "name": "Articles"}
     ]
   }

django-indieweb preserves submitted ``mp-channel`` command properties on
creates, but it does not interpret channel data, select defaults, or route
publication by channel. Those decisions remain host-handler concerns.

The list-valued config queries support the ``filter``, ``limit``, and ``offset``
parameters. ``filter`` is a free-form string; items are matched
case-insensitively as a substring against either the string item itself or a
stable JSON serialization of dict items (so common fields such as ``uid`` and
``name`` are searchable without per-handler configuration). ``limit`` and
``offset`` must be non-negative integers; the order of operations is filter →
offset → limit. Malformed ``limit`` or ``offset`` values (non-integers,
negative numbers, or floats) return ``400 invalid_request`` rather than being
silently coerced to zero. Missing ``categories`` or ``channels`` keys in a
custom handler config return an empty list under the response key rather than
raising.

**Syndication Targets:**

.. code:: bash

   curl https://example.com/indieweb/micropub/?q=syndicate-to \
     -H "Authorization: Bearer YOUR_TOKEN"

Returns the configured handler's ``syndicate-to`` list under the
``syndicate-to`` JSON key. The built-in handler returns an empty list because
django-indieweb does not include bundled syndicators.

.. code:: json

   {
     "syndicate-to": [
       {
         "uid": "https://social.example/@username",
         "name": "Example Social",
         "service": {
           "name": "Example Social",
           "url": "https://social.example/"
         },
         "checked": true
       }
     ]
   }

Custom handlers populate this list from
``MicropubContentHandler.get_config()``. Each target should include a stable
``uid`` clients can submit back and a human-readable ``name``. Hosts may add
``service`` metadata, such as service ``name``, ``url``, or ``photo`` values,
when clients should display platform details. Hosts that support a default
selection can add a boolean ``checked`` value; django-indieweb only advertises
that value and does not choose targets for the client.

.. code:: python

   def get_config(self, user):
       config = super().get_config(user)
       config["syndicate-to"] = [
           {
               "uid": "https://social.example/@username",
               "name": "Example Social",
               "service": {
                   "name": "Example Social",
                   "url": "https://social.example/",
               },
               "checked": True,
           },
           {
               "uid": "https://syndication.example/targets/newsletter",
               "name": "Newsletter",
           },
       ]
       return config

If a custom handler omits ``syndicate-to`` or returns a non-list value, the
direct query returns ``{"syndicate-to": []}`` rather than raising. The
aggregate ``q=config`` response preserves the handler's configured
``syndicate-to`` value unchanged.

**Source List:**

.. code:: bash

   curl "https://example.com/indieweb/micropub/?q=source&limit=10&offset=0&filter=django" \
     -H "Authorization: Bearer YOUR_TOKEN" \
     -H "Accept: application/json"

When no ``url`` parameter is supplied, ``GET ?q=source`` uses the optional
``MicropubContentHandler.list_entries(user, limit=..., offset=..., filter=...)``
hook to return editable/source posts from your host application. Existing
custom handlers that do not implement this optional hook continue to load; list
mode returns ``501 not_implemented`` for them.

The response contains Microformats-style source items and paging metadata:

.. code:: json

   {
     "items": [
       {
         "type": ["h-entry"],
         "properties": {
           "content": ["Hello source list"],
           "url": ["https://example.com/posts/123/"]
         }
       }
     ],
     "paging": {
       "limit": 10,
       "offset": 0,
       "total": 1
     }
   }

The bundled in-memory handler supports list mode for development and tests. It
adds a ``url`` property to list items when the stored entry properties do not
already include one, so clients have a value they can submit to update/delete or
``q=source&url=...``. Custom handlers remain authoritative for content
enumeration, ordering, permissions, filtering, and whether ``total`` can be
reported accurately.

``limit`` defaults to ``20`` and must be in ``1..100`` by default; zero is
rejected. ``offset`` defaults to ``0`` and must be in ``0..2147483647``.
Malformed or out-of-range values return ``400 invalid_request`` before the
hook runs. See :ref:`micropub-query-limits` for configuration and handler
migration notes. Paging metadata reflects the effective limit/offset, and
serialized pages contain at most ``limit`` items. ``filter`` is optional and
is passed to the handler as a free-form string. The in-memory handler matches it
case-insensitively as a substring against a stable JSON serialization of each
source item. Cursor-style ``after``/``before`` paging, bundled post storage or
search, media source/delete hooks, command properties, and syndication routing
remain out of scope for this slice.

**Source Content:**

.. code:: bash

   curl "https://example.com/indieweb/micropub/?q=source&url=https://example.com/posts/123/" \
     -H "Authorization: Bearer YOUR_TOKEN" \
     -H "Accept: application/json"

Returns ``{"type": ["h-entry"], "properties": {...}}`` for the entry returned
by your configured handler's ``get_entry(url, user)`` method.

**Filtered Source Content:**

.. code:: bash

   curl "https://example.com/indieweb/micropub/?q=source&url=https://example.com/posts/123/&properties[]=content&properties[]=name" \
     -H "Authorization: Bearer YOUR_TOKEN" \
     -H "Accept: application/json"

Returns only the requested existing properties as ``{"properties": {...}}``.
Missing requested property names are omitted.

Testing Your Implementation
---------------------------

1. **Get an access token** via IndieAuth with the ``create`` scope (or the
   legacy alias ``post``); use ``update``/``delete``/``undelete`` for those
   actions, ``update`` for ``GET ?q=source``, and ``media`` for direct media
   uploads
2. **Create a test post:**

.. code:: bash

   curl -X POST http://localhost:8000/indieweb/micropub/ \
     -H "Authorization: Bearer YOUR_TOKEN" \
     -d "h=entry" \
     -d "content=Test post from Micropub!"

3. **Check the response:**

- Status: 201 Created
- Location header contains the URL of the created post

Advanced Integration
--------------------

Handling Different Post Types
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. code:: python

   def create_entry(self, properties, user):
       # Determine post type
       post_type = 'note'  # default

       if properties.get('name'):
           post_type = 'article'
       elif properties.get('photo'):
           post_type = 'photo'
       elif properties.get('start'):
           post_type = 'event'
       elif properties.get('rsvp'):
           post_type = 'rsvp'
       elif properties.get('in-reply-to'):
           post_type = 'reply'

       # Create appropriate model based on type
       if post_type == 'article':
           return self._create_article(properties, user)
       elif post_type == 'photo':
           return self._create_photo_post(properties, user)
       elif post_type == 'event':
           return self._create_event(properties, user)
       elif post_type == 'rsvp':
           return self._create_rsvp(properties, user)
       else:
           return self._create_note(properties, user)

Adding Syndication Support
~~~~~~~~~~~~~~~~~~~~~~~~~~

Syndication is host-owned. django-indieweb can advertise targets through
``get_config()`` and pass Micropub request properties to your content handler,
but it does not cross-post, call webhooks, choose targets, store syndicator
credentials, or run syndicator plugins.

.. code:: python

   def get_config(self, user):
       config = super().get_config(user)

       config['syndicate-to'] = [
           {
               'uid': 'https://social.example/@username',
               'name': 'Example Social',
               'service': {
                   'name': 'Example Social',
                   'url': 'https://social.example/'
               },
               'checked': True
           },
           {
               'uid': 'https://syndication.example/targets/newsletter',
               'name': 'Newsletter'
           }
       ]

       return config

When a client submits syndication choices, consume those values inside your
handler after the host post is created. JSON and form-encoded Micropub creates
preserve an ``mp-syndicate-to`` array in ``properties`` so a host can enqueue
its own task or record pending syndication state:

.. code:: python

   class MyMicropubHandler(MicropubContentHandler):
       def create_entry(self, properties, user):
           post = create_post_from_micropub_properties(properties, user)
           targets = properties.get("mp-syndicate-to", [])

           for target_uid in targets:
               create_pending_syndication(post=post, target_uid=target_uid)

           return MicropubEntry(
               type=["h-entry"],
               properties=properties,
               url=post.get_absolute_url(),
           )

Error Handling
--------------

Malformed JSON includes numeric literals exceeding Python's integer digit
limit. Both Micropub and media endpoints reject these bodies with
``400 invalid_request`` before invoking handlers or storage.

The Micropub endpoint returns the following HTTP status codes:

- ``201 Created`` - Success on entry create, and on update/undelete actions
  whose handler returns a relocated entry URL; a ``Location`` header points
  at the new or canonical URL. Delete cannot relocate.
- ``204 No Content`` - Success on update/delete/undelete actions when the
  entry's URL did not change (delete always returns this on success)
- ``400 Bad Request`` - Invalid request data: the configured handler raised
  on entry creation; a create request submitted server-managed ``uid`` or
  ``author`` properties, a file in a field other than ``photo``, a form
  whose only text is ``content[html]``, or microformats2 JSON without a ``type`` array or with a property that is not an
  array; an action request had an unknown ``url`` (handler
  raised ``ValueError``), missing ``url``, malformed JSON, a non-object
  JSON body, or — for ``action=update`` — a non-JSON body, an empty update
  payload (no ``replace``/``add``/``delete``), a non-array operation value,
  an attempt to mutate server-managed ``uid`` or ``author`` properties, or an
  otherwise spec-non-conformant operation shape; a ``GET ?q=source``
  by-URL request had an empty ``url`` or a ``url`` unknown to the handler; a
  source-list request had malformed ``limit``/``offset`` or the handler raised
  ``ValueError``; a media endpoint ``q=source`` request had an empty or unknown
  ``url`` or malformed ``limit``/``offset``; a media endpoint ``action=delete``
  request had a missing, empty, unknown, or hook-rejected ``url``; or a media
  endpoint upload was not ``multipart/form-data`` or lacked the ``file`` part.
  Action, source-query, media-query, media-delete, and media-upload client
  failures use the plain-text body ``invalid_request``.
- ``401 Unauthorized`` - Missing, expired, or invalid access token, or the
  token's owner is inactive. The response body is ``authentication error`` and
  includes ``Cache-Control: no-store`` and ``WWW-Authenticate: Bearer``.
- ``413 Payload Too Large`` - Media endpoint or multipart create upload exceeded
  ``INDIEWEB_MEDIA_MAX_UPLOAD_BYTES``; body ``invalid_request``
- ``415 Unsupported Media Type`` - Media endpoint or multipart create upload
  content type was not listed in ``INDIEWEB_MEDIA_ALLOWED_TYPES``, or
  ``INDIEWEB_MEDIA_SANITIZER`` refused the file; body ``invalid_request``
- ``403 Forbidden`` - body ``authorization error`` when the token lacks the
  scope required for the requested operation; body ``invalid_client`` when
  the token's ``client_id`` is rejected by ``INDIEWEB_ALLOWED_CLIENT_IDS`` or
  the configured ``INDIEWEB_CLIENT_ID_VALIDATOR``
- ``501 Not Implemented`` - ``GET ?q=source`` without ``url`` reached a
  configured handler that does not support the optional ``list_entries()`` hook;
  or ``GET /indieweb/media/?q=source`` / media ``action=delete`` reached a
  handler that does not support the corresponding optional media hook; body
  ``not_implemented``
- ``500 Internal Server Error`` - The configured handler raised an unexpected
  exception (e.g. database failure) during ``update``/``delete``/``undelete``
  or ``GET ?q=source``, a configured media hook raised an unexpected exception,
  or the configured storage backend raised while saving a media endpoint or
  multipart create upload; the exception is logged via ``logger.exception`` so
  the stack trace stays in the server log rather than the response body

See :doc:`api` for the full per-operation scope mapping and the complete
error-response listing across all IndieWeb endpoints.

Security Considerations
-----------------------

1. **Always validate user permissions and ownership** in your handler. The
   authenticated ``user`` argument must be checked before returning, updating,
   deleting, undeleting, listing, or deleting media for a submitted URL.
2. **Sanitize content** before storing
3. **Validate URLs** for properties like photo and in-reply-to
4. **Rate limiting** is recommended for production use

Example: Integration with django-cast
-------------------------------------

.. code:: python

   # cast_micropub.py
   from indieweb.handlers import MicropubContentHandler, MicropubEntry
   from cast.models import Post

   class CastMicropubHandler(MicropubContentHandler):
       def create_entry(self, properties, user):
           from cast.models import Blog

           # Get user's blog
           blog = Blog.objects.get(user=user)

           # Create post
           post = Post.objects.create(
               blog=blog,
               author=user,
               title=properties.get('name', [''])[0],
               content=properties.get('content', [''])[0],
               visible=True,
               published=True
           )

           # Handle categories
           categories = properties.get('category', [])
           for cat_name in categories:
               category, _ = Category.objects.get_or_create(
                   blog=blog,
                   name=cat_name
               )
               post.categories.add(category)

           return MicropubEntry(
               url=post.get_absolute_url(),
               properties=properties
           )

Then in settings:

.. code:: python

   INDIEWEB_MICROPUB_HANDLER = 'myproject.cast_micropub.CastMicropubHandler'

Next Steps
----------

- Use the existing :doc:`websub` publisher helpers to advertise feeds and notify hubs after host-owned topic changes
- Use the WebSub subscriber callback support if your host application explicitly subscribes to external topics and has a worker/hook policy for delivered content

Handler setup failures
----------------------

Set ``INDIEWEB_MICROPUB_HANDLER`` to a persistent content adapter before using
content writes. Without it, create/update/delete/undelete return empty HTTP
``500`` responses; create never returns a success ``Location`` and uploaded
inline files are cleaned up. Discovery remains available. Custom handler
instances are created per operation and own persistence and authorization.
The bundled ``InMemoryMicropubHandler`` requires explicit configuration for
tests and examples and stores entries in the current process. Its create and
update methods copy submitted property values, and its entry results are
snapshots. Use the handler's update method to change stored properties.

Current bearer authority and failed media saves
===============================================

After URL policy and handler construction, every entry mutation and media
removal reloads the exact bearer credential on the write database. Revoked,
rotated, expired, reassigned or inactive-owner credentials fail with 401;
removed scopes fail with 403. Client policy is evaluated again before this
read. Direct media uploads also refresh authority before storage.

Entry and media source queries perform the same writer-side refresh immediately
before calling ``get_entry``, ``list_entries``, ``get_media`` or ``list_media``,
after handler construction, URL policy (where applicable) and client policy.
The exact credential, owner, client and ``me`` identity must still match initial
authentication. The current grant must retain ``update`` for entry source reads
or ``media`` for media source reads. A stale read replica cannot authorize
dispatch; successful handlers receive the freshly loaded writer-side owner.

``TokenAuthMixin.mutation_authority_error(request, *scopes)`` exposes this
handoff check to endpoint subclasses and refreshes ``self.token`` on success.
Despite its historical name, it also guards source read dispatch.
The library holds no transaction lock over host handler code. A handler that
waits before its own database commit must enforce current resource ownership
and any stronger revocation boundary inside its own transaction.

Media storage retains the randomly allocated requested key before calling
``save()``. When ``save()`` returns an alternate key, the requested key was
occupied by another writer in the meantime: ownership moves to the returned key
and the requested key is never deleted. A write-then-raise failure cleans
that key and earlier batch members best-effort, preserving the original
request error and suppressing backend exception messages and object names in
cleanup diagnostics. An already existing requested key is refused without
saving or deleting it. Storage backends must preserve non-overwrite semantics;
backends that write to an undisclosed alternate key and raise cannot provide
that key for compensation. Cleanup errors require operator reconciliation.

JSON member uniqueness and media byte ownership
-----------------------------------------------

Both Micropub and media JSON requests reject duplicate object member names at
any depth with ``400 invalid_request``, before handler or storage calls. This
includes action/URL fields and nested properties such as ``text`` and ``html``.
Repeated values inside property arrays remain valid. The existing once-per-request
JSON decode and malformed-body error handling also apply to this refusal.

For both media endpoint and multipart create uploads, declared upload sizes are
an early check. Each stream is then copied once into a request-owned snapshot,
checking actual per-file and aggregate bytes as it is read. Short reads are
supported. Validation and storage consume that same snapshot, so rewinding a
custom upload stream cannot substitute a later generation after sniffing.
Snapshots spool to a temporary file above 1 MiB, honoring Django's
``FILE_UPLOAD_TEMP_DIR``, and close on success, refusal, or storage/URL failure.
All files pass validation before the first storage write. An incomplete
snapshot write returns an empty ``500`` response before any file reaches
storage. Existing compensation of owned storage keys still applies. Setting a byte limit
to ``None`` disables that limit during copying too; configure equivalent host
limits before opting out.
