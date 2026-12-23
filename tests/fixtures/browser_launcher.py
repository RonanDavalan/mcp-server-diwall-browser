"""Launch a throw-away Chromium-family browser for the integration tests.

Why this module exists:
    The facts the perception and the actions rely on are measured against a
    real browser. The tests start their own, headless, on a blank profile in
    a temporary directory that is deleted afterwards; they never touch the
    operator's browser nor any existing profile.
"""

from __future__ import annotations

import http.client
import json
import os
import shutil
import socket
import subprocess
import tempfile
import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

CANDIDATES = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "brave-browser")
SKIP_REASON = "aucun navigateur de la famille Chromium trouvé"


def find_browser() -> str | None:
    for name in CANDIDATES:
        path = shutil.which(name)
        if path is not None:
            return path
    return None


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def fetch_version(port: int, timeout: float = 3.0) -> dict[str, Any]:
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        connection.request("GET", "/json/version")
        response = connection.getresponse()
        body = response.read()
        if response.status != 200:
            raise OSError(f"status {response.status}")
        return json.loads(body)
    finally:
        connection.close()


@dataclass
class LaunchedBrowser:
    executable: str
    process: subprocess.Popen[bytes]
    port: int
    profile_dir: str
    version_info: dict[str, Any]

    def stop(self) -> None:
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=10)
        shutil.rmtree(self.profile_dir, ignore_errors=True)


def launch_browser(
    timeout: float = 30.0,
    *,
    home: str | None = None,
    arguments: Sequence[str] = (),
    preferences: dict[str, Any] | None = None,
    headless: bool = True,
) -> LaunchedBrowser | None:
    """Start a headless browser on a free port and a fresh profile; None if none is installed.

    ``home`` replaces the home directory the browser sees, so that what it
    saves by its own defaults (downloads) stays in a temporary directory.
    ``arguments`` are added to the command line, for a test that needs a
    screen of another scale or size. ``preferences`` is written as the
    profile's preferences file before the start: the browser has no
    protocol method for the page zoom, only the default zoom of its profile.
    ``headless=False`` opens a window on the screen the process sees (a virtual one in the measurements that
    need a window).
    """
    executable = find_browser()
    if executable is None:
        return None
    port = free_port()
    profile_dir = tempfile.mkdtemp(prefix="diwall-test-profile-")
    if preferences is not None:
        os.mkdir(os.path.join(profile_dir, "Default"))
        with open(os.path.join(profile_dir, "Default", "Preferences"), "w", encoding="utf-8") as handle:
            json.dump(preferences, handle)
    command = [
        executable,
        *(["--headless=new"] if headless else []),
        f"--remote-debugging-port={port}",
        f"--user-data-dir={profile_dir}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-gpu",
        "--disable-dev-shm-usage",
        # No connection of the browser's own to its vendor's services: the tests must not depend on
        # the network of the machine they run on. The first three ask the browser not to make them;
        # the last two keep the ones it still makes (a few at each start were measured) from leaving
        # the machine: no proxy, and no name but the loopback address resolves.
        "--disable-background-networking",
        "--disable-component-update",
        "--disable-sync",
        "--no-proxy-server",
        # Ni le trousseau de clés du poste : sans service de trousseau qui réponde, le premier chargement attendait 25 s
        # un appel du bus de session, et le navigateur d'essai ne doit de toute façon pas y toucher.
        "--password-store=basic",
        # Ce que `setup browser` donne aussi.
        "--disable-features=FetchLaterAPI",
        "--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1",
    ]
    if os.geteuid() == 0:
        command.append("--no-sandbox")
    command.extend(arguments)
    command.append("about:blank")
    environment = None if home is None else {**os.environ, "HOME": home}
    process = subprocess.Popen(
        command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=environment
    )
    launched = LaunchedBrowser(executable, process, port, profile_dir, {})
    deadline = time.monotonic() + timeout
    while True:
        try:
            launched.version_info = fetch_version(port)
            return launched
        except (OSError, ValueError, http.client.HTTPException):
            if process.poll() is not None or time.monotonic() > deadline:
                launched.stop()
                raise RuntimeError("the test browser did not open its debugging port") from None
            time.sleep(0.1)
