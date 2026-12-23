"""The shared workers of a site that carries a credential reach only the sites its file names, and are free again afterwards.

Why this module exists:
    A shared worker outlives the tab that typed the credential and may serve a tab of the operator. Limits left on it after
    that tab is gone would break the operator's site; limits the browser refused to set, or wider than the last credential
    allows, would let the value leave.
"""

from __future__ import annotations

from typing import Any

import pytest
from fixtures.fake_cdp import FakeBrowser, FakeCdp, FakeCdpError, settle
from test_perception import fake, fake_browser, registry  # noqa: F401 - fixtures

from mcp_server_diwall_browser.browser import TabRegistry
from mcp_server_diwall_browser.origin import Origin, origin_of_url

SHOP, BANK, CDN = (origin_of_url(f"https://{name}.example.test/") for name in ("shop", "bank", "cdn"))


async def worker(fake: FakeCdp, browser: FakeBrowser, target: str, site: Origin) -> None:
    info = {"targetId": target, "type": "shared_worker", "url": f"{site.canonical}/worker.js"}
    browser.targets[target] = {"url": info["url"]}
    await fake.emit("Target.targetCreated", {"targetInfo": info})
    await settle()


def limits(browser: FakeBrowser, target: str) -> list[list[str]]:
    """The origins each call left open for this worker, the oldest call first."""
    found = []
    for method, session, params in browser.network_calls:
        if method == "Network.setBlockedURLs" and browser.sessions.get(str(session)) == target:
            found.append(sorted(rule["urlPattern"].removesuffix("/*") for rule in params["urlPatterns"] if not rule["block"]))
    return found


def detached(fake: FakeCdp, browser: FakeBrowser) -> list[str | None]:
    return [browser.sessions.get(m["params"]["sessionId"]) for m in fake.received if m["method"] == "Target.detachFromTarget"]


async def test_the_workers_are_free_again_once_the_tab_is_closed(fake: FakeCdp, fake_browser: FakeBrowser, registry: TabRegistry) -> None:
    await worker(fake, fake_browser, "w1", SHOP)
    tab = await registry.open_tab("https://shop.example.test/")
    await registry.confine_workers(tab, SHOP, frozenset({SHOP}))
    await registry.close_tab(tab.tab_id)
    await settle()
    assert detached(fake, fake_browser) == ["w1"]


async def test_a_document_gone_frees_its_workers_while_another_tab_still_holds_its_own(
    fake: FakeCdp, fake_browser: FakeBrowser, registry: TabRegistry
) -> None:
    await worker(fake, fake_browser, "w1", SHOP)
    await worker(fake, fake_browser, "w2", BANK)
    first = await registry.open_tab("https://shop.example.test/")
    second = await registry.open_tab("https://bank.example.test/")
    await registry.confine_workers(first, SHOP, frozenset({SHOP}))
    await registry.confine_workers(second, BANK, frozenset({BANK}))
    await registry.release_workers(first)
    await settle()
    assert detached(fake, fake_browser) == ["w1"]


async def test_a_second_credential_narrows_a_worker_already_held(fake: FakeCdp, fake_browser: FakeBrowser, registry: TabRegistry) -> None:
    await worker(fake, fake_browser, "w1", SHOP)
    tab = await registry.open_tab("https://shop.example.test/")
    await registry.confine_workers(tab, SHOP, frozenset({SHOP, CDN}))
    await registry.confine_workers(tab, SHOP, frozenset({SHOP}))
    await settle()
    assert limits(fake_browser, "w1")[-1] == [SHOP.canonical]


@pytest.mark.parametrize("refused", ["Network.setBlockedURLs", "Network.enable"])
async def test_a_worker_the_browser_refuses_to_limit_is_closed(
    fake: FakeCdp, fake_browser: FakeBrowser, registry: TabRegistry, refused: str
) -> None:
    await worker(fake, fake_browser, "w1", SHOP)
    tab = await registry.open_tab("https://shop.example.test/")

    def refuse(_params: dict[str, Any], session: str | None) -> Any:
        if fake_browser.sessions.get(str(session)) == "w1":
            raise FakeCdpError(-32602, "Invalid parameters")
        return {}

    fake.on(refused, handler=refuse)
    await registry.confine_workers(tab, SHOP, frozenset({SHOP}))
    await settle()
    assert [m["params"]["targetId"] for m in fake.received if m["method"] == "Target.closeTarget"] == ["w1"]
