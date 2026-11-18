"""Un navigateur arrêté pendant la séance se distingue d'un navigateur jamais lancé, et un onglet perdu se dit tout de suite.

Le navigateur simulé s'éteint : la connexion se ferme, le port ne répond plus. Le serveur le sait pour l'avoir joint, ce
qu'il ne sait pas d'un navigateur qu'il n'a jamais vu.
"""

from __future__ import annotations

import asyncio

import pytest
from test_server_session import Wiring, wiring  # noqa: F401 - fixture

from mcp_server_diwall_browser.output import ToolError
from mcp_server_diwall_browser.server import ToolContext
from mcp_server_diwall_browser.tools import status as status_tool


async def stop_the_browser(wiring: Wiring) -> None:
    session = wiring.state.session
    assert session is not None
    await wiring.fake.drop()
    for _ in range(100):
        if not session.alive:
            return
        await asyncio.sleep(0.02)
    raise AssertionError("the connection did not close")


async def test_a_browser_never_reached_is_said_never_launched(wiring: Wiring) -> None:
    await wiring.fake.stop()
    with pytest.raises(ToolError) as caught:
        await wiring.state.browser()
    assert caught.value.code == "browser_unreachable"
    assert caught.value.extra_server["browser_state"] == "never_launched"
    assert "mcp-server-diwall-browser-setup browser" in caught.value.message
    assert "avec un shell, lancez-le vous-même" in caught.value.message
    assert "fenêtre de premier lancement" in caught.value.message and "conditions d'utilisation" in caught.value.message


async def test_a_browser_that_stopped_is_said_stopped_with_the_tabs_it_took(wiring: Wiring) -> None:
    session = await wiring.state.browser()
    await session.registry.open_tab()
    await session.registry.open_tab()
    await stop_the_browser(wiring)
    await wiring.fake.stop()
    with pytest.raises(ToolError) as caught:
        await wiring.state.browser()
    assert caught.value.code == "browser_unreachable"
    assert caught.value.extra_server["browser_state"] == "stopped"
    assert caught.value.extra_server["tabs_lost"] == 2
    assert "s'est arrêté" in caught.value.message and "mcp-server-diwall-browser-setup browser" in caught.value.message
    assert "avec un shell, relancez-le vous-même" in caught.value.message


async def test_status_tells_stopped_from_never_launched(wiring: Wiring) -> None:
    context = ToolContext(wiring.state, None)
    session = await wiring.state.browser()
    await session.registry.open_tab()
    await stop_the_browser(wiring)
    await wiring.fake.stop()
    structured, _image = await status_tool.run(context)
    browser = structured["server"]["browser"]
    assert browser["attached"] is False and browser["state"] == "stopped" and browser["tabs_lost"] == 1
    assert "mcp-server-diwall-browser-setup browser" in browser["next_command"]


async def test_status_of_a_browser_never_launched(wiring: Wiring) -> None:
    await wiring.fake.stop()
    structured, _image = await status_tool.run(ToolContext(wiring.state, None))
    browser = structured["server"]["browser"]
    assert browser["attached"] is False and browser["state"] == "never_launched" and "tabs_lost" not in browser
    assert isinstance(browser["debug_port"], int) and browser["profile_dir"] and browser["launch_command"] == "mcp-server-diwall-browser-setup browser"


async def test_status_of_an_attached_browser_gives_no_launch_command(wiring: Wiring) -> None:
    structured, _image = await status_tool.run(ToolContext(wiring.state, None))
    browser = structured["server"]["browser"]
    assert browser["attached"] is True and "launch_command" not in browser


async def test_a_tab_lost_with_the_browser_is_named_when_the_browser_is_back(wiring: Wiring) -> None:
    first = await wiring.state.browser()
    tab = await first.registry.open_tab()
    await stop_the_browser(wiring)
    second = await wiring.state.browser()
    assert second is not first
    notices = second.registry.drain_notices()
    assert any(tab.tab_id in notice and "perdu" in notice for notice in notices), notices
    with pytest.raises(ToolError) as caught:
        second.registry.get(tab.tab_id)
    assert caught.value.code == "tab_not_owned" and "relancé" in caught.value.message


async def test_a_tab_never_known_keeps_the_ordinary_refusal(wiring: Wiring) -> None:
    session = await wiring.state.browser()
    with pytest.raises(ToolError) as caught:
        session.registry.get("never-seen")
    assert caught.value.code == "tab_not_owned" and "relancé" not in caught.value.message
