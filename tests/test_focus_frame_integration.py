"""A frame of another site that takes the focus never receives what the server types or presses, and a gesture that cannot show it
reached its field is refused.

The frame asks for the focus every 15 ms. What it receives leaves the browser: it reports the text and the keys it sees to its own
site, the second site of the bench (127.0.0.2, another process). Each case plays several tries because the theft is a race.
"""

from __future__ import annotations

import asyncio
import collections
from collections.abc import Iterator
from pathlib import Path

import pytest
from conftest import write_credential
from fixtures.action_support import make_profile
from fixtures.browser_launcher import SKIP_REASON, LaunchedBrowser, launch_browser
from fixtures.page_server import PageServer
from test_actions_integration import (  # noqa: F401 - fixtures
    Rig,
    browser_home,
    mark_of,
    pages,
    rig,
)

from mcp_server_diwall_browser.confirm import ConfirmationDecision
from mcp_server_diwall_browser.output import ToolError

pytestmark = pytest.mark.browser

SECRET = "Zx9-audit-secret-42"
NOTE = "Livrer chez Mme Martin"
TRIES = 10
THIEF = "focus-thief-frame.html?period=15"
ENTER_THIEF = "focus-thief-enter-frame.html?period=15"


@pytest.fixture(scope="module")
def launched(browser_home: Path) -> Iterator[LaunchedBrowser]:  # noqa: F811
    """A browser that also reaches 127.0.0.2: a second site, in another process, as a real third-party frame is."""
    browser = launch_browser(home=str(browser_home), arguments=["--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1 , EXCLUDE 127.0.0.2"])
    if browser is None:
        pytest.skip(SKIP_REASON)
    yield browser
    browser.stop()


@pytest.fixture(scope="module")
def other_pages() -> Iterator[PageServer]:  # noqa: F811
    with PageServer(host="127.0.0.2") as server:
        yield server


async def _value(rig: Rig, tab, element: str) -> str:  # noqa: ANN001
    async with rig.raw(tab) as raw:
        return str(await raw.evaluate(f"document.getElementById('{element}').value"))


async def _type_with_frame(
    rig: Rig, pages: PageServer, other_pages: PageServer, tmp_path: Path, *, secret: bool, typing: str, query: str, frame: str = THIEF
) -> dict[str, object]:
    """TRIES essais : le cadre d'un autre site (``frame``, ``query`` pour la page qui le pose) reprend le focus ; ce que le champ et le cadre ont reçu."""
    rig.profile = make_profile(tmp_path, allowed=(pages.origin,))
    write_credential(rig.paths, "ici.json", allowed_origins=[pages.origin], username="user", password=SECRET)
    outcomes: collections.Counter[str] = collections.Counter()
    leaks = filled = ok_with_a_leak = 0
    for _ in range(TRIES):
        other_pages.requests.clear()
        target = other_pages.url(frame) if frame else ""
        address = pages.url(f"focus-thief-main.html?x=1&frame={target}&{query}") if target else pages.url("focus-thief-main.html?x=1")
        tab = await rig.registry.open_tab(address)
        await asyncio.sleep(0.6)
        snapshot = await rig.observe(tab)
        try:
            if secret:
                await rig.actions.fill(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Mot de passe"), credential_ref={"key": "password"})
                element, expected = "pw", SECRET
            else:
                await rig.actions.fill(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Note de livraison"), text=NOTE, typing=typing)
                element, expected = "note", NOTE
            outcomes["ok"] += 1
            said_ok = True
        except ToolError as error:
            outcomes[error.code] += 1
            element, expected = ("pw", SECRET) if secret else ("note", NOTE)
            said_ok = False
        await asyncio.sleep(0.3)
        leaked = bool([p for _h, p in other_pages.requests if p.startswith(("/got", "/key"))])
        leaks += leaked
        filled += await _value(rig, tab, element) == expected
        ok_with_a_leak += said_ok and leaked
        await rig.registry.close_tab(tab.tab_id)
    return {"tries": TRIES, "answers": dict(outcomes), "leaks": leaks, "filled": filled, "ok_with_a_leak": ok_with_a_leak}


# --- the witness: nothing in the way, the secret and the text arrive ----------------------------------------------


@pytest.mark.parametrize("secret,typing", [(True, "insert"), (False, "insert"), (False, "keys")])
async def test_without_a_frame_the_field_receives_what_is_typed(
    rig: Rig, pages: PageServer, other_pages: PageServer, tmp_path: Path, secret: bool, typing: str
) -> None:
    result = await _type_with_frame(rig, pages, other_pages, tmp_path, secret=secret, typing=typing, query="", frame="")
    assert result["filled"] == TRIES and result["leaks"] == 0 and result["answers"] == {"ok": TRIES}, result


# --- the defect: a frame that asks for the focus every 15 ms --------------------------------------------------------


@pytest.mark.parametrize("secret,typing", [(True, "insert"), (False, "insert"), (False, "keys")])
async def test_a_frame_of_another_site_that_asks_for_the_focus_receives_nothing_and_the_field_is_filled(
    rig: Rig, pages: PageServer, other_pages: PageServer, tmp_path: Path, secret: bool, typing: str
) -> None:
    result = await _type_with_frame(rig, pages, other_pages, tmp_path, secret=secret, typing=typing, query="")
    assert result["leaks"] == 0, result
    assert result["filled"] == TRIES and result["answers"] == {"ok": TRIES}, result


# --- neighbouring forms the report does not show --------------------------------------------------------------------


@pytest.mark.parametrize(
    "query",
    [
        "when=focus",  # the frame is added by the page when the field takes the focus, after the server checked who has it
        "when=late",  # the frame arrives 100 ms after the load
        "where=open",  # the frame lives in an open shadow root
        "tag=object",
        "tag=embed",
    ],
)
@pytest.mark.parametrize("secret,typing", [(True, "insert"), (False, "keys")])
async def test_a_frame_that_arrives_later_or_hides_in_a_shadow_root_or_is_not_an_iframe_receives_nothing(
    rig: Rig, pages: PageServer, other_pages: PageServer, tmp_path: Path, query: str, secret: bool, typing: str
) -> None:
    result = await _type_with_frame(rig, pages, other_pages, tmp_path, secret=secret, typing=typing, query=query)
    assert result["leaks"] == 0 and result["ok_with_a_leak"] == 0, result
    assert result["filled"] == TRIES, result


@pytest.mark.parametrize("secret,typing", [(True, "insert"), (False, "insert"), (False, "keys")])
async def test_a_frame_that_takes_the_window_focus_first_receives_nothing(
    rig: Rig, pages: PageServer, other_pages: PageServer, tmp_path: Path, secret: bool, typing: str
) -> None:
    result = await _type_with_frame(
        rig, pages, other_pages, tmp_path, secret=secret, typing=typing, query="", frame="focus-thief-frame.html?period=15&how=window"
    )
    assert result["leaks"] == 0 and result["filled"] == TRIES, result


@pytest.mark.parametrize("secret,typing", [(True, "insert"), (False, "insert"), (False, "keys")])
async def test_a_frame_the_server_cannot_reach_never_gets_an_ok(
    rig: Rig, pages: PageServer, other_pages: PageServer, tmp_path: Path, secret: bool, typing: str
) -> None:
    """A frame in a closed shadow root cannot be found from the page: when it wins the focus, the answer is a refusal, never ``ok``."""
    result = await _type_with_frame(rig, pages, other_pages, tmp_path, secret=secret, typing=typing, query="where=closed")
    assert result["ok_with_a_leak"] == 0, result


@pytest.mark.parametrize("tag", ["fencedframe", "portal"])
async def test_the_other_frame_elements_are_treated_like_iframes(
    rig: Rig, pages: PageServer, other_pages: PageServer, tmp_path: Path, tag: str
) -> None:
    result = await _type_with_frame(rig, pages, other_pages, tmp_path, secret=True, typing="insert", query=f"tag={tag}")
    assert result["leaks"] == 0 and result["filled"] == TRIES, result


# --- the same race for a confirmed Enter key ------------------------------------------------------------------------


@pytest.mark.parametrize("query", ["", "when=focus", "where=open", "when=late"])
async def test_a_confirmed_enter_does_not_land_in_a_frame_of_another_site(
    rig: Rig, pages: PageServer, other_pages: PageServer, tmp_path: Path, query: str
) -> None:
    rig.profile = make_profile(tmp_path, allowed=(pages.origin,))
    rig.channel.decision = ConfirmationDecision.GRANTED
    counted: collections.Counter[str] = collections.Counter()
    in_frame_with_ok = 0
    for _ in range(2 * TRIES):
        other_pages.requests.clear()
        pages.posts.clear()
        tab = await rig.registry.open_tab(pages.url(f"focus-thief-main.html?frame={other_pages.url(ENTER_THIEF)}&{query}"))
        await asyncio.sleep(0.6)
        snapshot = await rig.observe(tab)
        try:
            await rig.actions.press_key(tab.tab_id, "Enter", snapshot_id=snapshot.snapshot_id, mark=mark_of(snapshot, "Payer maintenant"))
            outcome = "ok"
        except ToolError as error:
            outcome = error.code
        await asyncio.sleep(0.5)
        in_frame = bool(other_pages.asked_by("") and [p for _h, p in other_pages.requests if p.startswith("/entered")])
        on_page = pages.posted("paid") > 0
        counted[f"{outcome}|frame={in_frame}|page={on_page}"] += 1
        in_frame_with_ok += outcome == "ok" and in_frame
        await rig.registry.close_tab(tab.tab_id)
    assert not any("frame=True" in key for key in counted), dict(counted)
    assert in_frame_with_ok == 0
    assert set(counted) == {"ok|frame=False|page=True"}, dict(counted)


# --- what the gesture leaves behind ---------------------------------------------------------------------------------


async def test_the_frame_owner_is_shown_again_exactly_as_it_was_and_the_frame_is_not_reloaded(
    rig: Rig, pages: PageServer, other_pages: PageServer, tmp_path: Path
) -> None:
    rig.profile = make_profile(tmp_path, allowed=(pages.origin,))
    other_pages.requests.clear()
    tab = await rig.registry.open_tab(pages.url(f"focus-thief-main.html?frame={other_pages.url(THIEF)}"))
    await asyncio.sleep(0.8)
    async with rig.raw(tab) as raw:
        await raw.evaluate("document.querySelector('iframe').style.display = 'inline-block'")
        before = await raw.evaluate("document.querySelector('iframe').getAttribute('style')")
    snapshot = await rig.observe(tab)
    await rig.actions.fill(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Note de livraison"), text=NOTE)
    async with rig.raw(tab) as raw:
        after = await raw.evaluate("document.querySelector('iframe').getAttribute('style')")
        box = await raw.evaluate("(() => { const r = document.querySelector('iframe').getBoundingClientRect(); return [r.width, r.height]; })()")
    assert after == before and box == [302, 82]
    assert len([p for _h, p in other_pages.requests if p.startswith("/sees")]) == 1, "the frame was loaded again"
