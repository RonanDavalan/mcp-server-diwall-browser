"""Un seul navigateur : la commande que le serveur propose vise son profil, et ``browser`` ne lance pas deux fois le même."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from test_setup import Poste, mounted_profile, play

from mcp_server_diwall_browser import operator_profile, output

SETUP = "mcp-server-diwall-browser-setup"


@pytest.fixture(autouse=True)
def _no_designation() -> Iterator[None]:
    yield
    output.designate_profile("")


@pytest.fixture
def poste(tmp_path: Path) -> Poste:
    return Poste(tmp_path)


def _envelope(server: dict[str, object]) -> dict[str, object]:
    return output.finalize({"ok": True, "server": server, "page_content": None})["server"]


def test_a_designated_profile_goes_in_front_of_every_proposed_command() -> None:
    output.designate_profile(operator_profile.profile_prefix({"HOME": "/srv/x", operator_profile.ENV_VAR: "/srv/x/my profiles/pro.json"}))
    shown = _envelope({"browser": {"launch_command": f"{SETUP} browser"}, "error": {"message": f"run {SETUP} open, then retry"}})
    prefix = f"{operator_profile.ENV_VAR}='/srv/x/my profiles/pro.json' "
    assert shown["browser"] == {"launch_command": f"{prefix}{SETUP} browser"}
    assert shown["error"] == {"message": f"run {prefix}{SETUP} open, then retry"}


@pytest.mark.parametrize("designated", ["", "/srv/x/.config/mcp-server-diwall-browser/profile.json"])
def test_the_standard_profile_needs_no_prefix(designated: str) -> None:
    output.designate_profile(operator_profile.profile_prefix({"HOME": "/srv/x", operator_profile.ENV_VAR: designated}))
    assert _envelope({"next_command": f"{SETUP} browser"}) == {"next_command": f"{SETUP} browser"}


def test_the_content_of_a_page_is_never_rewritten() -> None:
    output.designate_profile("X=1 ")
    result = output.finalize({"ok": True, "server": {}, "page_content": {"text": f"{SETUP} browser"}})
    assert result["page_content"] == {"text": f"{SETUP} browser"}


def test_a_browser_still_starting_is_not_started_a_second_time(poste: Poste) -> None:
    mounted_profile(poste)
    poste.port_opens = False
    assert play(poste, "browser")[0] == 0 and len(poste.spawned) == 1
    code, out, err = play(poste, "browser")
    assert code == 0, err
    assert len(poste.spawned) == 1
    assert "9222" in out


@pytest.mark.parametrize("json_form", [False, True])
def test_check_proposes_its_commands_with_the_designated_profile(poste: Poste, json_form: bool) -> None:
    mounted_profile(poste)
    designated = str(poste.tmp / "my profiles" / "pro.json")
    Path(designated).parent.mkdir(mode=0o700)
    Path(designated).write_text((poste.tmp / "config" / "mcp-server-diwall-browser" / "profile.json").read_text())
    Path(designated).chmod(0o600)
    environ = {**poste.environment().environ, operator_profile.ENV_VAR: designated}
    code, out, err = play(poste, "check", *(["--json"] if json_form else []), environ=environ)
    assert code == 0, err
    prefixed = f"{operator_profile.ENV_VAR}='{designated}' {SETUP} browser"
    assert prefixed in (json.loads(out)["next_step"]["command"] if json_form else out)


def test_a_refusal_of_the_assistant_names_the_designated_profile(poste: Poste) -> None:
    designated = str(poste.tmp / "autre.json")
    environ = {**poste.environment().environ, operator_profile.ENV_VAR: designated}
    code, _out, err = play(poste, "browser", environ=environ)
    assert code == 1
    assert f"{operator_profile.ENV_VAR}={designated} {SETUP} " in err
