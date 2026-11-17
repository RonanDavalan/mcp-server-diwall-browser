"""Ce que le client lit : ``executed`` dans le résultat et dans le journal de chaque outil qui fait un geste, ``effect`` après un clic."""

from __future__ import annotations

from test_server import URL, connected, mark_of, open_and_observe, rig  # noqa: F401 - rig is a fixture

GESTURE_TOOLS = ("click", "fill", "select_option", "press_key", "upload_file", "handle_dialog")


async def test_a_click_refused_before_the_press_says_executed_false_and_a_click_made_says_true(rig) -> None:  # noqa: ANN001, F811
    async with connected(rig) as client:
        tab, observed = await open_and_observe(client, URL)
        snapshot = observed["server"]["snapshot_id"]
        stale = await client.call("click", tab_id=tab, snapshot_id=snapshot, mark=9999)
        made = await client.call("click", tab_id=tab, snapshot_id=snapshot, mark=mark_of(observed, "Envoyer"))
        invalid = await client.call("click", tab_id=tab)
    assert stale["ok"] is False and stale["server"]["executed"] is False and "effect" not in stale["server"]
    assert made["ok"] is True and made["server"]["executed"] is True and made["server"]["effect"] == "none_seen"
    assert invalid["ok"] is False and invalid["server"]["error"]["code"] == "invalid_arguments" and invalid["server"]["executed"] is False


async def test_the_tools_that_do_not_make_a_gesture_carry_no_executed(rig) -> None:  # noqa: ANN001, F811
    async with connected(rig) as client:
        tab, observed = await open_and_observe(client, URL)
        scrolled = await client.call("scroll", tab_id=tab, dy=10)
        status = await client.call("status")
    for result in (observed, scrolled, status):
        assert "executed" not in result["server"] and "effect" not in result["server"]


async def test_the_journal_line_of_each_click_carries_executed_and_the_effect(rig) -> None:  # noqa: ANN001, F811
    async with connected(rig) as client:
        tab, observed = await open_and_observe(client, URL)
        snapshot = observed["server"]["snapshot_id"]
        await client.call("click", tab_id=tab, snapshot_id=snapshot, mark=9999)
        await client.call("click", tab_id=tab, snapshot_id=snapshot, mark=mark_of(observed, "Envoyer"))
    clicks = [line for line in rig.journal_lines() if line["tool"] == "click" and line["result"] != "started"]
    assert [(line["result"], line["executed"]) for line in clicks] == [("element_stale", False), ("ok", True)]
    assert "effect" not in clicks[0] and clicks[1]["effect"] == "none_seen"
