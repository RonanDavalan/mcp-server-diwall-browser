"""La touche Entrée sur un lien le suit comme le clic : vingt fois sur vingt, avec les mêmes fenêtres.

La page ``library-route.html`` porte quatre liens : l'un mène à une autre page, deux chargent leur route par six écritures vers un
autre serveur de pages (l'un attend la réponse un moment) et le dernier est redessiné par la page quand il prend le focus, comme une
liste qui se refait quand une ligne est atteinte.

Le redessin ne court pas contre la machine : la page le doit dès le focus et le joue dès que la touche ou le clic a agi, ou à
l'instant que l'essai choisit. Ce qui le fait
perdre ou gagner contre la touche est le nombre d'échanges entre le focus et elle : un seul, la vérification du focus, partie sans
attendre la réponse du focus. Ce nombre et cet ordre sont relevés à chaque lien suivi ; le temps d'un aller-retour appartient à la
machine.
"""

from __future__ import annotations

import asyncio
from dataclasses import replace

import pytest
from fixtures.cdp_calls import around_every_call
from test_actions_integration import Rig, browser_home, launched, mark_of, other_pages, pages, rig  # noqa: F401 - fixtures

from mcp_server_diwall_browser import permissions
from mcp_server_diwall_browser.operator_profile import Permissions
from mcp_server_diwall_browser.output import ToolError

pytestmark = pytest.mark.browser

LINKS = {
    "plain": "Plain conversation",
    "route": "Routed conversation",
    "slow": "Slow routed conversation",
    "redrawn": "Redrawn conversation",
}
REDRAW = "hold"


@pytest.fixture(autouse=True)
def realistic_waits(rig: Rig) -> None:  # noqa: F811
    rig.context.write_silence_s = 0.5
    rig.context.write_max_s = 3.0
    rig.context.settle_start_s = 0.5
    rig.pages.posts.clear()
    profile = replace(rig.profile, permissions=Permissions(mode="manual"))
    rig.profile = profile
    permissions.acknowledge(rig.volume, profile.permissions, profile.confirm_each_change, channel="setup")


async def follows(rig: Rig, tab) -> bool:  # noqa: ANN001, F811
    async with rig.raw(tab) as raw:
        for _ in range(40):
            if await raw.evaluate("!!document.getElementById('conversation')"):
                return True
            await asyncio.sleep(0.1)
    return False


async def open_link(rig: Rig, other_pages, link: str, gesture: str) -> tuple[bool, int]:  # noqa: ANN001, F811
    """Ouvre le lien par ``gesture`` sur une page neuve : (la page suit, nombre de fenêtres posées)."""
    tab = await rig.registry.open_tab(rig.pages.url(f"library-route.html?rr={REDRAW}&b={other_pages.origin}"))
    snapshot = await rig.observe(tab)
    asked = len(rig.channel.texts)
    mark = mark_of(snapshot, LINKS[link])
    if gesture == "click":
        await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark)
    else:
        await rig.actions.press_key(tab.tab_id, "Enter", snapshot_id=snapshot.snapshot_id, mark=mark)
    result = await follows(rig, tab), len(rig.channel.texts) - asked
    if link == "redrawn" and result[0]:
        async with rig.raw(tab) as raw:
            assert await raw.evaluate("window.__due()") == 0, "the redraw that the page owed was never played"
    await rig.registry.close_tab(tab.tab_id)
    return result


@pytest.mark.parametrize(("link", "repeats"), [("route", 20), ("redrawn", 20), ("plain", 3), ("slow", 3)])
async def test_enter_on_a_link_follows_it_every_time(rig: Rig, other_pages, monkeypatch, link: str, repeats: int) -> None:  # noqa: ANN001, F811
    between: list[list[str]] = []
    listening = False

    async def count(method: str, script: str | None) -> None:
        nonlocal listening
        if method == "DOM.focus":
            between.append([])
            listening = True
        elif method == "Input.dispatchKeyEvent":
            listening = False
        elif listening:
            between[-1].append(script or method)

    async def answered(method: str, script: str | None) -> None:
        if method == "DOM.focus" and listening:
            between[-1].append("DOM.focus answered")

    around_every_call(rig, monkeypatch, before=count, after=answered)
    outcomes = [await open_link(rig, other_pages, link, "enter") for _ in range(repeats)]
    assert [followed for followed, _windows in outcomes] == [True] * repeats
    # La vérification part avant la réponse du focus, et rien d'autre ne précède la touche : un seul aller-retour.
    assert between == [["focus_inside", "DOM.focus answered"]] * repeats, "more than one round trip lies between the focus and the key"


async def test_a_link_redrawn_before_the_key_arrives_is_refused_and_nothing_is_followed(rig: Rig, other_pages, monkeypatch) -> None:  # noqa: ANN001, F811
    """La page gagne la course, à coup sûr : la touche ne part vers rien d'autre."""
    tab = await rig.registry.open_tab(rig.pages.url(f"library-route.html?rr={REDRAW}&b={other_pages.origin}"))
    snapshot = await rig.observe(tab)
    redrawn: list[bool] = []
    async with rig.raw(tab) as raw:

        async def redraw(method: str, script: str | None) -> None:
            if script == "focus_inside":
                redrawn.append(await raw.evaluate("window.__redraw()"))

        around_every_call(rig, monkeypatch, after=redraw)
        with pytest.raises(ToolError) as caught:
            await rig.actions.press_key(tab.tab_id, "Enter", snapshot_id=snapshot.snapshot_id, mark=mark_of(snapshot, LINKS["redrawn"]))
        assert redrawn == [True]
        assert caught.value.code == "element_obscured"
        assert await raw.evaluate("[location.pathname.endsWith('library-route.html'), !!document.getElementById('conversation')]") == [True, False]


@pytest.mark.parametrize("listed", [True, False], ids=["site listed", "site not listed"])
@pytest.mark.parametrize("link", ["plain", "route"])
async def test_enter_on_a_link_asks_as_many_windows_as_the_click(rig: Rig, other_pages, link: str, listed: bool) -> None:  # noqa: ANN001, F811
    if not listed:
        rig.profile = replace(rig.profile, allowed_origins=rig.profile.allowed_origins[:1])
    clicked = [await open_link(rig, other_pages, link, "click") for _ in range(3)]
    pressed = [await open_link(rig, other_pages, link, "enter") for _ in range(3)]
    assert [windows for _followed, windows in pressed] == [windows for _followed, windows in clicked]
    assert all(followed for followed, _windows in clicked + pressed)
