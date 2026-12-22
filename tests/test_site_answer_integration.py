"""Ce que le site a répondu à un envoi : le code de chaque écriture, son résumé, et « non parti » seulement quand rien d'autre ne pouvait partir.

Un vrai navigateur de la famille Chromium, un faux canal de confirmation, et le serveur de pages qui répond 200, 302, 403 et
500, coupe la connexion ou se tait.
"""

from __future__ import annotations

import asyncio
import json

import pytest
from fixtures.page_server import PLANTED_BODY, PLANTED_HEADER, PLANTED_QUERY
from test_actions_integration import Rig, browser_home, launched, mark_of, other_pages, pages, rig  # noqa: F401
from test_gesture_result_integration import realistic_waits  # noqa: F401

from mcp_server_diwall_browser.confirm import ConfirmationDecision
from mcp_server_diwall_browser.journal import CALL_FIELDS, CallFields
from mcp_server_diwall_browser.output import ToolError

pytestmark = pytest.mark.browser

PLANTED = (PLANTED_BODY, PLANTED_HEADER, PLANTED_QUERY, "planted-sent-query-2b8d", "planted-sent-body-e140")


async def press(rig: Rig, case: str, mode: str = "fetch"):  # noqa: ANN201, F811
    """Cliquer le bouton de la page ; rend ce que le résultat du geste dit (porte, champs) et le code d'erreur s'il est refusé."""
    tab = await rig.registry.open_tab(rig.pages.url(f"answer.html?mode={mode}&cas={case}"))
    if mode == "worker":
        async with rig.raw(tab) as raw:
            for _ in range(100):
                if await raw.evaluate("!!navigator.serviceWorker.controller"):
                    break
                await asyncio.sleep(0.05)
    snapshot = await rig.observe(tab)
    fields = CallFields()
    token = CALL_FIELDS.set(fields)
    try:
        outcome = await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Envoyer"), intent="send")
    except ToolError as error:
        return error.extra_server["gate"], fields, error.code
    finally:
        CALL_FIELDS.reset(token)
    return outcome.gate, fields, None


def nothing_planted(*said: object) -> None:
    text = json.dumps(said, default=str)
    assert not [word for word in PLANTED if word in text]


@pytest.mark.parametrize(
    ("case", "end", "answer"),
    [
        ("ok", " sent 200", "answered"),
        ("moved", " sent 302", "answered"),
        ("refused", " sent 403", "rejected"),
        ("broken", " sent 500", "rejected"),
        ("cut", " sent network_error", "failed"),
        ("silent", " sent", "none_seen"),
    ],
)
@pytest.mark.parametrize("mode", ["fetch", "form"])
async def test_each_answer_of_the_site_is_said_with_its_code_and_nothing_else(rig: Rig, mode: str, case: str, end: str, answer: str) -> None:  # noqa: F811
    gate, fields, code = await press(rig, case, mode)
    assert code is None
    assert fields["effect"] == "sent" and fields["answer"] == answer
    assert gate["write_detail"][0].endswith(end)
    nothing_planted(gate, fields)


async def test_a_page_that_sends_again_after_the_refusal_is_not_said_not_sent(rig: Rig) -> None:  # noqa: F811
    rig.channel.decision = ConfirmationDecision.DENIED
    gate, fields, code = await press(rig, "ok", "retry")
    assert code == "confirmation_denied"
    for _ in range(100):
        if rig.pages.posts:
            break
        await asyncio.sleep(0.05)
    assert len(rig.pages.posts) == 1, "the page's second send is the one nothing holds"
    assert fields["effect"] == "unknown" and fields["answer"] == "none_seen"


async def test_a_refused_form_submission_on_a_page_without_a_worker_is_not_sent(rig: Rig) -> None:  # noqa: F811
    rig.channel.decision = ConfirmationDecision.DENIED
    gate, fields, code = await press(rig, "ok", "form")
    assert code == "confirmation_denied"
    assert fields["effect"] == "not_sent" and gate["write_detail"][0].endswith(" failed")
    assert rig.pages.posts == []


async def test_a_refused_form_submission_on_a_page_a_worker_holds_is_said_unknown(rig: Rig) -> None:  # noqa: F811
    rig.channel.decision = ConfirmationDecision.DENIED
    _gate, fields, code = await press(rig, "ok", "worker")
    assert code == "confirmation_denied"
    assert fields["effect"] == "unknown"
