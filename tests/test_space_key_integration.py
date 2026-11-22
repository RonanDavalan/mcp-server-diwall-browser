"""Espace, sur un bouton radio sans nom atteint par Tab, le coche : le panneau d'une stratégie de pare-feu s'ouvre, sur un vrai navigateur."""

from __future__ import annotations

import pytest
from test_actions_integration import Rig, browser_home, launched, other_pages, pages, rig  # noqa: F401 - fixtures
from test_write_choose_attach_integration import evaluate

from mcp_server_diwall_browser.output import ToolError

pytestmark = pytest.mark.browser


async def test_space_at_focus_checks_a_radio_that_has_no_name(rig: Rig) -> None:
    tab, snapshot = await rig.open("radio-sans-nom.html")
    assert not any(element.role == "radio" for element in snapshot.elements)

    await rig.actions.press_key(tab.tab_id, "Tab", intent="aller au premier bouton radio")
    checked = await rig.actions.press_key(tab.tab_id, "Space", at_focus=True, intent="choisir la première stratégie")

    assert await evaluate(rig, tab, "document.getElementById('etat').textContent") == "choisie : r1"
    assert await evaluate(rig, tab, "document.getElementById('r1').checked") is True
    assert await evaluate(rig, tab, "getComputedStyle(document.getElementById('parametre')).display") == "block"
    assert checked.server["executed"] is True


async def test_space_types_nothing_and_needs_a_target(rig: Rig) -> None:
    tab, _snapshot = await rig.open("radio-sans-nom.html")
    with pytest.raises(ToolError) as refused:
        await rig.actions.press_key(tab.tab_id, "Space", intent="sans cible")
    assert refused.value.code == "unsupported_element"
    assert await evaluate(rig, tab, "document.getElementById('etat').textContent") == "aucune stratégie choisie"
