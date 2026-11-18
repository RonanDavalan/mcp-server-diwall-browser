"""Un profil dont une clé est inconnue de cette version : le message nomme la clé, dit qu'elle peut venir d'une version plus récente,
donne la version du serveur et la commande qui dit le schéma complet ; ``status``, ``open_tab`` et ``setup check`` le rendent.
Sans navigateur."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest
from test_operator_profile import load_error
from test_server import URL, code_of, connected, rig  # noqa: F401 - rig is a fixture
from test_setup import Poste, play, poste, profile_path, report_of  # noqa: F401 - poste is a fixture

from mcp_server_diwall_browser import __version__, operator_profile
from mcp_server_diwall_browser.mount import SETUP_COMMAND

CHECK = f"{SETUP_COMMAND} check"
COMPLETE = {"schema_version": 1, "secrets_dir": "/srv/vaults/Main", "allowed_origins": [], "browser": {"family": "chrome", "profile_dir": "/srv/p"}}


def says_it_all(message: str, key: str) -> None:
    assert key in message
    assert "version plus récente" in message
    assert __version__ in message
    assert CHECK in message


@pytest.mark.parametrize(
    ("overrides", "key"),
    [
        ({"clef_future": 1}, "clef_future"),
        ({"permissions": {"mode": "manual", "clef_future": True}}, "permissions.clef_future"),
        ({"limits": {"clef_future": 3}}, "limits.clef_future"),
        ({"browser": {"family": "chrome", "profile_dir": "/srv/p", "clef_future": 1}}, "browser.clef_future"),
        ({"declarations": {"clef_future": True}}, "declarations.clef_future"),
        ({"permissions": {"rules": [{"origins": ["https://example.invalid"], "clef_future": 1}]}}, "permissions.rules[0].clef_future"),
    ],
)
def test_an_unknown_key_is_named_with_the_version_the_command_and_the_chance_it_comes_from_a_newer_server(
    tmp_path: Path, overrides: dict[str, Any], key: str
) -> None:
    error = load_error(tmp_path, **overrides)
    assert error.code == "profile_invalid" and error.extra_server["reason"] == "unknown_key"
    says_it_all(error.message, key)


def test_the_message_lists_the_keys_this_version_reads_at_that_place(tmp_path: Path) -> None:
    error = load_error(tmp_path, permissions={"clef_future": 1})
    for known in ("mode", "rules", "wait_s", "notify_command"):
        assert known in error.message
    assert "allowed_origins" not in error.message
    top = load_error(tmp_path, clef_future=1)
    for known in ("schema_version", "secrets_dir", "allowed_origins", "permissions", "origin_policy"):
        assert known in top.message


def test_a_value_that_is_wrong_keeps_its_own_message_and_is_not_taken_for_a_newer_key(tmp_path: Path) -> None:
    error = load_error(tmp_path, limits={"min_action_delay_ms": -1})
    assert error.extra_server["reason"] == "schema"
    assert "version plus récente" not in error.message


def test_the_message_shows_no_value_of_the_profile(tmp_path: Path) -> None:
    error = load_error(tmp_path, clef_future="valeur-secrete-a-ne-pas-montrer")
    assert "valeur-secrete" not in error.message


def test_the_schema_is_read_from_the_models_it_describes() -> None:
    schema = operator_profile.profile_schema()
    assert {"schema_version", "secrets_dir", "allowed_origins", "browser", "permissions"} <= set(schema["profile"])
    assert {"family", "profile_dir", "debug_port"} == set(schema["browser"])
    assert {"origins", "mode", "allow", "ask", "ask_once", "deny"} == set(schema["permissions.rules[]"])
    assert {"mode", "rules", "wait_s"} <= set(schema["permissions"])
    assert set(schema["origins"]) == {"allowed_origins", "confirm_each_change", "local_model_origins", "permissions.rules[].origins"}
    assert "*" in schema["origins"]["allowed_origins"] and "*" not in schema["origins"]["local_model_origins"]


# --- ce que lisent status, open_tab et setup check ------------------------------------------------------------------------------


async def test_status_and_open_tab_say_the_same_thing(rig) -> None:  # noqa: ANN001, F811
    async with connected(rig) as client:
        rig.write_profile(permissions={"mode": "manual", "clef_future": True})
        status = await client.call("status")
        opened = await client.call("open_tab", url=URL, intent="look")
    message = status["server"]["profile_error"]["message"]
    says_it_all(message, "permissions.clef_future")
    assert code_of(opened) == "profile_invalid"
    says_it_all(opened["server"]["error"]["message"], "permissions.clef_future")
    assert status["server"]["next_command"] == CHECK


def test_setup_check_says_it_and_gives_the_whole_schema(poste: Poste) -> None:  # noqa: F811
    profile_path(poste).parent.mkdir(parents=True, mode=0o700)
    profile_path(poste).write_text(json.dumps({**COMPLETE, "clef_future": 1}))
    os.chmod(profile_path(poste), 0o600)
    report = report_of(poste)
    assert report["profile"]["state"] == "invalid"
    says_it_all(report["profile"]["reason"], "clef_future")
    schema = report["profile"]["schema"]
    assert "allowed_origins" in schema["profile"] and "origins" in schema["permissions.rules[]"]
    assert "https://*.hôte" in schema["origins"]["allowed_origins"] or "*" in schema["origins"]["allowed_origins"]


def test_setup_check_text_prints_the_schema_when_the_key_is_unknown(poste: Poste) -> None:  # noqa: F811
    profile_path(poste).parent.mkdir(parents=True, mode=0o700)
    profile_path(poste).write_text(json.dumps({**COMPLETE, "clef_future": 1}))
    os.chmod(profile_path(poste), 0o600)
    code, text, _err = play(poste, "check")
    assert code == 0
    assert "clef_future" in text and "allowed_origins" in text and "permissions.rules[]" in text


def test_setup_check_of_a_valid_profile_carries_no_schema(poste: Poste) -> None:  # noqa: F811
    report = report_of(poste)
    assert "schema" not in report["profile"]
