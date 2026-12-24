"""Se rattacher au navigateur en cours d'exécution de l'opérateur et n'agir que dans les onglets que le serveur a ouverts.

Pourquoi ce module existe :
    Le port de débogage donne à quiconque l'atteint tout le navigateur, sans mot de passe : il
    doit donc n'écouter que sur la boucle locale ; et le profil par défaut de l'opérateur ne
    doit jamais être celui auquel on se rattache. Une fois rattachée, une session au niveau du
    navigateur voit tous les onglets de l'opérateur, sa messagerie et sa banque comprises : quels
    onglets appartiennent au serveur est décidé ici, une fois, et rien d'aucun autre onglet n'est
    jamais gardé, rendu ni journalisé.
"""

from __future__ import annotations

import asyncio
import contextlib
import errno
import http.client
import ipaddress
import json
import logging
import os
import pwd
import re
import secrets
import socket
import sys
import time
from collections.abc import Awaitable, Callable, Iterable, Iterator
from dataclasses import dataclass, field
from typing import Any, Protocol

from . import bounds
from . import i18n
from .cdp import DEFAULT_TIMEOUT_S, CdpConnection, CdpError, EventWaiter
from .operator_profile import environment_dirs
from .origin import Origin, OriginError, is_blank, origin_of_url, split_host_port, split_url
from .output import ToolError
from .tab_state import TabState

LOOPBACK_HOST = "127.0.0.1"
VERSION_PATH = "/json/version"
HTTP_TIMEOUT_S = 3.0
MAX_VERSION_BYTES = 64 * 1024
MAX_PROC_NET_BYTES = 32 * 1024 * 1024
DEFAULT_NAVIGATION_TIMEOUT_S = 15.0
MAX_NAVIGATION_TIMEOUT_S = 60.0
BLANK = "about:blank"
# Une page qui crée des cadres sans fin ne remplit pas la mémoire : les plus anciens sont oubliés.
PAGE_FRAMES_KEPT = 10_000
WINDOW_ORIGIN_WAIT_S = 1.0

# Répertoire de données utilisateur par défaut de chaque famille, sous le répertoire de configuration.
# Depuis Chrome 136, le port de débogage y est ignoré.
DEFAULT_DATA_DIRS: dict[str, tuple[str, ...]] = {
    "chrome": ("google-chrome",),
    "chromium": ("chromium",),
    "brave": ("BraveSoftware", "Brave-Browser"),
    "opera": ("opera",),
}

# Réponse du navigateur quand un appel nomme une session qui n'existe plus.
SESSION_NOT_FOUND = -32001
_SERVER_ERROR = -32000
# Le nom du monde isolé où tournent les scripts du serveur.
_WORLD_NAME = "mcp-server-diwall-browser"
# Un appel qui laisse partir ou fait échouer une requête retenue : la page l'attend, il ne dure pas.
REQUEST_CALL_TIMEOUT_S = 5.0
# Le navigateur ne garde aucun corps de requête pour le serveur, qui n'en lit pas.
_NO_BODIES = {"maxTotalBufferSize": 0, "maxResourceBufferSize": 0}
# Prendre chaque travailleur partagé à sa naissance, arrêté, le temps de lui poser ses limites.
_WORKER_ATTACH = {
    "autoAttach": True, "waitForDebuggerOnStart": True, "flatten": True, "filter": [{"type": "shared_worker"}, {"exclude": True}]
}
# Rattacher chaque cadre d'un autre site (et les autres cibles filles de la page) en l'arrêtant au démarrage, le temps d'y poser la suspension.
_FRAME_ATTACH: dict[str, Any] = {"autoAttach": True, "waitForDebuggerOnStart": True, "flatten": True}

TCP_STATES = {
    "01": "ESTABLISHED",
    "02": "SYN_SENT",
    "03": "SYN_RECV",
    "04": "FIN_WAIT1",
    "05": "FIN_WAIT2",
    "06": "TIME_WAIT",
    "07": "CLOSE",
    "08": "CLOSE_WAIT",
    "09": "LAST_ACK",
    "0A": "LISTEN",
    "0B": "CLOSING",
    "0C": "NEW_SYN_RECV",
}

_SLOT_RE = re.compile(r"[0-9]+:")
_IPV4_ENDPOINT_RE = re.compile(r"([0-9A-Fa-f]{8}):([0-9A-Fa-f]{4})")
_IPV6_ENDPOINT_RE = re.compile(r"([0-9A-Fa-f]{32}):([0-9A-Fa-f]{4})")
_STATE_RE = re.compile(r"[0-9A-Fa-f]{2}")
_UID_RE = re.compile(r"[0-9]{1,10}")
_NET_ERROR_RE = re.compile(r"[A-Za-z0-9_.:\-]{1,100}")
_LOOPBACK_V4 = ipaddress.IPv4Network("127.0.0.0/8")
_LOOPBACK_V6 = ipaddress.IPv6Address("::1")
_LOOPBACK_WS_HOSTS = frozenset({"127.0.0.1", "[::1]"})

# Lire l'adresse d'un onglet laissé par une session précédente : une page qui attend une boîte de dialogue
# ne répond pas, et le listage ne doit pas la suivre longtemps.
_PREVIOUS_READ_TIMEOUT_S = 3.0

_log = logging.getLogger(__name__)


# --- Contrôle de bouclage du port de débogage ---------------------------------------------


class ProcNetError(ValueError):
    """Une table de sockets de /proc/net n'a pas pu être comprise."""


@dataclass(frozen=True)
class Listener:
    """Une socket d'une table de /proc/net : son adresse locale, son port, son état et le compte qui la possède."""

    address: ipaddress.IPv4Address | ipaddress.IPv6Address
    port: int
    state: str
    uid: int


def parse_proc_net_tcp(text: str, *, ipv6: bool) -> list[Listener]:
    """Analyser ``/proc/net/tcp`` (ou ``tcp6`` quand ``ipv6``).

    Une ligne mal formée lève au lieu d'être sautée : la ligne sautée pourrait être la socket même qui écoute
    sur toutes les interfaces. Un texte vide est une table sans socket ; le noyau n'en écrit jamais (l'en-tête
    est toujours là), il représente la table d'un noyau sans IPv6.
    """
    lines = text.splitlines()
    if not lines:
        return []
    header = lines[0].split()
    if len(header) < 4 or header[0] != "sl" or header[1] != "local_address" or header[3] != "st":
        raise ProcNetError("line 1: not a socket table header")
    endpoint_re = _IPV6_ENDPOINT_RE if ipv6 else _IPV4_ENDPOINT_RE
    listeners = []
    for number, line in enumerate(lines[1:], start=2):
        fields = line.split()
        if len(fields) < 8 or not _SLOT_RE.fullmatch(fields[0]):
            raise ProcNetError(f"line {number}: wrong fields")
        local = endpoint_re.fullmatch(fields[1])
        if (
            local is None
            or endpoint_re.fullmatch(fields[2]) is None
            or not _STATE_RE.fullmatch(fields[3])
            or not _UID_RE.fullmatch(fields[7])
        ):
            raise ProcNetError(f"line {number}: wrong fields")
        state = fields[3].upper()
        listeners.append(
            Listener(
                address=_decode_address(local.group(1), ipv6=ipv6),
                port=int(local.group(2), 16),
                state=TCP_STATES.get(state, state),
                uid=int(fields[7]),
            )
        )
    return listeners


def _decode_address(hex_text: str, *, ipv6: bool) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    # Le noyau affiche chaque mot de 32 bits de l'adresse comme un entier dans l'ordre des octets de la
    # machine (petit-boutiste sur le matériel habituel).
    raw = b"".join(
        int(hex_text[i : i + 8], 16).to_bytes(4, sys.byteorder) for i in range(0, len(hex_text), 8)
    )
    return ipaddress.IPv6Address(raw) if ipv6 else ipaddress.IPv4Address(raw)


def is_loopback(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """127.0.0.0/8, ::1 et ::ffff:127.0.0.0/8, rien d'autre."""
    if isinstance(address, ipaddress.IPv4Address):
        return address in _LOOPBACK_V4
    if address == _LOOPBACK_V6:
        return True
    mapped = address.ipv4_mapped
    return mapped is not None and mapped in _LOOPBACK_V4


def account_name(uid: int) -> str:
    """Le nom du compte de ``uid`` ; ``uid <n>`` quand le système ne le connaît pas."""
    try:
        return pwd.getpwuid(uid).pw_name
    except KeyError:
        return f"uid {uid}"


def verify_loopback_listening(
    port: int, *, tcp_text: str | None, tcp6_text: str | None, server_uid: int | None = None
) -> None:
    """Refuser sauf si toute socket qui écoute sur ``port`` est liée à la boucle locale et au compte du serveur.

    ``None`` représente une table qui n'a pas pu être lue. ``server_uid`` vaut l'uid effectif du processus :
    un écouteur d'un autre compte, ouvert avant le navigateur, recevrait ce que le serveur tape.
    """
    try:
        if tcp_text is None or tcp6_text is None:
            raise ProcNetError("table unreadable")
        listeners = parse_proc_net_tcp(tcp_text, ipv6=False) + parse_proc_net_tcp(tcp6_text, ipv6=True)
    except ProcNetError:
        raise ToolError("debug_endpoint_undetermined", i18n.say("err_debug_port_undetermined")) from None
    bound = [entry for entry in listeners if entry.port == port and entry.state == "LISTEN"]
    if not bound:
        raise ToolError("browser_unreachable", i18n.say("err_browser_not_answering"))
    if not all(is_loopback(entry.address) for entry in bound):
        raise ToolError("debug_endpoint_not_loopback", i18n.say("err_debug_port_not_loopback"))
    own_uid = os.geteuid() if server_uid is None else server_uid
    foreign = sorted({entry.uid for entry in bound if entry.uid != own_uid})
    if foreign:
        holders = ", ".join(i18n.say("holder_account", name=account_name(uid), uid=uid) for uid in foreign)
        raise ToolError(
            "debug_endpoint_other_account",
            i18n.say(
                "err_debug_port_other_account", port=port, holders=holders, server=account_name(own_uid), server_uid=own_uid
            ),
        )


def kernel_supports_ipv6() -> bool:
    """Faux seulement quand le noyau refuse de créer la moindre socket IPv6."""
    family = getattr(socket, "AF_INET6", None)
    if family is None:
        return True
    try:
        probe = socket.socket(family, socket.SOCK_STREAM)
    except OSError as exc:
        return exc.errno != errno.EAFNOSUPPORT
    probe.close()
    return True


def read_proc_net_tcp(
    *, directory: str = "/proc/net", ipv6_supported: Callable[[], bool] = kernel_supports_ipv6
) -> tuple[str | None, str | None]:
    """Lire les tables de sockets IPv4 et IPv6 ; ``None`` pour une table qui ne peut pas être lue.

    Un noyau sans IPv6 n'a pas de table ``tcp6`` et ne peut contenir aucune socket IPv6 ;
    c'est seulement dans ce cas que la table manquante est lue comme vide.
    """
    tcp = _read_table(os.path.join(directory, "tcp"))
    tcp6_path = os.path.join(directory, "tcp6")
    tcp6 = _read_table(tcp6_path)
    if tcp6 is None and not os.path.lexists(tcp6_path) and not ipv6_supported():
        tcp6 = ""
    return tcp, tcp6


def _read_table(path: str) -> str | None:
    try:
        with open(path, "rb") as handle:
            raw = handle.read(MAX_PROC_NET_BYTES + 1)
    except OSError:
        return None
    if not raw or len(raw) > MAX_PROC_NET_BYTES:
        return None
    try:
        return raw.decode("ascii")
    except UnicodeDecodeError:
        return None


# --- Profil dédié -------------------------------------------------------------------------


def default_data_dirs(family: str, home: str, *, config_home: str | None = None) -> list[str]:
    """Où ``family`` garde son profil par défaut : sous ~/.config, et sous $XDG_CONFIG_HOME quand l'opérateur l'a défini."""
    if family not in DEFAULT_DATA_DIRS:
        raise ValueError(f"unknown browser family: {family!r}")
    bases = [os.path.join(home, ".config")]
    if config_home and os.path.isabs(config_home):
        bases.append(config_home)
    return [os.path.join(base, *DEFAULT_DATA_DIRS[family]) for base in bases]


def check_profile_dir(family: str, profile_dir: str, home: str, *, config_home: str | None = None) -> None:
    """Refuser un répertoire de profil qui est, ou se trouve dans, celui par défaut de la famille."""
    real_profile = os.path.realpath(profile_dir)
    for default in default_data_dirs(family, home, config_home=config_home):
        real_default = os.path.realpath(default)
        inside = real_profile.startswith(real_default.rstrip(os.sep) + os.sep)
        if real_profile == real_default or inside:
            raise ToolError("profile_dir_is_default", i18n.say("err_default_profile"))


# --- Rattachement -------------------------------------------------------------------------


HttpGet = Callable[[int], tuple[int, bytes]]
ProcNetReader = Callable[[], tuple[str | None, str | None]]


def default_http_get(port: int, path: str = VERSION_PATH, *, timeout: float = HTTP_TIMEOUT_S) -> tuple[int, bytes]:
    """GET ``path`` sur 127.0.0.1:``port`` ; l'hôte est fixe, jamais pris dans des données."""
    connection = http.client.HTTPConnection(LOOPBACK_HOST, port, timeout=timeout)
    try:
        connection.request("GET", path)
        response = connection.getresponse()
        return response.status, response.read(MAX_VERSION_BYTES + 1)
    finally:
        connection.close()


def check_debugger_url(url: object, port: int) -> str:
    """N'accepter que ws://127.0.0.1:<port>/… ou ws://[::1]:<port>/…"""
    try:
        if not isinstance(url, str):
            raise OriginError("malformed")
        parts = split_url(url)
    except OriginError:
        raise ToolError("debug_endpoint_undetermined", i18n.say("err_debug_port_undetermined")) from None
    if parts.scheme != "ws" or not parts.has_authority or parts.userinfo is not None:
        raise ToolError("debug_endpoint_undetermined", i18n.say("err_debug_port_undetermined"))
    try:
        host, port_text = split_host_port(parts.hostport)
    except OriginError:
        raise ToolError("debug_endpoint_undetermined", i18n.say("err_debug_port_undetermined")) from None
    if host not in _LOOPBACK_WS_HOSTS:
        raise ToolError("debug_endpoint_not_loopback", i18n.say("err_debug_port_not_loopback"))
    # Le contrôle de bouclage ne couvrait que ce port ; un autre n'est pas contrôlé.
    if port_text != str(port):
        raise ToolError("debug_endpoint_undetermined", i18n.say("err_debug_port_undetermined"))
    return url


class _BrowserProfile(Protocol):
    @property
    def browser(self) -> Any: ...


class BrowserAttachment:
    """Une connexion au navigateur de l'opérateur, faite seulement après que chaque contrôle a réussi."""

    def __init__(self, connection: CdpConnection, *, product: str, version: str, profile_dir_declared: str, user_agent: str = "") -> None:
        self._connection = connection
        self._user_agent = user_agent
        self._product = product
        self._version = version
        self._profile_dir_declared = profile_dir_declared

    @property
    def connection(self) -> CdpConnection:
        return self._connection

    @property
    def user_agent(self) -> str:
        """L'agent utilisateur annoncé par le navigateur ; seul le jeton ``OPR/`` y nomme un produit (``browser_product``)."""
        return self._user_agent

    @classmethod
    async def attach(
        cls,
        profile: _BrowserProfile,
        *,
        cdp_factory: Callable[[], CdpConnection] = CdpConnection,
        http_get: HttpGet = default_http_get,
        proc_net: ProcNetReader = read_proc_net_tcp,
        home: str | None = None,
        config_home: str | None = None,
    ) -> BrowserAttachment:
        """Contrôler le port, le profil et le point d'accès annoncé, puis se connecter.

        Le serveur ne lance ni ne ferme jamais le navigateur de l'opérateur, et ne relaie jamais son port.
        """
        settings = profile.browser
        port = settings.debug_port
        tcp_text, tcp6_text = proc_net()
        verify_loopback_listening(port, tcp_text=tcp_text, tcp6_text=tcp6_text)
        dirs = environment_dirs()
        check_profile_dir(
            settings.family,
            settings.profile_dir,
            dirs.home if home is None else home,
            config_home=dirs.config_home if config_home is None else config_home,
        )
        ws_url = check_debugger_url(await _announced_url(http_get, port), port)
        connection = cdp_factory()
        await connection.connect(ws_url)
        try:
            version = await connection.send("Browser.getVersion")
            await connection.send("Target.setDiscoverTargets", {"discover": True})
        except CdpError:
            await connection.close()
            raise ToolError("browser_unreachable", i18n.say("err_browser_not_answering")) from None
        except BaseException:
            await connection.close()
            raise
        product_text = version.get("product")
        product, _, number = (product_text if isinstance(product_text, str) else "").partition("/")
        agent = version.get("userAgent")
        return cls(connection, product=product, version=number, profile_dir_declared=settings.profile_dir, user_agent=agent if isinstance(agent, str) else "")

    def describe(self) -> dict[str, str]:
        return {
            "product": self._product,
            "version": self._version,
            "profile_dir_declared": self._profile_dir_declared,
        }

    async def close(self) -> None:
        """Fermer la connexion ; le navigateur reste ouvert."""
        await self._connection.close()


async def _end(*tasks: asyncio.Future[Any]) -> None:
    """Annuler ce qui court encore et attendre sa fin. ``asyncio.wait`` ne lève pas ce que lèvent les tâches : l'annulation de
    l'appelant, elle, traverse, et un appel abandonné ne continue pas son geste."""
    running = [task for task in tasks if not task.done()]
    for task in running:
        task.cancel()
    if running:
        await asyncio.wait(running)
    for task in tasks:
        if not task.cancelled():
            task.exception()


async def _announced_url(http_get: HttpGet, port: int) -> object:
    try:
        # Une requête bloquante, tenue hors de la boucle d'événements pendant tout son délai.
        status, body = await asyncio.to_thread(http_get, port)
    except (OSError, http.client.HTTPException) as exc:
        _log.debug("debugging endpoint unreachable (%s)", type(exc).__name__)
        raise ToolError("browser_unreachable", i18n.say("err_browser_not_answering")) from None
    if status != 200 or len(body) > MAX_VERSION_BYTES:
        raise ToolError("browser_unreachable", i18n.say("err_browser_not_answering"))
    try:
        info = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise ToolError("browser_unreachable", i18n.say("err_browser_not_answering")) from None
    if not isinstance(info, dict) or "webSocketDebuggerUrl" not in info:
        raise ToolError("browser_unreachable", i18n.say("err_browser_not_answering"))
    return info["webSocketDebuggerUrl"]


# --- Onglets ------------------------------------------------------------------------------


@dataclass(eq=False)
class Tab:
    """Un onglet que le serveur possède. ``target_id`` et ``session_id`` ne quittent jamais le serveur."""

    tab_id: str
    adopted: bool
    target_id: str = field(repr=False)
    session_id: str = field(repr=False)
    main_frame_id: str | None = field(default=None, repr=False)
    # {"type", "message"} d'une boîte de dialogue ouverte ; le message est une donnée de page non fiable.
    dialog: dict[str, str] | None = field(default=None, repr=False)
    # Adresse du cadre qui a ouvert la boîte de dialogue, telle que le navigateur la rapporte.
    dialog_url: str | None = field(default=None, repr=False)
    # Dit si le cadre principal charge, d'après les événements de chargement du navigateur.
    loading: bool = field(default=False, repr=False)
    # Le monde isolé du cadre principal où tournent les scripts du serveur ; recréé quand le navigateur dit qu'il n'existe plus.
    world_id: int | None = field(default=None, repr=False)
    # Les sessions des cadres d'un autre site (un autre processus) que la suspension des requêtes a rattachées ; vide hors suspension.
    frame_sessions: set[str] = field(default_factory=set, repr=False)
    # Un cadre d'un autre site a refusé la suspension en cours : ses envois ont pu partir sans être vus.
    unheld_frame: bool = field(default=False, repr=False)
    # Les voies, vues pendant la suspension en cours, par où un envoi a pu partir sans être retenu : ``websocket``, ``new_window``.
    unseen_ways: set[str] = field(default_factory=set, repr=False)
    # Les WebSocket ouverts par le document : identifiant du navigateur et origine (``None`` : illisible).
    sockets: dict[str, Origin | None] = field(default_factory=dict, repr=False)
    closed: bool = False


@dataclass(eq=False)
class PreviousTab:
    """Un onglet qu'un processus arrêté a laissé ouvert : il se liste et se ferme, il ne se pilote pas.

    Il n'est pas un ``Tab`` et n'entre jamais dans ``TabRegistry._tabs`` : aucun outil autre que
    ``list_tabs`` et ``close_tab`` ne le résout.
    """

    tab_id: str
    target_id: str = field(repr=False)
    session_id: str = field(repr=False)


@dataclass(frozen=True)
class TabInfo:
    tab_id: str
    # Origine canonique, "about:blank", ou None pour une adresse sans origine web (une page d'erreur, par exemple).
    origin: str | None
    adopted: bool


@dataclass(frozen=True)
class PreviousTabInfo:
    """Un onglet d'une session précédente tel que ``list_tabs`` le dit : un identifiant neuf et son origine."""

    tab_id: str
    origin: str | None


@dataclass(frozen=True)
class FrameInfo:
    url: str
    origin: Origin | None
    loader_id: str
    frame_id: str
    mime_type: str = ""


@dataclass(frozen=True)
class NavigationResult:
    """``loaded`` est faux quand l'échéance est passée d'abord ; un avis le dit."""

    loaded: bool


def check_navigable(url: object) -> Origin:
    """L'origine d'une adresse que le serveur peut ouvrir : http ou https seulement.

    Ce contrôle ne regarde que le schéma ; la politique d'origines décide ensuite si le site est ouvert
    (``OriginPolicy.require_navigation``, appelée par ``open_tab`` et ``navigate``).
    """
    try:
        return origin_of_url(url)  # type: ignore[arg-type]
    except OriginError as exc:
        if exc.reason == "forbidden_scheme":
            raise ToolError("forbidden_scheme", i18n.say("err_only_http")) from None
        raise ToolError(
            "navigation_failed", i18n.say("err_address_refused", reason=exc.reason), extra_server={"reason": exc.reason}
        ) from None


class DialogBlocking(Exception):
    """Une lecture de page a abandonné parce qu'une boîte de dialogue bloque la page.

    Tant qu'une boîte de dialogue est ouverte, la page ne répond à aucun appel, pas même à l'arbre des
    cadres ; une lecture qui l'attendrait ne ferait que dépasser son délai.
    """


HANDLE_DIALOG = "handle_dialog"


def dialog_refusal() -> ToolError:
    """Le refus de toute action autre que le traitement de la boîte de dialogue tant qu'une est ouverte.

    La boîte de dialogue couvre toute la page tant qu'elle est ouverte : le code est celui d'un élément
    recouvert par autre chose.
    """
    return ToolError("element_obscured", i18n.say("err_dialog_first"), action_expected=HANDLE_DIALOG)


def _navigation_timeout(timeout_s: object) -> float:
    if isinstance(timeout_s, bool) or not isinstance(timeout_s, (int, float)) or not timeout_s >= 0:
        raise ValueError("timeout_s is a non-negative number of seconds")
    return min(float(timeout_s), bounds.of("max_navigation_s", int(MAX_NAVIGATION_TIMEOUT_S)) or float("inf"))


class TabRegistry:
    """Les onglets que le serveur a ouverts, et les fenêtres que leurs pages ont ouvertes.

    Toute autre cible que le navigateur annonce est ignorée à l'arrivée : rien n'en est gardé, donc rien
    n'en peut être rendu ni journalisé.
    """

    def __init__(self, connection: CdpConnection, state: TabState | None = None) -> None:
        self._connection = connection
        self._state = state
        self._tabs: dict[str, Tab] = {}
        # Les ordres partis sans attendre leur réponse, gardés tant qu'ils courent.
        self._unanswered: set[asyncio.Future[Any]] = set()
        self._previous: dict[str, PreviousTab] = {}
        self._previous_read = False
        # Les onglets remis à la personne : chacun et la remise dont il vient ; le nombre de remises qu'un onglet a connues.
        self._handed: dict[str, str] = {}
        self._handovers: dict[str, int] = {}
        self._adopting: set[str] = set()
        # Les cadres des onglets du serveur et les fenêtres que leurs pages ouvrent, gardés après leur départ : un téléchargement peut
        # commencer dans un cadre que la page retire aussitôt.
        self._page_frames: dict[str, None] = {}
        self._adoptions_in_flight = 0
        # Les travailleurs partagés du navigateur : leur adresse seule. Leurs envois ne passent par aucune suspension (mesuré).
        self._shared_workers: dict[str, str] = {}
        # Les documents qui portent un identifiant, par onglet : leur origine et celles du fichier ; et les travailleurs partagés
        # tenus pour eux : session, (cible, origines permises).
        self._confining: dict[str, tuple[Origin, frozenset[Origin]]] = {}
        self._confined: dict[str, tuple[str, frozenset[Origin]]] = {}
        self._notices: list[str] = []
        self._lost: set[str] = set()
        connection.add_event_handler(self._on_event)

    # --- opérations publiques -----------------------------------------------------------------

    async def open_tab(self, url: str | None = None) -> Tab:
        if url is not None:
            check_navigable(url)
        created = await self._connection.send("Target.createTarget", {"url": BLANK})
        target_id = created.get("targetId")
        if not isinstance(target_id, str) or not target_id:
            raise CdpError(0, "no target identifier in the answer")
        try:
            session_id = await self._connection.attach(target_id)
        except BaseException:
            await self._close_target_quietly(target_id)
            raise
        tab = self._register(target_id, session_id, adopted=False)
        try:
            await self._prepare(tab)
        except BaseException:
            self._forget(tab)
            await self._close_target_quietly(target_id)
            raise
        if url is not None:
            await self.navigate(tab, url)
        return tab

    def tab_ids(self) -> list[str]:
        """Les identifiants des onglets que le serveur tient en ce moment."""
        return list(self._tabs)

    def note_lost(self, tab_ids: Iterable[str]) -> None:
        """Dire que des onglets d'une connexion perdue n'existent plus : l'avis part au premier appel, ``get`` les nomme."""
        lost = [tab_id for tab_id in tab_ids if tab_id not in self._lost]
        self._lost.update(lost)
        if lost:
            self._notices.append(
                i18n.say("notice_browser_relaunched", tabs=", ".join(lost))
            )

    @property
    def connected(self) -> bool:
        """La connexion au navigateur tient-elle encore ?"""
        return not self._connection.closed

    def get(self, tab_id: str) -> Tab:
        tab = self._tabs.get(tab_id) if isinstance(tab_id, str) else None
        if tab is None or tab.closed:
            if isinstance(tab_id, str) and tab_id in self._previous:
                raise ToolError("tab_not_owned", i18n.say("err_tab_previous_session"))
            if isinstance(tab_id, str) and tab_id in self._lost:
                raise ToolError("tab_not_owned", i18n.say("err_tab_lost"))
            raise ToolError("tab_not_owned", i18n.say("err_tab_not_owned"))
        if tab_id in self._handed:
            raise ToolError("tab_handed_over", i18n.say("err_tab_handed_over"))
        return tab

    def held(self, tab_id: str) -> Tab | None:
        """L'onglet encore ouvert, remis ou non : pour la remise elle-même."""
        tab = self._tabs.get(tab_id)
        return None if tab is None or tab.closed else tab

    @contextlib.contextmanager
    def handed_over(self, tab_id: str) -> Iterator[None]:
        """Retirer l'onglet, et les fenêtres qu'il ouvre pendant ce temps, à tout ce qui le lit ou y agit."""
        self._hand(tab_id, tab_id)
        try:
            yield
        finally:
            self._handed = {held: root for held, root in self._handed.items() if root != tab_id}

    def _hand(self, tab_id: str, root: str) -> None:
        self._handed[tab_id] = root
        self._handovers[tab_id] = self._handovers.get(tab_id, 0) + 1

    def handovers(self, tab_id: str) -> int:
        """Combien de fois cet onglet a été remis : une lecture le relève à son départ et le compare à sa fin."""
        return self._handovers.get(tab_id, 0)

    def refuse_a_read_a_handover_crossed(self, tab_id: str, before: int) -> None:
        """Une lecture commencée avant une remise et finie pendant ou après elle a pu voir la saisie : elle ne rend rien."""
        if self.handovers(tab_id) != before:
            raise ToolError("tab_handed_over", i18n.say("err_tab_handed_over"))

    async def bring_to_front(self, tab: Tab) -> None:
        """Mettre l'onglet devant, fenêtre comprise : le clavier suit, d'où le seul emploi après un clic de la personne."""
        await self._connection.send("Page.bringToFront", session_id=tab.session_id)

    async def list_tabs(self) -> list[TabInfo]:
        infos = []
        for tab in list(self._tabs.values()):
            try:
                frame = await self.main_frame_info(tab, stop_on_dialog=True)
            except ToolError as exc:
                if exc.code == "tab_not_owned":
                    continue
                raise
            except DialogBlocking:
                # La page ne répond à rien tant qu'une boîte de dialogue est ouverte ; l'adresse de la boîte
                # elle-même dit où est l'onglet.
                frame = FrameInfo(url=tab.dialog_url or "", origin=_origin_or_none(tab.dialog_url), loader_id="", frame_id="")
            infos.append(TabInfo(tab_id=tab.tab_id, origin=origin_label(frame), adopted=tab.adopted))
        return infos

    async def list_previous_tabs(self) -> list[PreviousTabInfo]:
        """Les onglets qu'un processus arrêté a laissés ouverts et qui existent encore : à fermer, jamais à piloter."""
        await self._recover_previous()
        infos = []
        for previous in list(self._previous.values()):
            info = await self._previous_info(previous)
            if info is not None:
                infos.append(info)
        return infos

    async def close_tab(self, tab_id: str) -> None:
        previous = self._previous.get(tab_id) if isinstance(tab_id, str) else None
        if previous is not None:
            await self._close_previous(previous)
            return
        tab = self.get(tab_id)
        try:
            await self._connection.send("Target.closeTarget", {"targetId": tab.target_id})
        except CdpError:
            pass  # déjà parti : l'oublier est tout ce qui reste à faire
        finally:
            self._forget(tab)

    def drain_notices(self) -> list[str]:
        notices, self._notices = self._notices, []
        return notices

    # --- les onglets d'un processus arrêté ----------------------------------------------------

    async def _recover_previous(self) -> None:
        """Une fois que le volume se laisse lire : les cibles notées par un processus arrêté qui existent encore.

        Seul un identifiant que ce serveur a lui-même noté est approché : aucune autre cible du navigateur
        n'est listée ni rattachée. Une cible qui ne répond plus est retirée du fichier.
        """
        if self._previous_read or self._state is None:
            return
        candidates = self._state.previous()
        if candidates is None:
            return  # volume fermé : rien n'est lu, on réessaie au prochain listage
        self._previous_read = True
        gone = []
        for target_id in candidates:
            if self._tab_by_target(target_id) is not None or self._previous_by_target(target_id) is not None:
                continue
            try:
                session_id = await self._connection.attach(target_id)
            except (CdpError, ToolError):
                gone.append(target_id)
                continue
            self._register_previous(target_id, session_id)
        self._persist(dropped=gone)

    async def _previous_info(self, previous: PreviousTab) -> PreviousTabInfo | None:
        """Ce que ``list_tabs`` dit d'un onglet laissé par une session précédente, ou ``None`` quand il n'existe plus."""
        try:
            tree = await self._connection.send(
                "Page.getFrameTree", session_id=previous.session_id, timeout=_PREVIOUS_READ_TIMEOUT_S
            )
        except CdpError:
            self._forget_previous(previous)
            return None
        except ToolError:
            return PreviousTabInfo(tab_id=previous.tab_id, origin=None)
        frame_tree = tree.get("frameTree")
        frame = frame_tree.get("frame") if isinstance(frame_tree, dict) else None
        url = frame.get("url") if isinstance(frame, dict) and isinstance(frame.get("url"), str) else ""
        origin = origin_label(FrameInfo(url=url, origin=_origin_or_none(url), loader_id="", frame_id=""))
        return PreviousTabInfo(tab_id=previous.tab_id, origin=origin)

    async def _close_previous(self, previous: PreviousTab) -> None:
        try:
            await self._connection.send("Target.closeTarget", {"targetId": previous.target_id})
        except CdpError:
            pass  # déjà parti : l'oublier est tout ce qui reste à faire
        finally:
            self._forget_previous(previous)

    def _register_previous(self, target_id: str, session_id: str) -> PreviousTab:
        tab_id = secrets.token_hex(8)
        while tab_id in self._tabs or tab_id in self._previous:
            tab_id = secrets.token_hex(8)
        previous = PreviousTab(tab_id=tab_id, target_id=target_id, session_id=session_id)
        self._previous[tab_id] = previous
        return previous

    def _forget_previous(self, previous: PreviousTab) -> None:
        if self._previous.get(previous.tab_id) is previous:
            del self._previous[previous.tab_id]
            self._persist(dropped=[previous.target_id])

    def _previous_by_target(self, target_id: object) -> PreviousTab | None:
        for previous in self._previous.values():
            if previous.target_id == target_id:
                return previous
        return None

    def _previous_by_session(self, session_id: object) -> PreviousTab | None:
        for previous in self._previous.values():
            if previous.session_id == session_id:
                return previous
        return None

    def _persist(self, dropped: Iterable[str] = ()) -> None:
        """Noter dans le volume les cibles tenues par ce processus : les siennes et celles qu'il peut fermer."""
        if self._state is None:
            return
        held = [tab.target_id for tab in self._tabs.values()] + [p.target_id for p in self._previous.values()]
        self._state.save(held, dropped=dropped)

    async def navigate(
        self, tab: Tab, url: str, *, timeout_s: float = DEFAULT_NAVIGATION_TIMEOUT_S
    ) -> NavigationResult:
        """Charger ``url`` et attendre l'événement de chargement ou que le cadre principal cesse de charger.

        N'attend jamais un réseau calme : une page qui interroge sans fin n'y arrive jamais. À l'échéance,
        le résultat est ``loaded=False`` et un avis est mis en file pour ``drain_notices`` ; ce n'est pas une erreur.
        """
        self._require_owned(tab)
        check_navigable(url)
        limit = _navigation_timeout(timeout_s)
        session_id = tab.session_id
        frame_id = tab.main_frame_id

        def finished(method: str, params: dict[str, Any], event_session: str | None) -> bool:
            if event_session != session_id:
                return False
            if method == "Page.loadEventFired":
                return True
            return method == "Page.frameStoppedLoading" and params.get("frameId") == frame_id

        waiter = self._connection.wait_event(finished, timeout=limit)
        try:
            try:
                result = await self._tab_call(tab, "Page.navigate", {"url": url}, timeout=limit)
            except ToolError as exc:
                # Une navigation qui n'a pas abouti à l'échéance est lente, pas un navigateur perdu, tant que la connexion est vivante.
                if exc.code == "browser_unreachable" and not self._connection.closed:
                    return self._not_loaded(tab, limit)
                raise
            error_text = result.get("errorText")
            if error_text:
                raise ToolError(
                    "navigation_failed",
                    i18n.say("err_navigation_failed", label=_net_error_label(error_text)),
                    extra_server={"tab_id": tab.tab_id},
                )
            if not result.get("loaderId"):
                # Navigation dans le même document : il n'y a pas de chargement à attendre.
                return NavigationResult(loaded=True)
            try:
                await waiter
            except TimeoutError:
                return self._not_loaded(tab, limit)
            return NavigationResult(loaded=True)
        finally:
            waiter.cancel()

    async def main_frame_info(self, tab: Tab, *, stop_on_dialog: bool = False) -> FrameInfo:
        """Adresse et origine du cadre principal telles que le navigateur les rapporte maintenant.

        Lues à chaque appel : une redirection ou une navigation lancée par la page déplace l'origine sans
        que le serveur le demande. Avec ``stop_on_dialog``, une boîte de dialogue ouverte lève
        ``DialogBlocking`` au lieu d'une longue attente.
        """
        self._require_owned(tab)
        if stop_on_dialog:
            tree = await self.read(tab, "Page.getFrameTree")
        else:
            tree = await self._tab_call(tab, "Page.getFrameTree")
        frame_tree = tree.get("frameTree")
        frame = frame_tree.get("frame") if isinstance(frame_tree, dict) else None
        if not isinstance(frame, dict):
            frame = {}
        url = frame.get("url") if isinstance(frame.get("url"), str) else ""
        fragment = frame.get("urlFragment")
        if isinstance(fragment, str):
            url += fragment
        try:
            origin: Origin | None = origin_of_url(url)
        except OriginError:
            origin = None
        loader_id = frame.get("loaderId")
        frame_id = frame.get("id")
        return FrameInfo(
            url=url,
            origin=origin,
            loader_id=loader_id if isinstance(loader_id, str) else "",
            frame_id=frame_id if isinstance(frame_id, str) else "",
            mime_type=frame["mimeType"] if isinstance(frame.get("mimeType"), str) else "",
        )

    async def read(
        self, tab: Tab, method: str, params: dict[str, Any] | None = None, *, timeout: float = DEFAULT_TIMEOUT_S
    ) -> dict[str, Any]:
        """Un appel sur un onglet possédé qui abandonne dès qu'une boîte de dialogue bloque la page."""
        return await self._until_dialog(tab, lambda: self._tab_call(tab, method, params, timeout=timeout), timeout)

    def watch_file_chooser(self, tab: Tab, *, timeout: float) -> EventWaiter:
        """Écouter l'ouverture d'un sélecteur de fichiers dans l'onglet ; à créer avant le geste qui l'ouvre."""
        session_id = tab.session_id
        return self._connection.wait_event(
            lambda method, params, session: session == session_id and method == "Page.fileChooserOpened", timeout=timeout
        )

    async def intercept_file_chooser(self, tab: Tab, enabled: bool) -> None:
        """Détourner le sélecteur de fichiers vers le serveur (``enabled``) ou le rendre à la page."""
        await self._tab_call(tab, "Page.setInterceptFileChooserDialog", {"enabled": enabled})

    async def suspend_requests(self, tab: Tab) -> None:
        """Retenir chaque requête de l'onglet avant qu'elle parte : ``Fetch.enable`` sur la session de cet onglet et sur celle de
        chacun de ses cadres d'un autre site.

        Un cadre d'un autre site vit dans un autre processus et a sa propre session : sans elle, ce qu'il envoie part sans passer
        par la décision. Le navigateur rattache chaque cadre en le laissant arrêté (``waitForDebuggerOnStart``) jusqu'à ce que la
        suspension y soit posée, pour qu'aucune requête de son démarrage ne parte avant.

        Le navigateur ne retient pas l'envoi d'un formulaire (une requête de document) d'un onglet que la page d'une fenêtre
        ouverte a passé à l'arrière-plan ; l'émulation du focus, posée sur la même session, le lui fait retenir comme un onglet
        de premier plan sans rien changer pour l'opérateur (le focus du poste reste où il est)."""
        tab.unheld_frame = False
        tab.unseen_ways.clear()
        await self._tab_call(tab, "Fetch.enable", {"patterns": [{"urlPattern": "*", "requestStage": "Request"}]})
        await self._set_frame_attach(tab, _FRAME_ATTACH)
        if tab.dialog is None:
            # Une page arrêtée sur une boîte de dialogue ne répond pas à cet appel, et ne peut pas envoyer de formulaire : la
            # réponse à la boîte est le seul geste possible.
            await self._tab_call(tab, "Emulation.setFocusEmulationEnabled", {"enabled": True})

    async def resume_requests(self, tab: Tab) -> None:
        """Lever la suspension de l'onglet et de ses cadres, puis l'émulation du focus qui l'accompagnait."""
        timeout = bounds.unless_open("protocol_timeout_s", REQUEST_CALL_TIMEOUT_S)
        frames = sorted(tab.frame_sessions)
        tab.frame_sessions.clear()
        try:
            await self._tab_call(tab, "Fetch.disable", timeout=timeout)
        finally:
            for session in frames:
                with contextlib.suppress(CdpError, ToolError):
                    await self._connection.send("Fetch.disable", session_id=session, timeout=timeout)
            with contextlib.suppress(CdpError, ToolError):
                await self._set_frame_attach(tab, {**_FRAME_ATTACH, "autoAttach": False, "waitForDebuggerOnStart": False})
            if tab.dialog is None:
                with contextlib.suppress(CdpError, ToolError):
                    await self._tab_call(tab, "Emulation.setFocusEmulationEnabled", {"enabled": False}, timeout=timeout)

    async def _set_frame_attach(self, tab: Tab, params: dict[str, Any]) -> None:
        """Demander ou lever le rattachement des cadres. Une page arrêtée sur une boîte de dialogue ne répond qu'une fois la boîte
        fermée : l'attendre bloquerait la réponse à la boîte. L'ordre part alors sans être attendu, et le navigateur le traite avant
        que la page reprenne et envoie."""
        timeout = bounds.unless_open("protocol_timeout_s", REQUEST_CALL_TIMEOUT_S)
        if tab.dialog is None:
            await self._tab_call(tab, "Target.setAutoAttach", params, timeout=timeout)
            return
        self._send_unanswered("Target.setAutoAttach", params, tab.session_id, timeout)
        await asyncio.sleep(0)

    def _send_unanswered(self, method: str, params: dict[str, Any], session: str, timeout: float) -> None:
        self._run_apart(self._connection.send(method, params, session_id=session, timeout=timeout))

    def _run_apart(self, work: Awaitable[Any]) -> None:
        started = asyncio.ensure_future(work)
        self._unanswered.add(started)
        started.add_done_callback(self._answered)

    def _answered(self, sent: asyncio.Future[Any]) -> None:
        self._unanswered.discard(sent)
        if not sent.cancelled():
            sent.exception()  # une boîte restée ouverte jusqu'au bout du délai : rien à rattraper

    async def continue_request(self, tab: Tab, request_id: str, *, read_answer: bool = False) -> None:
        """Laisser partir une requête retenue ; ``read_answer`` la retient de nouveau à l'arrivée de sa réponse."""
        session, real = self._paused_session(tab, request_id)
        params: dict[str, Any] = {"requestId": real}
        if read_answer:
            params["interceptResponse"] = True
        await self._paused_call(tab, session, "Fetch.continueRequest", params)

    async def controlled_by_worker(self, tab: Tab) -> bool:
        """Vrai quand un service worker tient la page : ce qu'il envoie n'est ni vu ni retenu. Vrai aussi quand la page ne répond pas."""
        try:
            result = await self.run_script(tab, "worker_controlled")
        except (DialogBlocking, CdpError, ToolError):
            return True
        return result.get("result", {}).get("value") is not False

    async def fail_request(self, tab: Tab, request_id: str) -> None:
        """Faire échouer une requête retenue du côté du navigateur : ``Aborted``, qu'une navigation ne remplace pas par une page d'erreur."""
        session, real = self._paused_session(tab, request_id)
        await self._paused_call(tab, session, "Fetch.failRequest", {"requestId": real, "errorReason": "Aborted"})

    def _paused_session(self, tab: Tab, request_id: str) -> tuple[str, str]:
        """La session qui retient la requête et son identifiant dans cette session : celle d'un cadre s'annonce ``<session>|<identifiant>``."""
        session, bar, real = request_id.partition("|")
        if bar and session in tab.frame_sessions:
            return session, real
        return tab.session_id, request_id

    async def _paused_call(self, tab: Tab, session: str, method: str, params: dict[str, Any]) -> None:
        timeout = bounds.unless_open("protocol_timeout_s", REQUEST_CALL_TIMEOUT_S)
        if session == tab.session_id:
            await self._tab_call(tab, method, params, timeout=timeout)
        else:
            # Un cadre qui a disparu : la requête n'existe plus, ce que l'appelant dit « interrompue » ; l'onglet reste possédé.
            await self._connection.send(method, params, session_id=session, timeout=timeout)

    def watch_paused_requests(self, tab: Tab, callback: Callable[[dict[str, Any]], Any]) -> Callable[[], None]:
        """Appeler ``callback(params)`` pour chaque requête que la suspension retient dans cet onglet ; rend ce qui retire l'écoute."""
        session_id = tab.session_id

        def handler(method: str, params: dict[str, Any], session: str | None) -> Any:
            if method != "Fetch.requestPaused":
                return None
            if session == session_id:
                return callback(params)
            if session is not None and session in tab.frame_sessions:
                # Les identifiants de deux sessions peuvent se ressembler : celui d'un cadre porte sa session.
                return callback({**params, "requestId": f"{session}|{params.get('requestId')}"})
            return None

        self._connection.add_event_handler(handler)

        def remove() -> None:
            try:
                self._connection.remove_event_handler(handler)
            except ValueError:
                pass

        return remove

    async def set_input_files(self, tab: Tab, backend_node_id: int, path: str) -> None:
        """Poser un seul fichier sur un champ de fichier ; le navigateur le lit quand le formulaire part."""
        await self.read(tab, "DOM.setFileInputFiles", {"files": [path], "backendNodeId": backend_node_id})

    async def run_script(
        self,
        tab: Tab,
        name: str,
        *,
        object_id: str | None = None,
        arguments: list[dict[str, Any]] | None = None,
        timeout: float = DEFAULT_TIMEOUT_S,
    ) -> dict[str, Any]:
        """Un script interne sur un onglet possédé, abandonné dès qu'une boîte de dialogue bloque la page.

        Un script évalué tourne dans le monde isolé du serveur, un script de fonction là où vit son objet, qui en vient aussi.
        """

        async def call() -> dict[str, Any]:
            return await self._in_world(
                tab,
                lambda world: self._connection.call_internal(
                    name,
                    session_id=tab.session_id,
                    object_id=object_id,
                    arguments=arguments,
                    context_id=world if object_id is None else None,
                    timeout=timeout,
                ),
                needs_world=object_id is None,
            )

        return await self._until_dialog(tab, call, timeout)

    async def resolve_object(self, tab: Tab, backend_node_id: int, *, timeout: float = DEFAULT_TIMEOUT_S) -> dict[str, Any]:
        """L'objet de page d'un nœud, dans le monde isolé du serveur : les scripts du serveur n'y touchent que ses propres prototypes."""

        async def call() -> dict[str, Any]:
            return await self._in_world(
                tab,
                lambda world: self._tab_call(
                    tab, "DOM.resolveNode", {"backendNodeId": backend_node_id, "executionContextId": world}, timeout=timeout
                ),
                needs_world=True,
            )

        return await self._until_dialog(tab, call, timeout)

    async def _in_world(
        self, tab: Tab, run: Callable[[int | None], Awaitable[dict[str, Any]]], *, needs_world: bool
    ) -> dict[str, Any]:
        """Appeler ``run`` avec le monde isolé de l'onglet ; un monde que le navigateur a détruit (navigation) est recréé une fois."""
        world: int | None = None
        for attempt in (0, 1):
            if needs_world:
                world = await self._isolated_world(tab, fresh=attempt == 1)
            try:
                return await run(world)
            except CdpError as exc:
                if exc.code == SESSION_NOT_FOUND:
                    self._forget(tab)
                    raise ToolError("tab_not_owned", i18n.say("err_tab_not_owned")) from None
                if needs_world and attempt == 0 and exc.code == _SERVER_ERROR and "context" in exc.message.lower():
                    tab.world_id = None
                    continue
                raise
        raise AssertionError("unreachable")  # pragma: no cover

    async def _isolated_world(self, tab: Tab, *, fresh: bool = False) -> int:
        if tab.world_id is not None and not fresh:
            return tab.world_id
        frame_id = (await self.main_frame_info(tab)).frame_id or tab.main_frame_id
        created = await self._tab_call(tab, "Page.createIsolatedWorld", {"frameId": frame_id, "worldName": _WORLD_NAME})
        world = created.get("executionContextId")
        if not isinstance(world, int):
            raise CdpError(0, "no isolated world for the page")
        tab.world_id = world
        return world

    async def _until_dialog(
        self, tab: Tab, start: Callable[[], Awaitable[dict[str, Any]]], timeout: float
    ) -> dict[str, Any]:
        self._require_owned(tab)
        if tab.dialog is not None:
            raise DialogBlocking()
        session_id = tab.session_id
        dialog = self._connection.wait_event(
            lambda method_, params_, session: session == session_id and method_ == "Page.javascriptDialogOpening",
            timeout=timeout,
        )
        call = asyncio.ensure_future(start())
        dialog_task = asyncio.ensure_future(_awaited(dialog))
        try:
            done, _ = await asyncio.wait({call, dialog_task}, return_when=asyncio.FIRST_COMPLETED)
            if call in done:
                return call.result()
            if not dialog_task.cancelled() and dialog_task.exception() is None:
                raise DialogBlocking()
            return await call
        finally:
            dialog.cancel()
            await _end(call, dialog_task)

    async def wait_loaded(self, tab: Tab, *, timeout_s: float = DEFAULT_NAVIGATION_TIMEOUT_S) -> bool:
        """Vrai une fois que le cadre principal ne charge plus, faux à l'échéance."""
        self._require_owned(tab)
        limit = _navigation_timeout(timeout_s)
        session_id = tab.session_id
        frame_id = tab.main_frame_id

        def stopped(method: str, params: dict[str, Any], event_session: str | None) -> bool:
            return (
                event_session == session_id
                and method == "Page.frameStoppedLoading"
                and params.get("frameId") == frame_id
            )

        waiter = self._connection.wait_event(stopped, timeout=limit)
        try:
            if not tab.loading:
                return True
            await waiter
            return True
        except TimeoutError:
            return False
        finally:
            waiter.cancel()

    def ensure_no_dialog(self, tab: Tab) -> None:
        """Refuser aussitôt quand une boîte de dialogue bloque la page, au lieu d'attendre un appel."""
        self._require_owned(tab)
        if tab.dialog is not None:
            raise dialog_refusal()

    async def handle_dialog(self, tab: Tab, accept: bool) -> None:
        """Accepter ou fermer la boîte de dialogue ouverte. C'est l'appelant qui décide de le faire ou non."""
        self._require_owned(tab)
        if not isinstance(accept, bool):
            raise TypeError("accept is a boolean")
        await self._tab_call(tab, "Page.handleJavaScriptDialog", {"accept": accept})
        tab.dialog = None
        tab.dialog_url = None

    # --- internes -----------------------------------------------------------------------------

    def _register(self, target_id: str, session_id: str, *, adopted: bool) -> Tab:
        tab_id = secrets.token_hex(8)
        while tab_id in self._tabs or tab_id in self._previous:
            tab_id = secrets.token_hex(8)
        tab = Tab(tab_id=tab_id, adopted=adopted, target_id=target_id, session_id=session_id)
        self._tabs[tab_id] = tab
        self._persist()
        return tab

    def _forget(self, tab: Tab) -> None:
        tab.closed = True
        tab.dialog = None
        tab.dialog_url = None
        self._connection.end_session(tab.session_id)
        if tab.tab_id in self._confining:
            # Personne ne relit la garde d'un onglet parti : ses travailleurs, que l'opérateur peut partager, se libèrent ici.
            self._run_apart(self.release_workers(tab))
        if self._tabs.get(tab.tab_id) is tab:
            del self._tabs[tab.tab_id]
            self._persist(dropped=[tab.target_id])

    def _require_owned(self, tab: Tab) -> None:
        if not isinstance(tab, Tab) or tab.closed or self._tabs.get(tab.tab_id) is not tab:
            raise ToolError("tab_not_owned", i18n.say("err_tab_not_owned"))

    def _tab_by_target(self, target_id: object) -> Tab | None:
        for tab in self._tabs.values():
            if tab.target_id == target_id:
                return tab
        return None

    def _tab_by_session(self, session_id: object) -> Tab | None:
        for tab in self._tabs.values():
            if tab.session_id == session_id:
                return tab
        return None

    def _tab_by_frame_session(self, session_id: object) -> Tab | None:
        for tab in self._tabs.values():
            if session_id in tab.frame_sessions:
                return tab
        return None

    def _guard_frame(self, tab: Tab, params: dict[str, Any]) -> Any:
        """Un cadre d'un autre site vient d'être rattaché pendant une suspension : la session est notée tout de suite, la suspension y est posée avant de le laisser démarrer."""
        child = params.get("sessionId")
        info = params.get("targetInfo")
        if not isinstance(child, str) or not child or not isinstance(info, dict):
            return None
        framed = info.get("type") == "iframe"
        if framed:
            tab.frame_sessions.add(child)
            self._note_page_frame(info.get("targetId"))
        return self._start_frame(tab, child, framed, bool(params.get("waitingForDebugger")))

    async def _start_frame(self, tab: Tab, child: str, framed: bool, waiting: bool) -> None:
        try:
            if framed:
                timeout = bounds.unless_open("protocol_timeout_s", REQUEST_CALL_TIMEOUT_S)
                await self._connection.send(
                    "Fetch.enable", {"patterns": [{"urlPattern": "*", "requestStage": "Request"}]}, session_id=child, timeout=timeout
                )
                # Non attendu : un cadre encore arrêté n'y répond qu'une fois relâché, et l'ordre est pris avant son premier script.
                self._send_unanswered("Network.enable", _NO_BODIES, child, timeout)
                await self._connection.send("Target.setAutoAttach", _FRAME_ATTACH, session_id=child, timeout=timeout)
                if tab.dialog is None:
                    await self._connection.send("Emulation.setFocusEmulationEnabled", {"enabled": True}, session_id=child, timeout=timeout)
        except (CdpError, ToolError):
            # Un cadre où la suspension n'a pas pu être posée n'est pas gardé : le journal du processus le dit.
            tab.frame_sessions.discard(child)
            tab.unheld_frame = True
            _log.warning("a frame of another site could not be held")
        finally:
            if waiting:
                with contextlib.suppress(CdpError, ToolError):
                    await self._connection.send("Runtime.runIfWaitingForDebugger", session_id=child)

    async def _prepare(self, tab: Tab) -> None:
        await self._tab_call(tab, "Page.enable")
        await self._tab_call(tab, "Inspector.enable")
        # Dès la naissance de l'onglet : le navigateur ne dit pas les WebSocket ouverts avant. Non attendu, une page arrêtée sur une
        # boîte de dialogue n'y répondrait pas.
        self._send_unanswered("Network.enable", _NO_BODIES, tab.session_id, REQUEST_CALL_TIMEOUT_S)
        await asyncio.sleep(0)
        info = await self.main_frame_info(tab)
        tab.main_frame_id = info.frame_id

    async def _tab_call(
        self, tab: Tab, method: str, params: dict[str, Any] | None = None, *, timeout: float = DEFAULT_TIMEOUT_S
    ) -> dict[str, Any]:
        try:
            return await self._connection.send(method, params, session_id=tab.session_id, timeout=timeout)
        except CdpError as exc:
            if exc.code == SESSION_NOT_FOUND:
                self._forget(tab)
                raise ToolError("tab_not_owned", i18n.say("err_tab_not_owned")) from None
            raise

    async def _close_target_quietly(self, target_id: str) -> None:
        try:
            await self._connection.send("Target.closeTarget", {"targetId": target_id})
        except (CdpError, ToolError):
            pass

    def _not_loaded(self, tab: Tab, limit: float) -> NavigationResult:
        self._notices.append(
            i18n.say("notice_page_not_loaded", tab=tab.tab_id, seconds=f"{limit:g}")
        )
        return NavigationResult(loaded=False)

    def _on_event(self, method: str, params: dict[str, Any], session_id: str | None) -> Any:
        if session_id is None:
            if method == "Target.targetCreated":
                return self._on_target_created(params)
            if method in ("Target.targetDestroyed", "Target.targetCrashed"):
                self._shared_workers.pop(str(params.get("targetId")), None)
                self._on_target_gone(params.get("targetId"))
            elif method == "Target.attachedToTarget":
                if (params.get("targetInfo") or {}).get("type") == "shared_worker" and params.get("waitingForDebugger"):
                    return self._take_worker(params)
            elif method == "Target.detachedFromTarget":
                self._confined.pop(str(params.get("sessionId")), None)
                tab = self._tab_by_session(params.get("sessionId"))
                if tab is not None:
                    self._forget(tab)
                previous = self._previous_by_session(params.get("sessionId"))
                if previous is not None:
                    self._forget_previous(previous)
            return None
        if session_id in self._confined:
            if method != "Network.webSocketCreated":
                return None
            # Le blocage d'adresses ne vaut pas pour un WebSocket : le travailleur qui en ouvre un ailleurs est fermé.
            target, allowed = self._confined[session_id]
            return None if self._note_socket({}, method, params) in allowed else self._close_target_quietly(target)
        tab = self._tab_by_session(session_id) or self._tab_by_frame_session(session_id)
        if tab is None:
            return None
        if method == "Target.attachedToTarget":
            return self._guard_frame(tab, params)
        if method == "Target.detachedFromTarget":
            tab.frame_sessions.discard(str(params.get("sessionId")))
            return None
        if method in ("Network.webSocketCreated", "Network.webSocketClosed"):
            self._note_socket(tab.sockets if session_id == tab.session_id else {}, method, params)
            return None
        if method == "Network.webSocketFrameSent":
            tab.unseen_ways.add("websocket")
            return None
        if method == "Page.frameAttached":
            self._note_page_frame(params.get("frameId"))
            return None
        if session_id != tab.session_id:
            return None
        if method == "Inspector.targetCrashed":
            self._forget(tab)
        elif method == "Page.frameNavigated":
            if not (params.get("frame") or {}).get("parentId"):
                tab.sockets.clear()
        elif method == "Page.javascriptDialogOpening":
            kind = params.get("type")
            message = params.get("message")
            url = params.get("url")
            tab.dialog = {
                "type": kind if isinstance(kind, str) else "",
                "message": message if isinstance(message, str) else "",
            }
            tab.dialog_url = url if isinstance(url, str) else None
        elif method == "Page.javascriptDialogClosed":
            tab.dialog = None
            tab.dialog_url = None
        elif method in ("Page.frameStartedLoading", "Page.frameStoppedLoading"):
            if params.get("frameId") == tab.main_frame_id:
                tab.loading = method == "Page.frameStartedLoading"
        return None

    def _on_target_created(self, params: dict[str, Any]) -> Any:
        # Seule une page ouverte par la page d'un onglet possédé est regardée plus avant ;
        # toute autre cible est écartée ici sans rien en garder.
        info = params.get("targetInfo")
        if isinstance(info, dict) and info.get("type") == "shared_worker":
            self._shared_workers[str(info.get("targetId"))] = str(info.get("url", ""))
            return None
        if isinstance(info, dict) and info.get("type") == "iframe" and self.owns_frame(str(info.get("parentFrameId", ""))):
            self._note_page_frame(info.get("targetId"))
        if not isinstance(info, dict) or info.get("type") != "page":
            return None
        opener = self._tab_by_target(info.get("openerId"))
        target_id = info.get("targetId")
        if opener is None or not isinstance(target_id, str) or not target_id:
            return None
        if target_id in self._adopting or self._tab_by_target(target_id) is not None:
            return None
        # Une page qui garde la main sur la fenêtre qu'elle ouvre peut y envoyer avant que la suspension y soit posée ; les autres
        # fenêtres se jugent à leur première navigation.
        if info.get("canAccessOpener") is not False:
            opener.unseen_ways.add("new_window")
        self._adopting.add(target_id)
        self._note_page_frame(target_id)
        self._adoptions_in_flight += 1
        return self._adopt(target_id, opener.tab_id)

    def _on_target_gone(self, target_id: object) -> None:
        tab = self._tab_by_target(target_id)
        previous = self._previous_by_target(target_id)
        if tab is not None:
            self._forget(tab)
        elif previous is not None:
            self._forget_previous(previous)
        elif isinstance(target_id, str):
            self._adopting.discard(target_id)

    def owns_frame(self, frame_id: str) -> bool:
        """Vrai pour un cadre d'un onglet que le serveur possède, et pour une fenêtre que sa page a ouverte, adoptée ou pas encore.

        Entre deux gestes, un cadre niché dans celui d'un autre site ne s'annonce pas : il est inconnu, comme ceux des onglets de
        l'opérateur, et la réponse est non.
        """
        return frame_id in self._page_frames or (
            bool(frame_id) and any(frame_id in (tab.main_frame_id, tab.target_id) for tab in self._tabs.values())
        )

    def _note_page_frame(self, frame_id: object) -> None:
        if isinstance(frame_id, str) and frame_id:
            self._page_frames[frame_id] = None
            if len(self._page_frames) > PAGE_FRAMES_KEPT:
                del self._page_frames[next(iter(self._page_frames))]

    def _note_socket(self, sockets: dict[str, Origin | None], method: str, params: dict[str, Any]) -> Origin | None:
        key = str(params.get("requestId"))
        if method == "Network.webSocketClosed":
            sockets.pop(key, None)
            return None
        address = str(params.get("url", ""))
        sockets[key] = _origin_or_none(f"http{address[2:]}" if address[:2].lower() == "ws" else address)
        return sockets[key]

    async def confine_workers(self, tab: Tab, page: Origin, allowed: frozenset[Origin]) -> None:
        """Tant que le document de l'onglet porte un identifiant, les travailleurs partagés de son site n'atteignent que ``allowed``.

        Leurs requêtes ne passent par aucune suspension, mais leur propre session sait les empêcher de joindre une adresse. Ceux qui
        vivent sont pris maintenant ; ceux à naître sont pris arrêtés, avant leur première ligne."""
        self._confining[tab.tab_id] = (page, allowed)
        await self._connection.send("Target.setAutoAttach", _WORKER_ATTACH)
        held = {target: session for session, (target, _origins) in self._confined.items()}
        for target, address in list(self._shared_workers.items()):
            limits = self._limits_of(address)
            if limits is None or (target in held and self._confined[held[target]][1] == limits):
                continue
            await self._confine(held.get(target) or await self._connection.attach(target), target, limits)

    async def release_workers(self, tab: Tab) -> None:
        """Le document qui portait l'identifiant n'est plus : ses travailleurs partagés retrouvent leurs accès, sauf ce qu'un
        autre document leur interdit encore."""
        if self._confining.pop(tab.tab_id, None) is None:
            return
        freed = []
        for session, (target, allowed) in list(self._confined.items()):
            limits = self._limits_of(self._shared_workers.get(target, ""))
            if limits is None or not self._confining:
                del self._confined[session]
                freed.append(session)
            elif limits != allowed:
                await self._confine(session, target, limits)
        if not self._confining:
            with contextlib.suppress(CdpError, ToolError):
                await self._connection.send("Target.setAutoAttach", {**_WORKER_ATTACH, "autoAttach": False, "waitForDebuggerOnStart": False})
        for session in freed:
            with contextlib.suppress(CdpError, ToolError):
                await self._connection.send("Target.detachFromTarget", {"sessionId": session})

    def _limits_of(self, address: str) -> frozenset[Origin] | None:
        """Les origines qu'un travailleur de cette adresse peut joindre, tous les documents qui le tiennent compris ; ``None`` : aucun ne le tient."""
        origin = self._worker_origin(address)
        limits = [allowed for page, allowed in self._confining.values() if origin in (page, None)]
        return frozenset.intersection(*limits) if limits else None

    async def _confine(self, session: str, target: str, allowed: frozenset[Origin]) -> None:
        rules = [{"urlPattern": f"{origin.canonical}/*", "block": False} for origin in sorted(allowed, key=lambda origin: origin.canonical)]
        self._confined[session] = (target, allowed)
        # Envoyés avant que le travailleur reparte et sans attendre : arrêté, il ne répond qu'une fois relâché.
        self._run_apart(self._limit_or_close(session, target, "Network.enable", _NO_BODIES))
        self._run_apart(self._limit_or_close(session, target, "Network.setBlockedURLs", {"urlPatterns": [*rules, {"urlPattern": "*://*:*/*", "block": True}]}))
        await asyncio.sleep(0)

    async def _limit_or_close(self, session: str, target: str, method: str, params: dict[str, Any]) -> None:
        """Un travailleur que le navigateur ne limite pas (une version qui ignore cet appel) est fermé : il ne garde pas ses accès."""
        try:
            await self._connection.send(method, params, session_id=session, timeout=REQUEST_CALL_TIMEOUT_S)
        except (CdpError, ToolError):
            if session in self._confined:
                await self._close_target_quietly(target)

    async def _take_worker(self, params: dict[str, Any]) -> None:
        """Un travailleur partagé pris à sa naissance : confiné quand son site porte un identifiant, puis relâché."""
        session, info = str(params.get("sessionId")), params.get("targetInfo") or {}
        limits = self._limits_of(str(info.get("url", "")))
        if limits is not None:
            await self._confine(session, str(info.get("targetId")), limits)
        with contextlib.suppress(CdpError, ToolError):
            await self._connection.send("Runtime.runIfWaitingForDebugger", session_id=session, timeout=REQUEST_CALL_TIMEOUT_S)

    @staticmethod
    def _worker_origin(address: str) -> Origin | None:
        return _origin_or_none(address.removeprefix("blob:"))

    def shares_a_worker(self, origin: Origin | None) -> bool:
        """Vrai quand un travailleur partagé de cette origine vit dans le navigateur : la page peut lui confier un envoi."""
        if origin is None:
            return False
        for address in self._shared_workers.values():
            try:
                if origin_of_url(address.removeprefix("blob:")) == origin:
                    return True
            except OriginError:
                if address.startswith("data:"):
                    return True  # une adresse sans origine peut être celle de n'importe quelle page
        return False

    async def wait_adoptions(self, timeout_s: float) -> None:
        """Attendre que les fenêtres ouvertes par une page soient adoptées et nommées, au plus ``timeout_s``."""
        deadline = time.monotonic() + timeout_s
        while self._adoptions_in_flight and time.monotonic() < deadline:
            await asyncio.sleep(0.05)

    async def _adopt(self, target_id: str, opener_tab_id: str) -> None:
        try:
            await self._adopt_window(target_id, opener_tab_id)
        finally:
            self._adoptions_in_flight -= 1

    async def _window_origin(self, tab: Tab) -> str | None:
        """L'origine que la fenêtre adoptée charge, quand elle l'a prise dans la seconde qui suit ; sinon ``None``."""
        deadline = time.monotonic() + WINDOW_ORIGIN_WAIT_S
        while True:
            try:
                label = origin_label(await self.main_frame_info(tab))
            except (CdpError, ToolError):
                return None
            if label is not None and label != BLANK:
                return label
            if time.monotonic() >= deadline:
                return None
            await asyncio.sleep(0.05)

    async def _adopt_window(self, target_id: str, opener_tab_id: str) -> None:
        try:
            session_id = await self._connection.attach(target_id)
        except (CdpError, ToolError) as exc:
            self._adopting.discard(target_id)
            _log.debug("a window opened by an owned tab could not be attached (%s)", type(exc).__name__)
            return
        if target_id not in self._adopting:
            return  # détruit pendant le rattachement
        self._adopting.discard(target_id)
        tab = self._register(target_id, session_id, adopted=True)
        root = self._handed.get(opener_tab_id)
        if root is not None:
            self._hand(tab.tab_id, root)
        try:
            await self._prepare(tab)
        except (CdpError, ToolError) as exc:
            self._forget(tab)
            _log.debug("a window opened by an owned tab could not be prepared (%s)", type(exc).__name__)
            return
        origin = await self._window_origin(tab)
        opener = self._tabs.get(opener_tab_id)
        if opener is not None and await self._came_from_a_form(tab):
            opener.unseen_ways.add("new_window")
        where = i18n.say("where_on_origin", origin=origin) if origin is not None else i18n.say("where_origin_unknown")
        self._notices.append(
            i18n.say("notice_window_adopted", opener=opener_tab_id, tab=tab.tab_id, where=where)
        )

    async def _came_from_a_form(self, tab: Tab) -> bool:
        """Vrai quand la fenêtre s'est ouverte sur l'envoi d'un formulaire, ce que son historique dit ; vrai aussi quand il ne se lit pas."""
        try:
            history = await self._tab_call(tab, "Page.getNavigationHistory", timeout=REQUEST_CALL_TIMEOUT_S)
        except (CdpError, ToolError):
            return True
        return any(entry.get("transitionType") == "form_submit" for entry in history.get("entries", []))


async def _awaited(waiter: Any) -> Any:
    return await waiter


def _origin_or_none(url: str | None) -> Origin | None:
    try:
        return origin_of_url(url or "")
    except OriginError:
        return None


def origin_label(frame: FrameInfo) -> str | None:
    if frame.origin is not None:
        return frame.origin.canonical
    if frame.url == "" or is_blank(frame.url):
        return BLANK
    return None


def _net_error_label(error_text: object) -> str:
    if isinstance(error_text, str) and _NET_ERROR_RE.fullmatch(error_text):
        return error_text
    return i18n.say("word_unknown_error")

