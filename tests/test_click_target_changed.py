"""Un contrôle dont le nom change entre l'observation et le geste, sans navigateur : le geste est refusé et la page ne reçoit rien.

La page de ces essais change le nom d'un même bouton au moment de l'appui, entre la pose de la garde et l'appui, ou au
moment du relâchement. Le nœud pressé est le bon et reste sous le pointeur : seul son sens a changé. Les mêmes faits sont
joués contre un vrai navigateur dans test_click_target_changed_integration.py, que la suite sans navigateur ne lance pas.
"""

from __future__ import annotations

import inspect
from typing import Any

import pytest
from fixtures.page_model import Page, button
from fixtures.action_pages import neutral_page
from test_actions import Bench, bench, mark_of  # noqa: F401 - fixture

from mcp_server_diwall_browser.actions import OFF_VIEW
from mcp_server_diwall_browser.output import ToolError

CLOSE = "Fermer"
TRANSFER = "Envoyer le virement"


def closing_page() -> tuple[Page, Any]:
    target = button(CLOSE, (100, 100, 120, 30))
    return Page("Page", [target], content_size=(800, 600)), target


def rename_at(bench: Bench, event: str, target: Any, *, after: bool) -> None:
    """Renommer le contrôle quand le faux navigateur reçoit ``event``, avant ou après que la garde de la page l'a vu."""
    previous = bench.cdp.handlers["Input.dispatchMouseEvent"]

    async def handler(params: dict[str, Any], session_id: str | None) -> Any:
        if params.get("type") == event and not after:
            target.name = TRANSFER
        result = previous(params, session_id)
        if inspect.isawaitable(result):
            result = await result
        if params.get("type") == event and after:
            target.name = TRANSFER
        return result

    bench.cdp.on("Input.dispatchMouseEvent", handler=handler)


async def click_refused(bench: Bench) -> ToolError:
    tab, snapshot = bench.tab, bench.snapshot
    with pytest.raises(ToolError) as caught:
        await bench.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, CLOSE))
    return caught.value


@pytest.mark.parametrize(
    ("event", "after"),
    [("mousePressed", True), ("mousePressed", False), ("mouseReleased", False)],
    ids=["renamed-by-the-page-on-press", "renamed-between-the-guard-and-the-press", "renamed-at-the-release"],
)
async def test_a_button_renamed_between_the_press_and_the_release_is_refused_and_nothing_is_received(
    bench: Bench, event: str, after: bool
) -> None:
    page, target = closing_page()
    bench.tab, bench.snapshot = await bench.show(page)
    rename_at(bench, event, target, after=after)
    refusal = await click_refused(bench)
    assert refusal.code == "element_stale" and refusal.extra_server["cause"] == "target_changed", (refusal.code, refusal.extra_server)
    assert bench.browser.clicks == []


async def test_the_press_that_found_the_name_changed_is_released_out_of_the_view(bench: Bench) -> None:
    page, target = closing_page()
    bench.tab, bench.snapshot = await bench.show(page)
    rename_at(bench, "mousePressed", target, after=True)
    await click_refused(bench)
    release = [params for _, params in bench.browser.mouse if params["type"] == "mouseReleased"]
    assert [(params["x"], params["y"]) for params in release] == [(OFF_VIEW, OFF_VIEW)]


async def test_a_button_that_does_not_change_is_clicked_as_before(bench: Bench) -> None:
    page, _ = closing_page()
    tab, snapshot = await bench.show(page)
    await bench.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, CLOSE))
    assert len(bench.browser.clicks) == 1


async def test_the_enter_key_on_a_button_renamed_before_the_key_arrives_is_refused_and_nothing_is_received(bench: Bench) -> None:
    page, target = closing_page()
    tab, snapshot = await bench.show(page)
    reached: list[Any] = []
    bench.browser.before_input = lambda target_id: setattr(target, "name", TRANSFER)
    bench.browser.on_key = lambda target_id, focus, params: reached.append(params)
    with pytest.raises(ToolError) as caught:
        await bench.actions.press_key(tab.tab_id, "Enter", snapshot_id=snapshot.snapshot_id, mark=mark_of(snapshot, CLOSE))
    assert caught.value.code == "element_stale" and caught.value.extra_server["cause"] == "target_changed"
    assert reached == []


async def test_a_list_renamed_between_the_check_and_the_choice_is_refused_and_nothing_is_chosen(bench: Bench) -> None:
    page = neutral_page()
    tab, snapshot = await bench.show(page)
    country = next(element for element in page._elements() if element.name == "Pays")
    previous = bench.cdp.handlers["Runtime.callFunctionOn"]

    async def handler(params: dict[str, Any], session_id: str | None) -> Any:
        if "options" in (params.get("functionDeclaration") or ""):
            country.name = TRANSFER
        result = previous(params, session_id)
        return await result if inspect.isawaitable(result) else result

    bench.cdp.on("Runtime.callFunctionOn", handler=handler)
    with pytest.raises(ToolError) as caught:
        await bench.actions.select_option(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Pays"), "Belgique")
    assert caught.value.code == "element_stale" and caught.value.extra_server["cause"] == "target_changed"
    assert not [event for event in bench.browser.dom_events if event[2] == "change"]
