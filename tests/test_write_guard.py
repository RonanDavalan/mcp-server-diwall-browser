"""La garde des envois contre le faux navigateur : l'ordre des appels de suspension, ce qui est retenu, ce qui repart."""

from __future__ import annotations

import asyncio
import time

import pytest
from fixtures.action_pages import neutral_page
from test_actions import ORIGIN, URL, Bench, bench, mark_of, refused  # noqa: F401 - bench is a fixture

from mcp_server_diwall_browser.confirm import ConfirmationDecision
from mcp_server_diwall_browser.journal import CALL_FIELDS, CallFields
from mcp_server_diwall_browser.output import ToolError


@pytest.fixture(autouse=True)
def quick_silence(bench: Bench) -> None:  # noqa: F811
    bench.context.write_silence_s = 0.05
    bench.context.write_max_s = 0.5
    bench.context.write_arm_s = 0.0


def make_the_click_write(bench: Bench, tab_target: str, *requests: tuple[str, str, str]) -> None:  # noqa: F811
    """Le clic fait faire à la page ces requêtes (identifiant, méthode, adresse)."""

    async def on_click(target_id: str, hit_id: int) -> None:
        for request_id, method, url in requests:
            await bench.browser.pause(target_id, request_id, method, url)

    bench.browser.on_click = on_click


async def clicked(bench: Bench, name: str = "Envoyer", **arguments: object):  # noqa: ANN201, F811
    tab, snapshot = await bench.show(neutral_page())
    return await bench.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, name), intent="test", **arguments)


def suspension(bench: Bench) -> list[str]:  # noqa: F811
    return [call for call in bench.browser.fetch_log()]


async def test_the_suspension_is_posed_before_the_gesture_and_lifted_after_the_decision(bench: Bench) -> None:  # noqa: F811
    make_the_click_write(bench, "", ("r1", "POST", ORIGIN + "/write"))
    await clicked(bench)
    methods = [m for m in bench.cdp.methods() if m in ("Fetch.enable", "Fetch.disable", "Input.dispatchMouseEvent")]
    assert methods[0] == "Fetch.enable" and methods[-1] == "Fetch.disable"
    assert methods.index("Input.dispatchMouseEvent") > methods.index("Fetch.enable")


async def test_the_suspension_carries_the_focus_emulation_and_lifts_it_with_the_suspension(bench: Bench) -> None:  # noqa: F811
    make_the_click_write(bench, "", ("r1", "POST", ORIGIN + "/write"))
    await clicked(bench)
    calls = [m for m in bench.cdp.methods() if m in ("Fetch.enable", "Fetch.disable", "Emulation.setFocusEmulationEnabled")]
    assert calls == ["Fetch.enable", "Emulation.setFocusEmulationEnabled", "Fetch.disable", "Emulation.setFocusEmulationEnabled"]
    asked = [m.get("params", {}).get("enabled") for m in bench.cdp.received if m.get("method") == "Emulation.setFocusEmulationEnabled"]
    assert asked == [True, False]


async def test_a_request_that_does_not_write_is_continued_at_once_and_opens_no_window(bench: Bench) -> None:  # noqa: F811
    make_the_click_write(bench, "", ("r1", "GET", ORIGIN + "/image.png"), ("r2", "GET", ORIGIN + "/data"))
    outcome = await clicked(bench)
    assert bench.channel.texts == []
    assert suspension(bench).count("continue:r1") == 1 and "continue:r2" in suspension(bench)
    assert not any(call.startswith("fail:") for call in suspension(bench))
    assert "signals" not in outcome.gate


async def test_a_write_is_held_until_the_operator_answers_and_a_refusal_fails_it_on_the_browser_side(bench: Bench) -> None:  # noqa: F811
    make_the_click_write(bench, "", ("r1", "GET", ORIGIN + "/a"), ("w1", "POST", ORIGIN + "/write"), ("w2", "PUT", ORIGIN + "/write"))
    bench.channel.decision = ConfirmationDecision.DENIED
    error = await refused("confirmation_denied", clicked(bench))
    log = suspension(bench)
    assert "continue:r1" in log
    assert "fail:w1:Aborted" in log and "fail:w2:Aborted" in log
    assert "continue:w1" not in log and "continue:w2" not in log
    assert len(bench.channel.texts) == 1 and "Cela envoie des données à un site." in bench.channel.texts[0]
    assert error.extra_server["gate"]["signals"] == ["write_detected"] and error.extra_server["gate"]["writes"] == 2


async def test_a_granted_write_is_continued_and_the_result_carries_the_signal(bench: Bench) -> None:  # noqa: F811
    make_the_click_write(bench, "", ("w1", "POST", ORIGIN + "/write"))
    outcome = await clicked(bench)
    assert "continue:w1" in suspension(bench) and not any(call.startswith("fail:") for call in suspension(bench))
    assert outcome.gate["signals"] == ["write_detected"] and outcome.gate["writes"] == 1
    assert {**outcome.gate, **outcome.permission}["confirmation"] == "granted"


async def test_a_write_to_a_site_the_list_does_not_admit_names_it(bench: Bench) -> None:  # noqa: F811
    make_the_click_write(bench, "", ("w1", "POST", "https://tiers.example.test/collecte"))
    await clicked(bench)
    text = bench.channel.texts[0]
    assert "Données envoyées à : tiers.example.test — site que vous n'avez pas autorisé" in text
    assert "/collecte" not in text


async def test_a_request_the_page_makes_after_the_decision_follows_the_decision(bench: Bench) -> None:  # noqa: F811
    async def on_click(target_id: str, hit_id: int) -> None:
        await bench.browser.pause(target_id, "w1", "POST", ORIGIN + "/write")

    bench.browser.on_click = on_click

    async def late() -> None:
        await asyncio.sleep(0.01)

    bench.channel.on_ask = late
    await clicked(bench)
    assert suspension(bench).count("continue:w1") == 1


async def test_a_write_that_arrives_while_the_window_is_open_goes_out_only_to_a_site_the_list_admits(bench: Bench) -> None:  # noqa: F811
    seen: dict[str, str] = {}

    async def on_click(target_id: str, hit_id: int) -> None:
        seen["target"] = target_id
        await bench.browser.pause(target_id, "w1", "POST", ORIGIN + "/write")

    bench.browser.on_click = on_click

    async def while_the_window_is_open() -> None:
        await bench.browser.pause(seen["target"], "late-listed", "POST", ORIGIN + "/other")
        await bench.browser.pause(seen["target"], "late-unlisted", "POST", "https://tiers.example.test/collecte")
        await asyncio.sleep(0.05)

    bench.channel.on_ask = while_the_window_is_open
    await clicked(bench)
    log = suspension(bench)
    assert "continue:w1" in log and "continue:late-listed" in log
    assert "fail:late-unlisted:Aborted" in log and "continue:late-unlisted" not in log


async def test_when_the_suspension_cannot_be_posed_the_gesture_does_not_leave(bench: Bench) -> None:  # noqa: F811
    bench.browser.fetch_error = "Fetch domain unavailable"
    error = await refused("write_guard_unavailable", clicked(bench))
    assert "rien n'a été cliqué" in error.message
    assert "Input.dispatchMouseEvent" not in bench.cdp.methods()


async def test_a_gesture_that_fails_fails_the_requests_it_held_and_lifts_the_suspension(bench: Bench) -> None:  # noqa: F811
    make_the_click_write(bench, "", ("w1", "POST", ORIGIN + "/write"))
    bench.channel.decision = ConfirmationDecision.CANCELLED
    await refused("confirmation_cancelled", clicked(bench))
    assert "fail:w1:Aborted" in suspension(bench)
    assert suspension(bench)[-1] == "Fetch.disable" or "Fetch.disable" in suspension(bench)


async def test_a_granted_write_is_journaled_as_executed_and_a_refused_one_is_not(bench: Bench) -> None:  # noqa: F811
    fields = CallFields()
    token = CALL_FIELDS.set(fields)
    try:
        make_the_click_write(bench, "", ("w1", "POST", ORIGIN + "/write"))
        await clicked(bench)
    finally:
        CALL_FIELDS.reset(token)
    assert bench.context.requests.last is not None and bench.context.requests.last["executed"] is True
    assert fields["executed"] is True

    make_the_click_write(bench, "", ("w2", "POST", ORIGIN + "/write"))
    bench.channel.decision = ConfirmationDecision.DENIED
    await refused("confirmation_denied", clicked(bench))
    assert bench.context.requests.last["executed"] is False


async def test_the_gesture_waits_for_the_suspension_to_be_armed(bench: Bench) -> None:  # noqa: F811
    bench.context.write_arm_s = 0.3
    stamps: dict[str, float] = {}

    async def on_click(target_id: str, hit_id: int) -> None:
        stamps["click"] = time.monotonic()

    bench.browser.on_click = on_click
    original = bench.registry.suspend_requests

    async def stamped(tab):  # noqa: ANN001, ANN202
        await original(tab)
        stamps["suspended"] = time.monotonic()

    bench.registry.suspend_requests = stamped  # type: ignore[method-assign]
    await clicked(bench)
    assert stamps["click"] - stamps["suspended"] >= 0.29
