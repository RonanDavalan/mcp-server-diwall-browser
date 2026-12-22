"""Le résultat d'un geste dit ce qui s'est passé : ce qui a atteint la page (``executed``), ce qui a quitté le navigateur (``effect``)
et l'état de chaque écriture vue (envoyée, échouée, interrompue), sans navigateur.

Les mêmes faits sont joués contre un vrai navigateur dans test_gesture_result_integration.py, que la suite sans navigateur ne lance pas.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import pytest
from fixtures.action_pages import neutral_page
from test_actions import ORIGIN, Bench, bench, mark_of, open_dialog_on, refused  # noqa: F401 - bench is a fixture
from test_click_moving_page import move_at_the_first_pointer_movement, shifting_page
from test_click_target_changed import CLOSE, closing_page, rename_at

from mcp_server_diwall_browser.confirm import ConfirmationDecision
from mcp_server_diwall_browser.journal import CALL_FIELDS, CallFields


@pytest.fixture(autouse=True)
def quick_silence(bench: Bench) -> None:  # noqa: F811
    bench.context.write_silence_s = 0.05
    bench.context.write_max_s = 0.5


@contextmanager
def a_call() -> Iterator[CallFields]:
    """Ce que le serveur pose pour la durée d'un appel : les champs que l'action ajoute à sa ligne finale et à son résultat."""
    fields = CallFields()
    token = CALL_FIELDS.set(fields)
    try:
        yield fields
    finally:
        CALL_FIELDS.reset(token)


def the_click_writes(bench: Bench, *requests: tuple[str, str, str]) -> None:  # noqa: F811
    async def on_click(target_id: str, hit_id: int) -> None:
        for request_id, method, url in requests:
            await bench.browser.pause(target_id, request_id, method, url)

    bench.browser.on_click = on_click


async def click(bench: Bench, name: str = "Envoyer", **arguments: Any) -> Any:  # noqa: F811
    tab, snapshot = await bench.show(neutral_page())
    return await bench.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, name), intent="test", **arguments)


# --- executed : ce que la page a reçu ----------------------------------------------------------------------------------------


async def test_a_click_that_reached_the_page_is_executed(bench: Bench) -> None:  # noqa: F811
    with a_call() as fields:
        await click(bench)
    assert fields["executed"] is True


async def test_a_click_on_a_mark_the_observation_does_not_hold_is_not_executed(bench: Bench) -> None:  # noqa: F811
    tab, snapshot = await bench.show(neutral_page())
    with a_call() as fields:
        await refused("element_stale", bench.actions.click(tab.tab_id, snapshot.snapshot_id, 999, intent="test"))
    assert fields["executed"] is False


async def test_a_click_the_operator_refuses_before_the_press_is_not_executed(bench: Bench) -> None:  # noqa: F811
    bench.channel.decision = ConfirmationDecision.DENIED
    with a_call() as fields:
        await refused("confirmation_denied", click(bench, intent_category="submit"))
    assert fields["executed"] is False
    assert bench.gestures() == []


async def test_a_click_on_a_page_that_moved_under_the_pointer_is_not_executed_although_the_pointer_moved(bench: Bench) -> None:  # noqa: F811
    page, move = shifting_page()
    move_at_the_first_pointer_movement(bench, move)
    tab, snapshot = await bench.show(page)
    with a_call() as fields:
        await refused("element_obscured", bench.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Go"), intent="test"))
    assert [params["type"] for _, params in bench.browser.mouse] == ["mouseMoved"]
    assert fields["executed"] is False


async def test_a_press_cancelled_before_the_page_received_it_is_not_executed(bench: Bench) -> None:  # noqa: F811
    page, target = closing_page()
    tab, snapshot = await bench.show(page)
    rename_at(bench, "mousePressed", target, after=False)
    with a_call() as fields:
        await refused("element_stale", bench.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, CLOSE), intent="test"))
    assert fields["executed"] is False


async def test_a_press_the_page_received_before_the_click_was_cancelled_is_executed(bench: Bench) -> None:  # noqa: F811
    page, target = closing_page()
    tab, snapshot = await bench.show(page)
    rename_at(bench, "mousePressed", target, after=True)
    with a_call() as fields:
        await refused("element_stale", bench.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, CLOSE), intent="test"))
    assert fields["executed"] is True


async def test_a_button_renamed_by_the_effect_of_its_click_answers_ok_and_is_executed(bench: Bench) -> None:  # noqa: F811
    page, target = closing_page()
    tab, snapshot = await bench.show(page)
    rename_at(bench, "mouseReleased", target, after=True)
    with a_call() as fields:
        outcome = await bench.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, CLOSE), intent="test")
    assert any(notice.startswith("page_changed_after_click") for notice in outcome.server["notices"])
    assert fields["executed"] is True


async def test_a_choice_the_page_does_not_hold_is_not_executed_and_a_choice_made_is(bench: Bench) -> None:  # noqa: F811
    tab, snapshot = await bench.show(neutral_page())
    with a_call() as fields:
        await refused("option_not_found", bench.actions.select_option(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Pays"), "Atlantide", intent="test"))
    assert fields["executed"] is False
    with a_call() as fields:
        await bench.actions.select_option(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Pays"), "Belgique", intent="test")
    assert fields["executed"] is True


async def test_a_text_typed_is_executed_and_a_field_that_is_not_one_is_not(bench: Bench) -> None:  # noqa: F811
    tab, snapshot = await bench.show(neutral_page())
    with a_call() as fields:
        await bench.actions.fill(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Pseudonyme"), text="Ronan", intent="test")
    assert fields["executed"] is True
    with a_call() as fields:
        await refused("unsupported_element", bench.actions.fill(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Envoyer"), text="x", intent="test"))
    assert fields["executed"] is False


async def test_a_key_the_guard_cancelled_before_the_page_received_it_is_not_executed(bench: Bench) -> None:  # noqa: F811
    page, target = closing_page()
    tab, snapshot = await bench.show(page)
    bench.browser.before_input = lambda target_id: setattr(target, "name", "Envoyer le virement")
    with a_call() as fields:
        await refused("element_stale", bench.actions.press_key(tab.tab_id, "Enter", snapshot_id=snapshot.snapshot_id, mark=mark_of(snapshot, CLOSE), intent="test"))
    assert fields["executed"] is False


async def test_a_click_that_the_window_before_the_press_allowed_is_executed(bench: Bench) -> None:  # noqa: F811
    with a_call() as fields:
        await click(bench, intent_category="submit")
    assert len(bench.channel.texts) == 1
    assert fields["executed"] is True


# --- effect et l'état des écritures ---------------------------------------------------------------------------------------------


async def test_a_click_that_makes_the_page_write_says_the_write_was_sent(bench: Bench) -> None:  # noqa: F811
    the_click_writes(bench, ("w1", "POST", ORIGIN + "/write"))
    with a_call() as fields:
        outcome = await click(bench)
    assert fields["effect"] == "sent"
    assert outcome.gate["writes"] == 1
    assert outcome.gate["write_detail"][0].endswith(" sent")
    assert "continue:w1" in bench.browser.fetch_log()


def the_click_submits_a_form(bench: Bench) -> None:  # noqa: F811
    async def on_click(target_id: str, hit_id: int) -> None:
        await bench.browser.pause(target_id, "f1", "POST", ORIGIN + "/write", "Document")

    bench.browser.on_click = on_click


async def test_a_refused_form_submission_is_said_not_sent(bench: Bench) -> None:  # noqa: F811
    the_click_submits_a_form(bench)
    bench.channel.decision = ConfirmationDecision.DENIED
    with a_call() as fields:
        await refused("confirmation_denied", click(bench))
    assert fields["effect"] == "not_sent" and fields["answer"] == "none_seen"


async def test_a_refused_form_submission_on_a_page_a_service_worker_holds_is_said_unknown(bench: Bench) -> None:  # noqa: F811
    the_click_submits_a_form(bench)
    bench.browser.worker_controlled = True
    bench.channel.decision = ConfirmationDecision.DENIED
    with a_call() as fields:
        await refused("confirmation_denied", click(bench))
    assert fields["effect"] == "unknown"


async def test_a_write_the_operator_refuses_is_said_failed_and_the_error_carries_it(bench: Bench) -> None:  # noqa: F811
    the_click_writes(bench, ("w1", "POST", ORIGIN + "/write"), ("w2", "PUT", ORIGIN + "/write"))
    bench.channel.decision = ConfirmationDecision.DENIED
    with a_call() as fields:
        error = await refused("confirmation_denied", click(bench))
    assert fields["executed"] is True
    # Un script a vu l'échec et peut renvoyer après la levée.
    assert fields["effect"] == "unknown"
    assert all(line.endswith(" failed") for line in error.extra_server["gate"]["write_detail"])
    assert error.extra_server["gate"]["writes"] == 2


async def test_a_page_without_a_write_says_none_was_seen(bench: Bench) -> None:  # noqa: F811
    with a_call() as fields:
        await click(bench)
    assert fields["effect"] == "none_seen"


async def test_a_request_the_browser_no_longer_knows_when_it_is_released_is_said_interrupted(bench: Bench) -> None:  # noqa: F811
    the_click_writes(bench, ("w1", "POST", ORIGIN + "/write"))
    bench.browser.fetch_gone.add("w1")
    with a_call() as fields:
        outcome = await click(bench)
    assert fields["effect"] == "unknown"
    assert outcome.gate["write_detail"][0].endswith(" interrupted")


async def test_some_writes_sent_and_some_failed_are_said_partial(bench: Bench) -> None:  # noqa: F811
    seen: dict[str, str] = {}

    async def on_click(target_id: str, hit_id: int) -> None:
        seen["target"] = target_id
        await bench.browser.pause(target_id, "w1", "POST", ORIGIN + "/write")

    bench.browser.on_click = on_click

    async def while_the_window_is_open() -> None:
        await bench.browser.pause(seen["target"], "late-unlisted", "POST", "https://tiers.example.test/collecte")

    bench.channel.on_ask = while_the_window_is_open
    with a_call() as fields:
        outcome = await click(bench)
    assert fields["effect"] == "partial"
    assert sorted(line.rsplit(" ", 1)[1] for line in outcome.gate["write_detail"]) == ["failed", "sent"]


async def test_two_writes_of_the_same_kind_to_the_same_site_are_one_line_with_their_count_and_their_state(bench: Bench) -> None:  # noqa: F811
    the_click_writes(bench, ("w1", "POST", ORIGIN + "/write"), ("w2", "POST", ORIGIN + "/write"))
    outcome = await click(bench)
    [line] = outcome.gate["write_detail"]
    assert re.fullmatch(r"2 POST Fetch https?://\S+ [a-z_]+ sent", line), line


async def test_a_gesture_that_did_not_reach_the_page_has_no_effect_to_say(bench: Bench) -> None:  # noqa: F811
    bench.channel.decision = ConfirmationDecision.DENIED
    with a_call() as fields:
        await refused("confirmation_denied", click(bench, intent_category="submit"))
    assert "effect" not in fields


async def test_the_answer_to_a_dialog_is_executed_whether_it_is_accepted_or_dismissed(bench: Bench) -> None:  # noqa: F811
    for accept in (False, True):
        tab = await open_dialog_on(bench, neutral_page(), "Continuer ?")
        with a_call() as fields:
            await bench.actions.handle_dialog(tab.tab_id, accept)
        assert fields["executed"] is True, accept
