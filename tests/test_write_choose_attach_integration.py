"""Écrire, choisir, joindre, sur un vrai navigateur : racines d'ombre, vraies touches, élément au focus, survol, champ de fichier caché, téléchargements."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from pathlib import Path

import pytest
from conftest import ROOT_LINE
from test_actions_integration import Rig, browser_home, launched, mark_of, other_pages, pages, rig, until_true  # noqa: F401 - fixtures
from test_upload_integration import CONTENT, depot, files_of  # noqa: F401 - fixtures

from mcp_server_diwall_browser.confirm import ConfirmationDecision
from mcp_server_diwall_browser.evidence import navigate_or_download
from mcp_server_diwall_browser.output import ToolError

pytestmark = pytest.mark.browser


async def evaluate(rig: Rig, tab: object, expression: str) -> object:
    async with rig.raw(tab) as raw:  # type: ignore[arg-type]
        return await raw.evaluate(expression)


# --- racines d'ombre --------------------------------------------------------------------------------


async def test_a_field_in_an_open_shadow_root_receives_the_text(rig: Rig) -> None:
    tab, snapshot = await rig.open("shadow-open.html")
    await rig.actions.fill(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Description du profil"), text="Une phrase de profil")
    assert await evaluate(rig, tab, "document.getElementById('lu-simple').textContent") == "simple : Une phrase de profil"


async def test_a_field_in_a_nested_shadow_root_receives_the_text(rig: Rig) -> None:
    tab, snapshot = await rig.open("shadow-open.html")
    await rig.actions.fill(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Titre imbriqué"), text="Titre")
    assert await evaluate(rig, tab, "document.getElementById('lu-imbrique').textContent") == "imbriqué : Titre"


async def test_a_field_of_a_shadow_root_whose_focus_goes_to_its_neighbour_is_still_refused(rig: Rig) -> None:
    tab, snapshot = await rig.open("shadow-swap.html")
    with pytest.raises(ToolError) as caught:
        await rig.actions.fill(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Premier champ"), text="secret")
    assert caught.value.code == "element_obscured"
    assert await evaluate(rig, tab, "lire('a') + '|' + lire('b')") == "|"


# --- saisie par touches ------------------------------------------------------------------------------


async def test_an_editor_that_arms_on_real_keys_refuses_an_insertion_and_saves_what_is_typed(rig: Rig) -> None:
    tab, snapshot = await rig.open("key-editor.html")
    await rig.actions.fill(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Titre de l'histoire"), text="Mon titre")
    assert await evaluate(rig, tab, "document.getElementById('etat').textContent") == "Something is wrong and we cannot save your story"
    outcome = await rig.actions.fill(
        tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Corps de l'histoire"), text="Un corps\nsur deux lignes", typing="keys"
    )
    assert outcome.typed_marker == "<typed>"
    assert await evaluate(rig, tab, "document.getElementById('etat').textContent") == "Enregistré"
    assert await evaluate(rig, tab, "document.getElementById('corps').innerText") == "Un corps\nsur deux lignes"
    assert await evaluate(rig, tab, "window.recus.includes('Enter')") is False
    assert await evaluate(rig, tab, "document.getElementById('touches').textContent") == "23 touches"


async def test_typing_by_keys_is_refused_beyond_its_ceiling_and_types_nothing(rig: Rig) -> None:
    tab, snapshot = await rig.open("key-editor.html")
    with pytest.raises(ToolError) as caught:
        await rig.actions.fill(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Corps de l'histoire"), text="a" * 2001, typing="keys")
    assert caught.value.code == "unsupported_element"
    assert await evaluate(rig, tab, "document.getElementById('corps').innerText") == ""


async def test_typing_by_keys_refuses_a_sensitive_field(rig: Rig) -> None:
    tab, snapshot = await rig.open("sensitive.html")
    with pytest.raises(ToolError) as caught:
        await rig.actions.fill(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Password"), text="x", typing="keys")
    assert caught.value.code == "sensitive_value_refused"
    assert await evaluate(rig, tab, "window.recus === undefined") is True


async def test_typing_by_keys_in_an_input_goes_through_the_input_events_the_page_listens_to(rig: Rig) -> None:
    tab, snapshot = await rig.open("neutral.html")
    mark = next(element.mark for element in snapshot.elements if element.role == "textbox")
    await rig.actions.fill(tab.tab_id, snapshot.snapshot_id, mark, text="alice", typing="keys")
    assert await evaluate(rig, tab, "document.querySelector('input,textarea').value") == "alice"


# --- l'élément au focus ------------------------------------------------------------------------------


async def focus(rig: Rig, tab: object, selector: str) -> None:
    await evaluate(rig, tab, f"document.querySelector({selector!r}).focus()")


async def test_a_field_without_a_mark_receives_the_text_at_the_focus(rig: Rig) -> None:
    tab, snapshot = await rig.open("focus-unmarked.html")
    assert not any(element.name == "Zone libre" and element.role == "button" for element in snapshot.elements)
    await focus(rig, tab, "#muet")
    outcome = await rig.actions.fill(tab.tab_id, None, None, text="au focus", at_focus=True, intent="écrire")
    assert outcome.server["focused"]["role"] in ("textbox", "")
    assert await evaluate(rig, tab, "document.getElementById('muet').value") == "au focus"
    await focus(rig, tab, "#libre")
    await rig.actions.fill(tab.tab_id, None, None, text="libre", at_focus=True, typing="keys")
    assert await evaluate(rig, tab, "document.getElementById('libre').innerText") == "libre"


async def test_the_focus_in_a_frame_on_a_password_or_on_nothing_is_refused(rig: Rig) -> None:
    tab, _snapshot = await rig.open("focus-unmarked.html")
    await focus(rig, tab, "#cadre")
    await evaluate(rig, tab, "document.getElementById('cadre').contentDocument.getElementById('dedans').focus()")
    for setup, code in (("#cadre", "unsupported_element"), ("#mdp", "sensitive_value_refused"), ("#rien", "unsupported_element")):
        await evaluate(rig, tab, "document.activeElement.blur()")
        if setup == "#rien":
            pass
        else:
            await focus(rig, tab, setup)
        with pytest.raises(ToolError) as caught:
            await rig.actions.fill(tab.tab_id, None, None, text="x", at_focus=True)
        assert caught.value.code == code, (setup, caught.value.message)
    assert await evaluate(rig, tab, "document.getElementById('mdp').value") == ""
    assert await evaluate(rig, tab, "document.getElementById('cadre').contentDocument.getElementById('dedans').value") == ""


async def test_enter_at_the_focus_of_an_unmarked_field_beside_a_card_field_asks_the_operator(rig: Rig) -> None:
    tab, _snapshot = await rig.open("focus-unmarked-card.html")
    await focus(rig, tab, "#muet")
    rig.channel.decision = ConfirmationDecision.DENIED
    with pytest.raises(ToolError) as caught:
        await rig.actions.press_key(tab.tab_id, "Enter", at_focus=True)
    assert caught.value.code == "confirmation_denied"
    assert len(rig.channel.texts) == 1
    assert await evaluate(rig, tab, "document.title") == "Champ sans repère près d'un champ de carte"


async def test_enter_at_the_focus_of_a_field_on_a_page_without_a_card_field_goes_through(rig: Rig) -> None:
    tab, _snapshot = await rig.open("focus-unmarked.html")
    await focus(rig, tab, "#libre")
    outcome = await rig.actions.press_key(tab.tab_id, "Enter", at_focus=True)
    assert outcome.server["focused"]["role"]
    assert rig.channel.texts == []


# --- liste personnalisée et survol -------------------------------------------------------------------


async def test_a_custom_list_is_chosen_by_the_path_the_refusal_names(rig: Rig) -> None:
    tab, snapshot = await rig.open("custom-list.html")
    mark = mark_of(snapshot, "Piste à choisir")
    with pytest.raises(ToolError) as caught:
        await rig.actions.select_option(tab.tab_id, snapshot.snapshot_id, mark, "Main Track")
    assert caught.value.code == "unsupported_element"
    assert "click" in caught.value.message and "press_key" in caught.value.message
    await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark)
    snapshot = await rig.observe(tab)
    [option] = [element.mark for element in snapshot.elements if element.role == "option" and element.name == "Main Track"]
    await rig.actions.click(tab.tab_id, snapshot.snapshot_id, option)
    assert await evaluate(rig, tab, "document.getElementById('rendu').textContent") == "Main Track"


async def test_buttons_drawn_only_on_hover_get_a_mark_after_the_hover_and_a_click_reaches_them(rig: Rig) -> None:
    tab, snapshot = await rig.open("hover-actions.html")
    assert [element.name for element in snapshot.elements if element.role == "button"] == []
    outcome = await rig.actions.scroll(tab.tab_id, mark=mark_of(snapshot, "Tour 1"), snapshot_id=snapshot.snapshot_id, hover=True)
    assert any(notice.startswith("survolé") for notice in outcome.server["notices"])
    after = await rig.observe(tab)
    assert {"Modifier", "Relancer ce tour"} <= {element.name for element in after.elements if element.role == "button"}
    await rig.actions.click(tab.tab_id, after.snapshot_id, mark_of(after, "Relancer ce tour"))
    assert await evaluate(rig, tab, "document.getElementById('resultat').textContent") == "Geste : relancer"


async def test_a_hover_in_a_tab_of_a_site_not_admitted_is_refused(rig: Rig, other_pages: object) -> None:
    tab, snapshot = await rig.open("hover-actions.html")
    rig.profile = replace(rig.profile, allowed_origins=())
    with pytest.raises(ToolError) as caught:
        await rig.actions.scroll(tab.tab_id, mark=mark_of(snapshot, "Tour 1"), snapshot_id=snapshot.snapshot_id, hover=True)
    assert caught.value.code in ("origin_not_allowed", "snapshot_stale")


# --- champ de fichier caché --------------------------------------------------------------------------


async def test_a_hidden_field_receives_the_file_when_the_visible_button_opens_no_chooser(rig: Rig, depot: Path) -> None:
    (depot / "image.png").write_bytes(CONTENT)
    tab, snapshot = await rig.open("upload-image-hidden.html")
    outcome = await rig.actions.upload_file(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Ajouter une image"), "image.png", intent="image")
    assert outcome.gate["confirmation"] == "granted"
    assert len(rig.channel.texts) == 1
    assert any("champ de fichier caché" in notice for notice in outcome.server["notices"])
    assert await files_of(rig, tab, "vrai") == [["image.png", len(CONTENT)]]
    assert await evaluate(rig, tab, "document.getElementById('choisi').textContent") == "Image : image.png"


async def test_two_candidate_fields_are_refused_and_nothing_is_deposited(rig: Rig, depot: Path) -> None:
    (depot / "image.png").write_bytes(CONTENT)
    tab, snapshot = await rig.open("upload-hidden.html")
    with pytest.raises(ToolError) as caught:
        await rig.actions.upload_file(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Plain button"), "image.png")
    assert caught.value.code == "unsupported_element"
    assert "2 champs de fichier" in caught.value.message
    assert await files_of(rig, tab) == [] and await files_of(rig, tab, "file2") == []


async def test_a_disabled_busy_button_without_a_field_says_why(rig: Rig, depot: Path) -> None:
    (depot / "image.png").write_bytes(CONTENT)
    tab, snapshot = await rig.open("upload-blocked.html")
    with pytest.raises(ToolError) as caught:
        await rig.actions.upload_file(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Chargement"), "image.png")
    assert caught.value.code == "unsupported_element"
    assert "désactivé" in caught.value.message and "occupé" in caught.value.message and "aucun champ de fichier" in caught.value.message
    assert len(rig.channel.texts) == 1


# --- téléchargements ---------------------------------------------------------------------------------


async def test_a_download_that_ends_within_the_wait_is_completed_at_the_return(rig: Rig) -> None:
    tab, snapshot = await rig.open("downloads-links.html")
    outcome = await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Télécharger le gros fichier"))
    assert outcome.server["downloads"] == [{"number": "1", "state": "completed"}]
    assert outcome.page_content["downloads"] == [{"number": "1", "name_proposed_by_the_page": "slow.bin"}]


async def test_a_big_download_still_running_at_the_return_says_in_progress_with_the_proposed_name(rig: Rig) -> None:
    tab, snapshot = await rig.open("downloads-links.html")
    outcome = await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Télécharger le très gros fichier"))
    assert outcome.server["downloads"] == [{"number": "1", "state": "in_progress"}]
    assert outcome.page_content["downloads"] == [{"number": "1", "name_proposed_by_the_page": "slower.bin"}]
    assert any("ne se lit pas avant" in notice for notice in outcome.server["notices"])

    async def finished() -> bool:
        return rig.context.downloads.recent()[-1]["state"] == "completed"

    await until_true(finished, timeout=10)
    assert rig.context.downloads.recent()[-1]["file"] == "slower.bin"


async def test_a_small_download_is_completed_at_the_return_with_its_final_name(rig: Rig) -> None:
    tab, snapshot = await rig.open("downloads-links.html")
    outcome = await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Télécharger le fichier tardif"))
    [download] = outcome.server["downloads"]
    assert download == {"number": "1", "state": "completed"}
    assert outcome.page_content["downloads"][0]["name_proposed_by_the_page"] == "late.bin"
    saved = [path for path in (rig.paths.project / "downloads").rglob("late.bin")]
    assert len(saved) == 1


async def test_an_address_that_downloads_is_a_download_not_a_failed_navigation(rig: Rig) -> None:
    tab = await rig.registry.open_tab()
    result = await navigate_or_download(rig.registry, rig.context.downloads, tab, rig.pages.url("late.bin"), "essai-adresse")
    assert result.loaded is False
    assert [(d["state"], d["file"]) for d in result.downloads] == [("completed", "late.bin")]
    assert any("téléchargement" in notice for notice in result.notices)
    assert len(list((rig.paths.project / "downloads" / "essai-adresse").glob("late.bin"))) == 1


async def test_an_address_that_loads_a_page_is_a_navigation(rig: Rig) -> None:
    tab = await rig.registry.open_tab()
    result = await navigate_or_download(rig.registry, rig.context.downloads, tab, rig.pages.url("neutral.html"), "essai-page")
    assert result.loaded is True and result.downloads == []


async def test_an_address_that_downloads_with_the_volume_closed_is_refused_and_leaves_no_file(rig: Rig) -> None:
    rig.mount.rewrite(ROOT_LINE + "\n")
    tab = await rig.registry.open_tab()
    with pytest.raises(ToolError) as caught:
        await navigate_or_download(rig.registry, rig.context.downloads, tab, rig.pages.url("late.bin"), "essai-ferme")
    assert caught.value.code == "navigation_failed"
    assert not (rig.paths.project / "downloads").exists() or not list((rig.paths.project / "downloads").rglob("late.bin"))


# --- entrée de menu qui ouvre le sélecteur ----------------------------------------------------------


async def test_a_menu_entry_that_opens_the_file_chooser_receives_the_file(rig: Rig, depot: Path) -> None:
    (depot / "image.png").write_bytes(CONTENT)
    tab, snapshot = await rig.open("upload-menu.html")
    await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Plus"))
    snapshot = await rig.observe(tab)
    outcome = await rig.actions.upload_file(
        tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Téléverser une pièce jointe"), "image.png", intent="pièce jointe"
    )
    assert outcome.gate["confirmation"] == "granted"
    assert len(rig.channel.texts) == 1
    assert await evaluate(rig, tab, "document.getElementById('choisi').textContent") == "Pièce jointe : image.png"


async def test_a_button_that_serves_a_field_without_effect_does_not_say_the_file_is_attached(rig: Rig, depot: Path) -> None:
    (depot / "image.png").write_bytes(CONTENT)
    tab, snapshot = await rig.open("upload-menu.html")
    outcome = await rig.actions.upload_file(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Plus"), "image.png", intent="pièce jointe")
    notice = " ".join(outcome.server["notices"])
    assert "champ de fichier caché" in notice
    assert "aucune pièce jointe" in notice and "menu" in notice
    assert await evaluate(rig, tab, "document.getElementById('choisi').textContent") == "Aucune pièce jointe"
