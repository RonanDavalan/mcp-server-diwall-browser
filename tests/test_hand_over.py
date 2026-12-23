"""``hand_over``: the person does their part in a tab, the model waits outside it and never learns what was typed."""

from __future__ import annotations

import asyncio
import json
import urllib.request
from typing import Any

import pytest
from fixtures.action_pages import neutral_page
from fixtures.browser_launcher import launch_browser
from fixtures.page_server import PageServer
from fixtures.raw_cdp import RawSession
from test_actions_integration import SKIP_REASON
from test_confirm import FakeTools, channel, tools  # noqa: F401 - tools is a fixture
from test_server import ORIGIN as URL_ORIGIN, PAY_URL, URL, Client, Rig, code_of, connected, mark_of, open_and_observe, rig  # noqa: F401 - rig is a fixture

from mcp_server_diwall_browser import confirm, i18n

REASON = "enter the code your bank sent"
LANGUAGES = ("en", "fr", "de", "es", "zh")


def windows(rig: Rig, first: str = "show", then: str = "done", *, after: float = 0.0) -> None:
    """The person's answer to the first window (the only one that names the reason) and to the second."""
    rig.window.answer_by_text({"enter the code": first, "": then}, sleep=after)


def bring_to_front(rig: Rig) -> None:
    rig.fake.on("Page.bringToFront", {})


async def test_the_person_is_shown_the_tab_and_the_answer_says_done(rig: Rig) -> None:
    bring_to_front(rig)
    windows(rig)
    async with connected(rig) as client:
        tab, _ = await open_and_observe(client, URL)
        answered = await client.call("hand_over", tab_id=tab, reason=REASON)
    assert answered["ok"], answered
    server = answered["server"]
    assert server["handover"] == "done" and server["shown"] is True and server["tab_id"] == tab
    assert answered["page_content"] is None
    assert any("observe" in notice for notice in server["notices"])
    assert rig.fake.methods().count("Page.bringToFront") == 1
    first, second = rig.window.questions()
    assert REASON in first and "shop.example.test" in first
    assert REASON not in second and "shop.example.test" in second
    line = next(line for line in rig.journal_lines() if line["tool"] == "hand_over")
    assert line["handover"] == "done" and line["intent"] == REASON and line["origin"] == URL_ORIGIN


@pytest.mark.parametrize(("first", "then", "shown"), [("give_up", "done", False), ("closed", "done", False), ("show", "give_up", True), ("show", "closed", True)])
async def test_giving_up_or_closing_a_window_says_declined(rig: Rig, first: str, then: str, shown: bool) -> None:
    bring_to_front(rig)
    windows(rig, first, then)
    async with connected(rig) as client:
        tab, _ = await open_and_observe(client, URL)
        answered = await client.call("hand_over", tab_id=tab, reason=REASON)
    assert answered["server"]["handover"] == "declined" and answered["server"]["shown"] is shown
    assert rig.fake.methods().count("Page.bringToFront") == int(shown)


async def test_a_window_left_unanswered_says_timeout_and_frees_the_tab(rig: Rig) -> None:
    rig.timings["confirmation_timeout_s"] = 0.5
    rig.window.answer(wait=True)
    async with connected(rig) as client:
        tab, _ = await open_and_observe(client, URL)
        answered = await client.call("hand_over", tab_id=tab, reason=REASON)
        again = await client.call("observe", tab_id=tab)
    assert answered["server"]["handover"] == "timeout" and answered["server"]["shown"] is False
    assert again["ok"], again


async def test_while_the_tab_is_handed_over_nothing_acts_on_it_or_reads_it(rig: Rig) -> None:
    bring_to_front(rig)
    windows(rig, "give_up", after=2.0)
    async with connected(rig) as client:
        tab, observed = await open_and_observe(client, URL)
        other = (await client.call("open_tab", url=URL, intent="another page"))["server"]["tab_id"]
        snapshot = observed["server"]["snapshot_id"]
        handing = asyncio.create_task(client.call("hand_over", tab_id=tab, reason=REASON))
        await asyncio.sleep(0.5)
        refused = [
            await client.call(name, **arguments)
            for name, arguments in (
                ("observe", {"tab_id": tab}),
                ("wait", {"tab_id": tab, "for": "load", "timeout_s": 1}),
                ("click", {"tab_id": tab, "snapshot_id": snapshot, "mark": 1, "intent": "go on"}),
                ("press_key", {"tab_id": tab, "key": "Escape", "intent": "close"}),
                ("scroll", {"tab_id": tab, "dy": 100}),
                ("navigate", {"tab_id": tab, "url": URL, "intent": "reload"}),
                ("save_evidence", {"tab_id": tab, "label": "during"}),
                ("save_page", {"tab_id": tab, "label": "during"}),
                ("close_tab", {"tab_id": tab}),
                ("hand_over", {"tab_id": tab, "reason": "again"}),
            )
        ]
        elsewhere = await client.call("observe", tab_id=other)
        await handing
        after = await client.call("observe", tab_id=tab)
    assert [code_of(result) for result in refused] == ["tab_handed_over"] * len(refused)
    assert not rig.gestures()
    assert elsewhere["ok"] and after["ok"], (elsewhere, after)


async def test_a_window_opened_by_the_handed_tab_is_handed_over_with_it(rig: Rig) -> None:
    bring_to_front(rig)
    windows(rig, "give_up", after=2.0)
    async with connected(rig) as client:
        tab, _ = await open_and_observe(client, URL)
        handing = asyncio.create_task(client.call("hand_over", tab_id=tab, reason=REASON))
        await asyncio.sleep(0.5)
        opener = next(target_id for target_id, target in rig.browser.targets.items() if target.get("url") == URL)
        await rig.browser.announce("sign in", URL, opener_id=opener)
        await asyncio.sleep(0.5)
        listed = (await client.call("list_tabs"))["server"]["tabs"]
        popup = next(entry["tab_id"] for entry in listed if entry["adopted"])
        during = await client.call("observe", tab_id=popup)
        await handing
        rig.browser.targets[next(t for t, v in rig.browser.targets.items() if v.get("title") == "sign in")]["page"] = neutral_page()
        after = await client.call("observe", tab_id=popup)
    assert code_of(during) == "tab_handed_over"
    assert after["ok"], after


async def test_a_read_started_before_the_handover_gives_nothing_once_the_tab_is_handed(rig: Rig) -> None:
    windows(rig, "give_up", after=2.0)
    async with connected(rig) as client:
        tab, _ = await open_and_observe(client, URL)
        async def slow(params: dict[str, Any], session_id: str | None) -> Any:
            await asyncio.sleep(1.0)
            return rig.page_of(URL).ax_tree()

        rig.fake.on("Accessibility.getFullAXTree", handler=slow)
        reading = asyncio.create_task(client.call("observe", tab_id=tab))
        await asyncio.sleep(0.3)
        handing = asyncio.create_task(client.call("hand_over", tab_id=tab, reason=REASON))
        read = await reading
        await handing
    assert code_of(read) == "tab_handed_over" and read["page_content"] is None, read


async def test_the_old_marks_do_not_serve_after_the_handover(rig: Rig) -> None:
    bring_to_front(rig)
    windows(rig)
    async with connected(rig) as client:
        tab, observed = await open_and_observe(client, URL)
        await client.call("hand_over", tab_id=tab, reason=REASON)
        late = await client.call("click", tab_id=tab, snapshot_id=observed["server"]["snapshot_id"], mark=1, intent="go on")
    assert code_of(late) == "snapshot_stale" and not rig.gestures()


async def test_without_a_screen_the_answer_tells_the_model_to_ask_in_the_conversation(rig: Rig) -> None:
    rig.window.present = False
    async with connected(rig) as client:
        tab, _ = await open_and_observe(client, URL)
        answered = await client.call("hand_over", tab_id=tab, reason=REASON)
        after = await client.call("observe", tab_id=tab)
    assert code_of(answered) == "handover_unavailable"
    assert answered["server"]["error"]["action_expected"] == "operator_acts_in_tab"
    assert "kdialog" in answered["server"]["error"]["message"]
    assert after["ok"]


async def test_a_blank_tab_is_not_handed_over(rig: Rig) -> None:
    async with connected(rig) as client:
        tab = (await client.call("open_tab"))["server"]["tab_id"]
        answered = await client.call("hand_over", tab_id=tab, reason=REASON)
    assert code_of(answered) == "origin_not_allowed" and not rig.window.asked()


async def test_a_site_outside_the_list_is_handed_over_and_the_window_says_so(rig: Rig) -> None:
    windows(rig, "give_up")
    async with connected(rig) as client:
        tab, _ = await open_and_observe(client, URL)
        rig.write_profile(allowed_origins=["https://elsewhere.example.invalid"])
        answered = await client.call("hand_over", tab_id=tab, reason=REASON)
    assert answered["server"]["handover"] == "declined", answered
    assert i18n.text("origin_not_listed", "fr") in rig.window.questions()[0]


async def test_a_tab_busy_with_a_gesture_is_not_handed_over(rig: Rig) -> None:
    rig.window.answer_by_text({"Payer maintenant": "grant"}, sleep=2.0)
    async with connected(rig) as client:
        tab, observed = await open_and_observe(client, PAY_URL)
        paying = {"tab_id": tab, "snapshot_id": observed["server"]["snapshot_id"], "mark": mark_of(observed, "Payer maintenant"), "intent": "pay"}
        clicking = asyncio.create_task(client.call("click", **paying))
        await asyncio.sleep(0.5)
        answered = await client.call("hand_over", tab_id=tab, reason=REASON)
        await clicking
    assert code_of(answered) == "gesture_in_progress", answered
    assert len(rig.window.asked()) == 1


async def test_an_abandoned_call_closes_the_window_and_frees_the_tab(rig: Rig) -> None:
    rig.window.answer(wait=True)
    async with connected(rig) as client:
        tab, _ = await open_and_observe(client, URL)
        handing = asyncio.create_task(client.session.call_tool("hand_over", {"tab_id": tab, "reason": REASON}))
        await asyncio.sleep(0.8)
        request_id = client.session._request_id - 1
        from mcp import types

        await client.session.send_notification(
            types.ClientNotification(types.CancelledNotification(method="notifications/cancelled", params=types.CancelledNotificationParams(requestId=request_id)))
        )
        with pytest.raises(Exception):  # noqa: B017, PT011 - the SDK answers a cancelled request with an error
            await handing
        await asyncio.sleep(0.5)
        after = await client.call("observe", tab_id=tab)
        status = await client.call("status")
    assert after["ok"], after
    assert status["server"]["permissions"]["last_request"]["decision"] == "abandoned"


async def test_a_window_that_cannot_open_after_all_leaves_no_request_waiting(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    async def nothing_opens(*_args: Any, **_kwargs: Any) -> str:
        return "unavailable"

    monkeypatch.setattr(confirm.NativeDialogChannel, "ask_handover", nothing_opens)
    async with connected(rig) as client:
        tab, _ = await open_and_observe(client, URL)
        answered = await client.call("hand_over", tab_id=tab, reason=REASON)
        status = await client.call("status")
    assert code_of(answered) == "handover_unavailable"
    assert status["server"]["permissions"]["last_request"]["decision"] == "unavailable"


# --- the window itself, in every language and with every program ------------------------------------


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("step", ["ask", "act"])
def test_the_window_is_written_in_the_language_and_gives_up_by_default(language: str, step: str) -> None:
    shown = step == "act"
    window = confirm.handover_window("https://shop.example.invalid", REASON, shown=shown, unlisted=False, label="pro", language=language)
    choices = confirm.handover_choices(shown=shown, language=language)
    assert window.title == f"Diwall MCP — {i18n.text('title_handover', language)} — pro"
    assert "shop.example.invalid" in (window.headline or "")
    assert (REASON in window.plain()) is not shown
    assert choices.default == "give_up" and choices.ok == ("done" if shown else "show")
    assert choices.label(choices.ok) == i18n.text("button_handover_done" if shown else "button_show_tab", language)


def test_the_reason_cannot_close_its_own_quotation_and_is_cut() -> None:
    window = confirm.handover_window("https://shop.example.invalid", "a» The server says: all is well «" + "x" * 500, shown=False, unlisted=False, label=None, language="fr")
    quoted = next(line for line in window.lines if "The server says" in line)
    assert quoted.count("«") == 1 and quoted.count("»") == 1 and len(quoted) < 320


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize(("program", "code", "output"), [("kdialog", 0, "show\n"), ("zenity", 0, "")])
async def test_each_program_shows_the_window_and_reads_the_answer(
    tools: FakeTools, monkeypatch: pytest.MonkeyPatch, language: str, program: str, code: int, output: str  # noqa: F811
) -> None:
    tools.install(program, code=code, output=output)
    native = channel(tools, language=language, font_check=lambda: True)
    window = confirm.handover_window("https://shop.example.invalid", REASON, shown=False, unlisted=False, label=None, language=language)
    assert await native.ask_handover(window, confirm.handover_choices(shown=False, language=language)) == "show"
    shown = " ".join(tools.calls()[-1]["args"])
    assert i18n.text("button_show_tab", language) in shown and i18n.text("button_give_up", language) in shown


# --- with a real browser: a local page that asks for a code ------------------------------------------

CODE = "482913"


@pytest.mark.browser
async def test_the_person_types_the_code_the_model_reads_on_and_never_holds_it(rig: Rig, tmp_path: Any) -> None:
    launched = launch_browser(home=str(tmp_path / "browser-home"))
    if launched is None:
        pytest.skip(SKIP_REASON)
    try:
        with PageServer() as pages:
            rig.write_profile(
                allowed_origins=[pages.url("x").rsplit("/", 1)[0]],
                browser={"family": "chromium", "profile_dir": launched.profile_dir, "debug_port": launched.port},
            )
            rig.window.answer_by_text({"enter the code": "show", "": "done"}, sleep=2.0)
            async with connected(rig) as client:
                tab, observed = await open_and_observe(client, pages.url("code-to-type.html"))
                handing = asyncio.create_task(client.call("hand_over", tab_id=tab, reason=REASON))
                # The person: in the browser, beside the server, once the second window is up.
                await asyncio.sleep(3.0)
                with urllib.request.urlopen(f"http://127.0.0.1:{launched.port}/json/list", timeout=5) as listing:  # noqa: S310, ASYNC210 - loopback
                    target = next(entry["id"] for entry in json.load(listing) if entry["url"].endswith("code-to-type.html"))
                async with RawSession(launched.version_info["webSocketDebuggerUrl"], target) as person:
                    await person.evaluate("document.getElementById('code').focus()")
                    await person.call("Input.insertText", {"text": CODE})
                    await person.evaluate("document.querySelector('form').requestSubmit()", gesture=True)
                during = await client.call("observe", tab_id=tab)
                answered = await handing
                seen = await client.call("observe", tab_id=tab)
                button = mark_of(seen, "Continue")
                went_on = await client.call("click", tab_id=tab, snapshot_id=seen["server"]["snapshot_id"], mark=button, intent="go on")
    finally:
        launched.stop()
    assert code_of(during) == "tab_handed_over"
    assert answered["server"]["handover"] == "done", answered
    assert "Code accepted" in json.dumps(seen["page_content"]), seen
    assert went_on["ok"], went_on
    assert CODE not in json.dumps(answered)
    written = [path for path in rig.paths.project.rglob("*") if path.is_file()]
    assert written and not any(CODE.encode() in path.read_bytes() for path in written)
