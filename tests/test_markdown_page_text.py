"""A text of the page never keeps its Markdown syntax when ``save_page`` writes it: no address is loaded when the file is opened."""

from __future__ import annotations

import re

import pytest

from mcp_server_diwall_browser.page_markup import render_markdown_blocks

BEACON = "![x](http://tracker.example.invalid/b.png)"
HTML_BEACON = '<img src="http://tracker.example.invalid/h.png">'
REFERENCE = "![x][ref]\n\n[ref]: http://tracker.example.invalid/r.png"

# An image written in Markdown is ``![`` followed by a bracket that closes: with every bracket escaped, none can be.
UNESCAPED_IMAGE = re.compile(r"(?<!\\)!\[")
UNESCAPED_BRACKET = re.compile(r"(?<!\\)[\[\]]")
UNESCAPED_TAG = re.compile(r"(?<!\\)<")


def loads_nothing(markdown: str) -> bool:
    """True when no image, reference, link written by the page's text and no raw HTML survives as syntax."""
    without_ours = re.sub(r"\[[^\]\[]*\]\([^()\s]*\)", "", markdown)  # a link the reader built itself
    without_ours = re.sub(r"\[image : [^\n]*\]", "", without_ours)  # the marker the reader writes for an image
    return not UNESCAPED_IMAGE.search(without_ours) and not UNESCAPED_TAG.search(markdown)


@pytest.mark.parametrize("payload", [BEACON, HTML_BEACON, REFERENCE])
@pytest.mark.parametrize(
    "name,make",
    [
        ("paragraph", lambda text: [("p", [f"See {text} here"])]),
        ("heading", lambda text: [("h", 2, [f"Title {text}"])]),
        ("alternative text of an image", lambda text: [("p", [("img", text)])]),
        ("text of a link", lambda text: [("p", [("a", "http://ok.example.invalid/", [text])])]),
        ("bold", lambda text: [("p", [("strong", [text])])]),
        ("emphasis", lambda text: [("p", [("em", [text])])]),
        ("list item", lambda text: [("list", False, [[("p", [text])]])]),
        ("quote", lambda text: [("quote", [("p", [text])])]),
        ("table cell", lambda text: [("table", [[(True, [("p", [text])])], [(False, [("p", [text])])]])]),
    ],
)
def test_the_text_of_the_page_keeps_no_markdown_syntax(name: str, make, payload: str) -> None:  # noqa: ANN001
    out = render_markdown_blocks(make(payload))
    assert loads_nothing(out), f"{name}: {out!r}"


def test_the_address_of_a_link_cannot_close_the_link_and_open_an_image() -> None:
    out = render_markdown_blocks([("p", [("a", "http://ok.example.invalid/)![y](http://tracker.example.invalid/c.png", ["link"])])])
    assert out == "[link](http://ok.example.invalid/%29![y]%28http://tracker.example.invalid/c.png)"


def test_an_address_with_a_space_cannot_carry_a_title_or_a_second_destination() -> None:
    out = render_markdown_blocks([("p", [("a", 'http://ok.example.invalid/ "title"', ["link"])])])
    assert " " not in out.split("](", 1)[1]


def test_the_information_string_of_a_code_block_cannot_open_anything() -> None:
    out = render_markdown_blocks([("pre", "py`\n![x](http://t/b.png)", "print(1)")])
    assert re.fullmatch(r"```[A-Za-z0-9_+.#-]*", out.splitlines()[0]) and out.splitlines()[1] == "print(1)"


def test_plain_text_stays_readable() -> None:
    assert render_markdown_blocks([("p", ["Total: 12 EUR, ok!"])]) == "Total: 12 EUR, ok!"
