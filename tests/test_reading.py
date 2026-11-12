"""Le texte entier d'une page, sur une page simulée : blocs, sauts de ligne, ce qui n'en est pas, plafond."""

from __future__ import annotations

from fixtures.page_model import El, Page, div, field_input, text

from mcp_server_diwall_browser.origin import parse_origin
from mcp_server_diwall_browser.perception import Dom
from mcp_server_diwall_browser.reading import PIECE_CHARS, read_text

ORIGIN = "https://shop.example.test"
LONG = "Article premier : chaque membre dispose d'une voix à l'assemblée générale, présent ou représenté. " * 12


def paragraph(*children: El, **kw: object) -> El:
    return El("P", children=list(children), box=(0, 0, 400, 40), **kw)


def read(*body: El, limit: int = 20000, **kw: object):
    page = Page("Test", list(body), content_size=(800, 2000))
    return read_text(Dom(page.dom_snapshot()), limit=limit, origin=parse_origin(ORIGIN), **kw)


def test_a_paragraph_longer_than_two_hundred_characters_is_read_whole() -> None:
    assert len(LONG) > 1000
    assert read(paragraph(text(LONG))).blocks == [LONG.strip()]


def test_two_blocks_stay_two_blocks_and_a_line_break_stays_a_line_break() -> None:
    result = read(paragraph(text("Association"), El("BR", display="inline", box=None), text("12 rue des Vagues")), paragraph(text("Autre")))
    assert result.blocks == ["Association\n12 rue des Vagues", "Autre"]


def test_inline_pieces_join_in_one_line_with_single_spaces() -> None:
    inline = El("SPAN", display="inline", box=(0, 0, 80, 16), children=[text("en italique ")])
    assert read(paragraph(text("Un mot  "), inline, text("  fin"))).blocks == ["Un mot en italique fin"]


def test_a_text_the_page_hides_is_not_read() -> None:
    assert read(paragraph(text("visible")), paragraph(text("caché"), visibility="hidden"), paragraph(text("transparent"), opacity="0")).blocks == ["visible"]


def test_the_value_of_a_field_is_never_read() -> None:
    result = read(div(field_input("Mot de passe", (0, 0, 200, 20), attrs={"type": "password"}, value="valeur-secrete-12"), text("Titre")))
    assert result.blocks == ["Titre"]
    assert "valeur-secrete-12" not in repr(result)


def test_control_and_format_characters_leave_the_text() -> None:
    assert read(paragraph(text("a‮b​c"))).blocks == ["abc"]


def test_contains_keeps_the_blocks_whose_whole_text_carries_it() -> None:
    result = read(paragraph(text(LONG + "Mot rare au bout.")), paragraph(text("Autre")), contains="mot RARE")
    assert len(result.blocks) == 1 and result.blocks[0].endswith("Mot rare au bout.")


def test_the_ceiling_cuts_and_says_so() -> None:
    result = read(paragraph(text(LONG)), limit=200)
    assert result.truncated is True and result.chars == 200 and sum(len(block) for block in result.blocks) == 200
    assert read(paragraph(text("court")), limit=200).truncated is False


def test_a_very_long_block_comes_in_pieces_that_lose_nothing() -> None:
    words = " ".join(f"mot{n}" for n in range(3000))
    result = read(paragraph(text(words)), limit=100000)
    assert len(result.blocks) >= 3 and all(len(block) <= PIECE_CHARS for block in result.blocks)
    assert " ".join(result.blocks).split() == words.split()
