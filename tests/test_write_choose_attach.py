"""Écrire, choisir, joindre sans navigateur : les paramètres des outils, les évènements d'une touche, l'état des téléchargements."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from conftest import mounted_volume
from fixtures.fake_cdp import FakeCdp, settle
from pydantic import ValidationError

from mcp_server_diwall_browser.actions import KEYS_LIMIT, _character_events
from mcp_server_diwall_browser.cdp import CdpConnection
from mcp_server_diwall_browser.evidence import COMPLETED, IN_PROGRESS, DownloadManager
from mcp_server_diwall_browser.mount import safe_name
from mcp_server_diwall_browser.tools import fill, press_key, scroll


# --- les paramètres ---------------------------------------------------------------------------------


def fill_arguments(**values: Any) -> fill.Arguments:
    return fill.Arguments(tab_id="t", intent="essai", **values)


def test_fill_takes_a_mark_with_its_snapshot_or_at_focus_never_both_never_none() -> None:
    assert fill_arguments(snapshot_id="s", mark=1, text="x").at_focus is False
    assert fill_arguments(at_focus=True, text="x").mark is None
    for values in (
        {"text": "x"},
        {"snapshot_id": "s", "text": "x"},
        {"mark": 1, "text": "x"},
        {"at_focus": True, "snapshot_id": "s", "mark": 1, "text": "x"},
        {"at_focus": True, "mark": 1, "text": "x"},
    ):
        with pytest.raises(ValidationError):
            fill_arguments(**values)


def test_typing_keys_takes_a_text_never_a_credential_reference() -> None:
    assert fill_arguments(snapshot_id="s", mark=1, text="x", typing="keys").typing == "keys"
    with pytest.raises(ValidationError):
        fill_arguments(snapshot_id="s", mark=1, credential_ref={"key": "password"}, typing="keys")
    with pytest.raises(ValidationError):
        fill_arguments(snapshot_id="s", mark=1, text="x", typing="paste")


def test_the_default_typing_is_the_insertion() -> None:
    assert fill_arguments(snapshot_id="s", mark=1, text="x").typing == "insert"


def test_hover_goes_with_a_mark() -> None:
    assert scroll.Arguments(tab_id="t", mark=1, snapshot_id="s", hover=True).hover is True
    for values in ({"dy": 10}, {"to": "top"}):
        with pytest.raises(ValidationError):
            scroll.Arguments(tab_id="t", hover=True, **values)


def test_press_key_has_the_at_focus_parameter_and_it_is_off_by_default() -> None:
    assert press_key.Arguments(tab_id="t", key="Enter", at_focus=True).at_focus is True
    assert press_key.Arguments(tab_id="t", key="Enter", snapshot_id="s", mark=1).at_focus is False


# --- les évènements d'une touche ---------------------------------------------------------------------------


def test_a_letter_is_a_key_down_with_its_text_then_a_key_up() -> None:
    [(down_method, down), (up_method, up)] = _character_events("A")
    assert down_method == up_method == "Input.dispatchKeyEvent"
    assert (down["type"], down["key"], down["code"], down["text"], down["windowsVirtualKeyCode"]) == ("keyDown", "A", "KeyA", "A", 65)
    assert (up["type"], up["key"], up["code"]) == ("keyUp", "A", "KeyA")


@pytest.mark.parametrize(("character", "code", "virtual"), [("7", "Digit7", 55), (" ", "Space", 32), ("é", "", 0), ("-", "", 0)])
def test_a_digit_a_space_and_other_characters_are_typed_as_keys(character: str, code: str, virtual: int) -> None:
    [(_m, down), (_n, up)] = _character_events(character)
    assert (down["key"], down["code"], down["text"], down["windowsVirtualKeyCode"]) == (character, code, character, virtual)
    assert up["type"] == "keyUp"


@pytest.mark.parametrize("character", ["\n", "\r", "\t", "\x00", "\x7f"])
def test_a_control_character_is_never_a_key_and_the_enter_key_is_never_sent(character: str) -> None:
    assert _character_events(character) == [("Input.insertText", {"text": character})]


def test_no_character_of_a_text_ever_produces_the_enter_key() -> None:
    text = "ligne un\nligne deux\r\nligne trois\ttab " + "".join(chr(code) for code in range(32, 127))
    for character in text:
        for _method, params in _character_events(character):
            assert params.get("key") not in ("Enter", "Tab", "Escape")
            assert params.get("windowsVirtualKeyCode") not in (13, 9, 27)


def test_the_ceiling_of_a_typing_is_two_thousand_characters() -> None:
    assert KEYS_LIMIT == 2000


# --- l'état des téléchargements ----------------------------------------------------------------------------


@pytest.fixture
async def fake() -> AsyncIterator[FakeCdp]:
    server = FakeCdp()
    await server.start()
    server.on("Browser.setDownloadBehavior", {})
    yield server
    await server.stop()


@pytest.fixture
async def connection(fake: FakeCdp) -> AsyncIterator[CdpConnection]:
    client = CdpConnection()
    await client.connect(fake.ws_url)
    yield client
    await client.close()


async def begin(fake: FakeCdp, guid: str, suggested: str) -> None:
    await fake.emit("Browser.downloadWillBegin", {"frameId": "F", "guid": guid, "url": "https://example.test/f", "suggestedFilename": suggested})
    await fake.emit("Browser.downloadProgress", {"guid": guid, "totalBytes": 10, "receivedBytes": 1, "state": "inProgress"})
    await settle()


async def end(manager: DownloadManager, fake: FakeCdp, volume_dir: Path, guid: str) -> None:
    (volume_dir / guid).write_bytes(b"0123456789")
    await fake.emit("Browser.downloadProgress", {"guid": guid, "totalBytes": 10, "receivedBytes": 10, "state": "completed"})
    await settle()


async def test_a_download_is_in_progress_with_the_proposed_name_then_completed_with_the_final_name(
    tmp_path: Path, fake: FakeCdp, connection: CdpConnection
) -> None:
    paths, _mount, volume = mounted_volume(tmp_path)
    manager = DownloadManager(volume, connection, listed=lambda _origin: True)
    await manager.prepare("op1")
    await begin(fake, "g1", "rapport final.pdf")
    [first] = manager.recent()
    assert (first["state"], first["file"], first["number"]) == (IN_PROGRESS, safe_name("rapport final.pdf"), "1")
    await manager.forbid()
    await end(manager, fake, paths.project / "downloads" / "op1", "g1")
    [latest] = manager.recent()
    assert latest["state"] == COMPLETED and latest["file"].endswith(".pdf") and "/" not in latest["file"]
    assert (paths.project / "downloads" / "op1" / latest["file"]).read_bytes() == b"0123456789"


async def test_the_report_of_a_gesture_is_given_once_and_only_for_its_own_downloads(tmp_path: Path, fake: FakeCdp, connection: CdpConnection) -> None:
    _paths, _mount, volume = mounted_volume(tmp_path)
    manager = DownloadManager(volume, connection, listed=lambda _origin: True)
    await manager.prepare("op1")
    await begin(fake, "g1", "a.bin")
    assert len(manager.drain_report()) == 1
    assert manager.drain_report() == []
    await manager.prepare("op2")
    assert manager.drain_report() == []
    assert len(manager.recent()) == 1


async def test_a_canceled_download_is_reported_canceled(tmp_path: Path, fake: FakeCdp, connection: CdpConnection) -> None:
    _paths, _mount, volume = mounted_volume(tmp_path)
    manager = DownloadManager(volume, connection, listed=lambda _origin: True)
    await manager.prepare("op1")
    await begin(fake, "g1", "a.bin")
    await fake.emit("Browser.downloadProgress", {"guid": "g1", "totalBytes": 10, "receivedBytes": 3, "state": "canceled"})
    await settle()
    assert manager.recent()[-1]["state"] == "canceled"


async def test_wait_finished_returns_as_soon_as_the_download_ends_and_gives_up_at_the_limit(tmp_path: Path, fake: FakeCdp, connection: CdpConnection) -> None:
    paths, _mount, volume = mounted_volume(tmp_path)
    manager = DownloadManager(volume, connection, listed=lambda _origin: True)
    await manager.prepare("op1")
    await begin(fake, "g1", "a.bin")
    loop = asyncio.get_running_loop()
    started = loop.time()
    await manager.wait_finished(0.3)
    assert 0.25 <= loop.time() - started < 1.0 and manager.recent()[-1]["state"] == IN_PROGRESS
    asyncio.get_running_loop().call_later(0.1, lambda: asyncio.ensure_future(end(manager, fake, paths.project / "downloads" / "op1", "g1")))
    started = loop.time()
    await manager.wait_finished(5.0)
    assert loop.time() - started < 2.0 and manager.recent()[-1]["state"] == COMPLETED


async def test_only_the_last_ten_downloads_are_kept_for_status(tmp_path: Path, fake: FakeCdp, connection: CdpConnection) -> None:
    _paths, _mount, volume = mounted_volume(tmp_path)
    manager = DownloadManager(volume, connection, listed=lambda _origin: True)
    for number in range(13):
        await manager.prepare(f"op{number}")
        await begin(fake, f"g{number}", f"f{number}.bin")
    assert [item["file"] for item in manager.recent()] == [f"f{number}.bin" for number in range(3, 13)]


async def test_closing_the_setting_keeps_the_events_open_so_that_a_late_download_gets_its_final_name(
    tmp_path: Path, fake: FakeCdp, connection: CdpConnection
) -> None:
    _paths, _mount, volume = mounted_volume(tmp_path)
    manager = DownloadManager(volume, connection, listed=lambda _origin: True)
    await manager.prepare("op1")
    await manager.forbid()
    assert fake.received[-1]["params"] == {"behavior": "deny", "eventsEnabled": True}
