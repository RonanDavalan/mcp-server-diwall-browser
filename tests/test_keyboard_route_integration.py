"""La barre haute d'un site, dessinée sans repère, s'atteint par Tab puis Enter avec at_focus, sur un vrai navigateur.

Le parcours complet : Tab, observe (qui a le focus), Entrée, Tab, observe, Entrée sur le contrôle qui change d'identité.
"""

from __future__ import annotations

import pytest
from test_actions_integration import Rig, browser_home, launched, other_pages, pages, rig  # noqa: F401 - fixtures
from test_write_choose_attach_integration import evaluate

pytestmark = pytest.mark.browser


async def focused(rig: Rig, tab) -> tuple[dict[str, object], dict[str, object]]:  # noqa: ANN001
    observation = await rig.perception.observe(tab, image=False, focus=True)
    assert observation.page_content is not None
    return observation.server["focused"], observation.page_content.get("focused", {})


async def test_tab_enter_tab_enter_walks_a_top_bar_that_has_no_mark(rig: Rig) -> None:
    tab, snapshot = await rig.open("barre-haute-sans-repere.html")
    assert not any(element.name in ("Compte", "Basculer sur Ronan Davalan") for element in snapshot.elements)

    await rig.actions.press_key(tab.tab_id, "Tab", intent="aller à la barre")
    server, page = await focused(rig, tab)
    assert server["marked"] is False and server["named"] is True and page == {"name": "Compte"}

    opened = await rig.actions.press_key(tab.tab_id, "Enter", at_focus=True, intent="ouvrir le menu du compte")
    assert await evaluate(rig, tab, "document.getElementById('etat').textContent") == "activé : compte"
    assert opened.server["focused"]["marked"] is False
    assert not any(notice.startswith("account_switch") for notice in opened.server["notices"])

    await rig.actions.press_key(tab.tab_id, "Tab", intent="aller à l'autre profil")
    _server, page = await focused(rig, tab)
    assert page == {"name": "Basculer sur Ronan Davalan"}

    switched = await rig.actions.press_key(tab.tab_id, "Enter", at_focus=True, intent="revenir au profil personnel")
    assert await evaluate(rig, tab, "document.getElementById('etat').textContent") == "activé : autre"
    assert any(notice.startswith("account_switch") for notice in switched.server["notices"])
