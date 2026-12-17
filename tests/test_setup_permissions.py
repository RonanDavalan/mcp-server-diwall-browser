"""`mcp-server-diwall-browser-setup permissions` : dire le réglage, le poser sans écrire de JSON, resserrer sans question."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

import pytest
from test_setup import Poste, load, mounted_profile_in_place as mounted_profile, play, poste, profile_path, tree  # noqa: F401 - poste is a fixture

from mcp_server_diwall_browser import operator_profile, permissions, setup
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
    assert "Partout : une question avant chaque envoi" in out
    assert "Me demander avant d'agir" in out
    assert tree(poste.tmp) == before


def test_show_names_what_passes_without_a_window_and_whether_the_setting_is_acknowledged(poste: Poste) -> None:
    mount_dir = mounted_profile(poste)
    rewrite_profile(poste, permissions={"mode": "manual", "rules": [{"origins": [SITE], "mode": "accept_submits"}]})
    poste.terminal = False
    code, out, _err = play(poste, "permissions", "--show")
    assert code == 0
    assert f"Sur {SITE} : les envois" in out and "sans vous demander" in out
    assert "pas encore confirmé" in out and not ack_path(mount_dir).exists()


def test_show_works_with_the_volume_closed_and_says_it_cannot_read_the_acknowledgement(poste: Poste) -> None:
    mounted_profile(poste)
    rewrite_profile(poste, permissions={"mode": "bypass"})
    assert play(poste, "close")[0] == 0
    poste.terminal = False
    code, out, _err = play(poste, "permissions", "--show")
    assert code == 0 and "il ne vous demande rien" in out and "dossier protégé est fermé" in out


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
    script = Script("2", SITE, "1", "", "oui")
    code, out, err = play(poste, "permissions", prompt=script)
    assert code == 0, err
    profile = load(poste)
    assert profile.permissions.mode == "manual"
    assert [(rule.origins, rule.mode) for rule in profile.permissions.rules] == [((SITE,), "bypass")]
    assert acknowledged(poste, mount_dir)
    record = json.loads(ack_path(mount_dir).read_text())
    assert record["channel"] == "setup" and record["digest"] == permissions.digest(profile.permissions, profile.confirm_each_change)
    # Ce qui passera sans fenêtre est redit avant la question, en français courant.
    before_question, after_question = out.split("oui", 1)[0], out
    assert f"Sur {SITE} : " in before_question and "il ne vous demande rien" in before_question
    assert "confirmé" in after_question
    # Le profil est écrit par remplacement, après sauvegarde : aucun fichier provisoire ne reste à côté.
    assert [name for name in os.listdir(profile_path(poste).parent) if name != "profile.json" and not name.startswith("profile.json.bak-")] == []
    assert len(backups(poste)) == 1
    assert (profile_path(poste).stat().st_mode & 0o777) == 0o600


def test_the_session_keeps_the_rest_of_the_profile_and_the_rules_it_does_not_write(poste: Poste) -> None:
    mounted_profile(poste)
    complex_rule = {"origins": [OTHER, "https://*.example.invalid"], "deny": ["deletion"], "ask": ["upload"]}
    rewrite_profile(poste, permissions={"mode": "manual", "wait_s": 45, "rules": [complex_rule]}, limits={"max_unprompted_per_hour": 9})
    before = json.loads(profile_path(poste).read_text())
    code, _out, err = play(poste, "permissions", prompt=Script("3", "", ))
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
    code, out, err = play(poste, "permissions", prompt=Script("", SITE, "1", "", "non"))
    assert code == 0, err
    assert load(poste).permissions.rules[0].mode == "bypass"
    assert not ack_path(mount_dir).exists()
    assert "il ne vous demande rien, même pour payer, effacer ou changer un mot de passe." in out
    assert "pas confirmé" in out and "vous demander avant d'agir" in out


def test_an_opening_setting_waits_for_the_word_oui_and_no_other(poste: Poste) -> None:
    mount_dir = mounted_profile(poste)
    assert play(poste, "permissions", prompt=Script("", SITE, "1", "", "o"))[0] == 0
    assert load(poste).permissions.rules[0].mode == "bypass"
    # Relancé sans rien changer, l'assistant redemande l'accusé d'un réglage qui ouvre et qui n'est pas accusé.
    for answer in ("yes", "y", "", "ok"):
        play(poste, "permissions", prompt=Script("", "", answer))
        assert not ack_path(mount_dir).exists(), answer
    code, out, _err = play(poste, "permissions", prompt=Script("", "", " OUI "))
    assert code == 0 and acknowledged(poste, mount_dir)
    # Une fois accusé et sans changement, plus aucune question.
    script = Script("", "")
    assert play(poste, "permissions", prompt=script)[0] == 0 and len(script.asked) == 2


def test_the_menu_offers_three_choices_and_no_other_word_of_the_profile(poste: Poste) -> None:
    mounted_profile(poste)
    code, out, _err = play(poste, "permissions", prompt=Script("", ""))
    assert code == 0
    listed = [line.split(". ", 1)[1].split(" : ")[0] for line in out.splitlines() if re.match(r"  [0-9]\. ", line)]
    assert listed == ["Libre", "Me demander avant d'agir", "Lecture seule"]
    assert not re.search("manual|bypass|read_only|accept_submits|dont_ask|origin|confirm_each", out.split("\n", 1)[1])


def document(poste: Poste) -> dict[str, Any]:
    return json.loads(profile_path(poste).read_text())


def test_free_writes_the_keys_of_a_new_installation_after_a_backup_even_with_the_volume_closed(poste: Poste) -> None:
    mounted_profile(poste)
    rewrite_profile(
        poste,
        origin_policy="strict",
        open_local=False,
        check_destinations=True,
        limits={"max_unprompted_per_hour": 9, "download_window_ms": 2000},
        permissions={"mode": "manual", "wait_s": 45, "rules": [{"origins": [OTHER], "mode": "read_only"}]},
    )
    assert play(poste, "close")[0] == 0
    before = profile_path(poste).read_bytes()
    code, _out, err = play(poste, "permissions", prompt=Script("1", ""))
    assert code == 0, err
    after = document(poste)
    for key, value in setup.NEW_PROFILE_SETTINGS.items():
        if key == "limits":
            assert after[key] == {**value, "download_window_ms": 2000}
        elif key == "permissions":
            assert after[key] == {**value, "wait_s": 45, "rules": [{"origins": [OTHER], "mode": "read_only"}]}
        else:
            assert after[key] == value
    assert [path.read_bytes() for path in backups(poste)] == [before]


def test_free_chosen_again_completes_a_profile_that_is_only_free_by_its_mode(poste: Poste) -> None:
    mounted_profile(poste)
    rewrite_profile(poste, origin_policy="strict", permissions={"mode": "bypass", "require_ack": False})
    assert play(poste, "permissions", prompt=Script("1", ""))[0] == 0
    assert document(poste)["origin_policy"] == "open"
    written = profile_path(poste).read_bytes()
    code, out, _err = play(poste, "permissions", prompt=Script("1", ""))
    assert code == 0 and "rien à changer" in out.lower() and profile_path(poste).read_bytes() == written


@pytest.mark.parametrize(("choice", "mode"), [("2", "manual"), ("3", "read_only")])
def test_the_two_other_choices_write_the_permissions_alone(poste: Poste, choice: str, mode: str) -> None:
    mounted_profile(poste)
    rewrite_profile(poste, permissions={"mode": "bypass", "require_ack": False})
    before = document(poste)
    assert play(poste, "permissions", prompt=Script(choice, ""))[0] == 0
    after = document(poste)
    assert after["permissions"] == {"mode": mode}
    assert {k: v for k, v in after.items() if k != "permissions"} == {k: v for k, v in before.items() if k != "permissions"}


def test_like_the_other_sites_removes_the_rule_the_answer_always_wrote(poste: Poste) -> None:
    mounted_profile(poste)
    rewrite_profile(poste, permissions={"mode": "manual", "rules": [{"origins": [SITE], "always": True}]})
    code, _out, err = play(poste, "permissions", prompt=Script("", SITE, "0", ""))
    assert code == 0, err
    assert load(poste).permissions.rules == ()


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
    code, _out, err = play(poste, "permissions", prompt=Script("", SITE, "1", "", "oui"))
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
    code, out, err = play(poste, "permissions", prompt=Script("", "chat.example.invalid", "https://*", SITE, "3", ""))
    assert code == 0, err
    assert "pas l'adresse d'un site" in out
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
    assert f"Sur {SITE} : " in out and "sans vous demander" in out
    assert load(poste).permissions.rules != ()


def test_show_and_mode_together_are_a_usage_error(poste: Poste) -> None:
    mounted_profile(poste)
    code, _out, err = play(poste, "permissions", "--show", "--mode", "manual")
    assert code == 2 and "usage" in err


def test_the_usage_line_names_the_subcommand() -> None:
    from mcp_server_diwall_browser import setup

    assert "permissions" in setup._usage() and "--show" in setup._usage() and "--mode" in setup._usage()


def test_the_written_profile_is_read_back_by_the_server_as_written(poste: Poste) -> None:
    mounted_profile(poste)
    play(poste, "permissions", prompt=Script("3", SITE, "2", "", ))
    reread = operator_profile.load_profile({operator_profile.ENV_VAR: str(profile_path(poste))})
    assert reread.permissions.mode == "read_only"
    assert [(rule.origins, rule.mode) for rule in reread.permissions.rules] == [((SITE,), "manual")]


# --- la limite d'un paiement que rien ne signale, dite avant la question --------------------------------------


LIMIT_WORDS = "ne reconnaît pas toujours un paiement"


@pytest.mark.parametrize("opening", [None, "accept_submits", "session"])
def test_an_opening_setting_hears_the_limit_before_the_word_oui_is_asked(poste: Poste, opening: str | None) -> None:
    mounted_profile(poste)
    if opening:
        rewrite_profile(poste, permissions={"mode": opening})
    script = Script("", "", "oui") if opening else Script("", SITE, "1", "", "oui")
    code, out, err = play(poste, "permissions", prompt=script)
    assert code == 0, err
    assert LIMIT_WORDS in out and "Lecture seule" in out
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


# --- ouvrir un site sans terminal : la règle s'écrit, l'accusé reste à l'opérateur -------------------------


def backups(poste: Poste) -> list[Path]:
    return sorted(profile_path(poste).parent.glob(f"{profile_path(poste).name}.bak-*"))


def site_rule(poste: Poste, site: str) -> operator_profile.PermissionRule | None:
    return next((rule for rule in load(poste).permissions.rules if rule.origins == (site,)), None)


@pytest.mark.parametrize("mode", ["accept_submits", "session"])
def test_the_site_form_writes_the_rule_after_a_backup_and_never_the_acknowledgement(poste: Poste, mode: str) -> None:
    mount_dir = mounted_profile(poste)
    poste.terminal = False
    before = profile_path(poste).read_bytes()
    script = Script()
    code, out, err = play(poste, "permissions", "--site", SITE, "--mode", mode, prompt=script)
    assert code == 0, err
    rule = site_rule(poste, SITE)
    assert rule is not None and rule.mode == mode and load(poste).permissions.mode == "manual"
    assert script.asked == []
    saved = backups(poste)
    assert len(saved) == 1 and saved[0].read_bytes() == before and (saved[0].stat().st_mode & 0o777) == 0o600
    assert not ack_path(mount_dir).exists() and not acknowledged(poste, mount_dir)
    assert "pas encore confirmé" in out and "vous demande avant d'agir" in out
    assert ("un « j'aime » et un message publié partent de la même façon" in out) is (mode == "accept_submits")


def test_the_site_form_keeps_the_rest_of_the_profile_and_the_other_rules(poste: Poste) -> None:
    mounted_profile(poste)
    rewrite_profile(poste, permissions={"mode": "read_only", "rules": [{"origins": [OTHER], "mode": "dont_ask"}], "wait_s": 30})
    poste.terminal = False
    code, _out, err = play(poste, "permissions", "--site", SITE, "--mode", "accept_submits")
    assert code == 0, err
    setting = load(poste).permissions
    assert setting.mode == "read_only" and setting.wait_s == 30
    assert [(rule.origins, rule.mode) for rule in setting.rules] == [((OTHER,), "dont_ask"), ((SITE,), "accept_submits")]


def test_the_site_form_replaces_the_rule_of_the_same_site_and_changes_nothing_when_it_is_already_there(poste: Poste) -> None:
    mounted_profile(poste)
    poste.terminal = False
    assert play(poste, "permissions", "--site", SITE, "--mode", "accept_submits")[0] == 0
    assert play(poste, "permissions", "--site", SITE, "--mode", "accept_submits")[0] == 0
    assert len(backups(poste)) == 1
    assert play(poste, "permissions", "--site", SITE, "--mode", "session")[0] == 0
    rules = load(poste).permissions.rules
    assert [(rule.origins, rule.mode) for rule in rules] == [((SITE,), "session")]
    assert len(backups(poste)) == 2


@pytest.mark.parametrize(
    "site",
    ["*", "https://*.example.invalid", "https://chat.example.invalid/chemin", "chat.example.invalid", "http://", "https://a.example.invalid https://b.example.invalid", ""],
)
def test_the_site_form_refuses_what_is_not_one_exact_origin_and_writes_nothing(poste: Poste, site: str) -> None:
    mounted_profile(poste)
    poste.terminal = False
    before = profile_path(poste).read_bytes()
    code, _out, err = play(poste, "permissions", "--site", site, "--mode", "accept_submits")
    assert code == 1 and err.startswith("refus site_not_exact")
    assert profile_path(poste).read_bytes() == before and backups(poste) == []


def test_the_site_form_refuses_more_than_one_site_and_writes_nothing(poste: Poste) -> None:
    mounted_profile(poste)
    poste.terminal = False
    before = profile_path(poste).read_bytes()
    code, _out, err = play(poste, "permissions", "--site", SITE, "--site", OTHER, "--mode", "accept_submits")
    assert code == 1 and err.startswith("refus one_site_only")
    assert profile_path(poste).read_bytes() == before and backups(poste) == []


@pytest.mark.parametrize("mode", ["bypass", "automatic", ""])
def test_the_site_form_never_opens_bypass_nor_an_unknown_mode(poste: Poste, mode: str) -> None:
    mounted_profile(poste)
    before = profile_path(poste).read_bytes()
    code, _out, err = play(poste, "permissions", "--site", SITE, "--mode", mode)
    assert code == 2 and "usage" in err
    assert profile_path(poste).read_bytes() == before and backups(poste) == []


def test_a_site_without_a_mode_is_a_usage_error(poste: Poste) -> None:
    mounted_profile(poste)
    code, _out, err = play(poste, "permissions", "--site", SITE)
    assert code == 2 and "usage" in err and backups(poste) == []


def test_the_site_form_and_show_together_are_a_usage_error(poste: Poste) -> None:
    mounted_profile(poste)
    code, _out, err = play(poste, "permissions", "--site", SITE, "--show")
    assert code == 2 and "usage" in err


def test_the_site_form_refuses_a_setting_that_leaves_the_red_list_open_on_that_site(poste: Poste) -> None:
    mounted_profile(poste)
    rewrite_profile(poste, permissions={"mode": "manual", "rules": [{"origins": ["*"], "mode": "bypass"}]})
    poste.terminal = False
    before = profile_path(poste).read_bytes()
    code, _out, err = play(poste, "permissions", "--site", SITE, "--mode", "accept_submits")
    assert code == 1 and err.startswith("refus red_list_open")
    assert profile_path(poste).read_bytes() == before and backups(poste) == []


def test_the_site_form_refuses_a_site_where_a_list_already_allows_a_payment(poste: Poste) -> None:
    mounted_profile(poste)
    rewrite_profile(poste, permissions={"mode": "manual", "rules": [{"origins": [SITE], "allow": ["payment"]}]})
    poste.terminal = False
    before = profile_path(poste).read_bytes()
    code, _out, err = play(poste, "permissions", "--site", SITE, "--mode", "session")
    assert code == 1 and err.startswith("refus red_list_open")
    assert profile_path(poste).read_bytes() == before and backups(poste) == []


def test_the_site_form_on_a_broken_profile_refuses_without_writing(poste: Poste) -> None:
    mounted_profile(poste)
    profile_path(poste).write_text("{ ceci n'est pas du JSON")
    profile_path(poste).chmod(0o600)
    poste.terminal = False
    before = profile_path(poste).read_bytes()
    code, _out, err = play(poste, "permissions", "--site", SITE, "--mode", "accept_submits")
    assert code == 1 and err.startswith("refus profile_invalid")
    assert profile_path(poste).read_bytes() == before and backups(poste) == []


def test_the_site_form_on_a_profile_with_wide_rights_refuses_without_writing(poste: Poste) -> None:
    mounted_profile(poste)
    profile_path(poste).chmod(0o644)
    poste.terminal = False
    before = profile_path(poste).read_bytes()
    code, _out, err = play(poste, "permissions", "--site", SITE, "--mode", "accept_submits")
    assert code == 1 and err.startswith("refus profile_invalid")
    assert profile_path(poste).read_bytes() == before and backups(poste) == []


def test_the_site_form_works_while_the_volume_is_closed_because_it_writes_no_acknowledgement(poste: Poste) -> None:
    mounted_profile(poste)
    assert play(poste, "close")[0] == 0
    poste.terminal = False
    code, out, err = play(poste, "permissions", "--site", SITE, "--mode", "accept_submits")
    assert code == 0, err
    assert site_rule(poste, SITE) is not None and "le dossier protégé est fermé" in out


def test_the_site_form_says_the_limit_in_the_name_of_the_site(poste: Poste) -> None:
    mounted_profile(poste)
    poste.terminal = False
    _code, out, _err = play(poste, "permissions", "--site", "https://reseau.example.invalid", "--mode", "accept_submits")
    assert "Sur https://reseau.example.invalid : " in out
    assert "un « j'aime » et un message publié partent de la même façon" in out
    assert permissions.limit_sentence("fr") in out


def test_the_session_mode_keeps_the_window_the_site_sentence_says_so(poste: Poste) -> None:
    mounted_profile(poste)
    poste.terminal = False
    _code, out, _err = play(poste, "permissions", "--site", SITE, "--mode", "session")
    assert "une seule question par site" in out and "un « j'aime »" not in out
