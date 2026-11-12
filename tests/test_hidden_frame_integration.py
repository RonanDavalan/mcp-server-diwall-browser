"""Un cadre qui ne peint rien ne blanchit pas l'image ; un cadre peint reste masqué en entier."""

from __future__ import annotations

import asyncio
import io

import pytest
from PIL import Image
from test_actions_integration import Rig, browser_home, launched, other_pages, pages, rig  # noqa: F401 - fixtures

from mcp_server_diwall_browser.perception import MASK_COLOUR

pytestmark = pytest.mark.browser


FRAME_BACKGROUND = (255, 204, 0)


def share_of(png: bytes, colour: tuple[int, int, int]) -> float:
    image = Image.open(io.BytesIO(png)).convert("RGB")
    pixels = image.getdata()
    return sum(1 for pixel in pixels if pixel == colour) / len(pixels)


def masked_share(png: bytes) -> float:
    return share_of(png, MASK_COLOUR)


@pytest.mark.parametrize("page", ["frame-hidden.html", "frame-transparent.html"])
async def test_a_frame_that_paints_nothing_leaves_the_image_readable(rig: Rig, page: str) -> None:
    tab = await rig.registry.open_tab(rig.pages.url(page))
    await asyncio.sleep(0.8)
    observation = await rig.perception.observe(tab, image=True)
    assert observation.image_png is not None
    assert masked_share(observation.image_png) < 0.02
    assert observation.server["counters"]["frames_masked"] == 0
    # Ce que le cadre porte ne se peint pas : sans masque, aucun de ses pixels ne doit être dans l'image.
    assert share_of(observation.image_png, FRAME_BACKGROUND) < 0.001


async def test_a_painted_frame_stays_masked(rig: Rig, other_pages) -> None:  # noqa: ANN001
    tab = await rig.registry.open_tab(rig.pages.url("frames.html") + "?autre=" + other_pages.origin)
    await asyncio.sleep(1.0)
    observation = await rig.perception.observe(tab, image=True)
    assert observation.image_png is not None
    assert observation.server["counters"]["frames_masked"] == 2
    assert masked_share(observation.image_png) > 0.2
    assert share_of(observation.image_png, FRAME_BACKGROUND) < 0.001


async def test_the_probe_sees_the_content_of_a_frame_when_nothing_hides_it(rig: Rig) -> None:
    tab = await rig.registry.open_tab(rig.pages.url("frame-content.html"))
    await asyncio.sleep(0.5)
    observation = await rig.perception.observe(tab, image=True)
    assert observation.image_png is not None
    assert share_of(observation.image_png, FRAME_BACKGROUND) > 0.3
