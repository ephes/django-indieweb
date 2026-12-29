"""The bundled styles must hold remote names and URLs of any length inside the page."""

import re
from pathlib import Path

import pytest

CSS = Path(__file__).resolve().parent.parent / "src" / "indieweb" / "static" / "css"


def _declarations(stylesheet: str, selector: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", (CSS / stylesheet).read_text(), flags=re.S)
    blocks = re.findall(r"([^{}]+)\{([^{}]*)\}", text)
    return "".join(body for names, body in blocks if selector in [name.strip() for name in names.split(",")])


@pytest.mark.parametrize(
    ("stylesheet", "selector", "declaration"),
    [
        ("webmentions.css", ".webmention", "overflow-wrap: anywhere;"),
        ("webmentions.css", ".webmention pre", "overflow-x: auto;"),
        ("webmentions.css", ".webmention-action", "overflow-wrap: normal;"),
        ("webmentions.css", ".webmention time", "overflow-wrap: normal;"),
        ("indieweb.css", ".consent-details", "overflow-wrap: anywhere;"),
        ("indieweb.css", ".indieweb-tokens", "overflow-x: auto;"),
        ("indieweb.css", ".token-list td:nth-child(-n + 3)", "overflow-wrap: anywhere;"),
    ],
)
def test_long_text_wraps_or_scrolls(stylesheet, selector, declaration):
    assert declaration in _declarations(stylesheet, selector)


@pytest.mark.parametrize("selector", [".consent-details", ".token-list th"])
def test_light_boxes_set_their_own_text_color(selector):
    """A site with a dark design passes on light text, which vanished in these boxes."""
    declarations = _declarations("indieweb.css", selector)

    assert "background: #f8f9fa;" in declarations
    assert re.search(r"(?<![-\w])color: #212529;", declarations)
