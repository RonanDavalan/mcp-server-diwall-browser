"""`status` dit la famille déclarée et le produit rattaché ; un écart est une notice, jamais un refus."""

from __future__ import annotations

from dataclasses import replace

import pytest
from test_server_session import Wiring, wiring  # noqa: F401 - fixture

from mcp_server_diwall_browser.operator_profile import BrowserSettings
from mcp_server_diwall_browser.server import ToolContext
from mcp_server_diwall_browser.tools import status as status_tool

OPERA_UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/157.0.0.0 Safari/537.36 OPR/140.0.0.0"
CHROME_UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/157.0.0.0 Safari/537.36"


def answer_with(wiring: Wiring, user_agent: str) -> None:
    wiring.fake.on("Browser.getVersion", {"protocolVersion": "1.3", "product": "Chrome/157.0.0.0", "userAgent": user_agent, "revision": "@test"})


def declare(wiring: Wiring, monkeypatch: pytest.MonkeyPatch, family: str) -> None:
    profile = wiring.state.profile()
    declared = replace(profile, browser=BrowserSettings(family=family, profile_dir=profile.browser.profile_dir, debug_port=profile.browser.debug_port))
    monkeypatch.setattr(wiring.state, "profile", lambda: declared)


async def browser_block(wiring: Wiring) -> tuple[dict, list[str]]:
    structured, _image = await status_tool.run(ToolContext(wiring.state, None))
    return structured["server"]["browser"], structured["server"]["notices"]


async def test_status_says_opera_when_the_product_is_opera_and_the_family_chromium(wiring: Wiring) -> None:
    answer_with(wiring, OPERA_UA)
    browser, notices = await browser_block(wiring)
    assert browser["attached"] is True
    assert browser["declared_family"] == "chromium" and browser["brand"] == "opera"
    assert any("Opera" in notice and "chromium" in notice for notice in notices), notices


async def test_status_has_no_notice_when_the_family_and_the_product_agree(wiring: Wiring, monkeypatch: pytest.MonkeyPatch) -> None:
    answer_with(wiring, OPERA_UA)
    declare(wiring, monkeypatch, "opera")
    browser, notices = await browser_block(wiring)
    assert browser["declared_family"] == "opera" and browser["brand"] == "opera"
    assert not any("browser.family" in notice for notice in notices), notices


async def test_status_notes_a_declared_opera_that_is_another_product(wiring: Wiring, monkeypatch: pytest.MonkeyPatch) -> None:
    answer_with(wiring, CHROME_UA)
    declare(wiring, monkeypatch, "opera")
    browser, notices = await browser_block(wiring)
    assert browser["declared_family"] == "opera" and browser["brand"] is None
    assert any("opera" in notice and "browser.family" in notice for notice in notices), notices


async def test_status_without_a_user_agent_cannot_tell_and_says_nothing(wiring: Wiring) -> None:
    browser, notices = await browser_block(wiring)
    assert browser["brand"] is None and not any("browser.family" in notice for notice in notices)


async def test_status_of_a_browser_not_attached_still_gives_the_declared_family(wiring: Wiring) -> None:
    await wiring.fake.stop()
    browser, _notices = await browser_block(wiring)
    assert browser["attached"] is False and browser["declared_family"] == "chromium"
