"""La garde des envois : voir ce qu'un geste fait partir, avant que cela parte.

Pourquoi ce module existe :
    Une page écrit le texte de ses boutons et choisit comment elle envoie : un formulaire, un ``fetch``, une balise. Le geste
    n'est donc jugé ni par ses mots ni par ce que le modèle en dit, mais par ce qu'il fait partir. Le temps d'un geste, les
    requêtes de l'onglet sont retenues par le navigateur : celles qui ne font que lire repartent aussitôt, celles qui écrivent
    attendent la décision de l'opérateur, qui les laisse partir ou les fait échouer. La décision elle-même (catégorie, mode,
    règles, plafond, site non admis) est écrite dans ``permissions`` et ``gate`` ; ce module ne fait que retenir et relâcher.

    Un document qui porte un identifiant est tenu plus court : tant qu'il dure, aucune écriture ne part vers une origine
    que le fichier d'identifiants ne nomme pas (``credentials.allows``), avec ou sans geste, sans fenêtre possible.
"""

from __future__ import annotations

import math
import asyncio
import base64
import binascii
import logging
import time
from collections.abc import Callable, Iterable
from dataclasses import replace
from typing import Any

from . import bounds, i18n
from . import credentials
from .browser import DialogBlocking, Tab, TabRegistry
from .cdp import CdpError
from .gate import MAX_BODY_BYTES, NETWORK_ERROR, WRITE_FAILED, WRITE_INTERRUPTED, WRITE_SENT, WriteRequest, is_meta_site, is_write_request, read_verdict
from .origin import Origin, OriginError, origin_of_url
from .output import ToolError

# Le délai de silence : tant qu'une requête nouvelle part de la page, le geste n'est pas fini. 0,5 s couvre la plus longue pause
# mesurée entre deux requêtes d'un même geste (74 ms, une page qui charge un cadre puis écrit) et un « debounce » de 300 ms.
SILENCE_S = 0.5
# La durée maximale d'une suspension : une page qui écrit sans fin n'en reçoit pas davantage, la décision se prend alors.
MAX_S = 3.0

_log = logging.getLogger(__name__)


class WriteWatch:
    """Les requêtes d'un onglet retenues le temps d'un geste.

    ``start`` pose la suspension, ``settle`` attend que la page se taise, ``release`` applique la décision aux écritures
    retenues, ``answers`` attend ce que le site leur répond, ``stop`` lève la suspension. Un geste qui échoue ou qu'on annule fait échouer ce qui est retenu : aucune écriture
    ne part sans une décision qui l'ait permise.
    """

    def __init__(
        self,
        registry: TabRegistry,
        tab: Tab,
        *,
        silence_s: float = SILENCE_S,
        max_s: float = MAX_S,
        clock: Callable[[], float] = time.monotonic,
        bound: frozenset[Origin] | None = None,
        guard: DocumentGuard | None = None,
        document: Origin | None = None,
        read_only: bool = False,
    ) -> None:
        self._registry = registry
        self._tab = tab
        # L'origine du document de l'onglet : une interrogation en ``POST`` qui déclare une lecture n'est retenue que vers elle.
        self._document = document
        self._read_only = read_only
        # Les origines que l'identifiant du document nomme : une écriture vers une autre échoue, quelle que soit la décision.
        self._bound = bound
        self._guard = guard
        self._refused: list[WriteRequest] = []
        self._silence_s = silence_s
        self._max_s = max_s
        self._clock = clock
        self._held: dict[str, WriteRequest] = {}
        # Chaque écriture vue, dans l'ordre où elle est partie de la page, et ce que le serveur en a fait.
        self._seen: dict[str, WriteRequest] = {}
        self._fates: dict[str, str] = {}
        self._remove: Callable[[], None] | None = None
        self._started = 0.0
        self._last_request = 0.0
        # Après la décision : ``True`` laisse partir ce qui arrive ensuite, ``False`` le fait échouer, ``None`` le retient.
        self._verdict: bool | None = None
        self._decided: frozenset[str] = frozenset()
        self._listed: Callable[[Origin | None], bool] | None = None
        self._stopped = False
        self._pending: set[asyncio.Future[Any]] = set()
        # Les écritures relâchées dont la réponse est encore attendue.
        self._awaiting: set[str] = set()
        self._answered = asyncio.Event()

    @property
    def writes(self) -> tuple[WriteRequest, ...]:
        """Les écritures retenues à cet instant, dans l'ordre où elles sont parties."""
        return tuple(self._held.values())

    @property
    def refused(self) -> tuple[WriteRequest, ...]:
        """Les écritures que la liaison à l'identifiant a fait échouer, dans l'ordre où elles sont parties."""
        return tuple(self._refused)

    @property
    def fates(self) -> tuple[tuple[WriteRequest, str], ...]:
        """Les écritures vues dont le serveur a fini de disposer, dans l'ordre où elles sont parties, avec leur état :
        relâchée, refusée, ou interrompue quand le navigateur ne la connaissait plus."""
        return tuple((write, self._fates[request_id]) for request_id, write in self._seen.items() if request_id in self._fates)

    async def start(self) -> None:
        """Poser la suspension ; si le navigateur la refuse, le geste ne part pas."""
        if self._guard is not None:
            self._guard.hold()
        self._started = self._last_request = self._clock()
        self._remove = self._registry.watch_paused_requests(self._tab, self._on_paused)
        try:
            await self._registry.suspend_requests(self._tab)
        except CdpError as error:
            self._unwatch()
            await self._let_go()
            raise ToolError(
                "write_guard_unavailable",
                i18n.say("err_write_guard_gesture"),
            ) from error
        except ToolError:
            self._unwatch()
            await self._let_go()
            raise

    async def settle(self) -> None:
        """Attendre que la page se taise : aucune requête nouvelle pendant le délai de silence, au plus la durée maximale."""
        gesture_end = self._clock()
        # Un geste plus long que la durée maximale laisse quand même un délai de silence après lui : ce qu'il fait partir arrive après.
        deadline = max(self._started + self._max_s, gesture_end + self._silence_s)
        while True:
            now = self._clock()
            quiet_at = max(gesture_end, self._last_request) + self._silence_s
            if now >= deadline or now >= quiet_at:
                return
            await asyncio.sleep(min(quiet_at, deadline) - now)

    def freeze(self, listed: Callable[[Origin | None], bool]) -> frozenset[str]:
        """Fixer ce que la décision porte : les écritures retenues maintenant. Une écriture qui arrive pendant la fenêtre et que
        la décision n'a pas vue est jugée à part : elle part si la politique laisse partir vers son origine, sinon elle échoue."""
        self._listed = listed
        self._decided = frozenset(self._held)
        return self._decided

    async def refuse_violations(self) -> tuple[WriteRequest, ...]:
        """Faire échouer, sans décision, les écritures retenues vers une origine que l'identifiant du document ne nomme pas."""
        violating = [(request_id, write) for request_id, write in self._held.items() if self._violates(write)]
        for request_id, write in violating:
            await self._settle_one(request_id, write)
        return tuple(write for _request_id, write in violating)

    async def release(self, allow: bool) -> None:
        """Appliquer la décision : laisser partir les écritures retenues, ou les faire échouer ; ce qui arrive ensuite suit."""
        self._verdict = allow
        for request_id, write in list(self._held.items()):
            await self._settle_one(request_id, write)

    async def answers(self) -> None:
        """Attendre la réponse du site aux écritures relâchées, au plus la durée maximale d'un geste après la décision."""
        if not self._awaiting:
            return
        self._answered.clear()
        try:
            await asyncio.wait_for(self._answered.wait(), self._max_s)
        except TimeoutError:
            return

    @property
    def holding(self) -> bool:
        """Vrai tant qu'une écriture attend la décision."""
        return bool(self._held) and self._verdict is None

    async def stop(self) -> None:
        """Lever la suspension. Ce qui est encore retenu et que rien n'a permis échoue ; ce que la page ne répond plus est laissé."""
        if self._stopped:
            return
        self._stopped = True
        if self._verdict is None:
            self._verdict = False
        for request_id, write in list(self._held.items()):
            await self._settle_one(request_id, write)
        if self._pending:
            await asyncio.gather(*self._pending, return_exceptions=True)
        self._unwatch()
        await self._let_go()

    async def _let_go(self) -> None:
        """Lever la suspension du geste ; un document qui porte un identifiant garde la sienne, que la garde de document tient."""
        if self._guard is not None and await self._guard.release():
            return
        try:
            await asyncio.shield(self._registry.resume_requests(self._tab))
        except (CdpError, ToolError) as error:
            _log.debug("the request suspension could not be lifted (%s)", type(error).__name__)

    # --- ce que le navigateur annonce -----------------------------------------------------------------

    def _on_paused(self, params: dict[str, Any]) -> Any:
        request = params.get("request") if isinstance(params.get("request"), dict) else {}
        request_id = params.get("requestId")
        if not isinstance(request_id, str) or not request_id:
            return None
        if "responseStatusCode" in params or "responseErrorReason" in params:
            return self._track(self._note_answer(request_id, params))
        self._last_request = self._clock()
        before = self._redirected_from(request_id, params)
        method = request.get("method") if isinstance(request.get("method"), str) else "GET"
        resource_type = params.get("resourceType") if isinstance(params.get("resourceType"), str) else ""
        if not is_write_request(method, resource_type):
            return self._track(self._continue(request_id))
        destination = _origin_of(request.get("url"))
        why = read_verdict(
            method,
            resource_type,
            same_origin=destination is not None and destination == self._document,
            headers=request.get("headers") if isinstance(request.get("headers"), dict) else None,
            body=_body_of(request),
            meta=is_meta_site(self._document),
            read_only=self._read_only,
        )
        if why == "read" and self._bound is None:
            return self._track(self._continue(request_id))
        write = WriteRequest(request_id, method, resource_type, destination, "bound_document" if why == "read" else why)
        self._seen[request_id] = write
        if before is not None and before.destination == destination:
            # Le site renvoie l'écriture chez lui : elle suit la décision déjà prise. Vers un autre site, elle se juge à part.
            self._decided |= {request_id}
        if self._verdict is None:
            self._held[request_id] = write
            return None
        return self._track(self._settle_one(request_id, write, held=False))

    async def _note_answer(self, request_id: str, params: dict[str, Any]) -> None:
        """La réponse à une écriture relâchée : seul son code, ou la coupure du réseau, en est gardé ; puis elle suit son chemin."""
        write = self._seen.get(request_id)
        answer = _answer_of(params)
        if write is not None and answer:
            self._seen[request_id] = replace(write, answer=answer)
        # Une redirection qui garde la méthode et le corps fait repartir l'écriture : la retenue reste posée jusqu'à la voir passer.
        repeated = write is not None and _repeats(params, write.method)
        await self._continue(request_id)
        if not repeated:
            self._no_longer_awaited(request_id)

    def _no_longer_awaited(self, request_id: str) -> None:
        self._awaiting.discard(request_id)
        if not self._awaiting:
            self._answered.set()

    def _redirected_from(self, request_id: str, params: dict[str, Any]) -> WriteRequest | None:
        """L'écriture dont cette requête est la suite, quand le site a répondu par une redirection."""
        earlier = params.get("redirectedRequestId")
        if not isinstance(earlier, str) or not earlier:
            return None
        session, bar, _real = request_id.partition("|")
        earlier = f"{session}|{earlier}" if bar else earlier
        # La réponse n'est plus attendue une fois la suite jugée : sa propre attente a pris le relais.
        asyncio.get_running_loop().call_later(0, self._no_longer_awaited, earlier)
        return self._seen.get(earlier)

    def _track(self, work: Any) -> Any:
        future = asyncio.ensure_future(work)
        self._pending.add(future)
        future.add_done_callback(self._pending.discard)
        return future

    async def _settle_one(self, request_id: str, write: WriteRequest, *, held: bool = True) -> None:
        """Laisser partir une écriture ou la faire échouer, selon la décision ; un onglet qui n'est plus là n'a plus rien à retenir."""
        violation = self._violates(write)
        allowed = not violation and self._verdict is True and (request_id in self._decided or self._decided_is_open(write))
        if held:
            self._held.pop(request_id, None)
        if violation:
            self._refused.append(write)
        if allowed:
            self._awaiting.add(request_id)
            reached = await self._continue(request_id, read_answer=True)
            if not reached:
                self._awaiting.discard(request_id)
            self._fates[request_id] = WRITE_SENT if reached else WRITE_INTERRUPTED
        else:
            reached = await self._fail(request_id)
            self._fates[request_id] = WRITE_FAILED if reached else WRITE_INTERRUPTED

    def _violates(self, write: WriteRequest) -> bool:
        return not credentials.allows(self._bound, write.destination)

    def _decided_is_open(self, write: WriteRequest) -> bool:
        """Une écriture que la décision n'a pas vue part seulement vers une origine que la politique laisse partir ; sans décision fixée, aucune ne part."""
        return self._listed is not None and self._listed(write.destination)

    async def _continue(self, request_id: str, *, read_answer: bool = False) -> bool:
        """Laisser partir une requête retenue ; faux quand le navigateur ne la connaît plus."""
        try:
            await self._registry.continue_request(self._tab, request_id, read_answer=read_answer)
        except (CdpError, ToolError):
            return False
        return True

    async def _fail(self, request_id: str) -> bool:
        """Faire échouer une requête retenue ; faux quand le navigateur ne la connaît plus."""
        try:
            await self._registry.fail_request(self._tab, request_id)
        except (CdpError, ToolError):
            return False
        return True

    def _unwatch(self) -> None:
        if self._remove is not None:
            self._remove()
            self._remove = None


def _repeats(params: dict[str, Any], method: str) -> bool:
    """Cette réponse fait-elle repartir la même écriture ailleurs ? 307 et 308 toujours, 301 et 302 sauf pour un ``POST``, qui devient un ``GET``."""
    status = params.get("responseStatusCode")
    return status in (307, 308) or (status in (301, 302) and method.upper() != "POST")


def _answer_of(params: dict[str, Any]) -> str:
    """Le code de la réponse, ou la coupure du réseau. Une requête que la page a abandonnée (``Aborted``) n'a pas de réponse."""
    status = params.get("responseStatusCode")
    if isinstance(status, int):
        return str(status)
    return NETWORK_ERROR if params.get("responseErrorReason") not in (None, "Aborted") else ""


def _body_of(request: dict[str, Any]) -> str | None:
    """Le corps d'une requête tel que le navigateur l'annonce, ``None`` quand il n'en dit rien ou quand il est trop long à lire."""
    body = request.get("postData")
    if isinstance(body, str):
        return body
    entries = request.get("postDataEntries")
    if not isinstance(entries, list) or not entries:
        return None
    parts: list[bytes] = []
    size = 0
    for entry in entries:
        encoded = entry.get("bytes") if isinstance(entry, dict) else None
        if not isinstance(encoded, str):
            return None
        try:
            chunk = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError):
            return None
        size += len(chunk)
        if size > (bounds.of("max_post_body_bytes", MAX_BODY_BYTES) or math.inf):
            return None
        parts.append(chunk)
    return b"".join(parts).decode("utf-8", "replace")


def _origin_of(url: object) -> Origin | None:
    if not isinstance(url, str):
        return None
    try:
        return origin_of_url(url)
    except OriginError:
        return None


class DocumentGuard:
    """Un document qui porte un identifiant : toute écriture de l'onglet vers une origine que l'identifiant ne nomme pas échoue.

    La suspension des requêtes reste posée tant que le document dure. Pendant un geste, la garde des envois (``WriteWatch``) reçoit
    les requêtes et applique la même règle ; entre deux gestes, c'est elle qui les reçoit : une lecture repart aussitôt, une
    écriture vers une origine liée repart, les autres échouent. Le document change quand le navigateur donne un autre chargeur
    au cadre principal : la liaison tombe alors, et la suspension avec elle.
    """

    def __init__(self, registry: TabRegistry, tab: Tab, loader_id: str, origins: frozenset[Origin]) -> None:
        self._registry = registry
        self._tab = tab
        self.loader_id = loader_id
        self.origins = origins
        self._gestures = 0
        self._active = True
        self._remove: Callable[[], None] | None = None
        self._pending: set[asyncio.Future[Any]] = set()

    @property
    def active(self) -> bool:
        return self._active

    async def start(self) -> None:
        self._remove = self._registry.watch_paused_requests(self._tab, self._on_paused)
        try:
            await self._registry.suspend_requests(self._tab)
        except (CdpError, ToolError) as error:
            self._unwatch()
            self._active = False
            raise ToolError(
                "write_guard_unavailable",
                i18n.say("err_write_guard_credential"),
            ) from error

    def narrow(self, origins: frozenset[Origin]) -> frozenset[Origin]:
        """Un second identifiant dans le même document : seules les origines que les deux fichiers nomment restent."""
        self.origins = self.origins & origins
        return self.origins

    def hold(self) -> None:
        """Un geste prend la suspension : ses requêtes sont les siennes jusqu'à ``release``."""
        self._gestures += 1

    async def release(self) -> bool:
        """Le geste a fini. Vrai quand la suspension reste posée pour le document ; faux quand la garde est tombée, et la
        suspension à lever est alors celle de l'appelant."""
        self._gestures = max(0, self._gestures - 1)
        return self._active

    async def drop(self) -> None:
        """Le document a changé ou l'onglet n'est plus : lever la suspension, sauf si un geste la tient encore."""
        if not self._active:
            return
        self._active = False
        self._unwatch()
        await self._registry.release_workers(self._tab)
        others = [future for future in self._pending if future is not asyncio.current_task()]
        if others:
            await asyncio.gather(*others, return_exceptions=True)
        if self._gestures == 0:
            try:
                await asyncio.shield(self._registry.resume_requests(self._tab))
            except (CdpError, ToolError) as error:
                _log.debug("the request suspension could not be lifted (%s)", type(error).__name__)

    def _on_paused(self, params: dict[str, Any]) -> Any:
        if self._gestures or not self._active:
            return None
        future = asyncio.ensure_future(self._handle(params))
        self._pending.add(future)
        future.add_done_callback(self._pending.discard)
        return future

    async def _handle(self, params: dict[str, Any]) -> None:
        request = params.get("request") if isinstance(params.get("request"), dict) else {}
        request_id = params.get("requestId")
        if not isinstance(request_id, str) or not request_id:
            return
        method = request.get("method") if isinstance(request.get("method"), str) else "GET"
        resource_type = params.get("resourceType") if isinstance(params.get("resourceType"), str) else ""
        refuse = changed = False
        answered = "responseStatusCode" in params or "responseErrorReason" in params
        if not answered and is_write_request(method, resource_type):
            changed = await self._document_changed()
            refuse = not changed and not credentials.allows(self.origins, _origin_of(request.get("url")))
        try:
            if refuse:
                await self._registry.fail_request(self._tab, request_id)
            else:
                await self._registry.continue_request(self._tab, request_id)
        except (CdpError, ToolError):
            pass
        if changed:
            await self.drop()

    async def _document_changed(self) -> bool:
        try:
            frame = await self._registry.main_frame_info(self._tab, stop_on_dialog=True)
        except (DialogBlocking, CdpError, ToolError):
            return False
        return frame.loader_id != self.loader_id

    def _unwatch(self) -> None:
        if self._remove is not None:
            self._remove()
            self._remove = None


class DocumentGuards:
    """Les documents d'onglets qui portent un identifiant, un par onglet, et ce qu'ils permettent."""

    def __init__(self, registry: TabRegistry) -> None:
        self._registry = registry
        self._guards: dict[str, DocumentGuard] = {}

    async def link(self, tab: Tab, loader_id: str, origins: Iterable[Origin]) -> frozenset[Origin]:
        """Lier le document de l'onglet aux origines d'un identifiant saisi ; rend ce que le document permet maintenant."""
        wanted = frozenset(origins)
        guard = self._guards.get(tab.tab_id)
        if guard is not None and (guard.loader_id != loader_id or not guard.active):
            await guard.drop()
            guard = None
        if guard is not None:
            return guard.narrow(wanted)
        guard = DocumentGuard(self._registry, tab, loader_id, wanted)
        await guard.start()
        self._guards[tab.tab_id] = guard
        return wanted

    async def of(self, tab: Tab) -> DocumentGuard | None:
        """La garde du document que l'onglet montre maintenant, ou ``None`` quand aucun identifiant n'y a été saisi."""
        guard = self._guards.get(tab.tab_id)
        if guard is None:
            return None
        if tab.closed or not guard.active:
            await guard.drop()
            del self._guards[tab.tab_id]
            return None
        try:
            frame = await self._registry.main_frame_info(tab, stop_on_dialog=True)
        except (DialogBlocking, CdpError, ToolError):
            return guard
        if frame.loader_id != guard.loader_id:
            await guard.drop()
            del self._guards[tab.tab_id]
            return None
        return guard
