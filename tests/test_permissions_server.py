"""Les modes de permission par le serveur, sur des pages locales : ce qui passe, ce qui demande, ce qui est refusé."""

from __future__ import annotations

import asyncio
import json
import os
from typing import Any

import pytest
from fixtures.action_pages import neutral_page, payment_page
from test_server import ORIGIN, OTHER, PAY_URL, URL, Client, Rig, code_of, connected, mark_of, open_and_observe, rig  # noqa: F401 - rig is a fixture

from mcp_server_diwall_browser import operator_profile, permissions
from mcp_server_diwall_browser import i18n
from mcp_server_diwall_browser.mount import Volume
from mcp_server_diwall_browser.operator_profile import load_profile

OTHER_PAY = OTHER + "/checkout"
OTHER_PAGE = OTHER + "/page"
SESSION_GRANT_LABEL = i18n.text("button_while_open", "fr")
ALWAYS_LABEL = i18n.text("button_always", "fr")
ACK_WINDOW = "Avec votre réglage"
PAY_BUTTON = "« Payer maintenant »"


@pytest.fixture(autouse=True)
def other_site(rig: Rig) -> None:  # noqa: F811
    rig.write_profile(allowed_origins=[ORIGIN, OTHER])
    rig.browser.site[OTHER_PAY] = payment_page
    rig.browser.site[OTHER_PAGE] = neutral_page


def volume_of(rig: Rig) -> Volume:
    return Volume(rig.mount.checker, rig.paths.mount_point, rig.crypt)


def acknowledge(rig: Rig) -> None:
    profile = load_profile(rig.environ)
    permissions.acknowledge(volume_of(rig), profile.permissions, profile.confirm_each_change, channel="setup")


def set_permissions(rig: Rig, setting: dict[str, Any], *, acknowledged: bool = True, **more: Any) -> None:
    rig.write_profile(allowed_origins=[ORIGIN, OTHER], permissions=setting, **more)
    if acknowledged:
        acknowledge(rig)


async def pay(client: Client, url: str = PAY_URL, **arguments: Any) -> dict[str, Any]:
    tab, observed = await open_and_observe(client, url)
    return await client.call(
        "click", tab_id=tab, snapshot_id=observed["server"]["snapshot_id"], mark=mark_of(observed, "Payer maintenant"), intent="pay the order", **arguments
    )


async def comment(client: Client, name: str, **arguments: Any) -> dict[str, Any]:
    tab, observed = await open_and_observe(client, URL)
    snapshot = observed["server"]["snapshot_id"]
    if name == "Pseudonyme":
        return await client.call("fill", tab_id=tab, snapshot_id=snapshot, mark=mark_of(observed, name), text="alice", intent="sign")
    return await client.call("click", tab_id=tab, snapshot_id=snapshot, mark=mark_of(observed, name), intent="look", **arguments)


def clicks(rig: Rig) -> int:
    return len([m for m in rig.fake.methods() if m == "Input.dispatchMouseEvent"])


# --- un profil d'avant se conduit comme avant ------------------------------------------------------


async def test_a_profile_without_the_key_asks_for_a_payment_and_lets_a_fill_and_a_reading_click_pass(rig: Rig) -> None:
    async with connected(rig) as client:
        filled = await comment(client, "Pseudonyme")
        read = await comment(client, "Envoyer")
        assert filled["ok"] and read["ok"] and rig.window.questions() == []
        refused = await pay(client)
        assert code_of(refused) == "confirmation_denied" and len(rig.window.questions()) == 1
        status = await client.call("status")
    assert status["server"]["permissions"]["mode"] == "manual" and status["server"]["permissions"]["acknowledged"] is True


async def test_a_declared_send_asks_in_manual_and_the_result_says_what_was_decided(rig: Rig) -> None:
    rig.window.answer(granted=True)
    async with connected(rig) as client:
        sent = await comment(client, "Envoyer", intent_category="submit")
    assert sent["ok"] and len(rig.window.questions()) == 1
    gate = sent["server"]["gate"]
    assert gate["red_list"] is False
    assert (gate["category"], gate["decision"], gate["confirmation"], gate["mode"]) == ("submit", "ask", "granted", "manual")


# --- lecture seule ----------------------------------------------------------------------------------


async def test_read_only_refuses_a_fill_without_a_window_and_lets_a_reading_click_pass(rig: Rig) -> None:
    set_permissions(rig, {"mode": "read_only"})
    async with connected(rig) as client:
        refused = await comment(client, "Pseudonyme")
        assert code_of(refused) == "permission_denied"
        error = refused["server"]["error"]
        assert error["rule"] == "mode" and "read_only" in error["message"]
        assert refused["server"]["gate"]["decision"] == "deny" and refused["server"]["gate"]["mode"] == "read_only"
        read = await comment(client, "Envoyer")
        assert read["ok"]
    assert rig.window.questions() == []
    assert "Input.insertText" not in rig.fake.methods()


async def test_read_only_refuses_a_payment_and_a_declared_send_without_a_window(rig: Rig) -> None:
    set_permissions(rig, {"mode": "read_only"})
    async with connected(rig) as client:
        assert code_of(await pay(client)) == "permission_denied"
        assert code_of(await comment(client, "Envoyer", intent_category="submit")) == "permission_denied"
    assert rig.window.questions() == [] and clicks(rig) == 0


# --- envois acceptés --------------------------------------------------------------------------------


async def test_accept_submits_lets_a_declared_send_leave_without_a_window_and_asks_for_a_payment(rig: Rig) -> None:
    set_permissions(rig, {"mode": "accept_submits"})
    async with connected(rig) as client:
        sent = await comment(client, "Envoyer", intent_category="submit")
        assert sent["ok"] and rig.window.questions() == []
        gate = sent["server"]["gate"]
        assert (gate["category"], gate["decision"], gate["confirmation"], gate["mode"], gate["rule"]) == ("submit", "allow", "rule", "accept_submits", "mode")
        rig.window.answer(granted=True)
        paid = await pay(client)
    assert paid["ok"] and len(rig.window.questions()) == 1 and PAY_BUTTON in rig.window.questions()[0]


async def test_a_send_that_left_without_a_window_is_in_the_journal_with_its_decision_and_its_mode(rig: Rig) -> None:
    set_permissions(rig, {"mode": "accept_submits"})
    async with connected(rig) as client:
        await comment(client, "Envoyer", intent_category="submit")
    lines = [line for line in rig.journal_lines() if line.get("tool") == "click"]
    assert [line["result"] for line in lines] == ["decided", "ok"]
    for line in lines:
        assert line["gates"]["decision"] == "allow" and line["gates"]["mode"] == "accept_submits" and line["gates"]["category"] == "submit"
        assert line["gates"]["rule"] == "mode"
    assert lines[0]["gates"]["confirmation"] == "rule" and lines[1]["gates"]["confirmation"] == "rule"
    assert lines[1]["executed"] is True


# --- une fois par séance ----------------------------------------------------------------------------


async def test_session_opens_the_window_with_four_issues_and_remembers_the_answer_for_that_site_only(rig: Rig) -> None:
    set_permissions(rig, {"mode": "session"})
    rig.window.answer(choice="grant_session")
    async with connected(rig) as client:
        first = await pay(client)
        assert first["ok"] and first["server"]["gate"]["confirmation"] == "granted_session"
        [arguments] = rig.window.asked()
        assert SESSION_GRANT_LABEL in arguments
        again = await pay(client)
        assert again["ok"] and again["server"]["gate"]["confirmation"] == "session"
        assert len(rig.window.asked()) == 1
        elsewhere = await pay(client, OTHER_PAY)
        assert elsewhere["ok"] and elsewhere["server"]["gate"]["confirmation"] == "granted_session"
        assert len(rig.window.asked()) == 2
        status = await client.call("status")
    grants = status["server"]["permissions"]["session_grants"]
    assert {(grant["origin"], grant["category"]) for grant in grants} == {(origin, category) for origin in (ORIGIN, OTHER) for category in permissions.CATEGORIES}
    assert "Payer" not in json.dumps(grants)
    assert clicks(rig) == 9


async def test_a_plain_grant_in_session_does_not_remember(rig: Rig) -> None:
    set_permissions(rig, {"mode": "session"})
    rig.window.answer(granted=True)
    async with connected(rig) as client:
        assert (await pay(client))["ok"]
        assert (await pay(client))["ok"]
    assert len(rig.window.asked()) == 2


async def test_a_window_held_by_an_ask_list_offers_two_answers(rig: Rig) -> None:
    set_permissions(rig, {"mode": "manual", "rules": [{"origins": [ORIGIN], "ask": ["payment"]}]})
    rig.window.answer(granted=True)
    async with connected(rig) as client:
        await pay(client)
    [arguments] = rig.window.asked()
    assert SESSION_GRANT_LABEL not in arguments and ALWAYS_LABEL not in arguments


async def test_a_window_held_by_confirm_each_change_offers_two_answers(rig: Rig) -> None:
    set_permissions(rig, {"mode": "accept_submits"}, confirm_each_change=[ORIGIN])
    rig.window.answer(granted=True)
    async with connected(rig) as client:
        await comment(client, "Envoyer", intent_category="submit")
    [arguments] = rig.window.asked()
    assert SESSION_GRANT_LABEL not in arguments and ALWAYS_LABEL not in arguments


async def test_the_window_of_the_ceiling_offers_two_answers(rig: Rig) -> None:
    set_permissions(rig, {"mode": "accept_submits"}, limits={"max_unprompted_per_hour": 1})
    rig.window.answer(granted=True)
    async with connected(rig) as client:
        await comment(client, "Envoyer", intent_category="submit")
        await comment(client, "Envoyer", intent_category="submit")
    [arguments] = rig.window.asked()
    assert SESSION_GRANT_LABEL not in arguments and ALWAYS_LABEL not in arguments


async def test_the_default_manual_window_offers_the_four_answers(rig: Rig) -> None:
    set_permissions(rig, {"mode": "manual"})
    rig.window.answer(granted=True)
    async with connected(rig) as client:
        await pay(client)
        await pay(client)
    first, second = rig.window.asked()
    assert SESSION_GRANT_LABEL in first and ALWAYS_LABEL in first and ALWAYS_LABEL in second


async def test_always_writes_the_rule_of_the_site_after_a_backup_and_asks_no_more(rig: Rig) -> None:
    set_permissions(rig, {"mode": "manual"})
    path = rig.tmp / "config" / "mcp-server-diwall-browser" / "profile.json"
    before = path.read_bytes()
    rig.window.answer(choice="grant_always")
    async with connected(rig) as client:
        first = await pay(client)
        again = await pay(client)
    assert first["ok"] and first["server"]["gate"]["confirmation"] == "granted_always"
    assert again["ok"] and again["server"]["gate"]["confirmation"] == "rule"
    assert len(rig.window.asked()) == 1
    written = json.loads(path.read_text())
    assert written["permissions"]["rules"] == [{"origins": [ORIGIN], "always": True}]
    [backup] = sorted(path.parent.glob("profile.json.bak-*"))
    assert backup.read_bytes() == before and path.stat().st_mode & 0o777 == 0o600
    # Le serveur qui redémarre lit la règle et son accusé : aucune question, ni sur le geste ni sur le réglage.
    async with connected(rig) as client:
        assert (await pay(client))["ok"]
    assert len(rig.window.asked()) == 1


async def test_a_grant_for_the_open_browser_ends_with_the_browser(rig: Rig) -> None:
    set_permissions(rig, {"mode": "manual"})
    rig.window.answer(choice="grant_session")
    async with connected(rig) as client:
        await pay(client)
        assert len(rig.window.asked()) == 1
        await rig.fake.drop()
        await asyncio.sleep(0.2)
        status = await client.call("status")
    assert status["server"]["permissions"]["session_grants"] == []


async def test_a_session_grant_of_the_red_list_keeps_its_two_captures(rig: Rig) -> None:
    set_permissions(rig, {"mode": "session"})
    rig.window.answer(choice="grant_session")
    async with connected(rig) as client:
        await pay(client)
        await pay(client)
    pictures = sorted((rig.paths.project / "evidence").rglob("*.png"))
    assert [path.name for path in pictures].count("before.png") == 2 and [path.name for path in pictures].count("after.png") == 2


# --- sans demander ----------------------------------------------------------------------------------


async def test_dont_ask_refuses_a_payment_without_a_window_and_lets_a_fill_pass(rig: Rig) -> None:
    set_permissions(rig, {"mode": "dont_ask"})
    async with connected(rig) as client:
        refused = await pay(client)
        assert code_of(refused) == "permission_denied" and refused["server"]["error"]["rule"] == "mode"
        assert (await comment(client, "Pseudonyme"))["ok"]
    assert rig.window.questions() == [] and clicks(rig) == 0


# --- sans verrou et l'accusé ------------------------------------------------------------------------


async def test_bypass_without_the_acknowledgement_stays_manual_and_opens_the_setting_window_first(rig: Rig) -> None:
    set_permissions(rig, {"mode": "bypass"}, acknowledged=False)
    rig.window.answer_by_text({ACK_WINDOW: "refuse", PAY_BUTTON: "deny"})
    async with connected(rig) as client:
        refused = await pay(client)
        assert code_of(refused) == "confirmation_denied"
        texts = rig.window.questions()
        assert len(texts) == 2 and ACK_WINDOW in texts[0] and PAY_BUTTON in texts[1]
        assert "il ne vous demande rien, même pour payer, effacer ou changer un mot de passe" in texts[0].replace('<br>', ' ')
        status = await client.call("status")
        permissions_state = status["server"]["permissions"]
        assert permissions_state["mode"] == "bypass" and permissions_state["acknowledged"] is False
        assert permissions_state["effective_mode"] == "manual" and permissions_state["acknowledgement_needed"] is True
        again = await pay(client)
        assert code_of(again) == "confirmation_denied"
    # Le refus tient pour le processus : la question du réglage n'est pas reposée à chaque geste.
    assert [text for text in rig.window.questions() if ACK_WINDOW in text] == [texts[0]]
    assert not (rig.paths.project / "run" / "permissions-ack.json").exists()


async def test_the_acknowledgement_window_accepted_writes_it_and_the_next_payment_goes_with_its_two_captures(rig: Rig) -> None:
    set_permissions(rig, {"mode": "bypass"}, acknowledged=False)
    rig.window.answer_by_text({ACK_WINDOW: "accept"})
    async with connected(rig) as client:
        paid = await pay(client)
        assert paid["ok"] and paid["server"]["gate"]["confirmation"] == "rule" and paid["server"]["gate"]["mode"] == "bypass"
        second = await pay(client)
        assert second["ok"]
        status = await client.call("status")
    assert len(rig.window.questions()) == 1 and ACK_WINDOW in rig.window.questions()[0]
    record = json.loads((rig.paths.project / "run" / "permissions-ack.json").read_text())
    assert record["channel"] == "window" and record["digest"]
    assert status["server"]["permissions"]["acknowledged"] is True and status["server"]["permissions"]["effective_mode"] == "bypass"
    assert status["server"]["permissions"]["acknowledgement_needed"] is False
    pictures = sorted(path.name for path in (rig.paths.project / "evidence").rglob("*.png"))
    assert pictures == ["after.png", "after.png", "before.png", "before.png"]
    lines = [line for line in rig.journal_lines() if line.get("tool") == "click"]
    assert [line["gates"]["decision"] for line in lines] == ["allow"] * 4 and all(line["gates"]["mode"] == "bypass" for line in lines)
    assert clicks(rig) == 6


async def test_a_modified_setting_asks_again_and_a_tightened_one_does_not(rig: Rig) -> None:
    set_permissions(rig, {"mode": "accept_submits"})
    rig.window.answer_by_text({ACK_WINDOW: "accept"})
    async with connected(rig) as client:
        assert (await comment(client, "Envoyer", intent_category="submit"))["ok"]
        assert rig.window.questions() == []
        rig.write_profile(allowed_origins=[ORIGIN, OTHER], permissions={"mode": "accept_submits", "rules": [{"origins": [ORIGIN], "mode": "bypass"}]})
        modified = await comment(client, "Envoyer", intent_category="submit")
        assert modified["ok"]
        [asked] = rig.window.questions()
        assert ACK_WINDOW in asked and ORIGIN in asked
        rig.write_profile(allowed_origins=[ORIGIN, OTHER], permissions={"mode": "dont_ask"})
        tightened = await pay(client)
        assert code_of(tightened) == "permission_denied"
        rig.write_profile(allowed_origins=[ORIGIN, OTHER], permissions={"mode": "read_only"})
        assert code_of(await comment(client, "Pseudonyme")) == "permission_denied"
    assert len(rig.window.questions()) == 1


async def test_the_acknowledgement_is_not_given_by_a_rule_the_model_could_write_in_the_parameters(rig: Rig) -> None:
    set_permissions(rig, {"mode": "bypass"}, acknowledged=False)
    async with connected(rig) as client:
        tab, observed = await open_and_observe(client, PAY_URL)
        refused = await client.call(
            "click", tab_id=tab, snapshot_id=observed["server"]["snapshot_id"], mark=mark_of(observed, "Payer maintenant"), mode="bypass", acknowledged=True
        )
    assert code_of(refused) == "invalid_arguments" and clicks(rig) == 0


async def test_without_a_window_to_show_an_unacknowledged_setting_stays_manual(rig: Rig) -> None:
    set_permissions(rig, {"mode": "bypass"}, acknowledged=False)
    rig.window.present = False
    async with connected(rig) as client:
        refused = await pay(client)
    assert code_of(refused) == "confirmation_unavailable" and clicks(rig) == 0
    assert not (rig.paths.project / "run" / "permissions-ack.json").exists()


# --- le plafond des gestes sans fenêtre -------------------------------------------------------------


async def test_the_fourth_send_of_the_hour_without_a_window_opens_one(rig: Rig) -> None:
    set_permissions(rig, {"mode": "accept_submits"}, limits={"max_unprompted_per_hour": 3})
    async with connected(rig) as client:
        for _ in range(3):
            assert (await comment(client, "Envoyer", intent_category="submit"))["ok"]
        assert rig.window.questions() == []
        rig.window.answer(granted=False)
        fourth = await comment(client, "Envoyer", intent_category="submit")
        assert code_of(fourth) == "confirmation_denied"
        [question] = rig.window.questions()
        assert "Il a déjà agi 3 fois en une heure sans vous demander" in question
        fills = await comment(client, "Pseudonyme")
        assert fills["ok"]


async def test_at_the_ceiling_without_a_window_to_show_the_gesture_is_denied(rig: Rig) -> None:
    set_permissions(rig, {"mode": "accept_submits"}, limits={"max_unprompted_per_hour": 1})
    rig.window.present = False
    async with connected(rig) as client:
        assert (await comment(client, "Envoyer", intent_category="submit"))["ok"]
        denied = await comment(client, "Envoyer", intent_category="submit")
    assert code_of(denied) == "permission_denied" and denied["server"]["error"]["rule"] == "ceiling"


async def test_the_ceiling_comes_back_after_an_hour(rig: Rig) -> None:
    set_permissions(rig, {"mode": "accept_submits"}, limits={"max_unprompted_per_hour": 1})
    async with connected(rig) as client:
        assert (await comment(client, "Envoyer", intent_category="submit"))["ok"]
        rig.clock.now += 3601
        assert (await comment(client, "Envoyer", intent_category="submit"))["ok"]
    assert rig.window.questions() == []


# --- le journal est tenu dans tous les modes ----------------------------------------------------------


@pytest.mark.parametrize("mode", ["accept_submits", "session", "bypass", "manual"])
async def test_an_unwritable_journal_refuses_the_gesture_in_every_mode(rig: Rig, mode: str) -> None:
    set_permissions(rig, {"mode": mode})
    rig.window.answer(choice="grant_session")
    journal = rig.paths.project / "journal" / "operations.jsonl"
    async with connected(rig) as client:
        url = PAY_URL if mode != "accept_submits" else URL
        tab, observed = await open_and_observe(client, url)
        name = "Payer maintenant" if mode != "accept_submits" else "Envoyer"
        extra = {} if mode != "accept_submits" else {"intent_category": "submit"}
        os.chmod(journal, 0o400)
        try:
            refused = await client.call("click", tab_id=tab, snapshot_id=observed["server"]["snapshot_id"], mark=mark_of(observed, name), intent="send", **extra)
        finally:
            os.chmod(journal, 0o600)
    assert code_of(refused) in ("journal_unavailable", "volume_path_refused")
    assert clicks(rig) == 0


# --- ce que le modèle ne règle pas, ce qu'il lit -------------------------------------------------------


async def test_no_tool_schema_carries_a_mode_nor_a_decision(rig: Rig) -> None:
    async with connected(rig) as client:
        tools = (await client.session.list_tools()).tools
    for tool in tools:
        names = {name.lower() for name in tool.inputSchema.get("properties", {})}
        assert not names & {"mode", "decision", "permission", "permissions", "rule", "rules", "approve", "approved", "acknowledged", "grant"}, tool.name
        raw = json.dumps(tool.inputSchema)
        for word in ("bypass", "accept_submits", "read_only", "dont_ask", "ask_once", "permission_denied"):
            assert word not in raw, (tool.name, word)


async def test_status_tells_the_setting_the_rules_the_grants_and_the_count_of_the_hour(rig: Rig) -> None:
    rules = [{"origins": [ORIGIN], "mode": "accept_submits"}, {"origins": ["*"], "deny": ["deletion"]}]
    set_permissions(rig, {"mode": "manual", "rules": rules, "wait_s": 45}, limits={"max_unprompted_per_hour": 7})
    async with connected(rig) as client:
        await comment(client, "Envoyer", intent_category="submit")
        status = await client.call("status")
    state = status["server"]["permissions"]
    assert state["mode"] == "manual" and state["acknowledged"] is True and state["wait_s"] == 45
    assert state["rules"] == rules and state["session_grants"] == []
    assert state["unprompted_last_hour"] == 1 and state["unprompted_limit"] == 7


async def test_a_change_of_the_permissions_leaves_its_profile_changed_line(rig: Rig) -> None:
    async with connected(rig) as client:
        before = await client.call("status")
        assert before["ok"]
        set_permissions(rig, {"mode": "accept_submits"})
        await client.call("status")
    [line] = [entry for entry in rig.journal_lines() if entry.get("event") == "profile_changed"]
    moved = line["changes"]["permissions"]
    assert any("accept_submits" in item for item in moved["added"]) and any("manual" in item for item in moved["removed"])


async def test_always_that_cannot_be_written_holds_while_the_browser_is_open_and_says_it(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    set_permissions(rig, {"mode": "manual"})
    path = rig.tmp / "config" / "mcp-server-diwall-browser" / "profile.json"
    before = path.read_bytes()

    def broken(*_args: Any, **_kwargs: Any) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(operator_profile, "backup_profile", broken)
    rig.window.answer(choice="grant_always")
    async with connected(rig) as client:
        first = await pay(client)
        again = await pay(client)
        status = await client.call("status")
    assert first["ok"] and i18n.text("notice_always_not_written", "fr") in first["server"]["notices"]
    assert again["ok"] and again["server"]["gate"]["confirmation"] == "session"
    assert len(rig.window.asked()) == 1 and path.read_bytes() == before
    assert {grant["origin"] for grant in status["server"]["permissions"]["session_grants"]} == {ORIGIN}
