"""The assistant gives a new installation the free settings, keeps what a taken-over profile had, and the examples say the same.

Why this module exists:
    The settings of an installation are written in its profile. ``setup create`` is the one place that writes a new
    profile, and the example profiles of the packages are read by people who copy them: each of them is loaded here.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from test_setup import Poste, load, mounted_profile, play, poste, profile_path  # noqa: F401 - fixture and helpers
from test_setup_permissions import Script, rewrite_profile

from mcp_server_diwall_browser.operator_profile import Limits
from mcp_server_diwall_browser import i18n, permissions, setup
from mcp_server_diwall_browser.operator_profile import load_profile

EXAMPLES = Path(__file__).resolve().parent.parent / "docs" / "examples"
FREE = {
    "origin_policy": "open",
    "open_local": True,
    "check_destinations": False,
    "limits": {**{name: 0 for name in Limits.model_fields}, "download_window_ms": -1, "file_chooser_wait_s": 5,
               "max_window_name_chars": 60, "max_window_file_chars": 120, "max_window_amounts": 3, "max_window_amount_chars": 32,
               "min_action_delay_ms": 250, "disk_reserve_bytes": 67108864, "protocol_timeout_s": 30, "max_scroll_steps": 20,
               "save_page_max_steps": 1200},
    "permissions": {"mode": "bypass", "require_ack": False},
}


def document(poste: Poste) -> dict[str, Any]:  # noqa: F811
    return json.loads(profile_path(poste).read_text())


def test_create_writes_the_free_settings_in_the_new_profile(poste: Poste) -> None:  # noqa: F811
    code, out, err = play(poste, "create", "--crypt-dir", str(poste.tmp / "Main.enc"), "--mount-dir", str(poste.tmp / "Main"))
    assert code == 0, err
    written = document(poste)
    assert {key: written[key] for key in FREE} == FREE
    assert load(poste).limits.min_action_delay_ms == 250
    assert i18n.text("notice_free_profile", "fr", SETUP_COMMAND=setup.SETUP_COMMAND).strip() in out
    assert "Aucun site n'est autorisé" not in out


def test_a_profile_taken_over_on_a_new_volume_keeps_its_settings(poste: Poste) -> None:  # noqa: F811
    crypt = poste.tmp / "Old.enc"
    crypt.mkdir()
    (crypt / "gocryptfs.conf").write_text("{}")
    assert play(poste, "create", "--crypt-dir", str(crypt), "--mount-dir", str(poste.tmp / "Old"))[0] == 0
    kept = document(poste)
    for key in FREE:
        kept.pop(key)
    kept["allowed_origins"] = ["https://example.invalid"]
    profile_path(poste).write_text(json.dumps(kept))
    assert play(poste, "close")[0] == 0
    crypt.rename(poste.tmp / "gone")
    code, out, err = play(poste, "create", "--crypt-dir", str(poste.tmp / "Main.enc"), "--mount-dir", str(poste.tmp / "Main"))
    assert code == 0, err
    written = document(poste)
    assert not set(FREE) & set(written)
    assert "Ce profil est libre" not in out and "Aucun site n'est autorisé" not in out


@pytest.mark.parametrize("mode", ["manual", "read_only", "dont_ask"])
def test_tightening_the_general_mode_brings_the_acknowledgement_back(poste: Poste, mode: str) -> None:  # noqa: F811
    mounted_profile(poste)
    code, _out, err = play(poste, "permissions", "--mode", mode)
    assert code == 0, err
    assert load(poste).permissions.mode == mode and load(poste).permissions.require_ack is True


def test_a_site_opened_on_a_tightened_profile_waits_for_the_acknowledgement(poste: Poste) -> None:  # noqa: F811
    mounted_profile(poste)
    assert play(poste, "permissions", "--mode", "manual")[0] == 0
    code, out, err = play(poste, "permissions", "--site", "https://example.invalid", "--mode", "accept_submits")
    assert code == 0, err
    assert i18n.text("ack_pending", "fr", SETUP_COMMAND=setup.SETUP_COMMAND) in out


def test_a_free_profile_says_that_no_acknowledgement_is_asked(poste: Poste) -> None:  # noqa: F811
    mounted_profile(poste)
    code, out, err = play(poste, "permissions", "--show")
    assert code == 0, err
    assert i18n.text("ack_not_required", "fr") in out


def test_the_choice_of_a_tight_mode_in_the_menu_brings_the_acknowledgement_back(poste: Poste) -> None:  # noqa: F811
    mounted_profile(poste)
    rewrite_profile(poste, permissions={"mode": "bypass", "require_ack": False})
    code, _out, err = play(poste, "permissions", prompt=Script("2", ""))
    assert code == 0, err
    assert load(poste).permissions.mode == "manual" and load(poste).permissions.require_ack is True


# --- the example profiles ------------------------------------------------------------------------------


def example(tmp_path: Path, name: str) -> Any:
    directory = tmp_path / "config" / "mcp-server-diwall-browser"
    directory.mkdir(parents=True, mode=0o700)
    path = directory / "profile.json"
    path.write_text((EXAMPLES / name).read_text())
    path.chmod(0o600)
    return load_profile({"HOME": str(tmp_path / "home"), "XDG_CONFIG_HOME": str(tmp_path / "config")})


def test_the_free_example_is_what_the_assistant_writes(tmp_path: Path) -> None:
    written = json.loads((EXAMPLES / "profile-free.json").read_text())
    assert {key: written[key] for key in FREE} == FREE == setup.NEW_PROFILE_SETTINGS
    profile = example(tmp_path, "profile-free.json")
    assert profile.open_local and not profile.check_destinations and not profile.permissions.require_ack


def test_the_example_of_0_0_2_writes_out_the_defaults_that_an_absent_key_keeps(tmp_path: Path) -> None:
    profile = example(tmp_path / "written", "profile-like-0.0.2.json")
    bare = json.loads((EXAMPLES / "profile-like-0.0.2.json").read_text())
    for key in ("open_local", "check_destinations", "permissions", "limits", "origin_policy"):
        bare.pop(key)
    directory = tmp_path / "bare" / "config" / "mcp-server-diwall-browser"
    directory.mkdir(parents=True, mode=0o700)
    (directory / "profile.json").write_text(json.dumps(bare))
    (directory / "profile.json").chmod(0o600)
    other = load_profile({"XDG_CONFIG_HOME": str(tmp_path / "bare" / "config")})
    for name in ("origin_policy", "open_local", "check_destinations", "permissions", "limits"):
        assert getattr(profile, name) == getattr(other, name), name


def test_the_example_of_0_0_1_asks_where_0_0_1_asked(tmp_path: Path) -> None:
    profile = example(tmp_path, "profile-like-0.0.1.json")
    limits = profile.limits
    assert (limits.min_action_delay_ms, limits.max_actions_per_session, limits.max_pages_per_session, limits.max_unprompted_per_hour) == (250, 200, 50, 0)
    assert profile.origin_policy == "strict" and profile.check_destinations is False and profile.permissions.wait_s == 90
    origin = profile.allowed_origins[0]
    decided = {
        category: permissions.decide(profile.permissions, (), origin, category, acknowledged=True).decision
        for category in permissions.CATEGORIES
    }
    assert decided == {"edit": "allow", "submit": "allow", "dialog": "ask", "upload": "ask", "payment": "ask", "deletion": "ask", "secret_change": "ask"}


def test_the_readme_of_the_examples_names_each_of_them_and_the_keys_of_the_free_one() -> None:
    text = (EXAMPLES / "README.md").read_text()
    for name in ("profile-free.json", "profile-like-0.0.1.json", "profile-like-0.0.2.json"):
        assert name in text
    for key in ("origin_policy", "open_local", "check_destinations", "require_ack", "max_unprompted_per_hour"):
        assert key in text
