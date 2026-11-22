"""`status` nomme toutes les origines d'une courte liste ; d'une longue, seules celles à régime particulier, le reste est compté."""

from __future__ import annotations

from dataclasses import replace

import pytest
from test_server_session import Wiring, wiring  # noqa: F401 - fixture

from mcp_server_diwall_browser.origin import parse_origin
from mcp_server_diwall_browser.server import ToolContext
from mcp_server_diwall_browser.tools import status as status_tool


async def server_block(wiring: Wiring, monkeypatch: pytest.MonkeyPatch, count: int, confirm: tuple[str, ...] = ()) -> dict:
    profile = wiring.state.profile()
    origins = tuple(parse_origin(f"https://site{index}.example.test") for index in range(count))
    declared = replace(profile, allowed_origins=origins, confirm_each_change=tuple(parse_origin(text) for text in confirm))
    monkeypatch.setattr(wiring.state, "profile", lambda: declared)
    structured, _image = await status_tool.run(ToolContext(wiring.state, None))
    return structured["server"]


async def test_a_short_list_is_named_in_full(wiring: Wiring, monkeypatch: pytest.MonkeyPatch) -> None:
    server = await server_block(wiring, monkeypatch, 5)
    assert len(server["allowed_origins"]) == 5 and "allowed_origins_count" not in server


async def test_a_long_list_is_counted_and_keeps_the_origins_with_a_particular_setting(wiring: Wiring, monkeypatch: pytest.MonkeyPatch) -> None:
    server = await server_block(wiring, monkeypatch, 120, confirm=("https://site7.example.test",))
    assert server["allowed_origins_count"] == 120
    assert [entry["origin"] for entry in server["allowed_origins"]] == ["https://site7.example.test"]
    assert "origin_not_allowed" in server["allowed_origins_note"]
