"""Une page chargée dont l'arbre est vide le dit ; elle ne le dit plus quand le contenu est arrivé."""

from __future__ import annotations

import pytest
from test_actions_integration import Rig, browser_home, launched, other_pages, pages, rig  # noqa: F401 - fixtures

pytestmark = pytest.mark.browser


async def test_an_empty_tree_after_the_load_carries_a_notice(rig: Rig) -> None:
    tab = await rig.registry.open_tab(rig.pages.url("paints-late.html"))
    observation = await rig.perception.observe(tab, image=False)
    assert observation.server["counters"]["tree_lines"] <= 1
    assert any(notice.startswith("page_not_painted") for notice in observation.server["notices"])


async def test_the_notice_goes_when_the_content_has_arrived(rig: Rig) -> None:
    tab = await rig.registry.open_tab(rig.pages.url("paints-late.html"))
    await rig.perception.wait_for(tab, kind="text", value="Contenu arrivé", timeout_s=15)
    observation = await rig.perception.observe(tab, image=False)
    assert not any(notice.startswith("page_not_painted") for notice in observation.server["notices"])


async def test_a_page_with_content_has_no_such_notice(rig: Rig) -> None:
    tab = await rig.registry.open_tab(rig.pages.url("basic.html"))
    observation = await rig.perception.observe(tab, image=False)
    assert not any(notice.startswith("page_not_painted") for notice in observation.server["notices"])
