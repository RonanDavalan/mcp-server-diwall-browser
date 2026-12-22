"""Une grille de vignettes sur un vrai navigateur : chaque conteneur d'image a un repère nommé, et un clic l'ouvre."""

from __future__ import annotations

import pytest
from test_actions_integration import Rig, browser_home, launched, other_pages, pages, rig  # noqa: F401 - fixtures
from test_write_choose_attach_integration import evaluate

pytestmark = pytest.mark.browser

EXPECTED = ["Photo A, un chat", "Photo B, un chien", "Photo C, un arbre", "Vidéo D, la mer", ""]


async def opened(rig: Rig, tab) -> str:  # noqa: ANN001
    return await evaluate(rig, tab, "document.getElementById('etat').textContent")


async def test_every_thumbnail_container_has_a_named_mark_and_the_decoration_has_none(rig: Rig) -> None:
    _tab, snapshot = await rig.open("thumbnail-grid.html")
    assert [element.name for element in snapshot.elements] == EXPECTED
    assert [element.role for element in snapshot.elements] == ["generic", "generic", "link", "generic", "generic"]


@pytest.mark.parametrize("name, expected", [("Photo A, un chat", "ouvert : A"), ("Photo B, un chien", "ouvert : B"), ("Photo C, un arbre", "ouvert : C"), ("Vidéo D, la mer", "ouvert : D")])
async def test_a_click_on_the_named_mark_opens_that_thumbnail(rig: Rig, name: str, expected: str) -> None:
    tab, snapshot = await rig.open("thumbnail-grid.html")
    mark = next(element.mark for element in snapshot.elements if element.name == name)
    result = await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark, intent="ouvrir une vignette")
    assert result.server.get("executed") is not False
    assert await opened(rig, tab) == expected


async def test_enter_with_the_focus_on_the_unnamed_container_opens_it(rig: Rig) -> None:
    tab, snapshot = await rig.open("thumbnail-grid.html")
    mark = next(element.mark for element in snapshot.elements if element.name == "Photo B, un chien")
    await rig.actions.press_key(tab.tab_id, "Enter", snapshot_id=snapshot.snapshot_id, mark=mark, intent="ouvrir par le clavier")
    assert await opened(rig, tab) == "ouvert : B"


@pytest.mark.parametrize("name", ["DeepThink", "Search"])
async def test_a_toggle_chip_is_named_by_its_text_and_the_click_reaches_it(rig: Rig, name: str) -> None:
    tab, snapshot = await rig.open("toggle-chips.html")
    mark = next(element.mark for element in snapshot.elements if element.name == name)
    result = await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark, intent="basculer une puce")
    assert result.server.get("executed") is not False
    assert await opened(rig, tab) == f"basculé : {name}"
