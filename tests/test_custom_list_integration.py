"""L'option choisie d'une liste personnalisée est lue ; une zone de texte visible sans repère est comptée."""

from __future__ import annotations

import pytest
from test_actions_integration import Rig, browser_home, launched, other_pages, pages, rig  # noqa: F401 - fixtures

pytestmark = pytest.mark.browser


async def values(rig: Rig, page: str) -> tuple[dict[str, str], object]:
    tab = await rig.registry.open_tab(rig.pages.url(page))
    observation = await rig.perception.observe(tab, image=False)
    assert observation.page_content is not None
    return {e["name"]: e["value"] for e in observation.page_content["elements"]}, observation


async def test_the_chosen_option_of_a_closed_list_is_the_value(rig: Rig) -> None:
    by_name, _observation = await values(rig, "custom-list.html")
    assert by_name["Piste (liste fermée, option retenue)"] == "Main Track"


async def test_the_other_constructions_keep_their_value(rig: Rig) -> None:
    by_name, _observation = await values(rig, "custom-list.html")
    assert by_name["Main Track"] == "Main Track"
    assert by_name["Piste (bouton)"] == "Lightning Talks"


async def test_a_visible_text_area_without_a_mark_is_counted_and_said(rig: Rig) -> None:
    _by_name, observation = await values(rig, "text-areas.html")
    assert observation.server["counters"]["text_areas_unmarked"] == 2
    assert any(notice.startswith("text_area_unmarked") for notice in observation.server["notices"])


async def test_a_page_whose_text_areas_are_all_marked_has_no_counter(rig: Rig) -> None:
    _by_name, observation = await values(rig, "fields.html")
    assert "text_areas_unmarked" not in observation.server["counters"]
