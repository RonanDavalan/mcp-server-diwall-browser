"""Une grille de vignettes : le conteneur cliquable d'une image a un repère qui porte le nom de l'image ou du lien."""

from __future__ import annotations

import pytest
from test_actions_integration import Rig, browser_home, launched, other_pages, pages, rig  # noqa: F401 - fixtures

pytestmark = pytest.mark.browser


async def test_measure(rig: Rig) -> None:
    tab, snapshot = await rig.open("thumbnail-grid.html")
    for element in snapshot.elements:
        print("MARK", element.mark, element.role, repr(element.name), element.public.get("clickable_generic"), element.tag)
    assert False
