from __future__ import annotations

import hashlib
import json
import logging
import math
import re
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, TypeVar, cast
from urllib.parse import urlparse, urlsplit

from django.conf import settings
from django.contrib.auth.views import redirect_to_login
from django.contrib.sites.models import Site
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import UploadedFile
from django.core.paginator import Paginator
from django.core.validators import URLValidator
from django.db import router, transaction
from django.http import HttpRequest, HttpResponse, HttpResponseBase, JsonResponse
from django.middleware.csrf import CsrfViewMiddleware
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import NoReverseMatch, reverse
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.utils.http import urlencode
from django.utils.module_loading import import_string
from django.views.decorators.cache import never_cache
from django.views.decorators.clickjacking import xframe_options_deny
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.vary import vary_on_headers
from django.views.generic import View

from . import micropub_urls
from .auth_settings import auth_lifetimes
from .body_limit import (  # noqa: F401 - published names stay importable from this module
    DEFAULT_INDIEAUTH_MAX_BODY_BYTES,
    IndieAuthBodyLimitMixin,
    indieauth_body_limit_response,
    indieauth_max_body_bytes,
)
from .cors import CorsMixin
from .handlers import InMemoryMicropubHandler, MicropubContentHandler, get_micropub_handler
from .indieauth import (  # noqa: F401 - published names stay importable from this module
    ALLOWED_PKCE_METHODS,
    ALLOWED_REDIRECT_URI_SCHEMES,
    AUTHORIZATION_RESPONSE_RESERVED_KEYS,
    PKCE_CHALLENGE_MAX,
    PKCE_CHALLENGE_MIN,
    PKCE_UNRESERVED_RE,
    PKCE_VERIFIER_MAX,
    PKCE_VERIFIER_MIN,
    append_redirect_params,
    auth_code_is_expired,
    auth_code_pkce_error,
    auth_code_redirect_uri_error,
    auth_grant_database,
    client_id_allowed,
    consume_auth_code,
    expected_me_for_user,
    introspection_authorizer_allows,
    is_valid_client_url,
    log_client_id,
    me_matches_expected,
    normalize_redirect_uri,
    normalize_scope,
    pkce_methods_supported,
    redirect_uri_allowed,
    replace_auth_code,
    validate_authorization_pkce,
)
from .log_redaction import (
    configured_mode,
    exc_info_without_messages,
    redact_state,
    redact_text,
    redact_token,
    redact_url,
    redact_url_origin,
)
from .micropub_media import (  # noqa: F401 - published names stay importable from this module
    DEFAULT_MICROPUB_MEDIA_ALLOWED_TYPES,
    DEFAULT_MICROPUB_MEDIA_MAX_UPLOAD_BYTES,
    DEFAULT_MICROPUB_MEDIA_MAX_UPLOAD_COUNT,
    DEFAULT_MICROPUB_MEDIA_MAX_UPLOAD_TOTAL_BYTES,
    MICROPUB_MEDIA_CONTAINER_SNIFFED_TYPES,
    MICROPUB_MEDIA_STORAGE_PREFIX,
    MICROPUB_MEDIA_TYPE_ALIASES,
    MICROPUB_MEDIA_TYPE_EXTENSIONS,
    MICROPUB_MEDIA_TYPE_PREFERRED_SUFFIX,
    MicropubMediaUploadError,
    delete_stored_uploads,
    store_upload,
    store_uploads,
)
from .micropub_requests import (  # noqa: F401 - published names stay importable from this module
    MICROPUB_DEFAULT_SERVER_MANAGED_PROPERTIES,
    MICROPUB_FORM_CREATE_LIST_PROPERTIES,
    MICROPUB_FORM_CREATE_PROPERTIES,
    MICROPUB_HTTP_URL_VALIDATOR,
    MICROPUB_PUBLICATION_PROPERTIES,
    MICROPUB_QUERY_MAX_OFFSET,
    MICROPUB_URL_CREATE_PROPERTIES,
    MicropubInvalidProperties,
    MicropubUnsupportedFileField,
    MicropubUnsupportedHtmlContent,
    MicropubUnsupportedPublication,
    check_publication_properties,
    filtered_query_items,
    has_invalid_url_property,
    has_malformed_json,
    has_server_managed_property,
    json_payload,
    normalize_slug_property,
    parse_form_properties,
    parse_json_properties,
    query_page,
    request_content_type,
    submitted_action,
    submitted_url,
    update_operations,
    updates_have_invalid_url_property,
    updates_have_server_managed_property,
)
from .models import Auth, Token, Webmention, WebSubSubscription
from .parse_isolation import WebmentionParseCapacityError
from .processors import WebmentionProcessor, canonicalize_webmention_storage_url
from .rate_limit import RateLimitMixin
from .webmention_urls import webmention_target_spellings
from .websub import (
    WebSubDeliveryAdmissionError,
    WebSubDeliveryEnqueueError,
    WebSubDeliveryHookError,
    WebSubRejection,
    admit_websub_delivery,
    confirm_websub_verification,
    delivery_body_too_large,
    delivery_content_length_too_large,
    delivery_content_type_allowed,
    delivery_max_bytes,
    enqueue_websub_delivery,
    process_websub_delivery,
    record_websub_delivery,
    record_websub_denial,
)

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractBaseUser

    from .handlers import MicropubEntry, MicropubMediaItem

logger = logging.getLogger(__name__)

_ResponseT = TypeVar("_ResponseT", bound=HttpResponseBase)


# Maximum lengths for protocol-facing input fields, derived from the backing
# model fields so they stay in sync if the schema changes. Validated at the
# view boundary BEFORE any database write or queue enqueue so overlong but
# syntactically valid input is rejected with a 400 ``invalid_request`` rather
# than reaching a model save where it would raise ``DataError`` or be silently
# truncated by the storage layer.
WEBMENTION_SOURCE_URL_MAX_LENGTH: int = cast(int, Webmention._meta.get_field("source_url").max_length)
WEBMENTION_TARGET_URL_MAX_LENGTH: int = cast(int, Webmention._meta.get_field("target_url").max_length)
WEBMENTION_VOUCH_URL_MAX_LENGTH: int = cast(int, Webmention._meta.get_field("vouch_url").max_length)
AUTH_STATE_MAX_LENGTH: int = cast(int, Auth._meta.get_field("state").max_length)
AUTH_SCOPE_MAX_LENGTH: int = cast(int, Auth._meta.get_field("scope").max_length)
AUTH_CLIENT_ID_MAX_LENGTH: int = cast(int, Auth._meta.get_field("client_id").max_length)
AUTH_REDIRECT_URI_MAX_LENGTH: int = cast(int, Auth._meta.get_field("redirect_uri").max_length)
AUTH_ME_MAX_LENGTH: int = cast(int, Auth._meta.get_field("me").max_length)


def _length_error_response(field_name: str, value: str | None, max_length: int) -> HttpResponse | None:
    """Return a 400 ``invalid_request`` response when ``value`` exceeds ``max_length``.

    Returns ``None`` when ``value`` is missing or fits, so callers can chain
    checks at the top of a view without each guard rebuilding the same shape.
    """
    if value is not None and len(value) > max_length:
        logger.info(f"rejected overlong {field_name} ({len(value)} > {max_length})")
        return HttpResponse(
            f"invalid_request: {field_name} exceeds maximum length",
            status=400,
        )
    return None


def _first_length_error(
    fields: tuple[tuple[str, str | None, int], ...],
) -> HttpResponse | None:
    """Return the first 400 length-error response across ``fields`` or ``None``."""
    for field_name, value, max_length in fields:
        error = _length_error_response(field_name, value, max_length)
        if error is not None:
            return error
    return None


def _read_request_body_with_invalid_content_length_fallback(request: HttpRequest) -> bytes:
    """Read a request body even when a malformed Content-Length would make Django raise.

    Django 6.1+ treats a malformed Content-Length as 0 itself (empty body), so the
    fallback below is only reachable on older Django versions.
    """
    try:
        return request.body
    except ValueError:
        content_length = request.headers.get("content-length")
        if content_length:
            try:
                int(content_length)
            except (TypeError, ValueError):
                stream = request.META.get("wsgi.input")
                max_bytes = delivery_max_bytes()
                read_size = max_bytes + 1 if max_bytes is not None else -1
                body = stream.read(read_size) if stream is not None else b""
                request._body = body
                return body
        raise


INDIEAUTH_METADATA_SCOPES_SUPPORTED = ("create", "update", "delete", "undelete", "media")
INDIEAUTH_SERVICE_DOCUMENTATION_URL = "https://django-indieweb.readthedocs.io/en/latest/indieauth.html"
INDIEAUTH_WELL_KNOWN_METADATA_PATH = "/.well-known/oauth-authorization-server"
MICROPUB_MEDIA_SCOPE = "media"
# Each action needs the scope of the same name.
MICROPUB_ENTRY_ACTIONS = ("update", "delete", "undelete")
SUPPORTED_MICROPUB_QUERIES = (
    "config",
    "source",
    "syndicate-to",
    "category",
    "channel",
    "media-endpoint",
    "post-types",
)


def _micropub_handler_error(operation: str, context: str, exc: Exception) -> HttpResponse:
    """Log a handler failure and return its response: ``400`` for ``ValueError``, otherwise ``500``.

    A database error or handler bug must not look like a client error that is
    pointless to retry. The log names the exception class; adapter exception
    messages are never logged. Unexpected errors keep a message-free traceback
    in passthrough mode only.
    """
    rejected = isinstance(exc, ValueError)
    prefix = f"{operation} rejected" if rejected else f"Unexpected error in {operation}"
    logger.log(
        logging.WARNING if rejected else logging.ERROR,
        "%s %s (%s)",
        prefix,
        context[:512],
        type(exc).__name__[:80],
        exc_info=exc_info_without_messages(exc) if not rejected and configured_mode() == "passthrough" else False,
    )
    return _invalid_request() if rejected else HttpResponse(status=500)


def _invalid_request() -> HttpResponse:
    """Return the standard 400 plain-text body the Micropub endpoints use for client errors."""
    return HttpResponse("invalid_request", status=400)


def _not_implemented() -> HttpResponse:
    return HttpResponse("not_implemented", status=501)


def _json_response(body: dict[str, Any]) -> HttpResponse:
    # Not ``JsonResponse``: its encoder also accepts dates, decimals and UUIDs.
    return HttpResponse(json.dumps(body), content_type="application/json")


def _paged_response(items: list[dict[str, Any]], *, limit: int, offset: int, total: int | None) -> HttpResponse:
    """Return one page of a Micropub source or media list."""
    paging = {"limit": limit, "offset": offset}
    if total is not None:
        paging["total"] = total
    return _json_response({"items": items, "paging": paging})


class _WebmentionEnqueueError(Exception):
    """Internal exception for configured Webmention enqueue failures."""


def _micropub_media_upload_error_response(exc: MicropubMediaUploadError) -> HttpResponse:
    if exc.status_code in {413, 415}:
        return HttpResponse("invalid_request", status=exc.status_code)
    return HttpResponse(status=exc.status_code)


def _token_client_id_error(client_id: str) -> HttpResponse | None:
    """Return an ``invalid_request`` response if ``client_id`` cannot be used at the token endpoint.

    Combines structural validation and the optional configured policy hook. The
    response shape (``application/x-www-form-urlencoded`` body ``invalid_request``)
    matches the existing missing-``code`` case.
    """
    if not is_valid_client_url(client_id):
        logger.info("rejected invalid client_id on token exchange")
        return HttpResponse("invalid_request", status=400, content_type="application/x-www-form-urlencoded")
    if not client_id_allowed(client_id):
        logger.warning(f"rejected disallowed client_id on token exchange: {redact_url(client_id)!r}")
        return HttpResponse("invalid_request", status=400, content_type="application/x-www-form-urlencoded")
    return None


def _token_grant_type_error(grant_type: str | None) -> HttpResponse | None:
    """Return ``invalid_request`` when a present token grant type is unsupported."""
    if grant_type is None or grant_type == "authorization_code":
        return None
    logger.info(f"rejected invalid grant_type on token exchange: {grant_type!r}")
    return HttpResponse("invalid_request", status=400, content_type="application/x-www-form-urlencoded")


def _resolve_micropub_url_policy() -> Callable[[str, str, HttpRequest], bool] | None:
    """Resolve ``INDIEWEB_MICROPUB_URL_POLICY`` to a callable, or ``None``.

    Returns ``None`` when the setting is unset (compatibility default: no
    view-level URL gate). On import failure, returns a sentinel callable that
    raises so the gate fails closed and the request returns ``500`` rather
    than silently skipping the policy.
    """
    path = getattr(settings, "INDIEWEB_MICROPUB_URL_POLICY", None)
    if not path:
        return None
    try:
        policy = import_string(path)
    except Exception as exc:
        logger.error(f"Failed to load INDIEWEB_MICROPUB_URL_POLICY {path!r}: {type(exc).__name__}")
        return _policy_unavailable
    if not callable(policy):
        logger.error(f"INDIEWEB_MICROPUB_URL_POLICY {path!r} is not callable")
        return _policy_unavailable
    return cast("Callable[[str, str, HttpRequest], bool]", policy)


def _policy_unavailable(url: str, kind: str, request: HttpRequest) -> bool:
    raise RuntimeError("INDIEWEB_MICROPUB_URL_POLICY import failed; raising for fail-closed gate")


def _enforce_micropub_url_policy(url: str, kind: str, request: HttpRequest) -> HttpResponse | None:
    """Apply the optional URL policy hook for a Micropub source/media URL.

    Returns ``None`` to permit the request, an ``HttpResponse`` to short-circuit
    it. ``400 invalid_request`` for explicit deny / non-bool / non-True returns;
    ``500`` for policy callable exceptions or import failures (fail-closed).
    """
    policy = _resolve_micropub_url_policy()
    if policy is None:
        return None
    try:
        allowed = policy(url, kind, request)
    except Exception:
        logger.error(
            f"INDIEWEB_MICROPUB_URL_POLICY raised for url={redact_url(url)!r} kind={kind!r}",
            exc_info=exc_info_without_messages(),
        )
        return HttpResponse("internal error", status=500)
    if allowed is not True:
        return HttpResponse("invalid_request: url not permitted by policy", status=400)
    return None


def _get_webmention_enqueue() -> Callable[[int], None] | None:
    """Load the optional configured Webmention enqueue hook."""
    enqueue_path = getattr(settings, "INDIEWEB_WEBMENTION_ENQUEUE", None)
    if not enqueue_path:
        return None
    try:
        enqueue = import_string(enqueue_path)
    except Exception as exc:
        logger.error(
            f"Failed to load INDIEWEB_WEBMENTION_ENQUEUE {enqueue_path!r}", exc_info=exc_info_without_messages()
        )
        raise _WebmentionEnqueueError from exc
    if not callable(enqueue):
        logger.error(f"INDIEWEB_WEBMENTION_ENQUEUE {enqueue_path!r} is not callable")
        raise _WebmentionEnqueueError
    return cast("Callable[[int], None]", enqueue)


def _webmention_pair_cooldown_seconds() -> int:
    """Return the configured cooldown window for a canonical Webmention pair.

    Defaults to 0 (disabled) for backwards compatibility. The cooldown is
    independent of IP-based rate limits; it suppresses redundant fetch/parse
    pipelines for repeat submissions of the same canonical
    ``(source, target)`` pair.
    """
    raw = getattr(settings, "INDIEWEB_WEBMENTION_PAIR_COOLDOWN_SECONDS", 0)
    try:
        seconds = int(raw)
    except (TypeError, ValueError):
        return 0
    return max(0, seconds)


def _webmention_pair_cooldown_row(source: str, target: str) -> Webmention | None:
    """Return the existing canonical row when a recent receive must short-circuit.

    Returns ``None`` when no row exists, when the cooldown is disabled, or when
    the prior receive is older than the configured window.
    """
    seconds = _webmention_pair_cooldown_seconds()
    if seconds <= 0:
        return None
    canonical_source = canonicalize_webmention_storage_url(source)
    canonical_target = canonicalize_webmention_storage_url(target)
    threshold = timezone.now() - timedelta(seconds=seconds)
    return Webmention.objects.filter(
        source_url=canonical_source,
        target_url=canonical_target,
        last_received_at__gte=threshold,
    ).first()


def _store_webmention_submission(source: str, target: str, vouch: str | None) -> Webmention:
    """Create or reuse a submitted Webmention row, preserving existing state.

    When the row already has a verified Vouch (``vouch_verified_at`` set), a
    different newly submitted ``vouch`` URL is NOT written to the row: an
    unauthenticated repeat submission must not downgrade a previously verified
    Vouch by clobbering ``vouch_url`` and clearing ``vouch_verified_at``. The
    submitted URL is stashed on a non-persisted attribute so any in-memory
    consumer can still see it; the queued path discards it because the worker
    only loads the row by id.

    The (``source_url``, ``target_url``) lookup uses
    :func:`canonicalize_webmention_storage_url` so cosmetic URL variants of the
    same logical pair collapse onto a single row instead of sprawling new
    status-token-bearing rows.
    """
    canonical_source = canonicalize_webmention_storage_url(source)
    canonical_target = canonicalize_webmention_storage_url(target)
    webmention, _created = Webmention.objects.get_or_create(
        source_url=canonical_source,
        target_url=canonical_target,
    )
    if vouch is not None:
        # The lookup can be stale by the time a processor verifies this row.
        # Conditional SQL keeps that verification authoritative on every backend.
        Webmention.objects.filter(pk=webmention.pk, vouch_verified_at__isnull=True).exclude(vouch_url=vouch).update(
            vouch_url=vouch, vouch_verified_at=None, modified=timezone.now()
        )
        webmention.refresh_from_db()
        if webmention.vouch_verified_at is not None and webmention.vouch_url != vouch:
            webmention._submitted_vouch_url = vouch  # type: ignore[attr-defined]
    return webmention


def _auth_request_client_redirect_error(client_id: str, redirect_uri: str, *, on: str) -> HttpResponse | None:
    """Run shared ``client_id``/``redirect_uri`` validation for AuthView GET and consent POST.

    Returns the appropriate ``HttpResponse`` error or ``None`` when all checks
    pass. ``on`` is included in log lines so the call site is identifiable.
    """
    if not is_valid_client_url(redirect_uri):
        logger.info(f"rejected invalid redirect_uri on auth {on}")
        return HttpResponse("invalid redirect_uri", status=400)
    if not is_valid_client_url(client_id):
        logger.info(f"rejected invalid client_id on auth {on}")
        return HttpResponse("invalid client_id", status=400)
    if not client_id_allowed(client_id):
        logger.warning(f"rejected disallowed client_id on auth {on}: {redact_url(client_id)!r}")
        return HttpResponse("invalid_client", status=400)
    if not redirect_uri_allowed(client_id, redirect_uri):
        logger.info(f"rejected redirect_uri not bound to client_id on auth {on}")
        return HttpResponse("invalid redirect_uri for client_id", status=400)
    return None


def _me_binding_error(user: AbstractBaseUser, submitted_me: str) -> HttpResponse | None:
    """Return a strict me-binding error response when configured policy rejects the request."""
    if not bool(getattr(settings, "INDIEWEB_BIND_ME_TO_USER", False)):
        return None
    expected_me = expected_me_for_user(user)
    if expected_me is None:
        logger.warning("rejected IndieAuth request because INDIEWEB_BIND_ME_TO_USER is enabled without profile URL")
        return HttpResponse("invalid me", status=400)
    if not me_matches_expected(submitted_me, expected_me):
        logger.warning(
            f"rejected IndieAuth request with mismatched me={redact_url_origin(submitted_me)!r}, "
            f"expected={redact_url_origin(expected_me)!r}"
        )
        return HttpResponse("invalid me", status=400)
    return None


def _reverse_request_namespace(request: HttpRequest, name: str) -> str:
    """Reverse ``name`` in the current URL namespace when one is active."""
    namespace = request.resolver_match.namespace if request.resolver_match else ""
    if namespace:
        try:
            return reverse(f"{namespace}:{name}")
        except NoReverseMatch:
            pass
    try:
        return reverse(name)
    except NoReverseMatch:
        # Useful in tests or direct view calls where resolver_match is absent,
        # but the bundled URLconf is still mounted with its default namespace.
        return reverse(f"indieweb:{name}")


def _common_path_prefix(*paths: str) -> str:
    """Return a slash-terminated path prefix common to all paths."""
    split_paths = [path.strip("/").split("/") for path in paths]
    common: list[str] = []
    for parts in zip(*split_paths, strict=False):
        if len(set(parts)) != 1:
            break
        common.append(parts[0])
    return f"/{'/'.join(common)}/" if common else "/"


def _indieauth_issuer(request: HttpRequest, authorization_path: str, token_path: str) -> str:
    """Build an issuer URL that is a prefix of the current metadata URL."""
    # The common-prefix branch handles script-prefix deployments such as /myapp/.well-known/...
    if request.path == INDIEAUTH_WELL_KNOWN_METADATA_PATH or request.path.startswith(
        f"{INDIEAUTH_WELL_KNOWN_METADATA_PATH}/"
    ):
        return request.build_absolute_uri("/")
    return request.build_absolute_uri(_common_path_prefix(request.path, authorization_path, token_path))


def _accept_media_ranges(request: HttpRequest) -> list[tuple[str, float, int]]:
    """Parse an Accept header into ``(media_range, q, order)`` tuples."""
    accept = request.headers.get("Accept", "")
    parsed: list[tuple[str, float, int]] = []
    for order, part in enumerate(accept.split(",")):
        item = part.strip()
        if not item:
            continue
        media_range, *parameters = (segment.strip() for segment in item.split(";"))
        q = 1.0
        for parameter in parameters:
            name, _, quality = parameter.partition("=")
            if name.strip().lower() == "q":
                quality = quality.strip()
                # HTTP qvalue: 0..1, at most three fractional digits, no signs
                # or exponents. Validate before float conversion (also bounds it).
                q = float(quality) if re.fullmatch(r"(?:0(?:\.[0-9]{0,3})?|1(?:\.0{0,3})?)", quality) else 0.0
                break
        parsed.append((media_range.lower(), q, order))
    return parsed


def _best_explicit_accept(request: HttpRequest, media_type: str) -> tuple[float, int] | None:
    """Return the best explicit Accept quality/order for ``media_type``."""
    matches = [(q, order) for accepted, q, order in _accept_media_ranges(request) if accepted == media_type and q > 0]
    if not matches:
        return None
    return max(matches, key=lambda match: (match[0], -match[1]))


def _prefers_json_response(request: HttpRequest) -> bool:
    """Return True only when JSON is explicitly requested over form encoding."""
    json_accept = _best_explicit_accept(request, "application/json")
    if json_accept is None:
        return False
    form_accept = _best_explicit_accept(request, "application/x-www-form-urlencoded")
    if form_accept is None:
        return True
    json_q, json_order = json_accept
    form_q, form_order = form_accept
    return json_q > form_q or (json_q == form_q and json_order < form_order)


def _redact_auth_code(code: str | None) -> str:
    """Return a log-safe representation of an authorization code.

    Passthrough mode keeps the short diagnostic prefix. Redact mode emits the
    ``redact_token`` digest, so no leading characters of the code are logged.
    """
    if not code:
        return "<empty>"
    if configured_mode() == "redact":
        return redact_token(code)
    if len(code) <= 6:
        return f"<redacted:{len(code)} chars>"
    return f"{code[:6]}..."


def _log_owner(owner: Any) -> str:
    """Return a token owner's identity for a log line, digested in redact mode."""
    return redact_state(str(owner))


def _authorization_header(request: HttpRequest) -> str | None:
    """Return the Authorization header value across Django client/server spellings."""
    auth_header = request.headers.get("authorization")
    if not auth_header:
        auth_header = request.META.get("Authorization")
    return auth_header


def _parse_bearer_authorization_header(auth_header: str | None) -> str | None:
    """Return a bearer token only for a strict two-part Authorization header."""
    if not auth_header:
        return None
    parts = auth_header.strip().split()
    if len(parts) != 2:
        return None
    scheme, token = parts
    if scheme.lower() != "bearer":
        return None
    return token


def _no_store(response: _ResponseT) -> _ResponseT:
    """Mark a response carrying credentials or grant data as non-cacheable."""
    response["Cache-Control"] = "no-store"
    response["Pragma"] = "no-cache"
    return response


def _no_store_no_referrer(response: _ResponseT) -> _ResponseT:
    """Mark a capability response non-cacheable and keep its URL out of ``Referer``."""
    _no_store(response)
    response["Referrer-Policy"] = "no-referrer"
    return response


def _bearer_authentication_error_response() -> HttpResponse:
    """Return the shared response for token-protected resource authentication failures."""
    response = HttpResponse("authentication error", status=401)
    response["Cache-Control"] = "no-store"
    response["WWW-Authenticate"] = "Bearer"
    return response


class CSRFExemptMixin(View):
    """Mixin to exempt views from CSRF protection."""

    @method_decorator(csrf_exempt)
    def dispatch(self, request: HttpRequest, *args: object, **kwargs: object) -> HttpResponseBase:
        return super().dispatch(request, *args, **kwargs)


class IndieAuthMetadataView(CorsMixin, View):
    """Public IndieAuth authorization server metadata endpoint."""

    cors_allowed_methods = ("GET",)

    def get(self, request: HttpRequest, *args: object, **kwargs: object) -> JsonResponse:
        authorization_path = _reverse_request_namespace(request, "auth")
        token_path = _reverse_request_namespace(request, "token")
        introspection_path = _reverse_request_namespace(request, "token-introspection")
        metadata = {
            "issuer": _indieauth_issuer(request, authorization_path, token_path),
            "authorization_endpoint": request.build_absolute_uri(authorization_path),
            "token_endpoint": request.build_absolute_uri(token_path),
            "introspection_endpoint": request.build_absolute_uri(introspection_path),
            "response_types_supported": ["code"],
            "grant_types_supported": ["authorization_code"],
            "code_challenge_methods_supported": list(pkce_methods_supported()),
            "scopes_supported": list(INDIEAUTH_METADATA_SCOPES_SUPPORTED),
            "service_documentation": INDIEAUTH_SERVICE_DOCUMENTATION_URL,
        }
        return JsonResponse(metadata)


class TokenAuthMixin(View):
    """
    Mixin for views that require token-based authentication.

    Validates Bearer tokens from the Authorization header and enforces
    scope-based authorization.
    """

    token: Token

    def authenticated(self, request: HttpRequest) -> bool:
        key = _parse_bearer_authorization_header(_authorization_header(request))
        if key is not None:
            try:
                self.token = Token.get_for_raw_key(key)
                if not self.token.owner.is_active:
                    logger.warning(f"Token owner is not active: {_log_owner(self.token.owner)}")
                    return False
                if self.token.is_expired():
                    logger.warning(f"Token expired: {redact_token(key)}")
                    return False
                self._bearer_identity = (
                    self.token.pk,
                    self.token.key,
                    self.token.owner_id,
                    self.token.client_id,
                    self.token.me,
                )
                return True
            except Token.DoesNotExist:
                logger.warning(f"Token not found: {redact_token(key)}")
                return False
            except Token.MultipleObjectsReturned:
                logger.warning(f"Multiple tokens found for bearer key: {redact_token(key)}")
                return False
        else:
            logger.warning("No authorization token provided in request")
            return False

    def mutation_authority_error(self, request: HttpRequest, *scopes: str) -> HttpResponse | None:
        """Refresh exact bearer authority immediately before a protected handoff.

        Host handlers own authorization once called; no database lock is held
        across their code. Source reads reuse this check after blocking setup.
        """
        # Client policy may execute host code, so resolve it before the final read.
        if not client_id_allowed(self.token.client_id):
            return HttpResponse("invalid_client", status=403)
        using = router.db_for_write(Token)
        try:
            current = Token.objects.using(using).select_related("owner").get(pk=self.token.pk)
        except Token.DoesNotExist:
            return _bearer_authentication_error_response()
        identity = (current.pk, current.key, current.owner_id, current.client_id, current.me)
        if identity != self._bearer_identity or not current.owner.is_active or current.is_expired():
            return _bearer_authentication_error_response()
        self.token = current
        if scopes and not any(self.authorized(current.client_id, current.scope, scope) for scope in scopes):
            return HttpResponse("authorization error", status=403)
        return None

    def authorized(self, client_id: str, scope: str | None, required_scope: str | None = None) -> bool:
        """Return whether the token's ``scope`` satisfies ``required_scope``.

        ``required_scope`` of ``None`` means "any authenticated token is allowed"
        (the caller has no operation-specific scope requirement). Otherwise
        ``scope`` is split on whitespace and compared exactly to ``required_scope``;
        substring matches do not count.
        """
        if required_scope is None:
            return True
        if scope is None:
            return False
        return required_scope in scope.split()

    @method_decorator(never_cache)
    @method_decorator(vary_on_headers("Authorization"))
    def dispatch(self, request: HttpRequest, *args: object, **kwargs: object) -> HttpResponseBase:
        if not self.authenticated(request):
            return _bearer_authentication_error_response()

        if not client_id_allowed(self.token.client_id):
            logger.warning(f"rejected disallowed client_id on resource server: {redact_url(self.token.client_id)!r}")
            return HttpResponse("invalid_client", status=403)

        return super().dispatch(request, *args, **kwargs)


@method_decorator(csrf_exempt, name="dispatch")
class AuthView(CSRFExemptMixin, CorsMixin, RateLimitMixin, IndieAuthBodyLimitMixin, View):
    """
    IndieAuth authorization endpoint.

    Handles the authorization flow where users grant permission to client applications.
    GET: Shows authorization consent screen
    POST: Handles consent form submission or verifies auth codes
    """

    required_params: list[str] = ["client_id", "redirect_uri", "state", "me"]
    rate_limit_key = "auth"
    cors_allowed_methods = ("GET", "POST")

    def _csrf_failure_response(self, request: HttpRequest, *args: object, **kwargs: object) -> HttpResponseBase | None:
        """Run Django's CSRF check for browser consent POSTs.

        The view is CSRF-exempt so IndieAuth clients can redeem codes; the
        browser consent form is checked here instead, after the body limit.
        """
        return CsrfViewMiddleware(lambda csrf_request: HttpResponse()).process_view(
            request,
            self.post,
            args,
            kwargs,
        )

    def get(self, request: HttpRequest, *args: object, **kwargs: object) -> HttpResponseBase:
        if not request.user.is_authenticated:
            login_url = getattr(settings, "LOGIN_URL", "/accounts/login/")
            return redirect_to_login(request.get_full_path(), login_url)
        client_id = request.GET.get("client_id")
        redirect_uri = request.GET.get("redirect_uri")
        state = request.GET.get("state")
        me = request.GET.get("me")
        logger.info(
            f"auth view get: {redact_url(client_id) if client_id else client_id}, "
            f"{redact_url(redirect_uri) if redirect_uri else redirect_uri}, "
            f"{redact_state(state) if state else state}, "
            f"{redact_url_origin(me) if me else me}"
        )
        required = [client_id, redirect_uri, state, me]

        for name, val in zip(self.required_params, required, strict=True):
            if val is None:
                err_msg = f"missing parameter {name}"
                logger.info(f"missing parameter: {name}")
                return HttpResponse(err_msg, status=404)

        raw_scope = request.GET.get("scope")
        length_error = _first_length_error(
            (
                ("client_id", client_id, AUTH_CLIENT_ID_MAX_LENGTH),
                ("redirect_uri", redirect_uri, AUTH_REDIRECT_URI_MAX_LENGTH),
                ("state", state, AUTH_STATE_MAX_LENGTH),
                ("me", me, AUTH_ME_MAX_LENGTH),
                ("scope", raw_scope, AUTH_SCOPE_MAX_LENGTH),
            )
        )
        if length_error is not None:
            return length_error

        # scope is optional; unknown scopes are intentionally preserved after normalization.
        scope = normalize_scope(raw_scope)
        # All required parameters are verified to be not None above
        assert client_id is not None
        assert redirect_uri is not None
        assert state is not None
        assert me is not None

        response_type = request.GET.get("response_type")
        if response_type is not None and response_type != "code":
            logger.info(f"rejected invalid response_type on auth get: {response_type!r}")
            return HttpResponse("invalid response_type", status=400)

        client_redirect_error = _auth_request_client_redirect_error(client_id, redirect_uri, on="get")
        if client_redirect_error is not None:
            return client_redirect_error

        me_binding_error = _me_binding_error(request.user, me)
        if me_binding_error is not None:
            return me_binding_error

        code_challenge = request.GET.get("code_challenge")
        code_challenge_method = request.GET.get("code_challenge_method")
        pkce_valid, code_challenge, effective_method = validate_authorization_pkce(
            code_challenge, code_challenge_method
        )
        if not pkce_valid:
            logger.info("rejected invalid PKCE parameters on auth get")
            return HttpResponse("invalid_request", status=400)

        # Parse scope into list for display
        scope_list = scope.split() if scope else []
        expected_me = expected_me_for_user(request.user)
        me_mismatch = expected_me is not None and not me_matches_expected(me, expected_me)

        # Render consent screen
        context = {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "state": state,
            "me": me,
            "scope": scope,
            "scope_list": scope_list,
            "code_challenge": code_challenge,
            "code_challenge_method": effective_method,
            "expected_me": expected_me,
            "me_mismatch": me_mismatch,
        }
        response = render(request, "indieweb/consent.html", context)
        response["X-Frame-Options"] = "DENY"
        response["Content-Security-Policy"] = "frame-ancestors 'none'"
        # Not "no-referrer": browsers would then send "Origin: null" with the
        # consent form, and Django's CSRF check would refuse every answer.
        response["Referrer-Policy"] = "same-origin"
        return _no_store(response)

    def post(self, request: HttpRequest, *args: object, **kwargs: object) -> HttpResponseBase:
        logger.info(f"auth view post: {request.method} {redact_url(request.path)}, {args}, {kwargs}")

        action = request.POST.get("action")
        if action in ["approve", "deny"]:
            csrf_failure = self._csrf_failure_response(request, *args, **kwargs)
            if csrf_failure is not None:
                return csrf_failure
            return self._handle_consent(request, action)
        return self._verify_auth_code(request)

    def _handle_consent(self, request: HttpRequest, action: str) -> HttpResponseBase:
        client_id = request.POST.get("client_id")
        redirect_uri = request.POST.get("redirect_uri")
        state = request.POST.get("state")
        me = request.POST.get("me")
        raw_scope = request.POST.get("scope")
        scope = normalize_scope(raw_scope)

        if not all([client_id, redirect_uri, state, me]):
            return HttpResponse("Missing required parameters", status=400)

        assert client_id is not None
        assert redirect_uri is not None
        assert state is not None
        assert me is not None

        length_error = _first_length_error(
            (
                ("client_id", client_id, AUTH_CLIENT_ID_MAX_LENGTH),
                ("redirect_uri", redirect_uri, AUTH_REDIRECT_URI_MAX_LENGTH),
                ("state", state, AUTH_STATE_MAX_LENGTH),
                ("me", me, AUTH_ME_MAX_LENGTH),
                ("scope", raw_scope, AUTH_SCOPE_MAX_LENGTH),
            )
        )
        if length_error is not None:
            return length_error

        if not request.user.is_authenticated:
            return HttpResponse("User not authenticated", status=401)

        client_redirect_error = _auth_request_client_redirect_error(client_id, redirect_uri, on="consent")
        if client_redirect_error is not None:
            return client_redirect_error

        me_binding_error = _me_binding_error(request.user, me)
        if me_binding_error is not None:
            return me_binding_error

        code_challenge = request.POST.get("code_challenge")
        code_challenge_method = request.POST.get("code_challenge_method")
        pkce_valid, stored_challenge, stored_method = validate_authorization_pkce(
            code_challenge, code_challenge_method
        )
        if not pkce_valid:
            logger.info("rejected invalid PKCE parameters on auth consent")
            return HttpResponse("invalid_request", status=400)

        if action == "deny":
            deny_params: dict[str, str] = {"error": "access_denied", "state": state}
            target = append_redirect_params(redirect_uri, deny_params)
            logger.info("auth view consent denied")
            return _no_store_no_referrer(redirect(target))

        auth_lifetimes()
        auth = replace_auth_code(
            owner=request.user,
            client_id=client_id,
            redirect_uri=redirect_uri,
            state=state,
            scope=scope,
            me=me,
            code_challenge=stored_challenge,
            code_challenge_method=stored_method,
        )
        authorization_path = _reverse_request_namespace(request, "auth")
        token_path = _reverse_request_namespace(request, "token")
        url_params: dict[str, str] = {
            "code": auth.key,
            "state": state,
            "me": me,
            "iss": _indieauth_issuer(request, authorization_path, token_path),
        }
        target = append_redirect_params(redirect_uri, url_params)
        logger.info("auth view consent approved")
        return _no_store_no_referrer(redirect(target))

    @staticmethod
    def _code_redemption_request_error(client_id: str, redirect_uri: str | None) -> HttpResponse | None:
        """Reject malformed or disallowed redemption parameters before any ``Auth`` lookup."""
        length_error = _first_length_error(
            (
                ("client_id", client_id, AUTH_CLIENT_ID_MAX_LENGTH),
                ("redirect_uri", redirect_uri, AUTH_REDIRECT_URI_MAX_LENGTH),
            )
        )
        if length_error is not None:
            return length_error

        if not is_valid_client_url(client_id):
            logger.info("rejected invalid client_id on code verification")
            return HttpResponse("invalid client_id", status=400)

        if not client_id_allowed(client_id):
            logger.warning(f"rejected disallowed client_id on code verification: {redact_url(client_id)!r}")
            return HttpResponse("invalid_client", status=400)

        if redirect_uri and not is_valid_client_url(redirect_uri):
            logger.info("rejected invalid redirect_uri on code verification")
            return HttpResponse("invalid_grant", status=400)
        return None

    def _verify_auth_code(self, request: HttpRequest) -> HttpResponseBase:
        """Redeem an authorization code at the authorization endpoint (profile-URL flow).

        Enforces the same binding checks as the token endpoint: the submitted
        ``redirect_uri`` must match the stored value, and a code issued with a
        PKCE challenge requires a matching ``code_verifier``. Any failure after
        the code is matched deletes it, and a successful redemption consumes it,
        so each code proves identity at most once.
        """
        auth_code = request.POST.get("code")
        client_id = request.POST.get("client_id")
        redirect_uri = request.POST.get("redirect_uri")
        code_verifier = request.POST.get("code_verifier")

        if not auth_code or not client_id:
            return HttpResponse("Missing code or client_id", status=400)

        request_error = self._code_redemption_request_error(client_id, redirect_uri)
        if request_error is not None:
            return request_error

        auth_lifetimes()
        logger.info(f"auth view post verification: {redact_url(client_id)}")
        try:
            auth = Auth.get_for_raw_key(auth_code, using=auth_grant_database(), client_id=client_id)
        except (Auth.DoesNotExist, Auth.MultipleObjectsReturned):
            return HttpResponse("Invalid authorization code", status=400)
        if auth_code_is_expired(auth):
            # Mirror the token-exchange path: an expired authorization code is
            # never reusable, and the row must not linger past its window
            # because a future verifier could otherwise observe the same
            # ``me`` for a long-stale code.
            auth.delete(using=auth._state.db)
            logger.info(f"rejected expired auth code on code verification: {redact_url(client_id)!r}")
            return HttpResponse("Invalid authorization code", status=400)
        reason = auth_code_redirect_uri_error(auth, redirect_uri) or auth_code_pkce_error(auth, code_verifier)
        if reason is not None:
            auth.delete(using=auth._state.db)
            logger.info(f"rejected auth code on code verification ({reason}): {redact_url(client_id)!r}")
            return HttpResponse("invalid_grant", status=400)
        if not consume_auth_code(auth):
            logger.info(f"rejected unavailable auth code on code verification: {redact_url(client_id)!r}")
            return HttpResponse("Invalid authorization code", status=400)
        response_values = {"me": auth.me}
        if _prefers_json_response(request):
            return JsonResponse(response_values, status=200)
        return HttpResponse(urlencode(response_values), status=200, content_type="application/x-www-form-urlencoded")


class TokenView(CSRFExemptMixin, CorsMixin, RateLimitMixin, IndieAuthBodyLimitMixin, View):
    """
    IndieAuth token endpoint.

    Exchanges valid authorization codes for access tokens that can be used
    to authenticate API requests.
    """

    rate_limit_key = "token"
    cors_allowed_methods = ("POST",)

    def send_token(
        self,
        request: HttpRequest,
        me: str,
        client_id: str,
        scope: str | None,
        owner: AbstractBaseUser,
        *,
        using: str | None = None,
    ) -> HttpResponse:
        using = using or auth_grant_database()
        _, lifetime = auth_lifetimes()
        expires_at = timezone.now() + timedelta(seconds=lifetime)
        # No scope is stored as "" so the unique grant identity applies and a
        # concurrent first issuance cannot create a second no-scope token:
        # ``get_or_create`` then returns the row the other request created.
        token, created = Token.objects.using(using).get_or_create(
            me=me,
            client_id=client_id,
            scope=scope or "",
            owner_id=owner.pk,
            defaults={"expires_at": expires_at},
        )
        if not created:
            # Lock the existing row before key rotation so a concurrent
            # reissue cannot interleave another rotation between read and
            # save. ``select_for_update`` is a no-op on SQLite, but the
            # outer ``transaction.atomic()`` plus the auth-code delete-count
            # gate still serialize entry to this branch on every backend.
            Token.objects.using(using).select_for_update().filter(pk=token.pk).first()
            token.set_key()
            token.expires_at = expires_at
            token.save(using=using, update_fields=["key", "expires_at", "modified"])
        raw_key = token.raw_key
        if raw_key is None:
            raise RuntimeError("token issuance did not produce a raw bearer key")
        remaining = max(0, math.floor((expires_at - timezone.now()).total_seconds()))
        response_values: dict[str, str | int] = {
            "access_token": raw_key,
            "token_type": "Bearer",
            "expires_in": remaining,
            "scope": token.scope or "",
            "me": token.me,
        }
        status_code = 201 if created else 200
        if _prefers_json_response(request):
            return _no_store(JsonResponse(response_values, status=status_code))
        response = urlencode(response_values)
        return _no_store(HttpResponse(response, status=status_code, content_type="application/x-www-form-urlencoded"))

    def _invalid_grant_response(self) -> HttpResponse:
        return HttpResponse("invalid_grant", status=400, content_type="application/x-www-form-urlencoded")

    def _consume_invalid_grant(self, auth: Auth, message: str) -> HttpResponse:
        """Delete a matched auth code and return the token endpoint's invalid_grant response."""
        logger.error(message)
        auth.delete(using=auth._state.db)
        return self._invalid_grant_response()

    def _check_pkce(self, auth: Auth, code_verifier: str | None) -> HttpResponse | None:
        """Verify PKCE for a token exchange. Deletes ``auth`` on failure to preserve one-time use."""
        reason = auth_code_pkce_error(auth, code_verifier)
        if reason is not None:
            return self._consume_invalid_grant(auth, f"{reason} on token exchange")
        return None

    def _get_auth_for_exchange(self, code: str, client_id: str) -> Auth | HttpResponse:
        """Return the matched auth code or the existing invalid_grant response."""
        try:
            return Auth.get_for_raw_key(code, using=auth_grant_database(), client_id=client_id)
        except Auth.DoesNotExist:
            logger.error(f"Auth not found for code={_redact_auth_code(code)}, client_id={log_client_id(client_id)}")
            return HttpResponse("invalid_grant", status=400, content_type="application/x-www-form-urlencoded")
        except Auth.MultipleObjectsReturned:
            logger.warning(
                f"Multiple auth codes found for code={_redact_auth_code(code)}, "
                f"client_id={log_client_id(client_id)}; rejecting"
            )
            hashed = Auth.hash_key(code) if not Auth.is_hashed_key(code) else code
            Auth.objects.using(auth_grant_database()).filter(key__in=(hashed, code), client_id=client_id).delete()
            return HttpResponse("invalid_grant", status=400, content_type="application/x-www-form-urlencoded")

    def _check_redirect_uri(self, auth: Auth, redirect_uri: str | None) -> HttpResponse | None:
        """Verify redirect_uri binding for a matched authorization code."""
        reason = auth_code_redirect_uri_error(auth, redirect_uri)
        if reason is not None:
            return self._consume_invalid_grant(auth, f"{reason} on token exchange")
        return None

    def _check_input_lengths(self, request: HttpRequest) -> HttpResponse | None:
        """Reject overlong protocol fields before any DB lookup or write."""
        return _first_length_error(
            (
                ("client_id", request.POST.get("client_id"), AUTH_CLIENT_ID_MAX_LENGTH),
                ("redirect_uri", request.POST.get("redirect_uri"), AUTH_REDIRECT_URI_MAX_LENGTH),
                ("me", request.POST.get("me"), AUTH_ME_MAX_LENGTH),
                ("scope", request.POST.get("scope"), AUTH_SCOPE_MAX_LENGTH),
                ("state", request.POST.get("state"), AUTH_STATE_MAX_LENGTH),
            )
        )

    def _check_me_binding(self, auth: Auth, me: str | None, client_id: str) -> HttpResponse | None:
        """Reject token exchanges whose request-supplied ``me`` does not match ``auth.me``.

        The issued token is always bound to the consent-validated ``auth.me``;
        a different submitted ``me`` is treated as a substitution attempt.
        """
        if me and auth.me and normalize_redirect_uri(me) != normalize_redirect_uri(auth.me):
            return self._consume_invalid_grant(
                auth,
                f"Rejected token exchange with mismatched me for client_id={log_client_id(client_id)}",
            )
        return None

    def post(self, request: HttpRequest, *args: object, **kwargs: object) -> HttpResponse:  # noqa: C901
        # Get parameters from request
        code = request.POST.get("code")
        client_id = request.POST.get("client_id")
        redirect_uri = request.POST.get("redirect_uri")
        code_verifier = request.POST.get("code_verifier")
        grant_type = request.POST.get("grant_type")

        # These are sometimes sent but not required by spec
        me = request.POST.get("me")
        requested_scope = request.POST.get("scope")

        # Validate required parameters
        if not code or not client_id:
            logger.error(
                f"Missing required parameters: code={_redact_auth_code(code)}, client_id={log_client_id(client_id)}"
            )
            return HttpResponse("invalid_request", status=400, content_type="application/x-www-form-urlencoded")

        parameter_error = (
            self._check_input_lengths(request)
            or _token_grant_type_error(grant_type)
            or _token_client_id_error(client_id)
        )
        if parameter_error is not None:
            return parameter_error

        if redirect_uri and not is_valid_client_url(redirect_uri):
            logger.error("Rejected invalid redirect_uri on token exchange")
            return HttpResponse("invalid_grant", status=400, content_type="application/x-www-form-urlencoded")

        auth_lifetimes()

        # Find auth by code and client_id
        auth = self._get_auth_for_exchange(code, client_id)
        if isinstance(auth, HttpResponse):
            return auth

        # Already-stored redirect_uri values are not re-validated structurally;
        # they were validated when the auth code was issued (or pre-date validation).
        redirect_uri_error = self._check_redirect_uri(auth, redirect_uri)
        if redirect_uri_error is not None:
            return redirect_uri_error

        pkce_error = self._check_pkce(auth, code_verifier)
        if pkce_error is not None:
            return pkce_error

        stored_scope = normalize_scope(auth.scope)
        normalized_request_scope = normalize_scope(requested_scope)
        if requested_scope is not None and normalized_request_scope != stored_scope:
            return self._consume_invalid_grant(
                auth, f"Scope mismatch on token exchange for client_id={log_client_id(client_id)}"
            )

        me_error = self._check_me_binding(auth, me, client_id)
        if me_error is not None:
            return me_error
        me = auth.me
        scope = stored_scope

        logger.info(
            f"token view post: {redact_url(client_id)}, {redact_url_origin(me) if me else me}, "
            f"{_redact_auth_code(code)} {scope}"
        )

        # Check if auth code is still valid
        if auth_code_is_expired(auth):
            return self._consume_invalid_grant(auth, f"Auth code expired for client_id={log_client_id(client_id)}")

        # Serialize the consume-and-issue sequence so two concurrent token
        # exchanges for the same authorization code cannot both succeed. The
        # delete-count gate in ``consume_auth_code`` is authoritative on
        # every backend: a ``False`` return means another exchange or
        # redemption already consumed the code, and we must return
        # ``invalid_grant`` without issuing a token.
        with transaction.atomic(using=auth._state.db):
            if not consume_auth_code(auth):
                logger.error(
                    f"Auth code unavailable after serialized redemption for client_id={log_client_id(client_id)}"
                )
                return self._invalid_grant_response()

            # Token issue/reissue stays inside the atomic block so the
            # existing-row reissue path can lock the ``Token`` row before
            # rotating its key on Postgres/MySQL.
            return self.send_token(request, me, client_id, scope, auth.owner, using=auth._state.db)


def _authorization_bearer_token(request: HttpRequest) -> str | None:
    """Return the bearer token from the Authorization header, if present."""
    return _parse_bearer_authorization_header(_authorization_header(request))


def _token_timestamp(value: datetime) -> int:
    """Return a whole-second Unix timestamp for a Django datetime value."""
    return math.floor(value.timestamp())


class TokenIntrospectionView(CSRFExemptMixin, CorsMixin, RateLimitMixin, IndieAuthBodyLimitMixin, View):
    """IndieAuth token introspection endpoint for verifying issued bearer tokens."""

    rate_limit_key = "token_introspection"
    cors_allowed_methods = ("POST",)

    def _inactive_response(self) -> JsonResponse:
        return _no_store(JsonResponse({"active": False}))

    def _submitted_token(self, request: HttpRequest) -> str:
        value = request.POST.get("token")
        if value:
            return value
        return _authorization_bearer_token(request) or ""

    def _token_for_key(self, key: str, *, log_prefix: str) -> Token | None:
        try:
            token = Token.get_for_raw_key(key)
        except Token.DoesNotExist:
            logger.info(f"{log_prefix} token not found: {redact_token(key)}")
            return None
        except Token.MultipleObjectsReturned:
            logger.warning(f"{log_prefix} found multiple tokens for submitted key: {redact_token(key)}")
            return None
        if not token.owner.is_active:
            logger.info(f"{log_prefix} rejected inactive token owner: {_log_owner(token.owner)}")
            return None
        if token.is_expired():
            logger.info(f"{log_prefix} rejected expired token: {redact_token(key)}")
            return None
        if not client_id_allowed(token.client_id):
            logger.warning(f"{log_prefix} rejected disallowed client_id: {redact_url(token.client_id)!r}")
            return None
        return token

    def _caller_token(self, request: HttpRequest) -> Token | HttpResponse:
        authorization = _authorization_header(request)
        key = _parse_bearer_authorization_header(authorization)
        if key is None:
            logger.warning("No valid introspection caller bearer token provided")
            return _bearer_authentication_error_response()
        token = self._token_for_key(key, log_prefix="introspection caller")
        if token is None:
            return _bearer_authentication_error_response()
        return token

    def _active_response(self, token: Token) -> JsonResponse:
        response_values: dict[str, bool | int | str] = {
            "active": True,
            "me": token.me,
            "client_id": token.client_id,
            "scope": token.scope or "",
            "iat": _token_timestamp(token.created),
        }
        if token.expires_at is not None:
            response_values["exp"] = _token_timestamp(token.expires_at)
        return _no_store(JsonResponse(response_values))

    @staticmethod
    def _authority(token: Token) -> tuple[object, ...]:
        """Capture immutable authority before passing mutable instances to host code."""
        return (
            token.pk,
            token.key,
            token.owner_id,
            token.client_id,
            token.me,
            token.scope,
            token.created,
            token.expires_at,
        )

    def _unchanged_authority(self, token: Token | None, expected: tuple[object, ...]) -> bool:
        return (
            token is not None
            and self._authority(token) == expected
            and token.owner.is_active
            and not token.is_expired()
        )

    def post(self, request: HttpRequest, *args: object, **kwargs: object) -> HttpResponse:
        caller_token = self._caller_token(request)
        if isinstance(caller_token, HttpResponse):
            return caller_token

        submitted_token = self._submitted_token(request)
        token = self._token_for_key(submitted_token, log_prefix="introspection target")
        if token is None:
            return self._inactive_response()
        if token.owner_id != caller_token.owner_id:
            logger.info("introspection rejected target token owned by a different user")
            return self._inactive_response()
        caller_pk, target_pk = caller_token.pk, token.pk
        caller_authority = self._authority(caller_token)
        target_authority = self._authority(token)
        if not introspection_authorizer_allows(caller_token, token):
            logger.info("introspection rejected target token under configured authorizer policy")
            return self._inactive_response()
        # Client policy can also execute host code. Finish all hooks before a
        # single joined read from the authoritative write database; do not hold
        # locks across host code or call the authorizer a second time.
        if not client_id_allowed(caller_token.client_id):
            return _bearer_authentication_error_response()
        if not client_id_allowed(token.client_id):
            return self._inactive_response()
        current = {
            grant.pk: grant
            for grant in Token.objects.using(router.db_for_write(Token))
            .filter(pk__in=[caller_pk, target_pk])
            .select_related("owner")
        }
        if not self._unchanged_authority(current.get(caller_pk), caller_authority):
            return _bearer_authentication_error_response()
        target = current.get(target_pk)
        if not self._unchanged_authority(target, target_authority):
            return self._inactive_response()
        assert target is not None
        return self._active_response(target)


class UserLoginRequiredMixin(View):
    """Mixin for private browser views that require a logged-in Django user."""

    @method_decorator(never_cache)
    def dispatch(self, request: HttpRequest, *args: object, **kwargs: object) -> HttpResponseBase:
        if not request.user.is_authenticated:
            login_url = getattr(settings, "LOGIN_URL", "/accounts/login/")
            return redirect_to_login(request.get_full_path(), login_url)
        return super().dispatch(request, *args, **kwargs)


@method_decorator(xframe_options_deny, name="dispatch")
class TokenManagementView(UserLoginRequiredMixin, View):
    """List access tokens owned by the authenticated user."""

    def get(self, request: HttpRequest, *args: object, **kwargs: object) -> HttpResponseBase:
        tokens = (
            Token.objects.using(router.db_for_write(Token))
            .filter(owner_id=request.user.pk)
            .order_by("-created", "-pk")
        )
        paginator = Paginator(tokens, 50)
        page = paginator.get_page(request.GET.get("page"))
        response = render(
            request,
            "indieweb/tokens.html",
            {"tokens": page.object_list, "page_obj": page, "paginator": paginator},
        )
        response["Content-Security-Policy"] = "frame-ancestors 'none'"
        return response


@method_decorator(xframe_options_deny, name="dispatch")
class TokenRevokeView(UserLoginRequiredMixin, View):
    """Revoke an access token owned by the authenticated user."""

    def post(self, request: HttpRequest, pk: int, *args: object, **kwargs: object) -> HttpResponseBase:
        using = router.db_for_write(Token)
        with transaction.atomic(using=using):
            grants = Token.objects.using(using).filter(pk=pk, owner_id=request.user.pk)
            # Lock the owned row before Django's deletion collector runs. Host
            # signal receivers or relations to Token turn ``delete()`` into a
            # SELECT followed by ``DELETE ... WHERE id IN (...)`` without the
            # owner predicate; the row lock keeps a concurrent owner transfer
            # out of that window. The fast path keeps the predicate as well.
            locked = list(grants.select_for_update().values_list("pk", flat=True))
            deleted = grants.delete()[0] if locked else 0
        if not deleted:
            # Return inside dispatch so missing/foreign IDs get the same
            # private cache and framing policy as successful revocations.
            response = HttpResponse(
                "Token not found. It may already be revoked.", status=404, content_type="text/plain"
            )
        else:
            response = redirect("indieweb:tokens")
        response["Content-Security-Policy"] = "frame-ancestors 'none'"
        return response


class MicropubView(CSRFExemptMixin, CorsMixin, RateLimitMixin, TokenAuthMixin, View):
    """
    Micropub endpoint for creating posts.

    Implements the Micropub protocol for creating content on the site.
    Requires valid access token with appropriate scope.
    GET: Returns configuration/verification info or handles queries
    POST: Creates new content
    """

    request: HttpRequest
    rate_limit_key = "micropub"
    cors_allowed_methods = ("GET", "POST")

    @staticmethod
    def _check_publication_properties(properties: dict[str, Any]) -> None:
        """Raise ``MicropubUnsupportedPublication`` for a value the handler does not declare as supported."""
        if not properties.keys().isdisjoint(MICROPUB_PUBLICATION_PROPERTIES):
            check_publication_properties(properties, get_micropub_handler())

    @staticmethod
    def _unsupported_publication_response(exc: MicropubUnsupportedPublication) -> HttpResponse:
        """Return the Micropub JSON error; its description names no submitted value."""
        return JsonResponse({"error": "invalid_request", "error_description": str(exc)}, status=400)

    def _parse_form_request(self, request: HttpRequest) -> dict[str, Any]:
        """Parse a form-encoded or multipart create and store its photos once everything else is acceptable."""
        properties = parse_form_properties(request)
        self._check_publication_properties(properties)
        uploads = [*request.FILES.getlist("photo"), *request.FILES.getlist("photo[]")]
        urls = store_uploads(request, uploads, owned_names=getattr(self, "_create_upload_names", None))
        if urls:
            properties.setdefault("photo", []).extend(urls)
        return properties

    def parse_request_data(self, request: HttpRequest) -> dict[str, Any]:
        """Parse Micropub data from either form-encoded or JSON request."""
        if request_content_type(request) == "application/json":
            properties = parse_json_properties(request)
            self._check_publication_properties(properties)
            # A handler would take the first character of a string for the value.
            if not all(isinstance(values, list) for values in properties.values()):
                raise MicropubInvalidProperties("Micropub JSON property values must be arrays")
            return properties
        else:
            return self._parse_form_request(request)

    def _required_scope(self, request: HttpRequest) -> str | None:
        """Return the Micropub scope required for this request.

        The W3C Micropub Recommendation (§5 Scope) allows servers to define
        their own granular scopes. This is the project's chosen mapping;
        it follows the operation taxonomy that Micropub defines and uses
        the conventional scope names that reference clients (Quill, Indigenous,
        Micropublish) request:

        * ``POST`` (no action) → ``create`` (legacy alias ``post`` accepted)
        * ``POST action=update`` → ``update``
        * ``POST action=delete`` → ``delete``
        * ``POST action=undelete`` → ``undelete``
        * ``GET ?q=source`` → ``update`` (typical "read before update" use case;
          the spec does not define a separate read scope)
        * ``GET ?q=config``, ``?q=syndicate-to``, ``?q=category``, ``?q=channel``,
          ``?q=media-endpoint``, ``?q=post-types``, ``GET`` (no ``q``) → ``None``
          (token-required, no scope gate)
        """
        if request.method == "POST":
            action = submitted_action(request)
            return action if action in MICROPUB_ENTRY_ACTIONS else "create"
        if request.method == "GET" and request.GET.get("q") == "source":
            return "update"
        return None

    def _create_scope_authorized(self) -> bool:
        """Return whether the token may create posts (``create`` or its legacy alias ``post``)."""
        return self.authorized(self.token.client_id, self.token.scope, "create") or self.authorized(
            self.token.client_id, self.token.scope, "post"
        )

    def _scope_authorized(self, request: HttpRequest) -> bool:
        """Apply the per-operation scope gate, accepting ``post`` as a ``create`` alias.

        A multipart POST is refused up front unless the token may create, because
        only create requests carry files and reading the action from a multipart
        body runs Django's upload handlers.
        """
        if (
            request.method == "POST"
            and request_content_type(request) == "multipart/form-data"
            and not self._create_scope_authorized()
        ):
            return False
        required = self._required_scope(request)
        if required is None:
            return True
        if required == "create":
            return self._create_scope_authorized()
        return self.authorized(self.token.client_id, self.token.scope, required)

    @staticmethod
    def _entry_handler_url(request: HttpRequest, handler: MicropubContentHandler, url: str) -> str:
        """Resolve an admitted absolute URL to the bundled example's stored path."""
        if (
            type(handler) is InMemoryMicropubHandler
            and not url.startswith("/")
            and "?" not in url
            and "#" not in url
            and micropub_urls.action_url_is_local(request, url)
        ):
            return urlsplit(url).path
        return url

    @staticmethod
    def _created_response(request: HttpRequest, entry: MicropubEntry) -> HttpResponse:
        """Return ``201 Created`` with the absolute URL of the entry as ``Location``."""
        response = HttpResponse(status=201)
        response["Location"] = entry.url if entry.url.startswith("http") else request.build_absolute_uri(entry.url)
        return response

    def _create_parse_error_response(
        self,
        exc: MicropubMediaUploadError
        | MicropubInvalidProperties
        | MicropubUnsupportedFileField
        | MicropubUnsupportedHtmlContent
        | MicropubUnsupportedPublication,
    ) -> HttpResponse:
        """Map a create-request parsing failure to its error response."""
        if isinstance(exc, MicropubMediaUploadError):
            return _micropub_media_upload_error_response(exc)
        if isinstance(exc, MicropubUnsupportedFileField):
            return HttpResponse("invalid_request: file uploads are only supported for photo", status=400)
        if isinstance(exc, MicropubUnsupportedHtmlContent):
            return JsonResponse({"error": "invalid_request", "error_description": str(exc)}, status=400)
        if isinstance(exc, MicropubUnsupportedPublication):
            return self._unsupported_publication_response(exc)
        return _invalid_request()

    def _update_property_error(self, request: HttpRequest, updates: dict[str, Any]) -> HttpResponse | None:
        """Return the error for an update of server-managed, invalid or unsupported property values."""
        if updates_have_server_managed_property(updates) or updates_have_invalid_url_property(updates, request):
            return _invalid_request()
        try:
            for operation in ("replace", "add"):
                self._check_publication_properties(updates.get(operation, {}))
        except MicropubUnsupportedPublication as exc:
            return self._unsupported_publication_response(exc)
        return None

    def _post_action_response(self, request: HttpRequest) -> HttpResponse | None:
        """Dispatch a Micropub action POST, or return ``None`` for create requests.

        ``update`` is JSON-only; ``delete`` and ``undelete`` accept form-encoded and JSON bodies.
        """
        action = submitted_action(request)
        if action not in MICROPUB_ENTRY_ACTIONS:
            return None
        url = submitted_url(request)
        if not url or not micropub_urls.action_url_is_local(request, url):
            return _invalid_request()
        policy_response = _enforce_micropub_url_policy(url, "entry", request)
        if policy_response is not None:
            return policy_response
        if action == "update":
            return self._handle_update(request, url)
        if action == "delete":
            return self._mutate_entry(
                request, action, url, lambda handler, url: handler.delete_entry(url, self.token.owner)
            )
        return self._mutate_entry(
            request, action, url, lambda handler, url: handler.undelete_entry(url, self.token.owner)
        )

    def _handle_update(self, request: HttpRequest, url: str) -> HttpResponse:
        """Validate the operations of ``action=update`` before forwarding them."""
        updates = update_operations(json_payload(request) or {})
        if updates is None:
            return _invalid_request()
        property_error = self._update_property_error(request, updates)
        if property_error is not None:
            return property_error
        return self._mutate_entry(
            request,
            "update",
            url,
            lambda handler, entry_url: handler.update_entry(entry_url, updates, self.token.owner),
        )

    def _mutate_entry(
        self, request: HttpRequest, action: str, url: str, mutate: Callable[[MicropubContentHandler, str], Any]
    ) -> HttpResponse:
        """Run one handler mutation while the token still has the scope named like the action.

        Answers ``204``, or ``201`` with the new ``Location`` when the entry
        has another URL afterwards.
        """
        handler = get_micropub_handler()
        url = self._entry_handler_url(request, handler, url)
        try:
            authority_error = self.mutation_authority_error(request, action)
            if authority_error is not None:
                return authority_error
            entry = mutate(handler, url)
        except Exception as exc:
            return _micropub_handler_error(f"{action}_entry", f"url={redact_url(url)!r}", exc)
        if action == "delete" or entry.url == url:
            return HttpResponse(status=204)
        return self._created_response(request, entry)

    def _micropub_config(self, request: HttpRequest) -> dict[str, Any]:
        """Return a copied handler config with view-owned defaults injected."""
        handler = get_micropub_handler()
        config = dict(handler.get_config(self.token.owner))
        if not config.get("media-endpoint"):
            config["media-endpoint"] = request.build_absolute_uri(_reverse_request_namespace(request, "media"))
        return config

    def _config_list(self, request: HttpRequest, config_key: str) -> list[Any]:
        """Return a list-valued config property, empty when the handler omits it or returns another type."""
        value = self._micropub_config(request).get(config_key, [])
        return value if isinstance(value, list) else []

    def _handle_config_query(self, request: HttpRequest) -> HttpResponse:
        """Return the aggregate ``q=config`` response with media-endpoint and ``q`` advertisement."""
        return _json_response({**self._micropub_config(request), "q": list(SUPPORTED_MICROPUB_QUERIES)})

    def _handle_list_config_query(self, request: HttpRequest, config_key: str) -> HttpResponse:
        """Return a list-valued config property under ``config_key`` with filter/limit/offset.

        Used for ``q=category`` (``categories``), ``q=channel`` (``channels``) and
        ``q=post-types``, which ``post-type`` narrows before the list filters.
        """
        items = self._config_list(request, config_key)
        post_type = request.GET.get("post-type")
        if config_key == "post-types" and post_type:
            items = [item for item in items if isinstance(item, dict) and item.get("type") == post_type]
        filtered = filtered_query_items(items, request)
        if filtered is None:
            return _invalid_request()
        return _json_response({config_key: filtered})

    def _handle_media_endpoint_query(self, request: HttpRequest) -> HttpResponse:
        """Return the effective media endpoint as a direct config subquery."""
        return _json_response({"media-endpoint": self._micropub_config(request)["media-endpoint"]})

    def _handle_syndicate_to_query(self, request: HttpRequest) -> HttpResponse:
        """Return configured Micropub syndication targets as a direct config query."""
        return _json_response({"syndicate-to": self._config_list(request, "syndicate-to")})

    def _handle_source_query(self, request: HttpRequest) -> HttpResponse:
        """Dispatch ``GET ?q=source`` using the configured content handler."""
        handler = get_micropub_handler()
        if "url" not in request.GET:
            return self._handle_source_list_query(request, handler)

        url = request.GET.get("url")
        if not url:
            return _invalid_request()

        policy_response = _enforce_micropub_url_policy(url, "entry", request)
        if policy_response is not None:
            return policy_response

        authority_error = self.mutation_authority_error(request, "update")
        if authority_error is not None:
            return authority_error
        try:
            entry = handler.get_entry(self._entry_handler_url(request, handler, url), self.token.owner)
        except Exception as exc:
            return _micropub_handler_error("get_entry", f"url={redact_url(url)!r}", exc)
        if entry is None:
            logger.warning(f"get_entry did not find url={redact_url(url)!r}")
            return _invalid_request()

        requested_properties = request.GET.getlist("properties[]")
        if requested_properties:
            properties = {
                property_name: entry.properties[property_name]
                for property_name in requested_properties
                if property_name in entry.properties
            }
            # Micropub §3.7.2's selective-properties examples omit ``type``.
            body: dict[str, Any] = {"properties": properties}
        else:
            body = {"type": entry.type, "properties": entry.properties}
        return _json_response(body)

    @staticmethod
    def _source_list_item(entry: MicropubEntry) -> dict[str, Any]:
        """Return the Microformats-style source-list item for a handler entry."""
        properties = dict(entry.properties)
        properties.setdefault("url", [entry.url])
        return {"type": entry.type, "properties": properties}

    def _handle_source_list_query(self, request: HttpRequest, handler: MicropubContentHandler) -> HttpResponse:
        """Dispatch ``GET ?q=source`` without ``url`` into the optional list hook."""
        try:
            effective_limit, effective_offset = query_page(request)
        except ValueError:
            return _invalid_request()

        authority_error = self.mutation_authority_error(request, "update")
        if authority_error is not None:
            return authority_error
        try:
            result = handler.list_entries(
                self.token.owner,
                limit=effective_limit,
                offset=effective_offset,
                filter=request.GET.get("filter") or None,
            )
        except Exception as exc:
            return _micropub_handler_error(
                "list_entries",
                "source list query "
                f"limit={effective_limit!r} offset={effective_offset!r} "
                f"filter={redact_text(request.GET.get('filter') or '')!r}",
                exc,
            )

        if result is None:
            return _not_implemented()

        return _paged_response(
            [self._source_list_item(entry) for entry in result.entries[:effective_limit]],
            limit=effective_limit,
            offset=effective_offset,
            total=result.total,
        )

    def post(self, request: HttpRequest, *args: object, **kwargs: object) -> HttpResponse:
        """Handle POST requests to create or modify content."""
        self.request = request

        # Malformed JSON must not reach the create path as an empty post.
        if has_malformed_json(request):
            return _invalid_request()

        if not self._scope_authorized(request):
            return HttpResponse("authorization error", status=403)

        action_response = self._post_action_response(request)
        if action_response is not None:
            return action_response

        # Form field names are refused before parsing can store an upload.
        if request_content_type(request) != "application/json" and has_server_managed_property(request.POST):
            return _invalid_request()

        return self._handle_create(request)

    def _handle_create(self, request: HttpRequest) -> HttpResponse:
        """Keep inline uploads owned until the content handler accepts the entry."""
        self._create_upload_names: list[str] = []
        entry_created = False
        try:
            # Parse properties from request
            try:
                properties = self.parse_request_data(request)
            except (
                MicropubMediaUploadError,
                MicropubInvalidProperties,
                MicropubUnsupportedFileField,
                MicropubUnsupportedHtmlContent,
                MicropubUnsupportedPublication,
            ) as exc:
                return self._create_parse_error_response(exc)
            if (
                has_server_managed_property(properties)
                or has_invalid_url_property(properties, request)
                or not normalize_slug_property(properties)
            ):
                return _invalid_request()

            # Get the content handler and create entry
            handler = get_micropub_handler()

            authority_error = self.mutation_authority_error(request, "create", "post")
            if authority_error is not None:
                return authority_error

            try:
                entry = handler.create_entry(properties, self.token.owner)
            except Exception as exc:
                return _micropub_handler_error("create_entry", "request", exc)
            entry_created = True
        finally:
            if not entry_created:
                delete_stored_uploads(self._create_upload_names)

        return self._created_response(request, entry)

    def get(self, request: HttpRequest, *args: object, **kwargs: object) -> HttpResponse:
        """Handle GET requests for queries and configuration."""
        if not self._scope_authorized(request):
            return HttpResponse("authorization error", status=403)

        q = request.GET.get("q")

        if q == "config":
            return self._handle_config_query(request)
        elif q == "source":
            return self._handle_source_query(request)
        elif q == "syndicate-to":
            return self._handle_syndicate_to_query(request)
        elif q == "category":
            return self._handle_list_config_query(request, "categories")
        elif q == "channel":
            return self._handle_list_config_query(request, "channels")
        elif q == "media-endpoint":
            return self._handle_media_endpoint_query(request)
        elif q == "post-types":
            return self._handle_list_config_query(request, "post-types")
        else:
            # Default response with user's me URL
            params = {"me": self.token.me}
            return HttpResponse(urlencode(params), status=200)


class MicropubMediaView(CSRFExemptMixin, CorsMixin, RateLimitMixin, TokenAuthMixin, View):
    """
    Micropub media endpoint for direct file uploads and host-owned media hooks.

    Accepts multipart/form-data uploads with a single ``file`` part, stores
    the file through Django's configured storage backend, and returns the
    stored media URL in the Location header. Optional source and delete hooks
    are delegated to the configured Micropub handler when the host implements
    them.
    """

    rate_limit_key = "media"
    cors_allowed_methods = ("GET", "POST")

    def _scope_authorized(self) -> bool:
        """Require the conventional Micropub ``media`` scope for all media operations."""
        return self.authorized(self.token.client_id, self.token.scope, MICROPUB_MEDIA_SCOPE)

    @staticmethod
    def _media_item_body(item: MicropubMediaItem) -> dict[str, Any]:
        properties = dict(item.properties)
        properties.setdefault("url", [item.url])
        return {"properties": properties}

    @staticmethod
    def _handler_overrides(handler: MicropubContentHandler, method_name: str) -> bool:
        return getattr(type(handler), method_name) is not getattr(MicropubContentHandler, method_name)

    def _handle_source_by_url_query(self, request: HttpRequest, handler: MicropubContentHandler) -> HttpResponse:
        url = request.GET.get("url")
        if not url:
            return _invalid_request()
        policy_response = _enforce_micropub_url_policy(url, "media", request)
        if policy_response is not None:
            return policy_response
        if not self._handler_overrides(handler, "get_media"):
            return _not_implemented()
        authority_error = self.mutation_authority_error(request, MICROPUB_MEDIA_SCOPE)
        if authority_error is not None:
            return authority_error
        try:
            item = handler.get_media(url, self.token.owner)
        except Exception as exc:
            return _micropub_handler_error("get_media", f"url={redact_url(url)!r}", exc)
        if item is None:
            logger.warning(f"get_media did not find url={redact_url(url)!r}")
            return _invalid_request()
        return _json_response(self._media_item_body(item))

    def _handle_source_list_query(self, request: HttpRequest, handler: MicropubContentHandler) -> HttpResponse:
        if not self._handler_overrides(handler, "list_media"):
            return _not_implemented()

        try:
            limit, effective_offset = query_page(request)
        except ValueError:
            return _invalid_request()

        authority_error = self.mutation_authority_error(request, MICROPUB_MEDIA_SCOPE)
        if authority_error is not None:
            return authority_error
        try:
            result = handler.list_media(
                self.token.owner,
                limit=limit,
                offset=effective_offset,
                filter=request.GET.get("filter") or None,
            )
        except Exception as exc:
            return _micropub_handler_error(
                "list_media",
                "source list query "
                f"limit={limit!r} offset={effective_offset!r} "
                f"filter={redact_text(request.GET.get('filter') or '')!r}",
                exc,
            )

        if result is None:
            return _not_implemented()

        return _paged_response(
            [self._media_item_body(item) for item in result.items[:limit]],
            limit=limit,
            offset=effective_offset,
            total=result.total,
        )

    def _handle_source_query(self, request: HttpRequest) -> HttpResponse:
        handler = get_micropub_handler()
        if "url" in request.GET:
            return self._handle_source_by_url_query(request, handler)
        return self._handle_source_list_query(request, handler)

    def _handle_delete(self, request: HttpRequest) -> HttpResponse:
        url = submitted_url(request)
        if not url or not micropub_urls.action_url_is_local(request, url):
            return _invalid_request()

        policy_response = _enforce_micropub_url_policy(url, "media", request)
        if policy_response is not None:
            return policy_response

        handler = get_micropub_handler()
        if not self._handler_overrides(handler, "delete_media"):
            return _not_implemented()
        authority_error = self.mutation_authority_error(request, "media")
        if authority_error is not None:
            return authority_error
        try:
            deleted = handler.delete_media(url, self.token.owner)
        except Exception as exc:
            return _micropub_handler_error("delete_media", f"url={redact_url(url)!r}", exc)

        if deleted is not True:
            logger.warning(f"delete_media did not delete url={redact_url(url)!r}")
            return _invalid_request()
        return HttpResponse(status=204)

    def get(self, request: HttpRequest, *args: object, **kwargs: object) -> HttpResponse:
        if not self._scope_authorized():
            return HttpResponse("authorization error", status=403)

        q = request.GET.get("q")
        if not q:
            return _invalid_request()
        if q != "source":
            return _not_implemented()
        return self._handle_source_query(request)

    def post(self, request: HttpRequest, *args: object, **kwargs: object) -> HttpResponse:
        if not self._scope_authorized():
            return HttpResponse("authorization error", status=403)

        if submitted_action(request) == "delete":
            return self._handle_delete(request)

        if request_content_type(request) != "multipart/form-data" or "file" not in request.FILES:
            return _invalid_request()

        uploads = cast("list[UploadedFile]", request.FILES.getlist("file"))
        if len(uploads) != 1:
            return _micropub_media_upload_error_response(MicropubMediaUploadError(413))
        upload = uploads[0]
        authority_error = self.mutation_authority_error(request, "media")
        if authority_error is not None:
            return authority_error
        try:
            location = store_upload(request, upload)
        except MicropubMediaUploadError as exc:
            return _micropub_media_upload_error_response(exc)

        response = HttpResponse(status=201)
        response["Location"] = location
        return response


def _websub_rejection(exc: Exception) -> str:
    """Return the loggable reason for a rejected WebSub callback: a fixed message or the exception class."""
    return str(exc) if isinstance(exc, WebSubRejection) else type(exc).__name__


class _EveryDatabaseAlias(set[str]):
    """``_non_atomic_requests`` marker that matches every database alias.

    Django checks ``alias in view._non_atomic_requests`` for each connection with
    ``ATOMIC_REQUESTS``. Stacking ``transaction.non_atomic_requests(using=...)``
    through ``method_decorator`` keeps only one alias, and an import-time alias
    list misses databases configured later, so the marker contains them all.
    """

    def __contains__(self, alias: object) -> bool:
        return True


def _non_atomic_requests_for_every_database(view: Any) -> Any:
    """Opt ``view`` out of ``ATOMIC_REQUESTS`` on every configured database."""
    view._non_atomic_requests = _EveryDatabaseAlias()
    return view


@method_decorator(_non_atomic_requests_for_every_database, name="dispatch")
class WebSubCallbackView(CSRFExemptMixin, RateLimitMixin, View):
    """WebSub subscriber callback for verification and content distribution."""

    rate_limit_key = "websub_callback"

    @method_decorator(csrf_exempt)
    @method_decorator(never_cache)
    def dispatch(self, request: HttpRequest, *args: object, **kwargs: object) -> HttpResponseBase:
        # Include admission refusals as well as verification/denial outcomes.
        return _no_store_no_referrer(super().dispatch(request, *args, **kwargs))

    def _get_subscription(self, token: str) -> WebSubSubscription | None:
        try:
            return WebSubSubscription.objects.get(callback_token=token)
        except WebSubSubscription.DoesNotExist:
            return None

    def get(self, request: HttpRequest, token: str, *args: object, **kwargs: object) -> HttpResponse:
        """Handle WebSub subscribe/unsubscribe verification or denial callbacks.

        Every rejection is a 404, the WebSub answer for "not confirmed", so an
        unknown token cannot be told apart from a known token with a
        malformed or mismatched request.
        """
        subscription = self._get_subscription(token)
        if subscription is None:
            return HttpResponse(status=404)

        mode = request.GET.get("hub.mode")
        topic = request.GET.get("hub.topic")
        if not mode or not topic:
            return HttpResponse(status=404)

        if mode == "denied":
            try:
                record_websub_denial(
                    subscription,
                    topic_url=topic,
                    reason=request.GET.get("hub.reason", ""),
                )
            except ValueError as exc:
                logger.warning(f"Rejected WebSub denial for subscription {subscription.pk}: {_websub_rejection(exc)}")
                return HttpResponse(status=404)
            return HttpResponse(status=204)

        challenge = request.GET.get("hub.challenge")
        if not challenge:
            return HttpResponse(status=404)

        try:
            confirm_websub_verification(
                subscription,
                mode=mode,
                topic_url=topic,
                challenge=challenge,
                lease_seconds=request.GET.get("hub.lease_seconds"),
            )
        except ValueError as exc:
            logger.warning(
                f"Rejected WebSub verification for subscription {subscription.pk}: {_websub_rejection(exc)}"
            )
            return HttpResponse(status=404)

        return HttpResponse(challenge, status=200, content_type="text/plain")

    def post(self, request: HttpRequest, token: str, *args: object, **kwargs: object) -> HttpResponse:
        """Acknowledge a content distribution POST and hand it to an optional host hook."""
        subscription = self._get_subscription(token)
        if subscription is None or subscription.state != WebSubSubscription.STATE_ACTIVE:
            return HttpResponse(status=404)

        content_type = request.headers.get("Content-Type", "")
        if delivery_content_length_too_large(request.headers.get("Content-Length")):
            record_websub_delivery(subscription, b"", content_type=content_type, status_code=413, error="too large")
            return HttpResponse(status=413)

        body = _read_request_body_with_invalid_content_length_fallback(request)
        if delivery_body_too_large(body):
            record_websub_delivery(subscription, body, content_type=content_type, status_code=413, error="too large")
            return HttpResponse(status=413)
        if not delivery_content_type_allowed(content_type):
            record_websub_delivery(
                subscription,
                body,
                content_type=content_type,
                status_code=415,
                error="unsupported content type",
            )
            return HttpResponse(status=415)

        body_digest = hashlib.sha256(body).hexdigest()
        try:
            signature_algorithm = admit_websub_delivery(subscription, body, request.headers, body_digest=body_digest)
        except WebSubDeliveryAdmissionError as exc:
            # Unavailable/deleted subscriptions share the opaque-token response.
            if exc.status_code == 404:
                return HttpResponse(status=404)
            cause = exc.__cause__
            rejection = cause if isinstance(cause, Exception) else exc
            logger.warning(
                f"Rejected WebSub delivery for subscription {subscription.pk}: {_websub_rejection(rejection)}"
            )
            record_websub_delivery(
                subscription,
                body,
                content_type=content_type,
                status_code=exc.status_code,
                error=str(exc),
                signature_algorithm=exc.signature_algorithm,
            )
            return HttpResponse(status=exc.status_code)

        failure = self._dispatch_delivery(
            subscription,
            body,
            request.headers,
            content_type=content_type,
            signature_algorithm=signature_algorithm,
            body_digest=body_digest,
        )
        if failure is not None:
            return failure

        record_websub_delivery(
            subscription,
            body,
            content_type=content_type,
            status_code=204,
            signature_algorithm=signature_algorithm,
        )
        return HttpResponse(status=204)

    def _dispatch_delivery(
        self,
        subscription: WebSubSubscription,
        body: bytes,
        headers: Mapping[str, str],
        *,
        content_type: str,
        signature_algorithm: str | None,
        body_digest: str,
    ) -> HttpResponse | None:
        """Run the configured enqueue or sync delivery hook for an accepted body.

        Returns an ``HttpResponse`` when the dispatch failed and the caller
        should return that response immediately. Returns ``None`` when the
        delivery should continue to the success path. ``INDIEWEB_WEBSUB_DELIVERY_ENQUEUE``
        wins when set: the inline ``INDIEWEB_WEBSUB_DELIVERY_HOOK`` is skipped
        because the queued worker is expected to run any host-side processing.

        The ``body_digest`` is forwarded to the configured hook or enqueue
        callable when its signature advertises a ``body_digest`` parameter,
        giving hosts a stable idempotency key for opt-in dedupe.
        """
        try:
            enqueued = enqueue_websub_delivery(subscription, body, headers, body_digest=body_digest)
        except WebSubDeliveryEnqueueError:
            record_websub_delivery(
                subscription,
                body,
                content_type=content_type,
                status_code=500,
                error="delivery enqueue failed",
                signature_algorithm=signature_algorithm,
            )
            return HttpResponse(status=500)

        if enqueued:
            return None

        try:
            process_websub_delivery(subscription, body, headers, body_digest=body_digest)
        except WebSubDeliveryHookError:
            record_websub_delivery(
                subscription,
                body,
                content_type=content_type,
                status_code=500,
                error="delivery hook failed",
                signature_algorithm=signature_algorithm,
            )
            return HttpResponse(status=500)

        return None


class WebmentionEndpoint(CSRFExemptMixin, CorsMixin, RateLimitMixin, View):
    """
    Webmention receiving endpoint.

    Implements the W3C Webmention protocol for receiving notifications
    when other sites mention content on this site.
    """

    rate_limit_key = "webmention"
    cors_allowed_methods = ("GET", "POST")

    @staticmethod
    def _bad_request(reason: str) -> HttpResponse:
        """Tell the sender why a request was refused, without repeating what it submitted."""
        return HttpResponse(reason, status=400, content_type="text/plain")

    def post(self, request: HttpRequest, *args: object, **kwargs: object) -> HttpResponse:  # noqa: C901
        """Handle incoming webmentions."""
        source = request.POST.get("source")
        target = request.POST.get("target")
        vouch = request.POST.get("vouch") or None

        # Basic validation
        if not source or not target:
            return self._bad_request("source and target are required")

        # Reject overlong URLs before model writes or queue enqueue so an
        # otherwise syntactically valid but oversized URL cannot raise
        # ``DataError`` at ``_store_webmention_submission()``.
        length_error = _first_length_error(
            (
                ("source", source, WEBMENTION_SOURCE_URL_MAX_LENGTH),
                ("target", target, WEBMENTION_TARGET_URL_MAX_LENGTH),
                ("vouch", vouch, WEBMENTION_VOUCH_URL_MAX_LENGTH),
            )
        )
        if length_error is not None:
            return length_error

        # Validate URLs
        validator = URLValidator(schemes=["http", "https"])
        try:
            validator(source)
            validator(target)
            if vouch is not None:
                validator(vouch)
        except ValidationError:
            return self._bad_request("source, target and vouch must be http or https URLs")

        # Reject URLs that carry userinfo before canonicalization. Two
        # submissions like ``https://alice@example.com/post`` and
        # ``https://bob@example.com/post`` would otherwise collapse onto a
        # single canonical row that drops the userinfo, conflating two
        # logically distinct submissions.
        for value in (source, target, vouch):
            if value is not None:
                try:
                    parsed = urlparse(value)
                except ValueError:
                    return self._bad_request("source, target and vouch must be http or https URLs")
                if parsed.username is not None or parsed.password is not None:
                    return self._bad_request("URLs must not contain a user name or password")

        # Check target is on our domain
        if not self.is_valid_target(target):
            # Usually the Site still has its default domain "example.com".
            logger.warning("Refused a webmention: its target is not on the domain of the current Site")
            return self._bad_request("target is not on this site")

        # The specification has a receiver refuse a source that is its own
        # target. Most pages link to themselves, so the link check alone would
        # let anyone turn a page into a mention of itself.
        if canonicalize_webmention_storage_url(source.partition("#")[0]) in webmention_target_spellings(target):
            return self._bad_request("source and target are the same page")

        try:
            enqueue_webmention = _get_webmention_enqueue()
        except _WebmentionEnqueueError:
            return HttpResponse(status=500)

        cooldown_response = self._webmention_cooldown_short_circuit(request, source, target)
        if cooldown_response is not None:
            return cooldown_response

        if enqueue_webmention is not None:
            webmention = _store_webmention_submission(source, target, vouch)
            try:
                enqueue_webmention(webmention.pk)
            except Exception:
                logger.error(f"Failed to enqueue webmention {webmention.pk}", exc_info=exc_info_without_messages())
                return HttpResponse(status=500)

            response = HttpResponse(status=202)  # Accepted for queued processing
            response["Location"] = request.build_absolute_uri(
                reverse("indieweb:webmention-status", args=[webmention.status_token])
            )
            return response

        # Process synchronously
        processor = WebmentionProcessor()
        try:
            webmention = processor.process_webmention(source, target, vouch_url=vouch)
            response = HttpResponse(status=201)  # Created
            response["Location"] = request.build_absolute_uri(
                reverse("indieweb:webmention-status", args=[webmention.status_token])
            )
            return response
        except WebmentionParseCapacityError:
            response = HttpResponse("parse capacity; retry later", status=503, content_type="text/plain")
            response["Retry-After"] = "1"
            return response
        except Exception as e:
            logger.error(f"Failed to process webmention: {type(e).__name__}")
            return HttpResponse(status=400)

    def _webmention_cooldown_short_circuit(
        self, request: HttpRequest, source: str, target: str
    ) -> HttpResponse | None:
        """Return a cached status response when the canonical pair is within cooldown."""
        existing = _webmention_pair_cooldown_row(source, target)
        if existing is None:
            return None
        response = HttpResponse(status=200)
        response["Location"] = request.build_absolute_uri(
            reverse("indieweb:webmention-status", args=[existing.status_token])
        )
        return response

    def is_valid_target(self, target_url: str) -> bool:
        """Check if target URL is on our domain.

        Comparison is performed against a normalized authority: scheme and
        host are lowercased, the host is IDNA-encoded so unicode and
        punycode forms compare equal, and explicit default ports are
        dropped (``:80`` for http, ``:443`` for https). Without these
        normalizations a hostile sender could spoof targets like
        ``https://EXAMPLE.com:443/p`` against a configured site domain of
        ``example.com``.
        """
        try:
            current_site = Site.objects.get_current()
        except Exception:
            return False
        submitted = self._normalize_target_authority(target_url)
        if submitted is None:
            return False
        expected = self._normalize_configured_authority(current_site.domain)
        if expected is None:
            return False
        return submitted == expected

    @staticmethod
    def _normalize_target_authority(target_url: str) -> str | None:
        """Return the normalized ``host[:port]`` of an HTTP(S) URL, or ``None``."""
        try:
            parsed = urlparse(target_url)
        except ValueError:
            return None
        scheme = (parsed.scheme or "").lower()
        if scheme not in ("http", "https"):
            return None
        try:
            hostname = parsed.hostname
            port = parsed.port
        except ValueError:
            return None
        if not hostname:
            return None
        try:
            host = hostname.encode("idna").decode("ascii").lower()
        except (UnicodeError, UnicodeDecodeError):
            return None
        default_port = 443 if scheme == "https" else 80
        if port is None or port == default_port:
            return host
        return f"{host}:{port}"

    @staticmethod
    def _normalize_configured_authority(domain: str) -> str | None:
        """Normalize the configured ``Site.domain`` for comparison.

        ``Site.domain`` is a host[:port] without a scheme. Strip any
        explicit standard HTTP/HTTPS port (``:80`` / ``:443``) so the
        configured authority normalizes the same way as a target URL —
        otherwise ``Site.domain="example.com:443"`` would only match
        targets that include ``:443`` explicitly, and a target without
        the explicit port (which the target normalization strips) would
        be rejected.
        """
        if not domain:
            return None
        host_part, sep, port_part = domain.partition(":")
        try:
            host = host_part.encode("idna").decode("ascii").lower()
        except (UnicodeError, UnicodeDecodeError):
            return None
        if not sep or port_part in ("80", "443"):
            return host
        return f"{host}:{port_part}"

    def get(self, request: HttpRequest, *args: object, **kwargs: object) -> HttpResponse:
        """Return endpoint discovery info."""
        # Add Link header for discovery
        response = HttpResponse(
            "Webmention endpoint",
            content_type="text/plain",
        )
        endpoint_url = request.build_absolute_uri(request.path)
        response["Link"] = f'<{endpoint_url}>; rel="webmention"'
        return response


class WebmentionStatusView(CorsMixin, RateLimitMixin, View):
    """
    Webmention status endpoint.

    Returns the status of a specific webmention by opaque status token.
    """

    rate_limit_key = "webmention_status"
    cors_allowed_methods = ("GET",)

    def get(self, request: HttpRequest, status_token: str, *args: object, **kwargs: object) -> HttpResponse:
        """Return status of a webmention."""
        webmention = get_object_or_404(Webmention, status_token=status_token)

        public_mode = bool(getattr(settings, "INDIEWEB_WEBMENTION_STATUS_PUBLIC", False))

        if public_mode:
            # Minimal public-safe response: omit source/target URLs and any
            # diagnostic fields that could leak private post or vouch metadata
            # to a holder of the opaque status token.
            status_data: dict[str, str] = {"status": webmention.status}
            if webmention.verified_at:
                status_data["verified_at"] = webmention.verified_at.isoformat()
        else:
            # Default token-holder diagnostic response with full URL pair.
            status_data = {
                "source": webmention.source_url,
                "target": webmention.target_url,
                "status": webmention.status,
            }
            if webmention.verified_at:
                status_data["verified_at"] = webmention.verified_at.isoformat()

        response = HttpResponse(
            json.dumps(status_data),
            content_type="application/json",
        )
        # Status responses are token-bearing diagnostics. Prevent shared
        # caches between the public surface and a holder of a leaked
        # status token from echoing the response.
        response["Cache-Control"] = "no-store"
        response["Vary"] = "Cookie"
        return response
