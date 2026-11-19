"""Every element that carries another site's document is masked in the published image, whatever the page does to how it shows."""

from __future__ import annotations

import asyncio
import io
from collections.abc import Iterator
from pathlib import Path

import pytest
from fixtures.browser_launcher import SKIP_REASON, LaunchedBrowser, launch_browser
from fixtures.page_server import PageServer
from PIL import Image
from test_actions_integration import Rig, browser_home, pages, rig  # noqa: F401 - fixtures

pytestmark = pytest.mark.browser


@pytest.fixture(scope="module")
def launched(browser_home: Path) -> Iterator[LaunchedBrowser]:  # noqa: F811
    browser = launch_browser(home=str(browser_home), arguments=["--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1 , EXCLUDE 127.0.0.2"])
    if browser is None:
        pytest.skip(SKIP_REASON)
    yield browser
    browser.stop()


@pytest.fixture(scope="module")
def other_pages() -> Iterator[PageServer]:
    with PageServer(host="127.0.0.2") as server:
        yield server


def magenta(png: bytes) -> int:
    """The pixels of the other site's page, whose background is magenta."""
    image = Image.open(io.BytesIO(png)).convert("RGB")
    return sum(1 for r, g, b in image.getdata() if r > 190 and g < 70 and b > 190)


@pytest.mark.parametrize(
    "page,shown",
    [
        ("frame-owner-iframe", False),
        ("frame-owner-object", False),
        ("frame-owner-embed", False),
        ("frame-owner-faint", False),
        ("frame-owner-clear", False),
    ],
)
async def test_no_pixel_of_another_sites_page_reaches_the_published_image(rig: Rig, pages: PageServer, other_pages: PageServer, page: str, shown: bool) -> None:
    tab = await rig.registry.open_tab(pages.url(f"{page}.html?victim={other_pages.origin}"))
    await asyncio.sleep(1.5)
    observation = await rig.perception.observe(tab, image=True)
    assert observation.image_png is not None
    assert (magenta(observation.image_png) > 1000) is shown
