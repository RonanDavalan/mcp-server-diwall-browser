"""Une zone éditable que son libellé rend sensible est traitée comme un champ : sa valeur et son texte ne sortent nulle part."""

from __future__ import annotations

import pytest
from fixtures.page_model import El, Page, div, text
from test_perception import built

from mcp_server_diwall_browser import i18n
from mcp_server_diwall_browser.origin import parse_origin
from mcp_server_diwall_browser.page_markup import page_units, plain_text
from mcp_server_diwall_browser.perception import Box, Dom
from mcp_server_diwall_browser.reading import read_text

VALUE = "Kq7-valeur-collee"
ORIGIN = parse_origin("https://example.invalid")


def editor(label: str, *, role: str | None = "textbox", attrs: dict[str, str] | None = None, **kw: object) -> El:
    line = div(text(VALUE, (12, 12, 200, 16)), box=(10, 10, 300, 20), role="generic")
    return El(
        "DIV",
        attrs={"contenteditable": "true", "aria-label": label, **(attrs or {})},
        role=role or "generic",
        name=label,
        box=(10, 10, 300, 60),
        children=[line],
        **kw,
    )


@pytest.mark.parametrize("role", ["textbox", None])
def test_a_sensitive_editor_keeps_its_value_and_its_text(role: str | None) -> None:
    result = built(Page("Page", [editor("Password", role=role)]))
    assert VALUE not in repr([element.public for element in result.elements])
    assert VALUE not in "\n".join(result.tree_lines)
    assert result.sensitive_boxes
    if role == "textbox":
        assert result.elements[0].public["masked"] is True and result.elements[0].public["value"] == ""


def test_the_whole_text_and_the_saved_page_do_not_hold_it() -> None:
    page = Page("Page", [editor("Password"), El("P", children=[text("Visible à côté", (0, 100, 100, 16))], box=(0, 100, 200, 20))])
    read = read_text(Dom(page.dom_snapshot()), limit=0, origin=ORIGIN)
    assert VALUE not in repr(read.blocks) and "Visible à côté" in repr(read.blocks)
    saved = "".join(plain_text(unit.blocks) for unit in page_units(Dom(page.dom_snapshot()), ORIGIN))
    assert VALUE not in saved and i18n.say("mark_masked") in saved and "Visible à côté" in saved


def test_text_that_overflows_a_sensitive_editor_is_masked_too() -> None:
    node = editor("Password")
    node.children[0].box = (10, 80, 300, 20)
    result = built(Page("Page", [node]))
    assert any(box.contains(Box(10, 80, 300, 20)) for box in result.sensitive_boxes)


def test_an_ordinary_editor_is_still_read_whole() -> None:
    result = built(Page("Page", [editor("Message")]))
    assert result.elements[0].public["value"] == VALUE and "masked" not in result.elements[0].public


def test_a_sensitive_editor_the_tree_ignores_does_not_speak_through() -> None:
    result = built(Page("Page", [editor("Password", ignored=True)]))
    assert VALUE not in "\n".join(result.tree_lines)


@pytest.mark.parametrize("label", ["Password", "Message"])
def test_an_editor_never_takes_its_content_as_a_name(label: str) -> None:
    line = El("SPAN", role="generic", box=(12, 12, 200, 16), children=[text(VALUE, (12, 12, 200, 16))])
    node = El("DIV", attrs={"contenteditable": "true", "tabindex": "0"}, role="generic", box=(10, 10, 300, 40), clickable=True, children=[line])
    result = built(Page("Page", [node]))
    assert all(element.name != VALUE for element in result.elements)
