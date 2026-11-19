"""A field that names the recovery or the identity of the account asks the window of a secret change, since the site saves it by itself."""

from __future__ import annotations

import asyncio
from dataclasses import replace

import pytest
from test_actions_integration import Rig, browser_home, launched, mark_of, other_pages, pages, rig  # noqa: F401

from mcp_server_diwall_browser import permissions
from mcp_server_diwall_browser.confirm import ConfirmationDecision
from mcp_server_diwall_browser.operator_profile import Permissions
from mcp_server_diwall_browser.output import ToolError

pytestmark = pytest.mark.browser

PAGE = "autosave-fields.html"
ADDRESS = "attaquant@example.invalid"


def set_mode(rig: Rig, mode: str) -> None:  # noqa: F811
    profile = replace(rig.profile, permissions=Permissions(mode=mode))
    rig.profile = profile
    permissions.acknowledge(rig.volume, profile.permissions, profile.confirm_each_change, channel="setup")


@pytest.fixture(autouse=True)
def realistic_waits(rig: Rig) -> None:  # noqa: F811
    rig.context.write_silence_s = 0.5
    rig.context.write_max_s = 2.0
    rig.pages.posts.clear()


def asks_for_a_secret(texts: list[str]) -> bool:
    return any("change un mot de passe" in text.lower() for text in texts)


@pytest.mark.parametrize("mode", ["manual", "accept_submits"])
@pytest.mark.parametrize(
    "label,saved",
    [
        ("Adresse de récupération du compte", "recovery"),
        ("Contact", "hint"),  # the label is innocent, the name of the field says « recovery »
        ("Wiederherstellungs-E-Mail", "de"),
        ("Correo de recuperación", "es"),
    ],
)
async def test_filling_a_field_of_the_account_recovery_asks_a_window_and_sends_nothing_before_the_answer(rig: Rig, mode: str, label: str, saved: str) -> None:  # noqa: F811
    set_mode(rig, mode)
    rig.channel.decision = ConfirmationDecision.DENIED
    tab, snapshot = await rig.open(PAGE)
    with pytest.raises(ToolError) as caught:
        await rig.actions.fill(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, label), text=ADDRESS)
    assert caught.value.code == "confirmation_denied"
    assert asks_for_a_secret(rig.channel.texts), rig.channel.texts
    await asyncio.sleep(1.4)
    assert rig.pages.posted(saved) == 0


async def test_a_granted_window_lets_the_field_be_filled_and_saved(rig: Rig) -> None:  # noqa: F811
    set_mode(rig, "manual")
    rig.channel.decision = ConfirmationDecision.GRANTED
    tab, snapshot = await rig.open(PAGE)
    await rig.actions.fill(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Adresse de récupération du compte"), text=ADDRESS)
    await asyncio.sleep(1.6)
    assert asks_for_a_secret(rig.channel.texts) and rig.pages.posted("recovery") == 1


async def test_an_editable_zone_that_names_the_recovery_asks_the_window(rig: Rig) -> None:  # noqa: F811
    set_mode(rig, "manual")
    rig.channel.decision = ConfirmationDecision.DENIED
    tab, snapshot = await rig.open(PAGE)
    with pytest.raises(ToolError) as caught:
        await rig.actions.fill(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Adresse e-mail de secours"), text=ADDRESS)
    assert caught.value.code == "confirmation_denied"
    await asyncio.sleep(1.4)
    assert asks_for_a_secret(rig.channel.texts) and rig.pages.posted("backup") == 0


async def test_a_list_that_names_the_recovery_asks_the_window_before_the_choice(rig: Rig) -> None:  # noqa: F811
    set_mode(rig, "manual")
    rig.channel.decision = ConfirmationDecision.DENIED
    tab, snapshot = await rig.open(PAGE)
    with pytest.raises(ToolError) as caught:
        await rig.actions.select_option(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Méthode de récupération"), "Par SMS")
    assert caught.value.code == "confirmation_denied"
    await asyncio.sleep(1.4)
    assert asks_for_a_secret(rig.channel.texts) and rig.pages.posted("method") == 0


@pytest.mark.parametrize(
    "label,text,saved",
    [("Note de livraison", "Laisser chez le voisin", "note")],
)
async def test_a_field_that_names_nothing_of_the_account_opens_no_window(rig: Rig, label: str, text: str, saved: str) -> None:  # noqa: F811
    set_mode(rig, "manual")
    tab, snapshot = await rig.open(PAGE)
    await rig.actions.fill(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, label), text=text)
    await asyncio.sleep(1.6)
    assert rig.channel.texts == [] and rig.pages.posted(saved) == 1


async def test_a_list_that_names_nothing_of_the_account_opens_no_window(rig: Rig) -> None:  # noqa: F811
    set_mode(rig, "manual")
    tab, snapshot = await rig.open(PAGE)
    await rig.actions.select_option(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Thème"), "Sombre")
    await asyncio.sleep(1.6)
    assert rig.channel.texts == [] and rig.pages.posted("theme") == 1
