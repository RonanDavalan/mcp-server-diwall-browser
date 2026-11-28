"""Un réglage que l'opérateur n'a pas accusé ne décide pas moins strictement que ``manual``, sans cesser de refuser ce que le
profil refuse : le refus, la porte et ``status`` nomment le mode qui décide réellement."""

from __future__ import annotations

import pytest
from test_permissions import SITE, config, listed
from test_permissions_server import pay, set_permissions
from test_server import ORIGIN, Rig, code_of, connected, rig  # noqa: F401 - rig is a fixture

from mcp_server_diwall_browser import permissions
from mcp_server_diwall_browser.origin import parse_origin
from mcp_server_diwall_browser.permissions import decide

# Une règle qui ouvre, pour un autre site : le réglage entier demande alors un accusé.
OPENS = [{"origins": ["https://autre.example.invalid"], "allow": ["submit"]}]
CASES = [
    ("dont_ask", "submit", "deny", "dont_ask"),
    ("dont_ask", "payment", "deny", "dont_ask"),
    ("read_only", "edit", "deny", "read_only"),
    ("manual", "submit", "ask", "manual"),
    ("accept_submits", "submit", "ask", "manual"),
    ("session", "submit", "ask", "manual"),
    ("bypass", "payment", "ask", "manual"),
]


@pytest.mark.parametrize(("mode", "category", "decision", "named"), CASES)
def test_without_the_acknowledgement_the_decision_names_the_mode_that_decides(mode: str, category: str, decision: str, named: str) -> None:
    choice = decide(config(mode, OPENS), (), parse_origin(SITE), category, acknowledged=False)
    assert (choice.decision, choice.mode) == (decision, named)


@pytest.mark.parametrize(("mode", "named"), [("dont_ask", "dont_ask"), ("read_only", "read_only"), ("bypass", "manual")])
def test_without_the_acknowledgement_a_rule_that_carries_a_mode_is_named_by_what_it_still_closes(mode: str, named: str) -> None:
    rules = [{"origins": [SITE], "mode": mode}, *OPENS]
    assert decide(config("manual", rules), (), parse_origin(SITE), "submit", acknowledged=False).mode == named


def test_without_the_acknowledgement_a_gesture_held_by_confirm_each_change_names_the_mode_that_decides() -> None:
    origin = parse_origin(SITE)
    held = permissions.uncategorised(config("bypass"), listed(SITE), origin, acknowledged=False)
    assert held is not None and held.mode == "manual"
    held = permissions.uncategorised(config("dont_ask", OPENS), listed(SITE), origin, acknowledged=False)
    assert held is not None and held.mode == "dont_ask"


@pytest.mark.parametrize("mode", ["dont_ask", "read_only"])
async def test_the_refusal_and_status_name_the_closed_mode_of_a_setting_not_acknowledged(rig: Rig, mode: str) -> None:  # noqa: F811
    set_permissions(rig, {"mode": mode, "rules": OPENS}, acknowledged=False)
    async with connected(rig) as client:
        refused = await pay(client)
        status = await client.call("status")
    assert code_of(refused) == "permission_denied"
    message = refused["server"]["error"]["message"]
    assert mode in message and "manual" not in message, message
    assert refused["server"]["gate"]["mode"] == mode
    state = status["server"]["permissions"]
    assert state["acknowledged"] is False and state["effective_mode"] == mode


@pytest.mark.parametrize("mode", ["accept_submits", "session", "bypass"])
async def test_status_names_manual_while_an_open_mode_is_not_acknowledged(rig: Rig, mode: str) -> None:  # noqa: F811
    set_permissions(rig, {"mode": mode}, acknowledged=False)
    async with connected(rig) as client:
        status = await client.call("status")
    assert status["server"]["permissions"]["effective_mode"] == "manual"
