"""Ce que le serveur lit d'un cadre : le texte d'un cadre de la même origine, jamais celui d'une autre origine ni une valeur de champ."""

from __future__ import annotations

import asyncio
import json

import pytest
from test_actions_integration import Rig, browser_home, launched, other_pages, pages, rig  # noqa: F401 - fixtures

pytestmark = pytest.mark.browser


async def frames_page(rig: Rig, other: str) -> tuple[object, object]:
    tab = await rig.registry.open_tab(rig.pages.url("frames.html") + "?autre=" + other)
    await asyncio.sleep(1.0)
    return tab, await rig.perception.observe(tab, image=False, text_limit=20000)


async def test_the_text_of_a_frame_of_the_same_origin_is_read_apart(rig: Rig, other_pages) -> None:  # noqa: ANN001
    _tab, observation = await frames_page(rig, other_pages.origin)
    page = observation.page_content
    assert page is not None
    texts = [frame["text"] for frame in page["frames"]]
    assert any("Panneau de message : écrivez votre texte." in block for text in texts for block in text)
    assert observation.server["counters"]["frames_read"] == 1


async def test_a_frame_of_another_origin_is_not_read_whatever_the_site_list(rig: Rig, other_pages) -> None:  # noqa: ANN001
    cross_site = other_pages.origin.replace("127.0.0.1", "localhost")
    for other in (other_pages.origin, cross_site):
        _tab, observation = await frames_page(rig, other)
        page = observation.page_content
        assert page is not None
        assert len(page.get("frames", [])) == 1, other
        assert observation.server["counters"]["frames_read"] == 1


async def test_no_value_of_a_frame_field_leaves(rig: Rig, other_pages) -> None:  # noqa: ANN001
    _tab, observation = await frames_page(rig, other_pages.origin)
    dumped = json.dumps(observation.page_content) + json.dumps(observation.server)
    assert "BANC-CADRE-SECRET" not in dumped and "BANC-TEXTE-DU-CADRE" not in dumped


async def test_a_hidden_frame_is_not_read(rig: Rig, other_pages) -> None:  # noqa: ANN001
    tab = await rig.registry.open_tab(rig.pages.url("frame-hidden.html"))
    await asyncio.sleep(1.0)
    observation = await rig.perception.observe(tab, image=False, text_limit=20000)
    assert observation.page_content is not None and not observation.page_content.get("frames")
