"""Une application d'une seule page dont le corps mesure zéro pixel et déclare ``overflow: hidden`` rend son arbre."""

from __future__ import annotations

import pytest
from test_actions_integration import Rig, browser_home, launched, other_pages, pages, rig  # noqa: F401 - fixtures

pytestmark = pytest.mark.browser

TRAPS = ("One pixel trap button", "Clip trap button", "Transparent trap button", "Invisible trap button")


async def observed(rig: Rig, page: str):  # noqa: ANN201
    tab, _snapshot = await rig.open(page)
    observation = await rig.perception.observe(tab, image=False, text_limit=10_000)
    assert observation.page_content is not None
    return observation.page_content


async def test_a_page_whose_body_has_no_height_shows_its_tree_and_marks(rig: Rig) -> None:
    content = await observed(rig, "empty-body.html")
    names = {element["name"] for element in content["elements"]}
    assert {"Question", "Ask"} <= names
    assert any("The visible sentence of the application." in line for line in content["tree"])
    assert any("The visible sentence of the application." in block for block in content["text"])
    for trap in TRAPS:
        assert trap not in names, trap
        assert not any(trap in line for line in content["tree"]), trap


async def test_a_body_that_really_clips_keeps_its_content_hidden(rig: Rig) -> None:
    content = await observed(rig, "empty-body-clipped.html")
    assert content["elements"] == []
    assert not any("visible sentence" in line for line in content["tree"])
