"""``setup permissions --example account-that-matters``: the named sites only, a window before each send, no ceiling lifted.

Why this module exists:
    The command writes a security configuration over the one in place. What it writes, what it says, the copy it keeps and
    what it leaves of a new installation are held here; the example file of the packages says the same thing.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from test_free_setup import EXAMPLES, FREE, document, example
from test_setup import Poste, load, mounted_profile, play, poste, profile_path  # noqa: F401 - fixture and helpers
from test_setup_permissions import Script, rewrite_profile

from mcp_server_diwall_browser import i18n, permissions, setup
from mcp_server_diwall_browser.operator_profile import Limits
from mcp_server_diwall_browser.origin import parse_origin

NAME = "account-that-matters"
SITE = "https://example.invalid"
ASKED = ("submit", "dialog", "upload", "payment", "deletion", "secret_change")


def run_example(poste: Poste, *answers: str) -> tuple[int, str, str, Script]:  # noqa: F811
    script = Script(*answers)
    code, out, err = play(poste, "permissions", "--example", NAME, prompt=script)
    return code, out, err, script


def backups(poste: Poste) -> list[Path]:  # noqa: F811
    return sorted(profile_path(poste).parent.glob("profile.json.bak-*"))


def test_a_new_installation_is_what_it_was_in_0_0_3(poste: Poste) -> None:  # noqa: F811
    mount_dir = mounted_profile(poste)
    assert document(poste) == {
        "schema_version": 1,
        "secrets_dir": str(mount_dir),
        "secrets_crypt_dir": str(poste.tmp / "Main.enc"),
        "allowed_origins": [],
        "confirm_each_change": [],
        "local_model_origins": [],
        **FREE,
        "browser": {"family": "chrome", "profile_dir": str(mount_dir / "mcp-server-diwall-browser" / "browser-profile" / "chrome"), "debug_port": 9222},
    }


def test_the_command_closes_a_new_profile_around_the_named_sites(poste: Poste) -> None:  # noqa: F811
    mounted_profile(poste)
    before = profile_path(poste).read_bytes()
    code, out, err, script = run_example(poste, "https://example.invalid/login", "https://other.example.invalid", "", i18n.text("word_yes", "fr"))
    assert code == 0, err
    profile = load(poste)
    assert [entry.canonical for entry in profile.allowed_origins] == [SITE, "https://other.example.invalid"]
    assert profile.origin_policy == "strict" and not profile.open_local and profile.check_destinations
    assert profile.limits == Limits()
    assert "limits" not in document(poste)
    assert profile.permissions.require_ack and not permissions.opens_up(profile.permissions, ())
    origin = parse_origin(SITE)
    for category in ASKED:
        choice = permissions.decide(profile.permissions, (), origin, category)
        assert (choice.decision, choice.held) == ("ask", True), category
    assert permissions.decide(profile.permissions, (), origin, "edit").decision == "allow"
    [copy] = backups(poste)
    assert copy.read_bytes() == before and copy.stat().st_mode & 0o777 == 0o600
    for key in ("example_change_sites", "example_change_limits"):
        assert i18n.text(key, "fr", sites=f"{SITE} et https://other.example.invalid", **setup._default_limit_fields()).strip() in out
    for key in ("example_change_windows", "example_change_other_sites", "example_change_local"):
        assert i18n.text(key, "fr").strip() in out


def test_a_tighter_profile_is_left_as_it_is_and_no_second_copy_is_made(poste: Poste) -> None:  # noqa: F811
    mounted_profile(poste)
    assert run_example(poste, SITE, "", i18n.text("word_yes", "fr"))[0] == 0
    written = profile_path(poste).read_bytes()
    code, out, err, _script = run_example(poste, SITE, "")
    assert code == 0, err
    assert i18n.text("notice_example_already", "fr").strip() in out
    assert profile_path(poste).read_bytes() == written and len(backups(poste)) == 1


def test_what_the_operator_wrote_and_the_command_replaces_is_said(poste: Poste) -> None:  # noqa: F811
    mounted_profile(poste)
    rewrite_profile(
        poste,
        allowed_origins=["https://old.example.invalid"],
        local_model_origins=["https://local.example.invalid"],
        permissions={"mode": "bypass", "require_ack": False, "wait_s": 90, "rules": [{"origins": [SITE], "always": True}]},
    )
    code, out, err, _script = run_example(poste, SITE, "", i18n.text("word_yes", "fr"))
    assert code == 0, err
    assert "https://old.example.invalid" in out and "https://local.example.invalid" in out
    profile = load(poste)
    assert profile.local_model_origins == () and profile.permissions.wait_s == 90
    assert not any(rule.always for rule in profile.permissions.rules)


@pytest.mark.parametrize("answers", [(SITE, "", "non"), (SITE, "", "")])
def test_without_the_word_nothing_is_written(poste: Poste, answers: tuple[str, ...]) -> None:  # noqa: F811
    mounted_profile(poste)
    before = profile_path(poste).read_bytes()
    code, out, err, _script = run_example(poste, *answers)
    assert code == 0, err
    assert profile_path(poste).read_bytes() == before and backups(poste) == []
    assert i18n.text("notice_example_not_written", "fr").strip() in out


def test_no_site_and_a_wildcard_write_nothing(poste: Poste) -> None:  # noqa: F811
    mounted_profile(poste)
    before = profile_path(poste).read_bytes()
    code, out, err, _script = run_example(poste, "https://*.example.invalid", "")
    assert code == 1 and "example_no_site" in err
    assert i18n.text("notice_not_an_origin", "fr", text="https://*.example.invalid").strip() in out
    assert profile_path(poste).read_bytes() == before


def test_without_a_terminal_nothing_is_written(poste: Poste) -> None:  # noqa: F811
    mounted_profile(poste)
    before = profile_path(poste).read_bytes()
    poste.terminal = False
    code, _out, err, _script = run_example(poste, SITE, "")
    assert code == 1 and "no_terminal" in err
    assert profile_path(poste).read_bytes() == before


@pytest.mark.parametrize(
    "argv",
    [
        ("--example", "nothing"),
        ("--example", NAME, "--show"),
        ("--example", NAME, "--mode", "manual"),
        ("--example", NAME, "--site", SITE),
    ],
)
def test_the_option_goes_alone_and_takes_a_known_name(poste: Poste, argv: tuple[str, ...]) -> None:  # noqa: F811
    mounted_profile(poste)
    assert play(poste, "permissions", *argv)[0] == 2


def test_the_example_file_is_what_the_command_writes(tmp_path: Path) -> None:
    written = json.loads((EXAMPLES / f"profile-{NAME}.json").read_text())
    wanted = setup.ACCOUNT_THAT_MATTERS
    assert {key: written[key] for key in wanted} == wanted
    assert written["allowed_origins"] == [SITE] and "limits" not in written
    profile = example(tmp_path, f"profile-{NAME}.json")
    assert profile.limits == Limits() and profile.origin_policy == "strict" and profile.check_destinations


def test_the_readme_of_the_examples_names_it_and_the_command() -> None:
    text = (EXAMPLES / "README.md").read_text()
    assert f"profile-{NAME}.json" in text and f"permissions --example {NAME}" in text
