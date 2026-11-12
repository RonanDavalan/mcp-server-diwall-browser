"""Le texte entier d'une page, d'une région ou d'un bloc, avec ses sauts de ligne, sur un vrai navigateur."""

from __future__ import annotations

import json

import pytest
from test_actions_integration import Rig, browser_home, launched, other_pages, pages, rig  # noqa: F401 - fixtures

pytestmark = pytest.mark.browser

PAGE = "read-text.html"
CODE = 'especes = ["Tortue luth", "Tortue verte"]\nprint(len(especes))'
ADDRESS = "Association des tortues\n12 rue des Vagues\n29140 Melgven"
PASSWORD = "BANC-MOT-DE-PASSE-FACTICE"


async def read(rig: Rig, **arguments: object) -> tuple[list[str], dict[str, object], dict[str, object]]:
    tab = await rig.registry.open_tab(rig.pages.url(PAGE))
    observation = await rig.perception.observe(tab, image=False, text_limit=arguments.pop("text_limit", 20000), **arguments)
    assert observation.page_content is not None
    return observation.page_content["text"], observation.server["counters"], observation.page_content


async def paragraph_text(rig: Rig) -> str:
    tab = rig.registry.get((await rig.registry.list_tabs())[0].tab_id)
    async with rig.raw(tab) as raw:
        return await raw.evaluate("document.getElementById('paragraphe').textContent")


async def test_a_paragraph_of_nine_hundred_characters_is_read_word_for_word(rig: Rig) -> None:
    blocks, _counters, _page = await read(rig)
    expected = await paragraph_text(rig)
    assert len(expected) > 800
    assert expected in blocks


async def test_a_code_block_keeps_its_two_lines(rig: Rig) -> None:
    blocks, _counters, _page = await read(rig)
    assert CODE in blocks


async def test_line_breaks_of_an_address_are_kept(rig: Rig) -> None:
    blocks, _counters, _page = await read(rig)
    assert ADDRESS in blocks


async def test_nothing_of_a_sensitive_field_is_in_the_text(rig: Rig) -> None:
    _blocks, _counters, page = await read(rig)
    assert PASSWORD not in json.dumps(page)


async def test_the_ceiling_bounds_the_text_and_says_so(rig: Rig) -> None:
    blocks, counters, _page = await read(rig, text_limit=300)
    assert sum(len(block) for block in blocks) <= 300
    assert counters["text_truncated"] is True
    full, counters_full, _page = await read(rig)
    assert counters_full["text_truncated"] is False
    assert sum(len(block) for block in full) > 300
    assert counters_full["text_chars"] == sum(len(block) for block in full)


async def test_region_and_contains_narrow_the_text(rig: Rig) -> None:
    in_main, _counters, _page = await read(rig, region="main")
    assert ADDRESS in in_main and "Voir l'offre" not in in_main
    around, _counters, _page = await read(rig, contains="Fin de l'article 1")
    assert len(around) == 1 and around[0].startswith("Article 1 du règlement")


async def test_a_page_without_the_text_part_has_no_text_key(rig: Rig) -> None:
    tab = await rig.registry.open_tab(rig.pages.url(PAGE))
    observation = await rig.perception.observe(tab, image=False)
    assert observation.page_content is not None and "text" not in observation.page_content
    assert "text_chars" not in observation.server["counters"]


async def test_a_text_longer_than_a_page_string_is_given_in_pieces_without_loss(rig: Rig) -> None:
    tab = await rig.registry.open_tab(rig.pages.url(PAGE))
    async with rig.raw(tab) as raw:
        await raw.evaluate("document.getElementById('paragraphe').textContent = 'mot ' .repeat(2500).trim()")
    observation = await rig.perception.observe(tab, image=False, text_limit=20000)
    assert observation.page_content is not None
    pieces = [block for block in observation.page_content["text"] if block.startswith("mot")]
    assert len(pieces) >= 3 and all(len(piece) <= 4000 for piece in pieces)
    assert " ".join(pieces).split() == ["mot"] * 2500
