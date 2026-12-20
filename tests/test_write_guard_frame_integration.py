"""A write that leaves a frame of another site, in another process, is seen by the guard as the writes of the page are."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from pathlib import Path

import pytest
from fixtures.browser_launcher import SKIP_REASON, LaunchedBrowser, launch_browser
from fixtures.page_server import PageServer
from test_actions_integration import (  # noqa: F401 - fixtures
    Rig,
    browser_home,
    mark_of,
    pages,
    rig,
)

from mcp_server_diwall_browser.actions import ActionOutcome
from mcp_server_diwall_browser.confirm import ConfirmationDecision
from mcp_server_diwall_browser.output import ToolError

pytestmark = pytest.mark.browser


@pytest.fixture(scope="module")
def launched(browser_home: Path) -> Iterator[LaunchedBrowser]:  # noqa: F811
    """A browser that also reaches 127.0.0.2: a second site, in another process, as a real third-party frame is."""
    browser = launch_browser(home=str(browser_home), arguments=["--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1 , EXCLUDE 127.0.0.2"])
    if browser is None:
        pytest.skip(SKIP_REASON)
    yield browser
    browser.stop()


@pytest.fixture(scope="module")
def other_pages() -> Iterator[PageServer]:  # noqa: F811
    with PageServer(host="127.0.0.2") as server:
        yield server


async def _click_continue(rig: Rig, pages: PageServer, other_pages: PageServer, button: str = "Continuer") -> object:  # noqa: F811
    address = pages.url(f"write-by-frame-main.html?frame={other_pages.url('write-by-frame-content.html')}")
    tab = await rig.registry.open_tab(address)
    await asyncio.sleep(0.6)
    snapshot = await rig.observe(tab)
    return await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, button), intent="test")


async def test_a_write_sent_by_a_frame_of_another_site_asks_and_a_refusal_leaves_nothing_received(
    rig: Rig, pages: PageServer, other_pages: PageServer  # noqa: F811
) -> None:
    rig.channel.decision = ConfirmationDecision.DENIED
    with pytest.raises(ToolError) as caught:
        await _click_continue(rig, pages, other_pages)
    assert caught.value.code == "confirmation_denied"
    await asyncio.sleep(0.8)
    assert len(rig.channel.texts) == 1
    assert other_pages.posted("by-frame") == 0


async def test_a_granted_write_of_a_frame_of_another_site_leaves_once_and_the_result_says_so(
    rig: Rig, pages: PageServer, other_pages: PageServer  # noqa: F811
) -> None:
    outcome = await _click_continue(rig, pages, other_pages)
    assert isinstance(outcome, ActionOutcome)
    await asyncio.sleep(0.8)
    assert len(rig.channel.texts) == 1
    assert other_pages.posted("by-frame") == 1
    gate = {**outcome.gate, **outcome.permission}
    assert "write_detected" in gate["signals"] and gate["writes"] == 1


@pytest.mark.parametrize(("decision", "received"), [(ConfirmationDecision.DENIED, 0), (ConfirmationDecision.GRANTED, 1)])
async def test_a_frame_of_another_site_that_sends_once_a_dialog_is_accepted_is_held_too(
    rig: Rig, pages: PageServer, other_pages: PageServer, decision: ConfirmationDecision, received: int  # noqa: F811
) -> None:
    before = other_pages.posted("by-frame")
    await _click_continue(rig, pages, other_pages, "Envoyer après question")
    tab = next(iter(rig.registry._tabs.values()))
    assert tab.dialog is not None
    rig.channel.texts.clear()
    rig.channel.decision = decision
    if received:
        outcome = await rig.actions.handle_dialog(tab.tab_id, True, intent="test")
        # La fenêtre de la question couvre l'envoi : ce qui montre que le cadre a été tenu, c'est que la garde l'a compté.
        gate = {**outcome.gate, **outcome.permission}
        assert "write_detected" in gate["signals"] and gate["writes"] == 1
    else:
        with pytest.raises(ToolError):
            await rig.actions.handle_dialog(tab.tab_id, True, intent="test")
    await asyncio.sleep(0.8)
    assert len(rig.channel.texts) == 1
    assert other_pages.posted("by-frame") - before == received
