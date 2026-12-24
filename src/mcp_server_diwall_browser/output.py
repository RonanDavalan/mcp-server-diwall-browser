"""Point de sortie unique de tout ce que le serveur rend, journalise ou imprime.

Pourquoi ce module existe :
    Tout ce qui quitte le serveur atteint le fournisseur du modèle ou un fichier de journal. Une
    protection écrite par outil ou par chemin de sortie est oubliée au suivant : la rédaction, le
    nettoyage des URL, les bornes de longueur et l'enveloppe du résultat sont donc appliqués ici,
    à chaque valeur, par une seule fonction.
"""

from __future__ import annotations

import asyncio
import base64
import codecs
import contextvars
import functools
import json
import logging
import os
import re
import sys
import threading
import unicodedata
import urllib.parse
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from . import bounds
from . import i18n, origin as _origin
from .confusables import fold

REDACTED = "<redacted>"
INVALID_URL = "<invalid-url>"
TRUNCATION_MARK = "…"
SERVER_STRING_LIMIT = 2000
PAGE_STRING_LIMIT = 4000

# Marqueurs que ce module ou ses appelants écrivent à la place d'une valeur. Ils sont reconnus en entier
# pour que rédiger un texte deux fois ne les grignote pas quand un secret enregistré est un seul
# caractère qu'on trouve dans un marqueur.
_MARKERS = (
    REDACTED,
    INVALID_URL,
    "<secret:username>",
    "<secret:password>",
    "<typed>",
)

ERROR_CODES = frozenset(
    {
        "gesture_in_progress",
        "gesture_already_executed",
        "tab_handed_over",
        "handover_unavailable",
        "not_configured",
        "profile_invalid",
        "redlist_in_profile",
        "profile_dir_is_default",
        "debug_endpoint_not_loopback",
        "debug_endpoint_other_account",
        "debug_endpoint_undetermined",
        "browser_unreachable",
        "encrypted_dir_closed",
        "encrypted_dir_undetermined",
        "mount_not_gocryptfs",
        "mount_unreadable",
        "project_root_missing",
        "volume_path_refused",
        "origin_not_allowed",
        "forbidden_scheme",
        "tab_not_owned",
        "navigation_failed",
        "snapshot_stale",
        "element_stale",
        "element_obscured",
        "unsupported_element",
        "option_not_found",
        "page_changed_during_capture",
        "capture_unavailable",
        "sensitive_value_refused",
        "credential_not_bound",
        "credential_ambiguous",
        "credential_invalid",
        "credential_origin_mismatch",
        "redlist_refused",
        "confirmation_denied",
        "confirmation_cancelled",
        "confirmation_expired",
        "confirmation_unavailable",
        "permission_denied",
        "upload_file_refused",
        "limit_reached",
        "journal_unavailable",
        "write_guard_unavailable",
        "wait_timeout",
        "invalid_arguments",
        "internal_error",
    }
)

SENSITIVE_QUERY_WORDS = (
    "token",
    "code",
    "state",
    "key",
    "secret",
    "session",
    "auth",
    "password",
    "passwd",
    "pwd",
    "otp",
    "jwt",
    "signature",
    "credential",
    "bearer",
    "apikey",
    "api_key",
)

# Des noms qui portent couramment un secret, comparés au nom entier du paramètre et non en sous-chaîne : ``sig`` rédigerait ``design``,
# ``hash`` rédigerait ``hashtag``. Le nom est lu décodé, sans espace de bord et sans casse.
SENSITIVE_QUERY_NAMES = frozenset({"sig", "ticket", "sid", "nonce", "hash", "magic", "login_hint", "id_token", "sessid"})

_ENVELOPE_KEYS = frozenset({"ok", "server", "page_content"})

_log = logging.getLogger(__name__)


# --- Registre des secrets résolus -----------------------------------------------


# Un secret plus court que cela n'est cherché que sous ses formes exactes : retrouvé à travers les espaces de n'importe quel texte,
# un identifiant de quelques lettres rédigerait des mots ordinaires (« reuse research » porte « user »).
TRANSFORMED_MIN_LENGTH = 8


def _squash(text: str) -> str:
    """Le texte sans espaces ni caractères de format ou de contrôle, la casse repliée : ce que la page ne contrôle pas d'une recopie."""
    return "".join(char.casefold() for char in text if not char.isspace() and unicodedata.category(char) not in ("Cc", "Cf"))


def _transformed_forms(value: str) -> set[str]:
    """Les formes sous lesquelles une page recopie un secret qu'elle a lu : entrecoupée, à l'envers, en majuscules, encodée en
    base64, en hexadécimal ou en rot13. Chacune est écrite repliée comme le texte qu'on y cherche."""
    raw = value.encode("utf-8", "replace")
    forms = {value, value[::-1], codecs.encode(value, "rot13")}
    for variant in (base64.b64encode(raw), base64.urlsafe_b64encode(raw)):
        text = variant.decode("ascii")
        forms.update({text, text.rstrip("=")})
    forms.add(raw.hex())
    return {squashed for squashed in map(_squash, forms) if squashed}


class _SecretRegistry:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._values: set[str] = set()
        self._pattern: re.Pattern[str] | None = None
        self._transformed: set[str] = set()
        self._transformed_pattern: re.Pattern[str] | None = None

    def add(self, value: str) -> None:
        if not isinstance(value, str):
            raise TypeError("a secret must be a string")
        if value == "":
            return
        forms = {value, urllib.parse.quote(value, safe=""), json.dumps(value)[1:-1]}
        transformed = _transformed_forms(value) if len(value) >= TRANSFORMED_MIN_LENGTH else set()
        with self._lock:
            if forms <= self._values and transformed <= self._transformed:
                return
            self._values |= forms
            self._transformed |= transformed
            # Le plus long d'abord : à chaque position la valeur enregistrée la plus longue l'emporte, si bien
            # qu'un secret court ne laisse jamais la fin d'un long.
            alternatives = sorted(self._values | set(_MARKERS), key=len, reverse=True)
            self._pattern = re.compile("|".join(re.escape(a) for a in alternatives))
            if self._transformed:
                self._transformed_pattern = re.compile("|".join(re.escape(a) for a in sorted(self._transformed, key=len, reverse=True)))

    def _has_values(self) -> bool:
        with self._lock:
            return self._pattern is not None

    def redact(self, text: str) -> str:
        with self._lock:
            pattern, transformed = self._pattern, self._transformed_pattern
        if pattern is None:
            return text
        text = pattern.sub(_replace_match, text)
        if transformed is None:
            return text
        return _redact_transformed(text, transformed, pattern)


def _redact_transformed(text: str, transformed: re.Pattern[str], pattern: re.Pattern[str]) -> str:
    """Rédiger les recopies transformées d'un secret : le texte est replié (sans espaces ni caractères de format, casse repliée),
    la recopie y est cherchée, et c'est l'étendue qu'elle couvrait dans le texte d'origine qui est remplacée, entrecoupures comprises.
    Les marqueurs déjà écrits ne sont jamais relus."""
    pieces: list[str] = []
    for part in re.split("(" + "|".join(re.escape(marker) for marker in _MARKERS) + ")", text):
        if part in _MARKERS or not part:
            pieces.append(part)
            continue
        folded: list[str] = []
        origin: list[int] = []
        for index, char in enumerate(part):
            if char.isspace() or unicodedata.category(char) in ("Cc", "Cf"):
                continue
            low = char.casefold()
            folded.append(low)
            origin.extend([index] * len(low))
        joined = "".join(folded)
        spans = [(origin[match.start()], origin[match.end() - 1] + 1) for match in transformed.finditer(joined)]
        if not spans:
            pieces.append(part)
            continue
        cursor = 0
        for start, end in spans:
            if start < cursor:
                continue
            pieces.append(part[cursor:start])
            pieces.append(REDACTED)
            cursor = end
        pieces.append(part[cursor:])
    return "".join(pieces)


def _replace_match(match: re.Match[str]) -> str:
    found = match.group(0)
    return found if found in _MARKERS else REDACTED


_registry = _SecretRegistry()


def register_secret(value: str) -> None:
    """Retenir un secret résolu pour qu'il soit rédigé de chaque sortie."""
    _registry.add(value)


def redaction_active() -> bool:
    """Vrai quand au moins une valeur est enregistrée : sans elle, aucune lecture de la page n'a de raison de chercher une recopie."""
    return _registry._has_values()


def needs_redaction(text: str) -> bool:
    """Vrai quand le texte porte un secret enregistré, sous l'une de ses formes ; la valeur n'en sort pas."""
    return _registry.redact(text) != text


def redact_text(text: str) -> str:
    """Remplacer chaque secret enregistré, sous toutes ses formes enregistrées, par un marqueur."""
    return _registry.redact(text)


# --- Nettoyage des URL ----------------------------------------------------------


def sanitize_url(url: str, *, for_journal: bool = False) -> str:
    """Retirer d'une adresse ce qui peut porter un secret.

    Pour le modèle : retirer les informations d'utilisateur, rédiger la valeur des paramètres de requête
    dont le nom évoque un secret (le nom est gardé), rédiger un fragment non vide.
    Pour le journal : garder seulement schéma, hôte, port et chemin.
    """
    try:
        parts = _origin.split_url(url)
    except _origin.OriginError:
        return INVALID_URL
    if parts.scheme in _origin.DEFAULT_PORTS and not parts.has_authority:
        return INVALID_URL

    if parts.has_authority:
        head = f"{parts.scheme}://{parts.hostport}{parts.path}"
    elif for_journal:
        # Les adresses opaques (data:, javascript:) portent du contenu dans leur chemin.
        head = f"{parts.scheme}:{parts.path}" if parts.scheme == "about" else f"{parts.scheme}:"
    else:
        head = f"{parts.scheme}:{parts.path}"
    if for_journal:
        return head

    result = head
    if parts.query is not None:
        result += "?" + _sanitize_query(parts.query)
    if parts.fragment is not None:
        result += "#" + (REDACTED if parts.fragment else "")
    return result


# Une adresse portée par un paramètre (« next=… ») se nettoie comme l'adresse elle-même ; au-delà, elle est rédigée entière.
_NESTED_ADDRESSES = 3


def _sanitize_query(query: str, depth: int = 0) -> str:
    pieces = []
    for piece in query.split("&"):
        name, eq, value = piece.partition("=")
        decoded = fold(urllib.parse.unquote(name))
        if eq and (any(word in decoded for word in SENSITIVE_QUERY_WORDS) or decoded.strip() in SENSITIVE_QUERY_NAMES):
            pieces.append(f"{name}={REDACTED}")
        else:
            pieces.append(f"{name}={_sanitize_nested(value, depth)}" if eq else piece)
    return "&".join(pieces)


def _sanitize_nested(value: str, depth: int) -> str:
    """La valeur d'un paramètre, telle quelle, sauf quand l'adresse qu'elle porte cache un secret dans sa requête ou son fragment.

    Chaque encodage se défait à son tour : une adresse encodée deux fois se lit au second. Le fragment se sépare avant la
    requête, comme dans un navigateur : un « ? » placé après un « # » est dans le fragment.
    """
    decoded = urllib.parse.unquote(value)
    if decoded == value and "?" not in value and "#" not in value:
        return value
    if depth >= _NESTED_ADDRESSES:
        return REDACTED
    body, hash_mark, tail = decoded.partition("#")
    head, mark, query = body.partition("?")
    cleaned = _sanitize_nested(head, depth + 1)
    if mark:
        cleaned += "?" + _sanitize_query(query, depth + 1)
    fields = "&".join(tail.split("?"))
    if tail and (mark or "/" in head or _sanitize_query(fields, depth + 1) != fields):
        cleaned += f"#{REDACTED}"
    else:
        cleaned += hash_mark + tail
    if cleaned == decoded:
        return value
    return REDACTED.join(urllib.parse.quote(part, safe="") for part in cleaned.split(REDACTED))


# --- Erreurs et sorties d'outils ------------------------------------------------


class ToolError(Exception):
    """Un refus prévu, rapporté à l'opérateur avec un code stable."""

    def __init__(
        self,
        code: str,
        message: str = "",
        *,
        action_expected: str | None = None,
        extra_server: dict[str, Any] | None = None,
        error_fields: dict[str, Any] | None = None,
        page_content: dict[str, Any] | None = None,
    ) -> None:
        if code not in ERROR_CODES:
            raise ValueError(f"unknown error code: {code!r}")
        super().__init__(code)
        self.code = code
        self.message = message
        self.action_expected = action_expected
        self.extra_server = dict(extra_server or {})
        # Champs ajoutés au bloc ``server.error`` lui-même, à côté du code et du message.
        self.error_fields = dict(error_fields or {})
        # Ce que la page a écrit et que le refus montre (les options d'une liste) : jamais dans ``server``.
        self.page_content = None if page_content is None else dict(page_content)


@dataclass
class ToolOutput:
    server: dict[str, Any] = field(default_factory=dict)
    page_content: dict[str, Any] | None = None
    image_png: bytes | None = None


class EnvelopeError(Exception):
    """Un outil a construit un résultat que le point de sortie n'accepte pas (erreur de programmation)."""


def finalize(envelope: dict[str, Any]) -> dict[str, Any]:
    """Contrôler la forme de l'enveloppe, puis nettoyer chaque valeur qu'elle contient."""
    if not isinstance(envelope, dict) or set(envelope) != _ENVELOPE_KEYS:
        raise EnvelopeError("envelope keys must be exactly ok, server, page_content")
    if not isinstance(envelope["ok"], bool):
        raise EnvelopeError("ok must be a boolean")
    if not isinstance(envelope["server"], dict):
        raise EnvelopeError("server must be an object")
    page = envelope["page_content"]
    if page is not None and not isinstance(page, dict):
        raise EnvelopeError("page_content must be an object or null")
    return {
        "ok": envelope["ok"],
        "server": _clean(envelope["server"], page=False, url_key=False),
        "page_content": None if page is None else _clean(page, page=True, url_key=False),
    }


# La commande de l'assistant ; ``mount`` la reprend d'ici.
SETUP_COMMAND = "mcp-server-diwall-browser-setup"

# L'affectation qui désigne le profil de ce serveur, à écrire devant toute commande de l'assistant qu'il propose ; vide pour le profil standard.
_profile_prefix = ""


def designate_profile(prefix: str) -> None:
    """Retenir de quel profil parlent les commandes proposées : sans lui, le shell d'un modèle agit sur le profil standard."""
    global _profile_prefix
    _profile_prefix = prefix


def name_profile(text: str, prefix: str) -> str:
    """``text`` où chaque commande de l'assistant porte ``prefix``, l'affectation qui désigne le profil."""
    return f"{prefix}{SETUP_COMMAND} ".join(text.split(f"{SETUP_COMMAND} ")) if prefix else text


def _clean(value: Any, *, page: bool, url_key: bool) -> Any:
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return _clean_string(value, page=page, url_key=url_key)
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise EnvelopeError("object keys must be strings")
            is_url = key == "url" or key.endswith("_url")
            cleaned[_clean_string(key, page=page, url_key=False)] = _clean(
                item, page=page, url_key=is_url
            )
        return cleaned
    if isinstance(value, (list, tuple)):
        return [_clean(item, page=page, url_key=url_key) for item in value]
    # Tout autre serait sérialisé par str(), dont cette fonction ne peut pas répondre.
    raise EnvelopeError(f"unsupported value type in envelope: {type(value).__name__}")


def _clean_string(text: str, *, page: bool, url_key: bool) -> str:
    if url_key:
        text = sanitize_url(text)
    if not page:
        text = name_profile(text, _profile_prefix)
    # Rédiger avant et après le retrait des caractères de contrôle : un secret peut en être coupé, ou en
    # contenir un.
    text = redact_text(text)
    text = _strip_controls(text, keep_newlines=page)
    text = redact_text(text)
    limit = bounds.of("max_string_chars", PAGE_STRING_LIMIT) if page else bounds.of("max_server_string_chars", SERVER_STRING_LIMIT)
    if limit and len(text) > limit:
        text = text[: limit - 1] + TRUNCATION_MARK
    return text


def bounded_text(text: object, limit: int | None) -> str:
    """Texte de page rendu montrable : caractères de contrôle et de format retirés, espaces réduites,
    longueur bornée. Tout sauf une chaîne donne ``""``.

    Les caractères de format partent aussi : des surcharges bidirectionnelles peuvent faire lire un
    texte autrement que ce qu'il contient.
    """
    if not isinstance(text, str):
        return ""
    kept = []
    for char in text:
        if char.isspace():
            kept.append(" ")
        elif unicodedata.category(char) not in ("Cc", "Cf"):
            kept.append(char)
    collapsed = " ".join("".join(kept).split())
    if limit and len(collapsed) > limit:
        collapsed = collapsed[: limit - 1] + TRUNCATION_MARK
    return collapsed


def _strip_controls(text: str, *, keep_newlines: bool) -> str:
    kept = []
    for char in text:
        if unicodedata.category(char) == "Cc" and not (keep_newlines and char in "\n\t"):
            continue
        kept.append(char)
    return "".join(kept)


def new_operation_id() -> str:
    return os.urandom(16).hex()


_current_operation_id: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "operation_id", default=None
)


def current_operation_id() -> str | None:
    """Identifiant de l'appel d'outil en cours d'exécution, pour les entrées de journal."""
    return _current_operation_id.get()


ToolResult = tuple[dict[str, Any], bytes | None]

# Posé par le serveur pour la durée d'un appel : appelé avec le nom de l'outil et l'identifiant de l'opération avant que
# l'outil agisse ou lise ; un refus qu'il lève sort comme celui de l'outil, et l'outil ne part pas.
BEFORE_CALL: contextvars.ContextVar[Callable[[str, str], None] | None] = contextvars.ContextVar("before_call", default=None)


class Abandonment:
    """Le client a-t-il abandonné l'appel ? Les tâches nées de l'appel partagent cet objet, et le lisent avant d'agir."""

    abandoned = False


CURRENT_CALL: contextvars.ContextVar[Abandonment | None] = contextvars.ContextVar("current_call", default=None)


def refuse_if_abandoned() -> None:
    """Arrêter ici un appel abandonné qu'une attente aurait laissé continuer : il n'agit plus et n'ouvre plus de fenêtre."""
    call = CURRENT_CALL.get()
    if call is not None and call.abandoned:
        raise asyncio.CancelledError


EXIT_POINT_ATTRIBUTE = "output_tool_name"


def tool(name: str) -> Callable[[Callable[..., Awaitable[ToolOutput]]], Callable[..., Awaitable[ToolResult]]]:
    """Envelopper une coroutine d'outil pour que son résultat quitte toujours par finalize.

    L'enveloppe porte le nom de l'outil, pour que le serveur puisse vérifier que chaque outil qu'il
    enregistre passe par ici.
    """

    def decorate(func: Callable[..., Awaitable[ToolOutput]]) -> Callable[..., Awaitable[ToolResult]]:
        @functools.wraps(func)
        async def wrapper(*args: Any, **kwargs: Any) -> ToolResult:
            operation_id = new_operation_id()
            token = _current_operation_id.set(operation_id)
            try:
                return await _run(func, name, operation_id, args, kwargs)
            finally:
                _current_operation_id.reset(token)

        setattr(wrapper, EXIT_POINT_ATTRIBUTE, name)
        return wrapper

    return decorate


async def _run(
    func: Callable[..., Awaitable[ToolOutput]],
    name: str,
    operation_id: str,
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
) -> ToolResult:
    image: bytes | None = None
    try:
        before = BEFORE_CALL.get()
        if before is not None:
            before(name, operation_id)
        result = await func(*args, **kwargs)
        if not isinstance(result, ToolOutput):
            raise EnvelopeError("a tool must return a ToolOutput")
        envelope = {
            "ok": True,
            "server": {"notices": [], **result.server, "operation_id": operation_id, "tool": name},
            "page_content": result.page_content,
        }
        image = result.image_png
    except ToolError as exc:
        error: dict[str, Any] = {"code": exc.code, "message": exc.message}
        if exc.action_expected:
            error["action_expected"] = exc.action_expected
        error.update(exc.error_fields)
        envelope = {
            "ok": False,
            "server": {
                "notices": [],
                **exc.extra_server,
                "operation_id": operation_id,
                "tool": name,
                "error": error,
            },
            "page_content": exc.page_content,
        }
    except Exception as exc:  # noqa: BLE001 - tout échec doit sortir sous forme d'enveloppe
        # Seuls le nom du type et, pour une erreur du protocole, son code sont journalisés : le texte de
        # l'exception et la pile peuvent contenir des données de page ou un secret jamais enregistré.
        _log.error("tool %s failed with %s", name, _failure_label(exc))
        envelope = _internal_error(name, operation_id)
    try:
        return finalize(envelope), image
    except Exception as exc:  # noqa: BLE001
        _log.error("tool %s produced an invalid result: %s", name, type(exc).__name__)
        return finalize(_internal_error(name, operation_id)), None


def failed_call(name: str, operation_id: str, exc: Exception) -> dict[str, Any]:
    """L'enveloppe d'un appel qu'une panne a arrêté hors du corps de l'outil ; le journal d'exploitation n'en garde que le type."""
    _log.error("tool %s failed with %s", name, _failure_label(exc))
    return finalize(_internal_error(name, operation_id))


def _failure_label(exc: Exception) -> str:
    """Le nom du type de l'exception, suivi du code numérique d'une erreur du protocole."""
    # Importé ici : le client du protocole importe ce module.
    from .cdp import CdpError

    if isinstance(exc, CdpError):
        return f"{type(exc).__name__} (code {exc.code})"
    return type(exc).__name__


def _internal_error(name: str, operation_id: str) -> dict[str, Any]:
    return {
        "ok": False,
        "server": {
            "notices": [],
            "operation_id": operation_id,
            "tool": name,
            "error": {"code": "internal_error", "message": i18n.say("err_internal")},
        },
        "page_content": None,
    }


# --- Journal d'exploitation -----------------------------------------------------


class RedactingFilter(logging.Filter):
    """Faire passer chaque message de journal formaté, et tout texte d'exception, par la rédaction."""

    _exception_formatter = logging.Formatter()

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact_text(record.getMessage())
        record.args = None
        if record.exc_info:
            text = self._exception_formatter.formatException(record.exc_info)
            record.exc_text = redact_text(text)
        elif record.exc_text:
            record.exc_text = redact_text(record.exc_text)
        if record.stack_info:
            record.stack_info = redact_text(record.stack_info)
        return True


_HANDLER_NAME = "mcp_server_diwall_browser.stderr"


def configure_logging(level: int = logging.INFO) -> logging.Handler:
    """Envoyer le journal d'exploitation sur la sortie d'erreur seulement, par la rédaction.

    La sortie standard porte le protocole ; tout autre gestionnaire du journal racine est retiré pour
    que rien ne puisse y écrire.
    """
    root = logging.getLogger()
    for handler in list(root.handlers):
        if handler.get_name() == _HANDLER_NAME:
            return handler
        root.removeHandler(handler)
    handler = logging.StreamHandler(sys.stderr)
    handler.set_name(_HANDLER_NAME)
    handler.addFilter(RedactingFilter())
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root.addHandler(handler)
    root.setLevel(level)
    return handler
