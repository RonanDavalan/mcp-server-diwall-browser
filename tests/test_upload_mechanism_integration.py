"""What the browser does with a file posted on a field, measured with raw protocol calls on local pages.

These measures are the facts the choice of the mechanism of upload_file rests on: a file field takes the file by
DOM.setFileInputFiles; a control that opens the file chooser is answered through Page.setInterceptFileChooserDialog and
Page.fileChooserOpened, which names the field; the browser reads the file when it is used, not when it is posted.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from pathlib import Path

import pytest
from fixtures.page_server import PageServer
from fixtures.raw_cdp import RawError, RawSession
from test_actions_integration import browser_home, launched, pages  # noqa: F401 - fixtures
from websockets.asyncio.client import connect

pytestmark = pytest.mark.browser

CONTENT = b"A" * 1000


async def open_page(launched, pages: PageServer, name: str) -> RawSession:  # type: ignore[no-untyped-def]
    ws_url = launched.version_info["webSocketDebuggerUrl"]
    async with connect(ws_url, proxy=None) as socket:
        await socket.send(json.dumps({"id": 1, "method": "Target.createTarget", "params": {"url": pages.url(name)}}))
        target = json.loads(await socket.recv())["result"]["targetId"]
    raw = RawSession(ws_url, target)
    await raw.__aenter__()
    await raw.call("Page.enable")
    await raw.call("DOM.enable")
    async with asyncio.timeout(15):
        while await raw.evaluate(f"document.readyState === 'complete' && document.URL === {json.dumps(pages.url(name))}") is not True:
            await asyncio.sleep(0.05)
    return raw


async def count(raw: RawSession, selector: str = "count") -> str:
    return await raw.evaluate(f"document.getElementById('{selector}').textContent")  # type: ignore[no-any-return]


@pytest.fixture
def file(tmp_path: Path) -> Path:
    path = tmp_path / "cv.txt"
    path.write_bytes(CONTENT)
    return path


async def test_a_visible_file_field_takes_the_file_by_its_node(launched, pages: PageServer, file: Path) -> None:  # type: ignore[no-untyped-def]
    raw = await open_page(launched, pages, "upload-visible.html")
    try:
        await raw.call("DOM.setFileInputFiles", {"files": [str(file)], "backendNodeId": await raw.backend_id("#file")})
        assert await count(raw) == "1 files"
    finally:
        await raw.__aexit__(None, None, None)


async def test_a_hidden_field_and_a_label_are_reached_through_the_file_chooser_that_names_the_field(launched, pages: PageServer, file: Path) -> None:  # type: ignore[no-untyped-def]
    raw = await open_page(launched, pages, "upload-hidden.html")
    try:
        await raw.call("Page.setInterceptFileChooserDialog", {"enabled": True})
        await raw.evaluate("document.getElementById('pick').click()", gesture=True)
        opened = await raw.wait_event("Page.fileChooserOpened", 3)
        assert opened is not None and opened["mode"] == "selectSingle" and isinstance(opened["backendNodeId"], int)
        await raw.call("DOM.setFileInputFiles", {"files": [str(file)], "backendNodeId": opened["backendNodeId"]})
        assert await count(raw) == "1 files"
        await raw.evaluate("document.getElementById('styled').click()", gesture=True)
        label = await raw.wait_event("Page.fileChooserOpened", 3)
        assert label is not None and label["backendNodeId"] != opened["backendNodeId"]
        assert label["backendNodeId"] == await raw.backend_id("#file2")
    finally:
        await raw.__aexit__(None, None, None)


async def test_a_button_that_opens_no_file_chooser_gives_no_event_and_a_removed_interception_gives_none_either(launched, pages: PageServer) -> None:  # type: ignore[no-untyped-def]
    raw = await open_page(launched, pages, "upload-hidden.html")
    try:
        await raw.call("Page.setInterceptFileChooserDialog", {"enabled": True})
        await raw.evaluate("document.getElementById('plain').click()", gesture=True)
        assert await raw.wait_event("Page.fileChooserOpened", 1) is None
        assert await raw.evaluate("document.getElementById('log').textContent") == "plain clicked"
        await raw.call("Page.setInterceptFileChooserDialog", {"enabled": False})
        await raw.evaluate("document.getElementById('pick').click()", gesture=True)
        assert await raw.wait_event("Page.fileChooserOpened", 1) is None
    finally:
        await raw.__aexit__(None, None, None)


async def test_the_browser_reads_the_file_when_the_form_is_sent_and_not_when_it_is_posted(launched, pages: PageServer, file: Path) -> None:  # type: ignore[no-untyped-def]
    raw = await open_page(launched, pages, "upload-visible.html")
    pages.received.clear()
    try:
        await raw.call("DOM.setFileInputFiles", {"files": [str(file)], "backendNodeId": await raw.backend_id("#file")})
        grown = CONTENT + b"B" * 500
        file.write_bytes(grown)
        await raw.evaluate("document.getElementById('send').click()", gesture=True)
        for _ in range(40):
            if pages.received:
                break
            await asyncio.sleep(0.1)
        [(name, received)] = [item for item in pages.received if item is not None]
        assert name == "cv.txt" and received == grown and hashlib.sha256(received).digest() != hashlib.sha256(CONTENT).digest()
    finally:
        await raw.__aexit__(None, None, None)


async def test_a_script_that_reads_a_file_changed_in_size_after_the_post_is_refused_by_the_browser(launched, pages: PageServer, file: Path) -> None:  # type: ignore[no-untyped-def]
    raw = await open_page(launched, pages, "upload-multiple.html")
    try:
        await raw.call("DOM.setFileInputFiles", {"files": [str(file)], "backendNodeId": await raw.backend_id("#file")})
        # The browser takes its view of the file a few instants after the post: a change written at once is read as it
        # is (2 times in 40 on Chrome 158), so the size is read first to have the view taken before the change.
        assert await raw.evaluate("document.getElementById('file').files[0].size") == len(CONTENT)
        file.write_bytes(b"C" * 3000)
        await raw.evaluate("document.getElementById('read').click()", gesture=True)
        for _ in range(60):
            if await raw.evaluate("document.getElementById('content').textContent") != "not read":
                break
            await asyncio.sleep(0.05)
        assert await raw.evaluate("document.getElementById('content').textContent") == "error NotReadableError"
    finally:
        await raw.__aexit__(None, None, None)


async def test_the_browser_accepts_a_missing_file_and_refuses_a_node_that_is_no_file_field(launched, pages: PageServer, file: Path, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    raw = await open_page(launched, pages, "upload-multiple.html")
    try:
        field = await raw.backend_id("#file")
        await raw.call("DOM.setFileInputFiles", {"files": [str(tmp_path / "missing.txt")], "backendNodeId": field})
        assert await count(raw) == "1 files", "the server must check the file itself: the browser does not"
        with pytest.raises(RawError, match="not a file input"):
            await raw.call("DOM.setFileInputFiles", {"files": [str(file)], "backendNodeId": await raw.backend_id("#read")})
    finally:
        await raw.__aexit__(None, None, None)
