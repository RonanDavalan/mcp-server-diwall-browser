"""One gesture at a time in a tab: a second gesture cannot lift the hold of the write the first one waits to decide."""

from __future__ import annotations

import asyncio

import pytest
from fixtures.page_server import PageServer
from test_actions_integration import (  # noqa: F401 - fixtures
    Rig,
    browser_home,
    launched,
    mark_of,
    other_pages,
    pages,
    rig,
)

from mcp_server_diwall_browser.confirm import ConfirmationDecision
from mcp_server_diwall_browser.output import ToolError

pytestmark = pytest.mark.browser


@pytest.fixture(autouse=True)
def realistic_write_waits(rig: Rig) -> None:  # noqa: F811
    """The guard waits as long as it does in production for the page to go quiet: a form the page sends a moment after the click is held."""
    rig.context.write_silence_s = 0.5
    rig.context.write_max_s = 2.0


async def test_a_second_gesture_in_the_tab_is_refused_at_once_and_the_write_of_the_first_stays_held(rig: Rig, pages: PageServer) -> None:
    pages.posts.clear()
    tab, snapshot = await rig.open("two-buttons-one-write.html")
    window_open, answer = asyncio.Event(), asyncio.Event()

    async def operator() -> None:
        window_open.set()
        await answer.wait()

    rig.channel.on_ask = operator
    rig.channel.decision = ConfirmationDecision.DENIED
    first = asyncio.create_task(rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Send the order")))
    await asyncio.wait_for(window_open.wait(), 10)
    assert pages.posted("held") == 0
    with pytest.raises(ToolError) as second:
        await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Other button"))
    assert second.value.code == "gesture_in_progress"
    await asyncio.sleep(1.0)
    assert pages.posted("held") == 0, "the write left while the window still waited for the operator"
    answer.set()
    with pytest.raises(ToolError) as denied:
        await first
    assert denied.value.code == "confirmation_denied"
    await asyncio.sleep(0.5)
    assert pages.posted("held") == 0


async def test_the_tab_is_free_again_once_the_gesture_has_ended(rig: Rig, pages: PageServer) -> None:
    tab, snapshot = await rig.open("two-buttons-one-write.html")
    rig.channel.decision = ConfirmationDecision.DENIED
    with pytest.raises(ToolError) as denied:
        await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Send the order"))
    assert denied.value.code == "confirmation_denied"
    await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Other button"))
