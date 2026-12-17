"""Un envoi de fichier dont le choix fait écrire la page vers un site hors liste : la fenêtre de la décision est construite avec le fichier."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_actions_integration import Rig, browser_home, launched, mark_of, other_pages, pages, rig  # noqa: F401 - fixtures
from test_upload_integration import CONTENT, depot, files_of  # noqa: F401 - fixtures
from test_write_guard_integration import realistic_waits, third_pages  # noqa: F401 - fixtures

from fixtures.page_server import PageServer

pytestmark = pytest.mark.browser


async def test_a_file_whose_choice_makes_the_page_write_to_an_unlisted_site_asks_a_window_that_names_the_file(
    rig: Rig, depot: Path, third_pages: PageServer  # noqa: F811
) -> None:
    (depot / "cv.pdf").write_bytes(CONTENT)
    tab = await rig.registry.open_tab(rig.pages.url("upload-writes-elsewhere.html") + f"?b={third_pages.origin}")
    snapshot = await rig.observe(tab)
    outcome = await rig.actions.upload_file(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Pièce jointe"), "cv.pdf", intent="attach")
    assert outcome.server["file_name"] == "cv.pdf"
    assert any("La page envoie aussi des informations à d'autres sites." in text for text in rig.channel.texts)
    assert any("cv.pdf" in text for text in rig.channel.texts)
    assert await files_of(rig, tab, "piece") == [["cv.pdf", len(CONTENT)]]
