"""`save_page` sur un vrai navigateur : une réponse dans une zone qui défile, les espaces autour des liens, une région de la page.

La page `save-answer.html` porte une réponse de 14 parties (titres, listes imbriquées) dans un conteneur qui défile, entre
un menu latéral et une zone de saisie fixe, rendue de quatre façons. Un fichier auquel il manque une ligne de la réponse
ne doit jamais se dire complet.
"""

from __future__ import annotations

import re

import pytest
from test_actions_integration import Rig, browser_home, launched, other_pages, pages, rig  # noqa: F401 - fixtures

from mcp_server_diwall_browser.output import ToolError

pytestmark = pytest.mark.browser

PARTS = 14
MODES = ["entier", "approche", "virtuel", "paresseux"]


@pytest.fixture(autouse=True)
def _fresh_registry(fresh_secret_registry: None) -> None:
    return None


def expected_lines() -> list[str]:
    lines = ["Réponse de l'assistant", "Fin de la réponse de l'assistant."]
    for n in range(1, PARTS + 1):
        lines += [
            f"Partie {n} de la réponse",
            f"Premier paragraphe de la partie {n}, avec une explication assez longue pour occuper une ligne entière.",
            f"Point A de la partie {n}",
            f"Détail imbriqué A de la partie {n}",
            f"Détail imbriqué B de la partie {n}",
            f"Point B de la partie {n}",
            f"Conclusion de la partie {n}.",
        ]
    return lines


def plain(markdown: str) -> str:
    """Le texte du fichier sans sa syntaxe : en-tête, marques de titre et de liste, adresses de liens et échappements."""
    body = markdown.split("---", 2)[2]
    body = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", body)
    body = re.sub(r"(?m)^\s*(#+|[-*]|\d+\.)\s+", "", body)
    body = re.sub(r"\*\*?", "", body)
    return body.replace("\\", "")


async def save(rig: Rig, page: str, **kw: object):  # noqa: F811
    tab = await rig.registry.open_tab(rig.pages.url(page))
    outcome = await rig.actions.save_page(tab.tab_id, "reponse", **kw)  # type: ignore[arg-type]
    [path] = [item for item in (rig.paths.project / "pages").rglob("*") if item.is_file()]
    return outcome.server, path.read_text(encoding="utf-8")


@pytest.mark.parametrize("mode", MODES)
async def test_an_answer_in_a_scrolling_container_is_kept_whole_or_said_incomplete(rig: Rig, mode: str) -> None:  # noqa: F811
    server, body = await save(rig, f"save-answer.html?rendu={mode}")
    text = plain(body)
    missing = [line for line in expected_lines() if line not in text]
    assert not missing, (server["complete"], server.get("incomplete_reason"), len(missing), missing[:5])
    assert server["complete"] is True, server.get("incomplete_reason")


@pytest.mark.parametrize("mode", MODES)
async def test_the_file_keeps_the_order_of_the_answer_and_each_line_once(rig: Rig, mode: str) -> None:  # noqa: F811
    _server, body = await save(rig, f"save-answer.html?rendu={mode}")
    text = plain(body)
    assert [line for line in re.findall(r"Partie (\d+) de la réponse", text)] == [str(n) for n in range(1, PARTS + 1)]
    assert text.count("Fin de la réponse de l'assistant.") == 1


async def test_the_spaces_around_a_link_are_those_the_page_shows(rig: Rig) -> None:  # noqa: F811
    server, body = await save(rig, "save-links.html")
    text = " ".join(plain(body).split())
    assert "des articles 1792 à 1792-6 et 1646-1." in text
    assert "Voir le texte et la suite ensuite." in text
    assert "mot lien autre fin ici" in text
    assert server["complete"] is True, server.get("incomplete_reason")


async def test_region_main_leaves_the_side_menu_out_and_the_default_keeps_it(rig: Rig) -> None:  # noqa: F811
    server, body = await save(rig, "save-answer.html?rendu=entier", region="main")
    assert "Ancienne question privée" not in body and "Historique" not in body
    assert "Point B de la partie 14" in plain(body) and server["complete"] is True, server.get("incomplete_reason")


async def test_without_a_region_the_side_menu_stays(rig: Rig) -> None:  # noqa: F811
    _server, body = await save(rig, "save-answer.html?rendu=entier")
    assert "Ancienne question privée numéro un" in body


async def test_a_tab_behind_another_keeps_what_the_document_holds_and_says_it_is_hidden(rig: Rig) -> None:  # noqa: F811
    tab = await rig.registry.open_tab(rig.pages.url("save-answer.html?rendu=entier"))
    await rig.registry.open_tab(rig.pages.url("save-links.html"))
    outcome = await rig.actions.save_page(tab.tab_id, "reponse")
    server = outcome.server
    [path] = [item for item in (rig.paths.project / "pages").rglob("*") if item.is_file()]
    text = plain(path.read_text(encoding="utf-8"))
    assert [line for line in expected_lines() if line not in text] == []
    assert server["complete"] is False and server["incomplete_reason"] == "wheel_unanswered"
    assert server["tab_state"] == "hidden"


async def test_a_region_the_page_does_not_have_is_refused_and_writes_nothing(rig: Rig) -> None:  # noqa: F811
    tab = await rig.registry.open_tab(rig.pages.url("save-links.html"))
    with pytest.raises(ToolError) as caught:
        await rig.actions.save_page(tab.tab_id, "reponse", region="search")
    assert caught.value.code == "invalid_arguments" and "search" in caught.value.message
    assert not [item for item in (rig.paths.project / "pages").rglob("*") if item.is_file()]


async def test_a_line_that_changes_while_the_page_scrolls_is_kept_once(rig: Rig) -> None:  # noqa: F811
    _server, body = await save(rig, "save-live.html?forme=minuteur")
    assert body.count("Temps écoulé") == 1
    assert re.findall(r"## Partie (\d+)", body) == [str(n) for n in range(1, 15)]


@pytest.mark.parametrize("shape", ["inverse", "inverse-paresseux"])
async def test_a_container_that_opens_at_its_end_is_kept_whole_and_said_complete(rig: Rig, shape: str) -> None:  # noqa: F811
    server, body = await save(rig, f"save-live.html?forme={shape}")
    assert re.findall(r"## Partie (\d+)", body) == [str(n) for n in range(1, 15)], server
    assert server["complete"] is True, server.get("incomplete_reason")
