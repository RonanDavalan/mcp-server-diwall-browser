"""Agir dans un onglet possédé : cliquer, remplir, choisir une option, presser une touche, défiler, répondre à une boîte de dialogue.

Pourquoi ce module existe :
    Une action est l'endroit où une erreur ou une injection devient réelle : de l'argent dépensé,
    des données supprimées, un secret saisi sur le mauvais site. Toute action passe par un seul
    pipeline qui vérifie que l'élément est toujours celui que le modèle a vu, interroge la porte,
    écrit le journal et garde une preuve avant une action armée, et ne la laisse partir qu'avec
    le consentement d'un humain donné dans une fenêtre que le modèle ne peut pas atteindre.
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import hashlib
import itertools
import math
import re
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from . import bounds
from . import credentials, i18n
from .browser import DialogBlocking, FrameInfo, Tab, TabRegistry, dialog_refusal, origin_label
from .cdp import DEFAULT_TIMEOUT_S, CdpError
from .confirm import (
    AcknowledgementAnswer,
    Channel,
    ConfirmationDecision,
    ConfirmRequest,
    RequestLog,
    acknowledgement_window,
    find_amounts,
    permission_denied,
    primary_category,
    refusal,
    request_acknowledgement,
    waiting_turn,
    request_confirmation,
)
from .evidence import (
    DOWNLOAD_FINISH_WAIT_S,
    IN_PROGRESS,
    DownloadManager,
    EvidenceWriter,
    page_downloads,
    server_downloads,
)
from .gate import (
    SIGNAL_PAYMENT_LINK,
    GESTURE_TOOLS,
    NOT_ARMED,
    SIGNAL_CREDENTIAL_WRITE_REFUSED,
    GateDecision,
    Pacer,
    account_switch,
    classify,
    destinations_of,
    effect_of,
    EFFECT_NONE_SEEN,
    EFFECT_NOT_SENT,
    EFFECT_UNKNOWN,
    another_way_for,
    answer_of,
    field_decision,
    places_of,
    summarize_writes,
    write_signals,
)
from .journal import Journal, JournalEntry, call_fields
from .mount import Volume, VolumeFileError, safe_name
from . import permissions
from .operator_profile import Profile
from .origin import Origin, OriginError, origin_of_url
from .origin_policy import OriginPolicy, origin_not_allowed
from .output import ToolError, bounded_text, current_operation_id, new_operation_id
from . import page_saver
from .permissions import Choice, PermissionGuard
from .focus import NO_FOCUS_TAGS
from .gestures import Activations, one_gesture
from .perception import (
    EDITABLE_VALUES,
    FRAME_TAGS,
    LIGHT_SNAPSHOT_PARAMS,
    NAME_LIMIT,
    Box,
    Dom,
    ElementRef,
    Perception,
    Snapshot,
    SnapshotFormatError,
    name_hash,
)
from .sensitive_field import ATTRIBUTE_ARGUMENTS, is_sensitive
from .upload import NAME_LIMIT as FILE_NAME_LIMIT
from .upload import DepositFile, inspect_deposit_file, recheck
from .write_guard import WriteWatch
from . import write_guard

FILL_INPUT_TYPES = frozenset({"", "text", "search", "email", "tel", "url", "number", "password"})
# Touche -> (code, code de touche virtuelle Windows). Seules les touches qui déplacent ou valident :
# aucun raccourci, aucun caractère tapé par ce chemin.
KEYS: dict[str, tuple[str, int]] = {
    "Enter": ("Enter", 13),
    "Space": ("Space", 32),
    "Tab": ("Tab", 9),
    "Escape": ("Escape", 27),
    "ArrowUp": ("ArrowUp", 38),
    "ArrowDown": ("ArrowDown", 40),
    "ArrowLeft": ("ArrowLeft", 37),
    "ArrowRight": ("ArrowRight", 39),
    "PageUp": ("PageUp", 33),
    "PageDown": ("PageDown", 34),
    "Home": ("Home", 36),
    "End": ("End", 35),
}
# Les touches qui agissent sur un élément repéré (ou au focus) : elles ne partent qu'après l'identité du contrôle et la porte.
MARKED_KEYS = frozenset({"Enter", "Space"})
# Un point hors de la vue : relâcher là un bouton pressé ailleurs que sur la cible ne clique aucun élément.
OFF_VIEW = -10
MAX_SCROLL = 5000
# Les options qu'un refus de choix rend, et la longueur de chacune.
LISTED_OPTIONS = 30
OPTION_CHARS = 80
HIDDEN = "hidden"
# La levée de la garde de saisie dit ce qu'elle a refusé : rien, une entrée avant que la cible ait rien reçu, ou une
# entrée après une touche que la cible a reçue.
# Le temps laissé à la page pour répondre à un script d'après le geste avant de regarder si une écriture retenue l'en empêche.
PAGE_ANSWER_S = 1.0
# Une molette sans réponse au bout de ce délai : la vue se déplace sans elle plutôt que de rendre le navigateur injoignable.
WHEEL_ANSWER_S = 5.0
GUARD_NOTHING, GUARD_EARLY, GUARD_LATE, GUARD_DELIVERED, GUARD_UNSEEN = 0, 1, 2, 3, 4
SCROLL_TO_ATTEMPTS = 20
# Ce que la garde des envois ajoute à la décision d'un geste quand elle a disposé de ses écritures.
_WRITE_KEYS = frozenset({"signals", "writes", "write_detail"})
# La saisie par touches : combien de caractères un appel tape au plus, et combien sous une même garde de saisie (qui s'éteint seule
# au bout de trois secondes).
# Les rôles d'une liste personnalisée : le contrôle que ``select_option`` ne règle pas, et le chemin qu'il nomme.
CUSTOM_LIST_ROLES = frozenset({"combobox", "listbox", "menu", "button", "textbox", "searchbox", "generic"})
KEYS_LIMIT = 2000
KEYS_PER_GUARD = 100
SETTLE_START_S = 0.5
SETTLE_LOAD_S = 10.0
# Un chargement que le geste a lancé peut devenir un téléchargement ; il commence au plus tard ce laps de
# temps après la fin du chargement, et le navigateur a le même temps pour le prendre en charge avant que
# le réglage soit refermé. Un téléchargement qui commence plus tard est refusé.
SETTLE_DOWNLOAD_START_S = 0.5
FORM_TEXT_LIMIT = 4000
# Le sélecteur de fichiers s'ouvre dans le clic même : une page qui n'en a pas ouvert un dans ce délai n'en ouvre pas.
FILE_CHOOSER_WAIT_S = 2.0
# Les rôles qui font d'un élément un contrôle, pour le libellé intérieur d'un contrôle (``_interactive_alias``).
INTERACTIVE_ROLES = frozenset({"button", "link", "tab", "menuitem", "option", "checkbox", "radio", "switch"})
# Les rôles d'un contrôle que le geste peut presser pour ouvrir le sélecteur de fichiers d'une page.
UPLOAD_CONTROL_ROLES = frozenset({"button", "link", "menuitem", "option"})
# Les rôles d'un champ de texte, dont l'invite peut faire le nom.
TEXT_FIELD_ROLES = frozenset({"textbox", "searchbox", "combobox", "spinbutton"})
# Les gestes après lesquels l'onglet peut se trouver chez un autre site : le serveur dit alors où il est arrivé.
ARRIVAL_TOOLS = frozenset({"click", "press_key"})


# Les états de ``gate["confirmation"]`` après lesquels le geste a lieu : une fenêtre l'a autorisé, ou un réglage l'a laissé passer.
PASSED = frozenset({"granted", "granted_session", "granted_always", "rule", "session"})
WINDOW_GRANTS = frozenset({"granted", "granted_session", "granted_always"})


@dataclass(frozen=True)
class ActionOutcome:
    """Ce qu'une action rapporte ; ``gate`` alimente la ligne de journal finale que l'outil écrit, ``permission`` dit ce que
    les permissions de l'opérateur ont décidé (catégorie, décision, confirmation, mode, règle) et rejoint ``gate`` au résultat."""

    server: dict[str, Any]
    typed_marker: str | None
    gate: dict[str, Any]
    permission: dict[str, Any] = field(default_factory=dict)
    # Ce que la page a écrit et que le résultat montre (les noms de téléchargement) : jamais dans ``server``.
    page_content: dict[str, Any] | None = None


@dataclass
class ActionContext:
    """Tout ce dont une action a besoin, donné par l'appelant ; rien n'est global."""

    profile: Callable[[], Profile]
    registry: TabRegistry
    perception: Perception
    origin_policy: OriginPolicy
    pacer: Pacer
    channel: Channel
    journal: Journal
    volume: Volume
    evidence: EvidenceWriter
    downloads: DownloadManager
    settle_start_s: float = SETTLE_START_S
    settle_load_s: float = SETTLE_LOAD_S
    settle_download_start_s: float = SETTLE_DOWNLOAD_START_S
    # La dernière demande de fenêtre de ce processus, que ``status`` rend ; l'attente réglée, que le message d'échéance dit.
    requests: RequestLog = field(default_factory=RequestLog)
    wait_s: int = 0
    # Ce que les permissions retiennent d'un appel à l'autre : accords de séance, gestes sans fenêtre de l'heure, accusé refusé.
    guard: PermissionGuard = field(default_factory=PermissionGuard)
    # La garde des envois : le silence qui dit qu'un geste est fini, et la durée au-delà de laquelle la suspension se lève.
    write_silence_s: float = field(default_factory=lambda: write_guard.SILENCE_S)
    write_max_s: float = field(default_factory=lambda: write_guard.MAX_S)
    # Les documents d'onglets qui portent un identifiant ; ce que le serveur garde d'un appel à l'autre le fournit.
    guards: write_guard.DocumentGuards | None = None
    # Les fichiers du dépôt déposés dans un champ d'un document, par onglet : le navigateur les lit quand la page envoie, et chaque
    # écriture que le document fait partir les vérifie de nouveau avant de partir.
    deposited: dict[str, list[tuple[str, DepositFile]]] = field(default_factory=dict)
    # Les onglets où un geste est en cours : un seul geste à la fois dans un onglet, sans quoi la levée de la retenue de l'un
    # laisserait partir ce que l'autre n'a pas encore décidé.
    gesturing: set[str] = field(default_factory=set)
    # Les cadres cachés par une saisie qu'une boîte de dialogue a empêché de montrer, par onglet : ils sont montrés dès que le geste suivant finit.
    pending_shows: dict[str, list[str]] = field(default_factory=dict)
    # Les éléments déjà activés depuis la dernière observation, que le serveur fournit : le rejeu est le fait d'une suite d'appels
    # d'un client, le refus se tient donc à la frontière du serveur. Sans cette mémoire, le moteur des gestes agit à chaque demande.
    memory: Activations | None = None

    def __post_init__(self) -> None:
        if self.guards is None:
            self.guards = write_guard.DocumentGuards(self.registry)
        if self.perception.bound is None:
            guards = self.guards

            async def carries_an_identifier(tab: Tab) -> bool:
                return await guards.of(tab) is not None

            self.perception.bound = carries_an_identifier


@dataclass(frozen=True)
class Verified:
    """Ce que le navigateur dit maintenant d'un élément repéré, après le contrôle d'identité."""

    frame: FrameInfo
    role: str
    name: str
    object_id: str
    # Le repère tel qu'il est maintenant, quand son identité ne tient pas à son nom : un champ dont l'invite a tourné.
    ref: ElementRef | None = None


@dataclass
class _Run:
    """L'état d'une action quand elle traverse le pipeline."""

    tool: str
    operation_id: str
    intent: str
    notices: list[str] = field(default_factory=list)
    gate: dict[str, Any] = field(default_factory=lambda: {"red_list": False, "confirmation": "none"})
    # La décision des permissions, posée quand elle est prise : catégorie, décision, confirmation, mode, règle.
    permission: dict[str, Any] = field(default_factory=dict)
    dialog_opened: bool = False
    # L'origine contrôlée contre les sites autorisés, pour la ligne de journal de l'appel.
    origin: str | None = None
    # Le fichier d'un envoi, tel que la fenêtre l'a montré : nom sûr, taille, douze caractères d'empreinte, destination.
    upload: dict[str, Any] | None = None
    mark: int | None = None
    # L'élément au focus qu'un geste sans repère a identifié : son rôle, et s'il avait un repère dans l'observation.
    focused: dict[str, Any] | None = None
    # La demande de fenêtre de cet appel, dans la trace que ``status`` rend, et ce que le journal dira de sa fin.
    request_entry: dict[str, Any] | None = None
    asked: bool = False
    # Un mode, une règle ou un accord de séance a laissé passer le geste sans fenêtre : le journal dit lui aussi s'il est parti.
    unprompted: bool = False
    dispatched: bool = False
    # Le geste a reçu une décision sur ce qu'il envoie (envoi déclaré, liste rouge, fichier, question de la page, réglage) :
    # ses écritures repartent alors sans seconde fenêtre, sauf vers un site que la liste n'admet pas.
    covered: bool = False
    # Les catégories de la décision qui a couvert le geste : un envoi déclaré ne couvre pas un paiement.
    covered_categories: set[str] = field(default_factory=set)
    # Le geste vise un lien dont le libellé dit « payer » : un lien ne fait qu'un ``GET``, mais s'il fait partir une écriture, le mot
    # du lien redevient le signal d'un paiement.
    payment_link: bool = False
    # Les destinations hors liste que la fenêtre d'avant le geste a déjà nommées : une seconde fenêtre ne les redemande pas.
    announced_unlisted: set[str] = field(default_factory=set)
    # Ce que les écritures du geste ont laissé : les signaux et leur nombre ; ``gate_report`` les joint à la décision.
    signals: tuple[str, ...] = ()
    writes: int | None = None
    write_detail: tuple[str, ...] = ()
    # Les origines où le geste envoie (« la liste ne l'admet pas » pour chacune) : la destination déclarée du formulaire et
    # celles des écritures vues ; ``destinations`` en fait ce que le résultat, le journal et ``status`` disent.
    places: dict[str, bool] = field(default_factory=dict)
    # L'onglet du clic refusé était-il encore caché pendant le geste, la garde des envois posée ? Lu avant qu'elle soit levée :
    # elle tient la page pour visible, et un clic y passe ; ce que l'onglet est après le geste ne dit pas pourquoi le clic a manqué.
    hidden_during_gesture: bool | None = None
    # La molette est restée sans réponse : les défilements suivants du même geste s'en passent.
    wheel_unanswered: bool = False
    # Chaque écriture vue et ce que le serveur en a fait, quand la garde des envois a fini de disposer d'elles.
    fates: tuple[tuple[Any, str], ...] = ()
    # L'instant où le geste a fini d'agir : l'attente d'un chargement qu'il a lancé court depuis là, non depuis la fin de la garde.
    gesture_ended: float | None = None
    # Quand le geste active un élément : où le noter, dans quel onglet et pour quel nœud.
    activation: tuple[Activations, str, int] | None = None

    def destinations(self) -> dict[str, Any] | None:
        return destinations_of(self.places)

    def write_report(self) -> dict[str, Any]:
        """Ce que les écritures du geste ajoutent au rapport de la porte : signaux, nombre, détail et destinations."""
        report: dict[str, Any] = {}
        if self.signals:
            report["signals"] = list(self.signals)
            report["writes"] = self.writes if self.writes is not None else 0
            if self.write_detail:
                report["write_detail"] = list(self.write_detail)
        destinations = self.destinations()
        if destinations is not None:
            report["destinations"] = destinations
        return report

    def gate_report(self) -> dict[str, Any]:
        """Ce que le résultat et le journal disent de la porte : l'état de la confirmation, la décision, les écritures vues."""
        return {**self.gate, **self.permission, **self.write_report()}

    def release_harmless(self) -> None:
        """Un geste mené au bout qui n'a rien fait partir et que rien n'a classé comme un envoi, un paiement, une suppression
        ou un changement de secret se refait librement : seul le rejeu d'un geste qui peut avoir un effet ailleurs est retenu.
        Un geste interrompu, lui, reste noté : ce qu'il a fait partir n'est pas connu."""
        if self.activation is None or self.fates or self.red_listed() or self.covered_categories - {"edit"}:
            return
        memory, tab_id, node = self.activation
        memory.unreached(tab_id, node, self.operation_id)

    def red_listed(self) -> bool:
        return self.gate.get("red_list") is True

    def gesture_sent(self, requests: RequestLog) -> None:
        """Un évènement du geste a atteint la page : le résultat et le journal le disent (``executed``) ; après une fenêtre ou un
        réglage qui l'a laissé passer, ``status`` aussi."""
        self.dispatched = True
        if self.activation is not None:
            memory, tab_id, node = self.activation
            memory.executed(tab_id, node, self.operation_id)
        if self.tool in GESTURE_TOOLS:
            call_fields()["executed"] = True
        if (self.asked or self.unprompted) and self.request_entry is not None:
            requests.executed(self.request_entry)

    def unreached(self, requests: RequestLog) -> None:
        """Les évènements du geste ont été annulés avant d'atteindre la page : rien n'a été exécuté, et il n'y a rien à dire de ce qui part."""
        self.dispatched = False
        if self.activation is not None:
            memory, tab_id, node = self.activation
            memory.unreached(tab_id, node, self.operation_id)
        if self.tool in GESTURE_TOOLS:
            fields = call_fields()
            fields["executed"] = False
            fields.pop("effect", None)
            fields.pop("answer", None)
        if self.request_entry is not None:
            requests.not_executed(self.request_entry)


_NAME = re.compile(r"[a-z][a-z0-9-]{0,31}")


def _touched(node: dict[str, Any] | None) -> dict[str, str | None]:
    """Le type du nœud qu'un clic a rencontré, pour le journal : nom de balise ou type de pseudo-élément, jamais de texte."""
    pseudo = (node or {}).get("pseudoType")
    tag = (node or {}).get("localName")
    return {
        "tag": None if pseudo else tag if isinstance(tag, str) and _NAME.fullmatch(tag) else "other",
        "pseudo": None if not pseudo else pseudo if isinstance(pseudo, str) and _NAME.fullmatch(pseudo) else "other",
    }


_OWN_CONTROL_TAGS = frozenset({"a", "button", "input", "select", "textarea", "summary", "option", "label"})


def _interactive(node: Any) -> bool:
    """Un nœud du document qui prend un clic pour lui : un lien, un bouton, un rôle de contrôle, ou un nœud que la page écoute."""
    role = node.attributes.get("role")
    return bool(
        node.clickable
        or node.tag == "button"
        or (node.tag == "a" and "href" in node.attributes)
        or role in INTERACTIVE_ROLES
    )


@contextlib.contextmanager
def _telling_what_reached(run: _Run) -> Iterator[None]:
    """La ligne du journal qui précède une décision peut manquer après que la page a reçu le geste : le refus dit alors ce
    qui l'a atteinte, au lieu de laisser croire que rien n'est parti."""
    try:
        yield
    except ToolError as exc:
        if run.dispatched:
            reason = i18n.say("err_journal_unwritable") if exc.code == "journal_unavailable" else exc.message
            exc.message = i18n.say("err_unrecorded_after_gesture", reason=reason, outcome=i18n.say("outcome_reached"))
        raise


def _target_of_the_call() -> dict[str, str]:
    """La touche et la cible déjà posées pour cet appel, pour les lignes que le geste écrit lui-même (demande, abandon)."""
    fields = call_fields()
    return {name: fields[name] for name in ("key", "target_role", "target_digest") if name in fields}


def _decided(category: str, decision: str, confirmation: str, choice: Choice) -> dict[str, Any]:
    """Ce que le résultat d'un geste soumis à décision dit des permissions : catégorie, décision, confirmation, mode, règle."""
    return {"category": category, "decision": decision, "confirmation": confirmation, "mode": choice.mode, "rule": choice.rule}


def _target_fields(role: str, name: str) -> dict[str, str]:
    """Ce que le journal dit de la cible d'un clic ou d'une touche : son rôle et le condensat de son nom, jamais le nom."""
    return {"target_role": role or "other", "target_digest": hashlib.sha256(name.encode("utf-8")).hexdigest()[:12]}


def _leaves_the_page(ref: ElementRef) -> bool:
    """Un lien dont l'adresse charge une autre page : ni vide, ni fragment, ni ``javascript:`` (que la page peut brancher sur un sélecteur)."""
    if ref.tag not in ("a", "area"):
        return False
    address = "".join(ref.href.split()).lower()
    return bool(address) and not address.startswith("#") and not address.startswith("javascript:")


def _upload_fields(found: DepositFile, target: str | None) -> dict[str, Any]:
    """Ce qu'un envoi de fichier dit de son fichier au résultat et au journal : jamais le chemin ni le contenu."""
    fields: dict[str, Any] = {
        "file_name": safe_name(found.name, FILE_NAME_LIMIT),
        "file_size": found.size,
        "file_digest": found.digest[:12],
    }
    if target is not None:
        fields["target_origin"] = target
    return fields


class _Identity:
    """Ce que la garde d'identité a retenu : lu pendant le geste (``changed``), puis figé à sa levée (``state``)."""

    def __init__(self, actions: Actions, tab: Tab, guard: str) -> None:
        self._actions = actions
        self._tab = tab
        self._guard = guard
        self.state = GUARD_NOTHING

    async def changed(self) -> bool:
        """Le contrôle a-t-il déjà changé de sens ? Une garde qu'on ne joint plus : non, la levée le dira."""
        try:
            result = await self._actions._script(self._tab, "identity_guard_state", object_id=self._guard)
        except (CdpError, ToolError):
            return False
        value = _script_value(result)
        return isinstance(value, int) and not isinstance(value, bool) and value != GUARD_NOTHING

    async def received(self) -> bool:
        """Le contrôle a-t-il reçu la pression, avec le nom, le rôle et la balise observés ? Vrai même si la page l'a remplacé depuis."""
        try:
            result = await self._actions._script(self._tab, "identity_guard_received", object_id=self._guard)
        except (CdpError, ToolError):
            return False
        return _script_value(result) is True


def _keeps_every_word(old: str, new: str) -> bool:
    """Tous les mots de ``old`` sont-ils encore dans ``new``, dans le même ordre ?"""
    rest = iter(new.split())
    return all(word in rest for word in old.split())


def _verdict_of_a_click(ref: ElementRef) -> GateDecision:
    """Ce que la porte dirait d'un clic d'après les seuls textes du contrôle : sans déclaration du modèle ni champ de carte de la
    page, qui vaudraient pour les deux noms comparés et cacheraient ce que le nouveau apporte."""
    return classify(ref, action_kind="click", intent_category=None, snapshot=None)


def _sensitive_field(tag: str, role: str, name: str, attributes: dict[str, str]) -> bool:
    """Le champ est-il sensible, d'après ses attributs et son nom tels qu'ils sont maintenant ?"""
    arguments = {keyword: attributes.get(attribute) for attribute, keyword in ATTRIBUTE_ARGUMENTS.items()}
    return is_sensitive(tag=tag, role=role, labels=(name,), **arguments).sensitive


def _named_by_its_prompt(ref: ElementRef) -> bool:
    """Un champ de texte que son invite nommait à l'observation : l'invite peut tourner, le champ reste le même."""
    return ref.name_from_placeholder and ref.role in TEXT_FIELD_ROLES


def _attributes_of(node: dict[str, Any]) -> dict[str, str]:
    flat = node.get("attributes") or []
    return {str(flat[i]): str(flat[i + 1]) for i in range(0, len(flat) - 1, 2)}


def _target_changed(message: str) -> ToolError:
    return ToolError("element_stale", message, extra_server={"cause": "target_changed"})


@dataclass(frozen=True)
class _FormWay:
    """Un envoi possible d'un formulaire, tel que le navigateur le résout."""

    destination: Origin | None
    writes: bool
    new_window: bool

    @property
    def label(self) -> str:
        return self.destination.canonical if self.destination is not None else "adresse illisible"


# La lecture d'un formulaire dans la page ; au-delà, elle ne répond pas et la réponse la plus prudente vaut.
FORM_READ_S = 5.0
UNREADABLE_WAY = _FormWay(destination=None, writes=True, new_window=False)


def _form_way(way: object) -> _FormWay:
    if not isinstance(way, dict):
        return UNREADABLE_WAY
    try:
        destination: Origin | None = origin_of_url(str(way.get("action") or ""))
    except OriginError:
        destination = None
    return _FormWay(destination, way.get("method") == "post", way.get("target") not in ("", "_self", "_parent", "_top"))


def document_policy(origins: Iterable[Origin]) -> str:
    """La politique d'un document qui porte un identifiant : les formulaires vont aux origines du fichier, un WebSocket aussi ; les
    autres requêtes restent permises, la garde du document juge celles qui écrivent."""
    named = sorted(origin.canonical for origin in origins)
    sockets = [f"ws{address.removeprefix('http')}" for address in named]
    return f"form-action {' '.join(named) or chr(39) + 'none' + chr(39)}; connect-src http: https: data: blob: {' '.join(sockets)}".rstrip()


def one_gesture_per_tab(method: Callable[..., Awaitable[ActionOutcome]]) -> Callable[..., Awaitable[ActionOutcome]]:
    """Refuser sur-le-champ un geste dans un onglet où un autre geste est en cours, sans rien exécuter."""

    @functools.wraps(method)
    async def wrapper(self: Actions, tab_id: str, *args: Any, **kwargs: Any) -> ActionOutcome:
        with one_gesture(self._context.gesturing, tab_id):
            return await method(self, tab_id, *args, **kwargs)

    return wrapper


class Actions:
    def __init__(self, context: ActionContext) -> None:
        self._context = context
        # La garde des envois du geste en cours.
        self._watch: WriteWatch | None = None

    # --- cliquer ------------------------------------------------------------------------------

    @one_gesture_per_tab
    async def click(
        self, tab_id: str, snapshot_id: str, mark: int, *, intent: str = "", intent_category: str | None = None
    ) -> ActionOutcome:
        context = self._context
        run = self._start("click", intent)
        await context.pacer.before_action("click")
        tab, snapshot, ref = self._target(tab_id, snapshot_id, mark)
        run.mark = mark
        profile = context.profile()
        verified = await self.verify_element(tab, snapshot, ref)
        current = verified.ref or ref
        self._refuse_replay(run, tab, ref)
        call_fields().update(_target_fields(verified.role, verified.name))
        run.origin = await self._require_allowed(verified.frame)
        decision = classify(current, action_kind="click", intent_category=intent_category, snapshot=snapshot)
        run.payment_link = SIGNAL_PAYMENT_LINK in decision.signals
        if account_switch(current.gate_texts):
            run.notices.append(i18n.say("notice_account_switch"))
        await self._guard(run, tab, profile, "click", current, verified, decision)
        if run.gate["confirmation"] in WINDOW_GRANTS:
            verified = await self.verify_element(tab, snapshot, ref)
        await self._with_gate(run, context.downloads.prepare(run.operation_id))
        try:
            try:
                await self._guarded(
                    run,
                    tab,
                    profile,
                    verified.frame.origin,
                    gesture="click",
                    role=verified.role,
                    name=verified.name,
                    intent_category=intent_category,
                    perform=lambda: self._with_gate(run, self._click_at(run, tab, ref)),
                )
            except ToolError as refusal:
                if refusal.code == "element_obscured":
                    raise await self._with_cause(run, tab, refusal, snapshot) from None
                raise
            return await self._finish(run, tab, mark=mark)
        finally:
            await context.downloads.forbid_after_gesture()

    async def _with_cause(self, run: _Run, tab: Tab, refusal: ToolError, snapshot: Snapshot) -> ToolError:
        """Le même refus, avec la cause que le navigateur dit : onglet derrière, élément qui recouvre, page qui a bougé.

        Un onglet que le navigateur ne peint pas ne retient aucune pression quand rien ne le tient pour visible : la page y paraît
        avoir changé sous le pointeur alors qu'elle n'a pas bougé. La visibilité du document pendant le geste est ce qui le
        distingue d'un vrai recouvrement ; la garde des envois tient la page pour visible, et un clic y passe.
        """
        extra = dict(refusal.extra_server)
        message = refusal.message
        hidden = run.hidden_during_gesture if run.hidden_during_gesture is not None else await self._in_background(tab)
        if hidden:
            extra["cause"], message = "tab_in_background", i18n.say("err_background")
        elif message == i18n.say("err_press_missed"):
            extra["cause"] = "page_moved"
        elif message == i18n.say("err_no_offset"):
            extra["cause"] = "unreadable"
        else:
            extra["cause"] = "covered"
            if snapshot.counters.get("layers_not_in_tree"):
                message = i18n.say("err_layer_not_in_tree", message=message, route=i18n.say("notice_keyboard_route"))
        return ToolError("element_obscured", message, extra_server=extra)

    async def _in_background(self, tab: Tab) -> bool:
        """Le document de l'onglet est-il caché (onglet derrière un autre, fenêtre réduite) ? Illisible : non."""
        try:
            result = await self._script(tab, "tab_visibility")
        except (CdpError, ToolError):
            return False
        return _script_value(result) == HIDDEN

    async def _click_at(self, run: _Run, tab: Tab, ref: ElementRef) -> None:
        try:
            await self._click_at_node(run, tab, ref)
        except ToolError as refusal:
            if refusal.code == "element_obscured":
                run.hidden_during_gesture = await self._in_background(tab)
            raise

    async def _click_at_node(self, run: _Run, tab: Tab, ref: ElementRef) -> None:
        backend = ref.click_backend_id
        await self._read(tab, "DOM.scrollIntoViewIfNeeded", {"backendNodeId": backend})
        centre_x, centre_y = await self._centre(tab, backend)
        x, y = round(centre_x), round(centre_y)
        # Les quadrilatères et les événements de souris sont dans la vue, mais la recherche de nœud lit un point
        # du document : demandée à un point de la vue d'une page défilée, elle répond pour un autre endroit, ou pour aucun.
        scroll_x, scroll_y = await self._viewport(tab, strict=True)
        backend = await self._pressed_node(tab, ref, round(centre_x + scroll_x), round(centre_y + scroll_y))
        await self._gesture(
            run,
            tab,
            [("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y, "button": "none", "clickCount": 0})],
            hover=True,
        )
        if run.dialog_opened:
            return
        await self._recheck_before_press(tab, backend, x, y)
        identity: _Identity | None = None
        try:
            # D'abord la garde du nom observé, sans un aller-retour de plus : chacun laisse à la page le temps de mettre un autre
            # élément sous le pointeur. Le nom n'est relu que s'il est déjà autre à la pose, et la position avec lui.
            wanted = ref.name
            for early in (True, False):
                target = await self._object_or_stale(tab, backend)
                async with self._identity_guard(tab, target, wanted, ref.icons, early=early, prompt=_named_by_its_prompt(ref)) as guarded:
                    if guarded is not None:
                        identity = guarded
                        await self._press_and_release(run, tab, ref, backend, x, y, identity)
                        break
                wanted = await self._name_after_hover(tab, ref, backend, x, y)
                if wanted == ref.name:
                    raise _target_changed(i18n.say("err_target_changed"))
                await self._recheck_before_press(tab, backend, x, y)
        finally:
            # La garde a annulé le clic avant que la page en reçoive quoi que ce soit : le geste n'a rien exécuté.
            if identity is not None and identity.state == GUARD_EARLY:
                run.unreached(self._context.requests)
        if run.dialog_opened:
            return
        if identity is not None and identity.state == GUARD_DELIVERED:
            run.notices.append(i18n.say("notice_page_changed_after_click"))
        elif identity is not None and identity.state != GUARD_NOTHING:
            raise _target_changed(i18n.say("err_target_changed"))

    async def _name_after_hover(self, tab: Tab, ref: ElementRef, pressed: int, x: int, y: int) -> str:
        """Le nom que la pression doit trouver, relu une fois le pointeur posé : le survol ajoute des mots à certains contrôles.

        Le nouveau nom ne remplace l'observé que si le rôle est le même, si tous les mots observés y sont dans le même ordre, si
        la porte n'y lit rien de plus, et si ce qui a apparu sous le pointeur n'est pas un autre contrôle. Un champ nommé par son
        invite garde son identité quelle que soit l'invite. Sinon, refus : un bouton qui devient un autre ne reçoit rien.
        """
        node = await self._ax_node(tab, ref.backend_node_id)
        if node is None:
            return ref.name
        role = str((node.get("role") or {}).get("value") or "")
        name = bounded_text((node.get("name") or {}).get("value"), bounds.of("max_name_chars", NAME_LIMIT))
        if role == ref.role:
            if name_hash(name) == ref.name_hash:
                return ref.name
            if _named_by_its_prompt(ref):
                return name
            grown = replace(ref, name=name)
            if (
                _keeps_every_word(ref.name, name)
                and _verdict_of_a_click(grown) == _verdict_of_a_click(ref)
                and not await self._crosses_control(tab, ref, pressed, x, y)
            ):
                return name
        raise _target_changed(i18n.say("err_target_changed"))

    async def _crosses_control(self, tab: Tab, ref: ElementRef, pressed: int, x: int, y: int) -> bool:
        """Entre le nœud sous le pointeur et la cible, y a-t-il un autre contrôle ? Illisible : oui."""
        scroll_x, scroll_y = await self._viewport(tab, strict=True)
        point = {"x": round(x + scroll_x), "y": round(y + scroll_y), "includeUserAgentShadowDOM": False}
        hit = (await self._read(tab, "DOM.getNodeForLocation", point)).get("backendNodeId")
        if hit in (pressed, ref.backend_node_id):
            return False
        if not isinstance(hit, int):
            return True
        try:
            result = await self._script(
                tab, "crosses_control", object_id=await self._object(tab, pressed), arguments=[{"objectId": await self._object(tab, hit)}]
            )
        except CdpError:
            return True
        return _script_value(result) is not False

    async def _ax_node(self, tab: Tab, backend: int) -> dict[str, Any] | None:
        """Ce que l'arbre d'accessibilité dit d'un nœud maintenant, ou ``None``."""
        try:
            tree = await self._read(tab, "Accessibility.getPartialAXTree", {"backendNodeId": backend, "fetchRelatives": False})
        except CdpError:
            return None
        return next((item for item in tree.get("nodes", ()) if item.get("backendDOMNodeId") == backend and not item.get("ignored")), None)

    async def _press_and_release(self, run: _Run, tab: Tab, ref: ElementRef, backend: int, x: int, y: int, identity: _Identity) -> None:
        """La pression puis le relâchement d'un clic, sous la garde d'identité du contrôle visé."""
        await self._gesture(
            run,
            tab,
            [("Input.dispatchMouseEvent", {"type": "mousePressed", "x": x, "y": y, "button": "left", "clickCount": 1})],
            started=True,
        )
        if run.dialog_opened:
            return
        # Entre la dernière vérification et la pression la page garde la main : elle peut échanger l'élément sous le
        # pointeur, ou changer le nom de celui qui est pressé. Ce que le navigateur a retenu à la pression dit le premier
        # (``:active``), la garde d'identité dit le second ; relâché ailleurs, le bouton ne clique rien.
        changed = await identity.changed()
        reached = False
        try:
            # Une page qui remplace l'entrée dès la pression la détache : ``:active`` ne dit plus rien, la garde, elle, a vu la pression
            # arriver au contrôle observé.
            reached = not changed and (await self._press_reached(tab, backend) or await identity.received())
        finally:
            at_x, at_y = (x, y) if reached else (OFF_VIEW, OFF_VIEW)
            await self._gesture(
                run,
                tab,
                [("Input.dispatchMouseEvent", {"type": "mouseReleased", "x": at_x, "y": at_y, "button": "left", "clickCount": 1})],
                started=True,
            )
        if changed:
            raise _target_changed(i18n.say("err_target_changed"))
        if not reached:
            raise ToolError("element_obscured", i18n.say("err_press_missed"))

    async def _pressed_node(self, tab: Tab, ref: ElementRef, x: int, y: int) -> int:
        """Le nœud que la pression doit atteindre : la cible, ou, pour un libellé intérieur, le contrôle qui l'entoure.

        Un contrôle dont le libellé ne prend pas le pointeur (``pointer-events: none``) rend le contrôle lui-même à la
        recherche de nœud, et c'est lui qui exécute le geste de la page. Seul ce cas est accepté, jamais un autre nœud.
        """
        try:
            await self._require_target_at(tab, ref.click_backend_id, x, y)
        except ToolError:
            alias = await self._interactive_alias(tab, ref, x, y)
            if alias is None:
                raise
            return alias
        return ref.click_backend_id

    async def _interactive_alias(self, tab: Tab, ref: ElementRef, x: int, y: int) -> int | None:
        """Le contrôle qui entoure un libellé repéré et que le navigateur rend à sa place, ou ``None``.

        Il faut que la marque soit sur un élément qui n'est pas lui-même un contrôle (``span``, ``div``, ``i``, ``strong``,
        quel que soit son rôle), que le nœud rendu soit un vrai nœud (pas un pseudo-élément) et l'ancêtre
        interactif le plus proche du libellé, et qu'il porte le même nom accessible : c'est alors le contrôle que
        l'opérateur voit. Un bandeau, une fenêtre modale, un pseudo-élément, un frère ou un contrôle de nom différent
        restent refusés.
        """
        if ref.tag in _OWN_CONTROL_TAGS:
            return None
        backend = ref.backend_node_id
        hit = (await self._read(tab, "DOM.getNodeForLocation", {"x": x, "y": y, "includeUserAgentShadowDOM": False})).get("backendNodeId")
        if not isinstance(hit, int) or hit == backend:
            return None
        node = await self._describe(tab, hit)
        if node is None or node.get("pseudoType") or not await self._contains(tab, hit, backend):
            return None
        try:
            dom = Dom(await self._read(tab, "DOMSnapshot.captureSnapshot", LIGHT_SNAPSHOT_PARAMS))
        except ValueError:
            return None
        target = dom.by_backend.get(backend)
        nearest = next((item for item in dom.ancestors(target) if _interactive(item)), None) if target is not None else None
        if nearest is None or nearest.backend_id != hit:
            return None
        named = await self._ax_node(tab, hit)
        if named is None or name_hash(bounded_text((named.get("name") or {}).get("value"), bounds.of("max_name_chars", NAME_LIMIT))) != ref.name_hash:
            return None
        return hit

    async def _press_reached(self, tab: Tab, backend: int) -> bool:
        """La pression a-t-elle atteint la cible ou l'un de ses descendants ? Une cible détachée ou illisible : non."""
        try:
            result = await self._script(tab, "is_pressed", object_id=await self._object(tab, backend))
        except CdpError:
            return False
        return _script_value(result) is True

    async def _recheck_before_press(self, tab: Tab, backend: int, x: int, y: int) -> None:
        """Refuser la pression sauf si la cible, ou l'un de ses descendants, se trouve encore sous le pointeur.

        Le mouvement du pointeur est ce qui fait bouger certaines pages (un menu qui s'ouvre, une bannière qui
        glisse) ou recouvre la cible sans la déplacer, et la pression va là où est le pointeur. La question est
        donc reposée à chaque fois, jamais seulement quand la boîte ou le décalage a changé : une cible recouverte
        là où elle se trouve a la même boîte et le même décalage.
        """
        await self._centre(tab, backend)
        scroll_x, scroll_y = await self._viewport(tab, strict=True)
        await self._require_target_at(tab, backend, round(x + scroll_x), round(y + scroll_y))

    async def _centre(self, tab: Tab, backend: int) -> tuple[float, float]:
        """Le milieu de la boîte d'un élément, dans la vue ; refuser un élément sans boîte."""
        try:
            quads = (await self._read(tab, "DOM.getContentQuads", {"backendNodeId": backend})).get("quads") or []
        except CdpError:
            # Le navigateur ne donne pas de boîte (nœud détaché, emporté par le mouvement du pointeur) : rien à presser.
            raise ToolError("element_obscured", i18n.say("err_obscured")) from None
        if not quads or len(quads[0]) != 8:
            raise ToolError("element_obscured", i18n.say("err_obscured"))
        return sum(quads[0][0::2]) / 4, sum(quads[0][1::2]) / 4

    async def _require_target_at(self, tab: Tab, backend: int, x: int, y: int) -> None:
        """Refuser sauf si la cible, l'un de ses descendants ou un de leurs pseudo-éléments est ce qui se trouve à un point du document."""
        hit = await self._read(tab, "DOM.getNodeForLocation", {"x": x, "y": y, "includeUserAgentShadowDOM": False})
        hit_id = hit.get("backendNodeId")
        if hit_id != backend:
            # Le clic tombe sur ce que l'humain voit à cet endroit, jamais sur ce qui se trouve dessous.
            if not isinstance(hit_id, int):
                raise ToolError("element_obscured", i18n.say("err_obscured"))
            if await self._contains(tab, backend, hit_id):
                return
            node = await self._describe(tab, hit_id)
            if node is not None and await self._is_pseudo_element_within(tab, backend, hit_id):
                return
            # Au point d'un libellé qu'un composant projette, le navigateur rend l'hôte du composant.
            if await self._projects_into(tab, backend, hit_id, x, y):
                return
            raise ToolError("element_obscured", i18n.say("err_obscured"), extra_server={"touched": _touched(node)})

    async def _describe(self, tab: Tab, backend: int, *, depth: int = 0) -> dict[str, Any] | None:
        try:
            return (await self._read(tab, "DOM.describeNode", {"backendNodeId": backend, "depth": depth})).get("node")
        except CdpError:
            return None

    async def _is_pseudo_element_within(self, tab: Tab, container: int, pseudo: int) -> bool:
        """Un pseudo-élément n'est pas un descendant pour ``contains`` : le navigateur envoie pourtant son clic à l'élément d'origine."""
        tree = await self._describe(tab, container, depth=-1)
        pending = [tree] if tree else []
        while pending:
            node = pending.pop()
            for child in [*(node.get("children") or []), *(node.get("pseudoElements") or [])]:
                if child.get("backendNodeId") == pseudo and child.get("pseudoType"):
                    return True
                pending.append(child)
        return False

    # --- remplir et choisir -------------------------------------------------------------------

    @one_gesture_per_tab
    async def fill(
        self,
        tab_id: str,
        snapshot_id: str | None = None,
        mark: int | None = None,
        *,
        text: str | None = None,
        credential_ref: dict[str, Any] | None = None,
        clear: bool = True,
        intent: str = "",
        typing: str = "insert",
        at_focus: bool = False,
    ) -> ActionOutcome:
        if (text is None) == (credential_ref is None):
            raise ValueError("fill takes either text or credential_ref, never both, never none")
        if typing not in ("insert", "keys"):
            raise ValueError("typing is insert or keys")
        if typing == "keys" and credential_ref is not None:
            raise ValueError("typing by keys takes text, never credential_ref")
        if at_focus == (snapshot_id is not None or mark is not None) or (not at_focus and (snapshot_id is None or mark is None)):
            raise ValueError("fill takes a mark with its snapshot_id, or at_focus, never both, never none")
        context = self._context
        run = self._start("fill", intent)
        await context.pacer.before_action("fill")
        if typing == "keys":
            call_fields()["typing"] = "keys"
            typed_max = bounds.of("max_typed_chars", KEYS_LIMIT)
            if typed_max and len(text or "") > typed_max:
                raise ToolError("unsupported_element", i18n.say("err_keys_too_long", most=typed_max))
        profile = context.profile()
        again: Callable[[], Awaitable[Verified]]
        if at_focus:
            tab, snapshot, ref, verified = await self._focus_target(tab_id, run)

            async def again() -> Verified:
                return await self._focus_again(tab, run, ref)

        else:
            assert snapshot_id is not None and mark is not None
            tab, snapshot, ref = self._target(tab_id, snapshot_id, mark)
            run.mark = mark
            verified = await self.verify_element(tab, snapshot, ref)
            run.origin = await self._require_allowed(verified.frame)
            ref = await self._as_at_focus(tab, verified.ref or ref, verified)

            async def again() -> Verified:
                return await self.verify_element(tab, snapshot, ref)

        if ref.editable:
            if credential_ref is not None:
                raise ToolError("unsupported_element", i18n.say("err_editable_no_secret"))
        elif ref.tag not in ("input", "textarea") or (ref.tag == "input" and (ref.input_type or "") not in FILL_INPUT_TYPES):
            raise ToolError("unsupported_element", i18n.say("err_not_fillable"))
        if ref.sensitive and text is not None:
            raise ToolError("sensitive_value_refused", i18n.say("err_sensitive_field"))
        key = name = None
        if credential_ref is not None:
            key, name = _credential_reference(credential_ref)
            # Dans un champ ordinaire la valeur resterait lisible, dans la page et dans l'image publiée.
            if key == "password" and not ref.sensitive:
                raise ToolError("sensitive_value_refused", i18n.say("err_password_only_in_sensitive"))
            # Refusé avant toute confirmation : le consentement ne rend pas bon un mauvais site.
            await self._require_destination(tab, verified.frame, ref, self._resolve(await self._frame(tab), key, name))
        await self._guard(run, tab, profile, "fill", ref, verified, field_decision(ref) if credential_ref is None else NOT_ARMED)
        if run.gate["confirmation"] in WINDOW_GRANTS:
            verified = await again()
        if key is not None:
            # L'origine lue dans le navigateur au moment de la frappe, pas celle de l'instantané ni celle que le modèle nomme.
            frame_now = await self._frame(tab)
            secret = self._resolve(frame_now, key, name)
            # Le document porte l'identifiant : ses écritures ne partent plus que vers les origines du fichier, saisie comprise.
            self._refuse_a_foreign_socket(tab, frozenset(secret.origins))
            await self._bind_document(tab, frame_now, ref, await context.guards.link(tab, frame_now.loader_id, secret.origins))

            async def type_the_secret() -> None:
                async with self._typing(run, tab, ref, verified.object_id, select=clear, expects_input=1):
                    # L'origine se relit après le focus, que la page peut avoir utilisé pour aller ailleurs, et juste avant la frappe.
                    typing_frame = await self._frame(tab)
                    current = self._resolve(typing_frame, key, name)
                    await self._with_gate(run, self._read(tab, "Input.insertText", {"text": current.reveal()}))
                    del current
                    run.gesture_sent(context.requests)

            await self._guarded(
                run, tab, profile, frame_now.origin, gesture="fill", role=ref.role, name=ref.name,
                intent_category=None, perform=type_the_secret, typing=True,
            )
            del secret
            marker = f"<secret:{key}>"
        else:
            assert text is not None
            if typing == "keys":
                await self._type_keys(run, tab, ref, text, verified.object_id, select=clear)
            else:
                async with self._typing(run, tab, ref, verified.object_id, select=clear, expects_input=1 if text else 0):
                    await self._with_gate(run, self._read(tab, "Input.insertText", {"text": text}))
                    run.gesture_sent(context.requests)
            marker = "<typed>"
        return await self._finish(run, tab, mark=mark, typed_marker=marker)

    async def _as_at_focus(self, tab: Tab, ref: ElementRef, verified: Verified) -> ElementRef:
        """Un repère sur une zone éditable sans rôle de champ reçoit un texte, comme le même élément atteint par le focus."""
        if ref.editable or ref.tag in ("input", "textarea"):
            return ref
        node = await self._describe(tab, ref.backend_node_id) or {}
        attributes = _attributes_of(node)
        if attributes.get("contenteditable", "none").lower() not in EDITABLE_VALUES:
            return ref
        return replace(ref, editable=True, sensitive=ref.sensitive or _sensitive_field(ref.tag, verified.role, verified.name, attributes))

    async def _type_keys(self, run: _Run, tab: Tab, ref: ElementRef, text: str, object_id: str, *, select: bool) -> None:
        """Taper un texte caractère par caractère, comme des touches : ce que certains éditeurs attendent pour enregistrer.

        Un saut de ligne ou une tabulation n'est jamais la touche Entrée ou Tab : il part par l'insertion de texte, que la page lit
        comme un nouveau paragraphe ou une nouvelle ligne et qui n'envoie aucun formulaire. Les cadres restent cachés tout le
        temps de la frappe ; la garde de saisie est reposée tous les cent caractères.
        """
        plain = re.sub(r"\r\n?", "\n", text)
        async with self._frames_hidden(tab, object_id):
            for start in range(0, max(len(plain), 1), KEYS_PER_GUARD):
                chunk = plain[start : start + KEYS_PER_GUARD]
                async with self._guard_input(tab, object_id, track=run, expects_input=sum(1 for character in chunk if ord(character) >= 32 and ord(character) != 127)):
                    if start == 0:
                        await self._with_gate(run, self._focus_into(tab, ref, object_id, select=select))
                    for character in chunk:
                        for method, params in _character_events(character):
                            await self._with_gate(run, self._read(tab, method, params))
                        if not run.dispatched:
                            run.gesture_sent(self._context.requests)

    # --- l'élément au focus, quand aucun repère n'existe --------------------------------------

    async def _focus_target(self, tab_id: str, run: _Run) -> tuple[Tab, Snapshot, ElementRef, Verified]:
        """Identifier l'élément qui a le focus dans le document principal, pour un geste qui ne vise aucun repère.

        Une observation fraîche dit s'il a un repère (alors tout ce que la porte sait d'un repère s'applique) ; sinon le navigateur
        le dit : balise, attributs, rôle et nom, et le prédicat de champ sensible les lit. Jamais un cadre, jamais le document lui-même.
        """
        context = self._context
        tab = context.registry.get(tab_id)
        context.registry.ensure_no_dialog(tab)
        frame = await self._frame(tab)
        run.origin = await self._require_allowed(frame)
        object_id, backend, tag, attributes = await self._active_node(tab)
        observation = await context.perception.observe(tab, image=False)
        snapshot = observation.snapshot
        if snapshot is None:
            raise dialog_refusal()
        ref = next((element for element in snapshot.elements if element.backend_node_id == backend), None)
        marked = ref is not None
        if ref is None:
            ref = await self._unmarked_reference(tab, snapshot, backend, tag, attributes)
        elif not ref.editable and attributes.get("contenteditable", "none").lower() in EDITABLE_VALUES and "contenteditable" in attributes:
            # Une zone éditable sans rôle de champ est repérée comme un élément générique : l'attribut dit ce qu'elle est.
            ref = replace(ref, editable=True)
        run.focused = {"role": ref.role, "marked": marked}
        call_fields().update({"at_focus": True, **_target_fields(ref.role, ref.name)})
        return tab, snapshot, ref, Verified(frame=frame, role=ref.role, name=ref.name, object_id=object_id)

    async def _focus_again(self, tab: Tab, run: _Run, ref: ElementRef) -> Verified:
        """Après une fenêtre : le focus est-il toujours sur l'élément que la fenêtre a montré ?"""
        frame = await self._frame(tab)
        object_id, backend, _tag, _attributes = await self._active_node(tab)
        if backend != ref.backend_node_id:
            raise ToolError("element_stale", i18n.say("err_focus_changed"))
        return Verified(frame=frame, role=ref.role, name=ref.name, object_id=object_id)

    async def _active_node(self, tab: Tab) -> tuple[str, int, str, dict[str, str]]:
        active = await self._script(tab, "active_element")
        object_id = (active.get("result") or {}).get("objectId")
        if not isinstance(object_id, str):
            raise ToolError("unsupported_element", i18n.say("err_no_focus"))
        try:
            node = (await self._read(tab, "DOM.describeNode", {"objectId": object_id})).get("node") or {}
        except CdpError:
            raise ToolError("element_stale", i18n.say("err_stale_element")) from None
        tag = str(node.get("nodeName", "")).lower()
        if tag in FRAME_TAGS:
            raise ToolError("unsupported_element", i18n.say("err_focus_in_frame"))
        backend = node.get("backendNodeId")
        if tag in NO_FOCUS_TAGS or not tag:
            raise ToolError("unsupported_element", i18n.say("err_no_focus"))
        if not isinstance(backend, int) or isinstance(backend, bool):
            raise ToolError("element_stale", i18n.say("err_stale_element"))
        return object_id, backend, tag, _attributes_of(node)

    async def _unmarked_reference(
        self, tab: Tab, snapshot: Snapshot, backend: int, tag: str, attributes: dict[str, str]
    ) -> ElementRef:
        """Un élément qui a le focus sans repère : ce que le navigateur en dit, et la porte regarde la page entière.

        Le formulaire n'est pas connu : Entrée peut l'envoyer (forme d'envoi inconnue), et un champ de carte de la page arme la porte.
        """
        role = name = ""
        try:
            tree = await self._read(tab, "Accessibility.getPartialAXTree", {"backendNodeId": backend, "fetchRelatives": False})
        except CdpError:
            tree = {}
        node = next((item for item in tree.get("nodes", ()) if item.get("backendDOMNodeId") == backend and not item.get("ignored")), None)
        if node is not None:
            role = str((node.get("role") or {}).get("value") or "")
            name = bounded_text((node.get("name") or {}).get("value"), bounds.of("max_name_chars", NAME_LIMIT))
        editable = "contenteditable" in attributes and attributes["contenteditable"].lower() in EDITABLE_VALUES
        if not role and (tag in ("input", "textarea") or editable):
            role = "textbox"
        if not role:
            raise ToolError("unsupported_element", i18n.say("err_unidentified"))
        sensitive = _sensitive_field(tag, role, name, attributes)
        return ElementRef(
            mark=0,
            backend_node_id=backend,
            role=role,
            name=name,
            name_hash=name_hash(name),
            tag=tag,
            input_type=attributes.get("type", "").lower() if tag == "input" else None,
            sensitive=sensitive,
            bounds=Box(0, 0, 0, 0),
            in_viewport=True,
            form_backend_id=-1,
            form_has_card_field=snapshot.page_has_card_field,
            is_submit_like=False,
            origin=snapshot.origin,
            public={},
            editable=editable,
        )

    @one_gesture_per_tab
    async def select_option(self, tab_id: str, snapshot_id: str, mark: int, option: str, *, intent: str = "") -> ActionOutcome:
        if not isinstance(option, str):
            raise ValueError("option is a string")
        context = self._context
        run = self._start("select_option", intent)
        await context.pacer.before_action("select_option")
        tab, snapshot, ref = self._target(tab_id, snapshot_id, mark)
        run.mark = mark
        profile = context.profile()
        verified = await self.verify_element(tab, snapshot, ref)
        run.origin = await self._require_allowed(verified.frame)
        if ref.tag != "select":
            custom = ref.role in CUSTOM_LIST_ROLES
            raise ToolError("unsupported_element", i18n.say("err_not_a_native_list") + (i18n.say("err_custom_list_path") if custom else ""))
        await self._guard(run, tab, profile, "select_option", ref, verified, field_decision(ref))
        if run.gate["confirmation"] in WINDOW_GRANTS:
            verified = await self.verify_element(tab, snapshot, ref)

        async def choose() -> Any:
            chosen = await self._with_gate(
                run,
                self._script(tab, "set_select_option", object_id=verified.object_id, arguments=[{"value": option}, {"value": verified.name}, {"value": bounds.of("max_listed_options", LISTED_OPTIONS) or 0}, {"value": bounds.of("max_option_chars", OPTION_CHARS) or 0}]),
            )
            run.gesture_sent(context.requests)
            return chosen

        result = await self._guarded(
            run, tab, profile, verified.frame.origin, gesture="select_option", role=verified.role, name=verified.name, intent_category=None, perform=choose
        )
        if _script_value(result) == "changed":
            run.unreached(context.requests)
            raise _target_changed(i18n.say("err_list_target_changed"))
        value = _script_value(result)
        if value is not True:
            run.unreached(context.requests)
            # Une liste que le serveur masque (mois d'expiration d'une carte) ne montre aucune de ses options.
            options = [] if ref.sensitive else [item for item in value if isinstance(item, str)] if isinstance(value, list) else []
            raise ToolError(
                "option_not_found",
                i18n.say("err_option_not_found")
                + (i18n.say("err_option_not_found_hint") if options else ""),
                page_content={"options": options} if options else None,
            )
        return await self._finish(run, tab, mark=mark)

    # --- téléverser ---------------------------------------------------------------------------

    @one_gesture_per_tab
    async def upload_file(self, tab_id: str, snapshot_id: str, mark: int, file: str, *, intent: str = "") -> ActionOutcome:
        """Déposer un fichier du dépôt dans un champ de fichier, après l'accord de l'opérateur et pour cette seule fois.

        Un champ de fichier reçoit le fichier directement. Un contrôle qui ouvre le sélecteur de fichiers de la page est
        pressé avec le sélecteur détourné vers le serveur, qui répond avec le même fichier ; le détournement est posé
        juste avant le geste et retiré juste après, quoi qu'il arrive.
        """
        context = self._context
        run = self._start("upload_file", intent)
        await context.pacer.before_action("upload_file")
        tab, snapshot, ref = self._target(tab_id, snapshot_id, mark)
        run.mark = mark
        profile = context.profile()
        verified = await self.verify_element(tab, snapshot, ref)
        run.origin = await self._require_allowed(verified.frame)
        direct = ref.tag == "input" and ref.input_type == "file"
        if not direct and ref.role not in UPLOAD_CONTROL_ROLES:
            raise ToolError("unsupported_element", i18n.say("err_not_upload_control"))
        found = inspect_deposit_file(context.volume, profile.deposit_dir, file)
        # Presser un bouton d'envoi ou un lien fait partir le formulaire ou la page, et la page figée par la retenue de ses
        # requêtes ne répond plus : ces contrôles sont refusés avant la fenêtre, sans être pressés.
        if not direct and ref.is_submit_like:
            raise ToolError("unsupported_element", i18n.say("err_sends_the_form"))
        if not direct and _leaves_the_page(ref):
            raise ToolError("unsupported_element", i18n.say("err_leaves_the_page"))
        # Un nouvel accord pour ce fichier remplace le précédent.
        context.deposited[tab.tab_id] = [(loader, held) for loader, held in context.deposited.get(tab.tab_id, []) if held.name != found.name]
        decision = classify(ref, action_kind="click", intent_category=None, snapshot=snapshot)
        target, _amounts = await self._form_context(tab, verified.frame, ref)
        run.upload = _upload_fields(found, target)

        async def make(ceiling: int | None, with_context: bool) -> ConfirmRequest:
            unlisted = self._announce_unlisted(run, target)
            return ConfirmRequest(
                origin=verified.frame.origin.canonical if verified.frame.origin else "",
                tool=run.tool,
                gesture="upload_file",
                element_role=verified.role,
                element_name=verified.name,
                form_target_origin=target,
                form_target_unlisted=unlisted,
                amounts=(),
                categories=decision.categories,
                signals=decision.signals,
                reason="upload",
                file_name=found.name,
                file_size=found.size,
                file_digest=found.digest,
                model_reason=run.intent,
                label=profile.label,
                ceiling=ceiling,
            )

        await self._submit(
            run, tab, profile, verified.frame.origin, ("upload", *decision.categories), red_list=decision.armed, held=None, make_request=make
        )
        verified = await self.verify_element(tab, snapshot, ref)
        # Le fichier est contrôlé de nouveau au dernier instant : l'accord vaut pour ce fichier-là.
        delivered = await self._with_gate(run, _sync(lambda: recheck(context.volume, profile.deposit_dir, found)))

        async def deposit() -> None:
            if direct:
                await self._with_gate(run, context.registry.set_input_files(tab, ref.backend_node_id, str(delivered.path)))
                run.gesture_sent(context.requests)
            else:
                await self._with_gate(run, self._deposit_by_chooser(run, tab, ref, delivered))

        await self._guarded(
            run, tab, profile, verified.frame.origin, gesture="upload_file", role=verified.role, name=verified.name, intent_category=None, perform=deposit
        )
        context.deposited.setdefault(tab.tab_id, []).append((verified.frame.loader_id, delivered))
        outcome = await self._finish(run, tab, mark=mark)
        outcome.server.update(run.upload or {})
        return outcome

    async def _deposit_by_chooser(self, run: _Run, tab: Tab, ref: ElementRef, found: DepositFile) -> None:
        registry = self._context.registry
        await registry.intercept_file_chooser(tab, True)
        try:
            waiter = registry.watch_file_chooser(tab, timeout=bounds.of("file_chooser_wait_s", int(FILE_CHOOSER_WAIT_S)) or FILE_CHOOSER_WAIT_S)
            node: Any = None
            try:
                await self._click_at(run, tab, ref)
                try:
                    _method, params, _session = await waiter
                    node = params.get("backendNodeId")
                except TimeoutError:
                    node = None
            finally:
                waiter.cancel()
            if not isinstance(node, int) or isinstance(node, bool):
                # Le bouton visible n'ouvre rien : le champ de fichier caché qu'il sert, quand il est le seul de sa zone.
                node = await self._hidden_file_field(tab, ref)
                if node is None:
                    raise ToolError("unsupported_element", await self._no_chooser_message(tab, ref))
                run.notices.append(i18n.say("notice_hidden_file_field"))
            await registry.set_input_files(tab, node, str(found.path))
            run.gesture_sent(self._context.requests)
        finally:
            # Une interception laissée en place privait la page de son sélecteur au geste suivant.
            with contextlib.suppress(CdpError, ToolError):
                await registry.intercept_file_chooser(tab, False)

    async def _hidden_file_field(self, tab: Tab, ref: ElementRef) -> int | None:
        """Le champ de fichier que le contrôle sert, quand sa zone n'en contient qu'un."""
        try:
            found = await self._script(tab, "file_input_near", object_id=await self._object(tab, ref.backend_node_id))
            field = (found.get("result") or {}).get("objectId")
            if not isinstance(field, str):
                return None
            backend = ((await self._read(tab, "DOM.describeNode", {"objectId": field})).get("node") or {}).get("backendNodeId")
        except (CdpError, ToolError):
            return None
        return backend if isinstance(backend, int) and not isinstance(backend, bool) else None

    async def _no_chooser_message(self, tab: Tab, ref: ElementRef) -> str:
        """Pourquoi le contrôle n'a rien ouvert, tel que la page le dit : désactivé, occupée, aucun champ ou plusieurs, onglet caché."""
        facts: dict[str, Any] = {}
        with contextlib.suppress(CdpError, ToolError):
            facts = _script_value(await self._script(tab, "upload_diagnosis", object_id=await self._object(tab, ref.backend_node_id))) or {}
        reasons: list[str] = []
        if facts.get("disabled") is True:
            reasons.append(i18n.say("reason_control_disabled"))
        if facts.get("busy") is True:
            reasons.append(i18n.say("reason_page_busy"))
        fields = facts.get("fields")
        if fields == 0:
            reasons.append(i18n.say("reason_no_file_field"))
        elif isinstance(fields, int) and fields > 1:
            reasons.append(i18n.say("reason_many_file_fields", count=fields))
        with contextlib.suppress(CdpError, ToolError):
            if await self._in_background(tab):
                reasons.append(i18n.say("reason_tab_in_background"))
        detail = " ; ".join(reasons)
        return (
            i18n.say("err_no_file_chooser")
            + (f" ({detail})" if detail else "")
            + i18n.say("notice_chooser_refused_hint")
        )

    # --- touches ------------------------------------------------------------------------------

    @one_gesture_per_tab
    async def press_key(
        self,
        tab_id: str,
        key: str,
        *,
        snapshot_id: str | None = None,
        mark: int | None = None,
        intent: str = "",
        intent_category: str | None = None,
        at_focus: bool = False,
    ) -> ActionOutcome:
        context = self._context
        run = self._start("press_key", intent)
        await context.pacer.before_action("press_key")
        if key not in KEYS:
            raise ToolError("unsupported_element", i18n.say("err_key_refused") + ", ".join(KEYS))
        tab = context.registry.get(tab_id)
        context.registry.ensure_no_dialog(tab)
        profile = context.profile()
        call_fields()["key"] = key
        if key not in MARKED_KEYS:
            frame = await self._frame(tab)
            run.origin = await self._require_allowed(frame)
            await self._guarded(
                run,
                tab,
                profile,
                frame.origin,
                gesture="key",
                role="touche",
                name=key,
                intent_category=intent_category,
                perform=lambda: self._with_gate(run, self._key(run, tab, key)),
            )
            return await self._finish(run, tab, mark=None)
        again: Callable[[], Awaitable[Verified]]
        if at_focus:
            if snapshot_id is not None or mark is not None:
                raise ToolError("unsupported_element", i18n.say("err_at_focus_takes_no_mark"))
            tab, snapshot, ref, verified = await self._focus_target(tab_id, run)

            async def again() -> Verified:
                return await self._focus_again(tab, run, ref)

        else:
            if snapshot_id is None or mark is None:
                raise ToolError("unsupported_element", i18n.say("err_key_needs_mark", key=i18n.say("key_name_enter" if key == "Enter" else "key_name_space")) + i18n.say("notice_keyboard_route"))
            tab, snapshot, ref = self._target(tab_id, snapshot_id, mark)
            run.mark = mark
            verified = await self.verify_element(tab, snapshot, ref)
            run.origin = await self._require_allowed(verified.frame)

            async def again() -> Verified:
                return await self.verify_element(tab, snapshot, ref)

        ref = verified.ref or ref
        self._refuse_replay(run, tab, ref)
        call_fields().update(_target_fields(verified.role, verified.name))
        # Espace sur un contrôle agit comme un clic (il coche, il appuie), il ne soumet pas un formulaire par un champ : il se juge comme un clic.
        gesture = "enter_key" if key == "Enter" else "space_key"
        decision = classify(
            ref, action_kind="enter_key" if key == "Enter" else "click", intent_category=intent_category, snapshot=snapshot
        )
        run.payment_link = SIGNAL_PAYMENT_LINK in decision.signals
        if account_switch(ref.gate_texts):
            run.notices.append(i18n.say("notice_account_switch"))
        await self._guard(run, tab, profile, gesture, ref, verified, decision)
        if run.gate["confirmation"] in WINDOW_GRANTS:
            verified = await again()
        await self._with_gate(run, context.downloads.prepare(run.operation_id))
        try:

            async def press() -> None:
                unseen: ToolError | None = None
                async with self._identity_guard(tab, verified.object_id, verified.name, ref.icons, prompt=_named_by_its_prompt(ref)) as identity:
                    try:
                        # Le focus se donne le dernier, gardes posées et cadres cachés, juste avant la touche : une page qui réagit au
                        # focus (elle redessine sa liste, elle écrit) n'a ni la décision de l'opérateur ni la touche derrière elle.
                        async with self._typing(run, tab, ref, verified.object_id, select=False, expects_input=1, enter=True):
                            await self._with_gate(run, self._key(run, tab, key))
                    except ToolError as error:
                        # Une touche que la garde d'identité a annulée ne passe pas par la garde de saisie : le contrôle changé le dit d'abord.
                        if error.message != i18n.say("err_input_unseen"):
                            raise
                        unseen = error
                if identity.state == GUARD_EARLY:
                    run.unreached(context.requests)
                    raise _target_changed(i18n.say("err_key_target_changed"))
                if unseen is not None:
                    raise unseen
                if identity.state in (GUARD_LATE, GUARD_DELIVERED):
                    run.notices.append(i18n.say("notice_page_changed_after_key"))

            await self._guarded(
                run,
                tab,
                profile,
                verified.frame.origin,
                gesture=gesture,
                role=verified.role,
                name=verified.name,
                intent_category=intent_category,
                perform=press,
            )
            return await self._finish(run, tab, mark=mark)
        finally:
            await context.downloads.forbid_after_gesture()

    @contextlib.asynccontextmanager
    async def _typing(
        self, run: _Run, tab: Tab, ref: ElementRef, object_id: str, *, select: bool, expects_input: int, enter: bool = False
    ) -> AsyncIterator[None]:
        """Remettre une entrée (un texte, une touche) au champ visé, sans qu'un cadre d'un autre site puisse la recevoir.

        Les cadres du document sont cachés, le focus est donné au champ, la garde de saisie est posée : ce qui est tapé dans ce
        contexte ne passe que par la cible, et la saisie qu'aucun écouteur du document n'a vue passer par elle est refusée.
        """
        async with self._frames_hidden(tab, object_id):
            async with self._guard_input(tab, object_id, run if enter else None, track=run, expects_input=expects_input):
                # Le focus se donne le dernier : la touche ou le texte le suit d'un seul aller-retour.
                await self._with_gate(run, self._focus_into(tab, ref, object_id, select=select))
                yield

    @contextlib.asynccontextmanager
    async def _frames_hidden(self, tab: Tab, object_id: str) -> AsyncIterator[None]:
        """Cacher, le temps d'une saisie, les propriétaires de cadre du document (``hide_frames``), puis les montrer comme avant.

        Un cadre d'un autre site qui a le focus l'enlève au champ avant que la touche arrive, et ce que le serveur tape part chez
        lui ; ``inert`` ne l'en empêche pas (mesuré), un cadre caché ne peut pas prendre le focus.
        """
        try:
            installed = await self._script(tab, "hide_frames", object_id=object_id)
        except CdpError:
            raise ToolError("element_stale", i18n.say("err_stale_element")) from None
        release = (installed.get("result") or {}).get("objectId")
        if not isinstance(release, str):
            raise ToolError("element_obscured", i18n.say("err_focus_moved"))
        try:
            yield
        finally:
            try:
                await self._after_input(tab, "show_frames", release)
            except (CdpError, ToolError):
                # Une boîte de dialogue ouverte par la saisie fige la page : les cadres sont montrés quand le geste suivant finit.
                self._context.pending_shows.setdefault(tab.tab_id, []).append(release)

    async def _show_pending_frames(self, tab: Tab) -> None:
        for release in self._context.pending_shows.pop(tab.tab_id, []):
            try:
                await self._script(tab, "show_frames", object_id=release)
            except (CdpError, ToolError):
                self._context.pending_shows.setdefault(tab.tab_id, []).append(release)

    @contextlib.asynccontextmanager
    async def _guard_input(
        self, tab: Tab, object_id: str, run: _Run | None = None, *, track: _Run | None = None, expects_input: int = 0
    ) -> AsyncIterator[None]:
        """Ne laisser entrer dans la page que ce qui passe par l'élément vérifié, le temps d'une saisie.

        Le focus a été vérifié avant la porte, mais la page garde la main et peut le donner à un autre élément avant
        que la touche ou le texte arrive ; aucun état du navigateur ne retient la cible d'une saisie comme il retient
        celle d'une pression. Une garde posée dans la page pour la durée de la saisie annule donc ce qui n'est pas pour
        la cible, et la saisie est refusée. Quand la touche est déjà arrivée sur la cible et que seule la suite est
        annulée (la page a réagi à la touche), ``run`` reçoit un avis au lieu d'un refus : la suite reste annulée. ``track`` :
        le geste dont ``executed`` dit ce que la page a reçu ; un refus de la garde avant que la cible ait rien reçu le met à faux,
        sauf si une entrée du même geste est déjà arrivée. ``expects_input`` : le nombre de touches ou d'insertions qui devaient passer par la
        cible ; s'il en est passé moins, le reste est parti ailleurs (un cadre) et la réponse n'est jamais ``ok``.
        """
        delivered_before = track is not None and track.dispatched
        installed = await self._script(tab, "guard_input", object_id=object_id, arguments=[{"value": int(expects_input)}])
        guard = (installed.get("result") or {}).get("objectId")
        if not isinstance(guard, str):
            raise ToolError("element_obscured", i18n.say("err_focus_moved"))
        refused = GUARD_NOTHING
        try:
            yield
        finally:
            refused = await self._release_input_guard(tab, guard)
        if refused == GUARD_UNSEEN:
            raise ToolError("element_obscured", i18n.say("err_input_unseen"))
        if refused == GUARD_LATE and run is not None:
            run.notices.append(i18n.say("notice_page_changed_after_key"))
        elif refused != GUARD_NOTHING:
            if refused == GUARD_EARLY and track is not None and not delivered_before:
                track.unreached(self._context.requests)
            raise ToolError("element_obscured", i18n.say("err_input_missed"))

    async def _release_input_guard(self, tab: Tab, guard: str) -> int:
        """Lever la garde et dire ce qu'elle a annulé ; une page qu'on ne joint plus la laisse s'éteindre seule."""
        try:
            result = await self._after_input(tab, "release_input_guard", guard)
        except (CdpError, ToolError):
            return GUARD_NOTHING
        if result is None:
            return GUARD_NOTHING
        value = _script_value(result)
        return value if isinstance(value, int) and not isinstance(value, bool) else GUARD_NOTHING

    async def _after_input(self, tab: Tab, name: str, object_id: str) -> dict[str, Any] | None:
        """Un script qui défait ce qu'une saisie ou un clic a posé dans la page, ou ``None`` quand la page ne peut pas répondre
        avant la décision : la navigation d'un formulaire que le serveur retient fige les scripts de la page jusqu'à cette décision,
        et la décision attendrait la réponse. Le script reste envoyé ; la page le joue quand elle reprend, ou il part avec elle.
        Une écriture retenue prouve que l'entrée est arrivée : rien de ce que la garde aurait annulé ne l'a produite."""
        asking = asyncio.ensure_future(self._script(tab, name, object_id=object_id))
        try:
            while True:
                done, _ = await asyncio.wait({asking}, timeout=PAGE_ANSWER_S)
                if done:
                    return asking.result()
                if self._watch is not None and self._watch.holding:
                    return None
        finally:
            if not asking.done():
                asking.cancel()
                await asyncio.wait({asking})

    @contextlib.asynccontextmanager
    async def _identity_guard(
        self, tab: Tab, object_id: str, wanted: str, icons: str, *, early: bool = False, prompt: bool = False
    ) -> AsyncIterator[_Identity | None]:
        """Garder, le temps d'un geste, le nom et le rôle du contrôle visé tels que l'observation les a rendus.

        La garde est posée dans la page, qui annule tout évènement destiné au contrôle quand il a changé de sens ; l'état
        qu'elle a retenu se lit pendant le geste (``changed``) et, une fois levée, après lui (``state``). ``early`` : ``None``,
        rien n'étant posé, quand le nom est déjà autre à la pose. ``prompt`` : l'invite nommait le champ, et peut tourner.
        """
        try:
            installed = await self._script(tab, "guard_identity", object_id=object_id, arguments=[{"value": wanted}, {"value": icons}, {"value": early}, {"value": prompt}])
        except CdpError:
            raise ToolError("element_stale", i18n.say("err_stale_element")) from None
        guard = (installed.get("result") or {}).get("objectId")
        if early and (installed.get("result") or {}).get("subtype") == "null":
            yield None
            return
        if not isinstance(guard, str):
            raise ToolError("element_stale", i18n.say("err_stale_element"))
        identity = _Identity(self, tab, guard)
        try:
            yield identity
        finally:
            identity.state = await self._release_input_guard(tab, guard)

    async def _object_or_stale(self, tab: Tab, backend: int) -> str:
        try:
            return await self._object(tab, backend)
        except CdpError:
            raise ToolError("element_stale", i18n.say("err_stale_element")) from None

    async def _key(self, run: _Run, tab: Tab, key: str) -> None:
        code, virtual = KEYS[key]
        event_key = " " if key == "Space" else key
        down: dict[str, Any] = {"type": "keyDown", "key": event_key, "code": code, "windowsVirtualKeyCode": virtual}
        if key == "Enter":
            # Sans le caractère, le navigateur ne soumet pas le formulaire.
            down.update(text="\r", unmodifiedText="\r")
        up = {"type": "keyUp", "key": event_key, "code": code, "windowsVirtualKeyCode": virtual}
        await self._gesture(run, tab, [("Input.dispatchKeyEvent", down), ("Input.dispatchKeyEvent", up)])

    # --- défiler ------------------------------------------------------------------------------

    @one_gesture_per_tab
    async def scroll(
        self,
        tab_id: str,
        *,
        dy: int | None = None,
        to: str | None = None,
        mark: int | None = None,
        snapshot_id: str | None = None,
        intent: str = "",
        hover: bool = False,
    ) -> ActionOutcome:
        if sum(value is not None for value in (dy, to, mark)) != 1:
            raise ValueError("scroll takes exactly one of dy, to and mark")
        if hover and mark is None:
            raise ValueError("hover goes with a mark")
        max_scroll = bounds.of("max_scroll_px", MAX_SCROLL)
        if dy is not None and (isinstance(dy, bool) or not isinstance(dy, int) or (max_scroll is not None and not -max_scroll <= dy <= max_scroll)):
            raise ToolError("invalid_arguments", i18n.say("err_scroll_dy_range", most=max_scroll) if max_scroll else i18n.say("err_scroll_dy"))
        if to is not None and to not in ("top", "bottom"):
            raise ValueError("to is top or bottom")
        context = self._context
        run = self._start("scroll", intent)
        await context.pacer.before_action("scroll")
        tab = context.registry.get(tab_id)
        context.registry.ensure_no_dialog(tab)
        run.origin = await self._require_allowed(await self._frame(tab))
        if mark is not None:
            if snapshot_id is None:
                raise ValueError("scrolling to a mark needs its snapshot_id")
            tab, snapshot, ref = self._target(tab_id, snapshot_id, mark)
            verified = await self.verify_element(tab, snapshot, ref)
            if hover:
                run.origin = await self._require_allowed(verified.frame)
            await self._read(tab, "DOM.scrollIntoViewIfNeeded", {"backendNodeId": ref.backend_node_id})
            if hover:
                centre_x, centre_y = await self._centre(tab, ref.backend_node_id)
                await self._gesture(
                    run,
                    tab,
                    [("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": round(centre_x), "y": round(centre_y), "button": "none", "clickCount": 0})],
                )
                run.notices.append(i18n.say("notice_hovered"))
        elif dy is not None:
            await self._wheel_or_script(run, tab, dy)
        else:
            step = max_scroll or MAX_SCROLL
            delta = -step if to == "top" else step
            attempts = bounds.of("max_scroll_steps", SCROLL_TO_ATTEMPTS)
            for _attempt in itertools.count() if attempts is None else range(attempts):
                before = await self._scroll_position(tab)
                await self._wheel_or_script(run, tab, delta)
                await asyncio.sleep(0.05)
                if await self._scroll_position(tab) == before:
                    break
        return await self._finish(run, tab, mark=mark, settle=False)

    async def _scroll_position(self, tab: Tab) -> tuple[Any, ...]:
        """Où la page est défilée : la vue de la fenêtre et la place des premiers textes, pour qu'un conteneur qui défile en interne se voie aussi."""
        viewport = await self._viewport(tab)
        try:
            dom = (await self._context.perception.read_document(tab)).dom
        except (ToolError, SnapshotFormatError):
            return (viewport,)
        places = tuple(round(node.box.y) for node in dom.nodes if node.node_type == 3 and node.box is not None)
        return (viewport, places)

    async def _wheel_or_script(self, run: _Run, tab: Tab, dy: int) -> None:
        """La molette, puis le script si le navigateur ne répond pas à la molette, même pour un onglet qu'il dit visible."""
        if not run.wheel_unanswered:
            try:
                await self._wheel(run, tab, dy, timeout=WHEEL_ANSWER_S)
                return
            except ToolError as exc:
                if exc.code != "browser_unreachable":
                    raise
                run.wheel_unanswered = True
        await self._scroll_without_wheel(run, tab, dy, notice="notice_wheel_unanswered")

    async def _wheel(self, run: _Run, tab: Tab, dy: int, *, timeout: float = DEFAULT_TIMEOUT_S) -> None:
        if await self._in_background(tab):
            await self._scroll_without_wheel(run, tab, dy)
            return
        viewport = (await self._read(tab, "Page.getLayoutMetrics")).get("cssVisualViewport", {})
        x = round(float(viewport.get("clientWidth", 0)) / 2)
        y = round(float(viewport.get("clientHeight", 0)) / 2)
        await self._gesture(
            run,
            tab,
            [("Input.dispatchMouseEvent", {"type": "mouseWheel", "x": x, "y": y, "deltaX": 0, "deltaY": dy})],
            timeout=timeout,
        )

    async def _scroll_without_wheel(self, run: _Run, tab: Tab, dy: int, *, notice: str = "notice_background_scroll") -> None:
        """Déplacer la vue d'un onglet que le navigateur ne peint pas : la molette n'y reçoit jamais de réponse.

        La page ne reçoit alors aucun événement de molette ; ce qu'elle charge au défilement se charge au prochain
        affichage de l'onglet, et l'avis le dit.
        """
        window = (await self._script(tab, "window_object")).get("result", {}).get("objectId")
        if not isinstance(window, str):
            raise ToolError("element_obscured", i18n.say("err_no_offset"))
        await self._script(tab, "scroll_window_by", object_id=window, arguments=[{"value": dy}])
        if not run.dispatched:
            run.gesture_sent(self._context.requests)
        if i18n.say(notice) not in run.notices:
            run.notices.append(i18n.say(notice))

    async def _viewport(self, tab: Tab, *, strict: bool = False) -> tuple[float, float]:
        """Où la vue commence dans le document, en pixels CSS.

        Un décalage que le navigateur ne donne pas se lit comme 0, ce qui suffit pour voir si un défilement a
        bougé. ``strict`` le refuse à la place : un clic qui ne peut pas placer sa recherche dans le document ne
        sait pas ce qui se trouve sous le point qu'il cliquerait.
        """
        visual = (await self._read(tab, "Page.getLayoutMetrics")).get("cssVisualViewport", {})
        if strict and not (isinstance(visual, dict) and all(_is_finite_number(visual.get(key)) for key in ("pageX", "pageY"))):
            raise ToolError("element_obscured", i18n.say("err_no_offset"))
        return float(visual.get("pageX", 0)), float(visual.get("pageY", 0))

    # --- boîtes de dialogue -------------------------------------------------------------------

    @one_gesture_per_tab
    async def handle_dialog(self, tab_id: str, accept: bool, *, intent: str = "", intent_category: str | None = None) -> ActionOutcome:
        """Répondre à la boîte de dialogue ouverte. Fermer est toujours permis ; accepter passe par la porte.

        Aucune lecture de page n'a lieu ici : tant qu'une boîte de dialogue est ouverte, la page ne répond à
        aucun appel. Son origine vient de l'adresse de son événement d'ouverture.
        """
        if not isinstance(accept, bool):
            raise ValueError("accept is a boolean")
        context = self._context
        run = self._start("handle_dialog", intent)
        await context.pacer.before_action("handle_dialog")
        tab = context.registry.get(tab_id)
        dialog = tab.dialog
        if dialog is None:
            raise ToolError("unsupported_element", i18n.say("err_no_dialog_open"))
        profile = context.profile()
        try:
            origin: Origin | None = origin_of_url(tab.dialog_url or "")
        except OriginError:
            origin = None
        if not accept:

            async def dismiss_it() -> None:
                await context.registry.handle_dialog(tab, False)
                run.gesture_sent(context.requests)

            await self._guarded(
                run,
                tab,
                profile,
                origin,
                gesture="dialog_accept",
                role=f"dialog {dialog.get('type', '')}".strip(),
                name=bounded_text(dialog.get("message", ""), bounds.of("max_name_chars", NAME_LIMIT)),
                intent_category=intent_category,
                perform=dismiss_it,
            )
            return await self._finish(run, tab, mark=None)
        if not await context.origin_policy.admit(origin):
            raise origin_not_allowed(None if origin is None else origin.canonical)
        assert origin is not None
        run.origin = origin.canonical
        message = dialog.get("message", "")
        decision = classify(
            None,
            action_kind="dialog_accept",
            intent_category=intent_category,
            snapshot=context.perception.latest_snapshot(tab.tab_id),
            dialog_message=message,
            dialog_type=dialog.get("type"),
        )
        await self._guard_dialog(run, tab, profile, origin, dialog, decision)
        if tab.dialog != dialog:
            raise ToolError("element_stale", i18n.say("err_dialog_changed"))

        async def accept_it() -> None:
            await context.registry.handle_dialog(tab, True)
            run.gesture_sent(context.requests)

        await self._guarded(
            run,
            tab,
            profile,
            origin,
            gesture="dialog_accept",
            role=f"dialog {dialog.get('type', '')}".strip(),
            name=bounded_text(message, bounds.of("max_name_chars", NAME_LIMIT)),
            intent_category=intent_category,
            perform=accept_it,
        )
        return await self._finish(run, tab, mark=None)

    # --- preuve demandée par l'opérateur ------------------------------------------------------

    async def save_evidence(self, tab_id: str, label: str) -> ActionOutcome:
        context = self._context
        run = self._start("save_evidence", "")
        tab = context.registry.get(tab_id)
        context.registry.ensure_no_dialog(tab)
        run.origin = await self._require_allowed(await self._frame(tab))
        handovers = context.registry.handovers(tab_id)
        png = await context.perception.capture_masked_png(tab)
        context.registry.refuse_a_read_a_handover_crossed(tab_id, handovers)
        path = context.evidence.manual(run.operation_id, label, png)
        outcome = await self._finish(run, tab, mark=None, settle=False)
        outcome.server["evidence_file"] = path.name
        # Relatif au répertoire du serveur dans le volume : evidence/<jour>/<opération>/<fichier>.
        outcome.server["evidence_path"] = "/".join(path.parts[-4:])
        return outcome

    # --- le contenu d'une page, gardé sans passer par le modèle ----------------------------------------

    @one_gesture_per_tab
    async def save_page(
        self, tab_id: str, label: str, fmt: page_saver.Format = "markdown", region: str | None = None
    ) -> ActionOutcome:
        context = self._context
        run = self._start("save_page", "")
        tab = context.registry.get(tab_id)
        context.registry.ensure_no_dialog(tab)
        run.origin = await self._require_allowed(await self._frame(tab))
        # Le volume fermé refuse avant la moindre lecture et le moindre défilement.
        context.evidence.open_pages(run.operation_id)
        await context.pacer.before_action("save_page")
        driver = _PageDriver(self, run, tab, region)
        saved = await page_saver.save_page(driver, fmt=fmt, today=context.evidence.today, region=region)
        path = context.evidence.page(run.operation_id, label, "html" if fmt == "html" else "md", saved.data)
        outcome = await self._finish(run, tab, mark=None, settle=False)
        outcome.server.update(page_saver.summary(saved))
        outcome.server["page_file"] = path.name
        # Relatif au répertoire du serveur dans le volume : pages/<opération>/<fichier>.
        outcome.server["page_path"] = "/".join(path.parts[-3:])
        return outcome

    # --- identité d'un élément ----------------------------------------------------------------

    async def verify_element(self, tab: Tab, snapshot: Snapshot, ref: ElementRef) -> Verified:
        """Le nœud repéré est-il toujours celui de l'instantané ? S'arrête à la première différence.

        Un repère est l'identité (onglet, document, nœud) que l'instantané a enregistrée, jamais un rang dans
        une nouvelle lecture de la page.
        """
        frame = await self._frame(tab)
        if frame.loader_id != snapshot.loader_id:
            raise ToolError("snapshot_stale", i18n.say("err_stale_snapshot"))
        backend = ref.backend_node_id
        try:
            described = (await self._read(tab, "DOM.describeNode", {"backendNodeId": backend})).get("node") or {}
            object_id = await self._object(tab, backend)
            connected = await self._script(tab, "is_connected", object_id=object_id)
            tree = await self._read(tab, "Accessibility.getPartialAXTree", {"backendNodeId": backend, "fetchRelatives": False})
        except CdpError:
            raise ToolError("element_stale", i18n.say("err_stale_element")) from None
        if _script_value(connected) is not True:
            raise ToolError("element_stale", i18n.say("err_stale_element"))
        node = next(
            (item for item in tree.get("nodes", ()) if item.get("backendDOMNodeId") == backend and not item.get("ignored")),
            None,
        )
        if node is None:
            raise ToolError("element_stale", i18n.say("err_stale_element"))
        role = str((node.get("role") or {}).get("value") or "")
        name = bounded_text((node.get("name") or {}).get("value"), bounds.of("max_name_chars", NAME_LIMIT))
        current = None
        if role != ref.role:
            raise ToolError("element_stale", i18n.say("err_stale_element"))
        if name_hash(name) != ref.name_hash:
            current = self._renamed_field(ref, role, name, described)
            if current is None:
                raise ToolError("element_stale", i18n.say("err_stale_element"))
        if frame.origin != snapshot.origin:
            raise ToolError("snapshot_stale", i18n.say("err_stale_snapshot"))
        # Un conteneur d'image que le navigateur ne nomme pas garde le nom que l'observation a montré (``ref.name``).
        return Verified(frame=frame, role=role, name=name or ref.name, object_id=object_id, ref=current)

    def _renamed_field(self, ref: ElementRef, role: str, name: str, described: dict[str, Any]) -> ElementRef | None:
        """Un champ de texte que son invite nommait reste lui-même quand l'invite change : même nœud, même balise, même rôle,
        même type. Ce qui le rend sensible se relit. ``None`` : ce n'est pas ce cas."""
        if not ref.name_from_placeholder or role not in TEXT_FIELD_ROLES:
            return None
        attributes = _attributes_of(described)
        tag = str(described.get("nodeName", "")).lower()
        if tag != ref.tag or (tag == "input" and attributes.get("type", "").lower() != (ref.input_type or "")):
            return None
        sensitive = ref.sensitive or _sensitive_field(tag, role, name, attributes)
        return replace(ref, name=name or ref.name, sensitive=sensitive)

    # --- le pipeline --------------------------------------------------------------------------

    def _start(self, tool: str, intent: str) -> _Run:
        if tool in GESTURE_TOOLS:
            call_fields()["executed"] = False
        return _Run(tool=tool, operation_id=current_operation_id() or new_operation_id(), intent=intent if isinstance(intent, str) else "")

    def _target(self, tab_id: str, snapshot_id: str, mark: int) -> tuple[Tab, Snapshot, ElementRef]:
        registry = self._context.registry
        tab = registry.get(tab_id)
        registry.ensure_no_dialog(tab)
        snapshot = self._context.perception.snapshot(tab_id, snapshot_id)
        ref = snapshot.element(mark) if isinstance(mark, int) and not isinstance(mark, bool) else None
        if ref is None:
            raise ToolError("element_stale", i18n.say("err_unknown_mark"))
        return tab, snapshot, ref

    def _refuse_replay(self, run: _Run, tab: Tab, ref: ElementRef) -> None:
        """Après le contrôle d'identité et avant toute fenêtre : refuser d'activer à nouveau un élément retenu par la mémoire,
        et noter où ce geste s'inscrira s'il part."""
        memory = self._context.memory
        if memory is None:
            return
        memory.refuse_replay(tab.tab_id, ref.backend_node_id)
        run.activation = (memory, tab.tab_id, ref.backend_node_id)

    async def _require_allowed(self, frame: FrameInfo) -> str:
        if frame.origin is None or not await self._context.origin_policy.admit(frame.origin):
            raise origin_not_allowed(origin_label(frame))
        return frame.origin.canonical

    async def _guard(
        self,
        run: _Run,
        tab: Tab,
        profile: Profile,
        gesture: str,
        ref: ElementRef,
        verified: Verified,
        decision: GateDecision,
    ) -> None:
        """Soumettre un clic, une touche Entrée, une saisie ou un choix à ce que l'opérateur a réglé."""
        origin = verified.frame.origin
        await self._refuse_a_form_the_credential_is_not_bound_to(tab, verified, ref, gesture)
        elsewhere = await self._sends_to_another_window(tab, ref, gesture)
        if elsewhere is not None and not decision.submits:
            decision = replace(decision, submits=True)
        seal: str | None = None
        shown: tuple[str, ...] = ()
        held = permissions.uncategorised(profile.permissions, profile.confirm_each_change, origin)
        categories = [*decision.categories, *(["submit"] if decision.submits else []), *(["edit"] if gesture in ("fill", "select_option") else [])]
        if not categories and held is None:
            return

        async def make(ceiling: int | None, with_context: bool) -> ConfirmRequest:
            nonlocal seal, shown
            target, amounts = await self._form_context(tab, verified.frame, ref) if with_context else (None, ())
            if with_context and elsewhere is not None:
                target = elsewhere.label
            seal, shown = await self._seal_form(tab, ref), amounts
            unlisted = self._announce_unlisted(run, target)
            return ConfirmRequest(
                origin=origin.canonical if origin else "",
                tool=run.tool,
                gesture=gesture,
                element_role=verified.role,
                element_name=verified.name,
                form_target_origin=target,
                form_target_unlisted=unlisted,
                amounts=amounts,
                categories=(*decision.categories, "submit") if decision.submits else decision.categories,
                signals=decision.signals,
                reason="armed" if decision.armed else "declared_submit" if decision.submits else "operator_setting",
                model_reason=run.intent,
                label=profile.label,
                ceiling=ceiling,
            )

        outside = elsewhere is not None and not self._lets_leave(origin)(elsewhere.destination)
        await self._submit(run, tab, profile, origin, tuple(categories), red_list=decision.armed, held=held, make_request=make, floor_window=outside)
        if seal is not None and run.gate["confirmation"] in WINDOW_GRANTS:
            await self._require_same_form(tab, verified.frame, ref, seal, shown)

    async def _refuse_a_form_the_credential_is_not_bound_to(self, tab: Tab, verified: Verified, ref: ElementRef, gesture: str) -> None:
        """Un document qui porte un identifiant n'envoie que vers les origines de son fichier : le geste qui enverrait son formulaire
        ailleurs est refusé ici, avant toute fenêtre, plutôt que d'en faire accorder une pour un envoi qui échouerait."""
        guards = self._context.guards
        if guards is None or not (ref.is_submit_like or gesture == "enter_key"):
            return
        guard = await guards.of(tab)
        if guard is None:
            return
        for way in await self._form_ways(tab, ref):
            if way.destination not in guard.origins:
                raise credentials.mismatch(way.label, typing=False)

    async def _guard_dialog(
        self, run: _Run, tab: Tab, profile: Profile, origin: Origin, dialog: dict[str, str], decision: GateDecision
    ) -> None:
        held = permissions.uncategorised(profile.permissions, profile.confirm_each_change, origin)
        categories = [*decision.categories, *(["dialog"] if decision.asks else [])]
        if not categories and held is None:
            return
        message = dialog.get("message", "")

        async def make(ceiling: int | None, with_context: bool) -> ConfirmRequest:
            return ConfirmRequest(
                origin=origin.canonical,
                tool=run.tool,
                gesture="dialog_accept",
                element_role=f"dialog {dialog.get('type', '')}".strip(),
                element_name=message,
                form_target_origin=None,
                amounts=find_amounts(message),
                categories=decision.categories,
                signals=decision.signals,
                reason="armed" if decision.armed else "dialog_question" if decision.asks else "operator_setting",
                model_reason=run.intent,
                label=profile.label,
                ceiling=ceiling,
            )

        await self._submit(run, tab, profile, origin, tuple(categories), red_list=decision.armed, held=held, make_request=make)

    async def _submit(
        self,
        run: _Run,
        tab: Tab,
        profile: Profile,
        origin: Origin | None,
        categories: tuple[str, ...],
        *,
        red_list: bool,
        held: Choice | None,
        make_request: Callable[[int | None, bool], Awaitable[ConfirmRequest]],
        floor_window: bool = False,
    ) -> None:
        """Faire de ce que l'opérateur a réglé la décision de ce geste : le laisser passer, demander une fenêtre ou le refuser.

        Les catégories du geste sont décidées une à une, la plus restrictive l'emporte. ``floor`` : la liste
        ``confirm_each_change`` retient un geste que rien ne catégorise (``held``), d'où une fenêtre dans tous les modes. Une fenêtre,
        quand elle s'ouvre, est celle de toujours ; un geste qui passe sans elle laisse tout de même sa ligne de journal et,
        s'il est de la liste rouge, ses deux captures. Rien ne passe sans que le journal ait pu l'écrire.
        """
        context = self._context
        setting, confirm = profile.permissions, profile.confirm_each_change
        # Un accord pour le site couvre les gestes qui attendaient pendant qu'il se donnait : ceux qui peuvent en demander un
        # passent un à la fois, et chacun relit le profil et la décision à son tour.
        may_ask = not context.guard.has_site_grant(origin) and any(
            permissions.decide(setting, confirm, origin, category, acknowledged=True).decision in ("ask", "ask_once")
            for category in categories
        )
        async with waiting_turn(context.guard.session_turn) if may_ask else contextlib.nullcontext():
            if may_ask:
                profile = context.profile()
            await self._apply_decision(
                run, tab, profile, origin, categories, red_list=red_list, held=held, make_request=make_request, floor_window=floor_window
            )

    async def _apply_decision(
        self,
        run: _Run,
        tab: Tab,
        profile: Profile,
        origin: Origin | None,
        categories: Sequence[str],
        *,
        red_list: bool,
        held: Choice | None,
        make_request: Callable[[int | None, bool], Awaitable[ConfirmRequest]],
        floor_window: bool,
    ) -> None:
        context = self._context
        guard = context.guard
        setting, confirm = profile.permissions, profile.confirm_each_change
        if not categories:
            assert held is not None
            # La liste retient le geste quel que soit le réglage ; le mode que le refus nomme, lui, dépend de l'accusé.
            acknowledged = await self._acknowledged(run, profile, origin, ())
            final = permissions.uncategorised(setting, confirm, origin, acknowledged=acknowledged) or held
            effective = [final]
        else:
            acknowledged = await self._acknowledged(run, profile, origin, categories)
            effective = []
            for category in categories:
                choice = permissions.decide(setting, confirm, origin, category, acknowledged=acknowledged)
                if choice.decision in ("ask", "ask_once") and not choice.held and guard.has_site_grant(origin):
                    choice = Choice("allow", choice.mode, "session", category)
                effective.append(choice)
            final = permissions.combine(effective)
        if floor_window:
            final = permissions.require_window(final)
        sending = bool(categories) and any(category != "edit" for category in categories) or held is not None
        names = tuple(categories) or ("edit",)
        primary = permissions.primary(names)
        ceiling: int | None = None
        by_session = any(choice.rule == "session" for choice in effective)
        removed = any(
            choice.decision == "allow" and permissions.RANK["allow"] < permissions.RANK[permissions.MANUAL[choice.category]]
            for choice in effective
        )
        unprompted = final.decision == "allow" and any(category != "edit" for category in names)
        if unprompted and guard.ceiling_reached(profile.limits.max_unprompted_per_hour):
            ceiling = profile.limits.max_unprompted_per_hour
            if context.channel.available():
                final = Choice("ask", final.mode, permissions.SOURCE_CEILING, primary, True)
            else:
                final = Choice("deny", final.mode, permissions.SOURCE_CEILING, primary)
        if final.decision == "deny":
            denied = final.category or primary
            run.permission = _decided(denied, "deny", "rule", final)
            run.gate = {"red_list": red_list, "confirmation": "rule"}
            request = await make_request(None, False)
            raise permission_denied(
                request,
                category=denied,
                mode=final.mode,
                rule=final.rule,
                mark=run.mark,
                extra_server={"gate": run.gate_report()},
                reached=run.dispatched,
            )
        if final.decision == "allow":
            if not removed and not by_session:
                # Rien n'a changé par rapport à ``manual`` : le résultat et le journal restent ceux d'un geste que rien ne décide.
                return
            confirmation = "session" if by_session else "rule"
            run.gate = {"red_list": red_list, "confirmation": confirmation}
            run.permission = _decided(primary, "allow", confirmation, final)
            await self._record_before(
                run, tab, origin.canonical if origin else "", red_list=red_list, result="decided", confirmation=confirmation
            )
            run.unprompted = True
            if unprompted:
                guard.record_unprompted()
            run.covered = run.covered or sending
            run.covered_categories.update(names)
            return
        request = await make_request(ceiling, True)
        # Les réponses durables ne s'offrent que si elles auraient un effet : rien d'écrit ne retient la fenêtre, et le réglage a son accusé.
        lasting = origin is not None and not final.held and permissions.is_acknowledged(context.volume, setting, confirm)
        granted = await self._ask(run, tab, request, red_list=red_list, lasting=lasting, final=final, primary=primary)
        if granted is ConfirmationDecision.GRANTED_SESSION and origin is not None:
            guard.grant_site(origin)
        if granted is ConfirmationDecision.GRANTED_ALWAYS and origin is not None:
            try:
                permissions.write_always(context.volume, profile, origin, list_it=False, reload=context.profile)
            except (OSError, ToolError, VolumeFileError):
                guard.grant_site(origin)
                run.notices.append(i18n.say("notice_always_not_written"))
        run.covered = run.covered or sending
        run.covered_categories.update(names)

    def _site_covered(self, origin: Origin | None) -> bool:
        """L'opérateur a-t-il accordé ce site pour tout ce que sa page fait, envois à d'autres sites compris ?"""
        context = self._context
        if context.guard.has_site_grant(origin):
            return True
        profile = context.profile()
        setting = profile.permissions
        return permissions.always_rule(setting, origin) is not None and permissions.is_acknowledged(
            context.volume, setting, profile.confirm_each_change
        )

    def _lets_leave(self, origin: Origin | None) -> Callable[[Origin | None], bool]:
        """Ce qui décide d'une écriture retenue après la décision, lu au moment où elle part : un accord donné entre-temps vaut."""
        return lambda destination: self._context.origin_policy.lets_leave(destination, covered=self._site_covered(origin))

    # --- la garde des envois ------------------------------------------------------------------

    async def _guarded(
        self,
        run: _Run,
        tab: Tab,
        profile: Profile,
        origin: Origin | None,
        *,
        gesture: str,
        role: str,
        name: str,
        intent_category: str | None,
        perform: Callable[[], Awaitable[Any]],
        typing: bool = False,
    ) -> Any:
        """Jouer un geste en retenant ce qu'il fait partir de la page : les requêtes de l'onglet sont suspendues juste avant,
        la page est attendue jusqu'à son silence, les écritures reçoivent une seule décision (``_decide_writes``), la suspension
        est levée juste après. Un geste qui échoue ou qu'on annule fait échouer ce qui est retenu.

        Quand le document porte un identifiant, une écriture vers une origine que le fichier ne nomme pas échoue avant toute
        décision et sans fenêtre. ``typing`` : la saisie d'un identifiant, qui ne décide rien (elle n'envoie pas) ; une telle
        écriture est alors toujours une erreur."""
        context = self._context
        assert context.guards is not None
        guard = await context.guards.of(tab)
        await self._forget_stale_deposits(tab)
        # Un fichier accordé à ce document est contrôlé avant tout geste qui peut l'envoyer : la retenue des requêtes ne voit pas
        # toujours l'envoi d'un formulaire qui porte un fichier.
        self._recheck_deposited(tab, profile)
        watch = WriteWatch(
            context.registry,
            tab,
            silence_s=context.write_silence_s,
            max_s=context.write_max_s,
            bound=guard.origins if guard is not None else None,
            guard=guard,
            document=origin,
            read_only=permissions.decide(profile.permissions, profile.confirm_each_change, origin, "submit").mode == "read_only",
        )
        await watch.start()
        self._watch = watch
        try:
            result = await perform()
            run.gesture_ended = time.monotonic()
            await watch.settle()
            await watch.refuse_violations()
            others = bool(watch.writes)
            if others and not typing:
                try:
                    await self._decide_writes(
                        run, tab, profile, origin, watch, gesture=gesture, role=role, name=name, intent_category=intent_category
                    )
                except ToolError:
                    await watch.release(False)
                    raise
            if others and not typing:
                try:
                    self._recheck_deposited(tab, profile)
                except ToolError:
                    await watch.release(False)
                    raise
            if not (others and not typing):
                # Aucune écriture retenue : la décision est « rien », et une écriture qui arrive ensuite se juge sur la liste seule.
                watch.freeze(self._lets_leave(origin))
            await watch.release(True)
            if others and not typing:
                # La décision des écritures est venue après le geste : leur départ est ce que ``status`` dit de la demande.
                run.gesture_sent(context.requests)
            try:
                await watch.answers()
            except asyncio.CancelledError:
                # Le client abandonne pendant l'attente : ce qui est déjà parti doit rester au journal.
                self._record_fates(run, watch, typing=typing)
                raise
            await watch.stop()
            self._record_fates(run, watch, typing=typing)
            await self._doubt_not_sent(run, tab, origin)
            self._report_refused_writes(run, watch, alone=typing or not others, typing=typing)
            return result
        except ToolError as error:
            # Ce que la garde a fait des écritures retenues (refusées avec le geste) se lit sur le refus lui-même.
            await watch.stop()
            self._record_fates(run, watch, typing=typing)
            await self._doubt_not_sent(run, tab, origin)
            gate = error.extra_server.get("gate")
            if isinstance(gate, dict) and run.signals:
                error.extra_server["gate"] = {**gate, **{key: value for key, value in run.gate_report().items() if key in _WRITE_KEYS}}
            raise
        finally:
            await watch.stop()

    def _record_fates(self, run: _Run, watch: WriteWatch, *, typing: bool) -> None:
        """Dire ce que la garde a fait des écritures vues : l'état de chacune dans le détail, et ce que le geste a fait partir.

        Une saisie ne décide rien : elle n'a ni écritures à dire ni effet."""
        if typing:
            return
        fates = watch.fates
        run.fates = fates
        if run.dispatched and run.tool in GESTURE_TOOLS:
            call_fields()["effect"] = effect_of([state for _write, state in fates], another_way=another_way_for([write for write, _state in fates]))
            call_fields()["answer"] = answer_of(fates)
        if fates and run.signals:
            summary = summarize_writes([write for write, _state in fates], self._context.origin_policy.listed, [state for _write, state in fates])
            run.writes = summary.count
            run.write_detail = summary.detail
            run.places.update(places_of(summary))
            if run.request_entry is not None:
                self._context.requests.destinations(run.request_entry, run.destinations())

    async def _doubt_not_sent(self, run: _Run, tab: Tab, origin: Origin | None) -> None:
        """« Non parti » ne tient pas quand un envoi a pu prendre un chemin que la retenue ne voit pas : un service worker qui
        tient la page, un cadre qui a refusé la suspension. « Rien vu » ne tient pas non plus quand une trame WebSocket est partie, qu'une
        fenêtre s'est ouverte ou qu'un travailleur partagé sert ce site. Lu après la levée, et seulement quand le mot allait être dit."""
        effect = call_fields().get("effect")
        if run.tool not in GESTURE_TOOLS or effect not in (EFFECT_NOT_SENT, EFFECT_NONE_SEEN):
            return
        ways = sorted(tab.unseen_ways | ({"shared_worker"} if self._context.registry.shares_a_worker(origin) else set()))
        if ways:
            call_fields()["effect"] = EFFECT_UNKNOWN
            run.notices.append(i18n.say("notice_unseen_ways", ways=", ".join(ways)))
            return
        if effect == EFFECT_NONE_SEEN:
            return
        if tab.unheld_frame or await self._context.registry.controlled_by_worker(tab):
            call_fields()["effect"] = EFFECT_UNKNOWN

    async def _forget_stale_deposits(self, tab: Tab) -> None:
        """Avant un geste, les fichiers posés dans un document que l'onglet ne montre plus sont oubliés. Le document se lit ici et
        non pendant la retenue des requêtes : la page ne répond pas tant qu'une de ses requêtes est retenue."""
        context = self._context
        held = context.deposited.get(tab.tab_id)
        if not held:
            return
        try:
            loader_id = (await context.registry.main_frame_info(tab, stop_on_dialog=True)).loader_id
        except (DialogBlocking, CdpError, ToolError):
            return
        kept = [(loader, found) for loader, found in held if loader == loader_id]
        if kept:
            context.deposited[tab.tab_id] = kept
        else:
            context.deposited.pop(tab.tab_id, None)

    def _recheck_deposited(self, tab: Tab, profile: Profile) -> None:
        """Avant qu'une écriture du document parte, les fichiers que l'opérateur a accordés à ce document sont contrôlés de nouveau :
        le navigateur les lit à l'envoi, et un fichier remplacé ou modifié depuis l'accord n'est pas celui de la fenêtre."""
        context = self._context
        for _loader, found in context.deposited.get(tab.tab_id, ()):
            recheck(context.volume, profile.deposit_dir, found)

    def _report_refused_writes(self, run: _Run, watch: WriteWatch, *, alone: bool, typing: bool) -> None:
        """Ce que les écritures refusées par la liaison à l'identifiant laissent : une erreur quand elles sont tout ce que le geste
        a fait partir, sinon un avis, le reste du geste suivant sa décision."""
        refused = watch.refused
        if not refused:
            return
        summary = summarize_writes(refused, self._context.origin_policy.listed)
        run.places.update(places_of(summary))
        destinations = ", ".join(summary.destinations)
        if alone:
            raise credentials.mismatch(destinations, typing=False)
        run.notices.append(
            i18n.say("notice_credential_sends_refused", count=len(refused), destinations=destinations)
        )
        run.signals = (*run.signals, SIGNAL_CREDENTIAL_WRITE_REFUSED)

    async def _decide_writes(
        self,
        run: _Run,
        tab: Tab,
        profile: Profile,
        origin: Origin | None,
        watch: WriteWatch,
        *,
        gesture: str,
        role: str,
        name: str,
        intent_category: str | None,
    ) -> None:
        """Une seule décision pour les écritures d'un geste : la catégorie ``submit`` suit le mode et les règles comme un envoi
        déclaré, sauf si le geste a déjà reçu sa décision ; une écriture vers un site hors de la liste demande une fenêtre dans
        tous les modes, sauf quand ``check_destinations`` est faux. Refusée, la décision lève l'erreur de la fenêtre ou du réglage, et les écritures échouent."""
        context = self._context
        summary = summarize_writes(watch.writes, context.origin_policy.listed)
        # Un lien dont le libellé dit « payer » a été laissé à la navigation parce qu'un lien fait un ``GET`` : une écriture qui part
        # défait cette prémisse, et le mot du lien arme le paiement comme celui d'un bouton.
        pays = run.payment_link and "payment" not in run.covered_categories
        run.signals = write_signals(summary, intent_category)
        if pays:
            run.signals = (*run.signals, SIGNAL_PAYMENT_LINK)
        run.writes = summary.count
        run.write_detail = summary.detail
        run.places.update(places_of(summary))
        lets_leave = self._lets_leave(origin)
        watch.freeze(lets_leave)
        # Le compte rendu nomme les destinations hors de la liste ; la fenêtre ne porte que sur celles que la politique garde.
        held = summarize_writes(watch.writes, lets_leave).unlisted
        unlisted = any(destination not in run.announced_unlisted for destination in held)
        if run.covered and not unlisted and not pays:
            return

        uploaded = run.upload or {}
        found_name, found_size, found_digest = (
            (uploaded.get("file_name"), uploaded.get("file_size"), uploaded.get("file_digest")) if gesture == "upload_file" else (None, None, None)
        )

        async def make(ceiling: int | None, with_context: bool) -> ConfirmRequest:
            return ConfirmRequest(
                origin=origin.canonical if origin else "",
                tool=run.tool,
                gesture=gesture,
                element_role=role,
                element_name=name,
                form_target_origin=None,
                amounts=(),
                categories=("payment",) if pays else ("submit",),
                signals=run.signals,
                reason="armed" if pays else "write_detected",
                file_name=found_name,
                file_size=found_size,
                file_digest=found_digest,
                model_reason=run.intent,
                label=profile.label,
                ceiling=ceiling,
                writes=summary,
            )

        red_list = run.gate.get("red_list") is True or pays
        try:
            await self._submit(
                run, tab, profile, origin, ("payment",) if pays else ("submit",), red_list=pays, held=None, make_request=make, floor_window=unlisted
            )
        finally:
            run.gate["red_list"] = red_list

    async def _acknowledged(self, run: _Run, profile: Profile, origin: Origin | None, categories: Sequence[str]) -> bool:
        """Le réglage de l'opérateur est-il accusé ? Quand il ne l'est pas et que cela change la décision de ce geste, la
        fenêtre « Réglage des permissions » le demande, une fois ; refusée, sans réponse ou sans fenêtre, le serveur reste en ``manual``."""
        context = self._context
        setting, confirm = profile.permissions, profile.confirm_each_change
        if not permissions.opens_up(setting, confirm) or permissions.is_acknowledged(context.volume, setting, confirm):
            return True
        matters = any(
            permissions.decide(setting, confirm, origin, category, acknowledged=True).decision
            != permissions.decide(setting, confirm, origin, category, acknowledged=False).decision
            for category in categories
        )
        digest = permissions.digest(setting, confirm)
        if not matters or context.guard.acknowledgement_refused(digest):
            return False
        async with waiting_turn(context.guard.acknowledgement_lock):
            if permissions.is_acknowledged(context.volume, setting, confirm):
                return True
            if context.guard.acknowledgement_refused(digest):
                return False
            language = context.channel.language
            window = acknowledgement_window(permissions.open_lines(setting, confirm, language), profile.label, language)
            answer = await request_acknowledgement(context.channel, window)
            if answer is AcknowledgementAnswer.REFUSED:
                context.guard.refuse_acknowledgement(digest)
                return False
            if answer is not AcknowledgementAnswer.ACCEPTED:
                return False
            try:
                permissions.acknowledge(context.volume, setting, confirm, channel="window")
            except ToolError:
                run.notices.append(i18n.say("notice_acknowledgement_not_written"))
                return False
        context.journal.write_event("permissions_acknowledged", {"channel": "window"})
        return True

    async def _record_before(
        self, run: _Run, tab: Tab, origin_text: str, *, red_list: bool, result: str, confirmation: str
    ) -> None:
        """Écrit avant d'agir ; une action qui ne peut pas être journalisée ne part pas. Une action de la liste rouge garde
        sa preuve avant : pas de preuve, pas d'action."""
        context = self._context
        with _telling_what_reached(run):
            context.journal.write_required(
                JournalEntry(
                    operation_id=run.operation_id,
                    tool=run.tool,
                    result=result,
                    mutating=True,
                    origin=origin_text,
                    intent=run.intent,
                    red_list=red_list,
                    confirmation=confirmation,
                    origin_policy=context.profile().origin_policy,
                    file_name=(run.upload or {}).get("file_name"),
                    file_size=(run.upload or {}).get("file_size"),
                    file_digest=(run.upload or {}).get("file_digest"),
                    target_origin=(run.upload or {}).get("target_origin"),
                    signals=run.signals,
                    writes=run.writes,
                    write_detail=run.write_detail,
                    destinations=run.destinations(),
                    # La ligne « requested » garde sa forme : la décision est dite par la ligne finale, qui suit la réponse.
                    category=run.permission.get("category") if result == "decided" else None,
                    decision=run.permission.get("decision") if result == "decided" else None,
                    mode=run.permission.get("mode") if result == "decided" else None,
                    rule=run.permission.get("rule") if result == "decided" else None,
                    **_target_of_the_call(),
                )
            )
        if red_list:
            png = await self._with_gate(run, context.perception.capture_masked_png(tab))
            await self._with_gate(run, _sync(lambda: context.evidence.before(run.operation_id, png)))

    async def _ask(
        self,
        run: _Run,
        tab: Tab,
        request: ConfirmRequest,
        *,
        red_list: bool,
        lasting: bool = True,
        final: Choice | None = None,
        primary: str | None = None,
    ) -> ConfirmationDecision:
        context = self._context
        category = primary or primary_category(request)
        run.gate = {"red_list": red_list, "confirmation": "requested"}
        # Écrit avant d'agir ; une action armée qui ne peut pas être journalisée ne part pas.
        await self._record_before(run, tab, request.origin, red_list=red_list, result="requested", confirmation="requested")
        entry = context.requests.requested(category=primary_category(request), origin=request.origin, destinations=run.destinations())
        run.request_entry = entry
        run.asked = True
        fields = call_fields()
        started = time.monotonic()
        try:
            decision = await request_confirmation(context.channel, request, lasting=lasting)
        except BaseException:
            # Le client a annulé l'appel ou fermé la connexion : la fenêtre est fermée, rien n'est exécuté, le journal le dit.
            waited = _elapsed_ms(started)
            context.requests.decided(entry, "abandoned")
            fields["abandoned_journaled"] = True
            context.journal.write(
                JournalEntry(
                    operation_id=run.operation_id,
                    tool=run.tool,
                    result="abandoned",
                    mutating=True,
                    origin=request.origin,
                    intent=run.intent,
                    red_list=red_list,
                    confirmation="abandoned",
                    origin_policy=context.profile().origin_policy,
                    executed=fields.get("executed") is True,
                    wait_ms=waited,
                    **_target_of_the_call(),
                )
            )
            raise
        fields["wait_ms"] = _elapsed_ms(started)
        context.requests.decided(entry, decision)
        if decision.value not in WINDOW_GRANTS:
            run.gate = {"red_list": red_list, "confirmation": decision.value}
            raise refusal(
                decision, request=request, mark=run.mark, wait_s=context.wait_s, extra_server={"gate": run.gate_report()}, reached=run.dispatched
            )
        run.gate = {"red_list": red_list, "confirmation": decision.value}
        if final is not None:
            run.permission = _decided(category, final.decision, decision.value, final)
        return decision

    async def _require_destination(self, tab: Tab, frame: FrameInfo, ref: ElementRef, secret: credentials.Secret) -> None:
        """Refuser la saisie d'un identifiant dans un formulaire qui l'enverrait à une origine que son fichier ne nomme pas.

        Sans formulaire il n'y a rien à comparer : la garde des écritures du document tient la destination au moment où elle part."""
        for way in await self._form_ways(tab, ref):
            if way.destination not in secret.origins:
                raise credentials.mismatch(way.label, typing=True)

    async def _on_form(self, tab: Tab, ref: ElementRef, name: str, *arguments: dict[str, Any]) -> dict[str, Any]:
        """Un script constant appelé sur l'élément, en ``FORM_READ_S`` secondes au plus : une page plantée ne fait pas durer l'appel."""

        async def call() -> dict[str, Any]:
            node = await self._context.registry.resolve_object(tab, ref.backend_node_id)
            return await self._script(tab, name, object_id=node["object"]["objectId"], arguments=list(arguments) or None)

        return await asyncio.wait_for(call(), FORM_READ_S)

    async def _form_ways(self, tab: Tab, ref: ElementRef) -> tuple[_FormWay, ...]:
        """Les envois que le formulaire de l'élément peut faire, lus dans le navigateur : celui du bouton quand l'élément en est un,
        sinon celui du formulaire et de chacun de ses boutons. Vide sans formulaire ; illisible, la destination est inconnue et
        n'est jamais prise pour celle de la page."""
        try:
            found = _script_value(await self._on_form(tab, ref, "form_submission"))
        except (DialogBlocking, CdpError, ToolError, KeyError, TimeoutError):
            return (UNREADABLE_WAY,)
        if found is None:
            return ()
        ways = found.get("ways") if isinstance(found, dict) else None
        if not isinstance(ways, list) or not ways:
            return (UNREADABLE_WAY,)
        return tuple(_form_way(way) for way in ways)

    async def _sends_to_another_window(self, tab: Tab, ref: ElementRef, gesture: str) -> _FormWay | None:
        """L'envoi qui partirait vers une fenêtre neuve, sinon ``None``. Sa première requête part avant que le serveur connaisse la
        fenêtre : rien ne la retiendra, la décision se prend donc avant le geste."""
        if not (ref.is_submit_like or gesture == "enter_key"):
            return None
        return next((way for way in await self._form_ways(tab, ref) if way.writes and way.new_window), None)

    async def _seal_form(self, tab: Tab, ref: ElementRef) -> str | None:
        """Garder dans la page ce que le formulaire enverrait au moment où la fenêtre s'ouvre ; ``None`` quand la page ne répond pas."""
        try:
            return str((await self._on_form(tab, ref, "seal_form"))["result"]["objectId"])
        except (DialogBlocking, CdpError, ToolError, KeyError, TimeoutError):
            return None

    async def _require_same_form(self, tab: Tab, frame: FrameInfo, ref: ElementRef, seal: str, amounts: tuple[str, ...]) -> None:
        """L'accord vaut pour ce que la fenêtre a montré : champs cachés, destination ou montants changés depuis, le geste ne part pas."""
        try:
            same = _script_value(await asyncio.wait_for(self._script(tab, "form_unchanged", object_id=seal), FORM_READ_S)) is True
        except (DialogBlocking, CdpError, ToolError, TimeoutError):
            same = False
        if not same or (await self._form_context(tab, frame, ref))[1] != amounts:
            raise ToolError("element_stale", i18n.say("err_form_changed"), extra_server={"cause": "form_changed"})

    @staticmethod
    def _refuse_a_foreign_socket(tab: Tab, origins: frozenset[Origin]) -> None:
        """Un WebSocket déjà ouvert ne se coupe pas et ses trames ne se retiennent pas : la saisie n'a pas lieu quand il mène ailleurs."""
        for origin in tab.sockets.values():
            if origin not in origins:
                raise credentials.mismatch(origin.canonical if origin is not None else "adresse illisible", typing=True)

    async def _bind_document(self, tab: Tab, frame: FrameInfo, ref: ElementRef, origins: frozenset[Origin]) -> None:
        """Poser dans le document la politique de l'identifiant et confiner les travailleurs partagés du site ; sans l'une ou
        l'autre, la saisie n'a pas lieu."""
        try:
            if frame.origin is not None:
                await self._context.registry.confine_workers(tab, frame.origin, origins)
            bound = _script_value(await self._on_form(tab, ref, "bind_document", {"value": document_policy(origins)})) is True
        except (DialogBlocking, CdpError, ToolError, KeyError, TimeoutError):
            bound = False
        if not bound:
            raise ToolError("write_guard_unavailable", i18n.say("err_write_guard_credential"))
        self._refuse_a_foreign_socket(tab, origins)

    def _announce_unlisted(self, run: _Run, target: str | None) -> bool:
        """La destination du formulaire est-elle hors de la liste ? Si oui, la fenêtre qui part la nomme et la retient dans ``run`` :
        l'opérateur qui l'a lue n'est pas interrogé une seconde fois pour les écritures du même geste vers ce site."""
        if target is None:
            return False
        try:
            listed = self._context.origin_policy.listed(origin_of_url(target))
        except OriginError:
            listed = False
        if not listed:
            run.announced_unlisted.add(target)
        if not listed or target != run.origin:
            run.places.update(places_of(None, target, not listed))
        return not listed

    async def _form_context(self, tab: Tab, frame: FrameInfo, ref: ElementRef) -> tuple[str | None, tuple[str, ...]]:
        """Où le formulaire de l'élément envoie et les montants qu'il montre, lus maintenant dans le navigateur."""
        raw = await self._read(tab, "DOMSnapshot.captureSnapshot", LIGHT_SNAPSHOT_PARAMS)
        try:
            dom = Dom(raw)
        except ValueError:
            return None, ()
        node = dom.by_backend.get(ref.backend_node_id)
        if node is None:
            return None, ()
        form = dom.enclosing(node, "form")
        scope = form if form is not None else dom.parent(node)
        ways = await self._form_ways(tab, ref)
        target = ways[0].label if ways else None
        amounts = find_amounts(dom.text_content(scope, bounds.of("max_string_chars", FORM_TEXT_LIMIT))) if scope is not None else ()
        return target, amounts

    async def _finish(
        self, run: _Run, tab: Tab, *, mark: int | None, typed_marker: str | None = None, settle: bool = True
    ) -> ActionOutcome:
        context = self._context
        origin_after: str | None = None
        if not run.dialog_opened and context.pending_shows.get(tab.tab_id):
            await self._show_pending_frames(tab)
        if settle and not run.dialog_opened:
            started_a_load = await self._settle(run, tab)
            if started_a_load:
                await context.downloads.wait_begin(context.settle_download_start_s)
            await context.downloads.wait_finished(DOWNLOAD_FINISH_WAIT_S)
            if run.tool in ARRIVAL_TOOLS:
                await context.registry.wait_adoptions(context.settle_start_s)
                origin_after = await self._origin_after(run, tab)
        if run.gate["red_list"] and run.gate["confirmation"] in PASSED:
            try:
                png = await context.perception.capture_masked_png(tab)
                context.evidence.after(run.operation_id, png)
            except ToolError:
                run.notices.append(i18n.say("notice_after_capture_failed"))
        run.notices.extend(context.registry.drain_notices())
        run.notices.extend(context.downloads.drain_notices())
        downloads = context.downloads.drain_report()
        if any(item["state"] == IN_PROGRESS for item in downloads):
            run.notices.append(i18n.say("notice_download_in_progress"))
        server: dict[str, Any] = {
            "tab_id": tab.tab_id,
            "action": run.tool,
            "notices": run.notices,
            "dialog_open": tab.dialog is not None,
            "counters": context.pacer.counters(),
        }
        if mark is not None:
            server["mark"] = mark
        if run.focused is not None:
            server["focused"] = run.focused
        if downloads:
            server["downloads"] = server_downloads(downloads)
        if run.origin is not None:
            server["origin"] = run.origin
        if origin_after is not None:
            server["origin_before"] = run.origin
            server["origin_after"] = origin_after
        run.release_harmless()
        gate = {**run.gate, **run.write_report()}
        return ActionOutcome(server=server, typed_marker=typed_marker, gate=gate, permission=dict(run.permission), page_content=page_downloads(downloads))

    async def _origin_after(self, run: _Run, tab: Tab) -> str | None:
        """L'origine où l'onglet se trouve après le geste, seulement si elle diffère de celle d'avant ; jamais un texte de la page."""
        if run.origin is None:
            return None
        try:
            label = origin_label(await self._context.registry.main_frame_info(tab, stop_on_dialog=True))
        except (DialogBlocking, CdpError, ToolError):
            return None
        return label if label is not None and label != run.origin else None

    async def _settle(self, run: _Run, tab: Tab) -> bool:
        """Attendre un chargement que le geste a lancé, jamais un réseau calme ; dire si un chargement a commencé."""
        context = self._context
        deadline = (run.gesture_ended if run.gesture_ended is not None else time.monotonic()) + context.settle_start_s
        while not tab.loading and time.monotonic() < deadline and tab.dialog is None:
            await asyncio.sleep(0.05)
        started = tab.loading
        if started and tab.dialog is None and not tab.closed:
            if not await context.registry.wait_loaded(tab, timeout_s=context.settle_load_s):
                run.notices.append(i18n.say("notice_page_still_loading"))
        return started

    async def _with_gate(self, run: _Run, awaitable: Any) -> Any:
        """Exécuter une étape après la ligne de journal ; un refus porte l'état de la porte pour la ligne finale."""
        try:
            return await awaitable
        except ToolError as exc:
            exc.extra_server.setdefault("gate", run.gate_report())
            if run.origin is not None:
                exc.extra_server.setdefault("origin", run.origin)
            for key, value in (run.upload or {}).items():
                exc.extra_server.setdefault(key, value)
            raise

    # --- appels au navigateur -----------------------------------------------------------------

    async def _frame(self, tab: Tab) -> FrameInfo:
        try:
            return await self._context.registry.main_frame_info(tab, stop_on_dialog=True)
        except DialogBlocking:
            raise dialog_refusal() from None

    async def _read(self, tab: Tab, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            return await self._context.registry.read(tab, method, params)
        except DialogBlocking:
            raise dialog_refusal() from None

    async def _script(
        self, tab: Tab, name: str, *, object_id: str | None = None, arguments: list[dict[str, Any]] | None = None
    ) -> dict[str, Any]:
        try:
            return await self._context.registry.run_script(tab, name, object_id=object_id, arguments=arguments)
        except DialogBlocking:
            raise dialog_refusal() from None

    async def _object(self, tab: Tab, backend: int) -> str:
        try:
            resolved = await self._context.registry.resolve_object(tab, backend)
        except DialogBlocking:
            raise dialog_refusal() from None
        object_id = (resolved.get("object") or {}).get("objectId")
        if not isinstance(object_id, str):
            raise CdpError(0, "no object for the node")
        return object_id

    async def _contains(self, tab: Tab, container: int, inner: int) -> bool:
        try:
            container_object = await self._object(tab, container)
            inner_object = await self._object(tab, inner)
            result = await self._script(tab, "contains", object_id=container_object, arguments=[{"objectId": inner_object}])
        except CdpError:
            return False
        return _script_value(result) is True

    async def _projects_into(self, tab: Tab, target: int, host: int, x: int, y: int) -> bool:
        try:
            result = await self._script(
                tab,
                "projects_into",
                object_id=await self._object(tab, target),
                arguments=[{"objectId": await self._object(tab, host)}, {"value": x}, {"value": y}],
            )
        except CdpError:
            return False
        return _script_value(result) is True

    async def _focus_into(self, tab: Tab, ref: ElementRef, object_id: str, *, select: bool) -> None:
        """Donner le focus à l'élément et vérifier qu'il y est : les touches vont là où est le focus.

        Sans sélection du texte, la vérification part derrière le focus sans attendre sa réponse : une page qui réagit au focus (elle
        redessine son lien) ne laisse à la touche qu'un aller-retour, jamais trois.
        """
        try:
            if select:
                await self._read(tab, "DOM.focus", {"backendNodeId": ref.backend_node_id})
                await self._script(tab, "select_text", object_id=object_id)
                inside = await self._script(tab, "focus_inside", object_id=object_id)
            else:
                _, inside = await asyncio.gather(
                    self._read(tab, "DOM.focus", {"backendNodeId": ref.backend_node_id}),
                    self._script(tab, "focus_inside", object_id=object_id),
                )
        except CdpError:
            raise ToolError("element_stale", i18n.say("err_stale_element")) from None
        if _script_value(inside) is not True:
            raise ToolError("element_obscured", i18n.say("err_focus_moved"))

    async def _gesture(
        self,
        run: _Run,
        tab: Tab,
        calls: list[tuple[str, dict[str, Any]]],
        *,
        started: bool = False,
        hover: bool = False,
        timeout: float = DEFAULT_TIMEOUT_S,
    ) -> None:
        """Envoyer les événements d'un geste ; une boîte de dialogue qu'il ouvre l'arrête, le geste étant fait.

        ``started`` dit que des événements du même geste ont déjà été envoyés : une boîte de dialogue n'est alors
        jamais un refus, puisque le geste est en cours. ``hover`` : le déplacement du pointeur qui précède la pression ne
        compte pas comme un geste reçu par la page, qui peut encore être refusé après lui.
        """
        for number, (method, params) in enumerate(calls):
            try:
                await self._context.registry.read(tab, method, params, timeout=timeout)
                if not run.dispatched and not hover:
                    run.gesture_sent(self._context.requests)
            except DialogBlocking:
                if number == 0 and not started and not run.dialog_opened:
                    raise dialog_refusal() from None
                run.dialog_opened = True
                run.notices.append(i18n.say("notice_dialog_opened"))
                return

    def _resolve(self, frame: FrameInfo, key: str, name: str | None) -> credentials.Secret:
        if frame.origin is None:
            raise ToolError("credential_not_bound", i18n.say("err_page_without_origin"))
        return credentials.resolve(self._context.volume, frame.origin, key, name)


class _PageDriver:
    """Ce que le parcours de `save_page` demande à l'onglet : relire le document, tourner la molette, tenir le rythme."""

    SETTLE_S = 0.6
    SCROLL_POLL_S = 0.05
    SCROLL_POLLS = 40

    def __init__(self, actions: Actions, run: _Run, tab: Tab, region: str | None = None) -> None:
        self._region = region
        self._actions = actions
        self._run = run
        self._tab = tab
        self._started = False

    async def read(self) -> page_saver.Reading:
        context = self._actions._context
        try:
            document = await context.perception.read_document(self._tab, self._region)
        except ToolError as exc:
            if self._started and exc.code in ("origin_not_allowed", "page_changed_during_capture"):
                raise page_saver.PageChanged from None
            raise
        # Une région absente refuse avant le premier défilement : un fichier vide ne dirait rien de la page.
        if not self._started and document.within is not None and not document.within:
            raise ToolError("invalid_arguments", i18n.say("err_region_not_found", region=self._region))
        self._started = True
        return page_saver.Reading(
            dom=document.dom,
            origin=document.origin,
            loader_id=document.frame.loader_id,
            url=document.frame.url,
            title=document.dom.title,
            viewport=document.viewport,
            within=document.within,
        )

    async def wheel(self, dy: int) -> None:
        actions = self._actions
        # Une fenêtre derrière une autre ne répond pas à la molette, et défiler la fenêtre sans elle ne bouge pas un conteneur interne.
        if await actions._in_background(self._tab):
            self._notice(i18n.say("notice_save_page_background"))
            raise page_saver.WheelUnanswered("hidden")
        try:
            await actions._wheel(self._run, self._tab, dy)
        except ToolError as exc:
            if exc.code == "browser_unreachable":
                self._notice(i18n.say("notice_save_page_wheel"))
                state = "hidden" if await actions._in_background(self._tab) else "visible"
                raise page_saver.WheelUnanswered(state) from None
            raise
        await self._scrolled()

    async def _scrolled(self) -> None:
        """Attendre que la vue ait fini de bouger : sur une machine chargée, la molette est répondue après la relecture du document."""
        position = await self._actions._viewport(self._tab)
        for _ in range(self.SCROLL_POLLS):
            await asyncio.sleep(self.SCROLL_POLL_S)
            moved = await self._actions._viewport(self._tab)
            if moved == position:
                return
            position = moved

    def _notice(self, message: str) -> None:
        if message not in self._run.notices:
            self._run.notices.append(message)

    async def pace(self) -> None:
        await self._actions._context.pacer.pause()

    async def settle(self) -> None:
        await asyncio.sleep(self.SETTLE_S)


def _character_events(character: str) -> list[tuple[str, dict[str, Any]]]:
    """Les évènements d'un caractère tapé : une touche enfoncée avec son texte, puis relâchée ; un caractère de contrôle part en insertion."""
    if ord(character) < 32 or ord(character) == 127:
        return [("Input.insertText", {"text": character})]
    code, virtual = "", 0
    if character.isascii() and character.isalpha():
        code, virtual = "Key" + character.upper(), ord(character.upper())
    elif character.isascii() and character.isdigit():
        code, virtual = "Digit" + character, ord(character)
    elif character == " ":
        code, virtual = "Space", 32
    return [
        (
            "Input.dispatchKeyEvent",
            {"type": "keyDown", "key": character, "code": code, "text": character, "unmodifiedText": character, "windowsVirtualKeyCode": virtual},
        ),
        ("Input.dispatchKeyEvent", {"type": "keyUp", "key": character, "code": code, "windowsVirtualKeyCode": virtual}),
    ]


def _credential_reference(reference: dict[str, Any]) -> tuple[str, str | None]:
    if not isinstance(reference, dict) or set(reference) - {"key", "name"} or "key" not in reference:
        raise ToolError("credential_invalid", i18n.say("err_credential_ref_shape"))
    key = reference["key"]
    name = reference.get("name")
    if key not in credentials.KEYS:
        raise ToolError("credential_invalid", i18n.say("err_credential_key"))
    if name is not None and not isinstance(name, str):
        raise ToolError("credential_invalid", i18n.say("err_credential_name"))
    return key, name


def _script_value(result: dict[str, Any]) -> Any:
    return (result.get("result") or {}).get("value")


def _is_finite_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _elapsed_ms(started: float) -> int:
    return max(0, round((time.monotonic() - started) * 1000))


async def _sync(function: Callable[[], Any]) -> Any:
    return function()
