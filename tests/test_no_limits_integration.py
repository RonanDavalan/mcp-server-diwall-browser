"""A new installation on a real browser: nothing is cut, and a call that has no end stops when it is abandoned.

Every file and page is synthetic.
"""

from __future__ import annotations

import asyncio
import dataclasses
import functools
import threading
from collections.abc import Iterator
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest
from fixtures.action_support import make_profile
from fixtures.page_server import _QuietHandler
from test_actions_integration import (  # noqa: F401 - fixtures
    Rig,
    browser_home,
    launched,
    mark_of,
    other_pages,
    pages,
    rig,
)
from test_upload_integration import depot, files_of  # noqa: F401 - depot is a fixture

from mcp_server_diwall_browser import bounds
from mcp_server_diwall_browser.operator_profile import Limits
from mcp_server_diwall_browser.setup import NEW_PROFILE_SETTINGS

pytestmark = pytest.mark.browser

MIB = 1024 * 1024
STREAM_MIB = 110
PAGES = Path(__file__).resolve().parent / "fixtures" / "pages"


@pytest.fixture(autouse=True)
def _forget_bounds():
    yield
    bounds.use(None)


def open_limits(rig: Rig, **lifted: int) -> None:
    limits = Limits(**{**NEW_PROFILE_SETTINGS["limits"], **lifted})
    rig.profile = dataclasses.replace(rig.profile, limits=limits)
    bounds.use(limits)


class _Handler(_QuietHandler):
    def do_GET(self) -> None:  # noqa: N802
        if self.path.startswith("/stream.bin"):
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition", 'attachment; filename="big.bin"')
            self.send_header("Content-Length", str(STREAM_MIB * MIB))
            self.end_headers()
            for _ in range(STREAM_MIB):
                self.wfile.write(b"x" * MIB)
            return
        super().do_GET()


@pytest.fixture(scope="module")
def stream_site() -> Iterator[str]:
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Handler, directory=str(PAGES)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


async def test_a_file_of_more_than_ten_mebibytes_is_sent(rig: Rig, depot: Path) -> None:  # noqa: F811
    open_limits(rig)
    content = b"y" * (11 * MIB)
    (depot / "big.pdf").write_bytes(content)
    tab, snapshot = await rig.open("upload-visible.html")
    await rig.actions.upload_file(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Résumé"), "big.pdf")
    assert await files_of(rig, tab) == [["big.pdf", len(content)]]
    again = await rig.observe(tab)
    await rig.actions.click(tab.tab_id, again.snapshot_id, mark_of(again, "Send application"))
    for _ in range(100):
        if rig.pages.received:
            break
        await asyncio.sleep(0.1)
    assert rig.pages.received[-1] == ("big.pdf", content)


async def test_a_download_of_more_than_a_hundred_mebibytes_arrives_whole(rig: Rig, stream_site: str) -> None:  # noqa: F811
    rig.profile = make_profile(rig.paths.project.parent, allowed=(stream_site,))
    open_limits(rig)
    tab = await rig.registry.open_tab(f"{stream_site}/download-stream.html")
    await asyncio.sleep(0.8)
    snapshot = await rig.observe(tab)
    await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Télécharger la facture"))
    downloads = rig.paths.project / "downloads"
    biggest = 0
    for _ in range(300):
        biggest = max((p.stat().st_size for p in downloads.rglob("*") if p.is_file()), default=0)
        if biggest == STREAM_MIB * MIB:
            break
        await asyncio.sleep(0.2)
    assert biggest == STREAM_MIB * MIB


async def test_the_image_of_a_wide_page_keeps_its_width(rig: Rig) -> None:  # noqa: F811
    open_limits(rig)
    tab, _ = await rig.open("long.html")
    async with rig.raw(tab) as raw:
        await raw.call("Emulation.setDeviceMetricsOverride", {"width": 2000, "height": 900, "deviceScaleFactor": 1, "mobile": False})
        observation = await rig.perception.observe(tab, image=True)
    # La page dessine sa barre de défilement dans les 2000 px demandés : l'image porte la vue entière, sans réduction.
    assert observation.server["image"]["width"] == observation.server["viewport"]["width"] > 1600
    assert observation.server["image"]["scale"] == 1


async def position(rig: Rig, tab) -> list[float]:  # type: ignore[no-untyped-def]
    async with rig.raw(tab) as raw:
        return await raw.evaluate("[scrollY, innerHeight, document.body.scrollHeight]")  # type: ignore[no-any-return]


async def test_scroll_goes_down_to_the_bottom_of_a_very_long_page(rig: Rig) -> None:  # noqa: F811
    open_limits(rig, max_scroll_steps=0)
    tab, _ = await rig.open("long.html")
    async with rig.raw(tab) as raw:
        await raw.evaluate("document.body.insertAdjacentHTML('beforeend', '<div style=\"height:300000px\"></div>')")
    await rig.actions.scroll(tab.tab_id, to="bottom")
    y, view, total = await position(rig, tab)
    assert y + view >= total - 2


@pytest.mark.parametrize("call", ["scroll", "save_page"])
async def test_an_abandoned_call_on_an_endless_page_stops_scrolling(rig: Rig, call: str) -> None:  # noqa: F811
    open_limits(rig, max_scroll_steps=0, save_page_max_steps=0)
    tab, _ = await rig.open("endless.html")
    work = rig.actions.scroll(tab.tab_id, to="bottom") if call == "scroll" else rig.actions.save_page(tab.tab_id, "endless")
    task = asyncio.create_task(work)
    await asyncio.sleep(12)
    assert not task.done(), "a page without an end is followed until the call is abandoned"
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    await asyncio.sleep(1)
    before = await position(rig, tab)
    await asyncio.sleep(3)
    assert await position(rig, tab) == before


async def test_a_page_nested_deeper_than_three_hundred_levels_is_read_and_saved_whole(rig: Rig) -> None:  # noqa: F811
    open_limits(rig)
    tab, _ = await rig.open("deep.html")
    assert any("At the very bottom" in line for line in await rig.tree(tab))
    outcome = await rig.actions.save_page(tab.tab_id, "deep")
    saved = next((rig.paths.project / "pages").rglob("deep.md")).read_text()
    assert "At the very bottom" in saved and outcome.server["complete"]
