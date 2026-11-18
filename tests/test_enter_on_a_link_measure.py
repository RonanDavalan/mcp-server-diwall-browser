"""Mesure : Entrée sur un lien suit-il comme le clic, vingt fois de suite, pour chaque forme de lien."""

from __future__ import annotations

import asyncio
from dataclasses import replace

import pytest
from test_actions_integration import Rig, browser_home, launched, mark_of, other_pages, pages, rig  # noqa: F401

from mcp_server_diwall_browser import permissions
from mcp_server_diwall_browser.operator_profile import Permissions

pytestmark = pytest.mark.browser
REPEATS = 20


@pytest.fixture(autouse=True)
def realistic_waits(rig: Rig) -> None:  # noqa: F811
    rig.context.write_silence_s = 0.5
    rig.context.write_max_s = 3.0
    rig.context.settle_start_s = 0.5
    rig.pages.posts.clear()
    profile = replace(rig.profile, permissions=Permissions(mode="manual"))
    rig.profile = profile
    permissions.acknowledge(rig.volume, profile.permissions, profile.confirm_each_change, channel="setup")


async def follows(rig: Rig, tab, expected: str) -> bool:  # noqa: ANN001, F811
    async with rig.raw(tab) as raw:
        for _ in range(40):
            if await raw.evaluate(f"!!document.getElementById('conversation')"):
                return True
            await asyncio.sleep(0.1)
    return False


@pytest.mark.parametrize("listed", [True, False], ids=["site listed", "site not listed"])
@pytest.mark.parametrize("link", ["plain", "route", "slow"])
@pytest.mark.parametrize("gesture", ["click", "enter"])
async def test_measure(rig: Rig, other_pages, gesture: str, link: str, listed: bool) -> None:  # noqa: ANN001, F811
    if not listed:
        rig.profile = replace(rig.profile, allowed_origins=rig.profile.allowed_origins[:1])
    names = {"plain": "Plain conversation", "route": "Routed conversation", "slow": "Slow routed conversation"}
    done = 0
    windows = 0
    errors: list[str] = []
    for _ in range(REPEATS):
        tab = await rig.registry.open_tab(rig.pages.url(f"library-route.html?b={other_pages.origin}"))
        snapshot = await rig.observe(tab)
        before = len(rig.channel.texts)
        try:
            mark = mark_of(snapshot, names[link])
            if gesture == "click":
                await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark)
            else:
                await rig.actions.press_key(tab.tab_id, "Enter", snapshot_id=snapshot.snapshot_id, mark=mark)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{type(exc).__name__}:{getattr(exc, 'code', '')}")
        windows += len(rig.channel.texts) - before
        done += await follows(rig, tab, "Conversation B" if link == "plain" else "Conversation opened")
        await rig.registry.close_tab(tab.tab_id)
    print(f"\nMESURE {gesture:5} {link:5} listed={listed}: suit {done}/{REPEATS}, fenêtres {windows}, erreurs {errors}")
