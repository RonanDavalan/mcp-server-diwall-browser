"""The server hides the frames of the document while it types or presses Enter, and refuses an input that no listener of the document saw reach its field."""

from __future__ import annotations

import pytest
from fixtures.action_pages import neutral_page
from test_actions import Bench, bench, mark_of, refused  # noqa: F401 - bench is a fixture

from mcp_server_diwall_browser.confirm import ConfirmationDecision


@pytest.fixture(autouse=True)
def quick_silence(bench: Bench) -> None:  # noqa: F811
    bench.context.write_silence_s = 0.05
    bench.context.write_max_s = 0.5


def script_calls(bench: Bench) -> list[str]:  # noqa: F811
    return [name for _target, name in bench.browser.frames_log]


async def test_text_is_typed_between_the_hiding_of_the_frames_and_their_return(bench: Bench) -> None:  # noqa: F811
    tab, snapshot = await bench.show(neutral_page())
    await bench.actions.fill(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Pseudonyme"), text="alice")
    assert script_calls(bench) == ["hide", "show"]
    methods = bench.cdp.methods()
    assert methods.index("DOM.focus") < methods.index("Input.insertText")
    assert [bench.browser.frames_log[0]] == [(tab.target_id, "hide")]


async def test_keys_are_typed_with_the_frames_hidden_the_whole_time(bench: Bench) -> None:  # noqa: F811
    tab, snapshot = await bench.show(neutral_page())
    await bench.actions.fill(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Pseudonyme"), text="x" * 250, typing="keys")
    assert script_calls(bench) == ["hide", "show"], "the frames were shown again between two guards"


async def test_a_confirmed_enter_is_pressed_with_the_frames_hidden(bench: Bench) -> None:  # noqa: F811
    bench.channel.decision = ConfirmationDecision.GRANTED
    tab, snapshot = await bench.show(neutral_page())
    await bench.actions.press_key(tab.tab_id, "Enter", snapshot_id=snapshot.snapshot_id, mark=mark_of(snapshot, "Pseudonyme"))
    assert script_calls(bench) == ["hide", "show"]


async def test_the_frames_are_shown_again_when_the_typing_fails(bench: Bench) -> None:  # noqa: F811
    tab, snapshot = await bench.show(neutral_page())
    bench.browser.swallow_input = True
    await refused("element_obscured", bench.actions.fill(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Pseudonyme"), text="alice"))
    assert script_calls(bench) == ["hide", "show"]


@pytest.mark.parametrize("typing", ["insert", "keys"])
async def test_a_text_that_no_listener_of_the_document_saw_reach_the_field_is_refused(bench: Bench, typing: str) -> None:  # noqa: F811
    tab, snapshot = await bench.show(neutral_page())
    bench.browser.swallow_input = True
    with pytest.raises(Exception) as caught:
        await bench.actions.fill(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Pseudonyme"), text="alice", typing=typing)
    assert caught.value.code == "element_obscured" and "n'a pas été vue sur le champ" in caught.value.message  # type: ignore[attr-defined]


async def test_an_enter_that_no_listener_of_the_document_saw_reach_the_button_is_refused(bench: Bench) -> None:  # noqa: F811
    bench.channel.decision = ConfirmationDecision.GRANTED
    tab, snapshot = await bench.show(neutral_page())
    bench.browser.swallow_input = True
    with pytest.raises(Exception) as caught:
        await bench.actions.press_key(tab.tab_id, "Enter", snapshot_id=snapshot.snapshot_id, mark=mark_of(snapshot, "Pseudonyme"))
    assert caught.value.code == "element_obscured"  # type: ignore[attr-defined]


async def test_an_empty_text_asks_no_proof_of_delivery(bench: Bench) -> None:  # noqa: F811
    tab, snapshot = await bench.show(neutral_page())
    bench.browser.swallow_input = True
    await bench.actions.fill(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Pseudonyme"), text="")


async def test_a_text_that_reaches_the_field_is_not_refused(bench: Bench) -> None:  # noqa: F811
    tab, snapshot = await bench.show(neutral_page())
    outcome = await bench.actions.fill(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Pseudonyme"), text="alice")
    assert outcome.typed_marker == "<typed>"
