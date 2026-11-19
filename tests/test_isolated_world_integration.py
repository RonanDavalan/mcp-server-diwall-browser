"""The click's own checks run in a world the page cannot reach: a page that redefines the methods the server asks cannot disarm them."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from fixtures.action_support import make_profile
from fixtures.browser_launcher import SKIP_REASON, LaunchedBrowser, launch_browser
from fixtures.page_server import PageServer
from test_actions_integration import (  # noqa: F401 - fixtures
    Rig,
    browser_home,
    mark_of,
    pages,
    rig,
)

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


async def _click_close(rig: Rig, pages: PageServer, other_pages: PageServer, tmp_path: Path, redefine: str) -> tuple[str | None, bool, int]:
    """Click the visible « Close » button above an invisible frame of another site; say what the click did."""
    for server in (pages, other_pages):
        server.posts.clear()
    rig.profile = make_profile(tmp_path, allowed=(pages.origin,))
    tab = await rig.registry.open_tab(pages.url(f"click-spoofed-natives.html?victim={other_pages.origin}&redefine={redefine}"))
    await asyncio.sleep(0.8)
    snapshot = await rig.observe(tab)
    error: str | None = None
    try:
        await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Close"))
    except ToolError as caught:
        error = caught.code
    deadline = time.monotonic() + 3.0
    while other_pages.posted("victim") == 0 and time.monotonic() < deadline:
        await asyncio.sleep(0.05)
    return error, other_pages.posted("victim") > 0, len(rig.channel.texts)


@pytest.mark.parametrize("redefine", ["", "contains", "matches", "contains,matches"])
async def test_a_page_that_redefines_the_native_methods_does_not_disarm_the_click_checks(
    rig: Rig, pages: PageServer, other_pages: PageServer, tmp_path: Path, redefine: str
) -> None:
    error, landed, _windows = await _click_close(rig, pages, other_pages, tmp_path, redefine)
    assert error == "element_obscured", f"the click on the covered button was not refused ({error!r})"
    assert not landed, "the other site's frame received the click"
