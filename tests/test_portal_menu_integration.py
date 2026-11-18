"""Les choix d'un menu ou d'une liste ouverts par le geste, dessinés sous une racine de portail de hauteur nulle, ont un repère."""

from __future__ import annotations

import pytest
from test_actions_integration import Rig, browser_home, launched, mark_of, other_pages, pages, rig  # noqa: F401 - fixtures

pytestmark = pytest.mark.browser

PAGE = "menu-in-portal.html"
TRAPS = ("Clipped trap button", "One pixel trap button", "Clip trap button", "Transparent trap button")


async def observed(rig: Rig, tab, *, region: str | None = None):  # noqa: ANN001, ANN201
    observation = await rig.perception.observe(tab, image=False, region=region)
    assert observation.page_content is not None and observation.snapshot is not None
    return observation, {e["name"]: e for e in observation.page_content["elements"]}


async def chosen(rig: Rig, tab) -> str:  # noqa: ANN001
    async with rig.raw(tab) as raw:
        return await raw.evaluate("document.getElementById('resultat').textContent")


async def open_menu(rig: Rig, trigger: str):  # noqa: ANN201
    tab, snapshot = await rig.open(PAGE)
    await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, trigger))
    return tab


async def test_each_choice_of_a_list_opened_by_the_gesture_has_a_mark_with_its_role(rig: Rig) -> None:
    tab = await open_menu(rig, "Select model")
    _observation, elements = await observed(rig, tab)
    choices = {name: e["role"] for name, e in elements.items() if name.startswith("Qwen")}
    assert choices == {
        "Qwen3.7-Plus The high-performance model.": "option",
        "Qwen4-Max The flagship model.": "option",
        "Qwen3.8-Max The flagship of the next series.": "option",
    }


async def test_a_click_on_a_choice_of_the_list_selects_it(rig: Rig) -> None:
    tab = await open_menu(rig, "Select model")
    observation, _elements = await observed(rig, tab)
    await rig.actions.click(tab.tab_id, observation.snapshot.snapshot_id, mark_of(observation.snapshot, "Qwen4-Max The flagship model."))
    assert await chosen(rig, tab) == "Chosen: Qwen4-Max"


async def test_each_item_of_a_menu_opened_by_the_pointer_has_a_mark_with_its_role(rig: Rig) -> None:
    tab = await open_menu(rig, "Mode: Fast")
    _observation, elements = await observed(rig, tab)
    items = {name: e["role"] for name, e in elements.items() if name in ("Fast", "Auto", "Expert", "Heavy")}
    assert items == {"Fast": "menuitemcheckbox", "Auto": "menuitemcheckbox", "Expert": "menuitemcheckbox", "Heavy": "menuitemcheckbox"}


async def test_a_click_on_an_item_of_the_menu_chooses_it(rig: Rig) -> None:
    tab = await open_menu(rig, "Mode: Fast")
    observation, _elements = await observed(rig, tab)
    await rig.actions.click(tab.tab_id, observation.snapshot.snapshot_id, mark_of(observation.snapshot, "Expert"))
    assert await chosen(rig, tab) == "Chosen: Expert"


async def test_the_open_list_is_not_a_layer_missing_from_the_tree(rig: Rig) -> None:
    tab = await open_menu(rig, "Select model")
    observation, _elements = await observed(rig, tab)
    assert not any(notice.startswith("layer_not_in_tree") for notice in observation.server["notices"])


async def test_what_the_page_hides_under_an_empty_root_stays_hidden(rig: Rig) -> None:
    tab = await open_menu(rig, "Select model")
    observation, elements = await observed(rig, tab)
    for name in TRAPS:
        assert name not in elements, name
        assert not any(name in line for line in observation.page_content["tree"]), name
    assert observation.server["counters"]["omitted_not_visible"] >= len(TRAPS)
