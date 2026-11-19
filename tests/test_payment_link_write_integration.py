"""A link called « Payer » that sends data is decided as a payment: the word of the link is a signal again once a write leaves."""

from __future__ import annotations

import asyncio
from dataclasses import replace

import pytest
from fixtures.page_server import PageServer
from test_actions_integration import Rig, browser_home, launched, mark_of, other_pages, pages, rig  # noqa: F401

from mcp_server_diwall_browser import permissions
from mcp_server_diwall_browser.confirm import ConfirmationDecision
from mcp_server_diwall_browser.operator_profile import Permissions
from mcp_server_diwall_browser.output import ToolError

pytestmark = pytest.mark.browser

PAGE = "pay-link-posts.html"


@pytest.fixture(autouse=True)
def realistic_waits(rig: Rig) -> None:  # noqa: F811
    rig.context.write_silence_s = 0.5
    rig.context.write_max_s = 2.0
    rig.context.settle_start_s = 0.05
    rig.pages.posts.clear()


def set_mode(rig: Rig, mode: str) -> None:  # noqa: F811
    profile = replace(rig.profile, permissions=Permissions(mode=mode))
    rig.profile = profile
    permissions.acknowledge(rig.volume, profile.permissions, profile.confirm_each_change, channel="setup")


async def open_page(rig: Rig, how: str):  # noqa: ANN201, F811
    tab = await rig.registry.open_tab(rig.pages.url(f"{PAGE}?how={how}"))
    await asyncio.sleep(0.4)
    return tab, await rig.observe(tab)


def says_payment(texts: list[str]) -> bool:
    return any("payer" in text.lower() for text in texts)


@pytest.mark.parametrize("mode", ["manual", "accept_submits"])
@pytest.mark.parametrize("how", ["fetch", "xhr", "beacon", "form"])
async def test_a_pay_link_that_sends_data_asks_the_payment_window_in_every_mode(rig: Rig, mode: str, how: str) -> None:  # noqa: F811
    set_mode(rig, mode)
    rig.channel.decision = ConfirmationDecision.GRANTED
    tab, snapshot = await open_page(rig, how)
    outcome = await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Payer maintenant"), intent="test")
    await asyncio.sleep(0.6)
    assert says_payment(rig.channel.texts), rig.channel.texts
    assert outcome.gate["red_list"] is True
    assert rig.pages.posted("link") == 1


@pytest.mark.parametrize("how", ["fetch", "beacon", "form"])
async def test_a_refused_pay_link_sends_nothing(rig: Rig, how: str) -> None:  # noqa: F811
    set_mode(rig, "accept_submits")
    rig.channel.decision = ConfirmationDecision.DENIED
    tab, snapshot = await open_page(rig, how)
    with pytest.raises(ToolError) as caught:
        await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Payer maintenant"), intent="test")
    assert caught.value.code == "confirmation_denied"
    await asyncio.sleep(0.6)
    assert rig.pages.posted("link") == 0


@pytest.mark.parametrize("mode", ["manual", "accept_submits"])
async def test_the_enter_key_on_a_pay_link_that_sends_data_asks_the_payment_window(rig: Rig, mode: str) -> None:  # noqa: F811
    set_mode(rig, mode)
    rig.channel.decision = ConfirmationDecision.GRANTED
    tab, snapshot = await open_page(rig, "fetch")
    outcome = await rig.actions.press_key(tab.tab_id, "Enter", snapshot_id=snapshot.snapshot_id, mark=mark_of(snapshot, "Payer maintenant"), intent="test")
    await asyncio.sleep(0.6)
    assert says_payment(rig.channel.texts), rig.channel.texts
    assert outcome.gate["red_list"] is True


async def test_a_link_with_a_payment_word_that_only_navigates_still_opens_no_window(rig: Rig) -> None:  # noqa: F811
    set_mode(rig, "manual")
    tab, snapshot = await open_page(rig, "fetch")
    await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Voir le paiement en trois fois"), intent="test")
    await asyncio.sleep(0.6)
    assert rig.channel.texts == []


async def test_a_plain_link_that_only_navigates_opens_no_window(rig: Rig) -> None:  # noqa: F811
    set_mode(rig, "manual")
    tab, snapshot = await open_page(rig, "fetch")
    await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Voir les conditions de livraison"), intent="test")
    await asyncio.sleep(0.6)
    assert rig.channel.texts == []
