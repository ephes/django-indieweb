# Module Boundaries

Date: 2026-12-22

## Situation

Four modules hold most of the package: `views.py` (4142 lines), `processors.py`
(2052), `websub.py` (2052) and `senders.py` (1409). Since September they changed
41, 29, 43 and 33 times, usually for one of several unrelated reasons:

- `views.py` mixes HTTP handling for four protocols with the IndieAuth client,
  redirect and PKCE rules, the request-body cap, Micropub upload checks and
  storage, Micropub property validation and the admission of received
  Webmentions.
- `processors.py` mixes the receive transaction with URL spelling rules and
  with reading microformats, which needs neither the database nor the network.
- `websub.py` mixes hub subscriptions with the admission and hand-over of
  deliveries and with retention.
- `senders.py` mixes HTTP discovery and delivery with the failure bookkeeping
  of the outbound history.
- The same code exists several times: the outbound HTTP client with its safety
  options (seven places), integer settings (`processors`, `senders`), five
  copies of one tree walk over microformats, two identical fetches, two
  identical URL validators, and the reading of `action` and `url` in both
  Micropub views.

## Rules

- `indieweb.views` stays the home of every view class. Hosts subclass and route
  them from there, and tests patch names in that module. Rules that need no
  HTTP response move out; the views keep the wire format.
- Every public name stays importable from its old module
  (`tests/test_public_import_paths.py`).
- Moved code keeps logging under its old logger name, because hosts filter on it.
- No new settings, dependencies, schema or behaviour. A real bug gets its own
  commit with a test.

## Order

The most valuable step comes first. Each one can be released on its own.

1. IndieAuth rules to `indieauth.py`, body cap to `body_limit.py`. Security
   decisions become readable and testable without a request.
2. Micropub uploads to `micropub_media.py`, request parsing and property
   validation to `micropub_requests.py`, shared by both Micropub views.
3. Webmention URL spellings to `webmention_urls.py`, microformats reading to
   `webmention_microformats.py`, with one tree walk.
4. One outbound client factory in `http_client.py` and one reader for integer
   settings.
5. WebSub deliveries to `websub_delivery.py`; subscriptions, publishing and
   retention stay in `websub.py`.
6. Failure bookkeeping of the outbound history out of `senders.py`.

## Left alone on purpose

- The two `Link` header parsers. WebSub refuses a malformed header as a whole,
  endpoint discovery skips the broken part. That difference is intended.
- The URL normalizers for storage, matching, profiles and policy. They look
  alike but differ on purpose in fragments, `www.`, escapes and failure cases.
- `models.py`, `http_client.py` and the parse worker, which have one
  responsibility each.
