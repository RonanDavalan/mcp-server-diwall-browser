"""Whose download is it, on a real browser: every frame of a tab of the server and every window it opens, never a tab of the operator."""

from __future__ import annotations

import asyncio

import pytest
from test_actions_integration import Rig, other_pages, pages, rig  # noqa: F401 - fixtures
from test_origin_policy_integration import launched  # noqa: F401 - a browser that resolves the names of the test

pytestmark = pytest.mark.browser


async def downloads_of(rig: Rig, start: str, wanted: int) -> list[tuple[str, bool]]:  # noqa: F811
    """The frames that start a download after ``start`` runs in the page, and whether the server says they are its own at that instant."""
    seen: list[tuple[str, bool]] = []
    connection = rig.attachment.connection

    def on_event(method: str, params: dict, session: str | None) -> None:
        if method == "Browser.downloadWillBegin" and session is None:
            seen.append((params["frameId"], rig.registry.owns_frame(params["frameId"])))

    connection.add_event_handler(on_event)
    tab, _snapshot = await rig.open("neutral.html")
    await connection.send("Browser.setDownloadBehavior", {"behavior": "deny", "eventsEnabled": True})
    async with rig.raw(tab) as raw:
        await raw.evaluate(start, gesture=True)
    for _ in range(100):
        if len(seen) >= wanted:
            break
        await asyncio.sleep(0.05)
    return seen


FRAME = "(address => {{ const f = document.createElement('iframe'); f.src = address; document.body.append(f); }})('{url}')"


async def test_a_frame_of_the_page_starts_its_own_download(rig: Rig) -> None:  # noqa: F811
    seen = await downloads_of(rig, FRAME.format(url=rig.pages.url("late.bin")), 1)
    assert [own for _frame, own in seen] == [True]


async def test_a_frame_of_another_site_is_of_the_page_that_holds_it(rig: Rig) -> None:  # noqa: F811
    seen = await downloads_of(rig, FRAME.format(url=rig.pages.url("late.bin").replace("127.0.0.1", "localhost")), 1)
    assert [own for _frame, own in seen] == [True]


@pytest.mark.parametrize(("host", "own"), [("127.0.0.1", True), ("localhost", False)], ids=["same site", "inside a frame of another site"])
async def test_a_frame_inside_a_frame_is_of_the_page_as_far_as_the_browser_announces_it(rig: Rig, host: str, own: bool) -> None:  # noqa: F811
    seen = await downloads_of(rig, FRAME.format(url=rig.pages.url("nested-download.html").replace("127.0.0.1", host)), 1)
    assert [said for _frame, said in seen] == [own]


async def test_a_window_the_page_opens_on_a_file_is_of_the_page_before_the_server_takes_it(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    adopt, begun = rig.registry._adopt, asyncio.Event()

    async def late(*args: object) -> None:
        await begun.wait()
        await adopt(*args)

    monkeypatch.setattr(rig.registry, "_adopt", late)
    seen = await downloads_of(rig, f"window.open('{rig.pages.url('late.bin')}'); 1", 1)
    begun.set()
    assert [own for _frame, own in seen] == [True]


async def test_a_tab_the_server_did_not_open_stays_foreign(rig: Rig) -> None:  # noqa: F811
    created: list[str] = []

    async def operator() -> None:
        await asyncio.sleep(0.3)
        created.append((await rig.attachment.connection.send("Target.createTarget", {"url": rig.pages.url("late.bin")}))["targetId"])

    task = asyncio.ensure_future(operator())
    seen = await downloads_of(rig, "1", 1)
    await task
    assert [own for _frame, own in seen] == [False]
