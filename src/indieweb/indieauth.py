"""IndieAuth rules: which clients, redirects, scopes, PKCE values and codes are acceptable.

Nothing here builds an HTTP response. The endpoints in ``indieweb.views`` ask
these functions for a decision and own the wire format of the answer.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import logging
import re
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qsl, unquote, urlencode, urlparse, urlsplit, urlunsplit

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured, ObjectDoesNotExist, ValidationError
from django.core.validators import URLValidator
from django.db import IntegrityError, router, transaction
from django.utils import timezone
from django.utils.module_loading import import_string

from .auth_settings import auth_lifetimes
from .log_redaction import redact_state, redact_url
from .models import Auth, Token

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractBaseUser

# Hosts filter on the logger name these messages have always had.
logger = logging.getLogger("indieweb.views")


ALLOWED_REDIRECT_URI_SCHEMES = ("http", "https")
ALLOWED_PKCE_METHODS = ("plain", "S256")

PKCE_UNRESERVED_RE = re.compile(r"^[A-Za-z0-9._~\-]+$")
PKCE_CHALLENGE_MIN = 43
PKCE_CHALLENGE_MAX = 128
PKCE_VERIFIER_MIN = 43
PKCE_VERIFIER_MAX = 128


def is_valid_client_url(value: str | None) -> bool:
    """Return whether ``value`` is acceptable as a ``client_id`` or ``redirect_uri``.

    It must be a syntactically valid URL with an allowed scheme, no fragment
    delimiter and no userinfo component. Userinfo would break case-insensitive
    host comparison at the token endpoint. Stored values are not checked again
    on use; this guards the points where a request value enters.
    """
    if not value or "#" in value:
        return False
    try:
        URLValidator(schemes=list(ALLOWED_REDIRECT_URI_SCHEMES))(value)
    except ValidationError:
        return False
    parsed = urlparse(value)
    return (
        parsed.scheme.lower() in ALLOWED_REDIRECT_URI_SCHEMES and parsed.username is None and parsed.password is None
    )


def _comparison_host(hostname: str) -> str | None:
    """Return ``hostname`` lowercased and IDNA-encoded, or ``None`` when it has no such form."""
    try:
        ipaddress.ip_address(hostname)
        return hostname.lower()
    except ValueError:
        try:
            return hostname.encode("idna").decode("ascii").lower()
        except UnicodeError:
            return None


def _bracketed_host(host: str) -> str:
    return f"[{host}]" if ":" in host and not host.startswith("[") else host


def _normalize_client_id_for_policy(value: str) -> str:
    """Return the comparison form passed to client_id policy hooks.

    This lowercases scheme and host, IDNA-encodes domain hosts, and keeps path,
    params, query, fragment, and non-default ports unchanged. It is used for
    policy comparison only; stored request values remain the submitted strings.
    """
    try:
        parsed = urlparse(value)
    except ValueError:
        return value
    if parsed.username is not None or parsed.password is not None:
        return value

    scheme = parsed.scheme.lower()
    host = _comparison_host(parsed.hostname or "")
    if host is None:
        return value

    try:
        port = parsed.port
    except ValueError:
        return value
    netloc = _bracketed_host(host)
    if port is not None:
        netloc = f"{netloc}:{port}"
    return parsed._replace(scheme=scheme, netloc=netloc).geturl()


def _configured_allowed_client_ids() -> frozenset[str] | None:
    """Return normalized ``INDIEWEB_ALLOWED_CLIENT_IDS`` values, or ``None`` when unset."""
    configured = getattr(settings, "INDIEWEB_ALLOWED_CLIENT_IDS", None)
    if not configured:
        return None
    values = (configured,) if isinstance(configured, str) else configured
    try:
        parsed_values = tuple(values)
    except TypeError:
        logger.error("Rejecting clients because INDIEWEB_ALLOWED_CLIENT_IDS is not a string or iterable of strings")
        return frozenset()

    normalized: set[str] = set()
    for client_id in parsed_values:
        if not isinstance(client_id, str) or not is_valid_client_url(client_id):
            logger.error("Rejecting clients because INDIEWEB_ALLOWED_CLIENT_IDS contains an invalid client_id URL")
            return frozenset()
        normalized.add(_normalize_client_id_for_policy(client_id))
    return frozenset(normalized)


def normalize_scope(value: str | None) -> str | None:
    """Normalize a scope string for display, storage, and token issuance.

    ``None``, empty, and whitespace-only values collapse to ``None``. Other
    values are split on whitespace, de-duplicated while preserving first-seen
    token order, and joined with single spaces. Unknown scope tokens are
    intentionally preserved because IndieAuth/Micropub scopes are
    extension-defined.
    """
    if value is None:
        return None
    scopes = list(dict.fromkeys(value.split()))
    if not scopes:
        return None
    return " ".join(scopes)


def client_id_allowed(client_id: str) -> bool:
    """Return whether ``client_id`` passes optional operator client policy.

    When ``INDIEWEB_ALLOWED_CLIENT_IDS`` and ``INDIEWEB_CLIENT_ID_VALIDATOR``
    are unset, every ``client_id`` is permitted (preserving backwards
    compatibility for deployments that have not opted in to client
    allowlisting). Misconfigured allowlists, validator import failures, and
    callable exceptions fail closed so a misconfiguration cannot silently
    weaken access control.
    """
    normalized_client_id = _normalize_client_id_for_policy(client_id)
    allowed_client_ids = _configured_allowed_client_ids()
    if allowed_client_ids is not None and normalized_client_id not in allowed_client_ids:
        return False

    validator_path = getattr(settings, "INDIEWEB_CLIENT_ID_VALIDATOR", None)
    if not validator_path:
        return True
    try:
        validator = import_string(validator_path)
    except Exception as exc:
        logger.error(
            f"Failed to load INDIEWEB_CLIENT_ID_VALIDATOR {redact_state(str(validator_path))} ({type(exc).__name__})"
        )
        return False
    try:
        return bool(validator(normalized_client_id))
    except Exception as exc:
        logger.error(
            f"INDIEWEB_CLIENT_ID_VALIDATOR raised for client_id={log_client_id(normalized_client_id)!r}: "
            f"({type(exc).__name__})"
        )
        return False


def introspection_authorizer_allows(caller_token: Token, target_token: Token) -> bool:
    """Return whether ``caller_token`` may introspect ``target_token``.

    The default rule (RFC 7662 §2.1, narrow reading) restricts a caller to
    introspecting tokens issued to its own ``client_id`` after policy
    normalization, which prevents one client's leaked token from being used as a
    validity oracle against another client's tokens for the same Django user.

    Hosts that need a broader policy (for example, a single first-party
    resource-server credential that introspects tokens for any client) can set
    ``INDIEWEB_TOKEN_INTROSPECTION_AUTHORIZER`` to a dotted path resolving to a
    callable ``(caller_token, target_token) -> bool``. Import failures, callable
    exceptions, and non-bool return values fail closed.
    """
    authorizer_path = getattr(settings, "INDIEWEB_TOKEN_INTROSPECTION_AUTHORIZER", None)
    if authorizer_path:
        try:
            authorizer = import_string(authorizer_path)
        except Exception as exc:
            logger.error(
                f"Failed to load INDIEWEB_TOKEN_INTROSPECTION_AUTHORIZER {redact_state(str(authorizer_path))!r} "
                f"({type(exc).__name__})"
            )
            return False
        if not callable(authorizer):
            logger.error(
                f"INDIEWEB_TOKEN_INTROSPECTION_AUTHORIZER {redact_state(str(authorizer_path))!r} is not callable"
            )
            return False
        try:
            result = authorizer(caller_token, target_token)
        except Exception as exc:
            logger.error(f"INDIEWEB_TOKEN_INTROSPECTION_AUTHORIZER raised ({type(exc).__name__})")
            return False
        # Strict identity check: the docs and security guarantee promise that
        # only an explicit ``True`` permits introspection. Truthy non-bool
        # values (``"allow"``, ``1``, non-empty containers) fail closed so a
        # hook returning a placeholder string or sentinel cannot accidentally
        # broaden access.
        if result is not True:
            logger.error(
                f"INDIEWEB_TOKEN_INTROSPECTION_AUTHORIZER returned non-True value of type {type(result).__name__}"
            )
            return False
        return True

    caller_client = _normalize_client_id_for_policy(caller_token.client_id)
    target_client = _normalize_client_id_for_policy(target_token.client_id)
    return caller_client == target_client


def normalize_redirect_uri(value: str) -> str:
    """Return ``value`` normalized for redirect_uri comparison.

    The comparison form lowercases scheme/host, IDNA-encodes host names,
    collapses default ports, lowercases percent-encoded triplets, and treats an
    empty root path as equivalent to ``/``. Other path and query semantics are
    preserved. Used for comparison only; the original value is what is sent to
    the client.
    """

    def normalize_percent_triplets(component: str) -> str:
        return re.sub(r"%[0-9A-Fa-f]{2}", lambda match: match.group(0).lower(), component)

    try:
        parsed = urlparse(value)
    except ValueError:
        return normalize_percent_triplets(value).lower()

    scheme = parsed.scheme.lower()
    hostname = parsed.hostname or ""
    host = _comparison_host(hostname) or hostname.lower()

    try:
        port = parsed.port
    except ValueError:
        port = None
    netloc = _bracketed_host(host)
    if port is not None and not ((scheme == "http" and port == 80) or (scheme == "https" and port == 443)):
        netloc = f"{netloc}:{port}"

    path = normalize_percent_triplets(parsed.path)
    if path == "":
        path = "/"
    query = normalize_percent_triplets(parsed.query)
    params = normalize_percent_triplets(parsed.params)
    return parsed._replace(scheme=scheme, netloc=netloc, path=path, params=params, query=query).geturl()


def _origin_tuple(url: str) -> tuple[str, str, int] | None:
    """Return ``(scheme, host, port)`` for redirect-binding comparison or ``None`` for malformed input.

    Hosts are IDNA-encoded and lowercased; default ports are filled in (80/443)
    so an explicit ``https://example/`` and ``https://example:443/`` compare
    equal. Only ``http`` and ``https`` schemes participate in origin matching.
    """
    try:
        parsed = urlparse(url)
    except (UnicodeError, ValueError):
        return None
    scheme = parsed.scheme.lower()
    host_raw = parsed.hostname or ""
    if not scheme or not host_raw or scheme not in ("http", "https"):
        return None
    try:
        host = host_raw.encode("idna").decode("ascii").lower()
    except UnicodeError:
        return None
    try:
        port = parsed.port
    except ValueError:
        return None
    if port is None:
        port = 443 if scheme == "https" else 80
    return scheme, host, port


def _redirect_uri_origin_match(client_id: str, redirect_uri: str) -> bool:
    """Return whether ``redirect_uri`` shares the ``client_id`` origin (scheme/host/port)."""
    a = _origin_tuple(client_id)
    b = _origin_tuple(redirect_uri)
    return a is not None and a == b


_DECODE_ITERATION_LIMIT = 8


def _path_has_dot_segments(raw_path: str) -> bool:
    """Return whether ``raw_path`` carries any ``.``/``..`` segments.

    Both literal and percent-encoded forms are checked so a candidate cannot
    smuggle traversal through ``%2e%2e``. Multiple layers of encoding (for
    example ``%252e%252e``, which decodes once to ``%2e%2e`` and again to
    ``..``) are handled by iteratively decoding until the result is stable
    or a small bound is exceeded. The bound prevents a pathological
    deeply-encoded input from costing unbounded CPU. If the bound is hit
    before stability, the function fails closed (returns ``True``) so a
    9th-layer-encoded ``..`` cannot bypass the rejection.
    """
    candidate = raw_path
    for _ in range(_DECODE_ITERATION_LIMIT):
        decoded = unquote(candidate)
        if decoded == candidate:
            break
        candidate = decoded
    else:
        # Iteration limit hit while decoding was still progressing — treat
        # as a traversal candidate rather than gambling on the partially
        # decoded result.
        return True
    for segment in candidate.split("/"):
        # ``..;x`` is ``..`` to servers that strip path parameters before
        # resolving dot segments, so only the part before ``;`` counts.
        if segment.split(";", 1)[0] in (".", ".."):
            return True
    return False


def _redirect_uri_allowlist_match(allowlist_entry: str, candidate: str) -> bool:
    """Return whether ``candidate`` matches an ``INDIEWEB_REDIRECT_URI_ALLOWLIST`` entry.

    Trailing-slash entries are prefix entries: the candidate must share the
    entry's origin and its path must start with the entry's path. Entries
    without a trailing slash are exact entries: origin, path, and query must
    match. Fragments on either side are rejected. Candidates whose path
    carries any literal or percent-encoded ``.``/``..`` segments, including
    ``..;`` with path parameters, are rejected so a prefix entry cannot be
    escaped via traversal.

    Paths are compared complete, including ``;`` path parameters
    (``urlsplit``, not ``urlparse``, which moves the last segment's parameters
    out of ``path``): ``/callback;other`` is a different resource from an
    exact ``/callback`` entry.
    """
    entry_parts = urlsplit(allowlist_entry)
    cand_parts = urlsplit(candidate)
    if cand_parts.fragment or entry_parts.fragment:
        return False
    entry_origin = _origin_tuple(allowlist_entry)
    cand_origin = _origin_tuple(candidate)
    if entry_origin is None or cand_origin is None or entry_origin != cand_origin:
        return False
    if _path_has_dot_segments(cand_parts.path) or _path_has_dot_segments(entry_parts.path):
        return False
    if allowlist_entry.endswith("/"):
        return cand_parts.path.startswith(entry_parts.path)
    return cand_parts.path == entry_parts.path and (cand_parts.query or "") == (entry_parts.query or "")


def redirect_uri_allowed(client_id: str, redirect_uri: str) -> bool:
    """Return whether ``redirect_uri`` is allowed for ``client_id`` under the layered policy.

    Layered, in order:

    1. ``INDIEWEB_REDIRECT_URI_VALIDATOR`` (if set) short-circuits both other
       layers. Import errors, callable exceptions, non-callable values, and
       non-bool returns fail closed.
    2. ``INDIEWEB_REDIRECT_URI_ALLOWLIST`` (if the ``client_id`` appears as a
       key) replaces the default same-origin rule for that client.
    3. Otherwise the built-in same-origin rule applies: the ``redirect_uri``
       origin (scheme, host, port after IDNA + default-port collapsing) must
       equal the ``client_id`` origin.
    """
    validator_path = getattr(settings, "INDIEWEB_REDIRECT_URI_VALIDATOR", None)
    if validator_path:
        try:
            validator = import_string(validator_path)
        except Exception as exc:
            logger.error(
                f"Failed to load INDIEWEB_REDIRECT_URI_VALIDATOR {redact_state(str(validator_path))} "
                f"({type(exc).__name__})"
            )
            return False
        if not callable(validator):
            logger.error(f"INDIEWEB_REDIRECT_URI_VALIDATOR {redact_state(str(validator_path))} is not callable")
            return False
        try:
            result = validator(client_id, redirect_uri)
        except Exception as exc:
            logger.error(f"INDIEWEB_REDIRECT_URI_VALIDATOR raised ({type(exc).__name__})")
            return False
        if not isinstance(result, bool):
            return False
        return result
    allowlist = getattr(settings, "INDIEWEB_REDIRECT_URI_ALLOWLIST", None)
    if isinstance(allowlist, dict) and client_id in allowlist:
        entries = allowlist[client_id]
        if not isinstance(entries, list | tuple):
            return False
        return any(isinstance(entry, str) and _redirect_uri_allowlist_match(entry, redirect_uri) for entry in entries)
    return _redirect_uri_origin_match(client_id, redirect_uri)


def _validate_pkce_request(challenge: str | None, method: str | None) -> tuple[str, str] | None:
    """Validate PKCE inputs from an authorization request.

    Returns the normalized ``(challenge, method)`` pair on success, or ``None``
    if the inputs are malformed. ``method`` defaults to ``"plain"`` per
    RFC 7636 §4.3 when the caller sent a challenge without a method. A caller
    that sent neither parameter never reaches this function.
    """
    if not challenge:
        return None
    if not (PKCE_CHALLENGE_MIN <= len(challenge) <= PKCE_CHALLENGE_MAX):
        return None
    if not PKCE_UNRESERVED_RE.fullmatch(challenge):
        return None
    effective_method = method if method else "plain"
    if effective_method not in ALLOWED_PKCE_METHODS:
        return None
    return challenge, effective_method


def pkce_methods_supported() -> tuple[str, ...]:
    """Return the PKCE methods accepted under the current deployment policy."""
    if bool(getattr(settings, "INDIEWEB_REQUIRE_PKCE_S256", False)):
        return ("S256",)
    return ALLOWED_PKCE_METHODS


def validate_authorization_pkce(challenge: str | None, method: str | None) -> tuple[bool, str | None, str | None]:
    """Validate authorization-request PKCE under opt-in deployment policy."""
    require_s256 = bool(getattr(settings, "INDIEWEB_REQUIRE_PKCE_S256", False))
    require_pkce = require_s256 or bool(getattr(settings, "INDIEWEB_REQUIRE_PKCE", False))
    if challenge is None and method is None:
        return (not require_pkce, None, None)
    pkce = _validate_pkce_request(challenge, method)
    if pkce is None:
        return (False, None, None)
    normalized_challenge, normalized_method = pkce
    if require_s256 and normalized_method != "S256":
        return (False, None, None)
    return (True, normalized_challenge, normalized_method)


def _verify_pkce(stored_challenge: str, stored_method: str, submitted_verifier: str) -> bool:
    """Verify a submitted ``code_verifier`` against a stored challenge.

    Returns ``True`` only when the verifier is well-formed (RFC 7636 length and
    character set) and produces the stored challenge under ``stored_method``.
    """
    if not submitted_verifier:
        return False
    if not (PKCE_VERIFIER_MIN <= len(submitted_verifier) <= PKCE_VERIFIER_MAX):
        return False
    if not PKCE_UNRESERVED_RE.fullmatch(submitted_verifier):
        return False
    if stored_method == "plain":
        return hmac.compare_digest(stored_challenge, submitted_verifier)
    if stored_method == "S256":
        digest = hashlib.sha256(submitted_verifier.encode("ascii")).digest()
        computed = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
        return hmac.compare_digest(stored_challenge, computed)
    return False


def expected_me_for_user(user: AbstractBaseUser) -> str | None:
    """Return the logged-in user's configured IndieWeb profile URL, if available."""
    try:
        profile = user.indieweb_profile  # type: ignore[attr-defined]
    except ObjectDoesNotExist:
        return None
    profile_url = getattr(profile, "url", "")
    return profile_url or None


def me_matches_expected(submitted_me: str, expected_me: str) -> bool:
    """Return whether submitted ``me`` matches the configured profile URL."""
    return normalize_redirect_uri(submitted_me) == normalize_redirect_uri(expected_me)


# Every key the authorization endpoint emits in an approval or denial
# redirect, plus the OAuth error-response companions. Pre-existing instances
# in a client's ``redirect_uri`` are dropped so each one the client reads
# carries the server's authoritative value for this outcome only.
AUTHORIZATION_RESPONSE_RESERVED_KEYS = frozenset(
    {"code", "state", "me", "iss", "error", "error_description", "error_uri"}
)


def append_redirect_params(redirect_uri: str, params: dict[str, str]) -> str:
    """Add ``params`` to ``redirect_uri`` while preserving the client's other query pairs.

    Naive string concatenation with ``?`` corrupts URLs that already have a
    query (the new pairs collapse into the last existing value). This parses,
    merges, and re-encodes properly. Existing pairs whose decoded key is an
    authorization response key are removed first, so a callback never sees a
    stale ``code``/``state``/``error`` beside (or instead of) the real one.
    Unrelated pairs keep their order, blank values and duplicates.

    ``urlsplit``/``urlunsplit`` keep the path byte-for-byte, including an
    empty trailing ``;`` that ``urlparse``/``urlunparse`` would drop, so the
    code goes to exactly the path the redirect policy validated.
    """
    parsed = urlsplit(redirect_uri)
    kept = [
        (key, value)
        for key, value in parse_qsl(parsed.query, keep_blank_values=True)
        if key not in AUTHORIZATION_RESPONSE_RESERVED_KEYS
    ]
    merged = kept + list(params.items())
    return urlunsplit(parsed._replace(query=urlencode(merged)))


def log_client_id(client_id: str | None) -> str:
    """Return ``client_id`` for a log line, digested in redact mode."""
    return redact_url(client_id) if client_id else str(client_id)


def auth_code_is_expired(auth: Auth) -> bool:
    """Return whether the code exceeds the configured timeout (default 60s).

    Token exchange and legacy verification share the validated lifetime,
    including the historical ``INDIWEB_AUTH_CODE_TIMEOUT`` alias.
    """
    timeout, _ = auth_lifetimes()
    return (timezone.now() - auth.created).total_seconds() > timeout


def auth_code_redirect_uri_error(auth: Auth, redirect_uri: str | None) -> str | None:
    """Return a failure reason when ``redirect_uri`` does not match the code's stored binding.

    Shared by the token exchange and the authorization-endpoint code
    redemption so both paths enforce the same binding. Returns ``None`` when
    the submitted value is acceptable.
    """
    if auth.redirect_uri and not redirect_uri:
        return "Missing redirect_uri"
    if redirect_uri and auth.redirect_uri:
        stored = normalize_redirect_uri(auth.redirect_uri)
        submitted = normalize_redirect_uri(redirect_uri)
        if stored != submitted:
            return "Redirect URI mismatch"
    elif redirect_uri:
        # A code without a stored binding cannot match any submitted value.
        return "Redirect URI mismatch"
    return None


def auth_code_pkce_error(auth: Auth, code_verifier: str | None) -> str | None:
    """Return a failure reason when ``code_verifier`` does not satisfy the code's PKCE binding.

    Shared by the token exchange and the authorization-endpoint code
    redemption. A code issued with a challenge requires a matching verifier;
    a verifier submitted for a code issued without a challenge is rejected.
    """
    if auth.code_challenge:
        if not code_verifier or not _verify_pkce(
            auth.code_challenge, auth.code_challenge_method or "plain", code_verifier
        ):
            return "PKCE verification failed"
    elif code_verifier:
        return "PKCE verifier submitted without stored challenge"
    return None


def auth_grant_database() -> str:
    """Resolve a single write authority; cross-database grants cannot be atomic."""
    using = router.db_for_write(Auth)
    if router.db_for_write(Token) != using:
        raise ImproperlyConfigured("IndieAuth Auth and Token writes must use the same database")
    return using


def replace_auth_code(**fields: Any) -> Auth:
    """Replace any pending code for the same grant identity with a fresh one.

    ``Auth`` is unique on ``(me, client_id, scope, owner)``. The delete and
    create run in one transaction, with the ``DELETE`` as its first
    statement so SQLite waits for the write lock instead of failing a
    read-to-write lock upgrade. Two concurrent approvals can both delete
    nothing and race the insert. The loser gets ``IntegrityError`` once the
    winner commits, and one retry replaces the winner's code (last approval
    wins) instead of a 500.

    A grant without scope is stored with ``scope=""``, never ``NULL``, so
    the unique constraint also covers concurrent no-scope approvals on
    every database. No lock is taken on the owner row: a consent holding
    it while a token exchange for the same owner inserts a ``Token`` (whose
    foreign-key check needs that row) can deadlock.
    """
    using = auth_grant_database()
    # Compare the user model's write alias, not ``owner._state.db``: the
    # consenting ``request.user`` is loaded with a normal (possibly replica)
    # read, while the grant row must reference the owner's write database.
    # ``_meta.model`` (not ``type()``) sees through the middleware's
    # ``SimpleLazyObject``; no instance hint, whose fallback is the read alias.
    if router.db_for_write(fields["owner"]._meta.model) != using:
        raise ImproperlyConfigured("IndieAuth owner and grants must use the same database")
    fields["scope"] = fields["scope"] or ""
    identity = {key: fields[key] for key in ("owner", "client_id", "scope", "me")}
    for attempt in range(2):
        try:
            with transaction.atomic(using=using):
                Auth.objects.using(using).filter(**identity).delete()
                return Auth.objects.using(using).create(**fields)
        except IntegrityError:
            if attempt:
                raise
            logger.info("auth code upsert raced a concurrent approval; retrying")
    raise AssertionError("unreachable")  # pragma: no cover


def consume_auth_code(auth: Auth) -> bool:
    """Consume ``auth`` and admit only a still-valid code with an active owner.

    The delete count is the single-use gate on every backend: a concurrent
    ``DELETE`` of the same row blocks on the row lock (PostgreSQL/MySQL) or the
    database write lock (SQLite) and then deletes nothing, so only one caller
    observes ``deleted > 0``. The ``DELETE`` is deliberately the first
    statement of the transaction. A preceding ``SELECT`` would open a SQLite
    read transaction whose later lock upgrade fails with "database is locked"
    under contention instead of waiting. Callers that issue state from the
    consumed code keep that work inside their own enclosing
    ``transaction.atomic()`` block.
    """
    with transaction.atomic(using=auth._state.db):
        deleted, _ = Auth.objects.using(auth._state.db).filter(pk=auth.pk).delete()
        # DELETE may have waited for a row/writer lock. Only the clock after
        # that serialization point can authorize redemption; expired rows
        # remain consumed, without issuing or rotating any credential.
        if not deleted or auth_code_is_expired(auth):
            return False
        # Admission observes the current account on the authoritative database,
        # never a consent-time/cached relation. Do not lock the owner: consent
        # and Token foreign-key checks must retain their established lock order.
        owner = get_user_model()._default_manager.using(auth._state.db).filter(pk=auth.owner_id).first()
        if owner is None or not owner.is_active:
            return False
        auth.owner = owner
        return True
