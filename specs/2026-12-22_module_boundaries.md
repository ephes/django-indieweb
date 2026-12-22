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

The most valuable step came first, and each one could have been released on its
own. All of them are done.

1. IndieAuth rules in `indieauth.py`, body cap in `body_limit.py`. Security
   decisions are readable and testable without a request.
2. Micropub uploads in `micropub_media.py`, request parsing and property
   validation in `micropub_requests.py`, shared by both Micropub views. Update,
   delete and undelete take one path.
3. Webmention URL spellings in `webmention_urls.py`, microformats reading in
   `webmention_microformats.py`, with one implementation of the bounded tree walk.
4. One outbound client factory, `http_client.new_outbound_client`, and one
   reader each for positive integers and time budgets in `number_settings.py`.
5. Receiving WebSub deliveries in `websub_delivery.py`. Publishing,
   subscriptions, leases and retention stay in `websub.py`; `websub_common.py`
   holds what both need.
6. The history of sent Webmentions in `outbound_history.py`: attempts, failure
   streaks, resend claims and the resend policy.

## Result

| Module | Before | After |
| --- | --- | --- |
| `views.py` | 4142 | 2452 |
| `processors.py` | 2052 | 1323 |
| `websub.py` | 2052 | 1233 |
| `senders.py` | 1409 | 912 |

What is left in `views.py` is one block per endpoint. Splitting it further would
only move views to other files, and `indieweb.views` is where hosts look for
them.

## Left alone on purpose

- The two `Link` header parsers. WebSub refuses a malformed header as a whole,
  endpoint discovery skips the broken part. That difference is intended.
- The URL normalizers for storage, matching, profiles and policy. They look
  alike but differ on purpose in fragments, `www.`, escapes and failure cases.
- The readers of WebSub settings. They accept other values than those of the
  Webmention settings, and some of them raise instead of falling back.
- The admission of received Webmentions in `WebmentionEndpoint`: it has one
  caller and exists once.
- `models.py` and the parse worker, which have one responsibility each.
