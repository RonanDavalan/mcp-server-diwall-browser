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
import math
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from . import bounds, i18n
from .cdp import CdpConnection, CdpError
from .mount import NAME_ROOM, Volume, label_name, safe_name
from .origin import Origin, OriginError, origin_of_url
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
TOO_LARGE = "too_large"
# Le plafond d'un téléchargement quand le profil n'en dit pas (``limits.download_max_bytes``), et la place que le disque garde libre.
DOWNLOAD_CEILING_BYTES = 100 * 1024 * 1024
FREE_SPACE_RESERVE_BYTES = 64 * 1024 * 1024


if TYPE_CHECKING:
    from .browser import Tab, TabRegistry

_log = logging.getLogger(__name__)


def _today() -> str:
    return datetime.date.today().isoformat()


# Entre deux gestes, l'intervalle auquel le montage du volume est relu tant que la fenêtre des téléchargements est ouverte.
MOUNT_CHECK_S = 0.5


class EvidenceWriter:
    """Écrit les captures sous ``evidence/<AAAA-MM-JJ>/<operation_id>/`` ; n'en purge jamais."""

    def __init__(self, volume: Volume, *, today: Callable[[], str] = _today) -> None:
        self._volume = volume
        self.today = today

    def write(self, operation_id: str, name: str, png: bytes) -> Path:
        parts = (EVIDENCE_DIR, self.today(), safe_name(operation_id))
        self._volume.ensure_dir(*parts)
        return self._volume.write_new(*parts, f"{safe_name(name, NAME_ROOM + 7)}.png", data=png)

    def before(self, operation_id: str, png: bytes) -> Path:
        return self.write(operation_id, BEFORE, png)

    def after(self, operation_id: str, png: bytes) -> Path:
        return self.write(operation_id, AFTER, png)

    def manual(self, operation_id: str, label: str, png: bytes) -> Path:
        return self.write(operation_id, MANUAL_PREFIX + label_name(label), png)

    def open_pages(self, operation_id: str) -> None:
        """Refuser, avant toute lecture, un enregistrement de page quand le volume est fermé ; le répertoire de l'opération existe ensuite."""
        self._volume.ensure_dir(PAGES_DIR, safe_name(operation_id))

    def page(self, operation_id: str, label: str, extension: str, data: bytes) -> Path:
        """Écrire le fichier d'une page sous ``pages/<operation_id>/<label>.<extension>`` ; un nom existant n'est jamais écrasé."""
        parts = (PAGES_DIR, safe_name(operation_id))
        self._volume.ensure_dir(*parts)
        return self._volume.publish_new(*parts, f"{label_name(label)}.{extension}", data=data)


class DownloadManager:
    """Envoie les téléchargements dans le volume, ou les interdit quand il est fermé."""

    def __init__(
        self,
        volume: Volume,
        connection: CdpConnection,
        *,
        ceiling: Callable[[], int] = lambda: DOWNLOAD_CEILING_BYTES,
        free_space: Callable[[Path], int] | None = None,
        listed: Callable[[Origin | None], bool] | None = None,
        window_ms: Callable[[], int] = lambda: 0,
        owned: Callable[[str], bool] | None = None,
    ) -> None:
        self._volume = volume
        self._connection = connection
        self._ceiling = ceiling
        # Combien de temps la fenêtre qu'un geste a ouverte reste ouverte après lui (``limits.download_window_ms``) : un site
        # qui prépare le fichier avant de le lancer (justificatif produit à la demande) le lance plusieurs secondes après le clic.
        self._window_ms = window_ms
        self._closing: asyncio.Task[None] | None = None
        # Entre deux gestes, la fenêtre reste ouverte à tout le navigateur : seul un fichier lancé par un onglet du serveur est dit
        # au modèle, celui d'un onglet de l'opérateur ne l'est jamais. Sans règle donnée, aucun ne l'est.
        self._owned = owned or (lambda _frame: False)
        self._between_gestures = False
        self._foreign: set[str] = set()
        # Un site que la liste n'admet pas peut faire entrer un fichier dans le volume (un réseau de distribution sert les fichiers
        # d'une page admise), mais le nom qu'il propose n'est pas dit au modèle. Sans règle donnée, aucun nom n'est dit.
        self._listed = listed or (lambda _origin: False)
        self._free_space = free_space or (lambda _directory: volume.free_bytes(DOWNLOADS_DIR))
        # Le plafond de ce geste : celui du profil, ramené à la place que le disque a encore.
        self._limit = DOWNLOAD_CEILING_BYTES
        self._count = 0
        self._tasks: set[asyncio.Future[Any]] = set()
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
        self._cancel_closing()
        self._between_gestures = False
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
        room = self._free_space(directory) - (bounds.of("disk_reserve_bytes", FREE_SPACE_RESERVE_BYTES) or 0)
        ceiling = self._ceiling()
        self._limit = min(ceiling, room) if ceiling else room
        if self._limit <= 0:
            self._directory = None
            self._notices.append(i18n.say("notice_disk_full"))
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
        return [dict(item) for item in [report for guid, report in self._reports.items() if guid not in self._foreign][-(bounds.of("max_listed_downloads", RECENT_DOWNLOADS) or 0):]]

    def _cancel_closing(self) -> None:
        if self._closing is not None and not self._closing.done():
            self._closing.cancel()
        self._closing = None

    async def forbid_after_gesture(self) -> None:
        """Fermer la fenêtre d'un geste, tout de suite ou après ``limits.download_window_ms`` quand le profil en donne un.

        Pendant ce délai, un téléchargement que la page lance va dans le répertoire du geste, dans le volume ; il n'est pas
        dans le résultat du geste, déjà rendu, mais ``status`` le liste. Le geste suivant ou l'arrêt du serveur la ferme
        avant l'heure.
        """
        window_ms = self._window_ms()
        if window_ms == 0 or self._directory is None:
            await self.forbid()
            return
        self._cancel_closing()
        self._between_gestures = True
        loop = asyncio.get_running_loop()
        deadline = loop.time() + window_ms / 1000 if window_ms > 0 else math.inf

        async def close_later() -> None:
            # Le volume fermé ferme la fenêtre : le navigateur recréerait le répertoire au même endroit, en clair.
            while (left := deadline - loop.time()) > 0:
                await asyncio.sleep(min(left, MOUNT_CHECK_S))
                try:
                    self._volume.require_mounted()
                except ToolError:
                    break
            self._closing = None
            await self.forbid()

        self._closing = asyncio.ensure_future(close_later())

    async def forbid(self) -> None:
        """Fermer la fenêtre qu'un geste a ouverte : aucun téléchargement ne démarre entre deux actions.

        Une page peut lancer un téléchargement quand elle veut. Le réglage donné avant un geste nomme un
        répertoire du volume ; laissé ouvert, il continuerait d'y envoyer des fichiers après la fermeture du
        volume, et le navigateur crée lui-même un répertoire manquant, parents compris, ce qui est hors du
        volume et en clair. Un téléchargement déjà commencé n'est pas annulé (mesuré) : il est suivi par son
        identifiant et réglé quand il se termine. Si l'appel échoue, la connexion a disparu, et le réglage
        s'achève avec la connexion.
        """
        if self._closing is not None and self._closing is not asyncio.current_task():
            self._cancel_closing()
        self._directory = None
        try:
            # Les évènements restent ouverts : un téléchargement commencé finit après la fermeture, et c'est son évènement de fin
            # qui lui donne son nom final ; sans eux il resterait sous son identifiant, sans extension.
            await self._connection.send("Browser.setDownloadBehavior", {"behavior": "deny", "eventsEnabled": True})
        except (ToolError, CdpError) as exc:
            _log.warning("the download setting could not be closed (%s)", type(exc).__name__)

    async def restore_default(self) -> None:
        """Rendre au navigateur son propre comportement de téléchargement, quand le serveur s'arrête."""
        self._cancel_closing()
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
                self._count += 1
                source = _origin_of(params.get("url"))
                self._reports[guid] = {
                    "state": IN_PROGRESS,
                    "file": label_name(suggested) if isinstance(suggested, str) else "",
                    "number": str(self._count),
                    "origin": source.canonical if source is not None else "",
                    "listed": "yes" if self._listed(source) else "no",
                }
                if self._between_gestures and not self._owned(str(params.get("frameId", ""))):
                    self._foreign.add(guid)
                else:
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
            if guid in self._pending and state == "inProgress" and self._over(params):
                self._stop(guid)
                return
            if guid not in self._pending or state not in ("completed", "canceled"):
                return
            directory, suggested = self._pending.pop(guid)
            if state == "canceled":
                if self._reports[guid]["state"] == TOO_LARGE:
                    return
                self._reports[guid]["state"] = CANCELED
                self._say_of(guid, "notice_download_cancelled")
                return
            self._settle(directory, guid, suggested)

    def _over(self, params: dict[str, Any]) -> bool:
        """Le téléchargement dépasse-t-il le plafond, par la taille annoncée ou par ce qui est déjà arrivé ?"""
        sizes = [params.get("receivedBytes"), params.get("totalBytes")]
        return any(isinstance(size, (int, float)) and not isinstance(size, bool) and size > self._limit for size in sizes)

    def _stop(self, guid: str) -> None:
        """Annuler un téléchargement trop gros : le navigateur le coupe et retire ce qu'il en avait rangé."""
        if self._reports[guid]["state"] == TOO_LARGE:
            return
        self._reports[guid]["state"] = TOO_LARGE
        self._say_of(guid, "notice_download_too_large", number=self._reports[guid]["number"], limit=self._limit)
        task = asyncio.ensure_future(self._cancel(guid))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _cancel(self, guid: str) -> None:
        try:
            await self._connection.send("Browser.cancelDownload", {"guid": guid})
        except (ToolError, CdpError) as exc:
            _log.warning("a download over the ceiling could not be cancelled (%s)", type(exc).__name__)

    def _settle(self, directory: tuple[str, ...], guid: str, suggested: str) -> None:
        wanted = label_name(suggested)
        try:
            final = self._volume.settle_file(*directory, source=safe_name(guid), wanted=wanted)
        except (ToolError, OSError, ValueError) as exc:
            _log.warning("a downloaded file could not be settled (%s)", type(exc).__name__)
            self._reports[guid]["state"] = CANCELED
            self._say_of(guid, "notice_download_not_settled")
            return
        self._reports[guid].update(state=COMPLETED, file=final.name)
        # Le nom est un texte de la page : il ne se dit jamais dans ``server`` (``page_content`` le porte, étiqueté).
        key = "notice_download_saved" if self._reports[guid]["listed"] == "yes" else "notice_download_saved_unlisted"
        self._say_of(guid, key, number=self._reports[guid]["number"])

    def _say_of(self, guid: str, key: str, **values: Any) -> None:
        """Dire au modèle ce qu'un téléchargement devient ; celui de l'opérateur ne lui est jamais dit, même manqué."""
        if guid not in self._foreign:
            self._notices.append(i18n.say(key, **values))


def _origin_of(url: object) -> Origin | None:
    try:
        return origin_of_url(url) if isinstance(url, str) else None
    except OriginError:
        return None


def server_downloads(report: list[dict[str, str]]) -> list[dict[str, str]]:
    """Ce que le serveur affirme d'un téléchargement : son numéro et son état, jamais le nom que la page lui a donné."""
    return [{"number": item["number"], "state": item["state"]} for item in report]


def page_downloads(report: list[dict[str, str]]) -> dict[str, Any] | None:
    """Les noms des téléchargements, tels que la page les propose : une donnée de page, à lire comme telle."""
    names: list[dict[str, str]] = []
    for item in report:
        if not item.get("file"):
            continue
        if item.get("listed") == "yes":
            names.append({"number": item["number"], "name_proposed_by_the_page": item["file"]})
        else:
            # Un site hors de la liste : le nom est un texte qu'il choisit, l'origine seule est dite.
            names.append({"number": item["number"], "origin": item.get("origin", ""), "name_not_shown": "origin_not_listed"})
    return {"downloads": names} if names else None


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
            notices = [i18n.say("notice_address_downloaded", operation_id=safe_name(operation_id))]
            if any(item["state"] == IN_PROGRESS for item in report):
                notices.append(i18n.say("notice_download_in_progress"))
            return NavigationOutcome(loaded=False, downloads=report, notices=notices)
        return NavigationOutcome(loaded=result.loaded)
    finally:
        await downloads.forbid()
