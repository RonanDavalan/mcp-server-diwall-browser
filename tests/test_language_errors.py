"""Ce que le serveur refuse se lit dans la langue de l'opérateur, dans les cinq langues (PRM-54)."""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import pytest
from fixtures.action_pages import payment_page
from test_server import PAY_URL, Rig, connected, mark_of, open_and_observe, rig  # noqa: F401 - rig is a fixture

from mcp_server_diwall_browser import i18n, server as server_module

LANGUAGES = ["en", "fr", "de", "es", "zh"]


def speak(rig: Rig, language: str) -> None:
    """Le profil nomme la langue ; la locale du processus en dit une autre, que le profil l'emporte sur elle."""
    rig.write_profile(language=language)
    deps = rig.deps
    rig.deps = lambda: dataclasses.replace(deps(), environ={"DISPLAY": ":0", "LANG": "ja_JP.UTF-8"})  # type: ignore[method-assign]


@pytest.fixture(autouse=True)
def pages(rig: Rig) -> None:  # noqa: F811
    rig.browser.site[PAY_URL] = payment_page


@pytest.mark.parametrize("language", LANGUAGES)
async def test_the_refusal_of_a_mark_the_page_no_longer_has_is_said_in_the_language(rig: Rig, language: str) -> None:
    speak(rig, language)
    async with connected(rig) as client:
        tab, observed = await open_and_observe(client, PAY_URL)
        refused = await client.call("click", tab_id=tab, snapshot_id=observed["server"]["snapshot_id"], mark=987, intent="press")
    assert refused["server"]["error"]["message"] == i18n.text("err_unknown_mark", language)


@pytest.mark.parametrize("language", LANGUAGES)
async def test_the_refusal_of_an_invented_parameter_is_said_in_the_language(rig: Rig, language: str) -> None:
    speak(rig, language)
    async with connected(rig) as client:
        tab, observed = await open_and_observe(client, PAY_URL)
        refused = await client.call(
            "click", tab_id=tab, snapshot_id=observed["server"]["snapshot_id"], mark=mark_of(observed, "Payer maintenant"), approved=True
        )
    message = refused["server"]["error"]["message"]
    assert message.startswith(i18n.text("err_invalid_arguments", language)) and i18n.text("word_argument_unknown", language) in message


@pytest.mark.parametrize("language", LANGUAGES)
async def test_the_refusal_of_a_site_outside_the_list_is_said_in_the_language(rig: Rig, language: str) -> None:
    speak(rig, language)
    async with connected(rig) as client:
        refused = await client.call("open_tab", url="https://elsewhere.example.invalid/", intent="read")
    command = "mcp-server-diwall-browser-setup allow https://elsewhere.example.invalid"
    assert refused["server"]["error"]["message"] == i18n.text(
        "err_origin_navigation_not_listed", language, origin="https://elsewhere.example.invalid", command=command
    )


@pytest.mark.parametrize("language", LANGUAGES)
async def test_the_refusal_without_a_window_names_who_wants_what_in_the_language(rig: Rig, language: str) -> None:
    speak(rig, language)
    rig.write_profile(language=language, permissions={"mode": "read_only"})
    async with connected(rig) as client:
        tab, observed = await open_and_observe(client, PAY_URL)
        refused = await client.call(
            "click", tab_id=tab, snapshot_id=observed["server"]["snapshot_id"], mark=mark_of(observed, "Payer maintenant"), intent="pay the order"
        )
    message = refused["server"]["error"]["message"]
    assert i18n.text("kind_payment", language) in message
    assert i18n.text("target_role_mark", language, role=i18n.text("role_button", language), mark=mark_of(observed, "Payer maintenant")) in message
    assert i18n.text("source_mode", language, mode="read_only") in message


@pytest.mark.parametrize("language", LANGUAGES)
async def test_the_refusal_of_a_closed_window_is_said_in_the_language(rig: Rig, language: str) -> None:
    speak(rig, language)
    rig.window.answer(granted=False)
    async with connected(rig) as client:
        tab, observed = await open_and_observe(client, PAY_URL)
        refused = await client.call(
            "click", tab_id=tab, snapshot_id=observed["server"]["snapshot_id"], mark=mark_of(observed, "Payer maintenant"), intent="pay the order"
        )
    nothing = i18n.text("outcome_nothing", language)
    assert i18n.text("refusal_denied", language, outcome=nothing) in refused["server"]["error"]["message"]


def test_a_catalogue_sentence_of_each_refusal_family_exists_in_every_language() -> None:
    families = ("err_", "notice_", "reason_", "source_", "refusal_", "kind_", "role_")
    for language in LANGUAGES:
        keys = [key for key in i18n.catalogue(language) if key.startswith(families)]
        assert len(keys) > 200, (language, len(keys))


def test_nothing_in_the_catalogue_keeps_a_french_word_in_another_language() -> None:
    """Un mot de gabarit français resté dans une phrase d'une autre langue (``rien n'a été``, ``l'opérateur``) est une traduction oubliée."""
    leaks: dict[str, list[str]] = {}
    marks = ("rien n'a été", "l'opérateur", "le serveur", "le profil", "n'est pas", "ce geste", "la page", "le navigateur", "votre ", "vous ")
    for language in ("en", "de", "es", "zh"):
        for key, phrase in i18n.catalogue(language).items():
            if any(mark in phrase for mark in marks) and not key.startswith(("usage_",)):
                leaks.setdefault(language, []).append(key)
    assert leaks == {}, leaks


@pytest.mark.parametrize("language", LANGUAGES)
async def test_the_progress_message_of_a_wait_is_said_in_the_language(language: str) -> None:
    said: list[str] = []

    async def report_progress(progress: float, total: float | None, message: str) -> None:
        said.append(message)

    context = SimpleNamespace(request_context=SimpleNamespace(meta=SimpleNamespace(progressToken="t")), report_progress=report_progress)
    i18n.use(language)
    reporter = server_module._progress_reporter(context)  # type: ignore[arg-type]
    assert reporter is not None
    await reporter(12.4)
    assert said == [i18n.text("progress_waiting", language, seconds="12")]
