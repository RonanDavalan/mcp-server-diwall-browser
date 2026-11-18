"""Ce que le client lit de la destination d'une écriture : dans le résultat, le journal et ``status`` (le serveur entier, sans navigateur)."""

from __future__ import annotations

from test_server import URL, connected, mark_of, open_and_observe, rig  # noqa: F401 - rig is a fixture

THIRD = "https://aplus.qwen.example.test"


async def test_the_client_reads_the_origin_in_the_result_the_journal_and_status(rig) -> None:  # noqa: ANN001, F811
    rig.window.answer(granted=True)

    async def on_click(target_id: str, hit_id: int) -> None:
        await rig.browser.pause(target_id, "w1", "POST", THIRD + "/collecte?jeton=abc")

    rig.browser.on_click = on_click
    async with connected(rig) as client:
        tab, observed = await open_and_observe(client, URL)
        clicked = await client.call("click", tab_id=tab, snapshot_id=observed["server"]["snapshot_id"], mark=mark_of(observed, "Envoyer"))
        status = await client.call("status")
    named = {"unlisted": [THIRD], "listed": [], "more": 0}
    assert clicked["server"]["gate"]["destinations"] == named
    assert status["server"]["permissions"]["last_request"]["destinations"] == named
    lines = [line for line in rig.journal_lines(started=True) if line.get("tool") == "click"]
    assert [line["gates"]["destinations"] for line in lines if line["result"] in ("requested", "ok")] == [named, named]
    assert "jeton" not in repr(clicked) and "jeton" not in repr(lines)
