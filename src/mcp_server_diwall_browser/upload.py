"""Le dépôt de fichiers que ``upload_file`` peut envoyer : son répertoire, ses contrôles, sa liste.

Pourquoi ce module existe :
    Attacher un fichier à un formulaire fait partir ce fichier vers un site. Le seul endroit d'où un fichier
    peut partir est un répertoire du volume chiffré où l'opérateur pose lui-même ses fichiers ; le modèle
    nomme un fichier de ce répertoire et n'en lit jamais le contenu. Tout contrôle qui décide si un fichier
    peut partir est ici, à un seul endroit, et se rejoue juste avant la livraison.
"""

from __future__ import annotations

import contextlib
import errno
import hashlib
import os
import stat
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import bounds
from . import i18n
from .mount import PATH_REFUSED, Volume, safe_name
from .output import ToolError

# La seule limite de site mesurée est de 2 Mo ; dix mégaoctets laissent cinq fois cette marge et bornent
# ce qu'un modèle trompé fait partir en un appel. Une constante du code : le profil ne la règle pas.
MAX_UPLOAD_BYTES = 10_485_760
STATUS_LIST_LIMIT = 50
NAME_LIMIT = 120
_CHUNK = 1 << 16
_VOLUME_STATES = frozenset(
    {"encrypted_dir_closed", "encrypted_dir_undetermined", "mount_not_gocryptfs", "mount_unreadable", "project_root_missing"}
)

_MESSAGE_KEYS = {
    "outside_dir": "err_upload_outside_dir",
    "link": "err_upload_link",
    "not_regular": "err_upload_not_regular",
    "too_large": "err_upload_too_large",
    "empty": "err_upload_empty",
    "not_found": "err_upload_not_found",
    "changed": "err_upload_changed",
}


@dataclass(frozen=True)
class DepositFile:
    """Un fichier du dépôt tel que les contrôles l'ont vu : jamais son contenu."""

    name: str
    path: Path
    size: int
    digest: str


def refused(reason: str) -> ToolError:
    return ToolError("upload_file_refused", i18n.say(_MESSAGE_KEYS[reason]), error_fields={"reason": reason})


def ensure_deposit(volume: Volume, directory: Path) -> Path:
    """Le répertoire du dépôt, créé en mode 700 s'il manque, ou un refus : volume fermé, hors du volume, lien, pas privé."""
    return volume.ensure_directory(directory)


def inspect_deposit_file(volume: Volume, directory: Path, name: str) -> DepositFile:
    """Contrôler un fichier du dépôt et le lire pour son empreinte, ou refuser avec la raison."""
    _check_name(name)
    path = ensure_deposit(volume, directory)
    with _opened_directory(path) as descriptor:
        return _examine(descriptor, path, _entry_named(descriptor, name))


def recheck(volume: Volume, directory: Path, expected: DepositFile) -> DepositFile:
    """Rejouer les contrôles juste avant la livraison : un fichier qui n'est plus celui de la fenêtre est refusé."""
    found = inspect_deposit_file(volume, directory, expected.name)
    if (found.size, found.digest) != (expected.size, expected.digest):
        raise refused("changed")
    return found


def describe_deposit(volume: Volume, directory: Path) -> dict[str, Any]:
    """Ce que ``status`` dit du dépôt : l'état, la taille maximale, des noms réduits à des caractères sûrs et des tailles."""
    base: dict[str, Any] = {"state": "ready", "max_bytes": bounds.of("upload_max_bytes", MAX_UPLOAD_BYTES) or 0, "files": [], "omitted": 0}
    try:
        path = ensure_deposit(volume, directory)
    except ToolError as exc:
        if exc.code in _VOLUME_STATES:
            return {**base, "state": "volume_closed"}
        return {**base, "state": "unavailable", "code": exc.code}
    entries: list[dict[str, Any]] = []
    with _opened_directory(path) as descriptor:
        for entry in sorted(os.listdir(descriptor)):
            try:
                info = os.lstat(entry, dir_fd=descriptor)
            except OSError:
                continue
            if stat.S_ISREG(info.st_mode):
                entries.append({"name": safe_name(entry, bounds.unless_open("max_name_chars", NAME_LIMIT) or 255), "size": info.st_size})
    base["files"] = entries[:bounds.of("max_listed_files", STATUS_LIST_LIMIT)]
    base["omitted"] = max(len(entries) - STATUS_LIST_LIMIT, 0)
    return base


def _check_name(name: object) -> None:
    if (
        not isinstance(name, str)
        or name in ("", ".", "..")
        or "/" in name
        or "\x00" in name
        or len(name) > 255
    ):
        raise refused("outside_dir")


@contextlib.contextmanager
def _opened_directory(path: Path) -> Iterator[int]:
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise ToolError(PATH_REFUSED, i18n.say("err_volume_path_link"), extra_server={"mount_reason": "symlink"}) from None
        raise
    try:
        if not stat.S_ISDIR(os.fstat(descriptor).st_mode):
            raise ToolError(PATH_REFUSED, i18n.say("err_volume_path_link"), extra_server={"mount_reason": "not_directory"})
        yield descriptor
    finally:
        os.close(descriptor)


def _entry_named(descriptor: int, name: str) -> str:
    """Le nom réel d'un fichier du dépôt : celui qu'on donne, ou le nom dont la forme sûre est celle qu'on donne."""
    try:
        os.lstat(name, dir_fd=descriptor)
        return name
    except FileNotFoundError:
        pass
    matches = [entry for entry in os.listdir(descriptor) if safe_name(entry, bounds.unless_open("max_name_chars", NAME_LIMIT) or 255) == name]
    if len(matches) != 1:
        raise refused("not_found")
    return matches[0]


def _examine(descriptor: int, directory: Path, name: str) -> DepositFile:
    try:
        info = os.lstat(name, dir_fd=descriptor)
    except FileNotFoundError:
        raise refused("not_found") from None
    if stat.S_ISLNK(info.st_mode):
        raise refused("link")
    if not stat.S_ISREG(info.st_mode):
        raise refused("not_regular")
    if info.st_nlink > 1:
        raise refused("link")
    if info.st_size == 0:
        raise refused("empty")
    ceiling = bounds.of("upload_max_bytes", MAX_UPLOAD_BYTES)
    if ceiling and info.st_size > ceiling:
        raise refused("too_large")
    try:
        handle = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=descriptor)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise refused("link") from None
        raise
    try:
        opened = os.fstat(handle)
        if (opened.st_dev, opened.st_ino) != (info.st_dev, info.st_ino) or not stat.S_ISREG(opened.st_mode):
            raise refused("changed")
        digest = hashlib.sha256()
        read = 0
        while True:
            chunk = os.read(handle, _CHUNK)
            if not chunk:
                break
            read += len(chunk)
            if ceiling and read > ceiling:
                raise refused("too_large")
            digest.update(chunk)
    finally:
        os.close(handle)
    if read != opened.st_size:
        raise refused("changed")
    return DepositFile(name=name, path=directory / name, size=read, digest=digest.hexdigest())
