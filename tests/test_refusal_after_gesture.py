"""Un refus qui tombe après que le geste a atteint la page : le message dit ce qui a atteint la page et ce qui a été retenu,
jamais « rien n'a été exécuté » ; un refus d'avant le geste le dit toujours."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace

import pytest
from fixtures.action_pages import neutral_page
from test_actions import ORIGIN, Bench, bench, mark_of, refused  # noqa: F401 - bench is a fixture

from mcp_server_diwall_browser import i18n
from mcp_server_diwall_browser.confirm import ConfirmationDecision
from mcp_server_diwall_browser.operator_profile import Permissions

# Ce que chaque langue dit d'un geste dont rien n'est parti : un refus tombé après le geste ne le dit pas.
NOTHING = {
    "en": "nothing was executed",
    "fr": "rien n'a été exécuté",
    "de": "nichts wurde ausgeführt",
    "es": "no se ha ejecutado nada",
    "zh": "没有执行任何内容",
}
REACHED = {
    "en": "the gesture reached the page",
    "fr": "le geste a atteint la page",
    "de": "die Geste hat die Seite erreicht",
    "es": "el gesto llegó a la página",
    "zh": "操作已经到达页面",
}
OUTCOMES = {
    "permission_denied": None,
    "confirmation_denied": ConfirmationDecision.DENIED,
    "confirmation_cancelled": ConfirmationDecision.CANCELLED,
    "confirmation_expired": ConfirmationDecision.EXPIRED,
    "confirmation_unavailable": ConfirmationDecision.UNAVAILABLE,
}


@pytest.fixture(autouse=True)
def quick_silence(bench: Bench) -> Iterator[None]:  # noqa: F811
    bench.context.write_silence_s = 0.05
    bench.context.write_max_s = 0.5
    yield
    i18n.use("en")


def answer(bench: Bench, code: str) -> None:  # noqa: F811
    decision = OUTCOMES[code]
    if decision is None:
        bench.profile = replace(bench.profile, permissions=Permissions(mode="dont_ask"))
    elif decision is ConfirmationDecision.UNAVAILABLE:
        bench.channel.is_available = False
    else:
        bench.channel.decision = decision


@pytest.mark.parametrize("language", sorted(NOTHING))
@pytest.mark.parametrize("code", sorted(OUTCOMES))
async def test_a_refusal_of_what_the_gesture_sends_says_that_the_gesture_reached_the_page(bench: Bench, language: str, code: str) -> None:  # noqa: F811
    async def on_click(target_id: str, hit_id: int) -> None:
        await bench.browser.pause(target_id, "w1", "POST", ORIGIN + "/measure")

    bench.browser.on_click = on_click
    answer(bench, code)
    i18n.use(language)
    tab, snapshot = await bench.show(neutral_page())
    error = await refused(code, bench.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Envoyer"), intent="test"))
    assert NOTHING[language] not in error.message, error.message
    assert REACHED[language] in error.message, error.message
    assert "fail:w1:Aborted" in bench.browser.fetch_log()


@pytest.mark.parametrize("language", sorted(NOTHING))
@pytest.mark.parametrize("code", sorted(OUTCOMES))
async def test_a_refusal_before_the_gesture_still_says_that_nothing_was_executed(bench: Bench, language: str, code: str) -> None:  # noqa: F811
    answer(bench, code)
    i18n.use(language)
    tab, snapshot = await bench.show(neutral_page())
    clicked = bench.actions.click(
        tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Envoyer"), intent="test", intent_category="submit"
    )
    error = await refused(code, clicked)
    assert NOTHING[language] in error.message, error.message
    assert REACHED[language] not in error.message, error.message


def journal_fails_at_the_request_line(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """Le disque refuse la ligne qui précède la fenêtre : le journal ne peut plus s'écrire à partir de ce moment."""
    append = bench.context.journal._append

    def failing(line: bytes) -> None:
        if b'"requested"' in line:
            raise OSError("no space left")
        append(line)

    monkeypatch.setattr(bench.context.journal, "_append", failing)


@pytest.mark.parametrize("language", sorted(NOTHING))
async def test_a_journal_that_fails_after_the_gesture_says_that_the_gesture_reached_the_page(
    bench: Bench, monkeypatch: pytest.MonkeyPatch, language: str  # noqa: F811
) -> None:
    async def on_click(target_id: str, hit_id: int) -> None:
        await bench.browser.pause(target_id, "w1", "POST", ORIGIN + "/measure")

    bench.browser.on_click = on_click
    journal_fails_at_the_request_line(bench, monkeypatch)
    i18n.use(language)
    tab, snapshot = await bench.show(neutral_page())
    error = await refused("journal_unavailable", bench.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Envoyer"), intent="test"))
    assert REACHED[language] in error.message, error.message
    assert NOTHING[language] not in error.message, error.message
    assert "fail:w1:Aborted" in bench.browser.fetch_log()


@pytest.mark.parametrize("language", sorted(NOTHING))
async def test_a_journal_that_fails_before_the_gesture_does_not_say_that_the_page_received_it(
    bench: Bench, monkeypatch: pytest.MonkeyPatch, language: str  # noqa: F811
) -> None:
    journal_fails_at_the_request_line(bench, monkeypatch)
    i18n.use(language)
    tab, snapshot = await bench.show(neutral_page())
    clicked = bench.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Envoyer"), intent="test", intent_category="submit")
    error = await refused("journal_unavailable", clicked)
    assert REACHED[language] not in error.message, error.message
    assert error.message == i18n.say("err_journal_refused"), error.message


def test_the_guide_of_the_model_does_not_promise_that_nothing_reached_the_page_after_a_journal_failure() -> None:
    from mcp_server_diwall_browser import guide

    [line] = [line for line in guide.INSTRUCTIONS.splitlines() if line.startswith("- journal_unavailable:")]
    assert "server.executed true" in line, line
