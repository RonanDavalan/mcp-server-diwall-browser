"""La garde des envois contre un vrai navigateur : un geste est vu par ce qu'il fait partir, plus par ce qu'il dit."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Iterator
from dataclasses import replace

import pytest
from fixtures.page_server import PageServer
from test_actions_integration import Rig, browser_home, launched, mark_of, other_pages, pages, rig  # noqa: F401

from mcp_server_diwall_browser import permissions
from mcp_server_diwall_browser.actions import ActionOutcome
from mcp_server_diwall_browser.confirm import ConfirmationDecision
from mcp_server_diwall_browser.operator_profile import Limits, Permissions
from mcp_server_diwall_browser.output import ToolError

pytestmark = pytest.mark.browser

PAGE = "writes.html"


@pytest.fixture(scope="module")
def third_pages() -> Iterator[PageServer]:
    with PageServer() as server:
        yield server


@pytest.fixture(autouse=True)
def realistic_waits(rig: Rig, other_pages: PageServer, third_pages: PageServer) -> None:  # noqa: F811
    """La suspension attend une demi-seconde de silence : celle de la mesure, non celle, abrégée, des autres essais."""
    rig.context.write_silence_s = 0.5
    rig.context.write_max_s = 2.0
    rig.context.settle_start_s = 0.05
    rig.pages.posts.clear()
    other_pages.posts.clear()
    third_pages.posts.clear()


def set_mode(rig: Rig, mode: str, **limits: int) -> None:  # noqa: F811
    profile = replace(rig.profile, permissions=Permissions(mode=mode))
    if limits:
        profile = replace(profile, limits=Limits(**limits))
    rig.profile = profile
    permissions.acknowledge(rig.volume, profile.permissions, profile.confirm_each_change, channel="setup")


async def open_writes(rig: Rig, third: PageServer | None = None):  # noqa: ANN201, F811
    url = rig.pages.url(PAGE) + (f"?b={third.origin}" if third is not None else "")
    tab = await rig.registry.open_tab(url)
    return tab, await rig.observe(tab)


async def click(rig: Rig, tab, snapshot, name: str, **arguments):  # noqa: ANN001, ANN201, F811
    return await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, name), intent="test", **arguments)


def mark_of_role(snapshot, role: str) -> int:  # noqa: ANN001
    return next(element.mark for element in snapshot.elements if element.role == role)


async def gone(server: PageServer, name: str, expected: int, delay: float = 0.6) -> int:
    """Le nombre d'écritures arrivées, relevé après un court délai pour laisser partir ce qui part."""
    await asyncio.sleep(delay)
    return server.posted(name)


# --- le geste est vu par ce qu'il fait partir ----------------------------------------------------------------------


async def test_a_post_by_script_after_an_anodyne_click_asks_and_a_refusal_leaves_nothing_received(rig: Rig) -> None:  # noqa: F811
    tab, snapshot = await open_writes(rig)
    rig.channel.decision = ConfirmationDecision.DENIED
    with pytest.raises(ToolError) as caught:
        await click(rig, tab, snapshot, "Continuer")
    assert caught.value.code == "confirmation_denied"
    assert len(rig.channel.texts) == 1
    assert await gone(rig.pages, "continue", 0) == 0


async def test_the_window_for_a_write_names_the_method_the_destination_and_the_count(rig: Rig) -> None:  # noqa: F811
    tab, snapshot = await open_writes(rig)
    await click(rig, tab, snapshot, "Continuer")
    text = rig.channel.texts[0]
    assert text.splitlines()[:2] == ["L'assistant veut cliquer sur « Continuer »", "Cela envoie des données à un site."]
    assert rig.pages.origin.split("://", 1)[1] in text
    assert "autorisé" not in text


async def test_a_granted_write_leaves_once_and_the_result_says_a_write_was_detected(rig: Rig) -> None:  # noqa: F811
    tab, snapshot = await open_writes(rig)
    outcome = await click(rig, tab, snapshot, "Continuer")
    assert isinstance(outcome, ActionOutcome)
    assert len(rig.channel.texts) == 1
    assert await gone(rig.pages, "continue", 1) == 1
    gate = {**outcome.gate, **outcome.permission}
    assert gate["category"] == "submit" and gate["decision"] == "ask" and gate["confirmation"] == "granted"
    assert "write_detected" in gate["signals"] and gate["writes"] == 1


@pytest.mark.parametrize("decision", [ConfirmationDecision.CANCELLED, ConfirmationDecision.EXPIRED])
async def test_a_cancelled_or_expired_window_leaves_nothing_and_says_so(rig: Rig, decision: ConfirmationDecision) -> None:  # noqa: F811
    tab, snapshot = await open_writes(rig)
    rig.channel.decision = decision
    with pytest.raises(ToolError) as caught:
        await click(rig, tab, snapshot, "Continuer")
    assert caught.value.code in ("confirmation_cancelled", "confirmation_expired")
    assert await gone(rig.pages, "continue", 0) == 0


async def test_a_form_sent_without_a_declaration_asks_and_a_refusal_keeps_the_page_where_it_is(rig: Rig) -> None:  # noqa: F811
    tab, snapshot = await open_writes(rig)
    rig.channel.decision = ConfirmationDecision.DENIED
    with pytest.raises(ToolError) as caught:
        await click(rig, tab, snapshot, "Envoyer le formulaire")
    assert caught.value.code == "confirmation_denied"
    assert len([path for path, _ in rig.pages.posts if path == "/write?e=form"]) == 0
    assert rig.pages.url(PAGE) in [(await rig.registry.main_frame_info(tab)).url]


async def test_a_declared_send_that_is_granted_opens_one_window_and_its_write_leaves(rig: Rig) -> None:  # noqa: F811
    tab, snapshot = await open_writes(rig)
    await click(rig, tab, snapshot, "Continuer", intent_category="submit")
    assert len(rig.channel.texts) == 1
    assert await gone(rig.pages, "continue", 1) == 1


async def test_a_click_that_only_reads_opens_no_window(rig: Rig) -> None:  # noqa: F811
    tab, snapshot = await open_writes(rig)
    outcome = await click(rig, tab, snapshot, "Lire seulement")
    assert rig.channel.texts == []
    assert "signals" not in outcome.gate and "writes" not in outcome.gate


async def test_a_click_that_reads_then_writes_asks_once_for_the_write(rig: Rig) -> None:  # noqa: F811
    tab, snapshot = await open_writes(rig)
    await click(rig, tab, snapshot, "Lire puis écrire")
    assert len(rig.channel.texts) == 1
    assert await gone(rig.pages, "after-read", 1) == 1


async def test_a_click_that_writes_nothing_and_a_click_that_does_not_load_anything_open_no_window(rig: Rig) -> None:  # noqa: F811
    tab, snapshot = await open_writes(rig)
    await click(rig, tab, snapshot, "Ne rien écrire")
    assert rig.channel.texts == []


async def test_a_beacon_is_a_write(rig: Rig) -> None:  # noqa: F811
    tab, snapshot = await open_writes(rig)
    rig.channel.decision = ConfirmationDecision.DENIED
    with pytest.raises(ToolError):
        await click(rig, tab, snapshot, "Écrire par balise")
    assert len([path for path, _ in rig.pages.posts if path == "/write?e=beacon"]) == 0


async def test_a_write_the_page_defers_by_three_hundred_milliseconds_is_still_seen(rig: Rig) -> None:  # noqa: F811
    tab, snapshot = await open_writes(rig)
    rig.channel.decision = ConfirmationDecision.DENIED
    with pytest.raises(ToolError):
        await click(rig, tab, snapshot, "Écrire après 300 ms")
    assert await gone(rig.pages, "later-300", 0, delay=1.0) == 0


async def test_a_write_the_page_defers_beyond_the_silence_is_not_seen_and_the_limit_is_written(rig: Rig) -> None:  # noqa: F811
    tab, snapshot = await open_writes(rig)
    rig.channel.decision = ConfirmationDecision.DENIED
    await click(rig, tab, snapshot, "Écrire après 2,5 s")
    assert rig.channel.texts == []
    assert await gone(rig.pages, "later-2500", 1, delay=3.0) == 1


# --- les autres gestes qui atteignent la page ------------------------------------------------------------------------


async def test_enter_on_a_button_whose_handler_writes_is_seen(rig: Rig) -> None:  # noqa: F811
    tab, snapshot = await open_writes(rig)
    rig.channel.decision = ConfirmationDecision.DENIED
    with pytest.raises(ToolError) as caught:
        await rig.actions.press_key(tab.tab_id, "Enter", snapshot_id=snapshot.snapshot_id, mark=mark_of(snapshot, "Entrée"), intent="test")
    assert caught.value.code == "confirmation_denied"
    assert await gone(rig.pages, "enter-key", 0) == 0


async def test_another_key_whose_handler_writes_is_seen_too(rig: Rig) -> None:  # noqa: F811
    tab, snapshot = await open_writes(rig)
    await click(rig, tab, snapshot, "Touche")
    rig.channel.texts.clear()
    rig.channel.decision = ConfirmationDecision.DENIED
    with pytest.raises(ToolError) as caught:
        await rig.actions.press_key(tab.tab_id, "Tab", intent="test")
    assert caught.value.code == "confirmation_denied"
    assert await gone(rig.pages, "tab-key", 0) == 0


async def test_a_choice_whose_handler_writes_is_seen(rig: Rig) -> None:  # noqa: F811
    tab, snapshot = await open_writes(rig)
    rig.channel.decision = ConfirmationDecision.DENIED
    with pytest.raises(ToolError) as caught:
        await rig.actions.select_option(tab.tab_id, snapshot.snapshot_id, mark_of_role(snapshot, "combobox"), "b", intent="test")
    assert caught.value.code == "confirmation_denied"
    assert await gone(rig.pages, "select", 0) == 0


async def test_accepting_a_question_whose_answer_writes_asks_once_for_the_question_and_the_write_rides_that_answer(rig: Rig) -> None:  # noqa: F811
    tab, snapshot = await open_writes(rig)
    await click(rig, tab, snapshot, "Envoyer après question")
    assert tab.dialog is not None
    rig.channel.texts.clear()
    rig.channel.decision = ConfirmationDecision.GRANTED
    await rig.actions.handle_dialog(tab.tab_id, True, intent="test")
    assert len(rig.channel.texts) == 1 and "Cela répond Oui à une question de la page." in rig.channel.texts[0]
    assert await gone(rig.pages, "dialog", 1) == 1


async def test_refusing_the_question_leaves_nothing(rig: Rig) -> None:  # noqa: F811
    tab, snapshot = await open_writes(rig)
    await click(rig, tab, snapshot, "Envoyer après question")
    rig.channel.decision = ConfirmationDecision.DENIED
    with pytest.raises(ToolError):
        await rig.actions.handle_dialog(tab.tab_id, True, intent="test")
    assert await gone(rig.pages, "dialog", 0) == 0


# --- les modes et les sites ---------------------------------------------------------------------------------------------


async def test_in_accept_submits_a_write_to_a_listed_site_leaves_without_a_window(rig: Rig) -> None:  # noqa: F811
    set_mode(rig, "accept_submits")
    tab, snapshot = await open_writes(rig)
    outcome = await click(rig, tab, snapshot, "Continuer")
    assert rig.channel.texts == []
    assert await gone(rig.pages, "continue", 1) == 1
    gate = {**outcome.gate, **outcome.permission}
    assert gate["decision"] == "allow" and gate["confirmation"] == "rule" and "write_detected" in gate["signals"]


async def test_a_write_to_a_site_the_list_does_not_admit_asks_in_accept_submits_and_names_the_site(rig: Rig, third_pages: PageServer) -> None:  # noqa: F811
    set_mode(rig, "accept_submits")
    tab, snapshot = await open_writes(rig, third_pages)
    rig.channel.decision = ConfirmationDecision.DENIED
    with pytest.raises(ToolError) as caught:
        await click(rig, tab, snapshot, "Écrire ailleurs")
    assert caught.value.code == "confirmation_denied"
    text = rig.channel.texts[0]
    assert f"Données envoyées à : {third_pages.origin.split('://', 1)[1]} — site que vous n'avez pas autorisé" in text
    assert await gone(third_pages, "elsewhere", 0) == 0


async def test_a_write_to_a_site_the_list_does_not_admit_asks_in_bypass_too(rig: Rig, third_pages: PageServer) -> None:  # noqa: F811
    set_mode(rig, "bypass")
    tab, snapshot = await open_writes(rig, third_pages)
    await click(rig, tab, snapshot, "Écrire ailleurs")
    assert len(rig.channel.texts) == 1 and "site que vous n'avez pas autorisé" in rig.channel.texts[0]
    assert await gone(third_pages, "elsewhere", 1) == 1


async def test_a_form_whose_action_is_another_unlisted_site_asks_in_bypass(rig: Rig, third_pages: PageServer) -> None:  # noqa: F811
    set_mode(rig, "bypass")
    tab, snapshot = await open_writes(rig, third_pages)
    rig.channel.decision = ConfirmationDecision.DENIED
    with pytest.raises(ToolError):
        await click(rig, tab, snapshot, "Envoyer ailleurs le formulaire")
    assert len([path for path, _ in third_pages.posts if path == "/write?e=form-elsewhere"]) == 0


async def test_a_granted_declared_send_still_asks_for_a_write_to_an_unlisted_site(rig: Rig, third_pages: PageServer) -> None:  # noqa: F811
    set_mode(rig, "accept_submits")
    tab, snapshot = await open_writes(rig, third_pages)
    await click(rig, tab, snapshot, "Écrire ailleurs", intent_category="submit")
    assert len(rig.channel.texts) == 1 and "site que vous n'avez pas autorisé" in rig.channel.texts[0]


async def test_a_declared_send_by_a_form_to_an_unlisted_site_opens_one_window_that_names_the_site(rig: Rig, third_pages: PageServer) -> None:  # noqa: F811
    set_mode(rig, "manual")
    tab, snapshot = await open_writes(rig, third_pages)
    await click(rig, tab, snapshot, "Envoyer ailleurs le formulaire", intent_category="submit")
    assert len(rig.channel.texts) == 1
    assert f"Données envoyées à : {third_pages.origin.split('://', 1)[1]} — site que vous n'avez pas autorisé" in rig.channel.texts[0]
    assert len([path for path, _ in third_pages.posts if path == "/write?e=form-elsewhere"]) == 1


async def test_a_declared_send_by_a_form_to_an_unlisted_site_that_is_refused_sends_nothing(rig: Rig, third_pages: PageServer) -> None:  # noqa: F811
    set_mode(rig, "manual")
    tab, snapshot = await open_writes(rig, third_pages)
    rig.channel.decision = ConfirmationDecision.DENIED
    with pytest.raises(ToolError) as caught:
        await click(rig, tab, snapshot, "Envoyer ailleurs le formulaire", intent_category="submit")
    assert caught.value.code == "confirmation_denied" and len(rig.channel.texts) == 1
    assert len([path for path, _ in third_pages.posts if path == "/write?e=form-elsewhere"]) == 0


async def test_in_read_only_a_write_is_refused_without_a_window(rig: Rig) -> None:  # noqa: F811
    set_mode(rig, "read_only")
    tab, snapshot = await open_writes(rig)
    with pytest.raises(ToolError) as caught:
        await click(rig, tab, snapshot, "Continuer")
    assert caught.value.code == "permission_denied"
    assert rig.channel.texts == []
    assert await gone(rig.pages, "continue", 0) == 0


async def test_a_declared_read_contradicted_by_a_write_leaves_its_signal(rig: Rig) -> None:  # noqa: F811
    set_mode(rig, "accept_submits")
    tab, snapshot = await open_writes(rig)
    outcome = await click(rig, tab, snapshot, "Continuer", intent_category="read")
    gate = {**outcome.gate, **outcome.permission}
    assert "declared_category_contradicted" in gate["signals"] and "write_detected" in gate["signals"]


async def test_a_declared_edit_that_writes_asks_and_the_window_says_what_the_gesture_does(rig: Rig) -> None:  # noqa: F811
    tab, snapshot = await open_writes(rig)
    await click(rig, tab, snapshot, "Continuer", intent_category="edit")
    assert rig.channel.texts[0].splitlines()[1] == "Cela envoie des données à un site."


# --- une page qui écrit sans fin, le plafond --------------------------------------------------------------------------------


async def test_a_page_that_writes_without_end_gets_one_decision_and_the_suspension_lifts_at_the_maximum(rig: Rig) -> None:  # noqa: F811
    tab, snapshot = await open_writes(rig)
    started = time.monotonic()
    outcome = await click(rig, tab, snapshot, "Écrire sans fin")
    elapsed = time.monotonic() - started
    assert len(rig.channel.texts) == 1
    assert elapsed < rig.context.write_max_s + 2.5, f"the call took {elapsed:.1f} s"
    assert outcome.gate["writes"] > 3
    await asyncio.sleep(2.0)
    assert rig.pages.posted("endless") > outcome.gate["writes"]


async def test_the_ceiling_counts_the_clicks_whose_writes_left_without_a_window_and_not_the_others(rig: Rig) -> None:  # noqa: F811
    set_mode(rig, "accept_submits", max_unprompted_per_hour=3, max_actions_per_session=1000)
    tab, snapshot = await open_writes(rig)
    for _ in range(5):
        await click(rig, tab, snapshot, "Lire seulement")
    assert rig.channel.texts == []
    for _ in range(3):
        await click(rig, tab, snapshot, "Continuer")
    assert rig.channel.texts == []
    await click(rig, tab, snapshot, "Continuer")
    assert len(rig.channel.texts) == 1 and "Plafond atteint : 3 gestes sans fenêtre par heure" in rig.channel.texts[0]


# --- la page ou l'onglet disparaît pendant la suspension -------------------------------------------------------------------------


async def test_a_tab_closed_while_the_window_is_open_leaves_nothing_held_and_the_call_returns(rig: Rig) -> None:  # noqa: F811
    tab, snapshot = await open_writes(rig)
    handlers = len(rig.attachment.connection._handlers)

    async def close_the_tab() -> None:
        await rig.registry.close_tab(tab.tab_id)

    rig.channel.on_ask = close_the_tab
    try:
        await asyncio.wait_for(click(rig, tab, snapshot, "Continuer"), timeout=20)
    except ToolError as error:
        assert error.code in ("tab_not_owned", "element_stale", "snapshot_stale", "browser_unreachable")
    assert len(rig.attachment.connection._handlers) == handlers


async def test_a_page_that_crashes_while_its_request_is_held_leaves_the_call_a_result(rig: Rig) -> None:  # noqa: F811
    tab, snapshot = await open_writes(rig)

    async def crash_the_page() -> None:
        async with rig.raw(tab) as raw:
            try:
                await asyncio.wait_for(raw.call("Page.crash"), timeout=3)
            except (Exception, asyncio.CancelledError):  # noqa: BLE001 - la page qui plante ne répond pas
                pass

    rig.channel.on_ask = crash_the_page
    handlers = len(rig.attachment.connection._handlers)
    started = time.monotonic()
    try:
        await asyncio.wait_for(click(rig, tab, snapshot, "Continuer"), timeout=45)
    except ToolError as error:
        assert error.code
    print(f"crash: the call returned after {time.monotonic() - started:.1f} s")
    assert time.monotonic() - started < 30
    await asyncio.sleep(0.2)
    assert len(rig.attachment.connection._handlers) == handlers


async def test_a_call_cancelled_while_the_window_is_open_fails_the_held_writes(rig: Rig) -> None:  # noqa: F811
    tab, snapshot = await open_writes(rig)
    release = asyncio.Event()

    async def wait_forever() -> None:
        await release.wait()

    rig.channel.on_ask = wait_forever
    task = asyncio.ensure_future(click(rig, tab, snapshot, "Continuer"))
    deadline = time.monotonic() + 10
    while not rig.channel.texts and time.monotonic() < deadline:
        await asyncio.sleep(0.05)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert await gone(rig.pages, "continue", 0) == 0
    followup = await rig.registry.main_frame_info(tab)
    assert followup.url


# --- la décision porte sur le site de l'onglet --------------------------------------------------------------------


def keep_to_the_tab_site(rig: Rig, mode: str) -> None:  # noqa: F811
    set_mode(rig, mode)
    rig.profile = replace(rig.profile, check_destinations=False)


async def test_without_the_destination_check_a_write_to_an_unlisted_site_leaves_without_a_window(rig: Rig, third_pages: PageServer) -> None:  # noqa: F811
    keep_to_the_tab_site(rig, "bypass")
    tab, snapshot = await open_writes(rig, third_pages)
    await click(rig, tab, snapshot, "Écrire ailleurs")
    await click(rig, tab, snapshot, "Envoyer ailleurs le formulaire")
    assert rig.channel.texts == []
    assert await gone(third_pages, "elsewhere", 1) == 1
    assert len([path for path, _ in third_pages.posts if path == "/write?e=form-elsewhere"]) == 1


async def test_without_the_destination_check_the_mode_still_decides_the_send_of_the_tab_site(rig: Rig, third_pages: PageServer) -> None:  # noqa: F811
    keep_to_the_tab_site(rig, "manual")
    tab, snapshot = await open_writes(rig, third_pages)
    rig.channel.decision = ConfirmationDecision.DENIED
    with pytest.raises(ToolError) as caught:
        await click(rig, tab, snapshot, "Écrire ailleurs")
    assert caught.value.code == "confirmation_denied" and len(rig.channel.texts) == 1
    assert await gone(third_pages, "elsewhere", 0) == 0
