"""A profile written by 0.0.2 decides today exactly what it decided in 0.0.2.

Why this module exists:
    An update keeps the behaviour of the installation in place: the defaults of the code are the contract the operator
    accepted. Every expected value below is written out, not computed from the code under test, and the module uses only
    what 0.0.2 already had, so that it also runs against the sources of the tag ``v0.0.2``.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest
from conftest import mounted_volume, write_profile
from fixtures.action_support import FakeOriginWindow

from mcp_server_diwall_browser import permissions
from mcp_server_diwall_browser.confirm import OriginAnswer
from mcp_server_diwall_browser.operator_profile import Profile, load_profile
from mcp_server_diwall_browser.origin import origin_of_url
from mcp_server_diwall_browser.origin_policy import OriginPolicy

LISTED = "https://listed.example.invalid"
PUBLIC = "https://unknown.example.invalid"
LOCAL_URLS = (
    "http://localhost:8080",
    "http://127.0.0.1:9222",
    "http://192.0.2.7",
    "http://nas",
    "http://printer." + "local",
)
CATEGORIES = ("edit", "submit", "dialog", "upload", "payment", "deletion", "secret_change")


def written_by_setup_create(policy: str) -> dict[str, Any]:
    """The document of ``setup create`` of 0.0.2, key for key; the operator changed ``origin_policy`` and added a site."""
    return {
        "schema_version": 1,
        "secrets_dir": "/srv/vaults/Main",
        "secrets_crypt_dir": "/srv/vaults/Main.enc",
        "allowed_origins": [LISTED],
        "confirm_each_change": [],
        "local_model_origins": [],
        "origin_policy": policy,
        "browser": {"family": "chromium", "profile_dir": "/srv/vaults/Main/profile", "debug_port": 9222},
    }


def load(tmp_path: Path, document: dict[str, Any]) -> Profile:
    write_profile(tmp_path, **document)
    return load_profile({"HOME": str(tmp_path / "home"), "XDG_CONFIG_HOME": str(tmp_path / "config")})


def admitted(profile: Profile, url: str, *, answer: OriginAnswer | None = None) -> tuple[bool, bool, int]:
    """What the policy says of an address: listed without asking, admitted to a reading, windows shown."""
    window = FakeOriginWindow()
    if answer is not None:
        window.answer = answer
    policy = OriginPolicy(profile=lambda: profile, window=lambda: window)
    origin = origin_of_url(url)
    listed = policy.listed(origin)
    read = asyncio.run(policy.admit(origin))
    return listed, read, len(window.texts)


@pytest.mark.parametrize(
    ("policy", "public", "local"),
    [
        ("strict", (False, False, 0), (False, False, 0)),
        ("discovery", (False, False, 1), (False, False, 1)),
        ("open", (True, True, 0), (False, False, 0)),
    ],
)
def test_the_sites_admitted_are_those_of_0_0_2(tmp_path: Path, policy: str, public: tuple, local: tuple) -> None:
    profile = load(tmp_path, written_by_setup_create(policy))
    assert admitted(profile, LISTED) == (True, True, 0)
    assert admitted(profile, PUBLIC, answer=OriginAnswer.REFUSED) == public
    for url in LOCAL_URLS:
        assert admitted(profile, url, answer=OriginAnswer.REFUSED) == local, url


@pytest.mark.parametrize("policy", ["strict", "discovery", "open"])
def test_the_ceilings_and_the_pace_are_those_of_0_0_2(tmp_path: Path, policy: str) -> None:
    limits = load(tmp_path, written_by_setup_create(policy)).limits
    assert (limits.min_action_delay_ms, limits.max_actions_per_session, limits.max_pages_per_session) == (250, 1000, 200)
    assert (limits.max_unprompted_per_hour, limits.max_text_chars, limits.download_max_bytes) == (30, 20000, 104857600)


MANUAL = {"edit": "allow", "submit": "ask", "dialog": "ask", "upload": "ask", "payment": "ask", "deletion": "ask", "secret_change": "ask"}
ACCEPT = {**MANUAL, "submit": "allow", "dialog": "allow"}
BYPASS = dict.fromkeys(CATEGORIES, "allow")


@pytest.mark.parametrize("policy", ["strict", "discovery", "open"])
@pytest.mark.parametrize("acknowledged", [False, True], ids=["without acknowledgement", "acknowledged"])
@pytest.mark.parametrize(
    ("setting", "with_ack"),
    [(None, MANUAL), ({"mode": "manual"}, MANUAL), ({"mode": "accept_submits"}, ACCEPT), ({"mode": "bypass"}, BYPASS)],
    ids=["no permissions key", "manual", "accept_submits", "bypass"],
)
def test_the_decisions_of_the_gestures_are_those_of_0_0_2(
    tmp_path: Path, policy: str, setting: dict[str, Any] | None, with_ack: dict[str, str], acknowledged: bool
) -> None:
    document = written_by_setup_create(policy)
    if setting is not None:
        document["permissions"] = setting
    profile = load(tmp_path, document)
    _paths, _mount, volume = mounted_volume(tmp_path)
    if acknowledged:
        permissions.acknowledge(volume, profile.permissions, profile.confirm_each_change, channel="setup")
    held = permissions.is_acknowledged(volume, profile.permissions, profile.confirm_each_change)
    opens = setting is not None and setting["mode"] in ("accept_submits", "bypass")
    assert held is (acknowledged or not opens)
    origin = origin_of_url(LISTED)
    decided = {
        category: permissions.decide(profile.permissions, profile.confirm_each_change, origin, category, acknowledged=held).decision
        for category in CATEGORIES
    }
    assert decided == (with_ack if held else MANUAL)
