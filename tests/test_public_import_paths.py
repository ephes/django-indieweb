"""Public names stay importable from the module they were first published in.

The large modules hand work to smaller ones. Host projects import from the
original paths, so a name may move, but its old path has to keep working.
"""

from importlib import import_module

import pytest

PUBLIC_NAMES = {
    "indieweb.views": """
        ALLOWED_PKCE_METHODS ALLOWED_REDIRECT_URI_SCHEMES AUTHORIZATION_RESPONSE_RESERVED_KEYS
        AUTH_CLIENT_ID_MAX_LENGTH AUTH_ME_MAX_LENGTH AUTH_REDIRECT_URI_MAX_LENGTH AUTH_SCOPE_MAX_LENGTH
        AUTH_STATE_MAX_LENGTH AuthView CSRFExemptMixin DEFAULT_INDIEAUTH_MAX_BODY_BYTES
        DEFAULT_MICROPUB_MEDIA_ALLOWED_TYPES DEFAULT_MICROPUB_MEDIA_MAX_UPLOAD_BYTES
        DEFAULT_MICROPUB_MEDIA_MAX_UPLOAD_COUNT DEFAULT_MICROPUB_MEDIA_MAX_UPLOAD_TOTAL_BYTES
        INDIEAUTH_METADATA_SCOPES_SUPPORTED INDIEAUTH_SERVICE_DOCUMENTATION_URL
        INDIEAUTH_WELL_KNOWN_METADATA_PATH IndieAuthBodyLimitMixin IndieAuthMetadataView
        MICROPUB_DEFAULT_SERVER_MANAGED_PROPERTIES MICROPUB_FORM_CREATE_LIST_PROPERTIES
        MICROPUB_FORM_CREATE_PROPERTIES MICROPUB_HTTP_URL_VALIDATOR MICROPUB_MEDIA_CONTAINER_SNIFFED_TYPES
        MICROPUB_MEDIA_SCOPE MICROPUB_MEDIA_STORAGE_PREFIX MICROPUB_MEDIA_TYPE_ALIASES
        MICROPUB_MEDIA_TYPE_EXTENSIONS MICROPUB_MEDIA_TYPE_PREFERRED_SUFFIX MICROPUB_PUBLICATION_PROPERTIES
        MICROPUB_QUERY_MAX_OFFSET MICROPUB_URL_CREATE_PROPERTIES MicropubMediaView MicropubView
        PKCE_CHALLENGE_MAX PKCE_CHALLENGE_MIN PKCE_UNRESERVED_RE PKCE_VERIFIER_MAX PKCE_VERIFIER_MIN
        SUPPORTED_MICROPUB_QUERIES TokenAuthMixin TokenIntrospectionView TokenManagementView TokenRevokeView
        TokenView UserLoginRequiredMixin WEBMENTION_SOURCE_URL_MAX_LENGTH WEBMENTION_TARGET_URL_MAX_LENGTH
        WEBMENTION_VOUCH_URL_MAX_LENGTH WebSubCallbackView WebmentionEndpoint WebmentionStatusView
        indieauth_body_limit_response indieauth_max_body_bytes
    """,
    "indieweb.processors": """
        AUTHOR_NAME_MAX_LENGTH AUTHOR_URL_MAX_LENGTH DEFAULT_WEBMENTION_FETCH_MAX_BYTES
        DEFAULT_WEBMENTION_FETCH_TOTAL_TIMEOUT_SECONDS DEFAULT_WEBMENTION_MAX_STORED_BYTES
        DEFAULT_WEBMENTION_NESTED_RESPONSE_MAX_CANDIDATES DEFAULT_WEBMENTION_NESTED_RESPONSE_MAX_DEPTH
        DEFAULT_WEBMENTION_SEARCH_MAX_ITEMS ISO8601_OFFSET_WITHOUT_COLON_RE LEADING_TEXT_URL_PUNCTUATION
        MAX_NESTED_RESPONSE_IDENTITY_LENGTH PUBLISHED_INSTANT_MAX PUBLISHED_INSTANT_MIN
        TRAILING_TEXT_URL_PUNCTUATION WRAPPING_TEXT_URL_PUNCTUATION WebmentionCanonicalizationError
        WebmentionProcessor canonicalize_webmention_storage_url process_queued_webmention webmention_received
        webmention_target_spellings
    """,
    "indieweb.senders": """
        DEFAULT_SALMENTION_HISTORY_SCAN_LIMIT DEFAULT_SALMENTION_MAX_CONSECUTIVE_FAILURES
        DEFAULT_SALMENTION_RESEND_COOLDOWN_SECONDS DEFAULT_SALMENTION_SUCCESS_CUTOFF_SECONDS
        DEFAULT_WEBMENTION_MAX_TARGETS_PER_HOST DEFAULT_WEBMENTION_MAX_TARGETS_PER_SOURCE
        DEFAULT_WEBMENTION_SENDER_FETCH_MAX_BYTES DEFAULT_WEBMENTION_SENDER_HEAD_MAX_BYTES
        DEFAULT_WEBMENTION_SENDER_RESPONSE_MAX_BYTES DEFAULT_WEBMENTION_SEND_TOTAL_TIMEOUT_SECONDS
        DEFAULT_WEBMENTION_SOURCE_TOTAL_TIMEOUT_SECONDS OUTBOUND_FAILURE_ATTEMPTS_LIMIT
        WEBMENTION_DELIVERY_TIMEOUT WEBMENTION_DISCOVERY_TIMEOUT WebmentionDiscoveryError WebmentionSender
    """,
    "indieweb.websub": """
        DEFAULT_WEBSUB_DELIVERY_MAX_BYTES DEFAULT_WEBSUB_DELIVERY_REPLAY_HISTORY_MAX
        DEFAULT_WEBSUB_DELIVERY_REPLAY_WINDOW_SECONDS DEFAULT_WEBSUB_HUB_RESPONSE_MAX_BYTES
        DEFAULT_WEBSUB_MAX_LEASE_SECONDS DEFAULT_WEBSUB_MIN_LEASE_SECONDS DEFAULT_WEBSUB_TIMEOUT
        LeaseBoundWarnings MAX_WEBSUB_CONFIGURED_HUBS MAX_WEBSUB_INTEGER MAX_WEBSUB_TIMEOUT
        WEBSUB_ALLOWED_SCHEMES WEBSUB_DELIVERY_ALLOWED_TYPES_SETTING WEBSUB_LEASE_BOUNDS_CEILING_SECONDS
        WEBSUB_LEASE_BOUNDS_FLOOR_SECONDS WEBSUB_SECRET_MAX_BYTES WEBSUB_SECRET_MIN_BYTES
        WEBSUB_SIGNATURE_ALGORITHMS WEBSUB_SIGNATURE_STRENGTH WEBSUB_SIGNED_DELIVERIES_SETTING
        WEBSUB_SUBSCRIPTION_MODES WebSubDeliveryAdmissionError WebSubDeliveryAttemptPruneError
        WebSubDeliveryAttemptPruneResult WebSubDeliveryEnqueueError WebSubDeliveryHookError WebSubLeaseSummary
        WebSubLink WebSubNotificationResult WebSubRejection WebSubSecretRequiresHTTPSError
        WebSubSubscriptionRequestResult accept_websub_delivery add_websub_link_header admit_websub_delivery
        build_websub_callback_url build_websub_links confirm_websub_verification delivery_body_too_large
        delivery_content_length_too_large delivery_content_type_allowed delivery_is_replay delivery_max_bytes
        delivery_topic_link_allowed enqueue_websub_delivery get_websub_delivery_enqueue
        get_websub_delivery_hook get_websub_expired_subscriptions get_websub_hubs
        get_websub_renewal_candidates hub_response_error iter_websub_lease_summaries notify_hubs
        process_websub_delivery prune_websub_delivery_attempts record_websub_delivery record_websub_denial
        request_websub_subscription summarize_websub_leases validate_websub_delivery_allowed_types
        validate_websub_delivery_signature websub_delivery_attempt_retention_days websub_link_header
        websub_signature_policy websub_signed_deliveries_required
    """,
}


@pytest.mark.parametrize(("module_name", "names"), PUBLIC_NAMES.items(), ids=PUBLIC_NAMES)
def test_published_names_keep_their_import_path(module_name: str, names: str) -> None:
    module = import_module(module_name)

    assert [name for name in names.split() if not hasattr(module, name)] == []


@pytest.mark.parametrize("module_name", PUBLIC_NAMES)
def test_published_modules_keep_their_logger(module_name: str) -> None:
    # Hosts configure and filter these logger names.
    assert import_module(module_name).logger.name == module_name


@pytest.mark.parametrize(
    ("module_name", "logger_name"),
    [
        ("indieweb.body_limit", "indieweb.views"),
        ("indieweb.indieauth", "indieweb.views"),
        ("indieweb.micropub_media", "indieweb.views"),
        ("indieweb.outbound_history", "indieweb.senders"),
        ("indieweb.webmention_microformats", "indieweb.processors"),
        ("indieweb.websub_common", "indieweb.websub"),
        ("indieweb.websub_delivery", "indieweb.websub"),
    ],
)
def test_moved_code_logs_under_its_old_name(module_name: str, logger_name: str) -> None:
    assert import_module(module_name).logger.name == logger_name
