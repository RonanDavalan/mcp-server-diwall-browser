"""Les garanties qu'un code qui enchaîne les appels ne défait pas, tenues par le serveur appel par appel : un geste par onglet,
une seule fenêtre ouverte, un appel abandonné qui n'exécute rien, un geste exécuté qui ne se rejoue pas à l'aveugle."""

from __future__ import annotations

import asyncio
import contextlib
import inspect
from collections.abc import Callable
from dataclasses import fields
from typing import Any

import pytest
from fixtures.action_pages import delete_page
from fixtures.page_model import El, Page, button, field_input, text
from mcp import types
from test_permissions_server import set_permissions
from test_server import ORIGIN, OTHER, PAY_URL, URL, Client, Rig, code_of, connected, mark_of, open_and_observe, rig  # noqa: F401 - rig is a fixture

from mcp_server_diwall_browser import confirm
from mcp_server_diwall_browser import server as server_module
from mcp_server_diwall_browser.actions import ActionContext, Actions
from mcp_server_diwall_browser.cdp import INTERNAL_SCRIPTS

DELETE_URL = ORIGIN + "/account"
SECOND_PAY_URL = ORIGIN + "/checkout-again"


def second_payment_page() -> Page:
    """Une seconde page de paiement au même bouton ; les lignes qui la précèdent lui donnent d'autres nœuds que la première."""
    lines = [text(f"Ligne {index}", (20, 200 + 20 * index, 100, 16)) for index in range(12)]
    card = field_input("Numéro de carte", (20, 60, 220, 24), attrs={"type": "text", "name": "cardnumber", "autocomplete": "cc-number"})
    pay = button("Payer maintenant", (20, 100, 160, 30), attrs={"type": "submit"})
    return Page("Paiement", [*lines, El("FORM", attrs={"action": "/pay"}, children=[card, pay], box=(10, 20, 400, 130))])


async def until(condition: Callable[[], Any], seconds: float = 10.0) -> None:
    for _ in range(int(seconds / 0.02)):
        if condition():
            return
        await asyncio.sleep(0.02)
    raise AssertionError("the condition never became true")


async def cancel(client: Client, request_id: int, calling: asyncio.Task[Any]) -> None:
    await client.session.send_notification(
        types.ClientNotification(types.CancelledNotification(params=types.CancelledNotificationParams(requestId=request_id, reason="stopped")))
    )
    with contextlib.suppress(Exception):
        await asyncio.wait_for(calling, 10)


def start(client: Client, name: str, **arguments: Any) -> tuple[int, asyncio.Task[Any]]:
    request_id = client.session._request_id
    return request_id, asyncio.create_task(client.call(name, **arguments))


def results(rig: Rig, tool: str) -> list[str]:
    return [line["result"] for line in rig.journal_lines() if line["tool"] == tool]


def clicking(observed: dict[str, Any], tab: str, name: str) -> dict[str, Any]:
    return {"tab_id": tab, "snapshot_id": observed["server"]["snapshot_id"], "mark": mark_of(observed, name)}


@pytest.fixture(autouse=True)
def pages(rig: Rig) -> None:  # noqa: F811
    rig.browser.site[DELETE_URL] = delete_page
    rig.browser.site[SECOND_PAY_URL] = second_payment_page


# --- un geste par onglet ----------------------------------------------------------------------------


async def test_while_a_gesture_waits_for_its_window_every_other_gesture_of_the_tab_is_refused_and_runs_nothing(rig: Rig) -> None:
    rig.window.answer_by_text({"Payer maintenant": "grant"}, sleep=1.5)
    async with connected(rig) as client:
        tab, observed = await open_and_observe(client, PAY_URL)
        first = asyncio.create_task(client.call("click", **clicking(observed, tab, "Payer maintenant")))
        await until(rig.window.pids)
        before = len(rig.fake.methods())
        others = [
            await client.call("click", **clicking(observed, tab, "Annuler")),
            await client.call("press_key", tab_id=tab, key="Tab"),
            await client.call("scroll", tab_id=tab, dy=100),
            await client.call("navigate", tab_id=tab, url=URL),
            await client.call("save_page", tab_id=tab, label="kept"),
            await client.call("close_tab", tab_id=tab),
        ]
        sent = rig.fake.methods()[before:]
        reading = await client.call("observe", tab_id=tab)
        paid = await first
    assert [code_of(result) for result in others] == ["gesture_in_progress"] * len(others)
    assert [method for method in sent if method.startswith("Input.") or method in ("Page.navigate", "Target.closeTarget")] == []
    assert all(result["server"].get("executed", False) is False for result in others)
    assert reading["ok"] and paid["ok"] and paid["server"]["executed"] is True
    assert len(rig.browser.clicks) == 1


async def test_a_gesture_in_another_tab_goes_on_while_the_first_waits_for_its_window(rig: Rig) -> None:
    rig.window.answer_by_text({"Payer maintenant": "grant"}, sleep=1.5)
    async with connected(rig) as client:
        pay_tab, paying = await open_and_observe(client, PAY_URL)
        other_tab, other = await open_and_observe(client, URL)
        first = asyncio.create_task(client.call("click", **clicking(paying, pay_tab, "Payer maintenant")))
        await until(rig.window.pids)
        second = await client.call("click", **clicking(other, other_tab, "Envoyer"))
        still_waiting = not first.done()
        paid = await first
    assert second["ok"] and second["server"]["executed"] is True and still_waiting
    assert paid["ok"]


async def test_the_actions_of_two_calls_share_everything_the_server_keeps_between_them(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    contexts: list[ActionContext] = []

    class Recording(Actions):
        def __init__(self, context: ActionContext) -> None:
            contexts.append(context)
            super().__init__(context)

    monkeypatch.setattr(server_module, "Actions", Recording)
    async with connected(rig) as client:
        tab, _ = await open_and_observe(client, URL)
        await client.call("scroll", tab_id=tab, dy=10)
        await client.call("scroll", tab_id=tab, dy=10)
    first, second = contexts[-2:]
    assert first.memory is not None, "the server gives no memory of the activations to its actions"
    kept = [item.name for item in fields(ActionContext) if isinstance(getattr(first, item.name), (set, dict, list)) or item.name in ("guard", "guards", "requests", "memory")]
    assert {"gesturing", "pending_shows", "deposited", "memory"} <= set(kept)
    assert [name for name in kept if getattr(first, name) is not getattr(second, name)] == []


async def test_the_frames_that_a_dialog_kept_hidden_are_shown_by_the_next_gesture_of_the_tab(rig: Rig) -> None:
    async with connected(rig) as client:
        tab, observed = await open_and_observe(client, URL)
        target = next(iter(rig.browser.sessions.values()))

        async def interrupt(_target: str) -> None:
            rig.browser.on_insert = None
            await rig.browser.open_dialog(target, "Enregistrer ?", kind="alert")

        rig.browser.on_insert = interrupt
        await client.call("fill", tab_id=tab, snapshot_id=observed["server"]["snapshot_id"], mark=mark_of(observed, "Pseudonyme"), text="alice")
        assert target in rig.browser.frames_hidden
        rig.browser.cdp.block = None
        await client.call("handle_dialog", tab_id=tab, accept=False)
    assert target not in rig.browser.frames_hidden


# --- une seule fenêtre ouverte à la fois -------------------------------------------------------------


async def test_two_gestures_in_two_tabs_get_their_windows_one_after_the_other(rig: Rig) -> None:
    rig.window.answer_by_text({"Payer maintenant": "grant", "Supprimer mon compte": "deny"}, sleep=0.6)
    async with connected(rig) as client:
        pay_tab, paying = await open_and_observe(client, PAY_URL)
        delete_tab, deleting = await open_and_observe(client, DELETE_URL)
        paid, deleted = await asyncio.gather(
            client.call("click", **clicking(paying, pay_tab, "Payer maintenant")),
            client.call("click", **clicking(deleting, delete_tab, "Supprimer mon compte")),
        )
    assert paid["ok"] and code_of(deleted) == "confirmation_denied"
    [first, second] = rig.window.spans()
    assert first[1] <= second[0], "two windows were open at the same time"


async def test_the_window_of_an_origin_waits_for_the_window_of_a_confirmation(rig: Rig) -> None:
    rig.write_profile(origin_policy="discovery")
    rig.window.answer_by_text({"Payer maintenant": "grant", "other.example.test": "session"}, sleep=0.6)
    async with connected(rig) as client:
        pay_tab, paying = await open_and_observe(client, PAY_URL)
        blank = (await client.call("open_tab"))["server"]["tab_id"]
        paid, moved = await asyncio.gather(
            client.call("click", **clicking(paying, pay_tab, "Payer maintenant")),
            client.call("navigate", tab_id=blank, url=OTHER + "/page"),
        )
    assert paid["ok"] and moved["ok"], (paid, moved)
    [first, second] = rig.window.spans()
    assert first[1] <= second[0], "two windows were open at the same time"


async def test_a_grant_for_the_session_given_while_a_second_gesture_waited_covers_it_without_a_second_window(rig: Rig) -> None:
    set_permissions(rig, {"mode": "manual", "rules": [{"origins": [ORIGIN], "ask_once": ["payment"]}]})
    rig.window.answer_by_text({"Payer maintenant": "grant_session"}, sleep=0.6)
    async with connected(rig) as client:
        one, first_page = await open_and_observe(client, PAY_URL)
        two, second_page = await open_and_observe(client, SECOND_PAY_URL)
        answers = await asyncio.gather(
            client.call("click", **clicking(first_page, one, "Payer maintenant")),
            client.call("click", **clicking(second_page, two, "Payer maintenant")),
        )
    assert [answer["ok"] for answer in answers] == [True, True]
    assert len(rig.window.pids()) == 1
    assert sorted(answer["server"]["gate"]["confirmation"] for answer in answers) == ["granted_session", "session"]


async def test_a_window_waiting_for_its_turn_tells_the_client_it_is_waiting(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(confirm, "PROGRESS_INTERVAL_S", 0.1)
    rig.write_profile(origin_policy="discovery")
    rig.window.answer_by_text({"other.example.test": "session"}, sleep=0.8)
    reports: list[float] = []

    async def progress(value: float, total: float | None, message: str | None) -> None:
        reports.append(value)

    async with connected(rig) as client:
        blank = (await client.call("open_tab"))["server"]["tab_id"]
        await client.session.call_tool("navigate", {"tab_id": blank, "url": OTHER + "/page"}, progress_callback=progress)
    assert len(reports) >= 3, "an origin window that waits says nothing to the client"


# --- un appel abandonné n'exécute rien ---------------------------------------------------------------


async def test_a_call_cancelled_while_it_waits_for_its_turn_opens_no_window_and_runs_nothing(rig: Rig) -> None:
    rig.window.answer_by_text({"Payer maintenant": "grant", "Supprimer mon compte": "grant"}, sleep=1.0)
    async with connected(rig) as client:
        pay_tab, paying = await open_and_observe(client, PAY_URL)
        delete_tab, deleting = await open_and_observe(client, DELETE_URL)
        first = asyncio.create_task(client.call("click", **clicking(paying, pay_tab, "Payer maintenant")))
        await until(rig.window.pids)
        request_id, second = start(client, "click", **clicking(deleting, delete_tab, "Supprimer mon compte"))
        await until(lambda: results(rig, "click").count("requested") == 2)
        await cancel(client, request_id, second)
        assert (await first)["ok"]
        await asyncio.sleep(0.5)
    assert len(rig.window.pids()) == 1 and len(rig.browser.clicks) == 1
    assert results(rig, "click").count("abandoned") == 1


async def test_a_navigation_cancelled_while_the_window_of_its_origin_waits_goes_nowhere_and_is_journaled(rig: Rig) -> None:
    rig.write_profile(origin_policy="discovery")
    rig.timings = {"confirmation_timeout_s": None}  # type: ignore[dict-item]
    rig.window.answer(wait=True)
    async with connected(rig) as client:
        blank = (await client.call("open_tab"))["server"]["tab_id"]
        request_id, calling = start(client, "navigate", tab_id=blank, url=OTHER + "/page")
        await until(rig.window.pids)
        await cancel(client, request_id, calling)
        await asyncio.sleep(0.3)
        free = await client.call("navigate", tab_id=blank, url=URL)
    assert results(rig, "navigate") == ["abandoned", "ok"] and free["ok"]
    assert [message["params"]["url"] for message in rig.fake.received if message.get("method") == "Page.navigate"] == [URL]


async def test_a_send_the_page_makes_stays_unsent_when_the_call_is_cancelled_during_its_window(rig: Rig) -> None:
    rig.timings = {"confirmation_timeout_s": None}  # type: ignore[dict-item]
    rig.window.answer(wait=True)
    async with connected(rig) as client:
        tab, observed = await open_and_observe(client, URL)
        target = next(iter(rig.browser.sessions.values()))

        async def write(_target: str, _hit: object) -> None:
            rig.browser.on_click = None
            for name in ("held-1", "held-2", "held-3"):
                await rig.browser.pause(target, name, "POST", ORIGIN + "/comments", "Fetch", post_data="comment=x")

        rig.browser.on_click = write
        request_id, calling = start(client, "click", **clicking(observed, tab, "Envoyer"))
        await until(rig.window.pids)
        await cancel(client, request_id, calling)
        await asyncio.sleep(0.5)
        free = await client.call("press_key", tab_id=tab, key="Tab")
    log = rig.browser.fetch_log()
    # Chacune échoue avant que la suspension soit levée : une requête encore retenue à la levée partirait sans décision.
    for name in ("held-1", "held-2", "held-3"):
        failed = [index for index, entry in enumerate(log) if entry.startswith(f"fail:{name}:")]
        assert failed and f"continue:{name}" not in log, log
        assert failed[0] < log.index("Fetch.disable"), log
    assert free["ok"]
    [last] = [line for line in rig.journal_lines() if line["tool"] == "click" and line["result"] == "abandoned"]
    assert last["executed"] is True


async def test_a_call_cancelled_after_its_gesture_is_journaled_as_abandoned_and_executed(rig: Rig) -> None:
    rig.timings = {"settle_start_s": 5.0}
    async with connected(rig) as client:
        tab, observed = await open_and_observe(client, URL)
        request_id, calling = start(client, "click", **clicking(observed, tab, "Envoyer"))
        await until(lambda: rig.browser.clicks)
        await cancel(client, request_id, calling)
        await asyncio.sleep(0.3)
    [line] = [line for line in rig.journal_lines() if line["tool"] == "click"]
    assert (line["result"], line["executed"]) == ("abandoned", True)


# --- un geste exécuté ne se rejoue pas à l'aveugle ---------------------------------------------------


def sending(rig: Rig) -> list[str]:
    """La page fait partir une écriture à chaque clic ; rend la liste des écritures qu'elle a faites."""
    sent: list[str] = []

    async def write(target: str, _hit: object) -> None:
        sent.append(f"write-{len(sent)}")
        await rig.browser.pause(target, sent[-1], "POST", ORIGIN + "/comments", "Fetch", post_data="comment=x")

    rig.browser.on_click = write
    rig.window.answer(granted=True)
    return sent


async def test_code_that_clicks_three_times_on_a_button_that_sends_sends_once(rig: Rig) -> None:
    sent = sending(rig)
    async with connected(rig) as client:
        tab, observed = await open_and_observe(client, URL)
        arguments = clicking(observed, tab, "Envoyer")
        answers = [await client.call("click", **arguments) for _ in range(3)]
    assert answers[0]["server"]["executed"] is True and answers[0]["server"]["effect"] == "sent"
    assert [code_of(answer) for answer in answers[1:]] == ["gesture_already_executed"] * 2
    assert all(answer["server"]["executed"] is False for answer in answers[1:])
    assert all(answer["server"]["previous_operation_id"] == answers[0]["server"]["operation_id"] for answer in answers[1:])
    assert sent == ["write-0"] and len(rig.browser.clicks) == 1


async def test_a_payment_is_not_replayed_even_when_no_write_was_seen_and_no_second_window_opens(rig: Rig) -> None:
    rig.window.answer(granted=True)
    async with connected(rig) as client:
        tab, observed = await open_and_observe(client, PAY_URL)
        arguments = clicking(observed, tab, "Payer maintenant")
        first = await client.call("click", **arguments)
        replay = await client.call("click", **arguments)
    assert first["server"]["effect"] == "none_seen"
    assert code_of(replay) == "gesture_already_executed" and len(rig.window.pids()) == 1 and len(rig.browser.clicks) == 1


async def test_a_key_that_activates_the_element_that_already_sent_is_a_replay_too(rig: Rig) -> None:
    sending(rig)
    async with connected(rig) as client:
        tab, observed = await open_and_observe(client, URL)
        arguments = clicking(observed, tab, "Envoyer")
        assert (await client.call("click", **arguments))["ok"]
        entered = await client.call("press_key", key="Enter", **arguments)
        spaced = await client.call("press_key", key="Space", **arguments)
        target = next(iter(rig.browser.sessions.values()))
        rig.browser.focus[target] = rig.browser.clicks[0][1]
        focused = await client.call("press_key", tab_id=tab, key="Enter", at_focus=True)
    assert [code_of(answer) for answer in (entered, spaced, focused)] == ["gesture_already_executed"] * 3
    assert [event for _, event in rig.browser.keys] == []


async def test_a_new_observation_lets_the_same_element_send_again(rig: Rig) -> None:
    sent = sending(rig)
    async with connected(rig) as client:
        tab, observed = await open_and_observe(client, URL)
        assert (await client.call("click", **clicking(observed, tab, "Envoyer")))["ok"]
        again = await client.call("observe", tab_id=tab)
        second = await client.call("click", **clicking(again, tab, "Envoyer"))
    assert second["ok"] and len(sent) == 2


async def test_an_older_snapshot_does_not_reopen_the_send_already_made(rig: Rig) -> None:
    sent = sending(rig)
    async with connected(rig) as client:
        tab, first = await open_and_observe(client, URL)
        second = await client.call("observe", tab_id=tab)
        assert (await client.call("click", **clicking(second, tab, "Envoyer")))["ok"]
        older = await client.call("click", **clicking(first, tab, "Envoyer"))
    assert code_of(older) == "gesture_already_executed" and len(sent) == 1


async def test_a_click_that_sends_nothing_and_is_classed_as_nothing_is_made_again_freely(rig: Rig) -> None:
    async with connected(rig) as client:
        tab, observed = await open_and_observe(client, URL)
        arguments = clicking(observed, tab, "Envoyer")
        answers = [await client.call("click", **arguments) for _ in range(3)]
    assert [answer["server"]["effect"] for answer in answers] == ["none_seen"] * 3 and len(rig.browser.clicks) == 3


async def test_a_gesture_that_executed_nothing_stays_open(rig: Rig) -> None:
    async with connected(rig) as client:
        tab, observed = await open_and_observe(client, PAY_URL)
        refused = await client.call("click", **clicking(observed, tab, "Payer maintenant"))
        asked_again = await client.call("click", **clicking(observed, tab, "Payer maintenant"))
        rig.window.answer(granted=True)
        granted = await client.call("click", **clicking(observed, tab, "Payer maintenant"))
    assert [code_of(refused), code_of(asked_again)] == ["confirmation_denied"] * 2
    assert granted["ok"] and granted["server"]["executed"] is True and len(rig.browser.clicks) == 1


async def test_a_click_abandoned_after_the_press_is_not_replayed(rig: Rig) -> None:
    rig.timings = {"settle_start_s": 5.0}
    async with connected(rig) as client:
        tab, observed = await open_and_observe(client, URL)
        arguments = clicking(observed, tab, "Envoyer")
        request_id, calling = start(client, "click", **arguments)
        await until(lambda: rig.browser.clicks)
        await cancel(client, request_id, calling)
        await asyncio.sleep(0.3)
        replay = await client.call("click", **arguments)
    assert code_of(replay) == "gesture_already_executed" and len(rig.browser.clicks) == 1


async def test_an_abandoned_call_whose_cancellation_is_lost_neither_acts_nor_opens_a_window(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    """Quelle que soit l'attente qui avalerait l'annulation, le geste d'un appel abandonné ne part pas."""
    reached, release = asyncio.Event(), asyncio.Event()
    original = Actions.verify_element

    async def swallowing(self: Actions, *args: Any) -> Any:
        verified = await original(self, *args)
        reached.set()
        with contextlib.suppress(asyncio.CancelledError):
            await release.wait()
        return verified

    async with connected(rig) as client:
        tab, observed = await open_and_observe(client, URL)
        paying_tab, paying = await open_and_observe(client, PAY_URL)
        monkeypatch.setattr(Actions, "verify_element", swallowing)
        for tab_id, page, name in ((tab, observed, "Envoyer"), (paying_tab, paying, "Payer maintenant")):
            reached.clear()
            request_id, calling = start(client, "click", **clicking(page, tab_id, name))
            await asyncio.wait_for(reached.wait(), 10)
            await cancel(client, request_id, calling)
            await asyncio.sleep(0.5)
    assert rig.gestures() == [] and rig.window.pids() == []
    assert results(rig, "click") == ["abandoned", "abandoned"] or results(rig, "click") == ["abandoned", "requested", "abandoned"]


@pytest.mark.parametrize("gesture", ["click", "enter"])
async def test_a_page_that_cannot_answer_while_its_own_send_is_held_does_not_stall_the_gesture(rig: Rig, gesture: str) -> None:
    """Mesuré sur un navigateur : tant que la navigation d'un formulaire est retenue, la page ne répond plus au script qui lève
    la garde ; attendre sa réponse retardait la décision de trente secondes."""
    rig.window.answer(granted=True)
    decided = asyncio.Event()
    waiting_scripts = {INTERNAL_SCRIPTS[name].text for name in ("release_input_guard", "show_frames")}
    answer_script = rig.fake.handlers["Runtime.callFunctionOn"]
    decide = {method: rig.fake.handlers[method] for method in ("Fetch.continueRequest", "Fetch.failRequest")}
    held: list[str] = []

    async def script(params: dict[str, Any], session_id: str | None) -> Any:
        if held and params.get("functionDeclaration") in waiting_scripts:
            await decided.wait()
        outcome = answer_script(params, session_id)
        return await outcome if inspect.isawaitable(outcome) else outcome

    def deciding(method: str) -> Callable[[dict[str, Any], str | None], Any]:
        def handler(params: dict[str, Any], session_id: str | None) -> Any:
            decided.set()
            return decide[method](params, session_id)

        return handler

    async def submit(*_arguments: object) -> None:
        if not held:
            held.append("navigation")
            await rig.browser.pause(next(iter(rig.browser.sessions.values())), "navigation", "POST", ORIGIN + "/comments", "Document", post_data="comment=x")

    async with connected(rig) as client:
        tab, observed = await open_and_observe(client, URL)
        rig.fake.on("Runtime.callFunctionOn", handler=script)
        for method in decide:
            rig.fake.on(method, handler=deciding(method))
        began = asyncio.get_running_loop().time()
        if gesture == "click":
            rig.browser.on_click = submit
            result = await asyncio.wait_for(client.call("click", **clicking(observed, tab, "Envoyer")), 40)
        else:
            rig.browser.on_key = submit
            result = await asyncio.wait_for(client.call("press_key", key="Enter", **clicking(observed, tab, "Envoyer")), 40)
        elapsed = asyncio.get_running_loop().time() - began
    assert result["ok"] and result["server"]["effect"] == "sent", result
    assert "continue:navigation" in rig.browser.fetch_log()
    assert elapsed < 10, elapsed


async def test_an_observation_made_while_the_gesture_still_runs_does_not_reopen_it(rig: Rig) -> None:
    """Un code lance le clic et la lecture ensemble : la lecture n'a pas vu ce que le geste a changé."""
    sent = sending(rig)
    rig.timings = {"settle_start_s": 1.0}
    async with connected(rig) as client:
        tab, observed = await open_and_observe(client, URL)
        _, calling = start(client, "click", **clicking(observed, tab, "Envoyer"))
        await until(lambda: rig.browser.clicks)
        during = await client.call("observe", tab_id=tab)
        assert during["ok"] and not calling.done()
        assert (await calling)["ok"]
        blind = await client.call("click", **clicking(during, tab, "Envoyer"))
        after = await client.call("observe", tab_id=tab)
        read = await client.call("click", **clicking(after, tab, "Envoyer"))
    assert code_of(blind) == "gesture_already_executed" and blind["server"]["executed"] is False
    assert read["ok"] and len(sent) == 2


async def test_an_observation_made_while_a_payment_still_runs_does_not_reopen_it(rig: Rig) -> None:
    """Le paiement n'a fait voir aucune écriture : la page n'a peut-être pas encore changé quand la lecture passe."""
    rig.window.answer(granted=True)
    rig.timings = {"settle_start_s": 1.0}
    async with connected(rig) as client:
        tab, observed = await open_and_observe(client, PAY_URL)
        _, calling = start(client, "click", **clicking(observed, tab, "Payer maintenant"))
        await until(lambda: rig.browser.clicks)
        during = await client.call("observe", tab_id=tab)
        assert during["ok"] and not calling.done()
        assert (await calling)["ok"]
        blind = await client.call("click", **clicking(during, tab, "Payer maintenant"))
    assert code_of(blind) == "gesture_already_executed" and blind["server"]["executed"] is False
    assert len(rig.browser.clicks) == 1
