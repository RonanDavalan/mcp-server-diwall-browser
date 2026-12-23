"""The profile the command writes, lived: a local send opens a window, a site that was not named is refused.

The command runs on a new simulated installation; the server then starts on the settings it wrote, with a real browser of the
Chromium family and a fake window program.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest
from fixtures.browser_launcher import LaunchedBrowser
from fixtures.page_server import PageServer
from test_free_setup import document
from test_origin_policy_integration import (  # noqa: F401 - fixtures and helpers of the policy tests
    SECOND_NAME,
    encrypted_directory,
    launched,
    mark_of,
    pages,
    running,
)
from test_setup import Poste, mounted_profile, play
from test_setup_permissions import Script

from mcp_server_diwall_browser import i18n

pytestmark = pytest.mark.browser

WRITTEN = ("origin_policy", "open_local", "check_destinations", "local_model_origins", "permissions", "allowed_origins")


def the_settings_the_command_writes(tmp_path: Path, site: str) -> dict[str, Any]:
    directory = tmp_path / "new-installation"
    directory.mkdir()
    poste = Poste(directory)
    mounted_profile(poste)
    code, _out, err = play(poste, "permissions", "--example", "account-that-matters", prompt=Script(site, "", i18n.text("word_yes", "fr")))
    assert code == 0, err
    written = document(poste)
    assert "limits" not in written
    return {key: written[key] for key in WRITTEN}


async def test_a_local_send_opens_a_window_and_an_unnamed_site_is_refused(tmp_path: Path, launched: LaunchedBrowser, pages: PageServer) -> None:  # noqa: F811
    settings = the_settings_the_command_writes(tmp_path, pages.origin)
    async with running(tmp_path, launched, pages, **settings) as course:
        tab = await course.open(course.at("127.0.0.1", "answer.html", "?mode=form&cas=ok"))
        observed = await course.call("observe", tab_id=tab)
        assert course.window.questions() == []
        refused = await course.call("click", tab_id=tab, snapshot_id=observed["server"]["snapshot_id"], mark=mark_of(observed, "Envoyer"), intent="send")
        sent_after_refusal = len(pages.posts)
        course.window.answer(granted=True)
        observed = await course.call("observe", tab_id=tab)
        accepted = await course.call("click", tab_id=tab, snapshot_id=observed["server"]["snapshot_id"], mark=mark_of(observed, "Envoyer"), intent="send")
        for _ in range(100):
            if len(pages.posts) > sent_after_refusal:
                break
            await asyncio.sleep(0.05)
        asked = len(course.window.questions())
        unnamed = await course.call("open_tab", url=course.at(SECOND_NAME), intent="look")
    assert refused["server"]["error"]["code"] == "confirmation_denied" and sent_after_refusal == 0
    assert accepted["ok"], accepted
    assert len(pages.posts) == 1 and asked == 2
    assert unnamed["server"]["error"]["code"] == "origin_not_allowed" and len(course.window.questions()) == 2
    assert pages.asked_by(SECOND_NAME) == []
