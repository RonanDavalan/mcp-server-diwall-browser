"""L'outil ``observe`` dit où est le focus, même quand il ne rend que l'image par le serveur et le faux navigateur."""

from __future__ import annotations

from test_server import URL, Rig, open_and_observe, rig  # noqa: F401 - rig is a fixture
from test_tools_results import client_of

from mcp_server_diwall_browser.server import create_server



async def test_the_observe_tool_says_the_focus_even_with_the_image_alone(rig: Rig) -> None:  # noqa: F811
    server = create_server(rig.deps())
    async with client_of(server) as client:
        tab, observed = await open_and_observe(client, URL)
        assert observed["server"]["focused"] is None
        target = next(t for t in rig.browser.targets if rig.browser.targets[t].get("page") is not None)
        send = next(e for e in observed["page_content"]["elements"] if e["name"] == "Envoyer")
        page = rig.browser.targets[target]["page"]
        rig.browser.focus[target] = next(el.backend_id for el in page._elements() if el.name == "Envoyer" and el.tag == "BUTTON")
        image_only = await client.call("observe", tab_id=tab, include=["image"])
    assert image_only["ok"] and send["mark"] >= 1
    assert image_only["server"]["focused"] == {"role": "button", "marked": True, "named": True}
    assert image_only["page_content"]["focused"] == {"name": "Envoyer"}
    assert "elements" not in image_only["page_content"] and "tree" not in image_only["page_content"]
