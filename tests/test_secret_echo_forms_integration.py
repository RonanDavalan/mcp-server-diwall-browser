"""A typed secret the page copies in another form reaches neither the text nor the image given to the model."""

from __future__ import annotations

import asyncio
import io
import json

import pytest
from conftest import write_credential
from PIL import Image
from test_actions_integration import Rig, browser_home, launched, mark_of, other_pages, pages, rig  # noqa: F401

from mcp_server_diwall_browser.output import finalize
from mcp_server_diwall_browser.perception import MASK_COLOUR

pytestmark = pytest.mark.browser

SECRET = "Zx9-audit-secret-42"
COPIES = ("spaced", "reversed", "zw", "upper", "letters", "entities", "pseudo", "canvas", "svg")


def mask_share(png: bytes, box: dict[str, float], viewport_width: float) -> float:
    """Part des pixels de la boîte qui ont la couleur du masque : près de 1 pour une zone masquée, près de 0 pour un texte lisible."""
    image = Image.open(io.BytesIO(png)).convert("RGB")
    scale = image.width / viewport_width
    region = image.crop((int(box["x"] * scale), int(box["y"] * scale), int((box["x"] + box["width"]) * scale), int((box["y"] + box["height"]) * scale)))
    pixels = list(region.getdata())
    return sum(1 for pixel in pixels if pixel == MASK_COLOUR) / max(1, len(pixels))


async def _typed(rig: Rig):  # noqa: ANN202, F811
    write_credential(rig.paths, "here.json", allowed_origins=[rig.pages.origin], username="user", password=SECRET)
    tab, snapshot = await rig.open("echo-forms.html")
    await rig.actions.fill(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Mot de passe"), credential_ref={"key": "password"})
    await asyncio.sleep(0.5)
    return tab


async def test_no_copy_of_the_secret_is_in_the_text_given_to_the_model(rig: Rig) -> None:  # noqa: F811
    tab = await _typed(rig)
    observation = await rig.perception.observe(tab, image=False, text_limit=20000)
    published = json.dumps(finalize({"ok": True, "server": dict(observation.server), "page_content": observation.page_content}), ensure_ascii=False)
    forms = {
        "exacte": SECRET,
        "espacee": " ".join(SECRET),
        "inversee": SECRET[::-1],
        "separateur_invisible": "​".join(SECRET),
        "majuscules": SECRET.upper(),
    }
    found = [name for name, form in forms.items() if form in published]
    assert found == [], found


@pytest.mark.parametrize("element", COPIES)
async def test_every_copy_of_the_secret_is_masked_in_the_image(rig: Rig, element: str) -> None:  # noqa: F811
    tab = await _typed(rig)
    observation = await rig.perception.observe(tab, image=True, text_limit=20000)
    assert observation.image_png
    async with rig.raw(tab) as raw:
        width = await raw.evaluate("window.innerWidth")
        box = await raw.evaluate(f"(() => {{ const r = document.getElementById('{element}').getBoundingClientRect(); return {{x: r.x, y: r.y, width: r.width, height: r.height}}; }})()")
    assert mask_share(observation.image_png, box, width) > 0.6, f"{element} is readable in the image"


async def test_the_field_itself_stays_masked_as_before(rig: Rig) -> None:  # noqa: F811
    tab = await _typed(rig)
    observation = await rig.perception.observe(tab, image=True)
    assert observation.image_png
    async with rig.raw(tab) as raw:
        width = await raw.evaluate("window.innerWidth")
        box = await raw.evaluate("(() => { const r = document.getElementById('pw').getBoundingClientRect(); return {x: r.x, y: r.y, width: r.width, height: r.height}; })()")
    assert mask_share(observation.image_png, box, width) > 0.6


async def test_a_page_without_a_bound_credential_keeps_its_canvas_and_drawings_in_the_image(rig: Rig) -> None:  # noqa: F811
    """The witness: no identifier is typed in this document, so a drawing stays what the page painted."""
    tab, _snapshot = await rig.open("echo-forms.html")
    async with rig.raw(tab) as raw:
        await raw.evaluate("(() => { const ctx = document.getElementById('canvas').getContext('2d'); for (let i = 0; i < 6; i++) { ctx.fillStyle = ['#c00', '#0a0', '#00c', '#c0c', '#0cc', '#cc0'][i]; ctx.fillRect(i * 100, 0, 100, 60); } })()")
    observation = await rig.perception.observe(tab, image=True)
    assert observation.image_png
    async with rig.raw(tab) as raw:
        width = await raw.evaluate("window.innerWidth")
        box = await raw.evaluate("(() => { const r = document.getElementById('canvas').getBoundingClientRect(); return {x: r.x, y: r.y, width: r.width, height: r.height}; })()")
    assert mask_share(observation.image_png, box, width) < 0.1
