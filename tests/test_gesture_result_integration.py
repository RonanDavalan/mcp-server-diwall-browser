"""Un formulaire qui envoie par ``fetch`` : le résultat d'un clic confirmé dit si la requête est partie, échouée ou interrompue.

La page ``fetch-submit.html`` change le nom de son bouton pendant l'envoi, comme un formulaire d'annuaire. Un vrai navigateur
de la famille Chromium, un faux canal de confirmation, un serveur de pages qui note chaque requête.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace

import pytest
from fixtures.page_server import PageServer
from test_actions_integration import Rig, browser_home, launched, mark_of, other_pages, pages, rig  # noqa: F401

from mcp_server_diwall_browser import permissions
from mcp_server_diwall_browser.confirm import ConfirmationDecision
from mcp_server_diwall_browser.journal import CALL_FIELDS, CallFields
from mcp_server_diwall_browser.operator_profile import Permissions
from mcp_server_diwall_browser.output import ToolError

pytestmark = pytest.mark.browser

PAGE = "fetch-submit.html"


@pytest.fixture(autouse=True)
def realistic_waits(rig: Rig) -> None:  # noqa: F811
    rig.context.write_silence_s = 0.5
    rig.context.write_max_s = 3.0
    rig.context.settle_start_s = 0.5
    rig.pages.posts.clear()
    profile = replace(rig.profile, permissions=Permissions(mode="manual"))
    rig.profile = profile
    permissions.acknowledge(rig.volume, profile.permissions, profile.confirm_each_change, channel="setup")


async def open_form(rig: Rig, query: str = ""):  # noqa: ANN201, F811
    tab = await rig.registry.open_tab(rig.pages.url(f"{PAGE}?cas=essai{query}"))
    return tab, await rig.observe(tab)


async def page_says(rig: Rig, tab, expected: str) -> str:  # noqa: ANN001, F811
    """Le texte d'état de la page, une fois que son envoi a fini (réponse ou échec)."""
    async with rig.raw(tab) as raw:
        for _ in range(60):
            text = await raw.evaluate("document.getElementById('statut').textContent")
            if text:
                return text
            await asyncio.sleep(0.1)
    return ""


def sent_posts(rig: Rig) -> list[str]:  # noqa: F811
    return [path for path, _body in rig.pages.posts]


async def arrived_posts(rig: Rig, count: int) -> list[str]:  # noqa: F811
    """Les requêtes que le serveur de pages a notées, une fois les ``count`` attendues arrivées : le serveur les écrit après leur départ du navigateur, plus tard sur une machine chargée."""
    for _ in range(100):
        if len(rig.pages.posts) >= count:
            break
        await asyncio.sleep(0.05)
    return sent_posts(rig)


async def test_a_confirmed_submit_click_says_the_request_left_and_the_page_shows_its_answer(rig: Rig) -> None:  # noqa: F811
    tab, snapshot = await open_form(rig)
    fields = CallFields()
    token = CALL_FIELDS.set(fields)
    try:
        outcome = await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Envoyer"), intent="send", intent_category="submit")
    finally:
        CALL_FIELDS.reset(token)
    assert len(rig.channel.texts) == 1
    assert fields["executed"] is True and fields["effect"] == "sent"
    assert outcome.gate["writes"] == 1 and outcome.gate["write_detail"][0].endswith(" sent 200")
    assert any(notice.startswith("page_changed_after_click") for notice in outcome.server["notices"])
    assert await arrived_posts(rig, 1) == ["/envoi?cas=essai"]
    assert await page_says(rig, tab, "Envoyé") == "Envoyé"


async def test_a_submit_click_the_operator_refuses_leaves_the_page_untouched_and_says_nothing_was_executed(rig: Rig) -> None:  # noqa: F811
    tab, snapshot = await open_form(rig)
    rig.channel.decision = ConfirmationDecision.DENIED
    fields = CallFields()
    token = CALL_FIELDS.set(fields)
    try:
        with pytest.raises(ToolError) as caught:
            await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Envoyer"), intent="send", intent_category="submit")
    finally:
        CALL_FIELDS.reset(token)
    assert caught.value.code == "confirmation_denied"
    assert fields["executed"] is False and "effect" not in fields
    assert sent_posts(rig) == []
    async with rig.raw(tab) as raw:
        assert await raw.evaluate("document.getElementById('send').textContent") == "Envoyer"


async def test_an_undeclared_click_the_operator_refuses_after_the_press_is_executed_and_its_request_is_said_failed(rig: Rig) -> None:  # noqa: F811
    tab, snapshot = await open_form(rig)
    rig.channel.decision = ConfirmationDecision.DENIED
    fields = CallFields()
    token = CALL_FIELDS.set(fields)
    try:
        with pytest.raises(ToolError) as caught:
            await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Envoyer"), intent="send")
    finally:
        CALL_FIELDS.reset(token)
    assert caught.value.code == "confirmation_denied"
    # La page a vu son envoi échouer et peut le refaire : le serveur ne dit pas que rien n'est parti.
    assert fields["executed"] is True and fields["effect"] == "unknown"
    assert caught.value.extra_server["gate"]["write_detail"][0].endswith(" failed")
    assert sent_posts(rig) == []
    assert (await page_says(rig, tab, "")).startswith("Échec")


async def test_a_page_that_leaves_its_document_while_its_request_is_held_still_has_it_released_and_says_sent(rig: Rig) -> None:  # noqa: F811
    """Mesuré : le navigateur accepte de relâcher une requête retenue dont la page a quitté le document ; ``interrupted`` ne se dit
    que quand il refuse l'appel (l'état est joué sans navigateur, ``tests/test_gesture_result.py``)."""

    async def operator_takes_a_while() -> None:
        await asyncio.sleep(1.5)

    rig.channel.on_ask = operator_takes_a_while
    tab, snapshot = await open_form(rig, "&nav=400")
    fields = CallFields()
    token = CALL_FIELDS.set(fields)
    try:
        outcome = await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Envoyer"), intent="send")
    finally:
        CALL_FIELDS.reset(token)
    assert fields["executed"] is True and fields["effect"] == "sent"
    assert outcome.gate["write_detail"][0].endswith(" sent 200")


async def test_a_click_in_a_tab_behind_another_reaches_the_page_and_its_request_leaves(rig: Rig) -> None:  # noqa: F811
    tab, _snapshot = await open_form(rig)
    await rig.open("neutral.html")
    async with rig.raw(tab) as raw:
        assert await raw.evaluate("document.visibilityState") == "hidden"
    snapshot = await rig.observe(tab)
    fields = CallFields()
    token = CALL_FIELDS.set(fields)
    try:
        await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Envoyer"), intent="send")
    finally:
        CALL_FIELDS.reset(token)
    assert fields["executed"] is True and fields["effect"] == "sent"
    assert await arrived_posts(rig, 1) == ["/envoi?cas=essai"]


async def test_a_covered_button_in_a_tab_behind_another_is_refused_for_what_covers_it_and_nothing_is_executed(rig: Rig) -> None:  # noqa: F811
    tab, _snapshot = await open_form(rig, "&cover=1")
    await rig.open("neutral.html")
    snapshot = await rig.observe(tab)
    fields = CallFields()
    token = CALL_FIELDS.set(fields)
    try:
        with pytest.raises(ToolError) as caught:
            await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Envoyer"), intent="send")
    finally:
        CALL_FIELDS.reset(token)
    assert caught.value.code == "element_obscured" and caught.value.extra_server["cause"] == "covered"
    assert fields["executed"] is False
    assert sent_posts(rig) == []


async def test_a_send_to_a_site_outside_the_list_names_it_in_the_result_the_journal_and_the_last_request(rig: Rig) -> None:  # noqa: F811
    third = PageServer().start()
    try:
        tab, snapshot = await open_form(rig, f"&b={third.origin}")
        outcome = await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Envoyer"), intent="send", intent_category="submit")
        for _ in range(100):
            if third.posts:
                break
            await asyncio.sleep(0.05)
        delivered = [path for path, _body in third.posts]
    finally:
        third.stop()
    named = {"unlisted": [third.origin], "listed": [], "more": 0}
    assert delivered == ["/envoi?cas=essai"]
    assert outcome.gate["destinations"] == named and "write_to_unlisted_origin" in outcome.gate["signals"]
    assert rig.context.requests.last["destinations"] == named
    lines = [json.loads(line) for line in (rig.paths.project / "journal" / "operations.jsonl").read_text().splitlines()]
    seen = [(line.get("result"), line.get("gates", {}).get("destinations")) for line in lines if line.get("tool") == "click"]
    assert seen[-1][0] != "requested" or seen[-1][1] == named, seen
    assert ("requested", named) in seen, seen
    assert "essai" not in json.dumps(outcome.gate["destinations"])
