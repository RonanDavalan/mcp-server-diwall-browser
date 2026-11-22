"""Espace, sur un bouton radio sans nom atteint par Tab, le coche : le panneau d'une stratégie de pare-feu s'ouvre, sur un vrai navigateur."""

from __future__ import annotations

import pytest
from test_actions_integration import Rig, browser_home, launched, other_pages, pages, rig  # noqa: F401 - fixtures
from test_write_choose_attach_integration import evaluate

from mcp_server_diwall_browser.output import ToolError

pytestmark = pytest.mark.browser


async def test_space_at_focus_checks_a_radio_that_has_no_name(rig: Rig) -> None:
    tab, _snapshot = await rig.open("radio-sans-nom.html")

    await rig.actions.press_key(tab.tab_id, "Tab", intent="aller au premier bouton radio")
    checked = await rig.actions.press_key(tab.tab_id, "Space", at_focus=True, intent="choisir la première stratégie")

    assert await evaluate(rig, tab, "document.getElementById('etat').textContent") == "choisie : r1"
    assert await evaluate(rig, tab, "document.getElementById('r1').checked") is True
    assert await evaluate(rig, tab, "getComputedStyle(document.getElementById('parametre')).display") == "block"
    assert checked.server["notices"] == [] or all("space" not in notice.lower() for notice in checked.server["notices"])


async def test_space_at_focus_types_nothing_into_a_text_field(rig: Rig) -> None:
    tab, _snapshot = await rig.open("radio-sans-nom.html")
    await evaluate(rig, tab, "document.getElementById('champ').focus()")
    await rig.actions.press_key(tab.tab_id, "Space", at_focus=True, intent="essayer Espace dans un champ")
    assert await evaluate(rig, tab, "document.getElementById('champ').value") == ""


async def test_space_types_nothing_and_needs_a_target(rig: Rig) -> None:
    tab, _snapshot = await rig.open("radio-sans-nom.html")
    with pytest.raises(ToolError) as refused:
        await rig.actions.press_key(tab.tab_id, "Space", intent="sans cible")
    assert refused.value.code == "unsupported_element"
    assert await evaluate(rig, tab, "document.getElementById('etat').textContent") == "aucune stratégie choisie"


async def test_a_styled_radio_with_no_name_is_checked_by_tab_then_space_and_the_observation_says_it_has_the_focus(rig: Rig) -> None:
    tab, snapshot = await rig.open("radio-stylise-sans-nom.html")
    radios = [element for element in snapshot.elements if element.role == "radio"]

    await rig.actions.press_key(tab.tab_id, "Tab", intent="aller au premier radio")
    observation = await rig.perception.observe(tab, image=False, focus=True)
    focused = observation.server["focused"]
    assert focused["marked"] is bool(radios)

    await rig.actions.press_key(tab.tab_id, "Space", at_focus=True, intent="choisir la première stratégie")
    assert await evaluate(rig, tab, "document.getElementById('etat').textContent") == "choisie : r1"
