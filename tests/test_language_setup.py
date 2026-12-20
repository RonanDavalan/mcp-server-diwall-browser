"""L'assistant et ses sous-commandes parlent la langue de l'opérateur, dans les cinq langues (PRM-54)."""

from __future__ import annotations

import pytest
from test_setup import Poste, play, poste  # noqa: F401 - poste is a fixture
from test_setup import mounted_profile_in_place as mounted_profile

from mcp_server_diwall_browser import i18n

LANGUAGES = ["en", "fr", "de", "es", "zh"]
COMMAND = "mcp-server-diwall-browser-setup"


def locale(language: str) -> dict[str, str]:
    return {"LANG": f"{language}_XX.UTF-8"}


def environ_of(poste: Poste, language: str) -> dict[str, str]:
    return {"HOME": str(poste.home), "XDG_CONFIG_HOME": str(poste.tmp / "config"), "XDG_RUNTIME_DIR": str(poste.runtime), "DISPLAY": ":0", **locale(language)}


@pytest.mark.parametrize("language", LANGUAGES)
def test_check_speaks_the_language_of_the_system(poste: Poste, language: str) -> None:
    code, out, _err = play(poste, "check", environ=environ_of(poste, language))
    assert code == 0
    assert out.startswith(i18n.text("report_title", language))
    assert i18n.text("report_next_step", language, value="").strip() in out
    assert i18n.text("report_swap_absent", language) in out


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_refusal_prints_the_word_of_the_language_then_the_code_then_the_sentence(poste: Poste, language: str) -> None:
    mounted_profile(poste)
    code, _out, err = play(poste, "allow", "not an address at all", environ=environ_of(poste, language))
    assert code == 1
    assert err == i18n.text("line_refused", language, code="invalid_origin", message=i18n.text("err_not_a_site_address", language)) + "\n"


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_usage_is_said_in_the_language(poste: Poste, language: str) -> None:
    code, _out, err = play(poste, "nonsense", environ=environ_of(poste, language))
    assert code == 2
    assert err == i18n.text("usage_text", language, SETUP_COMMAND=COMMAND) + "\n"


@pytest.mark.parametrize("language", LANGUAGES)
def test_permissions_show_and_the_acknowledgement_are_said_in_the_language(poste: Poste, language: str) -> None:
    mounted_profile(poste)
    code, out, _err = play(poste, "permissions", "--show", environ=environ_of(poste, language))
    assert code == 0
    assert i18n.text("report_general_mode", language, mode_name=i18n.text("perm_mode_manual", language), mode="manual").strip() in out
    assert i18n.text("report_permissions_title", language, shown="\0").split("\0")[0] in out


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_isolation_command_says_its_refusal_in_the_language(poste: Poste, language: str) -> None:
    code, _out, err = play(poste, "isolation", "nobody-here", environ=environ_of(poste, language))
    assert code == 1
    assert i18n.text("err_account_unknown", language, account="nobody-here") in err


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_word_to_type_for_the_acknowledgement_is_the_one_of_the_language(language: str) -> None:
    from mcp_server_diwall_browser import setup

    i18n.use(language)
    words = setup._yes_words()
    assert i18n.say("word_yes").lower() in words
    if language == "es":
        assert "si" in words


def test_the_profile_language_wins_over_the_locale_for_the_assistant(poste: Poste) -> None:
    mounted_profile(poste)
    play(poste, "language", "es", environ=environ_of(poste, "fr"))
    code, out, _err = play(poste, "check", environ=environ_of(poste, "fr"))
    assert code == 0 and out.startswith(i18n.text("report_title", "es"))


@pytest.mark.parametrize("language", LANGUAGES)
def test_no_line_of_the_assistant_keeps_a_french_word_in_another_language(poste: Poste, language: str) -> None:
    if language == "fr":
        return
    mounted_profile(poste)
    outputs = [play(poste, *argv, environ=environ_of(poste, language)) for argv in (("check",), ("permissions", "--show"), ("allow", "https://example.invalid"))]
    text = "\n".join(part for _code, out, err in outputs for part in (out, err))
    for word in ("Premier lancement", "Permissions du profil", "Site admis", "Mode général", "rien n'a été", "Prochaine étape"):
        assert word not in text, (language, word)
