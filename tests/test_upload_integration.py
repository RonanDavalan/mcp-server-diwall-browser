"""upload_file on a real browser and local pages: a file of the deposit enters a field after an Allow, and nothing otherwise.

Every file is synthetic. The truth is read apart from the server: the page counts the files of its fields, and the
local server of the pages records the file a form posted.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from conftest import ROOT_LINE
from fixtures.page_server import PageServer
from test_actions_integration import Rig, browser_home, launched, mark_of, other_pages, pages, rig  # noqa: F401 - fixtures

from mcp_server_diwall_browser.confirm import ConfirmationDecision
from mcp_server_diwall_browser.output import ToolError
from mcp_server_diwall_browser.upload import MAX_UPLOAD_BYTES, ensure_deposit

pytestmark = pytest.mark.browser

CONTENT = b"Synthetic resume, not a real one. " * 60


@pytest.fixture
def depot(rig: Rig) -> Path:
    rig.pages.received.clear()
    directory = rig.paths.project / "depot"
    rig.profile = replace(rig.profile, upload_dir=directory)
    ensure_deposit(rig.volume, directory)
    (directory / "cv.pdf").write_bytes(CONTENT)
    return directory


async def files_of(rig: Rig, tab: Any, selector: str = "file") -> list[list[Any]]:
    async with rig.raw(tab) as raw:
        return await raw.evaluate(  # type: ignore[no-any-return]
            f"Array.from(document.getElementById('{selector}').files).map(f => [f.name, f.size])"
        )


async def refused(rig: Rig, tab: Any, snapshot: Any, name: str, file: str, code: str = "upload_file_refused") -> ToolError:
    with pytest.raises(ToolError) as caught:
        await rig.actions.upload_file(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, name), file)
    assert caught.value.code == code, caught.value.message
    return caught.value


async def test_a_visible_field_receives_the_file_of_the_deposit_after_an_allow_and_the_window_says_all(rig: Rig, depot: Path) -> None:
    tab, snapshot = await rig.open("upload-visible.html")
    outcome = await rig.actions.upload_file(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Résumé"), "cv.pdf", intent="attach")
    assert outcome.gate == {"red_list": False, "confirmation": "granted"}
    assert await files_of(rig, tab) == [["cv.pdf", len(CONTENT)]]
    digest = hashlib.sha256(CONTENT).hexdigest()
    [window] = rig.channel.texts
    assert window.splitlines() == [
        "L'assistant veut envoyer un fichier par « Résumé »",
        "Cela envoie un fichier de votre ordinateur.",
        f"Site : {rig.pages.origin.split('://', 1)[1]}",
        f"Fichier : cv.pdf ({len(CONTENT)} octets), confié à la page de {rig.pages.origin.split('://', 1)[1]}, qui peut le lire et le transmettre ailleurs",
    ]
    assert outcome.server["file_name"] == "cv.pdf" and outcome.server["file_size"] == len(CONTENT)
    assert outcome.server["file_digest"] == digest[:12] and outcome.server["target_origin"] == rig.pages.origin
    assert str(depot) not in json.dumps(outcome.server)
    await rig.actions.click(tab.tab_id, (await rig.observe(tab)).snapshot_id, mark_of(await rig.observe(tab), "Send application"))
    assert rig.pages.received[-1] == ("cv.pdf", CONTENT)


async def test_the_journal_keeps_the_name_the_size_and_the_short_digest_never_a_byte_of_the_file(rig: Rig, depot: Path) -> None:
    tab, snapshot = await rig.open("upload-visible.html")
    await rig.actions.upload_file(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Résumé"), "cv.pdf")
    path = rig.paths.project / "journal" / "operations.jsonl"
    text = path.read_text()
    [requested] = [json.loads(line) for line in text.splitlines()]
    assert requested["tool"] == "upload_file" and requested["result"] == "requested"
    assert requested["gates"]["confirmation"] == "requested" and requested["gates"]["red_list"] is False
    digest = hashlib.sha256(CONTENT).hexdigest()
    assert (requested["file_name"], requested["file_size"], requested["file_digest"]) == ("cv.pdf", len(CONTENT), digest[:12])
    assert requested["target_origin"] == rig.pages.origin
    assert digest not in text and "Synthetic resume" not in text


@pytest.mark.parametrize(
    ("decision", "code"),
    [
        (ConfirmationDecision.DENIED, "confirmation_denied"),
        (ConfirmationDecision.EXPIRED, "confirmation_expired"),
        (ConfirmationDecision.UNAVAILABLE, "confirmation_unavailable"),
    ],
)
async def test_without_an_allow_the_field_keeps_zero_files(rig: Rig, depot: Path, decision: ConfirmationDecision, code: str) -> None:
    tab, snapshot = await rig.open("upload-visible.html")
    rig.channel.decision = decision
    error = await refused(rig, tab, snapshot, "Résumé", "cv.pdf", code)
    assert len(rig.channel.texts) == 1 and error.extra_server["gate"]["confirmation"] == decision.value
    assert await files_of(rig, tab) == []
    assert rig.pages.received == []


async def test_a_hidden_field_behind_a_button_receives_the_file_through_the_file_chooser(rig: Rig, depot: Path) -> None:
    tab, snapshot = await rig.open("upload-hidden.html")
    outcome = await rig.actions.upload_file(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Choose a file"), "cv.pdf")
    assert outcome.gate["confirmation"] == "granted"
    assert await files_of(rig, tab) == [["cv.pdf", len(CONTENT)]]
    assert await files_of(rig, tab, "file2") == []


async def test_a_hidden_field_behind_a_label_receives_the_file_in_the_field_the_label_opens(rig: Rig, depot: Path) -> None:
    tab, snapshot = await rig.open("upload-hidden.html")
    await rig.actions.upload_file(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Styled picker"), "cv.pdf")
    assert await files_of(rig, tab, "file2") == [["cv.pdf", len(CONTENT)]]
    assert await files_of(rig, tab) == []


async def test_a_button_that_opens_no_file_chooser_is_unsupported_and_receives_nothing(rig: Rig, depot: Path) -> None:
    tab, snapshot = await rig.open("upload-hidden.html")
    error = await refused(rig, tab, snapshot, "Plain button", "cv.pdf", "unsupported_element")
    assert "sélecteur de fichiers" in error.message
    assert await files_of(rig, tab) == [] and await files_of(rig, tab, "file2") == []


async def test_a_submit_button_is_refused_before_any_window_and_is_not_pressed(rig: Rig, depot: Path) -> None:
    tab, snapshot = await rig.open("upload-hidden.html")
    error = await asyncio.wait_for(refused(rig, tab, snapshot, "Send application", "cv.pdf", "unsupported_element"), timeout=10)
    assert "envoie le formulaire" in error.message and "pas été pressé" in error.message
    await asyncio.sleep(0.6)
    assert rig.channel.texts == [] and rig.pages.received == []
    assert await files_of(rig, tab) == [] and await files_of(rig, tab, "file2") == []


async def test_a_link_to_another_page_is_refused_before_any_window_and_the_page_stays(rig: Rig, depot: Path) -> None:
    tab, snapshot = await rig.open("upload-link.html")
    error = await refused(rig, tab, snapshot, "Download the template", "cv.pdf", "unsupported_element")
    assert "autre adresse" in error.message
    assert rig.channel.texts == []
    assert tab.tab_id and (await rig.observe(tab)).snapshot_id
    assert rig.pages.url("upload-link.html") in (await rig.registry.main_frame_info(tab)).url


async def test_a_link_that_stays_on_the_page_and_opens_the_chooser_still_receives_the_file(rig: Rig, depot: Path) -> None:
    tab, snapshot = await rig.open("upload-link.html")
    await rig.actions.upload_file(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Pick from a link"), "cv.pdf")
    assert await files_of(rig, tab) == [["cv.pdf", len(CONTENT)]]


async def test_an_element_that_is_not_a_control_is_unsupported_without_a_window(rig: Rig, depot: Path) -> None:
    tab, snapshot = await rig.open("fields.html")
    names = [element.name for element in snapshot.elements if element.role in ("textbox", "searchbox", "combobox")]
    assert names, "the page has a text field"
    await refused(rig, tab, snapshot, names[0], "cv.pdf", "unsupported_element")
    assert rig.channel.texts == []


async def test_the_chooser_interception_is_off_after_the_call_even_when_it_failed(rig: Rig, depot: Path) -> None:
    tab, snapshot = await rig.open("upload-hidden.html")
    opened: list[str] = []
    rig.attachment.connection.add_event_handler(lambda method, params, session: opened.append(method) if method == "Page.fileChooserOpened" else None)
    await rig.actions.upload_file(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Choose a file"), "cv.pdf")
    assert opened == ["Page.fileChooserOpened"]
    await refused(rig, tab, snapshot, "Plain button", "cv.pdf", "unsupported_element")
    fresh = await rig.observe(tab)
    await rig.actions.click(tab.tab_id, fresh.snapshot_id, mark_of(fresh, "Choose a file"))
    await asyncio.sleep(0.5)
    assert opened == ["Page.fileChooserOpened"], "an interception stayed on after the calls"


# --- one test per refusal, with a real file: the field of the page keeps zero files ----------------------------


def make_symlink(depot: Path) -> None:
    (depot / "link.pdf").symlink_to("cv.pdf")


def make_hard_link(depot: Path) -> None:
    os.link(depot / "cv.pdf", depot.parent / "twin-source.pdf")


def make_directory(depot: Path) -> None:
    (depot / "folder").mkdir(mode=0o700)


def make_pipe(depot: Path) -> None:
    os.mkfifo(depot / "pipe.pdf", 0o600)


def make_big(depot: Path) -> None:
    with open(depot / "big.bin", "wb") as handle:
        handle.truncate(MAX_UPLOAD_BYTES + 1)


def make_empty(depot: Path) -> None:
    (depot / "empty.pdf").write_bytes(b"")


REFUSALS = [
    ("../secret.txt", "outside_dir", lambda depot: (depot.parent / "secret.txt").write_bytes(b"outside")),
    ("sub/cv.pdf", "outside_dir", lambda depot: None),
    ("link.pdf", "link", make_symlink),
    ("twin.pdf", "link", lambda depot: os.link(depot / "cv.pdf", depot / "twin.pdf")),
    ("folder", "not_regular", make_directory),
    ("pipe.pdf", "not_regular", make_pipe),
    ("big.bin", "too_large", make_big),
    ("empty.pdf", "empty", make_empty),
    ("missing.pdf", "not_found", lambda depot: None),
]


@pytest.mark.parametrize(("name", "reason", "prepare"), REFUSALS, ids=[row[0] for row in REFUSALS])
async def test_each_refusal_leaves_the_field_with_zero_files_and_asks_no_window(
    rig: Rig, depot: Path, name: str, reason: str, prepare: Any
) -> None:
    prepare(depot)
    tab, snapshot = await rig.open("upload-visible.html")
    error = await refused(rig, tab, snapshot, "Résumé", name)
    assert error.error_fields == {"reason": reason}
    assert rig.channel.texts == []
    assert await files_of(rig, tab) == []
    assert rig.pages.received == []


async def test_a_file_changed_while_the_window_was_open_is_refused_as_changed(rig: Rig, depot: Path) -> None:
    tab, snapshot = await rig.open("upload-visible.html")
    rig.channel.on_ask = lambda: (depot / "cv.pdf").write_bytes(CONTENT + b" modified after the window")
    error = await refused(rig, tab, snapshot, "Résumé", "cv.pdf")
    assert error.error_fields == {"reason": "changed"}
    assert await files_of(rig, tab) == []


async def test_a_closed_volume_refuses_the_upload_and_the_field_keeps_zero_files(rig: Rig, depot: Path) -> None:
    tab, snapshot = await rig.open("upload-visible.html")
    rig.mount.rewrite(ROOT_LINE + "\n")
    with pytest.raises(ToolError) as caught:
        await rig.actions.upload_file(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Résumé"), "cv.pdf")
    assert caught.value.code in ("encrypted_dir_closed", "encrypted_dir_undetermined", "mount_not_gocryptfs")
    assert rig.channel.texts == [] and await files_of(rig, tab) == []


async def test_an_origin_the_policy_does_not_admit_receives_nothing(rig: Rig, depot: Path) -> None:
    tab, snapshot = await rig.open("upload-visible.html")
    rig.profile = replace(rig.profile, allowed_origins=())
    with pytest.raises(ToolError) as caught:
        await rig.actions.upload_file(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Résumé"), "cv.pdf")
    assert caught.value.code == "origin_not_allowed"
    assert rig.channel.texts == [] and await files_of(rig, tab) == []


async def test_the_name_may_be_given_in_its_safe_form(rig: Rig, depot: Path) -> None:
    (depot / "Mon CV 2026.pdf").write_bytes(CONTENT)
    tab, snapshot = await rig.open("upload-visible.html")
    await rig.actions.upload_file(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Résumé"), "Mon_CV_2026.pdf")
    assert await files_of(rig, tab) == [["Mon CV 2026.pdf", len(CONTENT)]]
    assert "Fichier : Mon CV 2026.pdf" in rig.channel.texts[0]


async def test_a_second_file_asks_a_second_window(rig: Rig, depot: Path) -> None:
    (depot / "letter.pdf").write_bytes(CONTENT + b"letter")
    tab, snapshot = await rig.open("upload-visible.html")
    await rig.actions.upload_file(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Résumé"), "cv.pdf")
    await rig.actions.upload_file(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Résumé"), "letter.pdf")
    assert len(rig.channel.texts) == 2 and re.search(r"Fichier : letter\.pdf", rig.channel.texts[1])
    assert await files_of(rig, tab) == [["letter.pdf", len(CONTENT) + 6]]


async def send_after_swap(rig: Rig, depot: Path, swap: Any, intent_category: str | None = None) -> ToolError | None:
    """Le fichier est accordé et déposé, puis remplacé avant que la page l'envoie : l'envoi est refusé et rien n'arrive."""
    tab, snapshot = await rig.open("upload-visible.html")
    await rig.actions.upload_file(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Résumé"), "cv.pdf")
    swap(depot / "cv.pdf")
    snapshot = await rig.observe(tab)
    error: ToolError | None = None
    try:
        await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Send application"), intent="send", intent_category=intent_category)
    except ToolError as caught:
        error = caught
    await asyncio.sleep(0.6)
    assert rig.pages.received == []
    return error


async def test_a_file_that_becomes_a_link_between_the_accord_and_the_send_is_refused_and_nothing_is_received(rig: Rig, depot: Path) -> None:
    target = depot.parent / "outside.txt"
    target.write_bytes(b"not the file the operator agreed to")

    def to_link(path: Path) -> None:
        path.unlink()
        path.symlink_to(target)

    error = await send_after_swap(rig, depot, to_link)
    assert error is not None and error.code == "upload_file_refused"


async def test_a_file_changed_after_the_accord_is_refused_and_nothing_is_received(rig: Rig, depot: Path) -> None:
    error = await send_after_swap(rig, depot, lambda path: path.write_bytes(CONTENT + b"changed"))
    assert error is not None and error.code == "upload_file_refused" and error.error_fields["reason"] == "changed"


@pytest.mark.parametrize("category", [None, "submit"])
async def test_a_file_changed_after_the_accord_is_refused_whatever_the_declared_category(rig: Rig, depot: Path, category: str | None) -> None:
    error = await send_after_swap(rig, depot, lambda path: path.write_bytes(CONTENT + b"changed"), category)
    assert error is not None and error.code == "upload_file_refused" and error.error_fields["reason"] == "changed"
