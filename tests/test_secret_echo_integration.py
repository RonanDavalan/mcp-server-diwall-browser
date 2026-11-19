"""Un secret que la page recopie en texte est masqué dans l'image comme le champ qui l'a reçu, sur un vrai navigateur."""

from __future__ import annotations

import io

import pytest
from PIL import Image
from test_actions_integration import Rig, browser_home, launched, other_pages, pages, rig  # noqa: F401 - fixtures

from mcp_server_diwall_browser.output import register_secret
from mcp_server_diwall_browser.perception import MASK_COLOUR

pytestmark = pytest.mark.browser


def masked_share(png: bytes) -> float:
    pixels = list(Image.open(io.BytesIO(png)).convert("RGB").getdata())
    return sum(1 for pixel in pixels if pixel == MASK_COLOUR) / len(pixels)


async def test_a_text_that_repeats_a_registered_secret_is_masked_in_the_image(rig: Rig) -> None:  # noqa: F811
    tab = await rig.registry.open_tab(rig.pages.url("echo-secret.html"))
    before = await rig.perception.observe(tab, image=True)
    # Le lissage du texte noir donne quelques pixels de la couleur du masque (20 sur 384 540 mesurés) : aucun masque n'en couvre autant.
    assert before.image_png is not None and masked_share(before.image_png) < 0.001
    register_secret("echo-secret-7Q-browser")
    after = await rig.perception.observe(tab, image=True)
    assert after.image_png is not None and masked_share(after.image_png) > 0.01
    assert "echo-secret-7Q-browser" not in str(after.page_content)


async def test_the_values_of_a_credential_file_the_page_cannot_use_stay_readable_after_a_resolution(rig: Rig) -> None:  # noqa: F811
    from conftest import write_credential
    from test_actions_integration import mark_of

    write_credential(rig.paths, "here.json", allowed_origins=[rig.pages.origin], username="user-here", password="password-of-here-1")
    write_credential(
        rig.paths, "elsewhere.json", allowed_origins=["https://other-site.example.invalid"],
        username="second-site-user-name", password="second-site-secret-value",
    )
    tab, snapshot = await rig.open("credential-oracle.html")
    before = "\n".join(await rig.tree(tab))
    await rig.actions.fill(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Password"), credential_ref={"key": "password"})
    after = "\n".join(await rig.tree(tab))
    assert "second-site-secret-value" in before
    assert "second-site-secret-value" in after and "second-site-user-name" in after, "the page learned which candidate is another site's secret"
