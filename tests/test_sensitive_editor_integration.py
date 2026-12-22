"""Un éditeur au libellé sensible, sur un vrai navigateur : ni l'observation, ni le texte entier, ni la page enregistrée, ni l'image."""

from __future__ import annotations

import io

import pytest
from PIL import Image
from test_actions_integration import Rig, browser_home, launched, other_pages, pages, rig  # noqa: F401 - fixtures

pytestmark = pytest.mark.browser

PAGE = "sensitive-editor.html"
SECRETS = ("Kq7-valeur-collee", "Zt4-jeton-colle")


async def test_no_output_holds_the_text_of_a_sensitive_editor(rig: Rig) -> None:  # noqa: F811
    tab, _snapshot = await rig.open(PAGE)
    observation = await rig.perception.observe(tab, image=True, text_limit=0)
    shown = repr(observation.page_content)
    assert not any(secret in shown for secret in SECRETS)
    assert "Bonjour à tous" in shown
    assert [e.get("masked", False) for e in observation.page_content["elements"]] == [True, True, False]
    await rig.actions.save_page(tab.tab_id, "editeur", "markdown")
    [path] = [item for item in (rig.paths.project / "pages").rglob("*") if item.is_file()]
    saved = path.read_text()
    assert not any(secret in saved for secret in SECRETS) and "Bonjour à tous" in saved


async def test_the_image_masks_the_editor_and_what_overflows_it(rig: Rig) -> None:  # noqa: F811
    tab, _snapshot = await rig.open(PAGE)
    async with rig.raw(tab) as raw:
        box = await raw.evaluate(
            "(() => { const r = document.querySelector('[aria-label=Password] div').getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom] })()"
        )
    png = await rig.perception.capture_masked_png(tab)
    image = Image.open(io.BytesIO(png)).convert("RGB")
    left, top, right, bottom = (int(value) for value in box)
    colours = {image.getpixel((x, y)) for x in range(left + 2, right - 2, 7) for y in range(top + 2, bottom - 2, 3)}
    assert (255, 255, 255) not in colours
