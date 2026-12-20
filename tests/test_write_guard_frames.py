"""La garde des envois contre le faux navigateur : un cadre d'un autre site a sa propre session, et ce qu'il envoie est retenu comme le reste."""

from __future__ import annotations

import asyncio

import pytest
from fixtures.action_pages import neutral_page
from test_actions import ORIGIN, Bench, bench, mark_of, refused  # noqa: F401 - bench is a fixture

from mcp_server_diwall_browser.confirm import ConfirmationDecision

FRAME = "session-of-a-frame"
OTHER_ORIGIN = "https://third.example.test"


@pytest.fixture(autouse=True)
def quick_silence(bench: Bench) -> None:  # noqa: F811
    bench.context.write_silence_s = 0.05
    bench.context.write_max_s = 0.5


def the_click_makes_a_frame_write(bench: Bench, *, same_id: bool = False, kind: str = "iframe") -> None:  # noqa: F811
    """Le clic rattache un cadre d'un autre site ; une fois la suspension posée sur sa session, il envoie un POST."""

    async def on_click(target_id: str, hit_id: int) -> None:
        await bench.browser.pause(target_id, "r1", "GET", ORIGIN + "/data")
        await bench.browser.attach_frame(target_id, FRAME, kind=kind)
        for _ in range(100):
            if FRAME in bench.browser.fetch_sessions:
                break
            await asyncio.sleep(0.01)
        await bench.browser.pause_in_frame(FRAME, "r1" if same_id else "w1", "POST", OTHER_ORIGIN + "/write")

    bench.browser.on_click = on_click


async def clicked(bench: Bench):  # noqa: ANN201, F811
    tab, snapshot = await bench.show(neutral_page())
    return await bench.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Envoyer"), intent="test")


def calls_in_the_frame(bench: Bench) -> list[str]:  # noqa: F811
    """Les appels de suspension faits sur la session du cadre, dans l'ordre."""
    return [
        (call if not call.startswith(("continue:", "fail:")) else call.split(":", 1)[0] + ":" + call.split(":")[1])
        for call, session in zip(bench.browser.fetch_log(), bench.browser.fetch_sessions, strict=True)
        if session == FRAME
    ]


async def test_a_frame_is_attached_stopped_at_its_start_held_like_the_tab_and_let_go_once_the_suspension_is_posed(bench: Bench) -> None:  # noqa: F811
    the_click_makes_a_frame_write(bench)
    bench.channel.decision = ConfirmationDecision.DENIED
    await refused("confirmation_denied", clicked(bench))
    assert bench.browser.auto_attach[0][1] is True and bench.browser.auto_attach[-1][1] is False
    assert calls_in_the_frame(bench)[0] == "Fetch.enable"
    assert bench.browser.resumed_frames == [FRAME]
    assert calls_in_the_frame(bench)[-1] == "Fetch.disable"


async def test_a_write_sent_by_a_frame_asks_and_a_refusal_fails_it_on_the_session_of_the_frame(bench: Bench) -> None:  # noqa: F811
    the_click_makes_a_frame_write(bench)
    bench.channel.decision = ConfirmationDecision.DENIED
    await refused("confirmation_denied", clicked(bench))
    assert len(bench.channel.texts) == 1 and "Cela envoie des informations au site." in bench.channel.texts[0]
    assert "fail:w1" in calls_in_the_frame(bench)
    assert "continue:w1" not in calls_in_the_frame(bench)
    # La requête de la page, qui ne lit que, est relâchée sur la session de l'onglet.
    assert "continue:r1" not in calls_in_the_frame(bench) and "continue:r1" in bench.browser.fetch_log()


async def test_a_granted_write_of_a_frame_is_continued_on_the_session_of_the_frame(bench: Bench) -> None:  # noqa: F811
    the_click_makes_a_frame_write(bench)
    outcome = await clicked(bench)
    assert "continue:w1" in calls_in_the_frame(bench) and "fail:w1" not in calls_in_the_frame(bench)
    assert "write_detected" in outcome.gate["signals"] and outcome.gate["writes"] == 1


async def test_two_requests_of_the_same_number_in_two_sessions_are_not_mixed(bench: Bench) -> None:  # noqa: F811
    the_click_makes_a_frame_write(bench, same_id=True)
    bench.channel.decision = ConfirmationDecision.DENIED
    await refused("confirmation_denied", clicked(bench))
    assert "fail:r1" in calls_in_the_frame(bench)
    assert "fail:r1" not in [call for call, session in zip(bench.browser.fetch_log(), bench.browser.fetch_sessions, strict=True) if session != FRAME]


async def test_a_target_that_is_not_a_frame_is_let_go_without_being_held(bench: Bench) -> None:  # noqa: F811
    the_click_makes_a_frame_write(bench, kind="worker")
    # Le cadre n'en est pas un : aucune suspension n'y est posée, il repart ; l'attente de la suspension n'aboutit pas.
    async def on_click(target_id: str, hit_id: int) -> None:
        await bench.browser.attach_frame(target_id, FRAME, kind="worker")
        await asyncio.sleep(0.2)

    bench.browser.on_click = on_click
    await clicked(bench)
    assert FRAME not in bench.browser.fetch_sessions
    assert bench.browser.resumed_frames == [FRAME]
