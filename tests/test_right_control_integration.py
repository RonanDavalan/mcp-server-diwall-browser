"""Ce que la page change sous le geste sans changer le contrôle : le geste passe ; ce qui le change reste refusé.

Contre un vrai navigateur : un nom qui gagne des mots au survol, une invite de champ qui tourne, un libellé projeté dans un
composant, une zone éditable sans rôle. En face, les échanges de nom trompeurs, le contrôle imbriqué apparu sous le pointeur
et le recouvrement dans le même composant ne reçoivent jamais rien.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest
from test_actions_integration import Rig, browser_home, launched, other_pages, pages, rig  # noqa: F401

from mcp_server_diwall_browser.output import ToolError
from mcp_server_diwall_browser.permissions import Permissions

pytestmark = pytest.mark.browser


async def audit(raw: Any, expression: str = "window.__audit") -> Any:
    return await raw.evaluate(expression)


def marked(snapshot: Any, **wanted: str) -> int:
    found = [e.mark for e in snapshot.elements if all(getattr(e, key) == value for key, value in wanted.items())]
    assert len(found) == 1, f"{wanted}: {[(e.role, e.name) for e in snapshot.elements]}"
    return found[0]


def free(rig: Rig) -> None:
    """La navigation libre d'une installation neuve : aucune fenêtre, rien ne demande."""
    rig.profile = replace(rig.profile, permissions=Permissions(mode="bypass"), origin_policy="open")


async def test_an_option_that_gains_words_on_hover_is_clicked(rig: Rig) -> None:  # noqa: F811
    tab, snapshot = await rig.open("hover-name.html#gains")
    await rig.actions.click(tab.tab_id, snapshot.snapshot_id, marked(snapshot, role="option"))
    async with rig.raw(tab) as raw:
        assert await audit(raw, "window.__audit.clicked") == ["Qwen4-Max"]


@pytest.mark.parametrize("page", ["swap", "grows", "label"])
@pytest.mark.parametrize("unrestricted", [False, True])
async def test_a_button_that_changes_its_meaning_on_hover_is_refused(rig: Rig, page: str, unrestricted: bool) -> None:  # noqa: F811
    if unrestricted:
        free(rig)
    tab, snapshot = await rig.open(f"hover-name.html#{page}")
    with pytest.raises(ToolError) as caught:
        await rig.actions.click(tab.tab_id, snapshot.snapshot_id, marked(snapshot, name="Fermer"))
    assert caught.value.code == "element_stale" and caught.value.extra_server["cause"] == "target_changed"
    assert "scroll" in caught.value.message and "observe" in caught.value.message
    async with rig.raw(tab) as raw:
        assert await audit(raw, "window.__audit.clicked") == []


async def test_a_nested_control_that_appears_under_the_pointer_with_its_words_is_refused(rig: Rig) -> None:  # noqa: F811
    tab, snapshot = await rig.open("hover-name.html#pinned")
    with pytest.raises(ToolError) as caught:
        await rig.actions.click(tab.tab_id, snapshot.snapshot_id, marked(snapshot, role="option"))
    assert caught.value.extra_server["cause"] == "target_changed"
    async with rig.raw(tab) as raw:
        assert await audit(raw) == {"clicked": [], "pinned": 0}


async def test_a_field_named_by_its_prompt_is_filled_after_the_prompt_turned(rig: Rig) -> None:  # noqa: F811
    tab, snapshot = await rig.open("rotating-placeholder.html")
    mark = marked(snapshot, name="Posez une question")
    async with rig.raw(tab) as raw:
        await audit(raw, "window.__turn()")
        await rig.actions.fill(tab.tab_id, snapshot.snapshot_id, mark, text="bonjour")
        assert await audit(raw, "document.getElementById('ask').value") == "bonjour"


async def test_a_field_whose_prompt_turns_every_second_is_filled_clicked_and_sent_a_key(rig: Rig) -> None:  # noqa: F811
    tab = await rig.registry.open_tab(rig.pages.url("rotating-placeholder.html#every-second"))
    async with rig.raw(tab) as raw:
        for attempt in range(4):
            snapshot = await rig.observe(tab)
            mark = next(e.mark for e in snapshot.elements if e.tag == "input" and e.bounds.y < 40)
            await audit(raw, "window.__turn()")
            await rig.actions.fill(tab.tab_id, snapshot.snapshot_id, mark, text=f"essai {attempt}")
            assert await audit(raw, "document.getElementById('ask').value") == f"essai {attempt}"
        snapshot = await rig.observe(tab)
        mark = next(e.mark for e in snapshot.elements if e.tag == "input" and e.bounds.y < 40)
        await audit(raw, "window.__turn()")
        await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark)
        snapshot = await rig.observe(tab)
        mark = next(e.mark for e in snapshot.elements if e.tag == "input" and e.bounds.y < 40)
        await audit(raw, "window.__turn()")
        await rig.actions.press_key(tab.tab_id, "Enter", snapshot_id=snapshot.snapshot_id, mark=mark)


async def test_a_prompt_that_turns_between_the_guard_and_the_press_stops_neither_a_click_nor_a_key(rig: Rig) -> None:  # noqa: F811
    """Toutes les 2 ms l'invite change : elle est toujours autre à la pression, le champ ne l'est jamais."""
    tab = await rig.registry.open_tab(rig.pages.url("rotating-placeholder.html#every-moment"))
    async with rig.raw(tab) as raw:
        await audit(raw, "window.__keys = 0; document.getElementById('ask').addEventListener('keydown', () => { window.__keys += 1; })")
        for attempt in range(1, 4):
            await audit(raw, "document.activeElement.blur()")
            snapshot = await rig.observe(tab)
            mark = next(e.mark for e in snapshot.elements if e.tag == "input" and e.bounds.y < 40)
            await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark)
            assert await audit(raw, "document.activeElement.id") == "ask"
            snapshot = await rig.observe(tab)
            mark = next(e.mark for e in snapshot.elements if e.tag == "input" and e.bounds.y < 40)
            await rig.actions.press_key(tab.tab_id, "Enter", snapshot_id=snapshot.snapshot_id, mark=mark)
            assert await audit(raw, "window.__keys") == attempt


@pytest.mark.parametrize(
    ("change", "refused"),
    [
        ("field.placeholder = 'Cherchez un vol'", False),
        ("field.placeholder = ''", False),
        ("field.type = 'password'", True),
        ("field.setAttribute('aria-label', 'Mot de passe')", True),
        ("field.title = 'Mot de passe'", True),
        ("field.setAttribute('role', 'button')", True),
        ("{ const label = document.createElement('label'); label.htmlFor = field.id; label.textContent = 'Mot de passe'; document.body.append(label); }", True),
    ],
)
async def test_only_the_prompt_may_change_under_the_guard_of_a_field_named_by_it(rig: Rig, change: str, refused: bool) -> None:  # noqa: F811
    tab, snapshot = await rig.open("rotating-placeholder.html")
    ref = snapshot.element(marked(snapshot, name="Posez une question"))
    assert ref.name_from_placeholder
    # L'invite tourne avec chaque changement : c'est lui, et non elle, qui doit faire refuser.
    target = await rig.actions._object_or_stale(tab, ref.backend_node_id)
    async with rig.raw(tab) as raw, rig.actions._identity_guard(tab, target, ref.name, ref.icons, prompt=True) as guard:
        await audit(raw, f"(() => {{ const field = document.getElementById('ask'); field.placeholder = 'Résumez un texte'; {change}; }})()")
        assert await guard.changed() is refused


@pytest.mark.parametrize("change", ["window.__secret()", "window.__named_secret()"])
async def test_a_field_that_became_a_password_field_takes_no_text(rig: Rig, change: str) -> None:  # noqa: F811
    tab, snapshot = await rig.open("rotating-placeholder.html")
    mark = marked(snapshot, name="Rechercher un article")
    async with rig.raw(tab) as raw:
        await audit(raw, change)
        with pytest.raises(ToolError) as caught:
            await rig.actions.fill(tab.tab_id, snapshot.snapshot_id, mark, text="bonjour")
        assert caught.value.code in ("element_stale", "sensitive_value_refused")
        assert await audit(raw, "document.getElementById('turns-secret').value") == ""


async def test_an_editable_area_without_a_role_is_filled_by_its_mark(rig: Rig) -> None:  # noqa: F811
    tab, snapshot = await rig.open("editable-no-role.html")
    async with rig.raw(tab) as raw:
        mark = next(e.mark for e in snapshot.elements if e.bounds.height >= 50)
        await rig.actions.fill(tab.tab_id, snapshot.snapshot_id, mark, text="bonjour")
        assert await audit(raw, "document.getElementById('editor').textContent") == "bonjour"


async def test_an_ordinary_area_without_a_role_is_still_not_filled(rig: Rig) -> None:  # noqa: F811
    tab, snapshot = await rig.open("editable-no-role.html")
    with pytest.raises(ToolError) as caught:
        await rig.actions.fill(tab.tab_id, snapshot.snapshot_id, next(e.mark for e in snapshot.elements if e.bounds.height < 50), text="bonjour")
    assert caught.value.code == "unsupported_element"


@pytest.mark.parametrize(
    ("name", "component"),
    [("Simple", "x-simple"), ("Suivant", "x-slot"), ("Valider la saisie", "x-span"), ("Continuer vers la suite", "x-link"), ("Oui", "x-radio"), ("Recevoir la lettre", "x-check")],
)
async def test_a_control_with_a_projected_label_is_clicked(rig: Rig, name: str, component: str) -> None:  # noqa: F811
    tab, snapshot = await rig.open("slotted-labels.html")
    await rig.actions.click(tab.tab_id, snapshot.snapshot_id, marked(snapshot, name=name))
    async with rig.raw(tab) as raw:
        assert await audit(raw) == [component]


@pytest.mark.parametrize(
    ("key", "name", "component"),
    [("Space", "Recevoir la lettre", "x-check"), ("Space", "Oui", "x-radio"), ("Enter", "Suivant", "x-slot"), ("Enter", "Continuer vers la suite", "x-link")],
)
async def test_a_control_with_a_projected_label_takes_its_key(rig: Rig, key: str, name: str, component: str) -> None:  # noqa: F811
    tab, snapshot = await rig.open("slotted-labels.html")
    await rig.actions.press_key(tab.tab_id, key, snapshot_id=snapshot.snapshot_id, mark=marked(snapshot, name=name))
    async with rig.raw(tab) as raw:
        assert await audit(raw) == [component]


@pytest.mark.parametrize("name", ["Recouvert", "Dessous"])
async def test_something_of_the_same_component_that_covers_the_control_is_still_refused(rig: Rig, name: str) -> None:  # noqa: F811
    tab, snapshot = await rig.open("slotted-labels.html")
    with pytest.raises(ToolError) as caught:
        await rig.actions.click(tab.tab_id, snapshot.snapshot_id, marked(snapshot, name=name))
    assert caught.value.code == "element_obscured", caught.value.message
    async with rig.raw(tab) as raw:
        assert await audit(raw) == []


@pytest.mark.parametrize(
    ("name", "reached"), [("\uf15b NIST news article", "news"), ("GitHub", "external"), ("Forge", "inline")]
)
async def test_a_control_named_by_an_icon_is_clicked(rig: Rig, name: str, reached: str) -> None:  # noqa: F811
    tab, snapshot = await rig.open("icon-names.html")
    await rig.actions.click(tab.tab_id, snapshot.snapshot_id, marked(snapshot, name=name))
    async with rig.raw(tab) as raw:
        assert await audit(raw) == [reached]


@pytest.mark.parametrize("change", ["redraw", "worded"])
async def test_an_icon_button_that_changes_at_the_press_is_refused(rig: Rig, change: str) -> None:  # noqa: F811
    tab, snapshot = await rig.open(f"icon-names.html#{change}")
    with pytest.raises(ToolError) as caught:
        await rig.actions.click(tab.tab_id, snapshot.snapshot_id, marked(snapshot, name="GitHub"))
    assert caught.value.extra_server["cause"] == "target_changed"
    async with rig.raw(tab) as raw:
        assert await audit(raw) == []
