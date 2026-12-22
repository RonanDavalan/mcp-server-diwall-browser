"""Le résumé de ce que le site a répondu, et quand « non parti » ne se dit pas ; sans navigateur."""

from __future__ import annotations

import pytest

from mcp_server_diwall_browser.gate import (
    WRITE_FAILED,
    WRITE_SENT,
    WriteRequest,
    another_way_for,
    answer_of,
    effect_of,
)


def write(answer: str = "", resource_type: str = "XHR") -> WriteRequest:
    return WriteRequest("w", "POST", resource_type, None, "body_write", answer)


@pytest.mark.parametrize(
    ("answers", "summary"),
    [
        (["200", "302"], "answered"),
        (["200", "403"], "rejected"),
        (["500", "network_error"], "rejected"),
        (["200", "network_error"], "failed"),
        (["200", ""], "none_seen"),
        ([], "none_seen"),
    ],
)
def test_the_summary_says_answered_only_when_every_released_write_was(answers: list[str], summary: str) -> None:
    assert answer_of([(write(answer), WRITE_SENT) for answer in answers]) == summary


def test_a_write_the_server_failed_has_no_answer_to_summarize() -> None:
    assert answer_of([(write("403"), WRITE_FAILED)]) == "none_seen"


def test_not_sent_is_said_only_when_every_failed_write_was_a_form_submission() -> None:
    assert effect_of([WRITE_FAILED], another_way=another_way_for([write(resource_type="Document")])) == "not_sent"
    assert effect_of([WRITE_FAILED] * 2, another_way=another_way_for([write(resource_type="Document"), write()])) == "unknown"
    assert effect_of([WRITE_SENT], another_way=True) == "sent"
    assert effect_of([], another_way=True) == "none_seen"
