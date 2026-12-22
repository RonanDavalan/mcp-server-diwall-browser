"""Tout outil autre que status écrit sa ligne de journal avant d'agir ou de lire ; sans elle, l'appel est refusé et rien n'atteint la page."""

from __future__ import annotations

import os
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import pytest
from test_server import ORIGIN, URL, Rig, code_of, connected, mark_of, open_and_observe, rig  # noqa: F401 - rig is a fixture

SETUP_CHECK = "mcp-server-diwall-browser-setup check"
TOOLS_WITH_A_JOURNAL = [
    "list_tabs", "open_tab", "navigate", "close_tab", "observe", "scroll", "wait", "click", "fill", "select_option",
    "press_key", "handle_dialog", "save_evidence", "save_page", "upload_file", "hand_over",
]
# Les refus possibles : le code du journal, ou celui du répertoire chiffré ou du chemin que l'écriture rencontre.
REFUSALS = {"journal_unavailable", "encrypted_dir_closed", "encrypted_dir_undetermined", "volume_path_refused"}


def journal_dir(rig: Rig) -> Any:
    return rig.paths.project / "journal"


@contextmanager
def broken(rig: Rig, cause: str) -> Iterator[None]:
    """Met le journal dans l'état de la cause, et le rétablit à la sortie pour que le nettoyage du dossier d'essai marche."""
    directory = journal_dir(rig)
    file = directory / "operations.jsonl"
    if cause == "file":
        os.chmod(file, 0o400)
    elif cause == "directory":
        os.chmod(directory, 0o500)
    else:
        rig.close_volume()
    try:
        yield
    finally:
        os.chmod(directory, 0o700)
        if file.exists():
            os.chmod(file, 0o600)


def arguments_for(tab: str, observed: dict[str, Any]) -> dict[str, dict[str, Any]]:
    snapshot = observed["server"]["snapshot_id"]
    return {
        "list_tabs": {},
        "open_tab": {"url": URL, "intent": "look"},
        "navigate": {"tab_id": tab, "url": URL, "intent": "look"},
        "close_tab": {"tab_id": tab},
        "observe": {"tab_id": tab},
        "scroll": {"tab_id": tab, "dy": 50},
        "wait": {"tab_id": tab, "for": "text", "value": "x", "timeout_s": 0.1},
        "click": {"tab_id": tab, "snapshot_id": snapshot, "mark": mark_of(observed, "Envoyer"), "intent": "send"},
        "fill": {"tab_id": tab, "snapshot_id": snapshot, "mark": mark_of(observed, "Pseudonyme"), "text": "alice", "intent": "sign"},
        "select_option": {"tab_id": tab, "snapshot_id": snapshot, "mark": mark_of(observed, "Envoyer"), "option": "x", "intent": "pick"},
        "press_key": {"tab_id": tab, "key": "Enter", "at_focus": True, "intent": "enter"},
        "handle_dialog": {"tab_id": tab, "accept": True},
        "save_evidence": {"tab_id": tab, "label": "proof"},
        "save_page": {"tab_id": tab, "label": "proof"},
        "upload_file": {"tab_id": tab, "snapshot_id": snapshot, "mark": mark_of(observed, "Envoyer"), "file": "piece.txt", "intent": "send a file"},
        "hand_over": {"tab_id": tab, "reason": "type the code"},
    }


@pytest.mark.parametrize("cause", ["file", "directory", "volume"])
@pytest.mark.parametrize("tool", TOOLS_WITH_A_JOURNAL)
async def test_without_a_journal_line_the_call_is_refused_and_nothing_reaches_the_page(rig: Rig, tool: str, cause: str) -> None:  # noqa: F811
    async with connected(rig) as client:
        await client.call("status")
        tab, observed = await open_and_observe(client, URL)
        arguments = arguments_for(tab, observed)[tool]
        before = len(rig.fake.methods())
        with broken(rig, cause):
            refused = await client.call(tool, **arguments)
        assert refused["ok"] is False and code_of(refused) in REFUSALS, refused
        assert rig.fake.methods()[before:] == [], "the call reached the browser"


async def test_status_stays_possible_and_says_the_journal_is_unavailable(rig: Rig) -> None:  # noqa: F811
    async with connected(rig) as client:
        first = await client.call("status")
        assert first["server"]["journal"] == {"state": "available"}
        for cause in ("file", "directory", "volume"):
            with broken(rig, cause):
                status = await client.call("status")
            assert status["ok"] is True
            assert status["server"]["journal"] == {"state": "unavailable", "next_command": SETUP_CHECK}, cause


async def test_the_line_is_written_before_the_call_acts_and_the_result_line_follows(rig: Rig) -> None:  # noqa: F811
    async with connected(rig) as client:
        tab, observed = await open_and_observe(client, URL)
        done = await client.call("fill", tab_id=tab, snapshot_id=observed["server"]["snapshot_id"], mark=mark_of(observed, "Pseudonyme"), text="alice", intent="sign")
        assert done["ok"] is True
    lines = rig.journal_lines(started=True)
    fill = [line for line in lines if line["tool"] == "fill"]
    assert [line["result"] for line in fill] == ["started", "ok"]
    assert fill[0]["operation_id"] == fill[1]["operation_id"] == done["server"]["operation_id"]
    assert lines.index(fill[0]) < lines.index(fill[1])
    assert "alice" not in str(lines) and fill[0]["mutating"] is True


async def test_status_writes_no_line_before_its_call(rig: Rig) -> None:  # noqa: F811
    async with connected(rig) as client:
        await client.call("status")
    assert [line["result"] for line in rig.journal_lines(started=True)] == ["ok"]


async def test_a_refused_call_leaves_no_started_line_it_could_not_write(rig: Rig) -> None:  # noqa: F811
    async with connected(rig) as client:
        tab, observed = await open_and_observe(client, URL)
        written = len(rig.journal_lines())
        with broken(rig, "file"):
            refused = await client.call("observe", tab_id=tab)
        assert code_of(refused) == "journal_unavailable"
    assert len(rig.journal_lines()) == written
    assert stat.S_IMODE(os.stat(journal_dir(rig) / "operations.jsonl").st_mode) == 0o600
