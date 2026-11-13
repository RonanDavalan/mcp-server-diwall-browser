"""`mcp-server-diwall-browser-setup permissions` : dire le réglage, le poser sans écrire de JSON, resserrer sans question."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest
from test_setup import Poste, load, mounted_profile, play, poste, profile_path, tree  # noqa: F401 - poste is a fixture

from mcp_server_diwall_browser import operator_profile, permissions
from mcp_server_diwall_browser.mount import PROJECT_DIR_NAME, Volume

SITE = "https://chat.example.invalid"
OTHER = "https://autre.example.invalid"


class Script:
    """Les réponses de l'opérateur au clavier, dans l'ordre ; le terminal fermé quand elles sont épuisées."""

    def __init__(self, *answers: str) -> None:
        self.answers = list(answers)
        self.asked: list[str] = []

    def __call__(self, text: str) -> str:
        self.asked.append(text)
        if not self.answers:
            raise EOFError
        return self.answers.pop(0)


def ack_path(mount_dir: Path) -> Path:
    return mount_dir / PROJECT_DIR_NAME / "run" / "permissions-ack.json"


def rewrite_profile(poste: Poste, **changes: Any) -> None:
    path = profile_path(poste)
    document = json.loads(path.read_text())
    document.update(changes)
    path.write_text(json.dumps(document, indent=2) + "\n")
    path.chmod(0o600)


def acknowledged(poste: Poste, mount_dir: Path) -> bool:
    profile = load(poste)
    volume = Volume(poste.environment().mount_checker, mount_dir, poste.tmp / "Main.enc")
    return permissions.is_acknowledged(volume, profile.permissions, profile.confirm_each_change) and ack_path(mount_dir).exists()


# --- --show --------------------------------------------------------------------------------------


def test_show_says_the_setting_in_plain_words_and_writes_nothing(poste: Poste) -> None:
    mounted_profile(poste)
    poste.terminal = False
    before = tree(poste.tmp)
    code, out, err = play(poste, "permissions", "--show")
    assert code == 0 and err == ""
    assert "Partout : une fenêtre pour chaque envoi déclaré" in out
    assert "Chaque geste" in out
    assert tree(poste.tmp) == before


def test_show_names_what_passes_without_a_window_and_whether_the_setting_is_acknowledged(poste: Poste) -> None:
    mount_dir = mounted_profile(poste)
    rewrite_profile(poste, permissions={"mode": "manual", "rules": [{"origins": [SITE], "mode": "accept_submits"}]})
    poste.terminal = False
    code, out, _err = play(poste, "permissions", "--show")
    assert code == 0
    assert f"Sur {SITE} : les envois à un tiers" in out and "partent sans fenêtre" in out
    assert "pas encore accusé" in out and not ack_path(mount_dir).exists()


def test_show_works_with_the_volume_closed_and_says_it_cannot_read_the_acknowledgement(poste: Poste) -> None:
    mounted_profile(poste)
    rewrite_profile(poste, permissions={"mode": "bypass"})
    assert play(poste, "close")[0] == 0
    poste.terminal = False
    code, out, _err = play(poste, "permissions", "--show")
    assert code == 0 and "rien n'est demandé" in out and "volume est fermé" in out


def test_show_without_a_profile_refuses_with_the_way_to_make_one(poste: Poste) -> None:
    code, _out, err = play(poste, "permissions", "--show")
    assert code == 1 and "profile_absent" in err


# --- la forme interactive ------------------------------------------------------------------------


def test_the_interactive_form_refuses_without_a_terminal_and_writes_nothing(poste: Poste) -> None:
    mounted_profile(poste)
    poste.terminal = False
    before = profile_path(poste).read_text()
    code, _out, err = play(poste, "permissions", prompt=Script("2"))
    assert code == 1 and "no_terminal" in err
    assert profile_path(poste).read_text() == before


def test_the_session_of_the_assistant_writes_the_profile_the_server_reads_and_the_acknowledgement(poste: Poste) -> None:
    mount_dir = mounted_profile(poste)
    script = Script("2", SITE, "4", "", "oui")
    code, out, err = play(poste, "permissions", prompt=script)
    assert code == 0, err
    profile = load(poste)
    assert profile.permissions.mode == "manual"
    assert [(rule.origins, rule.mode) for rule in profile.permissions.rules] == [((SITE,), "session")]
    assert acknowledged(poste, mount_dir)
    record = json.loads(ack_path(mount_dir).read_text())
    assert record["channel"] == "setup" and record["digest"] == permissions.digest(profile.permissions, profile.confirm_each_change)
    # Ce qui passera sans fenêtre est redit avant la question, en français courant.
    before_question, after_question = out.split("oui", 1)[0], out
    assert f"Sur {SITE} : " in before_question and "demandent une fenêtre la première fois" in before_question
    assert "accusé" in after_question
    # Le profil est écrit par remplacement : aucun fichier provisoire ne reste à côté.
    assert [name for name in os.listdir(profile_path(poste).parent) if name != "profile.json"] == []
    assert (profile_path(poste).stat().st_mode & 0o777) == 0o600


def test_the_session_keeps_the_rest_of_the_profile_and_the_rules_it_does_not_write(poste: Poste) -> None:
    mounted_profile(poste)
    complex_rule = {"origins": [OTHER, "https://*.example.invalid"], "deny": ["deletion"], "ask": ["upload"]}
    rewrite_profile(poste, permissions={"mode": "manual", "wait_s": 45, "rules": [complex_rule]}, limits={"max_unprompted_per_hour": 9})
    before = json.loads(profile_path(poste).read_text())
    code, _out, err = play(poste, "permissions", prompt=Script("1", "", ))
    assert code == 0, err
    after = json.loads(profile_path(poste).read_text())
    assert after["permissions"]["mode"] == "read_only" and after["permissions"]["wait_s"] == 45
    assert after["permissions"]["rules"] == [complex_rule]
    assert {key: value for key, value in after.items() if key != "permissions"} == {key: value for key, value in before.items() if key != "permissions"}


def test_a_site_set_to_like_the_rest_loses_its_own_rule(poste: Poste) -> None:
    mounted_profile(poste)
    rewrite_profile(poste, permissions={"mode": "manual", "rules": [{"origins": [SITE], "mode": "read_only"}]})
    code, _out, err = play(poste, "permissions", prompt=Script("", SITE, "0", ""))
    assert code == 0, err
    assert load(poste).permissions.rules == ()


def test_an_opening_setting_is_not_acknowledged_without_the_word_oui(poste: Poste) -> None:
    mount_dir = mounted_profile(poste)
    code, out, err = play(poste, "permissions", prompt=Script("6", "", "non"))
    assert code == 0, err
    assert load(poste).permissions.mode == "bypass"
    assert not ack_path(mount_dir).exists()
    assert "rien n'est demandé, paiements, suppressions et changements de secret compris" in out
    assert "pas accusé" in out and "manual" in out


def test_an_opening_setting_waits_for_the_word_oui_and_no_other(poste: Poste) -> None:
    mount_dir = mounted_profile(poste)
    assert play(poste, "permissions", prompt=Script("3", "", "o"))[0] == 0
    assert load(poste).permissions.mode == "accept_submits"
    # Relancé sans rien changer, l'assistant redemande l'accusé d'un réglage qui ouvre et qui n'est pas accusé.
    for answer in ("yes", "y", "", "ok"):
        play(poste, "permissions", prompt=Script("", "", answer))
        assert not ack_path(mount_dir).exists(), answer
    code, out, _err = play(poste, "permissions", prompt=Script("", "", " OUI "))
    assert code == 0 and acknowledged(poste, mount_dir)
    # Une fois accusé et sans changement, plus aucune question.
    script = Script("", "")
    assert play(poste, "permissions", prompt=script)[0] == 0 and len(script.asked) == 2


def test_the_assistant_writes_nothing_when_the_choices_change_nothing(poste: Poste) -> None:
    mounted_profile(poste)
    before = profile_path(poste).read_bytes()
    code, out, _err = play(poste, "permissions", prompt=Script("", ""))
    assert code == 0 and "rien à changer" in out.lower()
    assert profile_path(poste).read_bytes() == before


def test_an_opening_setting_is_not_written_while_the_volume_is_closed(poste: Poste) -> None:
    mounted_profile(poste)
    assert play(poste, "close")[0] == 0
    before = profile_path(poste).read_bytes()
    code, _out, err = play(poste, "permissions", prompt=Script("6", "", "oui"))
    assert code == 1 and "volume_not_mounted" in err
    assert profile_path(poste).read_bytes() == before


def test_a_wrong_number_is_asked_again_and_a_closed_terminal_stops_without_writing(poste: Poste) -> None:
    mounted_profile(poste)
    before = profile_path(poste).read_bytes()
    script = Script("9", "x")
    code, _out, err = play(poste, "permissions", prompt=script)
    assert code == 1 and "input_closed" in err
    assert len(script.asked) >= 3
    assert profile_path(poste).read_bytes() == before


def test_a_site_that_is_not_an_origin_is_asked_again(poste: Poste) -> None:
    mounted_profile(poste)
    code, out, err = play(poste, "permissions", prompt=Script("", "chat.example.invalid", "https://*", SITE, "1", ""))
    assert code == 0, err
    assert "pas une origine" in out
    assert [(rule.origins, rule.mode) for rule in load(poste).permissions.rules] == [((SITE,), "read_only")]


# --- resserrer sans question ----------------------------------------------------------------------


@pytest.mark.parametrize("mode", ["manual", "read_only", "dont_ask"])
def test_a_tightening_mode_is_written_without_a_question_and_without_a_terminal(poste: Poste, mode: str) -> None:
    mounted_profile(poste)
    poste.terminal = False
    script = Script()
    code, out, err = play(poste, "permissions", "--mode", mode, prompt=script)
    assert code == 0, err
    assert load(poste).permissions.mode == mode and script.asked == []
    assert "Partout : " in out


@pytest.mark.parametrize("mode", ["accept_submits", "session", "bypass", "automatic", ""])
def test_no_non_interactive_form_opens_a_mode(poste: Poste, mode: str) -> None:
    mounted_profile(poste)
    before = profile_path(poste).read_bytes()
    code, _out, err = play(poste, "permissions", "--mode", mode)
    assert code == 2 and "usage" in err
    assert profile_path(poste).read_bytes() == before


def test_a_tightening_mode_says_what_the_rules_still_let_pass(poste: Poste) -> None:
    mounted_profile(poste)
    rewrite_profile(poste, permissions={"mode": "bypass", "rules": [{"origins": [SITE], "allow": ["submit"]}]})
    code, out, err = play(poste, "permissions", "--mode", "manual")
    assert code == 0, err
    assert f"Sur {SITE} : " in out and "partent sans fenêtre" in out
    assert load(poste).permissions.rules != ()


def test_show_and_mode_together_are_a_usage_error(poste: Poste) -> None:
    mounted_profile(poste)
    code, _out, err = play(poste, "permissions", "--show", "--mode", "manual")
    assert code == 2 and "usage" in err


def test_the_usage_line_names_the_subcommand() -> None:
    from mcp_server_diwall_browser import setup

    assert "permissions" in setup.USAGE and "--show" in setup.USAGE and "--mode" in setup.USAGE


def test_the_written_profile_is_read_back_by_the_server_as_written(poste: Poste) -> None:
    mounted_profile(poste)
    play(poste, "permissions", prompt=Script("1", SITE, "2", "", ))
    reread = operator_profile.load_profile({operator_profile.ENV_VAR: str(profile_path(poste))})
    assert reread.permissions.mode == "read_only"
    assert [(rule.origins, rule.mode) for rule in reread.permissions.rules] == [((SITE,), "manual")]


# --- la limite d'un paiement que rien ne signale, dite avant la question --------------------------------------


LIMIT_WORDS = "ni la déclaration du modèle"


@pytest.mark.parametrize("answers", [("3", "", "oui"), ("4", "", "oui"), ("6", "", "oui")])
def test_an_opening_setting_hears_the_limit_before_the_word_oui_is_asked(poste: Poste, answers: tuple[str, ...]) -> None:
    mounted_profile(poste)
    script = Script(*answers)
    code, out, err = play(poste, "permissions", prompt=script)
    assert code == 0, err
    assert LIMIT_WORDS in out and "deny" in out
    # La limite est dite avant la question : l'assistant la pose en dernier, et la limite est déjà sortie.
    assert "oui" in script.asked[-1]


@pytest.mark.parametrize("mode", ["manual", "read_only", "dont_ask"])
def test_a_tightening_mode_says_nothing_of_the_limit_because_it_opens_nothing(poste: Poste, mode: str) -> None:
    mounted_profile(poste)
    poste.terminal = False
    code, out, _err = play(poste, "permissions", "--mode", mode)
    assert code == 0 and LIMIT_WORDS not in out


def test_show_repeats_the_limit_for_a_setting_that_opens(poste: Poste) -> None:
    mounted_profile(poste)
    rewrite_profile(poste, permissions={"mode": "accept_submits"})
    poste.terminal = False
    code, out, _err = play(poste, "permissions", "--show")
    assert code == 0 and LIMIT_WORDS in out
