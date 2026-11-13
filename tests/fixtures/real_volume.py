"""Un vrai répertoire chiffré gocryptfs, monté le temps d'un essai, pour les essais qui lancent le vrai processus du serveur.

Le processus du serveur contrôle le montage dans la table du noyau : une double ne l'atteint pas. Sans gocryptfs ni
fusermount, l'essai est sauté.
"""

from __future__ import annotations

import os
import secrets
import shutil
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import pytest

from mcp_server_diwall_browser.mount import PROJECT_DIR_NAME

SKIP_REASON = "gocryptfs ou fusermount3 absent"


@dataclass(frozen=True)
class RealVolume:
    mount_point: Path
    crypt_dir: Path
    project: Path


def available() -> bool:
    return shutil.which("gocryptfs") is not None and (shutil.which("fusermount3") or shutil.which("fusermount")) is not None


@contextmanager
def real_volume(base: Path) -> Iterator[RealVolume]:
    """Crée et monte ``base/vol`` sur ``base/vol.enc`` ; le démonte à la sortie."""
    if not available():
        pytest.skip(SKIP_REASON)
    crypt, mount, password = base / "vol.enc", base / "vol", base / "passfile"
    crypt.mkdir(mode=0o700)
    mount.mkdir(mode=0o700)
    fd = os.open(password, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as handle:
        handle.write(secrets.token_hex(16))
    subprocess.run(["gocryptfs", "-q", "-init", "-scryptn", "10", "-passfile", str(password), str(crypt)], check=True, capture_output=True)
    subprocess.run(["gocryptfs", "-q", "-passfile", str(password), str(crypt), str(mount)], check=True, capture_output=True)
    try:
        project = mount / PROJECT_DIR_NAME
        project.mkdir(mode=0o700)
        yield RealVolume(mount, crypt, project)
    finally:
        subprocess.run([shutil.which("fusermount3") or "fusermount", "-u", str(mount)], check=False, capture_output=True)
