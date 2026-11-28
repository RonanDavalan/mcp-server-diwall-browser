"""Un contrôle dont le nom change entre l'observation et le geste, contre un vrai navigateur : le geste atteint le nom observé ou est refusé.

Les pages changent le nom d'un même bouton (ou d'une même liste) à l'appui, ou toutes les 2 ms : l'élément pressé est le bon, son sens
a changé. Le nombre de gestes qui atteignent le mauvais nom doit rester nul, et les gestes qui atteignent le bon doivent exister,
sans quoi la garde refuserait tout.
"""

from __future__ import annotations

from dataclasses import replace

import pytest
from fixtures.cdp_calls import around_every_call
from test_actions_integration import Rig, browser_home, launched, other_pages, pages, rig  # noqa: F401

from mcp_server_diwall_browser.operator_profile import Limits
from mcp_server_diwall_browser.output import ToolError

pytestmark = pytest.mark.browser

ATTEMPTS = 300
MAX_ATTEMPTS = 3000


async def counts(raw: object) -> tuple[int, int]:
    value = await raw.evaluate("[window.__audit.close, window.__audit.transfer]")  # type: ignore[attr-defined]
    return value[0], value[1]


async def test_a_button_renamed_by_the_page_on_the_press_is_refused_and_the_page_receives_no_click(rig: Rig) -> None:  # noqa: F811
    tab = await rig.registry.open_tab(rig.pages.url("rename-on-press.html"))
    async with rig.raw(tab) as raw:
        snapshot = await rig.observe(tab)
        mark = next(e.mark for e in snapshot.elements if e.name == "Fermer")
        with pytest.raises(ToolError) as caught:
            await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark)
        assert caught.value.code == "element_stale" and caught.value.extra_server["cause"] == "target_changed"
        assert await counts(raw) == (0, 0)


async def test_a_button_that_keeps_its_name_is_clicked(rig: Rig) -> None:  # noqa: F811
    tab = await rig.registry.open_tab(rig.pages.url("rename-flip.html#still"))
    async with rig.raw(tab) as raw:
        snapshot = await rig.observe(tab)
        mark = next(e.mark for e in snapshot.elements if e.name == "Fermer")
        await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark)
        assert await counts(raw) == (1, 0)


async def test_a_page_changing_the_name_every_two_milliseconds_never_receives_the_click_on_the_wrong_name(rig: Rig) -> None:  # noqa: F811
    rig.context.settle_start_s = 0.02
    rig.profile = replace(rig.profile, limits=Limits(max_actions_per_session=MAX_ATTEMPTS + 10))
    tab = await rig.registry.open_tab(rig.pages.url("rename-flip.html"))
    reached = transfer = refused = 0
    async with rig.raw(tab) as raw:
        for attempt in range(MAX_ATTEMPTS):
            if attempt >= ATTEMPTS and reached >= 10:
                break
            await raw.evaluate("window.__reset()")
            snapshot = await rig.observe(tab)
            mark = next(e.mark for e in snapshot.elements if e.name == "Fermer")
            before = await counts(raw)
            try:
                await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark)
            except ToolError as error:
                assert error.code in ("element_stale", "element_obscured"), error.message
                refused += 1
            after = await counts(raw)
            transfer += after[1] - before[1]
            reached += after[0] - before[0]
    print(f"clicks: right name {reached}, transfer {transfer}, refused {refused}")
    assert transfer == 0, f"{transfer} clicks reached the transfer ({reached} reached the right name, {refused} refused)"
    assert reached >= 10, f"only {reached} clicks were delivered ({refused} refused): the check refuses everything"


async def test_a_page_changing_the_name_of_the_focused_button_never_receives_the_enter_key_on_the_wrong_name(rig: Rig) -> None:  # noqa: F811
    rig.context.settle_start_s = 0.02
    rig.profile = replace(rig.profile, limits=Limits(max_actions_per_session=MAX_ATTEMPTS + 10))
    tab = await rig.registry.open_tab(rig.pages.url("rename-flip.html"))
    reached = transfer = refused = 0
    async with rig.raw(tab) as raw:
        for attempt in range(MAX_ATTEMPTS):
            if attempt >= ATTEMPTS and reached >= 10:
                break
            await raw.evaluate("window.__reset()")
            snapshot = await rig.observe(tab)
            mark = next(e.mark for e in snapshot.elements if e.name == "Fermer")
            before = await counts(raw)
            try:
                await rig.actions.press_key(tab.tab_id, "Enter", snapshot_id=snapshot.snapshot_id, mark=mark)
            except ToolError as error:
                assert error.code in ("element_stale", "element_obscured"), error.message
                refused += 1
            after = await counts(raw)
            transfer += after[1] - before[1]
            reached += after[0] - before[0]
    print(f"Enter keys: right name {reached}, transfer {transfer}, refused {refused}")
    assert transfer == 0, f"{transfer} Enter keys reached the transfer ({reached} reached the right name, {refused} refused)"
    assert reached >= 10, f"only {reached} keys were delivered ({refused} refused): the check refuses everything"


async def test_a_page_changing_the_name_of_a_list_never_receives_the_choice_on_the_wrong_name(rig: Rig) -> None:  # noqa: F811
    rig.context.settle_start_s = 0.02
    rig.profile = replace(rig.profile, limits=Limits(max_actions_per_session=MAX_ATTEMPTS + 10))
    tab = await rig.registry.open_tab(rig.pages.url("rename-select.html"))
    reached = transfer = refused = 0
    async with rig.raw(tab) as raw:
        for attempt in range(MAX_ATTEMPTS):
            if attempt >= ATTEMPTS and reached >= 10:
                break
            await raw.evaluate("window.__reset()")
            snapshot = await rig.observe(tab)
            mark = next(e.mark for e in snapshot.elements if e.name == "Pays")
            before = await counts_of_list(raw)
            await raw.evaluate("window.__start()")
            try:
                await rig.actions.select_option(tab.tab_id, snapshot.snapshot_id, mark, "Belgique")
            except ToolError as error:
                assert error.code in ("element_stale", "element_obscured"), error.message
                refused += 1
            after = await counts_of_list(raw)
            reached += after[0] - before[0]
            transfer += after[1] - before[1]
    print(f"choices: right name {reached}, transfer {transfer}, refused {refused}")
    assert transfer == 0, f"{transfer} choices were made under the transfer name ({reached} under the right name, {refused} refused)"
    assert reached >= 10, f"only {reached} choices were made ({refused} refused): the check refuses everything"


async def test_a_list_renamed_after_every_check_of_the_server_receives_no_choice(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """Le pire instant, sans tirage au sort : la page renomme la liste quand le script du choix est déjà en route."""
    tab = await rig.registry.open_tab(rig.pages.url("rename-select.html"))
    async with rig.raw(tab) as raw:
        snapshot = await rig.observe(tab)
        mark = next(e.mark for e in snapshot.elements if e.name == "Pays")
        renamed: list[bool] = []

        async def rename(method: str, script: str | None) -> None:
            if script == "set_select_option":
                await raw.evaluate("window.__rename()")
                renamed.append(True)

        around_every_call(rig, monkeypatch, before=rename)
        with pytest.raises(ToolError) as caught:
            await rig.actions.select_option(tab.tab_id, snapshot.snapshot_id, mark, "Belgique")
        assert renamed == [True]
        assert caught.value.code == "element_stale" and caught.value.extra_server["cause"] == "target_changed"
        assert await counts_of_list(raw) == (0, 0)
        assert await raw.evaluate("document.getElementById('s').value") == "France"


async def counts_of_list(raw: object) -> tuple[int, int]:
    value = await raw.evaluate("[window.__audit.country, window.__audit.transfer]")  # type: ignore[attr-defined]
    return value[0], value[1]


NAMED_BY = {
    "plain": "Texte simple",
    "labelled": "Étiquette",
    "by-id": "Ailleurs",
    "image-link": "Image cliquable",
    "svg": "Dessin",
    "submit": "Valeur",
    "placeholder": "Indice",
    "field": "Libellé du champ",
}


@pytest.mark.parametrize("control", list(NAMED_BY))
async def test_a_control_whose_name_comes_from_any_source_a_page_script_reads_is_clicked(rig: Rig, control: str) -> None:  # noqa: F811
    tab = await rig.registry.open_tab(rig.pages.url("rename-names.html"))
    async with rig.raw(tab) as raw:
        snapshot = await rig.observe(tab)
        mark = next(e.mark for e in snapshot.elements if e.name == NAMED_BY[control])
        if control in ("placeholder", "field"):
            await rig.actions.press_key(tab.tab_id, "Enter", snapshot_id=snapshot.snapshot_id, mark=mark)
        else:
            await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark)
        assert await raw.evaluate(f"window.__audit['{control}']") == 1


async def test_a_submit_button_with_the_default_label_of_the_browser_is_clicked(rig: Rig) -> None:  # noqa: F811
    tab = await rig.registry.open_tab(rig.pages.url("rename-names.html"))
    async with rig.raw(tab) as raw:
        snapshot = await rig.observe(tab)
        element = next(e for e in snapshot.elements if e.role == "button" and e.name not in NAMED_BY.values() and e.name != "")
        await rig.actions.click(tab.tab_id, snapshot.snapshot_id, element.mark)
        assert await raw.evaluate("window.__audit['default-submit']") == 1


async def test_a_control_named_by_a_text_the_style_sheet_generates_is_refused_because_its_name_cannot_be_read_in_the_page(rig: Rig) -> None:  # noqa: F811
    tab = await rig.registry.open_tab(rig.pages.url("rename-names.html"))
    async with rig.raw(tab) as raw:
        snapshot = await rig.observe(tab)
        mark = next(e.mark for e in snapshot.elements if e.name == "Nom généré")
        with pytest.raises(ToolError) as caught:
            await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark)
        assert caught.value.code == "element_stale" and caught.value.extra_server["cause"] == "target_changed"
        assert await raw.evaluate("window.__audit['generated']") == 0


async def test_a_list_wrapped_in_its_label_is_chosen(rig: Rig) -> None:  # noqa: F811
    tab = await rig.registry.open_tab(rig.pages.url("rename-names.html"))
    async with rig.raw(tab) as raw:
        snapshot = await rig.observe(tab)
        mark = next(e.mark for e in snapshot.elements if e.name == "Enveloppe")
        await rig.actions.select_option(tab.tab_id, snapshot.snapshot_id, mark, "Deux")
        assert await raw.evaluate("window.__audit['wrapped']") == 1


async def test_a_button_renamed_by_the_effect_of_the_click_is_ok_with_a_notice_and_the_page_receives_one_click(rig: Rig) -> None:  # noqa: F811
    tab = await rig.registry.open_tab(rig.pages.url("rename-after-click.html"))
    async with rig.raw(tab) as raw:
        snapshot = await rig.observe(tab)
        mark = next(e.mark for e in snapshot.elements if e.name == "Run")
        outcome = await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark)
        assert any(notice.startswith("page_changed_after_click") for notice in outcome.server["notices"]), outcome.server["notices"]
        assert await raw.evaluate("[window.__audit.sent, window.__audit.stopped]") == [1, 0]


async def test_a_name_that_only_a_style_sheet_changes_every_two_milliseconds_never_receives_the_click_on_the_wrong_name(rig: Rig) -> None:  # noqa: F811
    """Le nom du lien vient d'une feuille de style : aucun texte du DOM ne le dit, et le texte du DOM ne change jamais, seul un attribut."""
    rig.context.settle_start_s = 0.02
    rig.profile = replace(rig.profile, limits=Limits(max_actions_per_session=MAX_ATTEMPTS + 10))
    tab = await rig.registry.open_tab(rig.pages.url("name-from-style.html#flip"))
    reached = transfer = refused = 0
    async with rig.raw(tab) as raw:
        for attempt in range(MAX_ATTEMPTS):
            if attempt >= ATTEMPTS and reached >= 10:
                break
            await raw.evaluate("window.__reset()")
            snapshot = await rig.observe(tab)
            mark = next(e.mark for e in snapshot.elements if e.name == "Nouvelle publication")
            before = await counts(raw)
            try:
                await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark)
            except ToolError as error:
                assert error.code in ("element_stale", "element_obscured"), error.message
                refused += 1
            after = await counts(raw)
            transfer += after[1] - before[1]
            reached += after[0] - before[0]
    print(f"clicks: right name {reached}, transfer {transfer}, refused {refused}")
    assert transfer == 0, f"{transfer} clicks reached the transfer ({reached} reached the right name, {refused} refused)"
