"""Le catalogue des phrases de l'opérateur et le choix de la langue (PRM-54)."""

from __future__ import annotations

import ast
import importlib
import re
import string
from pathlib import Path

import pytest

from mcp_server_diwall_browser import i18n

SOURCE = Path(i18n.__file__).resolve().parent.parent


# Une ligne de commande que l'opérateur recopie ne se traduit pas : elle est la même dans toutes les langues.
COMMAND_LINES = frozenset({"normal_client_claude"})


def is_a_sentence(template: str) -> bool:
    """Trois mots de langue au moins, une fois retirés les champs, les noms techniques (``permissions.wait_s``) et les unités."""
    words = [word for word in re.sub(r"\{[^}]*\}", " ", template).split() if re.fullmatch(r"[^\W\d_]{2,}", word.strip("(),.;:«»“”"))]
    return len(words) >= 3


def fields_of(template: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(template) if name}


# --- le catalogue : les cinq langues disent les mêmes choses ----------------------------------------


def test_the_five_languages_are_the_five_of_the_requirement() -> None:
    assert i18n.LANGUAGES == ("en", "fr", "de", "es", "zh")
    assert i18n.DEFAULT_LANGUAGE == "en"
    assert i18n.PROFILE_CHOICES == ("auto", "en", "fr", "de", "es", "zh")


@pytest.mark.parametrize("language", i18n.LANGUAGES)
def test_every_language_has_every_key_of_english(language: str) -> None:
    english = set(i18n.catalogue("en"))
    assert set(i18n.catalogue(language)) == english, (language, english ^ set(i18n.catalogue(language)))


@pytest.mark.parametrize("language", i18n.LANGUAGES)
def test_a_phrase_has_the_same_fields_in_every_language_and_is_never_empty(language: str) -> None:
    english = i18n.catalogue("en")
    for key, template in i18n.catalogue(language).items():
        assert template.strip(), (language, key)
        assert fields_of(template) == fields_of(english[key]), (language, key)


@pytest.mark.parametrize("language", [language for language in i18n.LANGUAGES if language != "en"])
def test_a_phrase_that_is_a_sentence_is_translated_not_copied_from_english(language: str) -> None:
    english = i18n.catalogue("en")
    same = [
        key
        for key, template in i18n.catalogue(language).items()
        if template == english[key] and len(template) > 25 and is_a_sentence(template) and key not in COMMAND_LINES
    ]
    assert same == [], (language, same)


def test_the_chinese_catalogue_is_written_in_chinese() -> None:
    for key, template in i18n.catalogue("zh").items():
        if key.startswith(("limit_", "consequence_", "headline_", "target_", "category_")):
            assert re.search(r"[一-鿿]", template), key


def test_an_unknown_language_or_key_is_an_error() -> None:
    with pytest.raises(ValueError):
        i18n.catalogue("ja")
    with pytest.raises(KeyError):
        i18n.text("no_such_key", "en")
    with pytest.raises(KeyError):
        i18n.text("headline_site", "en")


def test_text_fills_the_fields() -> None:
    assert i18n.text("headline_site", "fr", site="a.example.test") == "L'assistant veut agir sur a.example.test."
    assert i18n.text("headline_site", "zh", site="a.example.test") == "助手想在 a.example.test 上操作。"


def test_every_key_the_code_asks_for_by_name_exists() -> None:
    """Une clé écrite en toutes lettres dans un appel ``text("…")`` du code existe dans les cinq langues."""
    asked: set[str] = set()
    for path in SOURCE.rglob("*.py"):
        if "i18n" in path.parts:
            continue
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Call) and getattr(node.func, "id", getattr(node.func, "attr", "")) == "text" and node.args:
                first = node.args[0]
                if isinstance(first, ast.Constant) and isinstance(first.value, str) and re.fullmatch(r"[a-z]+(_[a-z0-9]+)+", first.value):
                    asked.add(first.value)
    missing = {(language, key) for language in i18n.LANGUAGES for key in asked if key not in i18n.catalogue(language)}
    assert missing == set()


# --- le choix de la langue ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("environ", "expected"),
    [
        ({"LANG": "fr_FR.UTF-8"}, "fr"),
        ({"LANG": "de_DE.UTF-8"}, "de"),
        ({"LANG": "es_ES.UTF-8"}, "es"),
        ({"LANG": "en_GB.UTF-8"}, "en"),
        ({"LANG": "zh_CN.UTF-8"}, "zh"),
        ({"LANG": "zh_TW.UTF-8"}, "zh"),
        ({"LANG": "zh_HK"}, "zh"),
        ({"LANG": "zh-Hans"}, "zh"),
        ({"LANG": "zh"}, "zh"),
        ({"LANG": "FR_fr"}, "fr"),
        ({"LANG": "fr_FR@euro"}, "fr"),
        ({"LANG": "ja_JP.UTF-8"}, "en"),
        ({"LANG": "C"}, "en"),
        ({"LANG": "C.UTF-8"}, "en"),
        ({"LANG": "POSIX"}, "en"),
        ({"LANG": ""}, "en"),
        ({}, "en"),
    ],
)
def test_the_language_of_the_system_comes_from_the_locale_or_is_english(environ: dict[str, str], expected: str) -> None:
    assert i18n.language_of_locale(environ) == expected


def test_a_service_without_a_locale_says_english() -> None:
    """Un service du gestionnaire de services ne reçoit ni ``LANG`` ni ``LC_*`` : la langue est l'anglais, jamais le français."""
    assert i18n.resolve_language(None, {"PATH": "/usr/bin", "HOME": "/nonexistent"}) == "en"
    assert i18n.resolve_language("auto", {"PATH": "/usr/bin"}) == "en"


def test_the_first_non_empty_variable_decides_in_the_order_of_the_locale() -> None:
    assert i18n.language_of_locale({"LC_ALL": "de_DE.UTF-8", "LC_MESSAGES": "fr_FR", "LANG": "es_ES"}) == "de"
    assert i18n.language_of_locale({"LC_ALL": "", "LC_MESSAGES": "fr_FR", "LANG": "es_ES"}) == "fr"
    assert i18n.language_of_locale({"LC_MESSAGES": "", "LANG": "es_ES"}) == "es"
    assert i18n.language_of_locale({"LC_ALL": "C", "LANG": "fr_FR.UTF-8"}) == "en"


def test_the_profile_key_wins_over_the_locale_and_auto_defers_to_it() -> None:
    environ = {"LANG": "fr_FR.UTF-8"}
    assert i18n.resolve_language("de", environ) == "de"
    assert i18n.resolve_language("zh", environ) == "zh"
    assert i18n.resolve_language("auto", environ) == "fr"
    assert i18n.resolve_language(None, environ) == "fr"
    assert i18n.resolve_language("xx", environ) == "fr"


# --- le chinois sans police --------------------------------------------------------------------------


def test_chinese_is_said_in_english_when_no_font_draws_it() -> None:
    assert i18n.usable_language("zh", font_check=lambda: False) == "en"
    assert i18n.usable_language("zh", font_check=lambda: True) == "zh"
    for language in ("en", "fr", "de", "es"):
        assert i18n.usable_language(language, font_check=lambda: False) == language


# --- la largeur affichée et les signes de citation ---------------------------------------------------


def test_the_displayed_width_counts_two_columns_for_a_wide_or_full_width_character() -> None:
    assert i18n.display_width("abc") == 3
    assert i18n.display_width("你好") == 4
    assert i18n.display_width("ＡＢ") == 4
    assert i18n.display_width("é") == 1
    assert i18n.display_width("") == 0


def test_a_text_is_cut_by_displayed_width_with_an_ellipsis() -> None:
    assert i18n.cut_to_width("abc", 3) == "abc"
    assert i18n.cut_to_width("a" * 61, 60) == "a" * 60 + "…"
    cut = i18n.cut_to_width("你" * 100, 60)
    assert cut == "你" * 30 + "…" and i18n.display_width(cut) == 61
    assert i18n.cut_to_width("a你" * 40, 5) == "a你a…"


def test_a_chinese_line_breaks_between_characters_never_inside_a_word_nor_before_a_closing_sign() -> None:
    lines = i18n.wrap_text("在 例子：每次修改、提交和页面提问始终需要一个窗口（confirm_each_change）。", 30, "zh")
    assert all(i18n.display_width(line) <= 30 for line in lines)
    assert "confirm_each_change）。" in "".join(lines)
    assert all(line[0] not in "，。；：！？、）」』”》】" for line in lines)
    assert "".join(lines).replace(" ", "") == "在例子：每次修改、提交和页面提问始终需要一个窗口（confirm_each_change）。"


def test_a_spaced_language_wraps_at_spaces() -> None:
    lines = i18n.wrap_text("word " * 40, 30, "fr")
    assert all(len(line) <= 30 for line in lines) and len(lines) > 1


def test_every_mark_the_catalogue_uses_around_a_name_is_a_mark_the_page_cannot_write() -> None:
    for language in i18n.LANGUAGES:
        for key, template in i18n.catalogue(language).items():
            if key.startswith("target_") and key not in ("target_file", "target_role_mark"):
                around = re.search(r"(\S)\s?\{name\}\s?(\S)", template)
                assert around is not None, (language, key)
                assert around.group(1) in i18n.QUOTE_MARKS and around.group(2) in i18n.QUOTE_MARKS, (language, key)


@pytest.mark.parametrize("mark", list("«»\"“”„‟‹›「」『』﹁﹂﹃﹄｢｣《》〈〉＂〝〞〟"))
def test_the_quote_marks_of_every_language_are_listed(mark: str) -> None:
    assert mark in i18n.QUOTE_MARKS


def test_a_chinese_line_never_ends_on_an_opening_sign() -> None:
    lines = i18n.wrap_text("在 例子：每次修改、提交和页面提问始终需要一个窗口（confirm_each_change）。", 30, "zh")
    assert all(line[-1] not in "（「『“《【" for line in lines)


def test_the_normal_command_quotes_the_next_step_lines_in_the_language_it_speaks() -> None:
    for code in ("en", "fr", "de", "es", "zh"):
        texts = importlib.import_module(f"mcp_server_diwall_browser.i18n.{code}").TEXTS
        label = re.split("[:：]", texts["next_step_browser"])[0].strip()
        assert label in texts["normal_why_3"], (code, label)
        if code != "fr":
            assert "Étape suivante" not in texts["normal_why_3"], code
