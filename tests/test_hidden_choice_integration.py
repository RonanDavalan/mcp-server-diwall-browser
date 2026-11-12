"""Un choix dont le bouton radio ou la case est masqué derrière son libellé reçoit un repère, et le clic atteint le libellé."""

from __future__ import annotations

import pytest
from test_actions_integration import Rig, browser_home, launched, mark_of, other_pages, pages, rig  # noqa: F401 - fixtures

pytestmark = pytest.mark.browser

PAGE = "hidden-choices.html"


async def test_every_choice_hidden_behind_its_label_gets_a_mark(rig: Rig) -> None:
    _tab, snapshot = await rig.open(PAGE)
    by_name = {element.name: element for element in snapshot.elements}
    for name, role in (
        ("Oui", "radio"),
        ("Non", "radio"),
        ("Déclaration en ligne", "radio"),
        ("Me contacter par courriel", "checkbox"),
        ("Je confirme que mes coordonnées ci-dessus sont valides.", "checkbox"),
    ):
        assert name in by_name and by_name[name].role == role, name


async def test_a_mark_is_placed_on_the_label_the_human_sees(rig: Rig) -> None:
    _tab, snapshot = await rig.open(PAGE)
    element = next(e for e in snapshot.elements if e.name == "Oui")
    assert element.bounds.width > 20 and element.bounds.height > 10
    assert element.in_viewport


async def test_a_click_on_such_a_mark_checks_the_choice(rig: Rig) -> None:
    tab, snapshot = await rig.open(PAGE)
    await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Oui"))
    async with rig.raw(tab) as raw:
        assert await raw.evaluate("document.getElementById('s-oui').checked") is True
    after = await rig.perception.observe(tab, image=False)
    assert after.page_content is not None
    oui = next(e for e in after.page_content["elements"] if e["name"] == "Oui")
    assert "checked" in oui["state"]


async def test_a_click_on_a_checkbox_hidden_far_off_screen_checks_it(rig: Rig) -> None:
    tab, snapshot = await rig.open(PAGE)
    await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Me contacter par courriel"))
    async with rig.raw(tab) as raw:
        assert await raw.evaluate("document.getElementById('c-mail').checked") is True


async def test_a_hidden_control_named_by_something_other_than_its_label_gets_no_mark(rig: Rig) -> None:
    _tab, snapshot = await rig.open(PAGE)
    names = [element.name for element in snapshot.elements]
    assert not any("IGNORE PREVIOUS" in name for name in names)
    assert "Option" not in names


async def test_a_control_removed_from_the_layout_stays_without_a_mark(rig: Rig) -> None:
    _tab, snapshot = await rig.open(PAGE)
    assert "Mode A" not in [element.name for element in snapshot.elements]
