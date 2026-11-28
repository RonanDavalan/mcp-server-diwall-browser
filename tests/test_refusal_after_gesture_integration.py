"""Sur un vrai navigateur : un clic qui charge une autre page et envoie une mesure ; l'envoi refusé, la page a changé et le
message ne dit pas que rien n'a été exécuté, dans aucune langue."""

from __future__ import annotations

import asyncio

import pytest
from test_actions_integration import (  # noqa: F401
    Rig,
    browser_home,
    launched,
    mark_of,
    other_pages,
    pages,
    rig,
)
from test_refusal_after_gesture import NOTHING, REACHED
from test_write_after_window_integration import realistic_waits, third_pages  # noqa: F401

from mcp_server_diwall_browser import i18n
from mcp_server_diwall_browser.confirm import ConfirmationDecision
from mcp_server_diwall_browser.output import ToolError

pytestmark = pytest.mark.browser


@pytest.mark.parametrize("language", sorted(NOTHING))
async def test_refusing_the_sends_of_a_click_that_navigates_does_not_say_that_nothing_was_executed(rig: Rig, language: str) -> None:  # noqa: F811
    tab = await rig.registry.open_tab(rig.pages.url("navigate-and-write.html"))
    snapshot = await rig.observe(tab)
    rig.channel.decision = ConfirmationDecision.DENIED
    i18n.use(language)
    try:
        with pytest.raises(ToolError) as caught:
            await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Search"), intent="search")
    finally:
        i18n.use("en")
    assert caught.value.code == "confirmation_denied"
    assert NOTHING[language] not in caught.value.message and REACHED[language] in caught.value.message, caught.value.message
    await asyncio.sleep(0.6)
    assert [path for path, _body in rig.pages.posts] == []
    assert (await rig.registry.main_frame_info(tab)).url.endswith("/writes.html?found=1")
