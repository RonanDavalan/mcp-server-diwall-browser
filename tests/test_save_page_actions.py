"""`save_page` par `Actions` : le volume, l'origine, le fichier, le journal et ce que le résultat porte ou ne porte pas.

La page est une page simulée qui défile dans la fenêtre : le parcours tourne la vraie molette du faux navigateur et relit
le vrai instantané ; la conversation virtualisée se mesure dans `test_save_page.py` et sur un navigateur dans
`test_save_page_integration.py`.
"""

from __future__ import annotations

import json
import stat

import pytest
from fixtures.page_model import El, Page, field_input, text
from test_actions import ORIGIN, URL, Bench, bench, make_profile, refused  # noqa: F401 - fixture

from mcp_server_diwall_browser.output import register_secret

PARAGRAPHS = 30


def long_page() -> Page:
    blocks = [
        El("P", box=(0, 40 + 90 * index, 600, 40), children=[text(f"Paragraphe {index} de l'article d'essai", (0, 40 + 90 * index, 500, 20))])
        for index in range(PARAGRAPHS)
    ]
    heading = El("H1", box=(0, 0, 600, 30), children=[text("Titre de l'article", (0, 0, 300, 20))])
    return Page("Article d'essai", [El("BODY", box=(0, 0, 800, 3000), children=[heading, *blocks])], content_size=(800, 40 + 90 * PARAGRAPHS))


def pages_of(bench: Bench) -> list:
    root = bench.paths.project / "pages"
    return sorted(root.rglob("*")) if root.exists() else []


@pytest.fixture(autouse=True)
def _fresh_registry(fresh_secret_registry: None) -> None:
    return None


async def test_a_long_page_is_walked_whole_and_written_in_the_encrypted_directory(bench: Bench) -> None:
    tab, _snapshot = await bench.show(long_page())
    outcome = await bench.actions.save_page(tab.tab_id, "../../Article final")
    server = outcome.server
    [path] = [p for p in pages_of(bench) if p.is_file()]
    assert path.suffix == ".md" and path.name == server["page_file"] and "/" not in server["page_file"]
    assert server["page_path"] == path.relative_to(bench.paths.project).as_posix() and server["page_path"].startswith("pages/")
    assert stat.S_IMODE(path.stat().st_mode) == 0o600 and stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    body = path.read_text()
    assert server["complete"] is True, server.get("incomplete_reason")
    assert server["turns"] is None and server["extractor"] is None
    assert [f"Paragraphe {index} de l'article d'essai" for index in range(PARAGRAPHS)] == [
        line for line in body.splitlines() if line.startswith("Paragraphe")
    ]
    assert "# Titre de l'article" in body and server["bytes"] == len(body.encode()) and server["steps"] > 0
    assert server["origin"] == ORIGIN


async def test_the_result_carries_no_word_of_the_page(bench: Bench) -> None:
    tab, _snapshot = await bench.show(long_page())
    outcome = await bench.actions.save_page(tab.tab_id, "article")
    encoded = json.dumps(outcome.server)
    for word in ("Paragraphe", "article d'essai", "Titre de l'article"):
        assert word not in encoded
    assert len(json.dumps({"ok": True, "server": outcome.server}).encode()) < 2048


async def test_the_html_format_writes_a_document_with_no_script(bench: Bench) -> None:
    tab, _snapshot = await bench.show(long_page())
    outcome = await bench.actions.save_page(tab.tab_id, "article", "html")
    [path] = [p for p in pages_of(bench) if p.is_file()]
    body = path.read_text()
    assert path.suffix == ".html" and body.startswith("<!doctype html>") and "<script" not in body.lower()
    assert "Paragraphe 7 de l&#x27;article d&#x27;essai" in body or "Paragraphe 7 de l'article d'essai" in body
    assert outcome.server["not_saved"] == {"masked_fields": 0, "frames_not_shown": 0, "partial_blocks": 0, "images_not_inlined": 0}


async def test_the_call_counts_as_one_action_and_its_steps_do_not(bench: Bench) -> None:
    tab, _snapshot = await bench.show(long_page())
    before = bench.pacer.counters()["actions"]
    outcome = await bench.actions.save_page(tab.tab_id, "article")
    assert outcome.server["steps"] > 3
    assert bench.pacer.counters()["actions"] == before + 1


async def test_a_closed_volume_refuses_before_any_read_or_scroll(bench: Bench) -> None:
    tab, _snapshot = await bench.show(long_page())
    bench.close_volume()
    reads = bench.cdp.methods().count("DOMSnapshot.captureSnapshot")
    wheels = len([event for event in bench.browser.mouse if event[1].get("type") == "mouseWheel"])
    await refused("encrypted_dir_closed", bench.actions.save_page(tab.tab_id, "article"))
    assert bench.cdp.methods().count("DOMSnapshot.captureSnapshot") == reads
    assert len([event for event in bench.browser.mouse if event[1].get("type") == "mouseWheel"]) == wheels
    assert pages_of(bench) == []


async def test_a_site_the_operator_does_not_admit_refuses_before_any_read_or_scroll(bench: Bench) -> None:
    tab, _snapshot = await bench.show(long_page())
    bench.profile = make_profile(bench.tmp, allowed=("https://other.example.test",))
    reads = bench.cdp.methods().count("DOMSnapshot.captureSnapshot")
    error = await refused("origin_not_allowed", bench.actions.save_page(tab.tab_id, "article"))
    assert bench.cdp.methods().count("DOMSnapshot.captureSnapshot") == reads
    assert pages_of(bench) == [] and "Paragraphe" not in error.message


async def test_a_tab_the_server_does_not_own_is_refused(bench: Bench) -> None:
    await refused("tab_not_owned", bench.actions.save_page("ABSENT", "article"))


async def test_a_password_a_secret_and_a_field_never_reach_the_file_and_not_saved_counts_them(bench: Bench) -> None:
    register_secret("echo-secret-7Q")
    body = [
        El("P", box=(0, 0, 600, 40), children=[text("Début du formulaire", (0, 0, 300, 20))]),
        field_input("Mot de passe", (0, 50, 200, 20), attrs={"type": "password"}, value="hunter2-secret"),
        field_input("Nom", (0, 80, 200, 20), value="Jean Dupont"),
        El("P", box=(0, 110, 600, 40), children=[text("Votre jeton est echo-secret-7Q à garder", (0, 110, 400, 20))]),
        El("IFRAME", attrs={"sandbox": ""}, box=(0, 160, 300, 100), children=[]),
    ]
    tab, _snapshot = await bench.show(Page("Formulaire", [El("BODY", box=(0, 0, 800, 600), children=body)]))
    outcome = await bench.actions.save_page(tab.tab_id, "formulaire")
    [path] = [p for p in pages_of(bench) if p.is_file()]
    content = path.read_text()
    for forbidden in ("hunter2-secret", "Jean Dupont", "echo-secret-7Q"):
        assert forbidden not in content and forbidden not in json.dumps(outcome.server)
    assert "Début du formulaire" in content and "[zone masquée]" in content and "[cadre non montré]" in content
    assert outcome.server["not_saved"]["masked_fields"] == 2 and outcome.server["not_saved"]["frames_not_shown"] == 1


async def test_a_tab_behind_another_gets_no_wheel_and_the_file_says_so_without_calling_it_whole(bench: Bench) -> None:
    tab, _snapshot = await bench.show(long_page())
    bench.browser.hidden.add(tab.target_id)
    wheels = len([event for event in bench.browser.mouse if event[1].get("type") == "mouseWheel"])
    outcome = await bench.actions.save_page(tab.tab_id, "article")
    assert outcome.server["complete"] is False and outcome.server["incomplete_reason"] == "wheel_unanswered"
    assert any(notice.startswith("tab_in_background") for notice in outcome.server["notices"])
    assert len([event for event in bench.browser.mouse if event[1].get("type") == "mouseWheel"]) == wheels
    [path] = [p for p in pages_of(bench) if p.is_file()]
    assert "Paragraphe 0 de l'article d'essai" in path.read_text()
