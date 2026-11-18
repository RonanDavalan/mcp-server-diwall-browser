"""Une cible que la page remplace dès la pression a bien reçu la pression : le clic va au bout."""

from __future__ import annotations

import pytest
from test_write_choose_attach_integration import evaluate
from test_actions_integration import Rig, browser_home, launched, mark_of, other_pages, pages, rig  # noqa: F401 - fixtures

from mcp_server_diwall_browser.output import ToolError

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


async def test_a_link_whose_name_comes_from_a_style_sheet_is_refused_and_the_page_receives_no_click(rig: Rig) -> None:
    """Aucun texte du DOM ne dit ce nom : la garde ne peut pas le comparer au nom observé, elle refuse (limite écrite de PRM-52)."""
    tab, snapshot = await rig.open("name-from-style.html")
    with pytest.raises(ToolError) as caught:
        await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Nouvelle publication"), intent="ouvrir")
    assert caught.value.code == "element_stale" and caught.value.extra_server["cause"] == "target_changed"
    assert await evaluate(rig, tab, "document.getElementById('rendu').textContent") == "Rien"
