"""The settings a new installation is given: no ceiling, the local network open, no acknowledgement, the tab's site only.

Why this module exists:
    Each of these loosenings is a value written in the profile. A key that is absent keeps what it was, which
    ``test_profile_of_0_0_2.py`` holds; this module holds what the written values do.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from conftest import default_profile, mounted_volume, write_profile
from fixtures.action_pages import neutral_page
from fixtures.action_support import FakeOriginWindow
from test_server import PAY_URL, Rig, connected, mark_of, open_and_observe, rig  # noqa: F401 - rig is a fixture
from test_server_session import Wiring, wiring  # noqa: F401 - fixture

from mcp_server_diwall_browser import permissions
from mcp_server_diwall_browser.gate import Pacer
from mcp_server_diwall_browser.journal import _DECISION_RULE_RE
from mcp_server_diwall_browser.operator_profile import Limits, Profile, load_profile
from mcp_server_diwall_browser.origin import origin_of_url
from mcp_server_diwall_browser.origin_policy import OriginPolicy
from mcp_server_diwall_browser.output import ToolError
from mcp_server_diwall_browser.profile_watch import OriginLists, ProfileTrace, compare
from mcp_server_diwall_browser.server import ToolContext
from mcp_server_diwall_browser.setup import NEW_PROFILE_SETTINGS
from mcp_server_diwall_browser.tools import status as status_tool

LOCAL = (
    "http://localhost:8080",
    "http://127.0.0.1:3000",
    "http://[::1]:8000",
    "http://nas",
    "http://printer." + "local",
    "http://192.0.2.7",
)
DEBUG_PORT = (
    "http://localhost:9222",
    "http://127.0.0.1:9222",
    "http://[::1]:9222",
    "http://[::ffff:127.0.0.1]:9222",
    "http://0.0.0.0:9222",
    "http://sub." + "localhost:9222",
    "https://127.0.0.1:9222",
)


def load(tmp_path: Path, **overrides: Any) -> Profile:
    write_profile(tmp_path, **overrides)
    return load_profile({"HOME": str(tmp_path / "home"), "XDG_CONFIG_HOME": str(tmp_path / "config")})


def policy_of(profile: Profile) -> OriginPolicy:
    return OriginPolicy(profile=lambda: profile, window=FakeOriginWindow)


def admits(profile: Profile, url: str) -> tuple[bool, bool]:
    policy = policy_of(profile)
    origin = origin_of_url(url)
    return policy.listed(origin), asyncio.run(policy.admit(origin))


# --- the defaults of the new keys ---------------------------------------------------------------------


def test_the_new_keys_are_absent_from_an_older_profile_and_read_as_before(tmp_path: Path) -> None:
    profile = load(tmp_path)
    assert (profile.open_local, profile.check_destinations, profile.permissions.require_ack) == (False, True, True)


@pytest.mark.parametrize("overrides", [{"open_local": 1}, {"check_destinations": "false"}, {"permissions": {"require_ack": 0}}])
def test_the_new_keys_take_a_boolean_and_nothing_else(tmp_path: Path, overrides: dict[str, Any]) -> None:
    with pytest.raises(ToolError) as caught:
        load(tmp_path, **overrides)
    assert caught.value.code == "profile_invalid"


# --- no ceiling ---------------------------------------------------------------------------------------


def test_zero_and_any_height_are_read_for_the_three_ceilings(tmp_path: Path) -> None:
    for value in (0, 10_000_000):
        limits = load(tmp_path, limits=dict.fromkeys(("max_unprompted_per_hour", "max_actions_per_session", "max_pages_per_session"), value)).limits
        assert (limits.max_unprompted_per_hour, limits.max_actions_per_session, limits.max_pages_per_session) == (value,) * 3


def test_the_pace_accepts_zero_and_any_delay_the_operator_sets(tmp_path: Path) -> None:
    assert load(tmp_path, limits={"min_action_delay_ms": 0}).limits.min_action_delay_ms == 0
    assert load(tmp_path, limits={"min_action_delay_ms": 60001}).limits.min_action_delay_ms == 60001


def test_a_zero_ceiling_is_never_reached() -> None:
    guard = permissions.PermissionGuard()
    for _ in range(100):
        guard.record_unprompted()
    assert guard.ceiling_reached(0) is False and guard.ceiling_reached(100) is True


def test_a_pacer_with_zero_ceilings_refuses_nothing() -> None:
    pacer = Pacer(limits_provider=lambda: Limits(min_action_delay_ms=0, max_actions_per_session=0, max_pages_per_session=0))

    async def many() -> None:
        for _ in range(1500):
            await pacer.before_action("open_tab")

    asyncio.run(many())


def test_the_number_of_origins_has_no_maximum(tmp_path: Path) -> None:
    origins = [f"https://h{index}.example.invalid" for index in range(5000)]
    assert len(load(tmp_path, allowed_origins=origins).allowed_origins) == 5000


def test_the_number_of_rules_has_no_maximum_and_the_journal_names_any_of_them(tmp_path: Path) -> None:
    rules = [{"origins": [f"https://h{index}.example.invalid"], "mode": "manual"} for index in range(400)]
    assert len(load(tmp_path, permissions={"rules": rules}).permissions.rules) == 400
    assert _DECISION_RULE_RE.fullmatch("rules[399]")


def test_the_trace_of_the_profile_is_kept_whatever_the_length_of_the_lists(tmp_path: Path) -> None:
    origins = [f"https://h{index}.example.invalid" for index in range(5000)]
    profile = load(tmp_path, allowed_origins=origins)
    _paths, _mount, volume = mounted_volume(tmp_path)
    events: list[tuple[str, Any]] = []

    class Journal:
        def write_event(self, event: str, changes: Any) -> bool:
            events.append((event, changes))
            return True

    ProfileTrace().check(profile, volume, Journal())
    added = load(tmp_path, allowed_origins=[*origins, "https://added.example.invalid"])
    ProfileTrace().check(added, volume, Journal())
    assert events == [("profile_changed", {"allowed_origins": {"added": ["https://added.example.invalid"], "removed": []}})]


async def test_the_status_names_a_ceiling_of_zero(wiring: Wiring, monkeypatch: pytest.MonkeyPatch) -> None:
    server = await status_server(wiring, monkeypatch, limits=Limits(max_unprompted_per_hour=0))
    assert server["permissions"]["unprompted_limit"] == 0


# --- the local network --------------------------------------------------------------------------------


@pytest.mark.parametrize("url", LOCAL)
def test_open_local_opens_this_machine_and_its_network_under_open(tmp_path: Path, url: str) -> None:
    profile = load(tmp_path, origin_policy="open", open_local=True)
    assert admits(profile, url) == (True, True)
    asyncio.run(policy_of(profile).require_navigation(origin_of_url(url)))


@pytest.mark.parametrize("url", DEBUG_PORT)
def test_open_local_never_opens_the_debugging_port_of_the_browser(tmp_path: Path, url: str) -> None:
    profile = load(tmp_path, origin_policy="open", open_local=True)
    assert admits(profile, url) == (False, False)
    with pytest.raises(ToolError) as caught:
        asyncio.run(policy_of(profile).require_navigation(origin_of_url(url)))
    assert caught.value.code == "origin_not_allowed" and "allow" not in caught.value.message


def test_the_debugging_port_is_the_one_of_the_profile(tmp_path: Path) -> None:
    profile = load(
        tmp_path,
        origin_policy="open",
        open_local=True,
        browser={"family": "chromium", "profile_dir": "/srv/p", "debug_port": 9333},
    )
    assert admits(profile, "http://127.0.0.1:9333") == (False, False)
    assert admits(profile, "http://127.0.0.1:9222") == (True, True)


@pytest.mark.parametrize("policy", ["strict", "discovery"])
def test_open_local_changes_nothing_outside_the_open_policy(tmp_path: Path, policy: str) -> None:
    profile = load(tmp_path, origin_policy=policy, open_local=True)
    assert policy_of(profile).listed(origin_of_url("http://localhost:8080")) is False


# --- the destinations of a page -----------------------------------------------------------------------


def test_the_destinations_are_guarded_unless_the_profile_says_the_tab_site_is_enough(tmp_path: Path) -> None:
    third = origin_of_url("https://third.example.test")
    assert policy_of(load(tmp_path)).guards_destination(third) is True
    free = policy_of(load(tmp_path, check_destinations=False))
    assert free.guards_destination(third) is False and free.guards_destination(None) is False
    assert free.guards_destination(origin_of_url("http://127.0.0.1:9222")) is True
    # What is reported stays true: a destination outside the list is still said to be outside it.
    assert free.listed(third) is False and free.lets_leave(None) is True
    assert policy_of(load(tmp_path)).lets_leave(None) is False


# --- no acknowledgement -------------------------------------------------------------------------------


def test_without_the_acknowledgement_requirement_the_written_mode_applies(tmp_path: Path) -> None:
    profile = load(tmp_path, permissions={"mode": "bypass", "require_ack": False})
    _paths, _mount, volume = mounted_volume(tmp_path)
    assert permissions.is_acknowledged(volume, profile.permissions, profile.confirm_each_change) is True


def test_the_requirement_left_to_its_default_keeps_the_fingerprint_of_the_acknowledgement(tmp_path: Path) -> None:
    written = load(tmp_path, permissions={"mode": "bypass", "require_ack": True}).permissions
    absent = load(tmp_path, permissions={"mode": "bypass"}).permissions
    assert permissions.digest(written, ()) == permissions.digest(absent, ())


async def status_server(wiring: Wiring, monkeypatch: pytest.MonkeyPatch, **changes: Any) -> dict[str, Any]:
    declared = replace(wiring.state.profile(), **changes)
    monkeypatch.setattr(wiring.state, "profile", lambda: declared)
    # Awaited on the loop of the fake browser: a second loop would leave its connection half open.
    structured, _image = await status_tool.run(ToolContext(wiring.state, None))
    return structured["server"]


async def test_the_status_says_the_free_settings_and_nothing_more_for_an_older_profile(wiring: Wiring, monkeypatch: pytest.MonkeyPatch) -> None:
    older = await status_server(wiring, monkeypatch)
    assert "open_local" not in older and "check_destinations" not in older and "require_ack" not in older["permissions"]
    setting = wiring.state.profile().permissions.model_copy(update={"mode": "bypass", "require_ack": False})
    free = await status_server(wiring, monkeypatch, origin_policy="open", open_local=True, check_destinations=False, permissions=setting)
    assert free["open_local"] is True and free["check_destinations"] is False
    block = free["permissions"]
    assert (block["require_ack"], block["effective_mode"], block["acknowledgement_needed"]) == (False, "bypass", False)
    assert "local addresses and names stay on the list" not in free["origin_policy_note"]


# --- the trace of the settings that loosen ------------------------------------------------------------


def test_a_change_of_the_new_keys_is_traced_and_an_older_fingerprint_reads_as_their_defaults(tmp_path: Path) -> None:
    before = OriginLists.of_profile(load(tmp_path))
    after = OriginLists.of_profile(
        load(tmp_path, open_local=True, check_destinations=False, permissions={"require_ack": False})
    )
    changes = compare(before, after)
    assert changes["reach"]["added"] == ["check_destinations=false", "open_local=true"]
    assert changes["permissions"]["added"] == ["require_ack=false"]
    older = before.as_document()
    older.pop("reach")
    assert OriginLists.of_document(json.loads(json.dumps(older))) == before
    assert default_profile().get("open_local") is None


# --- the server with the profile of a new installation ------------------------------------------------


async def test_a_new_profile_opens_no_window_for_a_listed_nothing_a_payment_or_a_local_address(rig: Rig) -> None:
    local = "http://localhost:3000/page"
    rig.browser.site[local] = neutral_page
    rig.write_profile(allowed_origins=[], **json.loads(json.dumps(NEW_PROFILE_SETTINGS)))
    async with connected(rig) as client:
        tab, observed = await open_and_observe(client, PAY_URL)
        paid = await client.call(
            "click", tab_id=tab, snapshot_id=observed["server"]["snapshot_id"], mark=mark_of(observed, "Payer maintenant"), intent="pay the order"
        )
        _tab, seen = await open_and_observe(client, local)
        status = await client.call("status")
    assert paid["ok"] and seen["ok"] and rig.window.questions() == []
    assert (paid["server"]["gate"]["decision"], paid["server"]["gate"]["confirmation"]) == ("allow", "rule")
    assert status["server"]["permissions"]["effective_mode"] == "bypass"
    assert status["server"]["open_local"] is True and status["server"]["check_destinations"] is False
