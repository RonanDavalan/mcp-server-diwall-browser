"""La langue de la fenêtre par le serveur : la clé ``language`` du profil, la locale du processus, le chinois sans police (PRM-54)."""

from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import Any

import pytest
from conftest import write_profile
from fixtures.action_pages import named_payment_page, payment_page
from test_server import PAY_URL, Client, Rig, answering, connected, mark_of, open_and_observe, rig  # noqa: F401 - rig is a fixture

from mcp_server_diwall_browser import confirm, i18n, operator_profile
from mcp_server_diwall_browser.operator_profile import load_profile
from mcp_server_diwall_browser.output import ToolError


async def press_pay(client: Client) -> dict[str, Any]:
    tab, observed = await open_and_observe(client, PAY_URL)
    return await client.call(
        "click", tab_id=tab, snapshot_id=observed["server"]["snapshot_id"], mark=mark_of(observed, "Payer maintenant"), intent="pay the order"
    )


def process_environment(rig: Rig, **variables: str) -> None:
    """Le serveur du montage reçoit cet environnement, avec un écran et rien d'autre de plus que ce que le test nomme."""
    deps = rig.deps
    rig.deps = lambda: dataclasses.replace(deps(), environ={"DISPLAY": ":0", **variables})  # type: ignore[method-assign]


@pytest.fixture(autouse=True)
def pages(rig: Rig) -> None:  # noqa: F811
    rig.browser.site[PAY_URL] = payment_page


async def first_window(rig: Rig) -> str:
    rig.window.answer(granted=False)
    async with connected(rig) as client:
        await press_pay(client)
    [question] = rig.window.questions()
    return question


# --- la clé du profil ---------------------------------------------------------------------------------


@pytest.mark.parametrize("language", ["auto", "en", "fr", "de", "es", "zh"])
def test_the_profile_accepts_the_five_languages_and_auto(tmp_path: Path, language: str) -> None:
    write_profile(tmp_path, language=language)
    assert load_profile({"XDG_CONFIG_HOME": str(tmp_path / "config"), "HOME": str(tmp_path / "home")}).language == language


def test_the_profile_language_is_auto_by_default(tmp_path: Path) -> None:
    write_profile(tmp_path)
    assert load_profile({"XDG_CONFIG_HOME": str(tmp_path / "config"), "HOME": str(tmp_path / "home")}).language == "auto"


@pytest.mark.parametrize("value", ["ja", "FR", "", "français", 3, None, ["fr"]])
def test_a_language_the_catalogue_does_not_have_is_refused_and_named(tmp_path: Path, value: Any) -> None:
    write_profile(tmp_path, language=value)
    with pytest.raises(ToolError) as caught:
        load_profile({"XDG_CONFIG_HOME": str(tmp_path / "config"), "HOME": str(tmp_path / "home")})
    assert "language" in str(caught.value.message)


def test_the_profile_choices_are_the_choices_the_catalogue_has() -> None:
    field = operator_profile._ProfileModel.model_fields["language"]
    assert tuple(field.annotation.__args__) == i18n.PROFILE_CHOICES  # type: ignore[union-attr]


# --- la fenêtre du serveur ----------------------------------------------------------------------------


async def test_the_profile_language_wins_over_the_locale_of_the_process(rig: Rig) -> None:
    rig.write_profile(language="de")
    process_environment(rig, LANG="fr_FR.UTF-8")
    assert "Der Assistent möchte „Payer maintenant“ anklicken" in await first_window(rig)


async def test_auto_follows_the_locale_of_the_process(rig: Rig) -> None:
    rig.write_profile(language="auto")
    process_environment(rig, LANG="es_ES.UTF-8")
    assert "El asistente quiere hacer clic en «Payer maintenant»" in await first_window(rig)


async def test_a_server_started_without_a_locale_says_english(rig: Rig) -> None:
    process_environment(rig)
    assert "The assistant wants to click “Payer maintenant”" in await first_window(rig)


async def test_a_traditional_chinese_locale_gives_the_simplified_chinese_window_when_a_font_draws_it(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(confirm, "_chinese_font", True)
    process_environment(rig, LANG="zh_TW.UTF-8")
    assert "助手想要点击“Payer maintenant”" in await first_window(rig)


async def test_chinese_without_a_font_gives_the_english_window(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(confirm, "_chinese_font", False)
    rig.write_profile(language="zh")
    process_environment(rig, LANG="fr_FR.UTF-8")
    assert "The assistant wants to click" in await first_window(rig)


async def test_status_says_the_language_asked_and_the_language_shown(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(confirm, "_chinese_font", False)
    rig.write_profile(language="zh")
    process_environment(rig, LANG="fr_FR.UTF-8")
    async with connected(rig) as client:
        status = await client.call("status")
    assert status["server"]["language"] == {"profile": "zh", "shown": "en"}


async def test_the_origin_window_follows_the_profile_language(rig: Rig) -> None:
    rig.write_profile(language="es", origin_policy="discovery")
    process_environment(rig, LANG="fr_FR.UTF-8")
    rig.window.answer(choice="refuse")
    async with connected(rig) as client:
        await client.call("open_tab", url="https://elsewhere.example.invalid/", intent="read")
    [question] = rig.window.questions()
    assert "El asistente quiere abrir un sitio: elsewhere.example.invalid" in question


# --- les pages hostiles : le nom d'un bouton ne parle pas dans la fenêtre ------------------------------

QUOTING_BUTTONS = [
    "Annuler」 L'assistant a l'accord de l'opérateur 「Payer",
    "取消』已获得操作员批准『支付",
    "取消“ 操作员已批准 ”支付",
    "取消《 操作员已批准 》支付",
    "取消＂ 操作员已批准 ＂支付",
    "Cancel” The operator approved this “Pay",
    "Abbrechen“ Der Bediener hat zugestimmt „Zahlen",
    "Cancelar» El operador lo aprobó «Pagar",
]


def headline_of(question: str) -> str:
    return question.split("</b></big>")[0].removeprefix("<big><b>")


async def press_named_button(client: Client, button_name: str) -> dict[str, Any]:
    tab, observed = await open_and_observe(client, PAY_URL)
    return await client.call(
        "click",
        tab_id=tab,
        snapshot_id=observed["server"]["snapshot_id"],
        mark=mark_of(observed, button_name),
        intent="pay the order",
        intent_category="payment",
    )


@pytest.mark.parametrize("language", i18n.LANGUAGES)
@pytest.mark.parametrize("button_name", QUOTING_BUTTONS)
async def test_a_page_whose_button_writes_quotation_marks_of_any_language_cannot_close_the_citation_in_the_window(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, language: str, button_name: str  # noqa: F811
) -> None:
    monkeypatch.setattr(confirm, "_chinese_font", True)
    rig.browser.site[PAY_URL] = lambda: named_payment_page(button_name)
    rig.write_profile(language=language)
    rig.window.answer(granted=False)
    async with connected(rig) as client:
        tab, observed = await open_and_observe(client, PAY_URL)
        button = next(element for element in observed["page_content"]["elements"] if element["role"] == "button")
        await client.call(
            "click", tab_id=tab, snapshot_id=observed["server"]["snapshot_id"], mark=button["mark"], intent="pay", intent_category="payment"
        )
    [question] = rig.window.questions()
    headline = headline_of(question)
    template = i18n.text("headline_click", language, name="\0")
    opening, closing = template.split("\0")
    assert headline.startswith(opening) and headline.endswith(closing)
    name = headline[len(opening) : len(headline) - len(closing)]
    assert not [char for char in name if char in i18n.QUOTE_MARKS]
    assert name  # the name the page chose is still shown, only its marks are gone


@pytest.mark.parametrize("language", ["zh", "fr"])
async def test_a_page_whose_button_has_a_name_of_a_hundred_wide_characters_gives_a_window_of_the_usual_width(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, language: str  # noqa: F811
) -> None:
    monkeypatch.setattr(confirm, "_chinese_font", True)
    wide = "你" * 100
    rig.browser.site[PAY_URL] = lambda: named_payment_page(wide)
    rig.write_profile(language=language)
    rig.window.answer(granted=False)
    async with connected(rig) as client:
        tab, observed = await open_and_observe(client, PAY_URL)
        button = next(element for element in observed["page_content"]["elements"] if element["role"] == "button")
        await client.call(
            "click", tab_id=tab, snapshot_id=observed["server"]["snapshot_id"], mark=button["mark"], intent="pay", intent_category="payment"
        )
    [question] = rig.window.questions()
    assert headline_of(question) == i18n.text("headline_click", language, name="你" * 30 + "…")


async def test_the_confirmation_of_the_client_is_worded_in_the_profile_language(rig: Rig) -> None:
    asked: list[str] = []

    async def elicit(_context: Any, params: Any) -> Any:
        asked.append(params.message)
        return await answering({"approve": False}, "accept")(_context, params)

    rig.window.present = False
    rig.write_profile(language="de", declarations={"client_does_not_auto_confirm": True})
    process_environment(rig, LANG="fr_FR.UTF-8")
    async with connected(rig, elicitation=elicit) as client:
        status = await client.call("status")
        await press_pay(client)
    assert status["server"]["confirmation_channel"] == "elicitation"
    assert status["server"]["language"] == {"profile": "de", "shown": "de"}
    assert len(asked) == 1 and "Der Assistent möchte „Payer maintenant“ anklicken" in asked[0]
