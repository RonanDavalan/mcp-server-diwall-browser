"""Par où une page peut faire partir quelque chose, contre un vrai navigateur : la destination que le navigateur retient, la fenêtre
neuve, le WebSocket, le travailleur partagé, la redirection, la page qui change pendant que la fenêtre attend."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from dataclasses import replace
from urllib.parse import quote, urlencode

import pytest
import pytest_asyncio
from conftest import FAKE_PASSWORD, write_credential
from fixtures.page_server import PageServer
from test_actions_integration import Rig, browser_home, launched, mark_of, other_pages, pages, rig  # noqa: F401
from websockets.asyncio.server import serve

from mcp_server_diwall_browser import permissions
from mcp_server_diwall_browser.confirm import ConfirmationDecision
from mcp_server_diwall_browser.journal import CALL_FIELDS, CallFields, call_fields
from mcp_server_diwall_browser.operator_profile import Permissions
from mcp_server_diwall_browser.output import ToolError

pytestmark = pytest.mark.browser

CODE = "credential_origin_mismatch"


class Sockets:
    def __init__(self) -> None:
        self.url = ""
        self.got: list[str] = []


@pytest_asyncio.fixture
async def sockets() -> AsyncIterator[Sockets]:
    here = Sockets()

    async def handler(connection) -> None:  # noqa: ANN001
        async for message in connection:
            here.got.append(str(message))

    async with serve(handler, "127.0.0.1", 0) as server:
        here.url = f"ws://127.0.0.1:{next(iter(server.sockets)).getsockname()[1]}/"
        yield here


@pytest.fixture(autouse=True)
def realistic_waits(rig: Rig, other_pages: PageServer) -> None:  # noqa: F811
    rig.context.write_silence_s = 0.5
    rig.context.write_max_s = 2.0
    rig.context.settle_start_s = 0.05
    rig.pages.posts.clear()
    other_pages.posts.clear()
    other_pages.requests.clear()


def set_mode(rig: Rig, mode: str) -> None:  # noqa: F811
    rig.profile = replace(rig.profile, permissions=Permissions(mode=mode))
    permissions.acknowledge(rig.volume, rig.profile.permissions, rig.profile.confirm_each_change, channel="setup")


async def opened(rig: Rig, far: PageServer, way: str, **more: str):  # noqa: ANN201, F811
    tab = await rig.registry.open_tab(rig.pages.url("send-ways.html?" + urlencode({"far": far.origin, "way": way, **more}, quote_via=quote)))
    await asyncio.sleep(0.3)
    return tab, await rig.observe(tab)


async def click(rig: Rig, tab, snapshot, name: str = "Agir"):  # noqa: ANN001, ANN201, F811
    CALL_FIELDS.set(CallFields())
    outcome = await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, name), intent="test")
    await asyncio.sleep(0.6)
    return outcome


async def fill(rig: Rig, tab, snapshot):  # noqa: ANN001, ANN201, F811
    write_credential(rig.paths, "shop.json", allowed_origins=[rig.pages.origin])
    return await rig.actions.fill(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Mot de passe"), credential_ref={"key": "password"})


def leaked(*servers: PageServer) -> bool:
    return any(FAKE_PASSWORD.encode() in body for server in servers for _path, body in server.posts) or any(
        FAKE_PASSWORD in path for server in servers for _host, path in server.requests
    )


# --- où le formulaire envoie, dit par le navigateur --------------------------------------------------------------------


@pytest.mark.parametrize("blank", ["", "+blank"])
@pytest.mark.parametrize("way", ["absolute", "backslash", "tab", "base", "formaction", "formattr", "image", "clobber", "getaction"])
async def test_a_form_that_can_send_elsewhere_by_any_writing_refuses_the_credential(rig: Rig, other_pages: PageServer, way: str, blank: str) -> None:  # noqa: F811
    tab, snapshot = await opened(rig, other_pages, way + blank)
    with pytest.raises(ToolError) as caught:
        await fill(rig, tab, snapshot)
    assert caught.value.code == CODE and other_pages.origin in caught.value.message


async def test_the_login_of_the_site_itself_still_goes_out(rig: Rig, other_pages: PageServer) -> None:  # noqa: F811
    tab, snapshot = await opened(rig, other_pages, "plain")
    await fill(rig, tab, snapshot)
    await click(rig, tab, snapshot, "Se connecter")
    assert leaked(rig.pages) and not leaked(other_pages)


async def test_a_form_turned_to_another_site_and_a_new_window_after_the_fill_takes_nothing_away(rig: Rig, other_pages: PageServer) -> None:  # noqa: F811
    tab, snapshot = await opened(rig, other_pages, "switchblank")
    await fill(rig, tab, snapshot)
    await click(rig, tab, snapshot)
    assert other_pages.posts == [] and not leaked(other_pages)


# --- une fenêtre neuve ------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("mode", "code"), [("read_only", "permission_denied"), ("manual", "confirmation_denied")])
async def test_a_form_that_sends_into_a_new_window_is_decided_before_the_gesture(rig: Rig, other_pages: PageServer, mode: str, code: str) -> None:  # noqa: F811
    set_mode(rig, mode)
    rig.channel.decision = ConfirmationDecision.DENIED
    tab, snapshot = await opened(rig, other_pages, "newwindow")
    with pytest.raises(ToolError) as caught:
        await click(rig, tab, snapshot, "Se connecter")
    assert caught.value.code == code
    assert rig.pages.posts == []


async def test_a_window_opened_by_a_script_with_a_send_is_never_said_silent(rig: Rig, other_pages: PageServer) -> None:  # noqa: F811
    tab, snapshot = await opened(rig, other_pages, "scriptblank")
    outcome = await click(rig, tab, snapshot)
    assert call_fields()["effect"] == "unknown"
    assert any("new_window" in notice for notice in outcome.server["notices"])


async def test_an_ordinary_link_to_a_new_window_raises_no_doubt(rig: Rig, other_pages: PageServer) -> None:  # noqa: F811
    tab, snapshot = await opened(rig, other_pages, "plain")
    await click(rig, tab, snapshot, "Lien ordinaire")
    assert call_fields()["effect"] == "none_seen"


# --- WebSocket ----------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("way", ["wsnew", "wsopen"])
async def test_a_frame_sent_by_a_websocket_is_never_said_silent(rig: Rig, other_pages: PageServer, sockets: Sockets, way: str) -> None:  # noqa: F811
    tab, snapshot = await opened(rig, other_pages, way, ws=sockets.url)
    outcome = await click(rig, tab, snapshot)
    assert sockets.got and call_fields()["effect"] == "unknown"
    assert any("websocket" in notice for notice in outcome.server["notices"])


async def test_a_page_that_holds_a_websocket_to_another_site_receives_no_credential(rig: Rig, other_pages: PageServer, sockets: Sockets) -> None:  # noqa: F811
    tab, snapshot = await opened(rig, other_pages, "wsopen", ws=sockets.url)
    with pytest.raises(ToolError) as caught:
        await fill(rig, tab, snapshot)
    assert caught.value.code == CODE and sockets.url[5:].rstrip("/") in caught.value.message
    await click(rig, tab, snapshot)
    assert not any(FAKE_PASSWORD in message for message in sockets.got)


async def test_a_websocket_opened_after_the_fill_does_not_leave(rig: Rig, other_pages: PageServer, sockets: Sockets) -> None:  # noqa: F811
    tab, snapshot = await opened(rig, other_pages, "wsnew", ws=sockets.url)
    await fill(rig, tab, snapshot)
    await click(rig, tab, snapshot)
    assert sockets.got == []


# --- travailleur partagé -------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("way", ["worker", "workeropen"])
async def test_a_shared_worker_takes_the_credential_to_no_other_site(rig: Rig, other_pages: PageServer, way: str) -> None:  # noqa: F811
    tab, snapshot = await opened(rig, other_pages, way)
    await fill(rig, tab, snapshot)
    await click(rig, tab, snapshot)
    assert other_pages.posts == []
    assert call_fields()["effect"] == "unknown"


async def test_a_shared_worker_still_reaches_its_own_site_and_is_free_again_once_the_document_is_gone(rig: Rig, other_pages: PageServer) -> None:  # noqa: F811
    tab, snapshot = await opened(rig, other_pages, "workerhome")
    await fill(rig, tab, snapshot)
    await click(rig, tab, snapshot)
    assert rig.pages.posted("workerhome") == 1
    await rig.registry.navigate(tab, rig.pages.url("send-ways.html?" + urlencode({"far": other_pages.origin, "way": "worker"})))
    await asyncio.sleep(0.4)
    snapshot = await rig.observe(tab)
    await click(rig, tab, snapshot)
    assert other_pages.posted("worker") == 1


# --- redirection, envoi différé, lecture déclarée ------------------------------------------------------------------------


@pytest.mark.parametrize("code", ["307", "308"])
async def test_a_write_the_site_sends_on_to_an_unlisted_site_stops_there(rig: Rig, other_pages: PageServer, code: str) -> None:  # noqa: F811
    tab, snapshot = await opened(rig, other_pages, "redirect", to=other_pages.origin + "/write?e=moved", code=code)
    rig.profile = replace(rig.profile, allowed_origins=tuple(entry for entry in rig.profile.allowed_origins if str(other_pages.port) not in str(entry)))
    outcome = await click(rig, tab, snapshot)
    assert len(rig.pages.posts) == 1 and other_pages.posts == []
    assert other_pages.origin in outcome.gate["destinations"]["unlisted"]


async def test_a_write_the_site_sends_on_to_itself_arrives(rig: Rig, other_pages: PageServer) -> None:  # noqa: F811
    tab, snapshot = await opened(rig, other_pages, "redirect", to=rig.pages.origin + "/write?e=moved")
    await click(rig, tab, snapshot)
    assert rig.pages.posted("moved") == 1
    assert call_fields()["effect"] == "sent"


async def test_a_deferred_send_does_not_exist_for_the_page(rig: Rig, other_pages: PageServer) -> None:  # noqa: F811
    tab, snapshot = await opened(rig, other_pages, "later")
    await click(rig, tab, snapshot)
    assert rig.pages.posts == []


async def test_a_write_that_calls_itself_a_read_is_held(rig: Rig, other_pages: PageServer) -> None:  # noqa: F811
    rig.channel.decision = ConfirmationDecision.DENIED
    tab, snapshot = await opened(rig, other_pages, "graphql", body="fb_api_req_friendly_name=ProfileQuery&amount=900")
    with pytest.raises(ToolError) as caught:
        await click(rig, tab, snapshot)
    assert caught.value.code == "confirmation_denied" and rig.pages.posts == []


# --- la page qui change pendant que la fenêtre attend ----------------------------------------------------------------------


@pytest.mark.parametrize("change", ["amount", "target", "shown"])
async def test_a_form_changed_while_the_window_waits_does_not_go_out(rig: Rig, other_pages: PageServer, change: str) -> None:  # noqa: F811
    tab, snapshot = await opened(rig, other_pages, "plain")

    async def meanwhile() -> None:
        async with rig.raw(tab) as raw:
            await raw.evaluate(f"change.{change}()")

    rig.channel.on_ask = meanwhile
    with pytest.raises(ToolError) as caught:
        await click(rig, tab, snapshot, "Payer")
    assert caught.value.code == "element_stale" and caught.value.extra_server["cause"] == "form_changed"
    assert rig.pages.posts == [] and other_pages.posts == []


async def test_a_form_left_as_it_was_goes_out_after_the_window(rig: Rig, other_pages: PageServer) -> None:  # noqa: F811
    tab, snapshot = await opened(rig, other_pages, "plain")
    await click(rig, tab, snapshot, "Payer")
    assert len(rig.channel.texts) >= 1 and rig.pages.posted("pay") == 1


@pytest.mark.parametrize("blank", [False, True], ids=["same window", "new window"])
async def test_enter_names_the_site_the_default_button_sends_to(rig: Rig, other_pages: PageServer, blank: bool) -> None:  # noqa: F811
    set_mode(rig, "manual")
    rig.channel.decision = ConfirmationDecision.DENIED
    tab, snapshot = await opened(rig, other_pages, "defaultaway" + ("+blank" if blank else ""))
    with pytest.raises(ToolError) as caught:
        await rig.actions.press_key(tab.tab_id, "Enter", snapshot_id=snapshot.snapshot_id, mark=mark_of(snapshot, "Recherche"), intent="test", intent_category="submit")
    assert caught.value.code == "confirmation_denied"
    assert other_pages.origin.removeprefix("http://") in rig.channel.texts[0], rig.channel.texts[0]
    assert rig.pages.posts == other_pages.posts == []
