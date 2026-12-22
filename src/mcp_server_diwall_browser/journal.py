"""Journal d'audit : une ligne JSON par opération, à l'intérieur du volume chiffré.

Pourquoi ce module existe :
    L'opérateur a besoin de savoir après coup ce que le modèle a fait, sur quel site et avec quelle
    confirmation. Cette trace ne doit jamais contenir de secret, ne doit pas faire échouer une
    opération ordinaire quand elle ne peut pas être écrite, et doit faire échouer une opération
    irréversible quand elle ne le peut pas.
"""

from __future__ import annotations

import math
import contextvars
import datetime
import json
import logging
import os
import pwd
import re
import socket
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from . import bounds, i18n
from .credentials import Secret
from .gate import ANSWERS, EFFECTS, MAX_DESTINATIONS, MAX_WRITE_DETAIL, WRITE_SIGNALS
from .mount import SETUP_COMMAND, Volume
from .operator_profile import DEFAULT_ORIGIN_POLICY, ORIGIN_POLICIES, PERMISSION_CATEGORIES, PERMISSION_MODES
from .origin import OriginError, origin_of_url
from .output import ToolError, redact_text, sanitize_url

JOURNAL_DIR = "journal"
JOURNAL_FILE = "operations.jsonl"
INTENT_LIMIT = 500
CLIENT_FIELD_LIMIT = 64
TYPED_MARKER = "<typed>"
# "unavailable" : aucune fenêtre n'a pu être ouverte, donc l'action a été refusée ; "abandoned" : le client a annulé
# l'appel, ou fermé la connexion, pendant que la fenêtre attendait ; "rule" : un mode ou une règle de l'opérateur a décidé
# sans fenêtre ; "session" : un accord « jusqu'à l'arrêt du serveur » donné plus tôt a couvert le geste.
CONFIRMATION_STATES = frozenset(
    {"none", "requested", "granted", "granted_session", "granted_always", "denied", "cancelled", "expired", "unavailable", "abandoned", "rule", "session"}
)
# Ce que le journal dit de la décision d'un geste : la catégorie, ce qui a été décidé, le mode en vigueur et ce qui l'a donnée.
DECISIONS = frozenset({"allow", "ask", "ask_once", "deny"})
DECISION_CATEGORIES = frozenset(PERMISSION_CATEGORIES)
DECISION_MODES = frozenset(PERMISSION_MODES)
_DECISION_RULE_RE = re.compile(r"mode|confirm_each_change|unacknowledged|ceiling|unlisted_origin|rules\[[0-9]+\]")
# Les noms de touche que ``press_key`` connaît ; tout autre nom s'écrit ``other``.
KEY_NAMES = frozenset({"Enter", "Space", "Tab", "Escape", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "PageUp", "PageDown", "Home", "End"})
# Les rôles d'accessibilité qu'une ligne du journal peut nommer ; tout autre rôle s'écrit ``other``.
TARGET_ROLES = frozenset(
    {
        "button", "link", "menuitem", "menuitemcheckbox", "menuitemradio", "tab", "checkbox", "radio", "switch",
        "textbox", "searchbox", "combobox", "listbox", "option", "slider", "spinbutton", "generic", "img", "image",
        "heading", "cell", "gridcell", "row", "treeitem", "listitem", "form", "dialog", "alertdialog", "paragraph",
        "StaticText", "group", "region", "navigation", "main", "banner", "contentinfo", "complementary", "search",
    }
)
_DIGEST_RE = re.compile(r"[0-9a-f]{12}")
HANDOVERS = frozenset({"done", "declined", "timeout"})
# Une origine telle que le serveur la nomme : schéma, hôte, port ; ou le mot qui dit que l'adresse ne se lit pas. Jamais de chemin.
_ORIGIN_PATTERN = r"(?:https?://[A-Za-z0-9.\-]{1,253}(?::[0-9]{1,5})?|adresse illisible)"
_ORIGIN_RE = re.compile(_ORIGIN_PATTERN)
_WRITE_DETAIL_RE = re.compile(rf"[0-9]{{1,4}} [A-Za-z]{{1,20}} [A-Za-z]{{1,20}} {_ORIGIN_PATTERN} [a-z_]{{1,20}}(?: (?:failed|interrupted|sent(?: (?:[1-5][0-9]{{2}}|network_error))?))?")
FIELDS = (
    "ts",
    "operation_id",
    "tool",
    "origin",
    "result",
    "mutating",
    "intent",
    "gates",
    "client",
    "host",
    "user",
)

_CLIENT_CHAR_RE = re.compile(r"[^A-Za-z0-9._ -]")
_log = logging.getLogger(__name__)

ClientInfo = tuple[str | None, str | None]


class CallFields(dict[str, Any]):
    """Ce que l'action d'un appel ajoute à sa ligne finale : la touche, le rôle et le condensat de la cible, la décision
    d'une fenêtre (``executed``, ``wait_ms``). Jamais un texte de page."""


# Posé par le serveur pour la durée d'un appel ; hors d'un appel, ``call_fields`` rend un dictionnaire jeté.
CALL_FIELDS: contextvars.ContextVar[CallFields | None] = contextvars.ContextVar("diwall_call_fields", default=None)


def call_fields() -> CallFields:
    fields = CALL_FIELDS.get()
    return fields if fields is not None else CallFields()


@dataclass(frozen=True)
class JournalEntry:
    """Ce qu'un outil rapporte d'une opération ; le journal ajoute le reste."""

    operation_id: str
    tool: str
    result: str
    mutating: bool
    origin: str | None = None
    intent: str | Secret = ""
    red_list: bool = False
    confirmation: str = "none"
    origin_policy: str = DEFAULT_ORIGIN_POLICY
    # Ce que le refus a rencontré (balise ou type de pseudo-élément) : du texte court, jamais le contenu de la page.
    touched: Mapping[str, str | None] | None = None
    # L'origine où l'onglet est arrivé quand le geste l'a changée.
    origin_after: str | None = None
    # Le fichier d'un ``upload_file`` : nom réduit à des caractères sûrs, taille, douze premiers caractères de
    # l'empreinte, origine où le formulaire envoie ; jamais le contenu.
    file_name: str | None = None
    file_size: int | None = None
    file_digest: str | None = None
    target_origin: str | None = None
    # Le fichier d'un ``save_page`` : octets, nombre de tours et complétude ; jamais un texte de la page.
    page_bytes: int | None = None
    page_turns: int | None = None
    page_complete: bool | None = None
    # Après une fenêtre : le geste est-il parti, et combien de millisecondes la fenêtre a-t-elle attendu.
    executed: bool | None = None
    # Ce que le geste a fait partir, parmi ``gate.EFFECTS`` ; absent quand le geste n'a rien atteint de la page.
    effect: str | None = None
    # Ce que le site a répondu aux écritures parties, parmi ``gate.ANSWERS`` ; présent avec ``effect``.
    answer: str | None = None
    wait_ms: int | None = None
    # Comment une remise à la personne s'est terminée, parmi ``HANDOVERS`` ; jamais ce qu'elle a saisi.
    handover: str | None = None
    # Pour un clic et une touche : le nom de la touche, le rôle de la cible et les douze premiers caractères
    # hexadécimaux du SHA-256 de son nom accessible, jamais le nom.
    key: str | None = None
    target_role: str | None = None
    target_digest: str | None = None
    # Un geste sans repère, sur l'élément qui a le focus ; une saisie par touches (jamais le texte).
    at_focus: bool | None = None
    typing: str | None = None
    # La décision des permissions pour un geste soumis à décision : catégorie, décision, mode en vigueur, règle qui l'a donnée.
    category: str | None = None
    decision: str | None = None
    mode: str | None = None
    rule: str | None = None
    # Ce que les écritures d'un geste ont laissé : les signaux (liste fermée) et leur nombre.
    signals: tuple[str, ...] = ()
    writes: int | None = None
    # Une ligne par groupe d'écritures retenues : nombre, méthode, type, origine de destination et raison ; jamais l'adresse entière ni le corps.
    write_detail: tuple[str, ...] = ()
    # Les origines où le geste envoie : celles que la liste n'admet pas, celles qu'elle admet, et le nombre des autres.
    destinations: dict[str, Any] | None = None


class Journal:
    def __init__(self, volume: Volume, client_info_provider: Callable[[], ClientInfo | None]) -> None:
        self._volume = volume
        self._client_info_provider = client_info_provider
        self._not_journaled = 0
        self._warned = False

    @property
    def operations_not_journaled(self) -> int:
        return self._not_journaled

    def write(self, entry: JournalEntry) -> bool:
        """Ajouter l'entrée ; en cas d'échec, le compter et avertir une fois, sans jamais lever."""
        line = self._line(entry)
        try:
            self._append(line)
        except Exception as exc:  # noqa: BLE001 - une opération ordinaire ne doit pas échouer ici
            self._record_failure(exc)
            return False
        return True

    def write_event(self, event: str, changes: Mapping[str, Any]) -> bool:
        """Ajouter une ligne d'événement du serveur, qui n'est l'appel d'aucun outil ; ``changes`` n'est que du texte.

        Même discipline que ``write`` : l'échec est compté, dit une fois, jamais levé.
        """
        name, version = self._client_info()
        record = {
            "ts": _text(datetime.datetime.now().astimezone().isoformat(timespec="milliseconds")),
            "event": _text(event),
            "changes": _plain_text(changes),
            "client": {"name": _text(name), "version": _text(version)},
            "host": _text(socket.gethostname()),
            "user": _text(_user_name()),
        }
        try:
            self._append((json.dumps(record, ensure_ascii=True, separators=(",", ":")) + "\n").encode("ascii"))
        except Exception as exc:  # noqa: BLE001 - une ligne d'événement ne doit jamais faire échouer un appel
            self._record_failure(exc)
            return False
        return True

    def write_required(self, entry: JournalEntry) -> None:
        """Ajouter l'entrée ou refuser : employé avant une action irréversible."""
        line = self._line(entry)
        try:
            self._append(line)
        except ToolError as exc:
            self._record_failure(exc)
            raise
        except Exception as exc:  # noqa: BLE001
            self._record_failure(exc)
            raise ToolError(
                "journal_unavailable",
                i18n.say("err_journal_refused"),
                extra_server={"next_command": f"{SETUP_COMMAND} check"},
            ) from None

    def probe(self) -> None:
        """Lever le refus qu'une écriture rencontrerait, sans rien écrire : le dossier, le fichier et le montage sont contrôlés."""
        try:
            self._volume.ensure_dir(JOURNAL_DIR)
            os.close(self._volume.open_append(JOURNAL_DIR, JOURNAL_FILE))
        except ToolError:
            raise
        except Exception:  # noqa: BLE001
            raise ToolError("journal_unavailable", i18n.say("err_journal_unwritable")) from None

    def _record_failure(self, exc: BaseException) -> None:
        self._not_journaled += 1
        if not self._warned:
            self._warned = True
            _log.warning("audit journal unavailable (%s); operations are not journaled", type(exc).__name__)

    def _append(self, line: bytes) -> None:
        self._volume.ensure_dir(JOURNAL_DIR)
        fd = self._volume.open_append(JOURNAL_DIR, JOURNAL_FILE)
        try:
            written = os.write(fd, line)
        finally:
            os.close(fd)
        if written != len(line):
            raise OSError("short write to the audit journal")

    def _line(self, entry: JournalEntry) -> bytes:
        if entry.confirmation not in CONFIRMATION_STATES:
            raise ValueError("unknown confirmation state")
        if entry.origin_policy not in ORIGIN_POLICIES:
            raise ValueError("unknown origin policy")
        if not isinstance(entry.mutating, bool) or not isinstance(entry.red_list, bool):
            raise ValueError("mutating and red_list are booleans")
        name, version = self._client_info()
        record = {
            "ts": _text(datetime.datetime.now().astimezone().isoformat(timespec="milliseconds")),
            "operation_id": _text(entry.operation_id),
            "tool": _text(entry.tool),
            "origin": None if entry.origin is None else _origin_text(entry.origin),
            "result": _text(entry.result),
            "mutating": entry.mutating,
            "intent": _text(entry.intent)[: bounds.of("max_intent_chars", INTENT_LIMIT)],
            "gates": {"red_list": entry.red_list, "confirmation": entry.confirmation, "origin_policy": entry.origin_policy},
            "client": {"name": _text(name), "version": _text(version)},
            "host": _text(socket.gethostname()),
            "user": _text(_user_name()),
        }
        if entry.origin_after is not None:
            record["origin_after"] = _origin_text(entry.origin_after)
        if entry.file_name is not None:
            record["file_name"] = _text(entry.file_name)
            record["file_size"] = entry.file_size if isinstance(entry.file_size, int) and not isinstance(entry.file_size, bool) else 0
            record["file_digest"] = _text(entry.file_digest or "")[:12]
            if entry.target_origin is not None:
                record["target_origin"] = _origin_text(entry.target_origin)
        if isinstance(entry.page_bytes, int) and not isinstance(entry.page_bytes, bool):
            record["page_bytes"] = entry.page_bytes
            if isinstance(entry.page_turns, int) and not isinstance(entry.page_turns, bool):
                record["page_turns"] = entry.page_turns
            if entry.page_complete is not None:
                record["page_complete"] = entry.page_complete is True
        if entry.executed is not None:
            record["executed"] = entry.executed is True
        if entry.effect in EFFECTS:
            record["effect"] = entry.effect
        if entry.answer in ANSWERS:
            record["answer"] = entry.answer
        if isinstance(entry.wait_ms, int) and not isinstance(entry.wait_ms, bool) and entry.wait_ms >= 0:
            record["wait_ms"] = entry.wait_ms
        if entry.handover in HANDOVERS:
            record["handover"] = entry.handover
        if entry.key is not None:
            record["key"] = entry.key if entry.key in KEY_NAMES else "other"
        if entry.target_role is not None:
            record["target_role"] = entry.target_role if entry.target_role in TARGET_ROLES else "other"
        if isinstance(entry.target_digest, str) and _DIGEST_RE.fullmatch(entry.target_digest):
            record["target_digest"] = entry.target_digest
        if entry.at_focus is True:
            record["at_focus"] = True
        if entry.typing == "keys":
            record["typing"] = "keys"
        for name, allowed in (("category", DECISION_CATEGORIES), ("decision", DECISIONS), ("mode", DECISION_MODES)):
            value = getattr(entry, name)
            if value in allowed:
                record["gates"][name] = value
        if isinstance(entry.rule, str) and _DECISION_RULE_RE.fullmatch(entry.rule):
            record["gates"]["rule"] = entry.rule
        signals = [signal for signal in WRITE_SIGNALS if signal in entry.signals]
        if signals:
            record["gates"]["signals"] = signals
        if isinstance(entry.writes, int) and not isinstance(entry.writes, bool) and entry.writes >= 0 and signals:
            record["gates"]["writes"] = entry.writes
            detail = [line for line in entry.write_detail if _WRITE_DETAIL_RE.fullmatch(line)][: bounds.of("max_listed_write_groups", MAX_WRITE_DETAIL)]
            if detail:
                record["gates"]["write_detail"] = detail
        destinations = _destinations(entry.destinations)
        if destinations is not None:
            record["gates"]["destinations"] = destinations
        if entry.touched:
            record["touched"] = _plain_text({key: value for key, value in entry.touched.items() if value is not None})
        return (json.dumps(record, ensure_ascii=True, separators=(",", ":")) + "\n").encode("ascii")

    def _client_info(self) -> tuple[str, str]:
        try:
            info = self._client_info_provider()
        except Exception:  # noqa: BLE001 - l'identité du client n'est qu'informative
            info = None
        name, version = info if info else (None, None)
        return _client_field(name), _client_field(version)


def _destinations(value: object) -> dict[str, Any] | None:
    """Les destinations d'un geste telles que le journal les garde : des origines de la forme que le serveur nomme, au plus
    ``MAX_DESTINATIONS``, et le nombre des autres ; une valeur hors de cette forme n'est pas écrite."""
    if not isinstance(value, dict):
        return None
    kept: dict[str, Any] = {}
    for name in ("unlisted", "listed"):
        found = value.get(name)
        if not isinstance(found, list | tuple):
            return None
        kept[name] = [item for item in found if isinstance(item, str) and _ORIGIN_RE.fullmatch(item)][: bounds.of("max_listed_destinations", MAX_DESTINATIONS)]
    if len(kept["unlisted"]) + len(kept["listed"]) > (bounds.of("max_listed_destinations", MAX_DESTINATIONS) or math.inf):
        kept["listed"] = kept["listed"][: MAX_DESTINATIONS - len(kept["unlisted"])]
    more = value.get("more")
    kept["more"] = more if isinstance(more, int) and not isinstance(more, bool) and 0 <= more <= 1_000_000 else 0
    return kept


def _text(value: object) -> str:
    # Un identifiant résolu n'est jamais écrit que sous la forme de son marqueur.
    if isinstance(value, Secret):
        return repr(value)
    if not isinstance(value, str):
        raise ValueError("journal text fields are strings")
    return redact_text(value)


def _plain_text(value: Any) -> Any:
    """Les chaînes d'une structure de dictionnaires et de listes, chacune par la neutralisation du journal."""
    if isinstance(value, Mapping):
        return {_text(key): _plain_text(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [_plain_text(item) for item in value]
    return _text(value)


def _origin_text(value: str) -> str:
    # Nettoyer d'abord retire les informations d'utilisateur, si bien qu'une adresse qui n'avait échoué que
    # là-dessus se réduit tout de même à son origine.
    cleaned = sanitize_url(value, for_journal=True)
    try:
        return _text(origin_of_url(cleaned).canonical)
    except OriginError:
        return _text(cleaned)


def _client_field(value: object) -> str:
    if not isinstance(value, str):
        return "unknown"
    cleaned = _CLIENT_CHAR_RE.sub("", value)[: bounds.unless_open("max_intent_chars", CLIENT_FIELD_LIMIT)].strip()
    return cleaned or "unknown"


def _user_name() -> str:
    euid = os.geteuid()
    try:
        return pwd.getpwuid(euid).pw_name
    except KeyError:
        return str(euid)
