"""A page that starts its download seconds after the click still lands it in the volume when the profile says so.

Why this module exists:
    Some sites build the file on demand (a receipt made after a payment) and start the download
    seconds after the click, when the setting that the click opened is already closed: the file
    was refused without a word. ``limits.download_window_ms`` keeps that setting open for a
    bounded time after the gesture; without it, the setting closes at once, as before.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from conftest import mounted_volume
from fixtures.fake_cdp import FakeCdp, settle
from test_download_acknowledgement import ChoosingBrowser, connection, fake, saved  # noqa: F401  (fixtures)

from mcp_server_diwall_browser.cdp import CdpConnection
from mcp_server_diwall_browser.evidence import DownloadManager

LATE_S = 0.2
DENY = {"behavior": "deny", "eventsEnabled": True}


async def late_gesture(manager: DownloadManager, browser: ChoosingBrowser) -> bool:
    """A click after which the page starts its download ``LATE_S`` later, once the gesture has answered."""
    await manager.prepare("op1")
    await manager.wait_begin(0.05)
    await manager.forbid_after_gesture()
    await asyncio.sleep(LATE_S)
    taken_up = await browser.download("guid-late", "justificatif.pdf", after_s=0.01)
    await settle()
    return taken_up


async def test_a_late_download_lands_in_the_volume_inside_the_window(tmp_path: Path, fake: FakeCdp, connection: CdpConnection) -> None:
    paths, _mount, volume = mounted_volume(tmp_path)
    browser = ChoosingBrowser(fake)
    manager = DownloadManager(volume, connection, window_ms=lambda: 1000, owned=lambda _frame: True)
    assert await late_gesture(manager, browser) is True
    assert saved(paths.project / "downloads" / "op1") == ["justificatif.pdf"]
    assert manager.recent()[-1]["state"] == "completed"
    await asyncio.sleep(1.0)
    assert fake.received[-1]["params"] == DENY, "the window closes by itself at its end"


async def test_counter_proof_without_a_window_the_late_download_is_refused(
    tmp_path: Path, fake: FakeCdp, connection: CdpConnection
) -> None:
    paths, _mount, volume = mounted_volume(tmp_path)
    browser = ChoosingBrowser(fake)
    manager = DownloadManager(volume, connection)
    assert await late_gesture(manager, browser) is False
    assert saved(paths.project / "downloads" / "op1") == []


async def test_the_next_gesture_and_a_plain_forbid_close_the_window_early(
    tmp_path: Path, fake: FakeCdp, connection: CdpConnection
) -> None:
    _paths, _mount, volume = mounted_volume(tmp_path)
    ChoosingBrowser(fake)
    manager = DownloadManager(volume, connection, window_ms=lambda: 60000)
    await manager.prepare("op1")
    await manager.forbid_after_gesture()
    await manager.prepare("op2")
    await manager.forbid()
    await settle()
    assert fake.received[-1]["params"] == DENY
    assert manager._closing is None


# --- entre deux gestes : à qui est le fichier, et le volume qui se ferme ------------------------------------------------


@pytest.mark.parametrize("window_ms", [1000, -1])
async def test_a_file_that_no_tab_of_the_server_started_is_kept_and_never_said(
    tmp_path: Path, fake: FakeCdp, connection: CdpConnection, window_ms: int
) -> None:
    paths, _mount, volume = mounted_volume(tmp_path)
    browser = ChoosingBrowser(fake)
    said: list[str] = []
    manager = DownloadManager(volume, connection, window_ms=lambda: window_ms, owned=lambda frame: said.append(frame) or False)
    assert await late_gesture(manager, browser) is True
    assert saved(paths.project / "downloads" / "op1") == ["justificatif.pdf"], "the file of the operator is not lost"
    assert manager.recent() == [] and said, "the model is not told what the operator downloads"
    assert manager.drain_notices() == []
    await manager.forbid()


@pytest.mark.parametrize("ending", ["canceled", "too_large", "not_settled"])
async def test_a_file_of_the_operator_that_fails_is_never_said_either(
    tmp_path: Path, fake: FakeCdp, connection: CdpConnection, ending: str
) -> None:
    _paths, _mount, volume = mounted_volume(tmp_path)
    ChoosingBrowser(fake)
    fake.on("Browser.cancelDownload", {})
    manager = DownloadManager(volume, connection, ceiling=lambda: 1000, window_ms=lambda: -1, owned=lambda _frame: False)
    await manager.prepare("op1")
    await manager.forbid_after_gesture()
    await fake.emit("Browser.downloadWillBegin", {"guid": "g1", "url": "https://bank.example.test/x", "suggestedFilename": "x.pdf", "frameId": "F"})
    size, state = {"canceled": (10, "canceled"), "too_large": (2000, "inProgress"), "not_settled": (10, "completed")}[ending]
    await fake.emit("Browser.downloadProgress", {"guid": "g1", "receivedBytes": size, "totalBytes": size, "state": state})
    await settle()
    assert manager._reports["g1"]["state"] == ("too_large" if ending == "too_large" else "canceled")
    assert manager.drain_notices() == [] and manager.recent() == []
    await manager.forbid()


@pytest.mark.parametrize("window_ms", [30000, -1])
async def test_the_window_closes_when_the_volume_does(tmp_path: Path, fake: FakeCdp, connection: CdpConnection, window_ms: int) -> None:
    _paths, mount, volume = mounted_volume(tmp_path)
    ChoosingBrowser(fake)
    manager = DownloadManager(volume, connection, window_ms=lambda: window_ms, owned=lambda _frame: True)
    await manager.prepare("op1")
    await manager.wait_begin(0.05)
    await manager.forbid_after_gesture()
    assert fake.received[-1]["params"] != DENY
    mount.rewrite("")
    await asyncio.sleep(1.0)
    assert fake.received[-1]["params"] == DENY
