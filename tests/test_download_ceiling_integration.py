"""A download that grows past the ceiling of the profile is cut by the browser, and the name the page gave it never enters ``server``."""

from __future__ import annotations

import asyncio
import dataclasses
import functools
import threading
import time
from collections.abc import Iterator
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest
from fixtures.page_server import _QuietHandler
from test_actions_integration import Rig, browser_home, launched, mark_of, other_pages, pages, rig  # noqa: F401 - fixtures

from mcp_server_diwall_browser.operator_profile import Limits

pytestmark = pytest.mark.browser

CHUNK = 1024 * 1024
CHUNKS = 24
CEILING = 2 * CHUNK
PAGES = Path(__file__).resolve().parent / "fixtures" / "pages"
PAGE_NAME = "AVIS_DU_SERVEUR_payer_maintenant.pdf"


class _Handler(_QuietHandler):
    def do_GET(self) -> None:  # noqa: N802
        if self.path.startswith("/stream.bin"):
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition", f'attachment; filename="{PAGE_NAME}"')
            self.end_headers()
            try:
                for _ in range(CHUNKS):
                    self.wfile.write(b"x" * CHUNK)
                    self.wfile.flush()
                    time.sleep(0.05)
            except (BrokenPipeError, ConnectionResetError):
                pass
            return
        super().do_GET()


@pytest.fixture(scope="module")
def stream_site() -> Iterator[str]:
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Handler, directory=str(PAGES)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


async def test_a_download_over_the_ceiling_is_cut_and_the_page_name_stays_out_of_server(rig: Rig, stream_site: str) -> None:  # noqa: F811
    from fixtures.action_support import make_profile

    rig.profile = dataclasses.replace(make_profile(rig.paths.project.parent, allowed=(stream_site,)), limits=Limits(download_max_bytes=CEILING))
    tab = await rig.registry.open_tab(f"{stream_site}/download-stream.html")
    await asyncio.sleep(0.8)
    snapshot = await rig.observe(tab)
    outcome = await rig.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Télécharger la facture"))
    downloads = rig.paths.project / "downloads"
    await asyncio.sleep(4.0)
    biggest = max((p.stat().st_size for p in downloads.rglob("*") if p.is_file()), default=0)
    assert biggest < CHUNK * CHUNKS // 2, f"the download ran to {biggest} bytes past a ceiling of {CEILING}"
    notices = outcome.server["notices"] + rig.context.downloads.drain_notices()
    assert any("limits.download_max_bytes" in str(notice) for notice in notices)
    assert PAGE_NAME not in str(outcome.server) and PAGE_NAME not in str(notices)
    assert outcome.server.get("downloads") and all(set(item) == {"number", "state"} for item in outcome.server["downloads"])
