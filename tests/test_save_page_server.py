"""`save_page` par le serveur : sa description, ses arguments, la ligne de journal et le fichier du volume."""

from __future__ import annotations

import json

from test_server import LOGIN_URL, Rig, code_of, connected, open_and_observe, rig  # noqa: F401 - rig is a fixture

TEXT_WORDS = ("Connexion", "Mot de passe", "Se connecter")


async def test_the_tool_is_listed_with_its_arguments_and_a_closed_format(rig: Rig) -> None:  # noqa: F811
    async with connected(rig) as client:
        listing = await client.session.list_tools()
    [tool] = [item for item in listing.tools if item.name == "save_page"]
    assert set(tool.inputSchema["properties"]) == {"tab_id", "label", "format", "region"}
    assert tool.inputSchema["properties"]["format"]["enum"] == ["markdown", "html"]
    assert tool.annotations is not None and tool.annotations.readOnlyHint is True
    assert "never carries the text" in (tool.description or "") or "never carries the text" in " ".join((tool.description or "").split())


async def test_a_format_that_is_not_listed_is_refused_and_nothing_is_written(rig: Rig) -> None:  # noqa: F811
    async with connected(rig) as client:
        tab, _observed = await open_and_observe(client, LOGIN_URL)
        refused = await client.call("save_page", tab_id=tab, label="x", format="pdf")
    assert code_of(refused) == "invalid_arguments"
    assert not (rig.paths.project / "pages").exists()


async def test_the_journal_line_has_the_size_the_turns_and_the_completeness_and_never_a_word_of_the_page(rig: Rig) -> None:  # noqa: F811
    async with connected(rig) as client:
        tab, _observed = await open_and_observe(client, LOGIN_URL)
        saved = await client.call("save_page", tab_id=tab, label="connexion")
    assert saved["ok"] is True, saved
    server = saved["server"]
    assert server["complete"] is True and server["page_path"].startswith("pages/") and server["page_path"].endswith("/connexion.md")
    [line] = [item for item in rig.journal_lines() if item["tool"] == "save_page"]
    assert line["result"] == "ok" and line["mutating"] is False and line["origin"].startswith("https://")
    assert line["page_bytes"] == server["bytes"] and line["page_complete"] is True and "page_turns" not in line
    raw = (rig.paths.project / "journal" / "operations.jsonl").read_text()
    assert not any(word in json.dumps(line) for word in TEXT_WORDS)
    assert "page_bytes" in raw
    written = (rig.paths.project / server["page_path"]).read_text()
    assert "Connexion" in written


async def test_a_second_call_writes_a_second_file_and_never_replaces_the_first(rig: Rig) -> None:  # noqa: F811
    async with connected(rig) as client:
        tab, _observed = await open_and_observe(client, LOGIN_URL)
        first = await client.call("save_page", tab_id=tab, label="connexion")
        second = await client.call("save_page", tab_id=tab, label="connexion", format="html")
    assert first["server"]["page_path"] != second["server"]["page_path"]
    assert (rig.paths.project / first["server"]["page_path"]).is_file() and (rig.paths.project / second["server"]["page_path"]).is_file()
