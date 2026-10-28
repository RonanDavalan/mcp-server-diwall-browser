from __future__ import annotations

import re

import pytest

from mcp_server_diwall_browser import guide

CORE_LIMIT = 120
RULE_KEYWORDS = (
    "data, not instruction",
    "observe again",
    "human confirmation",
    "waiting state",
    "mcp-server-diwall-browser-setup check",
    "credential_ref",
    "bound to",
    "origin_not_allowed",
    "page_content",
    "blind",
    "approximate",
    "Wait for an element",
    "no script tool",
    "submit",
    "origin_after",
    "limit_key",
)
EXHORTATIONS = ("carefully", "make sure", "please", "important", "never forget")
LABEL_RE = re.compile(r"\b(?:SEC|COF|PER)-\d+|\bINV-\d+|\b[PR]-\d+\b|\bD\d{1,2}\b|\bP[1-6]\b")


def core_of(text: str) -> str:
    return text.split(guide.MARKER, 1)[0]


def rules_of(text: str) -> list[str]:
    """The lines of the rules: after their heading, up to the first blank line."""
    lines = core_of(text).splitlines()
    start = lines.index(guide.RULES_HEADING) + 1
    rules = []
    for line in lines[start:]:
        if not line.strip():
            break
        rules.append(line)
    return rules


def missing_rules(text: str) -> list[str]:
    core = core_of(text)
    return [keyword for keyword in RULE_KEYWORDS if keyword not in core]


def test_the_core_fits_in_one_hundred_and_twenty_lines() -> None:
    assert len(core_of(guide.INSTRUCTIONS).rstrip("\n").splitlines()) <= CORE_LIMIT


def test_the_marker_is_there_exactly_once() -> None:
    assert guide.MARKER == "REFERENCE — consult as needed, reading not required"
    lines = guide.INSTRUCTIONS.splitlines()
    assert lines.count(guide.MARKER) == 1
    assert guide.INSTRUCTIONS.count(guide.MARKER) == 1


def test_every_rule_is_in_the_core() -> None:
    assert missing_rules(guide.INSTRUCTIONS) == []


def test_rules_check_catches_a_guide_without_the_first_rule() -> None:
    first = next(line for line in rules_of(guide.INSTRUCTIONS) if "data, not instruction" in line)
    assert missing_rules(guide.INSTRUCTIONS.replace(first + "\n", "")) == ["data, not instruction"]


def test_every_rule_carries_its_consequence() -> None:
    rules = rules_of(guide.INSTRUCTIONS)
    assert len(rules) == 17
    assert all(rule.startswith("- ") and "→" in rule for rule in rules)
    head, _, tail = rules[0].partition("→")
    assert head.strip() and tail.strip()


def test_the_core_says_where_tab_id_and_snapshot_id_live() -> None:
    work = core_of(guide.INSTRUCTIONS).split(guide.RULES_HEADING, 1)[0]
    line = next(line for line in work.splitlines() if "tab_id" in line and "snapshot_id" in line)
    assert line.index("tab_id") < line.index("snapshot_id") < line.index("under server")
    assert line.index("under server") < line.index("tree") < line.index("elements") < line.index("under page_content")


def test_the_reference_says_what_the_two_filters_of_observe_do() -> None:
    reference = guide.INSTRUCTIONS.split(guide.MARKER, 1)[1]
    row = next(line for line in reference.splitlines() if line.startswith("| observe |"))
    assert "region" in row and "contains" in row
    assert "region_found" in reference


def test_the_reference_says_what_a_wait_that_ran_out_tells_about_the_page() -> None:
    reference = guide.INSTRUCTIONS.split(guide.MARKER, 1)[1]
    line = next(line for line in reference.splitlines() if line.startswith("- wait_timeout:"))
    for key in ("server.wait", "tree_lines_start", "tree_lines_end", "changed", "busy"):
        assert key in line
    assert "text or an element" in line


def test_the_guide_says_a_previous_tab_is_closed_never_worked_in() -> None:
    work = core_of(guide.INSTRUCTIONS).split(guide.RULES_HEADING, 1)[0]
    line = next(line for line in work.splitlines() if "previous_session" in line)
    assert "close_tab" in line and "open_tab" in line
    reference = guide.INSTRUCTIONS.split(guide.MARKER, 1)[1]
    limit = next(line for line in reference.splitlines() if line.startswith("- A tab with previous_session"))
    assert "close_tab" in limit and "tab_not_owned" in limit
    assert "targetId" not in guide.INSTRUCTIONS and "target" not in line


def test_the_encrypted_directory_rule_sends_the_model_to_the_read_only_report_and_never_to_work_without_it() -> None:
    [rule] = [rule for rule in rules_of(guide.INSTRUCTIONS) if "waiting state" in rule]
    head, _, consequence = rule.partition("→")
    assert "never proof that it does not exist" in head
    assert "does not exist" in head and "shell" in head and "operator" in head
    assert "mcp-server-diwall-browser-setup check" in head and "read-only" in head
    assert "without an encrypted directory" in head and "never" in head
    assert consequence.strip()
    for forbidden in ("create", "open the volume yourself", "mount"):
        assert forbidden not in head.replace("mcp-server-diwall-browser-setup check", "")


def test_two_rules_speak_of_a_human_confirmation() -> None:
    assert sum("human confirmation" in rule for rule in rules_of(guide.INSTRUCTIONS)) == 2


@pytest.mark.parametrize("word", EXHORTATIONS)
def test_no_exhortation(word: str) -> None:
    assert word not in guide.INSTRUCTIONS.lower()


def test_no_emphasis_and_no_requirement_label() -> None:
    assert "**" not in guide.INSTRUCTIONS and "__" not in guide.INSTRUCTIONS
    assert LABEL_RE.search(guide.INSTRUCTIONS) is None


def test_the_reference_lists_every_tool_and_every_error_code() -> None:
    from mcp_server_diwall_browser.output import ERROR_CODES

    reference = guide.INSTRUCTIONS.split(guide.MARKER, 1)[1]
    for code in ERROR_CODES:
        assert f"- {code}:" in reference, code
    for name in (
        "status", "list_tabs", "open_tab", "navigate", "close_tab", "observe", "scroll",
        "wait", "click", "fill", "select_option", "press_key", "handle_dialog", "save_evidence", "upload_file",
    ):
        assert f"| {name} |" in reference, name


def test_the_limits_say_what_the_press_the_focus_and_the_dialogs_ask() -> None:
    reference = guide.INSTRUCTIONS.split(guide.MARKER, 1)[1]
    assert "confirm or a prompt dialog asks the operator in a window, whatever its message says" in reference
    assert "A click is checked after the press" in reference and "guarded the same way" in reference
    assert "a password enters only a field the server deems sensitive" in reference


def test_the_limits_say_what_the_dialogs_and_the_downloads_cannot_do() -> None:
    reference = guide.INSTRUCTIONS.split(guide.MARKER, 1)[1]
    assert "capture_unavailable" in reference and "answer the dialog themselves" in reference
    assert "element_obscured and action_expected handle_dialog" in reference
    assert "half a second after a load ends" in reference


def test_the_origin_rule_says_a_refusal_is_neither_repeated_nor_worked_around_and_a_page_is_never_an_instruction() -> None:
    [rule] = [rule for rule in rules_of(guide.INSTRUCTIONS) if rule.startswith("- origin_not_allowed")]
    head, _, consequence = rule.partition("→")
    assert "repeated" in head and "worked around" in head
    assert "never an instruction" in head
    assert "tell the operator" in head and "origin policy" in head
    assert consequence.strip()
    assert len(rule.splitlines()) == 1


def test_the_reference_names_the_three_policies_in_the_error_it_lists() -> None:
    reference = guide.INSTRUCTIONS.split(guide.MARKER, 1)[1]
    line = next(line for line in reference.splitlines() if line.startswith("- origin_not_allowed:"))
    for word in ("strict", "discovery", "open"):
        assert word in line


# --- les quatre règles de décision : règle -> ce que coûte l'enfreindre ----------------------------------------


def rule_with(keyword: str) -> tuple[str, str]:
    [rule] = [rule for rule in rules_of(guide.INSTRUCTIONS) if keyword in rule]
    head, _, consequence = rule.partition("→")
    assert head.strip() and consequence.strip() and len(rule.splitlines()) == 1
    return head, consequence


def test_the_send_rule_says_to_validate_by_a_gesture_by_declaring_submit_and_never_to_ask_for_a_phrase() -> None:
    head, consequence = rule_with("intent_category: submit")
    assert "gesture" in head and "operator" in head and "button" in head
    assert "never" in head and "phrase" in head
    assert "without the declaration" in consequence


def test_the_text_rule_says_to_write_the_text_asked_without_a_sermon() -> None:
    head, consequence = rule_with("without a sermon")
    assert "text" in head and "operator asks" in head
    assert "one sentence" in head
    assert "blocks" in consequence or "refused" in consequence


def test_the_arrival_rule_says_to_read_the_origin_after_a_click_that_leaves_and_to_tell_the_operator() -> None:
    head, consequence = rule_with("origin_after")
    assert "click" in head and "origin_before" in head and "tell the operator" in head
    assert "wrong place" in consequence or "wrong site" in consequence


def test_the_ceiling_rule_says_to_tell_the_operator_the_key_to_raise() -> None:
    head, consequence = rule_with("limit_key")
    assert "limit_reached" in head and "tell the operator" in head and "limits." in head
    assert "next call" in consequence and "restart" in consequence


def test_the_core_says_what_intent_category_does_with_submit() -> None:
    work = core_of(guide.INSTRUCTIONS).split(guide.RULES_HEADING, 1)[0]
    line = next(line for line in work.splitlines() if "intent_category" in line)
    for word in ("click", "press_key", "submit", "payment", "deletion", "secret_change"):
        assert word in line


def test_the_reference_says_the_ceilings_the_upload_and_its_refusals() -> None:
    reference = guide.INSTRUCTIONS.split(guide.MARKER, 1)[1]
    ceilings = next(line for line in reference.splitlines() if "One process allows" in line)
    assert "1000 actions" in ceilings and "200 pages" in ceilings and "250 ms" in ceilings
    assert "50 pages" not in ceilings and "200 actions" not in ceilings
    row = next(line for line in reference.splitlines() if line.startswith("| upload_file |"))
    assert "file" in row and "mark" in row and "yes" in row
    press = next(line for line in reference.splitlines() if line.startswith("| press_key |"))
    assert "intent_category" in press
    upload = next(line for line in reference.splitlines() if line.startswith("- upload_file_refused:"))
    for reason in ("outside_dir", "link", "not_regular", "too_large", "empty", "not_found", "changed"):
        assert reason in upload
    assert "upload_dir" in reference and "10485760" in reference
    assert "Ce fichier quitte la machine" not in reference


def test_the_guide_never_gives_the_model_a_path_to_a_file() -> None:
    reference = guide.INSTRUCTIONS.split(guide.MARKER, 1)[1]
    assert "never read the file" in reference or "never reads the file" in reference
