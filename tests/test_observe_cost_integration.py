"""Ce qu'une observation ne répète pas, dans un vrai navigateur : le double d'un contrôle, un brouillon long, et le filtre par rôle."""

from __future__ import annotations

import pytest
from test_actions_integration import Rig, browser_home, launched, other_pages, pages, rig  # noqa: F401 - fixtures

pytestmark = pytest.mark.browser

PAGE = "observe-cost.html"
SENTENCE = "A sentence of a long draft that is given once."


async def observed(rig: Rig, **kwargs):  # noqa: ANN003, ANN201
    tab, _snapshot = await rig.open(PAGE)
    observation = await rig.perception.observe(tab, image=False, **kwargs)
    assert observation.page_content is not None
    return observation


async def test_the_wrapper_of_a_single_button_has_no_mark_of_its_own(rig: Rig) -> None:
    elements = (await observed(rig)).page_content["elements"]
    assert [e["name"] for e in elements if e["role"] == "button"] == ["Open the article", "Send"]
    assert not any(e["role"] == "generic" for e in elements)


async def test_a_long_draft_is_in_its_value_and_not_again_in_the_tree(rig: Rig) -> None:
    content = (await observed(rig)).page_content
    (draft,) = [e for e in content["elements"] if e["name"] == "Message"]
    assert draft["value"].count(SENTENCE) == 60
    assert draft["value_length"] == len(draft["value"])
    assert not any(SENTENCE in line for line in content["tree"])


async def test_the_role_filter_finds_the_field_that_has_no_name(rig: Rig) -> None:
    observation = await observed(rig, role="textbox")
    assert [(e["role"], e["name"]) for e in observation.page_content["elements"]] == [("textbox", "Message"), ("textbox", "")]
    assert not any('"Send"' in line for line in observation.page_content["tree"])
    assert observation.server["counters"]["lines_after_filter"] < observation.server["counters"]["lines_before_filter"]
