"""La garde des envois après qu'une fenêtre ouverte par la page a été adoptée : l'onglet d'origine garde ses écritures retenues."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from dataclasses import replace

import pytest
from fixtures.page_server import PageServer
from test_actions_integration import Rig, browser_home, launched, mark_of, other_pages, pages, rig  # noqa: F401

from mcp_server_diwall_browser import permissions
from mcp_server_diwall_browser.confirm import ConfirmationDecision
from mcp_server_diwall_browser.operator_profile import Permissions
from mcp_server_diwall_browser.output import ToolError

pytestmark = pytest.mark.browser

PAGE = "writes-window.html"
OPENERS = ["Lire dans un nouvel onglet", "Ouvrir la fenêtre d'aide"]


@pytest.fixture(scope="module")
def third_pages() -> Iterator[PageServer]:
    with PageServer() as server:
        yield server


@pytest.fixture(autouse=True)
def realistic_waits(rig: Rig, other_pages: PageServer, third_pages: PageServer) -> None:  # noqa: F811
    rig.context.write_silence_s = 0.5
    rig.context.write_max_s = 2.0
    rig.context.settle_start_s = 0.5
    rig.pages.posts.clear()
    other_pages.posts.clear()
    third_pages.posts.clear()
    profile = replace(rig.profile, permissions=Permissions(mode="manual"))
    rig.profile = profile
    permissions.acknowledge(rig.volume, profile.permissions, profile.confirm_each_change, channel="setup")


async def open_window(rig: Rig, opener: str, third: PageServer | None = None):  # noqa: ANN201, F811
    """Ouvre la page, fait ouvrir une fenêtre par elle, et rend l'onglet d'origine avec une observation neuve."""
    url = rig.pages.url(PAGE) + (f"?b={third.origin}" if third is not None else "")
    tab = await rig.registry.open_tab(url)
    snapshot = await rig.observe(tab)
    await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, opener), intent="open a window")
    await rig.registry.wait_adoptions(10)
    assert any(info.adopted for info in await rig.registry.list_tabs()), "the window was not adopted"
    return tab, await rig.observe(tab)


async def received(server: PageServer, delay: float = 0.6) -> list[str]:
    await asyncio.sleep(delay)
    return [path for path, _body in server.posts]


@pytest.mark.parametrize("opener", OPENERS)
@pytest.mark.parametrize("button", ["Continuer", "Envoyer le formulaire"])
async def test_a_write_after_an_adopted_window_still_asks_and_a_refusal_leaves_nothing_received(rig: Rig, opener: str, button: str) -> None:  # noqa: F811
    tab, snapshot = await open_window(rig, opener)
    rig.channel.decision = ConfirmationDecision.DENIED
    with pytest.raises(ToolError) as caught:
        await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, button), intent="test")
    assert caught.value.code == "confirmation_denied"
    assert len(rig.channel.texts) == 1
    assert await received(rig.pages) == []


@pytest.mark.parametrize("opener", OPENERS)
async def test_a_form_for_an_unlisted_site_after_an_adopted_window_asks_in_every_mode(
    rig: Rig, other_pages: PageServer, third_pages: PageServer, opener: str  # noqa: F811
) -> None:
    tab, snapshot = await open_window(rig, opener, third_pages)
    rig.channel.decision = ConfirmationDecision.DENIED
    with pytest.raises(ToolError) as caught:
        await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Envoyer ailleurs le formulaire"), intent="test")
    assert caught.value.code == "confirmation_denied"
    assert await received(third_pages) == []
