"""Agir sans faux refus : un refus dit sa vraie cause, sur le navigateur simulé.

Quatre faits mesurés sur un navigateur jetable, chacun rejoué ici sans fenêtre :
- un onglet passé derrière par l'ouverture d'un autre ne se peint pas : la pression d'un clic n'y est jamais retenue
  (``:active``) et la molette n'y reçoit jamais de réponse ;
- une page qui réagit à la touche Entrée en donnant le focus ailleurs voit le relâchement de la touche annulé par la
  garde de saisie : la touche est arrivée sur la cible, la page a réagi ;
- ``scroll`` accepte ``intent`` comme les autres outils.
"""

from __future__ import annotations

import pytest
from fixtures.page_model import Page, button
from test_actions import Bench, backend_of, bench, mark_of, neutral_page, refused  # noqa: F401 - fixture

from mcp_server_diwall_browser import actions
from mcp_server_diwall_browser.output import ToolError


async def test_a_click_in_a_background_tab_goes_through_because_the_guard_holds_the_page_visible(bench: Bench) -> None:
    tab, snapshot = await bench.show(Page("Page", [button("Go", (100, 100, 120, 30))]))
    bench.browser.hidden.add(tab.target_id)
    await bench.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Go"))
    assert len(bench.browser.clicks) == 1


async def test_a_covered_button_in_a_background_tab_says_what_covers_it_not_the_tab(bench: Bench) -> None:
    page = Page("Page", [button("Go", (100, 100, 120, 30)), button("Cover", (90, 90, 150, 50))])
    tab, snapshot = await bench.show(page)
    bench.browser.hidden.add(tab.target_id)
    error = await refused("element_obscured", bench.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Go")))
    assert error.extra_server["cause"] == "covered"
    assert "tab_in_background" not in str(error.extra_server)


async def test_a_click_in_a_background_tab_the_browser_does_not_hold_visible_says_the_tab_is_in_the_background(bench: Bench) -> None:
    tab, snapshot = await bench.show(Page("Page", [button("Go", (100, 100, 120, 30))]))
    bench.browser.hidden.add(tab.target_id)
    bench.browser.emulation_effective = False
    error = await refused("element_obscured", bench.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Go")))
    assert error.extra_server["cause"] == "tab_in_background"
    assert "premier plan" in error.message and "open_tab" in error.message
    assert bench.browser.clicks == []


async def test_a_click_refused_in_a_visible_tab_says_what_covers_it(bench: Bench) -> None:
    page = Page("Page", [button("Go", (100, 100, 120, 30)), button("Cover", (90, 90, 150, 50))])
    tab, snapshot = await bench.show(page)
    error = await refused("element_obscured", bench.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Go")))
    assert error.extra_server["cause"] == "covered" and error.extra_server["touched"]["tag"] == "button"
    assert "tab_in_background" not in str(error.extra_server)


async def test_a_key_that_reached_the_target_and_made_the_page_change_is_not_reported_as_cancelled(bench: Bench) -> None:
    tab, snapshot = await bench.show(neutral_page())
    send = backend_of(snapshot, "Envoyer")
    # La page réagit à la touche : le focus quitte la cible juste après que la touche l'a atteinte.
    bench.browser.on_key = lambda target_id, focused, params: bench.browser.focus.__setitem__(target_id, send)
    outcome = await bench.actions.press_key(tab.tab_id, "Enter", snapshot_id=snapshot.snapshot_id, mark=mark_of(snapshot, "Pseudonyme"))
    notices = outcome.server["notices"]
    assert any(notice.startswith("page_changed_after_key") for notice in notices), notices
    assert bench.browser.input_guards == {}


async def test_a_key_sent_to_another_element_is_still_refused(bench: Bench) -> None:
    tab, snapshot = await bench.show(neutral_page())
    send = backend_of(snapshot, "Envoyer")
    bench.browser.before_input = lambda target_id: bench.browser.focus.__setitem__(target_id, send)
    await refused("element_obscured", bench.actions.press_key(tab.tab_id, "Enter", snapshot_id=snapshot.snapshot_id, mark=mark_of(snapshot, "Pseudonyme")))


async def test_scroll_in_a_background_tab_succeeds_without_the_wheel(bench: Bench) -> None:
    page = Page("Page", [button("Go", (100, 100, 120, 30))], content_size=(1000, 4000))
    tab, _snapshot = await bench.show(page)
    bench.browser.hidden.add(tab.target_id)
    before = page.viewport[1]
    outcome = await bench.actions.scroll(tab.tab_id, dy=400)
    assert page.viewport[1] == before + 400
    assert not any(params["type"] == "mouseWheel" for _, params in bench.browser.mouse), bench.browser.mouse
    assert "tab_in_background" in " ".join(outcome.server["notices"])
    await bench.actions.scroll(tab.tab_id, to="bottom")
    assert page.viewport[1] == 4000 - page.viewport[3]


async def test_scroll_in_a_visible_tab_still_uses_the_wheel(bench: Bench) -> None:
    page = Page("Page", [button("Go", (100, 100, 120, 30))], content_size=(1000, 4000))
    tab, _snapshot = await bench.show(page)
    await bench.actions.scroll(tab.tab_id, dy=400)
    assert any(params["type"] == "mouseWheel" for _, params in bench.browser.mouse)


async def test_scroll_in_a_visible_tab_that_ignores_the_wheel_moves_without_it(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(actions, "WHEEL_ANSWER_S", 0.2)
    page = Page("Page", [button("Go", (100, 100, 120, 30))], content_size=(1000, 4000))
    tab, _snapshot = await bench.show(page)
    bench.browser.silent_wheel = True
    before = page.viewport[1]
    outcome = await bench.actions.scroll(tab.tab_id, dy=400)
    assert page.viewport[1] == before + 400
    assert "wheel_unanswered" in " ".join(outcome.server["notices"])
    await bench.actions.scroll(tab.tab_id, to="bottom")
    assert page.viewport[1] == 4000 - page.viewport[3]


async def test_scroll_takes_an_intent(bench: Bench) -> None:
    page = Page("Page", [button("Go", (100, 100, 120, 30))], content_size=(1000, 4000))
    tab, _snapshot = await bench.show(page)
    outcome = await bench.actions.scroll(tab.tab_id, dy=100, intent="lire la suite de la liste")
    assert outcome.server["action"] == "scroll"


def test_the_scroll_tool_accepts_an_intent() -> None:
    from mcp_server_diwall_browser.tools.scroll import Arguments

    arguments = Arguments(tab_id="t", dy=10, intent="why")
    assert arguments.intent == "why"
    with pytest.raises(ValueError):
        Arguments(tab_id="t", dy=10, bogus="x")  # type: ignore[call-arg]


async def test_observe_notes_that_the_tab_is_in_the_background(bench: Bench) -> None:
    tab, _snapshot = await bench.show(neutral_page())
    bench.browser.hidden.add(tab.target_id)
    observation = await bench.perception.observe(tab, image=False)
    assert any(notice.startswith("tab_in_background") for notice in observation.server.get("notices", [])), observation.server


async def test_the_background_notice_is_said_in_full_once_per_tab_then_in_one_line(bench: Bench) -> None:
    first_tab, _snapshot = await bench.show(neutral_page())
    bench.browser.hidden.add(first_tab.target_id)

    async def notice(tab) -> str:  # noqa: ANN001
        observation = await bench.perception.observe(tab, image=False)
        return next(n for n in observation.server["notices"] if n.startswith("tab_in_background"))

    full, short, again = await notice(first_tab), await notice(first_tab), await notice(first_tab)
    assert short == again and len(short) < len(full) / 3
    other_tab, _snapshot = await bench.show(neutral_page())
    bench.browser.hidden.add(other_tab.target_id)
    assert await notice(other_tab) == full


async def test_observe_does_not_note_a_visible_tab(bench: Bench) -> None:
    tab, _snapshot = await bench.show(neutral_page())
    observation = await bench.perception.observe(tab, image=False)
    assert not any(notice.startswith("tab_in_background") for notice in observation.server.get("notices", []))


def test_a_refusal_is_a_tool_error_with_a_cause() -> None:
    assert ToolError("element_obscured", "x", extra_server={"cause": "covered"}).extra_server == {"cause": "covered"}


async def test_observe_tries_once_more_after_a_passing_unreachable_read(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    from mcp_server_diwall_browser.perception import Perception

    tab, _snapshot = await bench.show(neutral_page())
    real = Perception._read
    calls: list[int] = []

    async def flaky(self: Perception, *args: object, **kwargs: object) -> object:
        calls.append(1)
        if len(calls) == 1:
            raise ToolError("browser_unreachable", "le navigateur n'a pas répondu dans le délai")
        return await real(self, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(Perception, "_read", flaky)
    observation = await bench.perception.observe(tab, image=False)
    assert observation.snapshot is not None and len(calls) == 2


async def test_observe_tries_only_once_more(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    from mcp_server_diwall_browser.perception import Perception

    tab, _snapshot = await bench.show(neutral_page())
    calls: list[int] = []

    async def always(self: Perception, *args: object, **kwargs: object) -> object:
        calls.append(1)
        raise ToolError("browser_unreachable", "le navigateur n'a pas répondu dans le délai")

    monkeypatch.setattr(Perception, "_read", always)
    with pytest.raises(ToolError) as caught:
        await bench.perception.observe(tab, image=False)
    assert caught.value.code == "browser_unreachable" and len(calls) == 2
