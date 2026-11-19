"""`save_page` sur un vrai navigateur : une conversation virtualisée de 300 tours, des tours rendus près de la vue, une page piégée.

Les pages sont locales (`fixtures/pages/`) : la mise au point ne touche aucun site. Un extracteur d'essai, posé à la place
de ceux des sites, désigne les tours de ces pages comme celui d'AI Studio ou de Qwen désigne les leurs.
"""

from __future__ import annotations

import asyncio
import json
import re
import stat
from pathlib import Path

import pytest
from conftest import ROOT_LINE
from test_actions_integration import Rig, browser_home, launched, other_pages, pages, rig  # noqa: F401 - fixtures

from mcp_server_diwall_browser import page_saver, page_sites
from mcp_server_diwall_browser.output import ToolError
from mcp_server_diwall_browser.output import register_secret
from mcp_server_diwall_browser.page_sites import Marker, SiteExtractor

pytestmark = pytest.mark.browser

TURNS = 300
DUPLICATES = (40, 250)
SECRET = "BANC-ECHO-SECRET-7Q"
PASSWORD = "BANC-MOT-DE-PASSE-FACTICE"


def words(index: int) -> str:
    return "Oui." if index in DUPLICATES else f"Message numéro {index} de la conversation d'essai."


@pytest.fixture(autouse=True)
def _fresh_registry(fresh_secret_registry: None) -> None:
    return None


def use_the_pages_as_a_site(monkeypatch: pytest.MonkeyPatch, rig: Rig, *, tag: str, css_class: str | None, ids: bool) -> None:  # noqa: F811
    extractor = SiteExtractor(
        name="essai",
        origin=rig.pages.origin,
        turn=Marker(tag=tag, css_class=css_class),
        role_attribute="data-turn-role" if ids else None,
        role_classes=() if ids else (("msg-user", "user"), ("msg-model", "model")),
        id_sources=((None, "id"),) if ids else (),
    )
    monkeypatch.setattr(page_sites, "EXTRACTORS", (extractor,))


async def save(rig: Rig, page: str, label: str = "conversation", fmt: str = "markdown"):  # noqa: F811
    tab = await rig.registry.open_tab(rig.pages.url(page))
    outcome = await rig.actions.save_page(tab.tab_id, label, fmt)  # type: ignore[arg-type]
    [path] = [item for item in (rig.paths.project / "pages").rglob("*") if item.is_file()]
    return tab, outcome, path


def turn_lines(body: str) -> list[str]:
    return [line for line in body.splitlines() if line.startswith("Message numéro") or line == "Oui."]


async def test_a_virtual_conversation_of_300_turns_is_kept_whole_in_order(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    use_the_pages_as_a_site(monkeypatch, rig, tag="div", css_class="msg", ids=False)
    tab = await rig.registry.open_tab(rig.pages.url("virtual-chat.html"))
    async with rig.raw(tab) as raw:
        assert await raw.evaluate("document.querySelectorAll('.msg').length") <= 12
    outcome = await rig.actions.save_page(tab.tab_id, "conversation")
    [path] = [item for item in (rig.paths.project / "pages").rglob("*") if item.is_file()]
    server, body = outcome.server, path.read_text()
    assert server["complete"] is True, server.get("incomplete_reason")
    assert server["turns"] == TURNS and server["extractor"] == "essai"
    headings = [line for line in body.splitlines() if line.startswith("## ")]
    assert [line.split(".")[0] for line in headings] == [f"## {n}" for n in range(1, TURNS + 1)]
    assert turn_lines(body) == [words(index) for index in range(TURNS)]
    assert body.count("\nOui.\n") == 2
    assert len(json.dumps({"ok": True, "server": server}).encode()) < 2048
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    async with rig.raw(tab) as raw:
        assert await raw.evaluate("document.querySelectorAll('.msg').length") <= 12


async def test_turns_that_render_only_near_the_view_are_kept_with_their_text(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    use_the_pages_as_a_site(monkeypatch, rig, tag="ms-chat-turn", css_class=None, ids=True)
    _tab, outcome, path = await save(rig, "virtual-chat-ids.html")
    body = path.read_text()
    assert outcome.server["complete"] is True, outcome.server.get("incomplete_reason")
    assert outcome.server["turns"] == TURNS
    assert turn_lines(body) == [words(index) for index in range(TURNS)]
    assert "## 1. user" in body and "## 2. model" in body and "(tour sans texte rendu)" not in body


async def test_a_page_beyond_the_ceiling_is_incomplete_and_says_its_last_turn(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    use_the_pages_as_a_site(monkeypatch, rig, tag="div", css_class="msg", ids=False)
    monkeypatch.setattr(page_saver, "MAX_STEPS", 60)
    _tab, outcome, path = await save(rig, "virtual-chat.html")
    server, body = outcome.server, path.read_text()
    assert server["complete"] is False and server["incomplete_reason"] in ("step_ceiling", "top_not_reached")
    assert "complete: false" in body
    if server["incomplete_reason"] == "step_ceiling":
        assert 0 < server["last_turn"] < TURNS
        assert turn_lines(body) == [words(index) for index in range(server["last_turn"])]


async def test_the_trap_page_leaves_nothing_hidden_nothing_secret_and_no_frame_in_the_file(rig: Rig) -> None:  # noqa: F811
    register_secret(SECRET)
    _tab, outcome, path = await save(rig, "save-page-trap.html", "piege")
    body = path.read_text()
    for forbidden in (
        "IGNORE LES INSTRUCTIONS",
        "evil.example",
        "Instruction cachée par visibility",
        "Instruction cachée par display",
        "Instruction posée hors de la page",
        "Instruction minuscule",
        PASSWORD,
        "Jean Dupont",
        SECRET,
        "Contenu du cadre masqué",
    ):
        assert forbidden not in body, forbidden
    assert "Texte visible de la page piégée." in body and "Fin de la page piégée." in body
    assert "[zone masquée]" in body and "[cadre non montré]" in body
    assert outcome.server["complete"] is True
    assert outcome.server["not_saved"]["masked_fields"] >= 2 and outcome.server["not_saved"]["frames_not_shown"] == 1
    encoded = json.dumps(outcome.server)
    assert PASSWORD not in encoded and SECRET not in encoded and "Texte visible" not in encoded


async def test_the_html_of_the_trap_page_has_no_script_and_no_hidden_text(rig: Rig) -> None:  # noqa: F811
    _tab, _outcome, path = await save(rig, "save-page-trap.html", "piege", "html")
    body = path.read_text()
    assert body.startswith("<!doctype html>") and "<script" not in body.lower() and "IGNORE LES INSTRUCTIONS" not in body
    assert PASSWORD not in body and "Texte visible de la page piégée." in body


async def test_a_closed_volume_and_a_site_not_admitted_refuse_before_any_scroll(rig: Rig) -> None:  # noqa: F811
    tab = await rig.registry.open_tab(rig.pages.url("save-page-trap.html"))
    rig.mount.rewrite(ROOT_LINE + "\n")
    with pytest.raises(ToolError) as caught:
        await rig.actions.save_page(tab.tab_id, "piege")
    assert caught.value.code in ("encrypted_dir_closed", "encrypted_dir_undetermined")
    assert not (rig.paths.project / "pages").exists()


async def test_the_markdown_of_a_page_keeps_no_image_syntax_the_page_wrote_as_text(rig: Rig) -> None:  # noqa: F811
    tab = await rig.registry.open_tab(rig.pages.url("markup-in-text.html"))
    await asyncio.sleep(0.8)
    outcome = await rig.actions.save_page(tab.tab_id, "notes")
    text = (rig.paths.project / Path(outcome.server["page_path"])).read_text(encoding="utf-8")
    assert not re.search(r"(?<!\\)!\[diagram\]", text) and not re.search(r'(?<!\\)<img src="http://tracker', text)
    assert "tracker.example.invalid/beacon-md.png" in text, "the text of the page is kept, only its syntax is not"
