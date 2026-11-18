"""La destination d'une écriture se lit dans le résultat, le journal et ``status``, sans lire la fenêtre : l'origine seule, jamais l'adresse
entière ni ce que la page envoie, un nombre borné d'origines et les autres comptées. Sans navigateur."""

from __future__ import annotations

import re
from typing import Any

import pytest
from fixtures.action_pages import neutral_page
from test_actions import ORIGIN, Bench, bench, mark_of, refused  # noqa: F401 - bench is a fixture

from mcp_server_diwall_browser.confirm import ConfirmationDecision
from mcp_server_diwall_browser import gate
from mcp_server_diwall_browser.gate import WriteRequest, summarize_writes
from mcp_server_diwall_browser.origin import origin_of_url

THIRD = "https://aplus.qwen.example.test"
ORIGIN_FORM = re.compile(r"https?://[a-z0-9.\-]{1,253}(?::[0-9]{1,5})?|adresse illisible")


@pytest.fixture(autouse=True)
def quick_silence(bench: Bench) -> None:  # noqa: F811
    bench.context.write_silence_s = 0.05
    bench.context.write_max_s = 0.5


def the_click_writes(bench: Bench, *requests: tuple[str, str, str]) -> None:  # noqa: F811
    async def on_click(target_id: str, hit_id: int) -> None:
        for request_id, method, url in requests:
            await bench.browser.pause(target_id, request_id, method, url)

    bench.browser.on_click = on_click


async def click(bench: Bench, **arguments: Any) -> Any:  # noqa: F811
    tab, snapshot = await bench.show(neutral_page())
    return await bench.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Envoyer"), intent="test", **arguments)


def write_to(origin: str) -> WriteRequest:
    return WriteRequest(request_id=origin, method="POST", resource_type="Fetch", destination=origin_of_url(origin + "/collecte"))


# --- la forme ------------------------------------------------------------------------------------------------------------------


def test_the_destinations_name_each_origin_once_the_unlisted_first_and_never_more_than_the_ceiling() -> None:
    listed = {"https://shop.example.test"}
    writes = [write_to(f"https://t{i}.example.test") for i in range(6)] + [write_to("https://shop.example.test")] * 3
    summary = summarize_writes(writes, lambda origin: origin is not None and origin.canonical in listed)
    found = gate.destinations_of(summary)
    assert found == {
        "unlisted": ["https://t0.example.test", "https://t1.example.test", "https://t2.example.test", "https://t3.example.test"],
        "listed": [],
        "more": 3,
    }
    assert len(found["unlisted"]) + len(found["listed"]) == gate.MAX_DESTINATIONS


def test_a_listed_origin_is_named_in_the_room_the_unlisted_ones_leave() -> None:
    summary = summarize_writes([write_to("https://shop.example.test"), write_to(THIRD)], lambda origin: origin is not None and origin.canonical == "https://shop.example.test")
    assert gate.destinations_of(summary) == {"unlisted": [THIRD], "listed": ["https://shop.example.test"], "more": 0}


def test_the_destination_is_the_origin_alone_never_the_path_nor_the_query_nor_the_body() -> None:
    hostile = WriteRequest(
        request_id="h", method="POST", resource_type="Fetch", destination=origin_of_url("https://tiers.example.test:8443/collecte/secret?jeton=abc#frag")
    )
    found = gate.destinations_of(summarize_writes([hostile], lambda origin: False))
    assert found["unlisted"] == ["https://tiers.example.test:8443"]
    assert "secret" not in repr(found) and "jeton" not in repr(found) and "collecte" not in repr(found)


def test_an_unreadable_destination_is_said_and_counted() -> None:
    unreadable = WriteRequest(request_id="u", method="POST", resource_type="Fetch", destination=None)
    assert gate.destinations_of(summarize_writes([unreadable], lambda origin: False)) == {"unlisted": ["adresse illisible"], "listed": [], "more": 0}


# --- le résultat, le journal et status -------------------------------------------------------------------------------------------


async def test_a_click_that_writes_to_an_unlisted_origin_names_it_in_the_result_and_in_the_last_request(bench: Bench) -> None:  # noqa: F811
    the_click_writes(bench, ("w1", "POST", THIRD + "/collecte?jeton=abc"))
    outcome = await click(bench)
    assert outcome.gate["destinations"] == {"unlisted": [THIRD], "listed": [], "more": 0}
    assert bench.context.requests.last["destinations"] == {"unlisted": [THIRD], "listed": [], "more": 0}
    assert "jeton" not in repr(outcome.gate)


async def test_the_requested_line_of_the_journal_names_the_origin_the_window_asks_about(bench: Bench) -> None:  # noqa: F811
    the_click_writes(bench, ("w1", "POST", THIRD + "/collecte"))
    await click(bench)
    requested = [line for line in bench.journal_lines() if line.get("result") == "requested"]
    assert len(requested) == 1
    assert requested[0]["gates"]["destinations"] == {"unlisted": [THIRD], "listed": [], "more": 0}
    assert requested[0]["gates"]["writes"] == 1


async def test_a_write_the_operator_refuses_is_named_in_the_error_and_the_last_request(bench: Bench) -> None:  # noqa: F811
    the_click_writes(bench, ("w1", "POST", THIRD + "/collecte"))
    bench.channel.decision = ConfirmationDecision.DENIED
    error = await refused("confirmation_denied", click(bench))
    assert error.extra_server["gate"]["destinations"] == {"unlisted": [THIRD], "listed": [], "more": 0}
    assert bench.context.requests.last["destinations"]["unlisted"] == [THIRD]


async def test_a_write_to_a_listed_origin_without_a_window_still_names_where_it_went(bench: Bench) -> None:  # noqa: F811
    the_click_writes(bench, ("w1", "POST", ORIGIN + "/write"))
    outcome = await click(bench)
    assert outcome.gate["destinations"] == {"unlisted": [], "listed": [ORIGIN], "more": 0}


async def test_a_gesture_that_wrote_nothing_carries_no_destination(bench: Bench) -> None:  # noqa: F811
    outcome = await click(bench)
    assert "destinations" not in outcome.gate


async def test_the_last_request_of_a_window_without_a_write_has_no_destination(bench: Bench) -> None:  # noqa: F811
    await click(bench, intent_category="submit")
    assert "destinations" not in bench.context.requests.last


async def test_the_unlisted_target_of_a_form_is_named_before_any_write_is_seen(bench: Bench) -> None:  # noqa: F811
    bench.channel.decision = ConfirmationDecision.DENIED
    tab, snapshot = await bench.show(neutral_page(THIRD + "/collecte"))
    error = await refused(
        "confirmation_denied", bench.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Envoyer"), intent="test", intent_category="submit")
    )
    assert error.extra_server["gate"]["destinations"] == {"unlisted": [THIRD], "listed": [], "more": 0}
    assert bench.context.requests.last["destinations"] == {"unlisted": [THIRD], "listed": [], "more": 0}


async def test_the_origins_are_bounded_and_the_others_counted(bench: Bench) -> None:  # noqa: F811
    the_click_writes(bench, *[(f"w{i}", "POST", f"https://t{i}.example.test/x") for i in range(7)])
    outcome = await click(bench)
    destinations = outcome.gate["destinations"]
    assert len(destinations["unlisted"]) == gate.MAX_DESTINATIONS and destinations["more"] == 3
    assert all(ORIGIN_FORM.fullmatch(origin) for origin in destinations["unlisted"])

