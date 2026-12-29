"""Sanity-checks that copyable doc snippets reference current setting names.

If you rename or remove a setting, this test fails so the docs stay current.
"""

import re
from pathlib import Path

import pytest
from django.template import engines

from tests.doc_examples import ROOT

KNOWN_SETTINGS = {
    "INDIEWEB_REQUIRE_PKCE",
    "INDIEWEB_REQUIRE_PKCE_S256",
    "INDIEWEB_BIND_ME_TO_USER",
    "INDIEWEB_ALLOWED_CLIENT_IDS",
    "INDIEWEB_RATE_LIMITS",
    "INDIEWEB_REDIRECT_URI_ALLOWLIST",
    "INDIEWEB_REDIRECT_URI_VALIDATOR",
    "INDIEWEB_MICROPUB_URL_POLICY",
    "INDIEWEB_MICROPUB_CANONICAL_ORIGINS",
    "INDIEWEB_WEBSUB_REQUIRE_SIGNED_DELIVERIES",
    "INDIEWEB_WEBSUB_REQUIRE_TOPIC_LINK",
    "INDIEWEB_WEBMENTION_MAX_TARGETS_PER_SOURCE",
    "INDIEWEB_WEBMENTION_MAX_TARGETS_PER_HOST",
    "INDIEWEB_WEBMENTION_STATUS_PUBLIC",
    "INDIEWEB_LOG_REDACTION",
}


def test_production_hardening_snippet_references_known_settings():
    text = Path("docs/configuration.rst").read_text()
    assert "Production hardening" in text, "configuration.rst missing 'Production hardening' section"
    for name in KNOWN_SETTINGS:
        assert name in text, f"{name} missing from configuration.rst"


def test_injected_client_warning_present():
    for path in ("docs/webmention.rst", "docs/websub.rst"):
        text = Path(path).read_text()
        assert "Leave ``client`` unset in production" in text, path


def test_micropub_docs_mention_data_upload_max_number_files():
    """The Micropub deployment guidance must call out Django's per-request file count cap."""
    text = Path("docs/micropub.rst").read_text()
    assert "DATA_UPLOAD_MAX_NUMBER_FILES" in text


@pytest.mark.parametrize("page", ["h-card.rst", "tutorial.rst", "webmention.rst", "websub.rst"])
def test_template_examples_compile(page):
    """A copied template must load every tag library it uses."""
    text = (ROOT / "docs" / page).read_text()
    blocks = re.findall(r"^ *\.\. code(?:-block)?:: (?:django|html)\n\n((?:(?: +[^\n]*|)\n)+)", text, re.M)

    assert blocks
    for block in blocks:
        engines["django"].from_string(block)
