"""Fabrique du serveur MCP : de quoi il est construit, comment un appel d'outil le traverse.

Pourquoi ce module existe :
    Les bibliothèques du serveur gardent chacune une chose ; il faut bien quelque chose pour les
    assembler, une fois, de la même façon en production et dans les tests. Chaque dépendance que les
    tests remplacent est un champ de ``Dependencies``, donné à l'unique fabrique : il n'y a ni
    interrupteur, ni variable, ni fichier qui désactive un contrôle.
"""

from __future__ import annotations

import asyncio
import base64
import inspect
import json
import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Coroutine, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

import anyio
from anyio.streams.memory import MemoryObjectReceiveStream, MemoryObjectSendStream
from mcp import types
from mcp.server.fastmcp import Context, FastMCP
from mcp.server.fastmcp.server import Settings as FastMCPSettings
from mcp.server.fastmcp.tools import Tool
from mcp.server.stdio import stdio_server
from mcp.shared.message import SessionMessage
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import bounds
from . import i18n
from . import guide
from . import result_schema
from .actions import SETTLE_DOWNLOAD_START_S, SETTLE_LOAD_S, SETTLE_START_S, ActionContext, ActionOutcome, Actions
from .browser import BrowserAttachment, HttpGet, ProcNetReader, TabRegistry, default_http_get, read_proc_net_tcp
from .cdp import CdpConnection, CdpError
from .confirm import PROGRESS, Channel, ElicitationChannel, NativeDialogChannel, RequestLog, ambient_language, choose_channel, trusted_which
from .evidence import DownloadManager, EvidenceWriter
from .gate import GESTURE_TOOLS, Pacer
from .gestures import Activations
from .journal import CALL_FIELDS, CONFIRMATION_STATES, INTENT_LIMIT, CallFields, ClientInfo, Journal, JournalEntry
from .mount import MountChecker, Volume
from .operator_profile import DEFAULT_ORIGIN_POLICY, Limits, Profile, load_profile, profile_prefix
from .version import server_version  # noqa: F401 - ré-exporté : status le lit d'ici
from .origin_policy import OriginPolicy
from .permissions import PermissionGuard
from .output import BEFORE_CALL, CURRENT_CALL, EXIT_POINT_ATTRIBUTE, Abandonment, ToolError, ToolOutput, ToolResult, bounded_text, designate_profile, failed_call, new_operation_id, tool
from .perception import MaskDrawer, Perception, draw_mask
from .profile_watch import ProfileTrace
from .tab_state import TabState
from .upload import DepositFile
from .write_guard import DocumentGuards

SERVER_NAME = "mcp-server-diwall-browser"

# Les dix-sept outils, dans l'ordre du tableau de l'opérateur, et si chacun change la page.
TOOLS: tuple[tuple[str, bool], ...] = (
    ("status", False),
    ("list_tabs", False),
    ("open_tab", True),
    ("navigate", True),
    ("close_tab", False),
    ("observe", False),
    ("scroll", False),
    ("wait", False),
    ("click", True),
    ("fill", True),
    ("select_option", True),
    ("press_key", True),
    ("handle_dialog", True),
    ("save_evidence", False),
    ("save_page", False),
    ("upload_file", True),
    ("hand_over", True),
)

_log = logging.getLogger(__name__)

# ``status`` reste possible quand le journal ne s'écrit pas : c'est l'outil qui dit pourquoi.
NO_LINE_BEFORE = frozenset({"status"})
STARTED = "started"
ABANDONED = "abandoned"

# Le temps laissé à un appel abandonné pour défaire ce qu'il tenait (fenêtre, requêtes retenues, cadres cachés, réglage des
# téléchargements) ; un navigateur qui ne répond plus n'arrête pas le serveur au-delà.
CLEANUP_S = 10.0

JournalFactory = Callable[[Volume, Callable[[], ClientInfo | None]], Journal]


@dataclass
class Dependencies:
    """De quoi le serveur est construit ; les tests remplacent ceux-ci, et seulement ceux-ci."""

    load_profile: Callable[[], Profile]
    mount_checker: MountChecker
    cdp_factory: Callable[[], CdpConnection]
    http_get: HttpGet
    proc_net: ProcNetReader
    # La fenêtre de confirmation : où trouver ses outils, et l'environnement dans lequel elle est montrée
    # (``None`` : celui du serveur lui-même).
    which: Callable[[str], str | None]
    environ: Mapping[str, str] | None
    clock: Callable[[], float]
    sleep: Callable[[float], Awaitable[Any]]
    mask_drawer: MaskDrawer
    journal: JournalFactory
    # Délais des actions, les valeurs décidées par défaut. L'attente de la fenêtre est celle du profile
    # (``permissions.wait_s``) ; ``confirmation_timeout_s`` ne sert qu'aux essais, qui l'imposent.
    settle_start_s: float = SETTLE_START_S
    settle_load_s: float = SETTLE_LOAD_S
    settle_download_start_s: float = SETTLE_DOWNLOAD_START_S
    confirmation_timeout_s: float | None = None


def production_dependencies() -> Dependencies:
    """Les vraies : le profil de l'opérateur, les tables du noyau, le navigateur, l'horloge."""
    return Dependencies(
        load_profile=load_profile,
        mount_checker=MountChecker(),
        cdp_factory=CdpConnection,
        http_get=default_http_get,
        proc_net=read_proc_net_tcp,
        which=trusted_which,
        environ=None,
        clock=time.monotonic,
        sleep=asyncio.sleep,
        mask_drawer=draw_mask,
        journal=Journal,
    )


MAX_LOST_TABS = 20


@dataclass
class BrowserSession:
    """Une connexion au navigateur et ce qui vit dessus ; une nouvelle connexion en reçoit de nouveaux."""

    attachment: BrowserAttachment
    registry: TabRegistry
    perception: Perception
    downloads: DownloadManager
    evidence: EvidenceWriter
    volume: Volume
    # Les documents d'onglets qui portent un identifiant : ils vivent autant que la connexion qui les tient.
    guards: DocumentGuards
    # Les fichiers du dépôt que l'opérateur a accordés à un document : le navigateur les lit à l'envoi, souvent par un autre appel
    # que celui qui les a déposés, donc ils vivent aussi longtemps que la connexion.
    deposited: dict[str, list[tuple[str, DepositFile]]] = field(default_factory=dict)
    # Les onglets pris par un geste, les cadres qu'une boîte de dialogue a laissés cachés et les éléments déjà activés : le serveur
    # construit les actions de chaque appel, ce qui doit tenir d'un appel à l'autre vit donc ici.
    gesturing: set[str] = field(default_factory=set)
    pending_shows: dict[str, list[str]] = field(default_factory=dict)
    memory: Activations = field(default_factory=Activations)

    @property
    def alive(self) -> bool:
        return not self.attachment.connection.closed


class ServerState:
    """Ce que le serveur garde entre deux appels : la session du navigateur, les journaux, les plafonds.

    Le profil est relu à chaque appel, car l'opérateur peut le changer sans redémarrer le serveur.
    """

    def __init__(self, deps: Dependencies) -> None:
        self._deps = deps
        designate_profile(profile_prefix(deps.environ))
        self._session: BrowserSession | None = None
        self._volumes: dict[tuple[str, str | None], Volume] = {}
        self._journals: dict[tuple[str, str | None], Journal] = {}
        self._attach_lock = asyncio.Lock()
        # Les onglets que le dernier navigateur joint tenait quand il s'est arrêté (``None`` : aucun n'a été perdu), et ceux
        # qu'une session précédente a perdus : ce que ``status`` et les refus disent d'un navigateur arrêté.
        self._stopped_tabs: list[str] | None = None
        self._lost_tabs: list[str] = []
        self._not_journaled = 0
        self._warned_not_journaled = False
        self._client_info: ClientInfo | None = None
        self._profile_trace = ProfileTrace()
        # La dernière demande de fenêtre de ce processus, que ``status`` rend.
        self.requests = RequestLog()
        # Les accords « jusqu'à l'arrêt du serveur », les gestes sans fenêtre de l'heure : ce que les permissions retiennent.
        self.guard = PermissionGuard(clock=deps.clock)
        # Une seule fenêtre ouverte à la fois, quelle qu'elle soit : les autres attendent leur tour.
        self.window_turn = asyncio.Lock()
        self.pacer = Pacer(self._limits, clock=deps.clock, sleep=deps.sleep)
        self.origin_policy = OriginPolicy(
            profile=self.profile,
            window=self.native_channel,
            record=self._record_event,
            guard=self.guard,
            volume=self.volume,
            expire=self.forget_if_browser_lost,
        )

    @property
    def deps(self) -> Dependencies:
        return self._deps

    @property
    def session(self) -> BrowserSession | None:
        return self._session

    def profile(self) -> Profile:
        return self._deps.load_profile()

    def language(self) -> str:
        """La langue des phrases que l'opérateur lit : la clé ``language`` du profil, sinon la locale du processus, sinon l'anglais."""
        try:
            setting = self.profile().language
        except ToolError:
            setting = None
        return ambient_language(setting, self._deps.environ)

    def _limits(self) -> Limits:
        # Les plafonds tiennent sans profil lisible : une protection qui dépend d'un fichier facultatif manque
        # là où personne ne l'a écrit.
        try:
            return self.profile().limits
        except ToolError:
            return Limits()

    def forget_if_browser_lost(self) -> None:
        """Ce qui valait « tant que le navigateur est ouvert » finit avec la connexion au navigateur."""
        if self._session is not None and not self._session.alive:
            self.guard.forget_browser_grants()
            self.origin_policy.forget_browser()

    @staticmethod
    def _volume_key(profile: Profile) -> tuple[str, str | None]:
        return (str(profile.secrets_dir), None if profile.secrets_crypt_dir is None else str(profile.secrets_crypt_dir))

    def volume(self, profile: Profile) -> Volume:
        key = self._volume_key(profile)
        volume = self._volumes.get(key)
        if volume is None:
            volume = Volume(self._deps.mount_checker, *key)
            self._volumes[key] = volume
        return volume

    def journal(self, profile: Profile) -> Journal:
        key = self._volume_key(profile)
        journal = self._journals.get(key)
        if journal is None:
            journal = self._deps.journal(self.volume(profile), self.client_info)
            self._journals[key] = journal
        return journal

    # --- qui est le client ----------------------------------------------------------

    def client_info(self) -> ClientInfo | None:
        return self._client_info

    def remember_client(self, context: Context[Any, Any, Any] | None) -> None:
        params = _client_params(context)
        info = getattr(params, "clientInfo", None)
        if info is not None:
            self._client_info = (getattr(info, "name", None), getattr(info, "version", None))

    # --- la fenêtre native et les événements du serveur -----------------------------

    def wait_s(self, profile: Profile | None = None) -> float:
        """L'attente de la fenêtre : celle du profil (0, sans échéance), sauf quand les essais en imposent une."""
        if self._deps.confirmation_timeout_s is not None:
            return self._deps.confirmation_timeout_s
        if profile is None:
            try:
                profile = self.profile()
            except ToolError:
                return 0
        return profile.permissions.wait_s

    def native_channel(self, profile: Profile | None = None) -> NativeDialogChannel:
        """La fenêtre native, construite de la même façon pour une confirmation et pour une origine hors liste : l'attente,
        le nom et l'alerte viennent du profil relu."""
        deps = self._deps
        if profile is None:
            try:
                profile = self.profile()
            except ToolError:
                profile = None
        settings: dict[str, Any] = {
            "which": deps.which,
            "language_setting": None if profile is None else profile.language,
            "timeout_s": self.wait_s(profile),
            "label": None if profile is None else profile.label,
            "notify_command": () if profile is None else profile.permissions.notify_command,
            "on_alert_failure": self._alert_failed,
            "turn": self.window_turn,
        }
        if deps.environ is not None:
            settings["environ"] = deps.environ
        return NativeDialogChannel(**settings)

    def _alert_failed(self, reason: str) -> None:
        # L'alerte n'est qu'un signal : son échec laisse la fenêtre ouverte et une ligne au journal.
        self._record_event("notify_failed", {"reason": reason})

    def _record_event(self, event: str, changes: Mapping[str, str]) -> None:
        """Une ligne d'événement au journal : sans profil lisible ou volume fermé, le journal la compte et se tait."""
        try:
            self.journal(self.profile()).write_event(event, changes)
        except ToolError:
            self._not_journaled += 1

    # --- le journal de chaque appel -------------------------------------------------

    @property
    def operations_not_journaled(self) -> int:
        return self._not_journaled + sum(journal.operations_not_journaled for journal in self._journals.values())

    def journal_call(
        self, name: str, mutating: bool, envelope: dict[str, Any], intent: object, fields: Mapping[str, Any] | None = None
    ) -> None:
        """La ligne finale d'un appel, écrite d'après son résultat ; la ligne qui précède une action armée est celle de l'action."""
        server = envelope.get("server") or {}
        error = server.get("error") if isinstance(server.get("error"), dict) else None
        gate = server.get("gate") if isinstance(server.get("gate"), dict) else {}
        confirmation = gate.get("confirmation")
        origin = server.get("origin")
        touched = server.get("touched") if isinstance(server.get("touched"), dict) else None
        origin_after = server.get("origin_after")
        file_name, file_size = server.get("file_name"), server.get("file_size")
        file_digest, target_origin = server.get("file_digest"), server.get("target_origin")
        saved = name == "save_page"
        fields = fields or {}
        entry = JournalEntry(
            operation_id=str(server.get("operation_id", "")),
            tool=name,
            result="ok" if envelope.get("ok") is True else str((error or {}).get("code", "internal_error")),
            mutating=mutating,
            origin=origin if isinstance(origin, str) else None,
            intent=journal_intent(intent, server.get("typed")),
            red_list=gate.get("red_list") is True,
            confirmation=confirmation if confirmation in CONFIRMATION_STATES else "none",
            origin_policy=self._origin_policy_name(),
            touched=touched,
            origin_after=origin_after if isinstance(origin_after, str) else None,
            file_name=file_name if isinstance(file_name, str) else None,
            file_size=file_size if isinstance(file_size, int) else None,
            file_digest=file_digest if isinstance(file_digest, str) else None,
            target_origin=target_origin if isinstance(target_origin, str) else None,
            page_bytes=server.get("bytes") if saved and isinstance(server.get("bytes"), int) else None,
            page_turns=server.get("turns") if saved and isinstance(server.get("turns"), int) else None,
            page_complete=server.get("complete") if saved and isinstance(server.get("complete"), bool) else None,
            executed=fields.get("executed") if isinstance(fields.get("executed"), bool) else None,
            effect=fields.get("effect") if isinstance(fields.get("effect"), str) else None,
            answer=fields.get("answer") if isinstance(fields.get("answer"), str) else None,
            wait_ms=fields.get("wait_ms") if isinstance(fields.get("wait_ms"), int) else None,
            handover=fields.get("handover") if isinstance(fields.get("handover"), str) else None,
            key=fields.get("key") if isinstance(fields.get("key"), str) else None,
            target_role=fields.get("target_role") if isinstance(fields.get("target_role"), str) else None,
            target_digest=fields.get("target_digest") if isinstance(fields.get("target_digest"), str) else None,
            at_focus=fields.get("at_focus") if isinstance(fields.get("at_focus"), bool) else None,
            typing=fields.get("typing") if isinstance(fields.get("typing"), str) else None,
            category=_text_or_none(gate.get("category")),
            decision=_text_or_none(gate.get("decision")),
            mode=_text_or_none(gate.get("mode")),
            rule=_text_or_none(gate.get("rule")),
            signals=tuple(item for item in gate.get("signals", ()) if isinstance(item, str)) if isinstance(gate.get("signals"), list) else (),
            writes=gate.get("writes") if isinstance(gate.get("writes"), int) else None,
            write_detail=tuple(item for item in gate.get("write_detail", ()) if isinstance(item, str)) if isinstance(gate.get("write_detail"), list) else (),
            destinations=gate.get("destinations") if isinstance(gate.get("destinations"), dict) else None,
        )
        try:
            journal = self.journal(self.profile())
        except ToolError as exc:
            # Pas de profil, pas de volume où écrire : compté, dit une fois, jamais bloquant.
            self._not_journaled += 1
            if not self._warned_not_journaled:
                self._warned_not_journaled = True
                _log.warning("audit journal unavailable (%s); operations are not journaled", exc.code)
            return
        journal.write(entry)

    def journal_abandoned(self, name: str, mutating: bool, operation_id: str, intent: object, fields: Mapping[str, Any]) -> None:
        """La ligne d'un appel que le client a abandonné avant sa réponse : ce qu'il avait déjà fait partir y est dit."""
        try:
            journal = self.journal(self.profile())
        except ToolError:
            self._not_journaled += 1
            return
        journal.write(
            JournalEntry(
                operation_id=operation_id,
                tool=name,
                result=ABANDONED,
                mutating=mutating,
                intent=journal_intent(intent, None),
                origin_policy=self._origin_policy_name(),
                executed=fields.get("executed") is True if name in GESTURE_TOOLS else None,
                effect=fields.get("effect") if isinstance(fields.get("effect"), str) else None,
                answer=fields.get("answer") if isinstance(fields.get("answer"), str) else None,
                key=fields.get("key") if isinstance(fields.get("key"), str) else None,
                target_role=fields.get("target_role") if isinstance(fields.get("target_role"), str) else None,
                target_digest=fields.get("target_digest") if isinstance(fields.get("target_digest"), str) else None,
            )
        )

    def journal_lost(self, name: str, exc: Exception) -> None:
        """La ligne finale d'un appel n'a pas pu s'écrire pour une raison imprévue : comptée, jamais à la place du résultat."""
        self._not_journaled += 1
        _log.error("the journal line of %s was not written (%s)", name, type(exc).__name__)

    def journal_before(self, name: str, mutating: bool, operation_id: str, intent: object) -> None:
        """La ligne qui précède tout appel autre que ``status`` : sans elle, l'appel est refusé avant d'agir ou de lire.

        Sans profil il n'y a nulle part où écrire : l'outil se refuse lui-même, comme avant.
        """
        if name in NO_LINE_BEFORE:
            return
        try:
            profile = self.profile()
        except ToolError:
            return
        self.journal(profile).write_required(
            JournalEntry(
                operation_id=operation_id,
                tool=name,
                result=STARTED,
                mutating=mutating,
                intent=journal_intent(intent, None),
                origin_policy=self._origin_policy_name(),
            )
        )

    def _origin_policy_name(self) -> str:
        try:
            return self.profile().origin_policy
        except ToolError:
            return DEFAULT_ORIGIN_POLICY

    # --- la trace d'un changement des origines du profil ----------------------------

    def trace_profile(self) -> None:
        """Une fois par appel : comparer les listes d'origines à ce qui a été vu, laisser la trace d'un écart."""
        try:
            profile = self.profile()
            self._profile_trace.check(profile, self.volume(profile), self.journal(profile))
        except ToolError:
            # Pas de profil lisible : rien à comparer, et ``status`` le dit.
            return

    def drain_profile_notices(self) -> list[str]:
        return self._profile_trace.drain_notices()

    # --- le navigateur --------------------------------------------------------------

    async def browser(self) -> BrowserSession:
        """La session vivante, en se rattachant d'abord s'il n'y en a pas ou si la dernière a été perdue."""
        async with self._attach_lock:
            if self._session is not None and self._session.alive:
                return self._session
            if self._session is not None:
                self.forget_if_browser_lost()
                self._stopped_tabs = self._session.registry.tab_ids()
                await self._close_session()
            profile = self.profile()
            try:
                attachment = await BrowserAttachment.attach(
                    profile,
                    cdp_factory=self._deps.cdp_factory,
                    http_get=self._deps.http_get,
                    proc_net=self._deps.proc_net,
                )
            except ToolError as exc:
                if exc.code == "browser_unreachable":
                    raise self._unreachable(exc) from None
                raise
            volume = self.volume(profile)
            downloads = DownloadManager(
                volume, attachment.connection, ceiling=lambda: self.profile().limits.download_max_bytes,
                listed=self.origin_policy.listed,
                window_ms=lambda: self.profile().limits.download_window_ms,
                owned=lambda frame: registry.owns_frame(frame),
            )
            # Tant qu'un geste ne l'ouvre pas, le réglage de téléchargement est fermé : un téléchargement de page
            # entre le rattachement et la première action irait là où les réglages propres du navigateur le disent,
            # hors du volume.
            await downloads.forbid()
            registry = TabRegistry(attachment.connection, state=TabState(volume))
            if self._stopped_tabs is not None:
                self._lost_tabs = [*self._lost_tabs, *self._stopped_tabs][-(bounds.of("max_lost_tabs", MAX_LOST_TABS) or 0):]
                self._stopped_tabs = None
            registry.note_lost(self._lost_tabs)
            perception = Perception(
                registry,
                admit=self.origin_policy.admit,
                mask_drawer=self._deps.mask_drawer,
            )
            self._session = BrowserSession(
                attachment=attachment,
                registry=registry,
                perception=perception,
                downloads=downloads,
                evidence=EvidenceWriter(volume),
                volume=volume,
                guards=DocumentGuards(registry),
            )
            return self._session

    def _unreachable(self, refusal: ToolError) -> ToolError:
        """Le refus d'un navigateur qui ne répond pas, avec ce que le serveur sait de lui : arrêté ou jamais lancé, et la reprise."""
        if self._stopped_tabs is not None:
            lost = len(self._stopped_tabs)
            return ToolError(
                "browser_unreachable", i18n.say("err_browser_stopped", count=lost), extra_server={"browser_state": "stopped", "tabs_lost": lost}
            )
        return ToolError(
            "browser_unreachable",
            f"{refusal.message} ; " + i18n.say("err_browser_never_launched"),
            extra_server={"browser_state": "never_launched"},
        )

    async def close(self) -> None:
        """Quand le serveur s'arrête : téléchargements rendus au réglage propre du navigateur, connexion fermée.

        Les onglets que le serveur a ouverts restent ouverts, et le navigateur continue de tourner.
        """
        async with self._attach_lock:
            await self._close_session()

    async def _close_session(self) -> None:
        session, self._session = self._session, None
        if session is None:
            return
        if session.alive:
            try:
                await session.downloads.restore_default()
            except (ToolError, CdpError) as exc:
                _log.warning("the download setting could not be restored (%s)", type(exc).__name__)
        await session.attachment.close()


def _text_or_none(value: object) -> str | None:
    return value if isinstance(value, str) else None


def journal_intent(intent: object, typed: object) -> str:
    """L'intention du modèle, suivie de ce qui a été tapé, sous forme de marqueur : jamais la valeur elle-même."""
    text = intent if isinstance(intent, str) else ""
    if not isinstance(typed, str) or not typed:
        return text[: bounds.of("max_intent_chars", INTENT_LIMIT)]
    suffix = f" [input: {typed}]"
    limit = bounds.of("max_intent_chars", INTENT_LIMIT)
    return (text if limit is None else text[: max(limit - len(suffix), 0)]) + suffix


def _client_params(context: Context[Any, Any, Any] | None) -> Any:
    try:
        return context.request_context.session.client_params  # type: ignore[union-attr]
    except (AttributeError, LookupError, ValueError):
        return None


class _Approval(BaseModel):
    """Ce que demande la confirmation propre du client : un oui ou un non."""

    approve: bool = Field(description="True to let this one action go ahead.")


class ToolContext:
    """Ce qu'un outil atteint pendant un appel : l'état du serveur et le client de cet appel."""

    def __init__(self, state: ServerState, mcp: Context[Any, Any, Any] | None) -> None:
        self._state = state
        self._mcp = mcp

    @property
    def state(self) -> ServerState:
        return self._state

    @property
    def pacer(self) -> Pacer:
        return self._state.pacer

    @property
    def requests(self) -> RequestLog:
        return self._state.requests

    @property
    def origin_policy(self) -> OriginPolicy:
        return self._state.origin_policy

    def profile(self) -> Profile:
        return self._state.profile()

    async def browser(self) -> BrowserSession:
        return await self._state.browser()

    async def actions(self) -> Actions:
        profile = self.profile()
        session = await self.browser()
        deps = self._state.deps
        return Actions(
            ActionContext(
                profile=self._state.profile,
                registry=session.registry,
                perception=session.perception,
                origin_policy=self._state.origin_policy,
                pacer=self._state.pacer,
                channel=self.channel(profile),
                journal=self._state.journal(profile),
                volume=session.volume,
                evidence=session.evidence,
                downloads=session.downloads,
                settle_start_s=deps.settle_start_s,
                settle_load_s=deps.settle_load_s,
                settle_download_start_s=deps.settle_download_start_s,
                requests=self._state.requests,
                wait_s=round(self._state.wait_s(profile)),
                guard=self._state.guard,
                guards=session.guards,
                deposited=session.deposited,
                gesturing=session.gesturing,
                pending_shows=session.pending_shows,
                memory=session.memory,
            )
        )

    def channel(self, profile: Profile) -> Channel:
        """Où une confirmation serait demandée pour cet appel, choisi comme le décide le module de confirmation."""
        deps = self._state.deps
        settings: dict[str, Any] = {"language_setting": profile.language}
        if deps.environ is not None:
            settings["environ"] = deps.environ
        elicitation = ElicitationChannel(
            self._elicit, announced=self.client_elicits(), timeout_s=self._state.wait_s(profile), turn=self._state.window_turn, **settings
        )
        return choose_channel(profile, self._state.native_channel(profile), elicitation)

    def window(self, profile: Profile) -> NativeDialogChannel:
        """La fenêtre du serveur, sans repli : la confirmation du client ne montre pas un onglet et ne prouve aucune personne."""
        return self._state.native_channel(profile)

    def channel_name(self, profile: Profile) -> str:
        channel = self.channel(profile)
        if isinstance(channel, NativeDialogChannel):
            return "native"
        if isinstance(channel, ElicitationChannel):
            return "elicitation"
        return "none"

    def client_elicits(self) -> bool:
        """Dit si le client a déclaré, à l'ouverture de la session, qu'il peut interroger son utilisateur."""
        try:
            session = self._mcp.request_context.session  # type: ignore[union-attr]
        except (AttributeError, LookupError, ValueError):
            return False
        wanted = types.ClientCapabilities(elicitation=types.ElicitationCapability())
        return bool(session.check_client_capability(wanted))

    async def _elicit(self, text: str) -> bool | str | None:
        if self._mcp is None:
            return None
        result = await self._mcp.elicit(text, _Approval)
        # Le consentement est une réponse acceptée qui dit oui ; la fenêtre fermée sans réponse est « Annuler » ;
        # tout le reste est non.
        if result.action == "cancel":
            return "cancelled"
        return result.action == "accept" and getattr(result.data, "approve", False) is True

    @staticmethod
    def outcome(outcome: ActionOutcome) -> ToolOutput:
        """Ce qu'une action rapporte, tel qu'elle le rapporte : ses avis sont transmis intacts."""
        server = {**outcome.server, "gate": {**outcome.gate, **outcome.permission}}
        if outcome.typed_marker:
            server["typed"] = outcome.typed_marker
        return ToolOutput(server=server, page_content=outcome.page_content)


class ToolArguments(BaseModel):
    """Arguments d'un outil : un paramètre inconnu est refusé, jamais ignoré ; aucun paramètre n'approuve quoi que ce soit."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


def intent_field() -> Any:
    """Le paramètre ``intent`` partagé par les outils qui changent une page."""
    return Field(default="", description="Why you act, in a few words; kept in the journal.")


# --- enregistrement -------------------------------------------------------------


class _ServerTool(Tool):
    """Un outil de ce serveur : arguments contrôlés ici, résultat par le point de sortie unique."""

    entry: Any = Field(default=None, exclude=True)
    refusal: Any = Field(default=None, exclude=True)
    arguments_model: Any = Field(default=None, exclude=True)
    mutating: bool = Field(default=False, exclude=True)
    state: Any = Field(default=None, exclude=True)
    published_schema: dict[str, Any] = Field(default_factory=dict, exclude=True)

    @property
    def output_schema(self) -> dict[str, Any]:
        return self.published_schema

    async def run(
        self,
        arguments: dict[str, Any],
        context: Context[Any, Any, Any] | None = None,
        convert_result: bool = False,
    ) -> types.CallToolResult:
        """Répondre à un appel. Quoi qu'il arrive, le client reçoit l'enveloppe : une panne hors de l'outil sort en
        ``internal_error``, qui dit toujours ``executed`` pour un geste, et un appel abandonné laisse sa ligne au journal."""
        state: ServerState = self.state
        call = _Call()
        fields_token = CALL_FIELDS.set(call.fields)
        progress_token = PROGRESS.set(_progress_reporter(context))
        before_token = BEFORE_CALL.set(self._line_before(call))
        call_token = CURRENT_CALL.set(call)
        try:
            try:
                i18n.use(state.language())
                envelope, image = await run_apart(self._answer(call, arguments, context), call)
            except asyncio.CancelledError:
                if call.operation_id is not None and not call.answered and not call.fields.get("abandoned_journaled"):
                    state.journal_abandoned(self.name, self.mutating, call.operation_id, call.intent, call.fields)
                raise
            except Exception as exc:  # noqa: BLE001 - tout échec doit sortir sous forme d'enveloppe
                envelope, image = failed_call(self.name, call.operation_id or new_operation_id(), exc), None
                self._say_what_ran(envelope, call.fields)
        finally:
            CURRENT_CALL.reset(call_token)
            BEFORE_CALL.reset(before_token)
            PROGRESS.reset(progress_token)
            CALL_FIELDS.reset(fields_token)
        return call_result(envelope, image)

    def _line_before(self, call: _Call) -> Callable[[str, str], None]:
        def line_before(name: str, operation_id: str) -> None:
            try:
                self.state.journal_before(name, self.mutating, operation_id, call.intent)
            except ToolError:
                call.refused_before = True
                raise
            if name not in NO_LINE_BEFORE:
                call.operation_id = operation_id

        return line_before

    async def _answer(self, call: _Call, arguments: dict[str, Any], context: Context[Any, Any, Any] | None) -> ToolResult:
        state: ServerState = self.state
        state.remember_client(context)
        state.trace_profile()
        bounds.use(state._limits())
        try:
            parsed = self.arguments_model.model_validate(arguments if isinstance(arguments, dict) else {})
        except ValidationError as exc:
            envelope, image = await self.refusal(_argument_problems(exc))
        else:
            values = parsed.model_dump()
            # La raison d'une remise est ce que le modèle dit vouloir : le journal la garde à la place de l'intention.
            call.intent = values.get("intent", values.get("reason", ""))
            envelope, image = await self.entry(ToolContext(state, context), **values)
        self._say_what_ran(envelope, call.fields)
        # Un appel refusé faute de ligne n'a rien à ajouter : sa tentative est déjà comptée.
        if not call.refused_before:
            try:
                state.journal_call(self.name, self.mutating, envelope, call.intent, call.fields)
            except Exception as exc:  # noqa: BLE001 - le résultat d'un geste fait ne se perd pas pour une ligne
                state.journal_lost(self.name, exc)
                envelope["server"].setdefault("notices", []).append(i18n.say("notice_call_not_journaled"))
        call.answered = True
        return envelope, image

    def _say_what_ran(self, envelope: dict[str, Any], fields: Mapping[str, Any]) -> None:
        if self.name in GESTURE_TOOLS and isinstance(envelope.get("server"), dict):
            envelope["server"]["executed"] = fields.get("executed") is True
            if envelope["server"]["executed"] and isinstance(fields.get("effect"), str):
                envelope["server"]["effect"] = fields["effect"]
                if isinstance(fields.get("answer"), str):
                    envelope["server"]["answer"] = fields["answer"]


@dataclass
class _Call(Abandonment):
    """Ce que le serveur sait d'un appel pendant qu'il le traite."""

    fields: CallFields = field(default_factory=CallFields)
    intent: object = ""
    # L'identifiant de l'opération, une fois la ligne d'avant écrite ; sans elle, rien n'est à dire au journal.
    operation_id: str | None = None
    refused_before: bool = False
    answered: bool = False


async def run_apart(work: Coroutine[Any, Any, ToolResult], call: Abandonment) -> ToolResult:
    """Jouer un appel dans sa propre tâche, annulée une seule fois quand le client l'abandonne.

    L'annulation du SDK revient à chaque attente : le ménage d'un appel abandonné (fermer la fenêtre, faire échouer les requêtes
    retenues avant de lever la suspension, montrer les cadres) serait coupé à sa première attente. Ici il va jusqu'au bout.
    """
    task = asyncio.ensure_future(work)
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        call.abandoned = True
        task.cancel()
        with anyio.CancelScope(shield=True):
            done, _ = await asyncio.wait({task}, timeout=CLEANUP_S)
        if not done:
            _log.error("an abandoned call did not end in %.0f s", CLEANUP_S)
            task.cancel()
        elif not task.cancelled():
            task.exception()
        raise


def _progress_reporter(context: Context[Any, Any, Any] | None) -> Callable[[float], Awaitable[None]] | None:
    """La progression d'une attente, quand le client l'a demandée par un jeton ; sinon rien n'est envoyé."""
    try:
        meta = context.request_context.meta if context is not None else None
    except (AttributeError, LookupError, ValueError):
        return None
    if meta is None or getattr(meta, "progressToken", None) is None:
        return None

    async def report(waited_s: float) -> None:
        await context.report_progress(waited_s, None, i18n.say("progress_waiting", seconds=f"{waited_s:.0f}"))  # type: ignore[union-attr]

    return report


async def _no_arguments(ctx: Context[Any, Any, Any]) -> None:
    """Donne à l'outil enregistré sa place pour le contexte de l'appel."""


def _argument_problems(exc: ValidationError) -> list[str]:
    problems = []
    for error in exc.errors():
        location = ".".join(str(part) for part in error.get("loc", ())) or "arguments"
        kind = i18n.say("word_argument_unknown") if error.get("type") == "extra_forbidden" else i18n.say("word_argument_invalid")
        problems.append(f"{bounded_text(location, 64)} ({kind})")
    return problems


def _argument_refusal(name: str) -> Callable[..., Awaitable[ToolResult]]:
    @tool(name)
    async def refuse(problems: list[str]) -> ToolOutput:
        raise ToolError(
            "invalid_arguments",
            i18n.say("err_invalid_arguments") + ", ".join(problems),
        )

    return refuse


def call_result(envelope: dict[str, Any], image: bytes | None) -> types.CallToolResult:
    """L'enveloppe en premier contenu et en ``structuredContent``, l'image en second contenu ; marquée comme une erreur quand ok
    est faux. Le texte reste l'enveloppe entière : un client qui ne rend à son code qu'une erreur en rend ce texte."""
    content: list[types.TextContent | types.ImageContent] = [
        types.TextContent(type="text", text=json.dumps(envelope, ensure_ascii=False))
    ]
    if image is not None:
        content.append(types.ImageContent(type="image", data=base64.b64encode(image).decode("ascii"), mimeType="image/png"))
    return types.CallToolResult(content=content, structuredContent=envelope, isError=envelope.get("ok") is not True)


def tool_modules() -> dict[str, Any]:
    """Le module de chaque outil ; importé ici, à la construction du serveur, comme les outils utilisent ce module."""
    from .tools import (
        click,
        close_tab,
        fill,
        hand_over,
        handle_dialog,
        list_tabs,
        navigate,
        observe,
        open_tab,
        press_key,
        save_evidence,
        save_page,
        scroll,
        select_option,
        status,
        upload_file,
        wait,
    )

    modules = {
        "status": status,
        "list_tabs": list_tabs,
        "open_tab": open_tab,
        "navigate": navigate,
        "close_tab": close_tab,
        "observe": observe,
        "scroll": scroll,
        "wait": wait,
        "click": click,
        "fill": fill,
        "select_option": select_option,
        "press_key": press_key,
        "handle_dialog": handle_dialog,
        "save_evidence": save_evidence,
        "save_page": save_page,
        "upload_file": upload_file,
        "hand_over": hand_over,
    }
    return {name: modules[name] for name, _mutating in TOOLS}


def registered_tool(state: ServerState, name: str, mutating: bool, module: Any) -> _ServerTool:
    entry = module.run
    if getattr(entry, EXIT_POINT_ATTRIBUTE, None) != name:
        # Un outil qui ne passe pas par le point de sortie unique n'est pas enregistré du tout.
        raise TypeError(f"tool {name} does not go through the single exit point")
    arguments_model = module.Arguments
    description = inspect.cleandoc(entry.__doc__ or "")
    base = _ServerTool.from_function(_no_arguments, name=name, description=description, structured_output=False)
    return base.model_copy(
        update={
            "parameters": arguments_model.model_json_schema(by_alias=True),
            "entry": entry,
            "refusal": _argument_refusal(name),
            "arguments_model": arguments_model,
            "mutating": mutating,
            "state": state,
            "published_schema": result_schema.of_tool(name),
            "annotations": types.ToolAnnotations(readOnlyHint=not mutating),
        }
    )


def create_server(deps: Dependencies) -> FastMCP:
    """L'unique fabrique : la production l'appelle avec les vraies dépendances, les tests avec les leurs."""
    # Le SDK annote ``lifespan`` par un nom déclaré après sa classe de réglages : sans reconstruction, chaque lancement
    # écrit un avertissement sur la sortie d'erreur, avant tout message utile à qui lit une panne.
    FastMCPSettings.model_rebuild()
    state = ServerState(deps)
    modules = tool_modules()

    @asynccontextmanager
    async def lifespan(_server: FastMCP) -> AsyncIterator[None]:
        try:
            yield None
        finally:
            await state.close()

    server = _Server(
        name=SERVER_NAME,
        instructions=guide.INSTRUCTIONS,
        tools=[registered_tool(state, name, mutating, modules[name]) for name, mutating in TOOLS],
        lifespan=lifespan,
    )
    server.state = state
    return server


async def serve_until_the_input_ends(
    server: Any,
    read_stream: MemoryObjectReceiveStream[SessionMessage | Exception],
    write_stream: MemoryObjectSendStream[SessionMessage],
    options: Any,
) -> None:
    """Servir jusqu'à la fin de l'entrée, puis arrêter tout appel encore en cours.

    Fermer l'entrée est la façon dont un client MCP arrête le serveur qu'il a lancé, et ce qui arrive quand il meurt. Le
    SDK attend alors la fin de chaque appel en cours : une fenêtre sans échéance garderait le serveur en vie, fenêtre
    ouverte, sans personne pour lire la réponse. Ici la fin de l'entrée annule ces appels : la fenêtre est fermée, rien
    n'est exécuté et le journal dit ``abandoned``.
    """
    inner_send, inner_receive = anyio.create_memory_object_stream[SessionMessage | Exception](0)
    async with anyio.create_task_group() as group:

        async def forward() -> None:
            async with inner_send:
                async for message in read_stream:
                    await inner_send.send(message)
            group.cancel_scope.cancel()

        group.start_soon(forward)
        await server.run(inner_receive, write_stream, options)
        group.cancel_scope.cancel()


class _Server(FastMCP[Any]):
    """Le serveur FastMCP, dont l'entrée standard s'arrête avec le client (``serve_until_the_input_ends``) et dont un nom
    d'outil inconnu répond lui aussi par l'enveloppe."""

    state: ServerState

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        if self._tool_manager.get_tool(name) is not None:
            return await super().call_tool(name, arguments)
        i18n.use(self.state.language())
        shown = bounded_text(name, 64)

        @tool(shown)
        async def refuse() -> ToolOutput:
            raise ToolError("invalid_arguments", i18n.say("err_unknown_tool") + shown)

        return call_result(*await refuse())

    async def run_stdio_async(self) -> None:
        async with stdio_server() as (read_stream, write_stream):
            await serve_until_the_input_ends(
                self._mcp_server, read_stream, write_stream, self._mcp_server.create_initialization_options()
            )
