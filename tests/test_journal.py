from __future__ import annotations

import json
import logging
from collections.abc import Callable
from pathlib import Path

import pytest
from conftest import FAKE_PASSWORD, FAKE_USERNAME, ROOT_LINE, mounted_volume, write_credential

from mcp_server_diwall_browser import journal as journal_module
from mcp_server_diwall_browser.credentials import resolve
from mcp_server_diwall_browser.journal import FIELDS, Journal, JournalEntry
from mcp_server_diwall_browser.mount import Volume
from mcp_server_diwall_browser.origin import parse_origin
from mcp_server_diwall_browser.output import ToolError

SITE = parse_origin("https://example.invalid")


def client() -> tuple[str, str]:
    return ("Test Client/é<script>", "1.2.3")


def read_lines(volume_project: Path) -> list[dict[str, object]]:
    text = (volume_project / "journal" / "operations.jsonl").read_text()
    return [json.loads(line) for line in text.splitlines()]


def operation_with_a_resolved_credential(volume: Volume, journal: Journal) -> None:
    secret = resolve(volume, SITE, "password")
    user = resolve(volume, SITE, "username")
    journal.write(
        JournalEntry(
            operation_id="op1",
            tool="fill",
            origin=f"https://{user.reveal()}:{secret.reveal()}@example.invalid/login?token={secret.reveal()}#frag",
            result="ok",
            mutating=True,
            intent=f"type {secret.reveal()} for {user.reveal()} then {secret}",
        )
    )


def test_operation_produces_one_json_line_with_only_the_listed_fields(tmp_path: Path) -> None:
    paths, _fake, volume = mounted_volume(tmp_path)
    write_credential(paths, "service.json")
    journal = Journal(volume, client)
    operation_with_a_resolved_credential(volume, journal)

    raw = (paths.project / "journal" / "operations.jsonl").read_text()
    assert raw.count("\n") == 1 and raw.endswith("\n")
    [entry] = read_lines(paths.project)
    assert tuple(entry) == FIELDS
    assert FAKE_PASSWORD not in raw and FAKE_USERNAME not in raw
    assert entry["origin"] == "https://example.invalid"
    assert entry["intent"] == "type <redacted> for <redacted> then <secret:password>"
    assert entry["gates"] == {"red_list": False, "confirmation": "none", "origin_policy": "strict"}
    assert entry["client"] == {"name": "Test Clientscript", "version": "1.2.3"}
    assert entry["mutating"] is True
    assert "+" in str(entry["ts"]) or "-" in str(entry["ts"])[19:]


@pytest.mark.parametrize(
    ("origin", "expected"),
    [
        ("https://example.invalid:443/a/b?c=d#e", "https://example.invalid"),
        ("https://example.invalid:8443/x", "https://example.invalid:8443"),
        ("about:blank", "about:blank"),
        ("data:text/html,<p>page-text</p>", "data:"),
        ("data:text/html,<p>page text</p>", "<invalid-url>"),
        ("https://alice:pw@example.invalid/a", "https://example.invalid"),
        ("chrome://settings/passwords?search=x", "chrome://settings/passwords"),
    ],
)
def test_origin_field_holds_no_path_query_or_page_content(tmp_path: Path, origin: str, expected: str) -> None:
    paths, _fake, volume = mounted_volume(tmp_path)
    Journal(volume, client).write(JournalEntry("op", "navigate", "ok", False, origin=origin))
    assert read_lines(paths.project)[0]["origin"] == expected


def test_intent_is_bounded(tmp_path: Path) -> None:
    paths, _fake, volume = mounted_volume(tmp_path)
    Journal(volume, client).write(JournalEntry("op", "click", "ok", True, intent="x" * 900))
    assert len(str(read_lines(paths.project)[0]["intent"])) == 500


def test_missing_client_information_is_unknown(tmp_path: Path) -> None:
    paths, _fake, volume = mounted_volume(tmp_path)

    def broken() -> tuple[str, str]:
        raise RuntimeError("no client")

    Journal(volume, lambda: None).write(JournalEntry("op", "status", "ok", False))
    Journal(volume, broken).write(JournalEntry("op", "status", "ok", False))
    for entry in read_lines(paths.project):
        assert entry["client"] == {"name": "unknown", "version": "unknown"}


def test_unknown_confirmation_state_is_a_programming_error(tmp_path: Path) -> None:
    _paths, _fake, volume = mounted_volume(tmp_path)
    with pytest.raises(ValueError):
        Journal(volume, client).write(JournalEntry("op", "click", "ok", True, confirmation="maybe"))


# --- unavailable journal -------------------------------------------------------------


def test_closed_volume_does_not_fail_an_ordinary_operation(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    paths, fake, volume = mounted_volume(tmp_path)
    journal = Journal(volume, client)
    fake.rewrite(ROOT_LINE + "\n")
    with caplog.at_level(logging.WARNING, logger="mcp_server_diwall_browser.journal"):
        assert journal.write(JournalEntry("op1", "observe", "ok", False)) is False
        assert journal.write(JournalEntry("op2", "observe", "ok", False)) is False
    assert journal.operations_not_journaled == 2
    warnings = [r for r in caplog.records if r.name == "mcp_server_diwall_browser.journal"]
    assert len(warnings) == 1
    assert not (paths.project / "journal").exists()


def test_closed_volume_makes_a_required_entry_fail(tmp_path: Path) -> None:
    _paths, fake, volume = mounted_volume(tmp_path)
    journal = Journal(volume, client)
    fake.rewrite(ROOT_LINE + "\n")
    with pytest.raises(ToolError) as caught:
        journal.write_required(JournalEntry("op", "click", "requested", True, red_list=True, confirmation="requested"))
    assert caught.value.code == "encrypted_dir_undetermined"
    assert journal.operations_not_journaled == 1


def test_write_failure_makes_a_required_entry_fail_as_journal_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths, _fake, volume = mounted_volume(tmp_path)
    journal = Journal(volume, client)

    def failing_write(_fd: int, _data: bytes) -> int:
        raise OSError("disk full")

    monkeypatch.setattr(journal_module.os, "write", failing_write)
    with pytest.raises(ToolError) as caught:
        journal.write_required(JournalEntry("op", "click", "requested", True, red_list=True))
    assert caught.value.code == "journal_unavailable"
    assert journal.write(JournalEntry("op", "observe", "ok", False)) is False
    assert journal.operations_not_journaled == 2


def test_required_entry_is_written_when_the_volume_is_open(tmp_path: Path) -> None:
    paths, _fake, volume = mounted_volume(tmp_path)
    Journal(volume, client).write_required(
        JournalEntry("op", "click", "requested", True, origin="https://example.invalid", red_list=True, confirmation="requested")
    )
    [entry] = read_lines(paths.project)
    assert entry["result"] == "requested"
    assert entry["gates"] == {"red_list": True, "confirmation": "requested", "origin_policy": "strict"}


# --- redaction: the check and its counter-proof -------------------------------------


def intent_with_secret_is_redacted(write_line: Callable[[Journal, JournalEntry], None], tmp_path: Path) -> bool:
    paths, _fake, volume = mounted_volume(tmp_path)
    write_credential(paths, "service.json")
    secret = resolve(volume, SITE, "password")
    journal = Journal(volume, client)
    write_line(journal, JournalEntry("op", "fill", "ok", True, intent=f"typing {secret.reveal()}"))
    raw = (paths.project / "journal" / "operations.jsonl").read_text()
    return FAKE_PASSWORD not in raw


def real_write(journal: Journal, entry: JournalEntry) -> None:
    journal.write(entry)


def raw_intent_write(journal: Journal, entry: JournalEntry) -> None:
    # Defective: the intent argument is journaled as received.
    record = {name: None for name in FIELDS}
    record["intent"] = entry.intent
    journal._append((json.dumps(record) + "\n").encode())


def test_resolved_value_in_the_intent_is_redacted(tmp_path: Path) -> None:
    assert intent_with_secret_is_redacted(real_write, tmp_path)


def test_redaction_check_catches_a_journal_that_writes_the_raw_intent(tmp_path: Path) -> None:
    assert not intent_with_secret_is_redacted(raw_intent_write, tmp_path)


def test_a_refusal_that_met_a_node_records_its_type_and_nothing_of_the_page(tmp_path: Path) -> None:
    paths, _fake, volume = mounted_volume(tmp_path)
    journal = Journal(volume, client)
    journal.write(
        JournalEntry(
            operation_id="op1",
            tool="click",
            result="element_obscured",
            mutating=True,
            origin="https://example.invalid",
            touched={"tag": None, "pseudo": "after"},
        )
    )
    journal.write(JournalEntry(operation_id="op2", tool="click", result="ok", mutating=True))
    refused, accepted = read_lines(paths.project)
    assert tuple(refused) == (*FIELDS, "touched")
    assert refused["touched"] == {"pseudo": "after"}
    assert refused["origin"] == "https://example.invalid"
    assert tuple(accepted) == FIELDS


def test_a_line_carries_the_origin_after_only_when_the_entry_has_one(tmp_path: Path) -> None:
    paths, _fake, volume = mounted_volume(tmp_path)
    journal = Journal(volume, client)
    journal.write(JournalEntry(operation_id="a", tool="click", result="ok", mutating=True, origin="https://example.invalid/a?x=1"))
    journal.write(
        JournalEntry(
            operation_id="b",
            tool="click",
            result="ok",
            mutating=True,
            origin="https://example.invalid",
            origin_after="https://partner.invalid:8443/offer?token=abc#frag",
        )
    )
    stayed, moved = read_lines(paths.project)
    assert "origin_after" not in stayed
    assert moved["origin"] == "https://example.invalid" and moved["origin_after"] == "https://partner.invalid:8443"


def test_an_upload_line_carries_the_safe_name_the_size_the_short_digest_and_the_target_and_nothing_of_the_content(tmp_path: Path) -> None:
    paths, _fake, volume = mounted_volume(tmp_path)
    journal = Journal(volume, client)
    journal.write(
        JournalEntry(
            operation_id="u",
            tool="upload_file",
            result="requested",
            mutating=True,
            origin="https://example.invalid",
            confirmation="requested",
            file_name="cv_2026.pdf",
            file_size=1234,
            file_digest="0123456789abcdef" * 4,
            target_origin="https://apply.invalid/send?id=7",
        )
    )
    [line] = read_lines(paths.project)
    assert (line["file_name"], line["file_size"], line["file_digest"], line["target_origin"]) == (
        "cv_2026.pdf",
        1234,
        "0123456789ab",
        "https://apply.invalid",
    )
    assert "0123456789abcdef" * 2 not in json.dumps(line)


# --- what a window decided, what was executed, and which key on which target -------------------------------------


def test_the_decision_line_carries_the_decision_whether_it_was_executed_and_the_wait(tmp_path: Path) -> None:
    paths, _fake, volume = mounted_volume(tmp_path)
    journal = Journal(volume, client)
    for state in ("granted", "granted_session", "denied", "cancelled", "expired", "abandoned"):
        journal.write(
            JournalEntry(operation_id="op", tool="click", result="x", mutating=True, red_list=True, confirmation=state, executed=state == "granted", wait_ms=1234)
        )
    lines = read_lines(paths.project)
    assert [line["gates"]["confirmation"] for line in lines] == ["granted", "granted_session", "denied", "cancelled", "expired", "abandoned"]
    assert [line["executed"] for line in lines] == [True, False, False, False, False, False]
    assert {line["wait_ms"] for line in lines} == {1234}


def test_a_line_without_a_window_has_neither_executed_nor_wait(tmp_path: Path) -> None:
    paths, _fake, volume = mounted_volume(tmp_path)
    Journal(volume, client).write(JournalEntry(operation_id="op", tool="status", result="ok", mutating=False))
    [line] = read_lines(paths.project)
    assert "executed" not in line and "wait_ms" not in line and "key" not in line


def test_a_key_line_carries_the_key_the_role_and_the_digest_of_the_name_never_the_name(tmp_path: Path) -> None:
    import hashlib

    paths, _fake, volume = mounted_volume(tmp_path)
    journal = Journal(volume, client)
    digest = hashlib.sha256("Envoyer le message".encode("utf-8")).hexdigest()[:12]
    journal.write(
        JournalEntry(operation_id="op", tool="press_key", result="ok", mutating=True, key="Enter", target_role="button", target_digest=digest)
    )
    [line] = read_lines(paths.project)
    assert (line["key"], line["target_role"], line["target_digest"]) == ("Enter", "button", digest)
    assert "Envoyer" not in json.dumps(line)


@pytest.mark.parametrize(
    ("key", "role", "digest", "expected"),
    [
        ("Enter", "button", "0123456789ab", ("Enter", "button", "0123456789ab")),
        ("F5", "button", "0123456789ab", ("other", "button", "0123456789ab")),
        ("Enter", "Payer maintenant", "0123456789ab", ("Enter", "other", "0123456789ab")),
        ("Enter", "link", "Payer maintenant", ("Enter", "link", None)),
        ("Enter", "link", "0123456789abcdef", ("Enter", "link", None)),
    ],
)
def test_the_key_the_role_and_the_digest_come_from_closed_lists_or_say_other(
    tmp_path: Path, key: str, role: str, digest: str, expected: tuple[str, str, str | None]
) -> None:
    paths, _fake, volume = mounted_volume(tmp_path)
    Journal(volume, client).write(
        JournalEntry(operation_id="op", tool="press_key", result="ok", mutating=True, key=key, target_role=role, target_digest=digest)
    )
    [line] = read_lines(paths.project)
    assert (line.get("key"), line.get("target_role"), line.get("target_digest")) == expected
    assert "Payer" not in json.dumps(line)


def test_the_fields_of_a_call_are_gathered_for_its_final_line() -> None:
    fields = journal_module.CallFields()
    token = journal_module.CALL_FIELDS.set(fields)
    try:
        journal_module.call_fields()["key"] = "Enter"
    finally:
        journal_module.CALL_FIELDS.reset(token)
    assert fields["key"] == "Enter"
    # Hors d'un appel, les champs vont dans un dictionnaire jeté : rien ne fuit d'un appel vers un autre.
    journal_module.call_fields()["key"] = "Tab"
    assert journal_module.call_fields() == {}


def test_a_write_detected_leaves_its_signals_and_its_count_in_the_gates_and_nothing_else_is_written(tmp_path: Path) -> None:
    paths, _fake, volume = mounted_volume(tmp_path)
    journal = Journal(volume, client)
    journal.write(
        JournalEntry(
            operation_id="op-w",
            tool="click",
            result="ok",
            mutating=True,
            origin="https://example.invalid",
            signals=("write_detected", "write_to_unlisted_origin", "declared_category_contradicted", "not-a-signal<x>"),
            writes=3,
        )
    )
    [entry] = read_lines(paths.project)
    assert entry["gates"]["signals"] == ["write_detected", "write_to_unlisted_origin", "declared_category_contradicted"]
    assert entry["gates"]["writes"] == 3


def test_the_detail_of_the_writes_is_kept_as_short_closed_lines_and_nothing_else(tmp_path: Path) -> None:
    paths, _fake, volume = mounted_volume(tmp_path)
    Journal(volume, client).write(
        JournalEntry(
            operation_id="op-d",
            tool="click",
            result="ok",
            mutating=True,
            origin="https://example.invalid",
            signals=("write_detected",),
            writes=2,
            write_detail=("2 POST Fetch https://example.invalid no_declaration", "1 POST Ping https://x.invalid?a=b#c not_fetch", "x" * 500),
        )
    )
    [entry] = read_lines(paths.project)
    assert entry["gates"]["write_detail"] == ["2 POST Fetch https://example.invalid no_declaration"]


def test_a_group_of_writes_carries_its_state_and_only_a_known_state(tmp_path: Path) -> None:
    paths, _fake, volume = mounted_volume(tmp_path)
    Journal(volume, client).write(
        JournalEntry(
            operation_id="op-s",
            tool="click",
            result="ok",
            mutating=True,
            origin="https://example.invalid",
            signals=("write_detected",),
            writes=3,
            write_detail=(
                "1 POST Fetch https://example.invalid body_write sent",
                "1 POST Fetch https://example.invalid body_write failed",
                "1 POST Fetch https://example.invalid body_write interrupted",
                "1 POST Fetch https://example.invalid body_write delivered",
            ),
            executed=True,
            effect="partial",
        )
    )
    [entry] = read_lines(paths.project)
    assert [line.rsplit(" ", 1)[1] for line in entry["gates"]["write_detail"]] == ["sent", "failed", "interrupted"]
    assert entry["executed"] is True and entry["effect"] == "partial"


def test_the_answer_of_the_site_is_journaled_as_a_code_and_a_word_of_the_closed_list(tmp_path: Path) -> None:
    paths, _fake, volume = mounted_volume(tmp_path)
    line = "1 POST XHR https://example.invalid body_write sent"
    Journal(volume, client).write(
        JournalEntry(
            operation_id="op-a",
            tool="click",
            result="ok",
            mutating=True,
            signals=("write_detected",),
            writes=4,
            write_detail=(f"{line} 403", f"{line} network_error", f"{line} 403 /account?token=planted", f"{line} planted-body"),
            executed=True,
            effect="sent",
            answer="rejected",
        )
    )
    Journal(volume, client).write(JournalEntry(operation_id="op-b", tool="click", result="ok", mutating=True, executed=True, effect="sent", answer="what the page says"))
    first, second = read_lines(paths.project)
    assert first["answer"] == "rejected"
    assert first["gates"]["write_detail"] == [f"{line} 403", f"{line} network_error"]
    assert "answer" not in second


def test_an_effect_that_is_not_a_known_one_is_not_written(tmp_path: Path) -> None:
    paths, _fake, volume = mounted_volume(tmp_path)
    Journal(volume, client).write(JournalEntry(operation_id="op-e", tool="click", result="ok", mutating=True, executed=True, effect="whatever the page says"))
    [entry] = read_lines(paths.project)
    assert "effect" not in entry


def test_an_entry_without_a_write_keeps_the_gates_it_always_had(tmp_path: Path) -> None:
    paths, _fake, volume = mounted_volume(tmp_path)
    Journal(volume, client).write(JournalEntry(operation_id="op-n", tool="click", result="ok", mutating=True, origin="https://example.invalid"))
    [entry] = read_lines(paths.project)
    assert "signals" not in entry["gates"] and "writes" not in entry["gates"]


def test_the_rule_of_a_floor_for_an_unlisted_site_is_a_name_the_journal_accepts(tmp_path: Path) -> None:
    paths, _fake, volume = mounted_volume(tmp_path)
    Journal(volume, client).write(
        JournalEntry(operation_id="op-r", tool="click", result="decided", mutating=True, origin="https://example.invalid", category="submit", decision="ask", mode="bypass", rule="unlisted_origin")
    )
    [entry] = read_lines(paths.project)
    assert entry["gates"]["rule"] == "unlisted_origin"


def test_the_destinations_are_kept_as_origins_only_and_what_is_not_an_origin_is_dropped(tmp_path: Path) -> None:
    paths, _fake, volume = mounted_volume(tmp_path)
    Journal(volume, client).write(
        JournalEntry(
            operation_id="op-dest",
            tool="click",
            result="ok",
            mutating=True,
            origin="https://example.invalid",
            destinations={
                "unlisted": ["https://aplus.example.invalid", "https://x.example.invalid/chemin?jeton=1", "<script>alert(1)</script>", "adresse illisible"],
                "listed": ["https://example.invalid:8443", "https://a.example.invalid", "https://b.example.invalid", "https://c.example.invalid"],
                "more": 7,
            },
        )
    )
    [entry] = read_lines(paths.project)
    assert entry["gates"]["destinations"] == {
        "unlisted": ["https://aplus.example.invalid", "adresse illisible"],
        "listed": ["https://example.invalid:8443", "https://a.example.invalid"],
        "more": 7,
    }


@pytest.mark.parametrize("value", ["https://example.invalid", ["https://example.invalid"], {"unlisted": "https://example.invalid", "listed": []}, {"unlisted": [], "listed": 3}])
def test_a_destinations_value_that_is_not_the_closed_form_is_not_written(tmp_path: Path, value: object) -> None:
    paths, _fake, volume = mounted_volume(tmp_path)
    Journal(volume, client).write(JournalEntry(operation_id="op-d2", tool="click", result="ok", mutating=True, origin="https://example.invalid", destinations=value))  # type: ignore[arg-type]
    [entry] = read_lines(paths.project)
    assert "destinations" not in entry["gates"]
