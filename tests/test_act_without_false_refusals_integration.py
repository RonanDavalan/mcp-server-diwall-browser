"""Agir sans faux refus, sur un vrai navigateur : l'onglet passé derrière et la page qui se déplie à la touche Entrée.

Les pages (``background.html``, ``enter-expands.html``) sont celles que la session de mesure a jouées ; le navigateur est
jetable. Sans fenêtre, un onglet ouvert après un autre met déjà le premier en arrière-plan.
"""

from __future__ import annotations

import pytest
from test_actions_integration import Rig, browser_home, launched, other_pages, pages, rig  # noqa: F401 - fixtures

pytestmark = pytest.mark.browser


async def offset(rig: Rig, tab: object) -> float:
    async with rig.raw(tab) as raw:  # type: ignore[arg-type]
        return await raw.evaluate("window.scrollY")  # type: ignore[no-any-return]


async def test_scroll_in_a_tab_behind_another_moves_the_view(rig: Rig) -> None:
    tab, _snapshot = await rig.open("background.html")
    await rig.open("enter-expands.html")
    async with rig.raw(tab) as raw:
        assert await raw.evaluate("document.visibilityState") == "hidden"
    outcome = await rig.actions.scroll(tab.tab_id, dy=400)
    assert await offset(rig, tab) == 400
    assert any(notice.startswith("tab_in_background") for notice in outcome.server["notices"])
    await rig.actions.scroll(tab.tab_id, to="bottom")
    assert await offset(rig, tab) > 400
    await rig.actions.scroll(tab.tab_id, to="top")
    assert await offset(rig, tab) == 0


async def test_observe_of_a_tab_behind_another_says_so(rig: Rig) -> None:
    tab, _snapshot = await rig.open("background.html")
    await rig.open("enter-expands.html")
    observation = await rig.perception.observe(tab, image=False)
    assert any(notice.startswith("tab_in_background") for notice in observation.server["notices"])


async def test_enter_on_a_page_that_expands_and_moves_the_focus_reports_the_change(rig: Rig) -> None:
    tab, snapshot = await rig.open("enter-expands.html")
    [mark] = [element.mark for element in snapshot.elements if element.role == "button"]
    outcome = await rig.actions.press_key(tab.tab_id, "Enter", snapshot_id=snapshot.snapshot_id, mark=mark)
    assert any(notice.startswith("page_changed_after_key") for notice in outcome.server["notices"]), outcome.server["notices"]
    async with rig.raw(tab) as raw:
        assert await raw.evaluate("document.getElementById('infos').className") == "ouvert"
