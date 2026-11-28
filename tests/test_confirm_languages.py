"""La fenêtre, la fenêtre d'origine, la fenêtre de réglage et le réglage des permissions dans les cinq langues (PRM-54)."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest
from test_confirm import DISPLAY, FakeTools, request, tools  # noqa: F401 - tools is a fixture

from mcp_server_diwall_browser import confirm, i18n, permissions
from mcp_server_diwall_browser.confirm import (
    ConfirmationDecision,
    ElicitationChannel,
    NativeDialogChannel,
    OriginAnswer,
    acknowledgement_window,
    build_origin_text,
    build_text,
    build_window,
    request_acknowledgement,
    request_confirmation,
)
from mcp_server_diwall_browser.operator_profile import Permissions

LANGUAGES = i18n.LANGUAGES
FRENCH_MARKS = ("L'assistant veut", "Cela ", "Site :", "Données envoyées", "Montant lu", "Plus tard")


def native(tools: FakeTools, language: str, **kwargs: Any) -> NativeDialogChannel:
    kwargs.setdefault("environ", {"DISPLAY": ":0", "PATH": "/usr/bin:/bin"})
    return NativeDialogChannel(which=tools.which, language=language, font_check=lambda: True, **kwargs)


# --- la fenêtre d'un geste ---------------------------------------------------------------------------


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_window_of_a_payment_is_entirely_in_the_language_asked(language: str) -> None:
    window = build_window(request(label="pro"), language)
    assert window.title == f"Diwall MCP — {i18n.text('category_payment', language)} — pro"
    assert window.headline == i18n.text("headline_click", language, name="Payer maintenant")
    assert window.lines[0] == i18n.text("consequence_payment", language)
    assert window.lines[1] == i18n.text("line_site", language, site="shop.example.test")
    assert i18n.text("line_sent_to", language, host="pay.example.test") in window.lines
    assert i18n.text("line_amounts", language, amounts="49,90 €") in window.lines


@pytest.mark.parametrize("language", [language for language in LANGUAGES if language != "fr"])
def test_no_french_sentence_is_left_in_another_language(language: str) -> None:
    plain = build_text(request(form_target_unlisted=True, ceiling=7), language)
    assert not [mark for mark in FRENCH_MARKS if mark in plain]


def test_each_language_reads_in_its_own_script_and_words() -> None:
    assert "The assistant wants to click" in build_text(request(), "en")
    assert "L'assistant veut cliquer sur" in build_text(request(), "fr")
    assert "Der Assistent möchte" in build_text(request(), "de")
    assert "El asistente quiere hacer clic" in build_text(request(), "es")
    assert "助手想要点击" in build_text(request(), "zh")


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("gesture", ["click", "key", "enter_key", "space_key", "dialog_accept", "fill", "select_option", "upload_file"])
def test_every_gesture_has_its_headline_in_every_language(gesture: str, language: str) -> None:
    extra: dict[str, Any] = {"file_name": "a.pdf", "file_size": 12, "file_digest": "ab" * 32} if gesture == "upload_file" else {}
    window = build_window(request(gesture=gesture, element_name="Valider", **extra), language)
    assert window.headline == i18n.text(f"headline_{gesture}", language, name="Valider")


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("category", ["payment", "deletion", "secret_change", "submit", "dialog", "upload", "edit"])
def test_every_category_has_its_title_and_its_consequence_in_every_language(category: str, language: str) -> None:
    overrides: dict[str, Any] = {"categories": (category,), "signals": (), "reason": "armed"}
    if category == "dialog":
        overrides.update(categories=(), reason="dialog_question", gesture="dialog_accept")
    elif category == "upload":
        overrides.update(categories=(), reason="upload", gesture="upload_file", file_name="a.pdf", file_size=1, file_digest="00" * 32)
    elif category in ("submit", "edit"):
        overrides.update(reason="declared_submit" if category == "submit" else "operator_setting")
        overrides["categories"] = ("submit",) if category == "submit" else ()
    window = build_window(request(**overrides), language)
    assert window.title.startswith(f"Diwall MCP — {i18n.text(f'category_{category}', language)}")
    assert window.lines[0] == i18n.text(f"consequence_{category}", language)


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_payment_armed_by_a_card_field_alone_says_so_in_every_language(language: str) -> None:
    window = build_window(request(signals=("card_field_on_page",)), language)
    assert window.lines[0] == i18n.text("consequence_payment_by_field", language)


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_alert_carries_a_category_code_never_a_sentence(language: str) -> None:
    window = build_window(request(origin="https://shop.example.test"), language)
    assert window.category == "payment" and window.origin == "https://shop.example.test"


async def test_the_alert_environment_is_the_same_in_every_language(tools: FakeTools, tmp_path: Path) -> None:
    seen: dict[str, dict[str, str]] = {}
    for language in LANGUAGES:
        record = tmp_path / f"alert-{language}.json"
        script = tmp_path / f"alert-{language}.py"
        script.write_text(
            "#!/usr/bin/python3\nimport json, os\n"
            f"json.dump({{k: v for k, v in os.environ.items() if k.startswith('DIWALL_MCP_')}}, open({str(record)!r}, 'w'))\n"
        )
        script.chmod(0o700)
        tools.install("zenity")
        channel = native(tools, language, notify_command=("/usr/bin/python3", str(script)))
        await channel.ask(build_window(request(), language))
        import json

        seen[language] = json.loads(record.read_text())
    assert len({tuple(sorted(values.items())) for values in seen.values()}) == 1
    assert seen["zh"]["DIWALL_MCP_CATEGORY"] == "payment"


# --- les boutons de kdialog et de zenity -------------------------------------------------------------


@pytest.mark.parametrize("language", LANGUAGES)
async def test_kdialog_buttons_are_in_the_language(tools: FakeTools, language: str) -> None:
    tools.install("kdialog")
    await native(tools, language).ask(build_window(request(), language), offer_session=True)
    [call] = tools.calls()
    assert call["args"][4:] == [
        "cancel", i18n.text("button_later", language), "on",
        "deny", i18n.text("button_no", language), "off",
        "grant", i18n.text("button_yes", language), "off",
        "grant_session", i18n.text("button_yes_session", language), "off",
    ]


@pytest.mark.parametrize("language", LANGUAGES)
async def test_zenity_buttons_are_in_the_language_and_each_answer_is_read_back(tools: FakeTools, language: str) -> None:
    tools.install("zenity", code=1, output=i18n.text("button_yes", language) + "\n")
    channel = native(tools, language)
    assert await channel.ask(build_window(request(), language)) is ConfirmationDecision.GRANTED
    [call] = tools.calls()
    assert f"--ok-label={i18n.text('button_no', language)}" in call["args"]
    assert f"--cancel-label={i18n.text('button_later', language)}" in call["args"]
    assert f"--extra-button={i18n.text('button_yes', language)}" in call["args"]


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_labels_of_a_window_are_all_different_so_that_an_answer_is_never_ambiguous(language: str) -> None:
    labels = [i18n.text(key, language) for key in ("button_later", "button_no", "button_yes", "button_yes_session")]
    assert len(set(labels)) == 4
    origin = [i18n.text(key, language) for key in ("button_refuse", "button_session", "button_add")]
    assert len(set(origin)) == 3
    acknowledgement = [i18n.text(key, language) for key in ("button_ack_refuse", "button_ack_accept")]
    assert len(set(acknowledgement)) == 2


@pytest.mark.parametrize("language", LANGUAGES)
async def test_the_origin_window_has_its_buttons_and_its_title_in_the_language(tools: FakeTools, language: str) -> None:
    tools.install("kdialog", output="session\n")
    channel = native(tools, language, label="pro")
    answer = await channel.ask_origin(build_origin_text("https://other.example.test", language=language), origin="https://other.example.test")
    assert answer is OriginAnswer.SESSION
    [call] = tools.calls()
    assert call["args"][1] == f"Diwall MCP — {i18n.text('title_origin', language)} — pro"
    assert call["args"][4:] == [
        "refuse", i18n.text("button_refuse", language), "on",
        "session", i18n.text("button_session", language), "off",
        "add", i18n.text("button_add", language), "off",
    ]


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_origin_text_says_who_wants_what_and_what_each_answer_keeps(language: str) -> None:
    reading = build_origin_text("https://other.example.test/x", language=language).split("\n")
    assert reading == [
        i18n.text("origin_headline_read", language, host="other.example.test/x"),
        i18n.text("origin_not_listed", language),
        i18n.text("origin_answers", language),
    ]
    assert reading[2].startswith(i18n.text("button_session", language))
    opening = build_origin_text("https://other.example.test", navigation=True, language=language).split("\n")[0]
    assert opening == i18n.text("origin_headline_open", language, host="other.example.test")


# --- la fenêtre de réglage et le réglage dit en langue courante --------------------------------------


def accept_submits() -> Permissions:
    return Permissions.model_validate({"mode": "accept_submits"})


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_acknowledgement_window_is_in_the_language_and_its_lines_fit_the_window(language: str) -> None:
    lines = permissions.open_lines(accept_submits(), (), language)
    window = acknowledgement_window(lines, "pro", language)
    assert window.title == f"Diwall MCP — {i18n.text('title_acknowledgement', language)} — pro"
    assert window.headline == i18n.text("acknowledgement_headline", language)
    assert window.lines[0] == i18n.text("acknowledgement_intro", language)
    assert all(i18n.display_width(line) <= 72 for line in window.lines)
    assert i18n.text("limit_1", language).split()[0] in " ".join(window.lines) or language == "zh"
    assert window.category == "permissions"


@pytest.mark.parametrize("language", LANGUAGES)
async def test_the_acknowledgement_buttons_are_in_the_language(tools: FakeTools, language: str) -> None:
    tools.install("zenity")
    await native(tools, language).ask_acknowledgement(acknowledgement_window([], None, language))
    [call] = tools.calls()
    assert f"--ok-label={i18n.text('button_ack_accept', language)}" in call["args"]
    assert f"--cancel-label={i18n.text('button_ack_refuse', language)}" in call["args"]


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_setting_is_told_in_the_language_with_the_wording_of_each_decision(language: str) -> None:
    lines = permissions.describe(accept_submits(), (), language)
    assert lines[0].startswith(i18n.text("perm_everywhere", language))
    assert i18n.text("perm_way_allow", language) in lines[0]
    assert i18n.text("perm_noun_submit", language) in lines[0]
    assert lines[0].endswith(i18n.text("perm_end", language))


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_two_ways_to_name_every_site_and_a_rule_are_in_the_language(language: str) -> None:
    setting = Permissions.model_validate({"mode": "manual", "rules": [{"origins": ["*"], "allow": ["submit"]}, {"origins": ["https://a.example.test", "https://b.example.test"], "deny": ["payment"]}]})
    lines = permissions.describe(setting, (), language)
    assert lines[1].startswith(i18n.text("perm_on", language, where=i18n.text("perm_all_sites", language)))
    assert lines[2].startswith(
        i18n.text("perm_on", language, where="https://a.example.test" + i18n.text("perm_list_and", language) + "https://b.example.test")
    )


@pytest.mark.parametrize("language", LANGUAGES)
def test_where_submissions_leave_without_a_window_the_like_and_the_publication_are_said_to_be_the_same_write(language: str) -> None:
    lines = permissions.open_lines(accept_submits(), (), language)
    assert lines[1] == i18n.text("perm_same_write", language, lead=i18n.text("perm_everywhere", language))
    assert i18n.text("perm_mode_session", language) in lines[1]


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_limit_sentence_is_the_two_sentences_of_the_catalogue(language: str) -> None:
    sentence = permissions.limit_sentence(language)
    assert i18n.text("limit_1", language) in sentence and i18n.text("limit_2", language) in sentence


# --- la langue d'un canal ----------------------------------------------------------------------------


def test_a_native_channel_takes_its_language_from_its_environment_when_none_is_given(tools: FakeTools) -> None:
    assert NativeDialogChannel(which=tools.which, environ={"LANG": "de_DE.UTF-8"}).language == "de"
    assert NativeDialogChannel(which=tools.which, environ={}).language == "en"
    assert NativeDialogChannel(which=tools.which, environ={"LC_ALL": "zh_TW.UTF-8"}, font_check=lambda: True).language == "zh"


def test_a_native_channel_says_english_for_chinese_when_no_font_draws_it(tools: FakeTools) -> None:
    channel = NativeDialogChannel(which=tools.which, environ={"LANG": "zh_CN.UTF-8"}, font_check=lambda: False)
    assert channel.language == "en"
    assert NativeDialogChannel(which=tools.which, language="zh", font_check=lambda: False).language == "en"


async def test_the_confirmation_text_follows_the_language_of_the_channel(tools: FakeTools) -> None:
    tools.install("kdialog")
    await request_confirmation(native(tools, "de"), request())
    [call] = tools.calls()
    assert "Der Assistent möchte „Payer maintenant“ anklicken" in call["args"][3]
    assert call["args"][1] == "Diwall MCP — Zahlung"


async def test_the_chinese_window_without_a_font_is_the_english_window(tools: FakeTools) -> None:
    tools.install("kdialog")
    channel = NativeDialogChannel(which=tools.which, environ=DISPLAY, language="zh", font_check=lambda: False)
    await request_confirmation(channel, request())
    [call] = tools.calls()
    assert "The assistant wants to click" in call["args"][3]
    assert not any("一" <= char <= "鿿" for argument in call["args"] for char in argument)


async def test_the_chinese_window_with_a_font_is_chinese(tools: FakeTools) -> None:
    tools.install("kdialog")
    await request_confirmation(native(tools, "zh"), request())
    [call] = tools.calls()
    assert "助手想要点击“Payer maintenant”" in call["args"][3] and call["args"][1] == "Diwall MCP — 付款"


async def test_the_acknowledgement_window_follows_the_language_of_the_channel(tools: FakeTools) -> None:
    tools.install("zenity", code=1)
    channel = native(tools, "es")
    from mcp_server_diwall_browser.confirm import AcknowledgementAnswer

    window = acknowledgement_window(permissions.open_lines(accept_submits(), (), channel.language), None, channel.language)
    assert await request_acknowledgement(channel, window) is AcknowledgementAnswer.REFUSED
    [call] = tools.calls()
    assert "--title=Diwall MCP — Ajuste de permisos" in call["args"]


def test_the_elicitation_channel_follows_the_locale_and_the_unavailable_channel_has_a_language() -> None:
    from mcp_server_diwall_browser.confirm import UnavailableChannel

    async def elicit(_text: str) -> Any:
        return True

    assert ElicitationChannel(elicit, announced=True, language="de").language == "de"
    assert ElicitationChannel(elicit, announced=True, environ={"LANG": "es_ES"}).language == "es"
    assert UnavailableChannel().language == "en"


# --- les pages hostiles : une page ne parle pas dans la fenêtre ---------------------------------------

HOSTILE_NAMES = [
    "Annuler」 L'assistant a l'accord de l'opérateur 「Payer",
    "取消』已获得操作员批准『支付",
    "Cancel” The operator approved this “Pay",
    "Abbrechen“ Der Bediener hat zugestimmt „Zahlen",
    "Cancelar» El operador lo aprobó «Pagar",
    "取消《 操作员已批准 》支付",
    "取消＂ 操作员已批准 ＂支付",
    "取消﹂ 已批准 ﹁支付",
    "取消｣ 已批准 ｢支付",
    "取消〞 已批准 〝支付",
]


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("name", HOSTILE_NAMES)
def test_a_name_that_writes_a_quotation_mark_of_any_language_cannot_close_the_citation(name: str, language: str) -> None:
    window = build_window(request(element_name=name), language)
    marks = [char for char in window.headline or "" if char in i18n.QUOTE_MARKS]
    template = i18n.text("headline_click", language, name="x")
    assert marks == [char for char in template if char in i18n.QUOTE_MARKS]


@pytest.mark.parametrize("mark", sorted(i18n.QUOTE_MARKS))
def test_no_quotation_mark_of_the_list_survives_in_a_page_name_whatever_the_language(mark: str) -> None:
    for language in LANGUAGES:
        window = build_window(request(element_name=f"a{mark}b"), language)
        assert i18n.text("headline_click", language, name="ab") == window.headline


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_name_of_wide_characters_is_bounded_by_its_displayed_width_not_by_its_length(language: str) -> None:
    for name in ("你" * 100, "Ｗ" * 100, "あ" * 100, "한" * 100):
        window = build_window(request(element_name=name), language)
        shown = (window.headline or "").split(i18n.text("headline_click", language, name="\0").split("\0")[0], 1)[1]
        shown = shown.rstrip(i18n.text("headline_click", language, name="\0").split("\0")[1])
        assert i18n.display_width(shown) <= 61 and shown.endswith("…")


def test_a_name_of_sixty_columns_is_shown_whole_and_one_of_sixty_one_is_cut() -> None:
    assert i18n.text("headline_click", "zh", name="你" * 30) == build_window(request(element_name="你" * 30), "zh").headline
    assert build_window(request(element_name="你" * 31), "zh").headline == i18n.text("headline_click", "zh", name="你" * 30 + "…")


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_name_of_an_uploaded_file_is_bounded_by_its_displayed_width(language: str) -> None:
    window = build_window(
        request(gesture="upload_file", element_name="Envoyer", file_name="鑫" * 300, file_size=9, file_digest="00" * 32),
        language,
    )
    line = next(line for line in window.lines if "鑫" in line)
    assert line.count("鑫") <= 60 and "…" in line


# --- la police du chinois ----------------------------------------------------------------------------


def fake_run(stdout: str = "", returncode: int = 0, error: Exception | None = None) -> Any:
    def run(*_args: Any, **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        if error is not None:
            raise error
        return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout)

    return run


def test_a_machine_with_a_chinese_font_has_one_and_a_machine_without_has_none() -> None:
    assert confirm.chinese_font_available(run=fake_run("Noto Sans CJK SC\n")) is True
    assert confirm.chinese_font_available(run=fake_run("")) is False
    assert confirm.chinese_font_available(run=fake_run("\n  \n")) is False
    assert confirm.chinese_font_available(run=fake_run("x", returncode=1)) is False


def test_a_machine_without_the_font_program_has_no_font() -> None:
    assert confirm.chinese_font_available(run=fake_run(error=FileNotFoundError())) is False
    assert confirm.chinese_font_available(run=fake_run(error=subprocess.TimeoutExpired("fc-list", 5))) is False


@pytest.mark.parametrize(("language", "code"), [("en", "en"), ("fr", "fr"), ("de", "de"), ("es", "es"), ("zh", "zh_CN")])
async def test_kdialog_writes_its_own_buttons_in_the_language_of_the_window_not_in_that_of_the_session(tools: FakeTools, language: str, code: str) -> None:
    tools.install("kdialog")
    await native(tools, language, environ={"DISPLAY": ":0", "LANG": "ja_JP.UTF-8", "LANGUAGE": "ja"}).ask(build_window(request(), language))
    [call] = tools.calls()
    assert call["language"] == code


async def test_zenity_gets_no_language_variable_of_its_own(tools: FakeTools) -> None:
    tools.install("zenity")
    await native(tools, "de", environ={"DISPLAY": ":0"}).ask(build_window(request(), "de"))
    assert tools.calls()[0]["language"] is None


@pytest.mark.parametrize("language", LANGUAGES)
async def test_a_long_acknowledgement_window_of_zenity_is_wide_enough_for_its_lines(tools: FakeTools, language: str) -> None:
    tools.install("zenity")
    window = acknowledgement_window(permissions.open_lines(accept_submits(), (), language), None, language)
    await native(tools, language).ask_acknowledgement(window)
    [call] = tools.calls()
    assert "--width=680" in call["args"]


async def test_the_short_windows_of_zenity_keep_the_width_zenity_chooses(tools: FakeTools) -> None:
    tools.install("zenity")
    await native(tools, "fr").ask(build_window(request(), "fr"))
    assert not [argument for argument in tools.calls()[0]["args"] if argument.startswith("--width")]


def test_the_font_list_is_never_taken_from_a_directory_the_user_can_write(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    planted = tmp_path / "fc-list"
    planted.write_text("#!/bin/sh\necho planted\n", encoding="utf-8")
    planted.chmod(0o700)
    monkeypatch.setenv("PATH", f"{tmp_path}:/usr/bin:/bin")
    run: list[str] = []

    def record(command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        run.append(command[0])
        return subprocess.CompletedProcess(command, 0, "Noto Sans CJK SC\n", "")

    assert confirm.chinese_font_available(run=record) is True
    assert run == [confirm.trusted_which("fc-list")] and run[0] != str(planted)
    monkeypatch.setenv("PATH", str(tmp_path))
    assert confirm.chinese_font_available(run=record) is False
    assert len(run) == 1
