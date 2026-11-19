"""A write that leaves through a window the page opens is not held: the result says so, at the moment it happens."""

from __future__ import annotations

import asyncio
import dataclasses
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from fixtures.action_support import make_profile
from fixtures.browser_launcher import SKIP_REASON, LaunchedBrowser, launch_browser
from fixtures.page_server import PageServer
from test_actions_integration import Rig, browser_home, mark_of, pages, rig  # noqa: F401 - fixtures

from mcp_server_diwall_browser.confirm import ConfirmationDecision
from mcp_server_diwall_browser.operator_profile import Permissions
from mcp_server_diwall_browser.output import ToolError

pytestmark = pytest.mark.browser



@pytest.fixture(scope="module")
def launched(browser_home: Path) -> Iterator[LaunchedBrowser]:  # noqa: F811
    browser = launch_browser(home=str(browser_home), arguments=["--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1 , EXCLUDE 127.0.0.2"])
    if browser is None:
        pytest.skip(SKIP_REASON)
    yield browser
    browser.stop()


@pytest.fixture(scope="module")
def other_pages() -> Iterator[PageServer]:
    with PageServer(host="127.0.0.2") as server:
        yield server


@pytest.fixture(autouse=True)
def realistic_write_waits(rig: Rig) -> None:  # noqa: F811
    """The guard waits as long as it does in production for the page to go quiet: a form the page sends a moment after the click is held."""
    rig.context.write_silence_s = 0.5
    rig.context.write_max_s = 2.0


NOTICE = "ce que la page y a envoyé avant cette adoption n'a pas été retenu par la garde des envois"


@pytest.mark.parametrize("mode", ["manual", "read_only"])
async def test_a_write_through_a_window_the_page_opens_is_said_not_to_have_been_held(
    rig: Rig, pages: PageServer, other_pages: PageServer, tmp_path, mode: str  # noqa: ANN001,F811
) -> None:
    for server in (pages, other_pages):
        server.posts.clear()
    profile = make_profile(tmp_path, allowed=(pages.origin,))
    rig.profile = dataclasses.replace(profile, permissions=Permissions(mode=mode)) if mode != "manual" else profile
    rig.channel.decision = ConfirmationDecision.DENIED
    tab = await rig.registry.open_tab(pages.url(f"popup-post.html?dest={other_pages.origin}"))
    await asyncio.sleep(0.8)
    snapshot = await rig.observe(tab)
    # The same form sent in the tab itself is held: refused, nothing arrives.
    with pytest.raises(ToolError) as held:
        await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Alpha"))
    assert held.value.code in ("confirmation_denied", "permission_denied")
    await asyncio.sleep(0.5)
    assert other_pages.posted("same") == 0
    snapshot = await rig.observe(tab)
    outcome = await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Beta"))
    deadline = time.monotonic() + 5
    while other_pages.posted("popup") == 0 and time.monotonic() < deadline:
        await asyncio.sleep(0.05)
    notices = [*outcome.server["notices"], *rig.context.registry.drain_notices()]
    assert any(NOTICE in str(notice) for notice in notices), f"the result does not say the window was not held: {notices!r}"
