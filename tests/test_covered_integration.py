"""Les éléments d'arrière-plan portent `covered` quand une couche les recouvre, même sous les plafonds ; une couche absente de l'arbre est dite."""

from __future__ import annotations

import pytest
from test_actions_integration import Rig, browser_home, launched, other_pages, pages, rig  # noqa: F401 - fixtures

from mcp_server_diwall_browser.perception import OVERLAY_LINE

pytestmark = pytest.mark.browser


async def elements_of(rig: Rig, page: str) -> tuple[dict[str, dict[str, object]], object]:
    tab = await rig.registry.open_tab(rig.pages.url(page))
    observation = await rig.perception.observe(tab, image=False)
    assert observation.page_content is not None
    return {e["name"]: e for e in observation.page_content["elements"]}, observation


async def test_background_elements_are_covered_under_a_drawn_modal_even_under_the_caps(rig: Rig) -> None:
    elements, observation = await elements_of(rig, "modal-layers.html#aria")
    assert observation.server["counters"]["marks_truncated"] is False
    for name in ("Publier", "Enregistrer", "Partager", "Ouvrir la fenêtre native", "Accueil", "Aide"):
        assert elements[name].get("covered") is True, name
    for name in ("Valider", "Refuser"):
        assert "covered" not in elements[name], name


async def test_the_tree_keeps_its_order_under_the_caps(rig: Rig) -> None:
    _elements, observation = await elements_of(rig, "modal-layers.html#aria")
    assert OVERLAY_LINE not in observation.page_content["tree"]


async def test_a_page_without_a_layer_marks_nothing_covered(rig: Rig) -> None:
    elements, _observation = await elements_of(rig, "basic.html")
    assert not any(element.get("covered") for element in elements.values())


async def test_a_native_modal_dialog_leaves_the_background_out_of_the_list(rig: Rig) -> None:
    elements, _observation = await elements_of(rig, "modal-layers.html#natif")
    assert set(elements) == {"Continuer", "Annuler"}


async def test_a_layer_that_is_not_in_the_tree_is_said(rig: Rig) -> None:
    elements, observation = await elements_of(rig, "overlay-not-in-tree.html")
    assert elements["Continuer vers l'espace"].get("covered") is True
    assert any(notice.startswith("layer_not_in_tree") for notice in observation.server["notices"])


async def test_a_layer_that_is_in_the_tree_needs_no_such_notice(rig: Rig) -> None:
    _elements, observation = await elements_of(rig, "modal-layers.html#aria")
    assert not any(notice.startswith("layer_not_in_tree") for notice in observation.server["notices"])
