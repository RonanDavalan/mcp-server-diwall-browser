"""Une cible que la page remplace dès la pression a bien reçu la pression : le clic va au bout."""

from __future__ import annotations

import pytest
from test_write_choose_attach_integration import evaluate
from test_actions_integration import Rig, browser_home, launched, mark_of, other_pages, pages, rig  # noqa: F401 - fixtures

pytestmark = pytest.mark.browser


async def test_an_entry_that_the_page_replaces_at_the_press_is_clicked(rig: Rig) -> None:
    tab, snapshot = await rig.open("press-detaches.html")
    outcome = await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Ajouter des fichiers"), intent="choisir")
    assert outcome.server["mark"] == mark_of(snapshot, "Ajouter des fichiers")
    assert await evaluate(rig, tab, "document.getElementById('rendu').textContent") == "Choix fait"


async def test_a_link_whose_accessible_name_ignores_a_hidden_part_of_its_text_is_clicked(rig: Rig) -> None:
    tab, snapshot = await rig.open("name-hidden-part.html")
    await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Nouvelle publication"), intent="ouvrir")
    assert await evaluate(rig, tab, "document.getElementById('rendu').textContent") == "Ouvert"


async def test_a_link_whose_name_comes_from_a_style_sheet_is_clicked_when_nothing_moves_under_it(rig: Rig) -> None:
    tab, snapshot = await rig.open("name-from-style.html")
    await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Nouvelle publication"), intent="ouvrir")
    assert await evaluate(rig, tab, "document.getElementById('rendu').textContent") == "Ouvert"
