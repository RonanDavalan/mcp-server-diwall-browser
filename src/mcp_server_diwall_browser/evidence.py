"""Preuves des actions irréversibles et fichiers téléchargés, à l'intérieur du volume chiffré seulement.

Pourquoi ce module existe :
    Une capture d'une page authentifiée ou un document téléchargé, écrits pendant que le volume est
    fermé, atterrissent en clair sur le disque. Les preuves et les téléchargements passent donc par la
    façade du volume, qui contrôle le montage à chaque écriture et n'a aucun repli ; un téléchargement
    est nommé par le navigateur avec un identifiant, puis renommé d'après la suggestion de la page
    réduite à des caractères sûrs, si bien qu'aucun texte de la page ne devient jamais un chemin.
"""

from __future__ import annotations

import asyncio
import datetime
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .cdp import CdpConnection, CdpError
from .mount import Volume, safe_name
from .output import ToolError

EVIDENCE_DIR = "evidence"
DOWNLOADS_DIR = "downloads"
PAGES_DIR = "pages"
BEFORE = "before"
AFTER = "after"
MANUAL_PREFIX = "manual-"
# Combien de téléchargements ``status`` rend, et combien de temps un geste attend qu'un téléchargement qu'il a lancé finisse.
RECENT_DOWNLOADS = 10
DOWNLOAD_FINISH_WAIT_S = 2.0
DOWNLOAD_BEGIN_WAIT_S = 0.5
IN_PROGRESS = "in_progress"
COMPLETED = "completed"
CANCELED = "canceled"

IN_PROGRESS_NOTICE = (
    "un téléchargement est encore en cours : le fichier arrivera dans le répertoire chiffré sous son nom final quand il sera fini, "
    "il ne se lit pas avant ; status donne son état"
)

if TYPE_CHECKING:
    from .browser import Tab, TabRegistry

_log = logging.getLogger(__name__)


def _today() -> str:
    return datetime.date.today().isoformat()


class EvidenceWriter:
    """Écrit les captures sous ``evidence/<AAAA-MM-JJ>/<operation_id>/`` ; n'en purge jamais."""

    def __init__(self, volume: Volume, *, today: Callable[[], str] = _today) -> None:
        self._volume = volume
        self.today = today

    def write(self, operation_id: str, name: str, png: bytes) -> Path:
        parts = (EVIDENCE_DIR, self.today(), safe_name(operation_id))
        self._volume.ensure_dir(*parts)
        return self._volume.write_new(*parts, f"{safe_name(name)}.png", data=png)

    def before(self, operation_id: str, png: bytes) -> Path:
        return self.write(operation_id, BEFORE, png)

    def after(self, operation_id: str, png: bytes) -> Path:
        return self.write(operation_id, AFTER, png)

    def manual(self, operation_id: str, label: str, png: bytes) -> Path:
        return self.write(operation_id, MANUAL_PREFIX + safe_name(label), png)

    def open_pages(self, operation_id: str) -> None:
        """Refuser, avant toute lecture, un enregistrement de page quand le volume est fermé ; le répertoire de l'opération existe ensuite."""
        self._volume.ensure_dir(PAGES_DIR, safe_name(operation_id))

    def page(self, operation_id: str, label: str, extension: str, data: bytes) -> Path:
        """Écrire le fichier d'une page sous ``pages/<operation_id>/<label>.<extension>`` ; un nom existant n'est jamais écrasé."""
        parts = (PAGES_DIR, safe_name(operation_id))
        self._volume.ensure_dir(*parts)
        return self._volume.publish_new(*parts, f"{safe_name(label)}.{extension}", data=data)


class DownloadManager:
    """Envoie les téléchargements dans le volume, ou les interdit quand il est fermé."""

    def __init__(self, volume: Volume, connection: CdpConnection) -> None:
        self._volume = volume
        self._connection = connection
        self._directory: tuple[str, ...] | None = None
        self._pending: dict[str, tuple[tuple[str, ...], str]] = {}
        self._notices: list[str] = []
        self._begun = asyncio.Event()
        # Téléchargements que le navigateur a annoncés et pour lesquels il n'a pas encore rapporté de première progression.
        self._unacknowledged: set[str] = set()
        # Chaque téléchargement annoncé : son état et son nom (celui que la page propose, puis le nom final), dans l'ordre.
        self._reports: dict[str, dict[str, str]] = {}
        # Ceux que le geste en cours a lancés, pour le résultat de ce geste.
        self._operation: list[str] = []
        self._acknowledged = asyncio.Event()
        self._acknowledged.set()
        connection.add_event_handler(self._on_event)

    async def prepare(self, operation_id: str) -> str:
        """Avant un geste qui peut déclencher un téléchargement : où il irait, ou ``deny``."""
        parts = (DOWNLOADS_DIR, safe_name(operation_id))
        self._begun.clear()
        self._unacknowledged.clear()
        self._acknowledged.set()
        self._operation = []
        try:
            directory = self._volume.ensure_dir(*parts)
        except ToolError:
            self._directory = None
            await self._connection.send("Browser.setDownloadBehavior", {"behavior": "deny", "eventsEnabled": True})
            return "deny"
        self._directory = parts
        await self._connection.send(
            "Browser.setDownloadBehavior",
            {"behavior": "allowAndName", "downloadPath": str(directory), "eventsEnabled": True},
        )
        return "allowAndName"

    async def wait_begin(self, timeout_s: float) -> bool:
        """Attendre qu'un téléchargement commence après le dernier ``prepare`` ; un téléchargement démarre un instant après le geste.

        Le navigateur annonce un téléchargement avant d'avoir choisi le comportement qui s'y applique. Un
        réglage changé entre-temps refuse le téléchargement sans aucun événement (mesuré : environ un
        téléchargement sur dix quand le réglage était fermé à l'annonce). Donc, une fois un téléchargement
        annoncé, ceci attend aussi, au plus ``timeout_s`` de nouveau, que le navigateur ait rapporté une
        première progression pour chacun de ceux annoncés, et ferme le réglage ensuite : aucun téléchargement
        n'a été perdu ainsi dans les exécutions mesurées, bien qu'une première progression ne prouve pas le choix.
        """
        try:
            await asyncio.wait_for(self._begun.wait(), timeout_s)
        except TimeoutError:
            return False
        try:
            await asyncio.wait_for(self._acknowledged.wait(), timeout_s)
        except TimeoutError:
            _log.warning("a download was announced and not taken up by the browser in time")
        return True

    async def wait_finished(self, timeout_s: float) -> None:
        """Attendre, au plus ``timeout_s``, que les téléchargements du geste en cours aient fini : un petit fichier revient fini."""
        deadline = asyncio.get_running_loop().time() + timeout_s
        while asyncio.get_running_loop().time() < deadline and any(
            self._reports[guid]["state"] == IN_PROGRESS for guid in self._operation
        ):
            await asyncio.sleep(0.05)

    def drain_report(self) -> list[dict[str, str]]:
        """L'état des téléchargements que le geste en cours a lancés, une seule fois : état et nom, jamais un chemin."""
        report = [dict(self._reports[guid]) for guid in self._operation]
        self._operation = []
        return report

    def recent(self) -> list[dict[str, str]]:
        """Les derniers téléchargements de la session avec leur état, du plus ancien au plus récent."""
        return [dict(item) for item in list(self._reports.values())[-RECENT_DOWNLOADS:]]

    async def forbid(self) -> None:
        """Fermer la fenêtre qu'un geste a ouverte : aucun téléchargement ne démarre entre deux actions.

        Une page peut lancer un téléchargement quand elle veut. Le réglage donné avant un geste nomme un
        répertoire du volume ; laissé ouvert, il continuerait d'y envoyer des fichiers après la fermeture du
        volume, et le navigateur crée lui-même un répertoire manquant, parents compris, ce qui est hors du
        volume et en clair. Un téléchargement déjà commencé n'est pas annulé (mesuré) : il est suivi par son
        identifiant et réglé quand il se termine. Si l'appel échoue, la connexion a disparu, et le réglage
        s'achève avec la connexion.
        """
        self._directory = None
        try:
            # Les évènements restent ouverts : un téléchargement commencé finit après la fermeture, et c'est son évènement de fin
            # qui lui donne son nom final ; sans eux il resterait sous son identifiant, sans extension.
            await self._connection.send("Browser.setDownloadBehavior", {"behavior": "deny", "eventsEnabled": True})
        except (ToolError, CdpError) as exc:
            _log.warning("the download setting could not be closed (%s)", type(exc).__name__)

    async def restore_default(self) -> None:
        """Rendre au navigateur son propre comportement de téléchargement, quand le serveur s'arrête."""
        await self._connection.send("Browser.setDownloadBehavior", {"behavior": "default"})

    def drain_notices(self) -> list[str]:
        notices, self._notices = self._notices, []
        return notices

    def _on_event(self, method: str, params: dict[str, Any], session_id: str | None) -> None:
        if session_id is not None:
            return
        if method == "Browser.downloadWillBegin":
            guid = params.get("guid")
            if isinstance(guid, str) and self._directory is not None:
                suggested = params.get("suggestedFilename")
                self._pending[guid] = (self._directory, suggested if isinstance(suggested, str) else "")
                self._reports[guid] = {"state": IN_PROGRESS, "file": safe_name(suggested) if isinstance(suggested, str) else ""}
                self._operation.append(guid)
                self._unacknowledged.add(guid)
                self._acknowledged.clear()
                self._begun.set()
        elif method == "Browser.downloadProgress":
            guid = params.get("guid")
            state = params.get("state")
            if not isinstance(guid, str):
                return
            if guid in self._unacknowledged:
                self._unacknowledged.discard(guid)
                if not self._unacknowledged:
                    self._acknowledged.set()
            if guid not in self._pending or state not in ("completed", "canceled"):
                return
            directory, suggested = self._pending.pop(guid)
            if state == "canceled":
                self._reports[guid]["state"] = CANCELED
                self._notices.append("un téléchargement a été annulé")
                return
            self._settle(directory, guid, suggested)

    def _settle(self, directory: tuple[str, ...], guid: str, suggested: str) -> None:
        wanted = safe_name(suggested)
        try:
            final = self._volume.settle_file(*directory, source=safe_name(guid), wanted=wanted)
        except (ToolError, OSError, ValueError) as exc:
            _log.warning("a downloaded file could not be settled (%s)", type(exc).__name__)
            self._reports[guid]["state"] = CANCELED
            self._notices.append("un fichier téléchargé n'a pas pu être rangé dans le répertoire chiffré")
            return
        self._reports[guid].update(state=COMPLETED, file=final.name)
        # Seul le nom réduit est dit ; le fichier lui-même est une donnée de page, jamais ouvert.
        self._notices.append(f"fichier téléchargé dans le répertoire chiffré : {final.name}")


_DOWNLOAD_ADDRESS = (
    "l'adresse a lancé un téléchargement et non une page : le fichier est dans le répertoire chiffré (downloads/{operation_id}/), "
    "l'onglet n'a pas changé de page"
)


@dataclass(frozen=True)
class NavigationOutcome:
    """Ce qu'une navigation a donné : une page chargée ou non, les téléchargements qu'elle a lancés, ce que le serveur en dit."""

    loaded: bool
    downloads: list[dict[str, str]] = field(default_factory=list)
    notices: list[str] = field(default_factory=list)


async def navigate_or_download(
    registry: TabRegistry, downloads: DownloadManager, tab: Tab, url: str, operation_id: str
) -> NavigationOutcome:
    """Charger une adresse ; si elle télécharge, c'est un téléchargement, rangé dans le volume, et non une navigation ratée.

    Le réglage de téléchargement est posé comme pour un clic (le volume monté, sinon refus) et refermé après. Une
    adresse refusée sans qu'un téléchargement ait commencé reste ``navigation_failed``.
    """
    await downloads.prepare(operation_id)
    try:
        try:
            result = await registry.navigate(tab, url)
        except ToolError as exc:
            if exc.code != "navigation_failed" or not await downloads.wait_begin(DOWNLOAD_BEGIN_WAIT_S):
                raise
            await downloads.wait_finished(DOWNLOAD_FINISH_WAIT_S)
            report = downloads.drain_report()
            notices = [_DOWNLOAD_ADDRESS.format(operation_id=safe_name(operation_id))]
            if any(item["state"] == IN_PROGRESS for item in report):
                notices.append(IN_PROGRESS_NOTICE)
            return NavigationOutcome(loaded=False, downloads=report, notices=notices)
        return NavigationOutcome(loaded=result.loaded)
    finally:
        await downloads.forbid()
