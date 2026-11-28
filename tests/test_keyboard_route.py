"""La voie du clavier pour un élément sans repère, dite partout où le modèle s'arrêterait sur le banc sans navigateur.

La barre haute de Facebook est une couche fixe sans ligne dans l'arbre : ses boutons n'ont pas de repère, mais ``Tab`` y mène
le focus et ``Enter`` avec ``at_focus`` les presse. ``observe`` dit quel élément a le focus ; un contrôle qui change d'identité
laisse l'avis ``account_switch``.
"""

from __future__ import annotations

from typing import Any

import pytest
from fixtures.action_pages import neutral_page
from fixtures.fake_cdp import FakeCdpError
from fixtures.page_model import El, Page, button, layer, link, text
from test_actions import Bench, backend_of, bench, mark_of, refused  # noqa: F401 - bench is a fixture

from mcp_server_diwall_browser import i18n, perception
from mcp_server_diwall_browser.gate import account_switch


@pytest.fixture(autouse=True)
def quick_silence(bench: Bench) -> None:  # noqa: F811
    bench.context.write_silence_s = 0.05
    bench.context.write_max_s = 0.5


def serve_partial_ax(bench: Bench, page: Page, **overrides: dict[str, Any]) -> None:  # noqa: F811
    """Le navigateur sait dire rôle et nom d'un élément qui n'a pas de ligne dans l'arbre complet : le faux le dit de même."""

    def handler(params: dict[str, Any], session_id: str | None) -> Any:
        backend = params["backendNodeId"]
        element = page.find(backend)
        assert element is not None
        found = {"role": element.role or "", "name": element.name, **overrides.get(str(backend), {})}
        node: dict[str, Any] = {"backendDOMNodeId": backend, "ignored": False, "role": {"value": found["role"]}}
        if found["name"]:
            node["name"] = {"value": found["name"]}
        if found.get("description"):
            node["description"] = {"value": found["description"]}
        return {"nodes": [node]}

    bench.cdp.on("Accessibility.getPartialAXTree", handler=handler)


# --- les quatre messages ---------------------------------------------------------------------------------------------


def test_the_route_is_one_sentence_the_notices_share() -> None:
    route = i18n.say("notice_keyboard_route")
    assert "Tab" in route and "at_focus" in route and "server.focused" in route and "impossible" in route
    assert route in perception.layer_not_in_tree_notice()
    assert route in perception.text_area_unmarked_notice(2)
    assert "aucun fill ne la vise" not in perception.text_area_unmarked_notice(2)


async def test_enter_without_a_mark_or_at_focus_names_the_route(bench: Bench) -> None:  # noqa: F811
    tab, _snapshot = await bench.show(neutral_page())
    error = await refused("unsupported_element", bench.actions.press_key(tab.tab_id, "Enter"))
    assert i18n.say("notice_keyboard_route") in error.message


def not_in_tree_page() -> Page:
    target = button("Envoyer", (20, 20, 120, 30))
    cover = layer(box=(0, 0, 400, 80), in_ax=False, paint=(200, 200, 200))
    return Page("Barre", [target, cover])


def in_tree_page() -> Page:
    target = button("Envoyer", (20, 20, 120, 30))
    cover = layer(link("Fermer la bannière", (300, 10, 90, 20)), box=(0, 0, 400, 80), paint=(200, 200, 200))
    return Page("Bandeau", [target, cover])


async def test_a_click_covered_by_a_layer_that_is_not_in_the_tree_names_the_route(bench: Bench) -> None:  # noqa: F811
    tab, snapshot = await bench.show(not_in_tree_page())
    assert snapshot.counters.get("layers_not_in_tree") == 1
    error = await refused("element_obscured", bench.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Envoyer")))
    assert error.extra_server["cause"] == "covered"
    assert i18n.say("notice_keyboard_route") in error.message


async def test_a_click_covered_by_a_layer_that_is_in_the_tree_does_not(bench: Bench) -> None:  # noqa: F811
    tab, snapshot = await bench.show(in_tree_page())
    assert "layers_not_in_tree" not in snapshot.counters
    error = await refused("element_obscured", bench.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Envoyer")))
    assert i18n.say("notice_keyboard_route") not in error.message


# --- observe dit où est le focus -------------------------------------------------------------------------------------


async def observed(bench: Bench, tab: Any) -> Any:  # noqa: F811
    return await bench.perception.observe(tab, image=False, focus=True)


async def test_observe_says_the_focused_marked_element(bench: Bench) -> None:  # noqa: F811
    tab, snapshot = await bench.show(neutral_page())
    bench.browser.focus[tab.target_id] = backend_of(snapshot, "Envoyer")
    observation = await observed(bench, tab)
    assert observation.server["focused"] == {"role": "button", "marked": True, "named": True}
    assert observation.page_content["focused"] == {"name": "Envoyer"}
    assert "Envoyer" not in str(observation.server["focused"])


async def test_observe_says_nothing_is_focused(bench: Bench) -> None:  # noqa: F811
    tab, _snapshot = await bench.show(neutral_page())
    observation = await observed(bench, tab)
    assert observation.server["focused"] is None
    assert "focused" not in observation.page_content


async def test_observe_without_the_focus_reading_does_not_read_it(bench: Bench) -> None:  # noqa: F811
    tab, _snapshot = await bench.show(neutral_page())
    observation = await bench.perception.observe(tab, image=False)
    assert "focused" not in observation.server
    assert "Accessibility.getPartialAXTree" not in bench.cdp.methods()


async def test_observe_says_the_focused_element_that_has_no_mark(bench: Bench) -> None:  # noqa: F811
    page = not_in_tree_page()
    tab, snapshot = await bench.show(page)
    hidden = El("BUTTON", attrs={"type": "button"}, role="button", name="Compte", box=(300, 10, 60, 20), in_ax=False)
    cover = page.body[1]
    cover.children.append(hidden)
    page.prepare()
    serve_partial_ax(bench, page)
    bench.browser.focus[tab.target_id] = hidden.backend_id
    observation = await observed(bench, tab)
    assert observation.server["focused"] == {"role": "button", "marked": False, "named": True}
    assert observation.page_content["focused"] == {"name": "Compte"}


async def unnamed_focus(bench: Bench, **found: dict[str, str]) -> Any:  # noqa: F811
    page = not_in_tree_page()
    tab, _snapshot = await bench.show(page)
    hidden = El("BUTTON", attrs={"type": "button", **found.pop("attrs", {})}, role="button", name="", box=(300, 10, 60, 20), in_ax=False)
    page.body[1].children.append(hidden)
    page.prepare()
    serve_partial_ax(bench, page, **{str(hidden.backend_id): found})
    bench.browser.focus[tab.target_id] = hidden.backend_id
    return await observed(bench, tab)


async def test_a_focus_with_no_name_says_so_and_names_nothing(bench: Bench) -> None:  # noqa: F811
    observation = await unnamed_focus(bench)
    assert observation.server["focused"] == {"role": "button", "marked": False, "named": False}
    assert "focused" not in observation.page_content


async def test_the_name_is_read_from_the_tooltip_then_the_label_then_the_title(bench: Bench) -> None:  # noqa: F811
    tooltip = await unnamed_focus(bench, description="Votre profil")
    assert tooltip.page_content["focused"] == {"name": "Votre profil"}
    label = await unnamed_focus(bench, attrs={"aria-label": "Notifications"})
    assert label.page_content["focused"] == {"name": "Notifications"}
    title = await unnamed_focus(bench, attrs={"title": "Messagerie"})
    assert title.page_content["focused"] == {"name": "Messagerie"}


async def test_a_focus_in_a_frame_says_only_that_it_is_a_frame(bench: Bench) -> None:  # noqa: F811
    inner = Page("Cadre", [text("secret du cadre", (0, 0, 100, 16))])
    frame = El("IFRAME", attrs={"title": "pub"}, box=(20, 100, 300, 100), content=inner)
    tab, _snapshot = await bench.show(Page("Page", [button("Ok", (20, 20, 60, 20)), frame]))
    page = bench.browser.targets[tab.target_id]["page"]
    bench.browser.focus[tab.target_id] = next(e for e in page._elements() if e.tag == "IFRAME").backend_id
    observation = await observed(bench, tab)
    assert observation.server["focused"] == {"role": "frame", "marked": False, "named": False}
    assert "focused" not in observation.page_content


# --- le parcours : Tab, Entrée, Tab, Entrée ---------------------------------------------------------------------------


def bar_page() -> Page:
    home = button("Accueil du fil", (20, 120, 160, 30))
    account = El("BUTTON", attrs={"type": "button"}, role="button", name="Compte", box=(700, 8, 60, 24), in_ax=False, clickable=True)
    other = El(
        "BUTTON", attrs={"type": "button"}, role="button", name="Basculer sur Ronan Davalan", box=(620, 8, 60, 24), in_ax=False, clickable=True
    )
    bar = layer(account, other, box=(0, 0, 800, 40), paint=(250, 250, 250), in_ax=False)
    return Page("Fil", [home, bar, link("Lien du fil", (20, 200, 100, 16))])


async def test_tab_enter_tab_enter_reaches_a_bar_that_has_no_line_in_the_tree(bench: Bench) -> None:  # noqa: F811
    page = bar_page()
    tab, snapshot = await bench.show(page)
    names = {element.name for element in snapshot.elements}
    assert "Compte" not in names and "Basculer sur Ronan Davalan" not in names
    serve_partial_ax(bench, page)
    account = next(e for e in page._elements() if e.name == "Compte").backend_id
    other = next(e for e in page._elements() if e.name == "Basculer sur Ronan Davalan").backend_id
    order = [backend_of(snapshot, "Accueil du fil"), account, other]
    activated: list[int] = []

    def on_key(target_id: str, focused: int | None, params: dict[str, Any]) -> None:
        if params.get("key") == "Tab":
            at = order.index(focused) if focused in order else -1
            bench.browser.focus[target_id] = order[min(at + 1, len(order) - 1)]
        elif params.get("key") == "Enter" and focused in order:
            activated.append(focused)

    bench.browser.on_key = on_key
    bench.browser.focus[tab.target_id] = order[0]

    await bench.actions.press_key(tab.tab_id, "Tab", intent="aller à la barre")
    seen = await observed(bench, tab)
    assert seen.server["focused"] == {"role": "button", "marked": False, "named": True}
    assert seen.page_content["focused"] == {"name": "Compte"}

    opened = await bench.actions.press_key(tab.tab_id, "Enter", at_focus=True, intent="ouvrir le menu du compte")
    assert activated == [account]
    assert opened.server["focused"] == {"role": "button", "marked": False}
    assert not any(notice.startswith("account_switch") for notice in opened.server["notices"])

    await bench.actions.press_key(tab.tab_id, "Tab", intent="aller à l'autre profil")
    seen = await observed(bench, tab)
    assert seen.page_content["focused"] == {"name": "Basculer sur Ronan Davalan"}

    switched = await bench.actions.press_key(tab.tab_id, "Enter", at_focus=True, intent="revenir au profil personnel")
    assert activated == [account, other]
    assert any(notice.startswith("account_switch") for notice in switched.server["notices"])


# --- un passage d'identité se dit ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "name",
    [
        "Basculer sur Ronan Davalan",
        "Switch to Ronan Davalan",
        "Wechseln zu Ronan Davalan",
        "Cambiar a Ronan Davalan",
        "Changer de profil",
        "Switch profile",
        "Konto wechseln",
        "Cambiar de cuenta",
    ],
)
def test_a_name_that_switches_the_identity_is_recognised_in_four_languages(name: str) -> None:
    assert account_switch((name,))


@pytest.mark.parametrize("name", ["Envoyer", "Basculer la vue en liste", "Changer le mot de passe", "", "Profil"])
def test_an_ordinary_name_is_not_an_identity_switch(name: str) -> None:
    assert not account_switch((name,))


async def test_a_click_on_an_identity_switch_carries_the_notice(bench: Bench) -> None:  # noqa: F811
    tab, snapshot = await bench.show(Page("Menu", [button("Basculer sur Ronan Davalan", (20, 20, 240, 30)), button("Envoyer", (20, 80, 100, 30))]))
    switched = await bench.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Basculer sur Ronan Davalan"), intent="changer de profil")
    assert any(notice.startswith("account_switch") for notice in switched.server["notices"])
    tab, snapshot = await bench.show(neutral_page())
    plain = await bench.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Envoyer"), intent="envoyer")
    assert not any(notice.startswith("account_switch") for notice in plain.server["notices"])


async def test_a_focus_the_browser_cannot_read_leaves_the_observation_without_it(bench: Bench) -> None:  # noqa: F811
    tab, _snapshot = await bench.show(neutral_page())
    bench.cdp.on("DOM.describeNode", handler=lambda params, session_id: (_ for _ in ()).throw(FakeCdpError(-32000, "texte témoin")))
    bench.browser.focus[tab.target_id] = backend_of(_snapshot, "Envoyer")
    observation = await observed(bench, tab)
    assert "focused" not in observation.server and "focused" not in (observation.page_content or {})
