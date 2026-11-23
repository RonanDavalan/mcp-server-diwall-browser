"""The tabs of a personal space: which clicks the click check lets through and which it refuses, on a real browser.

The page copies the structure of the tab list of a personal space: tabs with a label inside, a sticky banner, a
pseudo-element over a tab, a tab role carried by a label inside a link. The page says which tab its handler selected.
"""

from __future__ import annotations

import pytest
from test_actions_integration import Rig, browser_home, launched, other_pages, pages, rig  # noqa: F401 - fixtures

from mcp_server_diwall_browser.output import ToolError
from mcp_server_diwall_browser.perception import Snapshot

pytestmark = pytest.mark.browser

PAGE = "tabs-personal-space.html"


def mark_of(snapshot: Snapshot, name: str) -> int:
    """The mark of the element with the role tab and that name: a link around the label may carry the same name."""
    [mark] = [element.mark for element in snapshot.elements if element.role == "tab" and element.name == name]
    return mark


async def selected(rig: Rig, tab: object) -> str:
    async with rig.raw(tab) as raw:  # type: ignore[arg-type]
        return await raw.evaluate("document.getElementById('selected').textContent")  # type: ignore[no-any-return]


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Plain tab", "t-plain"),
        ("Item tab", "t-li"),
        ("Own pseudo tab", "t-own"),
        ("Passive label tab", "t-passive-mark"),
        ("Passive div tab", "t-passive-div-mark"),
        ("Passive i tab", "t-passive-i-mark"),
        ("Passive strong tab", "t-passive-strong-mark"),
    ],
)
async def test_the_tab_the_human_sees_receives_the_click(rig: Rig, name: str, expected: str) -> None:
    tab, snapshot = await rig.open(PAGE)
    await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, name))
    assert await selected(rig, tab) == expected


@pytest.mark.parametrize(
    ("name", "touched"),
    [
        ("Holder pseudo tab", {"tag": None, "pseudo": "after"}),
        ("Renamed label tab", {"tag": "a", "pseudo": None}),
        ("Sibling label tab", {"tag": "span", "pseudo": None}),
    ],
)
async def test_a_tab_covered_by_another_node_is_refused_and_nothing_is_selected(rig: Rig, name: str, touched: dict[str, str | None]) -> None:
    tab, snapshot = await rig.open(PAGE)
    with pytest.raises(ToolError) as caught:
        await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, name))
    assert caught.value.code == "element_obscured" and caught.value.extra_server["touched"] == touched
    assert await selected(rig, tab) == "none"


async def test_a_tab_under_the_sticky_banner_is_refused_and_nothing_is_selected(rig: Rig) -> None:
    tab, _first = await rig.open(PAGE)
    async with rig.raw(tab) as raw:
        await raw.evaluate("window.scrollTo(0, 60)")
    snapshot = await rig.observe(tab)
    with pytest.raises(ToolError) as caught:
        await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Plain tab"))
    assert caught.value.code == "element_obscured" and caught.value.extra_server["touched"] == {"tag": "header", "pseudo": None}
    assert await selected(rig, tab) == "none"


async def test_enter_on_the_mark_of_a_refused_tab_opens_it(rig: Rig) -> None:
    tab, snapshot = await rig.open(PAGE)
    await rig.actions.press_key(tab.tab_id, "Enter", snapshot_id=snapshot.snapshot_id, mark=mark_of(snapshot, "Sibling label tab"))
    assert await selected(rig, tab) == "t-wrap-mark"
