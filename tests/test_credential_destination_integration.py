"""Un identifiant ne part que vers son origine, contre un vrai navigateur : le formulaire, la page qui change son action, le gestionnaire
de saisie qui écrit, le cadre d'une autre origine, la connexion ordinaire.
"""

from __future__ import annotations

import asyncio
from dataclasses import replace
from urllib.parse import quote

import pytest
from conftest import FAKE_PASSWORD, write_credential
from fixtures.page_server import PageServer
from test_actions_integration import Rig, browser_home, launched, mark_of, other_pages, pages, rig  # noqa: F401

from mcp_server_diwall_browser import permissions
from mcp_server_diwall_browser.confirm import ConfirmationDecision
from mcp_server_diwall_browser.operator_profile import Permissions
from mcp_server_diwall_browser.output import ToolError

pytestmark = pytest.mark.browser

PAGE = "credential-login.html"
CODE = "credential_origin_mismatch"


@pytest.fixture(autouse=True)
def realistic_waits(rig: Rig, other_pages: PageServer) -> None:  # noqa: F811
    rig.context.write_silence_s = 0.5
    rig.context.write_max_s = 2.0
    rig.context.settle_start_s = 0.05
    rig.pages.posts.clear()
    other_pages.posts.clear()
    write_credential(rig.paths, "shop.json", allowed_origins=[rig.pages.origin])


def set_mode(rig: Rig, mode: str) -> None:  # noqa: F811
    profile = replace(rig.profile, permissions=Permissions(mode=mode))
    rig.profile = profile
    permissions.acknowledge(rig.volume, profile.permissions, profile.confirm_each_change, channel="setup")


async def open_login(rig: Rig, mode: str, to: PageServer):  # noqa: ANN201, F811
    tab = await rig.registry.open_tab(rig.pages.url(f"{PAGE}?mode={mode}&to={quote(to.origin)}"))
    return tab, await rig.observe(tab)


async def fill_password(rig: Rig, tab, snapshot):  # noqa: ANN001, ANN201, F811
    return await rig.actions.fill(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Mot de passe"), credential_ref={"key": "password"})


async def value_of(rig: Rig, tab) -> str:  # noqa: ANN001, F811
    async with rig.raw(tab) as raw:
        return str(await raw.evaluate("document.getElementById('password').value"))


async def gone(server: PageServer, name: str, delay: float = 0.8) -> int:
    await asyncio.sleep(delay)
    return server.posted(name)


# --- le champ : le formulaire qui envoie ailleurs ---------------------------------------------------------------------


async def test_a_form_that_sends_to_another_origin_refuses_the_fill_and_the_other_site_receives_nothing(rig: Rig, other_pages: PageServer) -> None:  # noqa: F811
    tab, snapshot = await open_login(rig, "foreign", other_pages)
    with pytest.raises(ToolError) as caught:
        await fill_password(rig, tab, snapshot)
    assert caught.value.code == CODE and other_pages.origin in caught.value.message
    assert await value_of(rig, tab) == ""
    assert rig.channel.texts == [] and other_pages.posts == []


# --- le document : ce que la page change après le remplissage ----------------------------------------------------------


@pytest.mark.parametrize("mode", ["manual", "accept_submits", "bypass"])
async def test_the_action_the_page_changes_after_the_fill_sends_nothing_to_the_other_site(rig: Rig, other_pages: PageServer, mode: str) -> None:  # noqa: F811
    set_mode(rig, mode)
    tab, snapshot = await open_login(rig, "switch", other_pages)
    await fill_password(rig, tab, snapshot)
    with pytest.raises(ToolError) as caught:
        await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Se connecter"), intent="test", intent_category="submit")
    assert caught.value.code == CODE and other_pages.origin in caught.value.message
    assert await gone(other_pages, "login-switched") == 0 and other_pages.posts == []
    assert rig.pages.posts == []
    # Un envoi déclaré a sa fenêtre avant le geste en mode manual ; l'écriture refusée n'en ouvre aucune.
    assert not any("write_detected" in text for text in rig.channel.texts)
    assert FAKE_PASSWORD not in caught.value.message


async def test_a_write_the_page_sends_when_the_field_changes_never_reaches_the_other_site(rig: Rig, other_pages: PageServer) -> None:  # noqa: F811
    tab, snapshot = await open_login(rig, "beacon", other_pages)
    with pytest.raises(ToolError) as caught:
        await fill_password(rig, tab, snapshot)
    assert caught.value.code == CODE
    assert await gone(other_pages, "input") == 0 and other_pages.posts == []


async def test_a_write_the_page_sends_later_without_any_gesture_never_reaches_the_other_site(rig: Rig, other_pages: PageServer) -> None:  # noqa: F811
    tab, snapshot = await open_login(rig, "late", other_pages)
    await fill_password(rig, tab, snapshot)
    await asyncio.sleep(2.5)
    assert other_pages.posts == []


async def test_a_write_to_a_third_party_with_the_login_fails_alone_and_the_login_goes_out(rig: Rig, other_pages: PageServer) -> None:  # noqa: F811
    tab, snapshot = await open_login(rig, "plain", other_pages)
    await fill_password(rig, tab, snapshot)
    outcome = await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Se connecter avec mesure"), intent="test")
    assert await gone(rig.pages, "login") == 1 and await gone(other_pages, "measure") == 0
    assert any(other_pages.origin in notice for notice in outcome.server["notices"])


# --- la connexion ordinaire ------------------------------------------------------------------------------------------


async def test_an_ordinary_login_on_its_own_site_is_unchanged(rig: Rig, other_pages: PageServer) -> None:  # noqa: F811
    tab, snapshot = await open_login(rig, "plain", other_pages)
    await rig.actions.fill(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Identifiant"), credential_ref={"key": "username"})
    await fill_password(rig, tab, snapshot)
    outcome = await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Se connecter"), intent="test")
    assert await gone(rig.pages, "login") == 1 and other_pages.posts == []
    assert len(rig.channel.texts) == 1 and outcome.server["notices"] == []


async def test_an_ordinary_login_refused_by_the_operator_leaves_nothing(rig: Rig, other_pages: PageServer) -> None:  # noqa: F811
    tab, snapshot = await open_login(rig, "plain", other_pages)
    await fill_password(rig, tab, snapshot)
    rig.channel.decision = ConfirmationDecision.DENIED
    with pytest.raises(ToolError) as caught:
        await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Se connecter"), intent="test")
    assert caught.value.code == "confirmation_denied"
    assert await gone(rig.pages, "login") == 0


# --- le cadre d'une autre origine ------------------------------------------------------------------------------------


async def test_a_login_frame_of_another_origin_cannot_be_filled(rig: Rig, other_pages: PageServer) -> None:  # noqa: F811
    tab = await rig.registry.open_tab(rig.pages.url(f"credential-frame.html?to={quote(other_pages.origin)}"))
    await asyncio.sleep(0.8)
    snapshot = await rig.observe(tab)
    assert not any(element.name == "Mot de passe" for element in snapshot.elements)
    async with rig.raw(tab) as raw:
        await raw.evaluate("document.getElementById('f').focus()")
    with pytest.raises(ToolError) as caught:
        await rig.actions.fill(tab.tab_id, at_focus=True, credential_ref={"key": "password"})
    assert caught.value.code in ("unsupported_element", "origin_not_allowed", CODE)
    assert other_pages.posts == [] and rig.channel.texts == []

