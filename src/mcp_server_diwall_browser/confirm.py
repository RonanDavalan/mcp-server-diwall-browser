"""Interroger l'opérateur, dans une fenêtre que le serveur ouvre lui-même, avant une action armée.

Pourquoi ce module existe :
    Le client MCP peut approuver une demande de lui-même, et le modèle écrit ce qu'il veut dans
    les paramètres d'un outil. Une confirmation à laquelle le modèle, le client ou une page peut
    répondre n'en est pas une : la fenêtre est ouverte par le serveur sur le bureau de l'opérateur,
    son texte est construit par le serveur d'après ce qu'il a lu dans le navigateur, et seul
    l'opérateur peut presser son bouton.
"""

from __future__ import annotations

import asyncio
import contextlib
import contextvars
import datetime
import enum
import os
import re
import subprocess
import stat
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any, Protocol, TypeVar

from . import bounds, i18n
from .gate import WriteSummary, destinations_of, places_of
from .output import ToolError, bounded_text, refuse_if_abandoned
from .permissions import RED_LIST, limit_lines

TITLE_PREFIX = "Diwall MCP"
HELP_TIMEOUT_S = 5.0
ALERT_TIMEOUT_S = 5.0
PROGRESS_INTERVAL_S = 10.0
NAME_LIMIT = 120
# Le nom que la page donne à la cible n'occupe que ce qu'il faut pour la reconnaître dans la première ligne de la fenêtre.
HEADLINE_NAME_LIMIT = 60
# Une question de page se lit entière jusque-là : une boîte de dialogue ordinaire tient dans quelques lignes.
QUESTION_LIMIT = 600
# Les guillemets qu'un texte de la page ne doit pas pouvoir écrire : ceux dont le serveur borne sa citation, dans chaque langue, et ceux que
# les langues d'Asie de l'Est et la pleine chasse font lire comme des guillemets.
_QUOTE_MARKS = str.maketrans("", "", "".join(i18n.QUOTE_MARKS))
REASON_LIMIT = 200
DIGEST_SHOWN = 12
MAX_AMOUNTS = 3
AMOUNT_CHARS = 32

GESTURES = frozenset({"click", "key", "enter_key", "space_key", "dialog_accept", "fill", "select_option", "upload_file"})
# Les catégories d'une fenêtre, dans l'ordre où la première ligne les choisit : la plus lourde d'abord.
CATEGORIES = ("payment", "deletion", "secret_change", "submit", "dialog", "upload", "edit")
# Un paiement que rien dans la page ne nomme et qu'un champ de carte ou de compte bancaire arme seul : la fenêtre le dit, pour qu'un
# formulaire de déclaration ne se lise pas comme un règlement.
FIELD_SIGNALS = frozenset({"card_field_on_page", "card_field_in_form"})
# Ce qui arme un paiement par les mots de la page ou par la déclaration du modèle : un seul d'eux et la phrase du champ ne dit plus la cause.
PAYMENT_BY_WORDS_SIGNALS = frozenset({"vocabulary_payment", "address_payment", "declared_payment"})
ROLE_KEYS = {
    "button": "button",
    "link": "link",
    "menuitem": "menuitem",
    "menuitemcheckbox": "menuitem",
    "menuitemradio": "menuitem",
    "tab": "tab",
    "checkbox": "checkbox",
    "radio": "radio",
    "switch": "switch",
    "textbox": "textbox",
    "searchbox": "searchbox",
    "combobox": "list",
    "listbox": "list",
    "option": "option",
    "slider": "slider",
    "spinbutton": "spinbutton",
}
REASONS = frozenset({"armed", "operator_setting", "dialog_question", "declared_submit", "upload", "write_detected"})

_NUMBER = r"\d+(?:[   .,']\d+)*"
_CURRENCY = r"(?:[€$£]|\b(?:EUR|USD|GBP|CHF)\b)"
_AMOUNT_RE = re.compile(rf"{_CURRENCY}\s?{_NUMBER}|{_NUMBER}\s?{_CURRENCY}")


class ConfirmationDecision(enum.Enum):
    GRANTED = "granted"
    GRANTED_SESSION = "granted_session"
    GRANTED_ALWAYS = "granted_always"
    DENIED = "denied"
    CANCELLED = "cancelled"
    EXPIRED = "expired"
    UNAVAILABLE = "unavailable"


class OriginAnswer(enum.Enum):
    """La réponse de l'opérateur à la fenêtre d'une origine hors liste (``discovery``)."""

    REFUSED = "refused"
    ONCE = "once"
    SESSION = "session"
    ADD = "add"
    EXPIRED = "expired"
    UNAVAILABLE = "unavailable"


class AcknowledgementAnswer(enum.Enum):
    """La réponse de l'opérateur à la fenêtre qui lui demande d'accuser un réglage de permissions qui retire des fenêtres."""

    ACCEPTED = "accepted"
    REFUSED = "refused"
    EXPIRED = "expired"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class Choices:
    """Les réponses d'une fenêtre, dans l'ordre où elle les montre. La première est la réponse par défaut, celle
    d'Entrée, d'Échap et de la fenêtre fermée ; ``ok`` est celle que zenity place sur son bouton « valider ». ``stacked`` :
    zenity empile les boutons et les montre dans l'ordre inverse de la ligne de commande (``for_stacked_buttons``)."""

    entries: tuple[tuple[str, str], ...]
    ok: str
    stacked: bool = False

    @property
    def default(self) -> str:
        return self.entries[0][0]

    def label(self, tag: str) -> str:
        return dict(self.entries)[tag]

    @property
    def extras(self) -> tuple[tuple[str, str], ...]:
        """Les boutons supplémentaires de zenity, dans l'ordre de sa ligne de commande."""
        extras = tuple(entry for entry in self.entries[1:] if entry[0] != self.ok)
        return extras[::-1] if self.stacked else extras

    def for_stacked_buttons(self) -> Choices:
        """À partir de zenity 4, les boutons sont empilés : de haut en bas, les supplémentaires (le dernier donné en premier), le
        bouton « valider », puis le refus ; une tabulation depuis le refus mène en haut. « Valider » prend donc la réponse la
        plus large, et les autres se lisent de haut en bas, de la plus étroite à la plus large : aucune tabulation seule ne
        mène à « Toujours »."""
        return replace(self, ok=self.entries[-1][0], stacked=True)


def ambient_language(setting: str | None = None, environ: Mapping[str, str] | None = None) -> str:
    """La langue du processus quand l'appelant n'en nomme pas : la clé ``language`` du profil, sinon la locale de son environnement
    (``environ``, à défaut celui du processus), l'anglais sans locale."""
    return i18n.resolve_language(setting, os.environ if environ is None else environ)


_chinese_font: bool | None = None


def chinese_font_available(*, run: Callable[..., Any] = subprocess.run) -> bool:
    """La machine a-t-elle une police qui dessine le chinois simplifié ? Sans elle, une fenêtre en chinois montre des carrés vides."""
    program = trusted_which("fc-list")
    if program is None:
        return False
    try:
        done = run([program, ":lang=zh-cn", "family"], capture_output=True, text=True, timeout=HELP_TIMEOUT_S, check=False)
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0 and bool(done.stdout.strip())


def _font_known() -> bool:
    global _chinese_font
    if _chinese_font is None:
        _chinese_font = chinese_font_available()
    return _chinese_font


def confirm_choices(*, lasting: bool = True, language: str | None = None) -> Choices:
    """Ne pas autoriser par défaut, puis cette fois ; « tant que le navigateur est ouvert » et « toujours » quand rien que
    l'opérateur a écrit ne retient la fenêtre (``lasting``)."""
    language = language or ambient_language()
    entries = [("deny", i18n.text("button_deny", language)), ("grant", i18n.text("button_once", language))]
    if lasting:
        entries.append(("grant_session", i18n.text("button_while_open", language)))
        entries.append(("grant_always", i18n.text("button_always", language)))
    return Choices(tuple(entries), ok="grant")


def origin_choices(*, lasting: bool = True, language: str | None = None) -> Choices:
    """Les mêmes réponses pour un site que la liste n'admet pas."""
    language = language or ambient_language()
    entries = [("refuse", "button_deny"), ("once", "button_once")]
    if lasting:
        entries += [("session", "button_while_open"), ("add", "button_always")]
    return Choices(tuple((tag, i18n.text(key, language)) for tag, key in entries), ok="once")


def acknowledgement_choices(language: str | None = None) -> Choices:
    language = language or ambient_language()
    entries = (("refuse", "button_ack_refuse"), ("accept", "button_ack_accept"))
    return Choices(tuple((tag, i18n.text(key, language)) for tag, key in entries), ok="accept")


@dataclass(frozen=True)
class ConfirmRequest:
    """Ce que dit la fenêtre. Les faits viennent du navigateur ou du serveur ; ``model_reason`` est la raison que le
    modèle donne, montrée après eux et dite non vérifiée ; ``label`` est le nom du profil de l'opérateur."""

    origin: str
    tool: str
    gesture: str
    element_role: str
    element_name: str
    form_target_origin: str | None
    amounts: tuple[str, ...]
    categories: tuple[str, ...]
    signals: tuple[str, ...]
    reason: str
    # La destination du formulaire est-elle un site que la liste n'admet pas ? La fenêtre d'avant le geste le dit comme celle d'après.
    form_target_unlisted: bool = False
    # Le fichier d'un ``upload_file`` : son nom, sa taille et son empreinte SHA-256 entière, lus dans le dépôt.
    file_name: str | None = None
    file_size: int | None = None
    file_digest: str | None = None
    model_reason: str = ""
    label: str | None = None
    # Le plafond des gestes sans fenêtre, quand c'est lui qui fait ouvrir cette fenêtre : le nombre par heure que le profil règle.
    ceiling: int | None = None
    # Les écritures que le geste a fait partir de la page et que le serveur retient : leur nombre, leurs méthodes, leurs origines.
    writes: WriteSummary | None = None

    def __post_init__(self) -> None:
        if self.gesture not in GESTURES:
            raise ValueError(f"unknown gesture: {self.gesture!r}")
        if self.reason not in REASONS:
            raise ValueError(f"unknown reason: {self.reason!r}")
        if self.reason == "write_detected" and self.writes is None:
            raise ValueError("a write request names its writes")
        if self.gesture == "upload_file" and (self.file_name is None or self.file_size is None or self.file_digest is None):
            raise ValueError("an upload request names its file")


@dataclass(frozen=True)
class WindowText:
    """Le texte d'une fenêtre en parties : le titre, la première ligne en grand, les lignes, la ligne technique en petit.

    ``category`` et ``origin`` servent à l'alerte, qui ne reçoit rien d'autre de la demande.
    """

    title: str
    headline: str | None
    lines: tuple[str, ...]
    technical: str | None = None
    category: str = ""
    origin: str = ""
    label: str | None = None

    def plain(self) -> str:
        parts = [self.headline] if self.headline else []
        parts += list(self.lines)
        if self.technical:
            parts.append(self.technical)
        return "\n".join(parts)

    def __str__(self) -> str:
        return self.plain()


def find_amounts(text: object, limit: int = MAX_AMOUNTS) -> tuple[str, ...]:
    """Des nombres à côté d'un signe ou d'un code de devise : une heuristique, dite comme telle dans la fenêtre."""
    if not isinstance(text, str):
        return ()
    limit = bounds.of("max_window_amounts", limit)
    width = bounds.of("max_window_amount_chars", AMOUNT_CHARS)
    found: list[str] = []
    for match in _AMOUNT_RE.finditer(text):
        amount = bounded_text(match.group(0), width)
        if amount and amount not in found:
            found.append(amount)
        if len(found) == limit:
            break
    return tuple(found)


def primary_category(request: ConfirmRequest) -> str:
    """La catégorie que la première ligne nomme : la liste rouge d'abord, puis l'envoi déclaré, puis la raison."""
    for category in RED_LIST:
        if category in request.categories:
            return category
    if request.reason == "upload":
        return "upload"
    if "submit" in request.categories or request.reason == "declared_submit":
        return "submit"
    if request.reason == "dialog_question":
        return "dialog"
    return "edit"


def _role_label(role: str) -> str:
    if role.startswith("dialog"):
        return i18n.say("role_dialog")
    return i18n.say(f"role_{ROLE_KEYS[role]}") if role in ROLE_KEYS else i18n.say("role_element")


def _title(category_title: str, label: str | None) -> str:
    title = f"{TITLE_PREFIX} — {category_title}"
    return f"{title} — {label}" if label else title


def _words(category: str, language: str) -> str:
    return i18n.text(f"category_{category}", language)


def page_text(text: object, limit: int | None) -> str:
    """Un texte de la page rendu montrable dans la fenêtre : nettoyé et borné comme ``bounded_text``, sans aucun guillemet.

    Le guillemet est le seul moyen de fermer le texte cité : sans lui, un nom ne peut pas passer pour la phrase du serveur.
    ``limit`` compte la largeur affichée : un caractère large en prend deux, et la fenêtre ne s'élargit pas pour lui.
    """
    return i18n.cut_to_width(" ".join(bounded_text(text, limit).translate(_QUOTE_MARKS).split()), limit)


def _headline_name(name: object) -> str:
    """Le nom de la cible, nettoyé, et coupé à ``HEADLINE_NAME_LIMIT`` colonnes suivies de « … » quand il est plus long."""
    most = bounds.of("max_window_name_chars", HEADLINE_NAME_LIMIT)
    return i18n.cut_to_width(page_text(name, None if most is None else max(10 * NAME_LIMIT, 10 * most)), most)


def _whole_question(message: object) -> str:
    """La question d'une page, entière : sa conséquence peut être dite à la fin. Au-delà de ``QUESTION_LIMIT``, le début et la fin."""
    half = QUESTION_LIMIT // 2
    raw = message if isinstance(message, str) else ""
    text = page_text(raw, None)
    if i18n.cut_to_width(text, QUESTION_LIMIT) == text:
        return text
    return f"{i18n.cut_to_width(text, half)} […] {text[-half:]}"


def _host(origin: str) -> str:
    """L'adresse d'un site sans son schéma : ce que l'opérateur lit dans la barre de son navigateur."""
    return origin.split("://", 1)[-1].rstrip("/")


def _consequence(category: str, request: ConfirmRequest, language: str) -> str:
    signals = set(request.signals)
    if category == "payment" and signals & FIELD_SIGNALS and not signals & PAYMENT_BY_WORDS_SIGNALS:
        return i18n.text("consequence_payment_by_field", language)
    return i18n.text(f"consequence_{category}", language)


def _headline(origin: str, language: str) -> str:
    return i18n.text("headline_site", language, site=_host(origin))


def build_window(request: ConfirmRequest, language: str | None = None, *, lasting: bool = True) -> WindowText:
    """La fenêtre construite d'après l'état lu dans le navigateur à cet instant : une question, le site nommé, puis le geste et sa
    conséquence en phrases simples. Un autre site qui reçoit quelque chose est nommé par son hôte seul.
    ``lasting`` : les réponses durables sont offertes, et la fenêtre dit ce qu'elles couvrent."""
    language = language or ambient_language()
    category = primary_category(request)
    lines = [
        i18n.text(
            f"target_{request.gesture}",
            language,
            name=_whole_question(request.element_name) if request.gesture == "dialog_accept" else _headline_name(request.element_name),
        ),
        _consequence(category, request, language),
    ]
    named = destinations_of(places_of(request.writes, request.form_target_origin, request.form_target_unlisted))
    if named is not None and (named["unlisted"] or named["more"] or any(origin != request.origin for origin in named["listed"])):
        others = [origin for origin in (*named["unlisted"], *named["listed"]) if origin != request.origin]
        sites = ", ".join(page_text(_host(origin), HEADLINE_NAME_LIMIT) for origin in others)
        lines.append(i18n.text("line_sends_elsewhere", language, sites=f"{sites} (+{named['more']})" if named["more"] else sites))
    if request.gesture == "upload_file":
        lines.append(i18n.text("line_file", language, name=page_text(request.file_name, bounds.of("max_window_file_chars", NAME_LIMIT))))
    if request.amounts:
        amounts = ", ".join(page_text(amount, bounds.of("max_window_amount_chars", AMOUNT_CHARS)) for amount in request.amounts[: bounds.of("max_window_amounts", MAX_AMOUNTS)])
        lines.append(i18n.text("line_amounts", language, amounts=amounts))
    if request.ceiling is not None:
        lines.append(i18n.text("line_ceiling", language, count=request.ceiling))
    if lasting:
        lines.append(i18n.text("line_lasting", language))
    return WindowText(
        title=_title(_words(category, language), request.label),
        headline=_headline(request.origin, language),
        lines=tuple(lines),
        technical=None,
        category=category,
        origin=request.origin,
        label=request.label,
    )


def build_text(request: ConfirmRequest, language: str | None = None, *, lasting: bool = True) -> str:
    """Le texte de la fenêtre, ligne par ligne, sans balisage : pour la confirmation du client et pour les essais."""
    return build_window(request, language, lasting=lasting).plain()


def build_origin_text(origin: str, *, language: str | None = None, lasting: bool = True) -> str:
    """Le texte de la fenêtre d'un site hors liste : la même question que pour un geste ; l'adresse de la page n'est jamais montrée."""
    language = language or ambient_language()
    lines = [_headline(origin, language), i18n.text("origin_not_listed", language)]
    if lasting:
        lines.append(i18n.text("line_lasting", language))
    return "\n".join(lines)


ACKNOWLEDGEMENT_WIDTH = 72
ACKNOWLEDGEMENT_WINDOW_WIDTH = 680


def build_acknowledgement_text(lines: Sequence[str], language: str | None = None) -> str:
    """Le texte de la fenêtre de réglage : ce qui passera sans fenêtre, site par site, lu dans le profil par le serveur, puis la limite."""
    language = language or ambient_language()
    wrapped = [part for line in (*lines, *limit_lines(language)) for part in i18n.wrap_text(line, ACKNOWLEDGEMENT_WIDTH, language)]
    return "\n".join([i18n.text("acknowledgement_intro", language), *wrapped])


def acknowledgement_window(lines: Sequence[str], label: str | None = None, language: str | None = None) -> WindowText:
    language = language or ambient_language()
    return WindowText(
        title=_title(i18n.text("title_acknowledgement", language), label),
        headline=i18n.text("acknowledgement_headline", language),
        lines=tuple(build_acknowledgement_text(lines, language).split("\n")),
        category="permissions",
        label=label,
    )


def origin_window(text: str, origin: str, label: str | None = None, language: str | None = None) -> WindowText:
    language = language or ambient_language()
    headline, *lines = text.split("\n")
    return WindowText(
        title=_title(i18n.text("title_origin", language), label), headline=headline, lines=tuple(lines), category="origin", origin=origin, label=label
    )


def handover_choices(*, shown: bool, language: str | None = None) -> Choices:
    """Les réponses des deux fenêtres d'une remise : renoncer par défaut, puis montrer l'onglet, puis dire que c'est fait."""
    language = language or ambient_language()
    ahead = ("done", "button_handover_done") if shown else ("show", "button_show_tab")
    entries = (("give_up", "button_give_up"), ahead)
    return Choices(tuple((tag, i18n.text(key, language)) for tag, key in entries), ok=ahead[0])


def handover_window(
    origin: str, reason: str, *, shown: bool, unlisted: bool, label: str | None = None, language: str | None = None
) -> WindowText:
    """La fenêtre d'une remise : le site lu dans le navigateur, puis, avant de montrer l'onglet, la raison que le modèle donne, dite
    non vérifiée, sans guillemet qui puisse la faire sortir de sa citation. ``shown`` : la seconde fenêtre, l'onglet déjà devant."""
    language = language or ambient_language()
    if shown:
        lines = [i18n.text("handover_now", language), i18n.text("handover_after", language)]
    else:
        lines = [i18n.text("handover_ask", language), i18n.text("handover_reason", language, reason=page_text(reason, REASON_LIMIT))]
        if unlisted:
            lines.append(i18n.text("origin_not_listed", language))
        lines += [i18n.text("handover_show", language), i18n.text("handover_hold", language)]
    return WindowText(
        title=_title(i18n.text("title_handover", language), label),
        headline=i18n.text("handover_headline", language, site=_host(origin)),
        lines=tuple(lines),
        category="handover",
        origin=origin,
        label=label,
    )


def _as_window(text: WindowText | str, language: str) -> WindowText:
    if isinstance(text, WindowText):
        return text
    return WindowText(title=f"{TITLE_PREFIX} — {i18n.text('title_confirmation', language)}", headline=None, lines=tuple(text.split("\n")))


# --- l'attente : la progression rendue au client, la trace des demandes ------------------------------------------

Progress = Callable[[float], Awaitable[None]]
# Posé par le serveur pour la durée d'un appel, quand le client a demandé la progression.
PROGRESS: contextvars.ContextVar[Progress | None] = contextvars.ContextVar("diwall_progress", default=None)

T = TypeVar("T")


async def wait_reporting(awaitable: Awaitable[T]) -> T:
    """Attendre une fenêtre en disant au client, à chaque intervalle, depuis combien de secondes elle attend.

    L'appel reste ouvert tant que l'opérateur n'a pas répondu ; la progression est ce qui le dit au client. Annulé,
    l'appel annule l'attente, qui ferme la fenêtre.
    """
    report = PROGRESS.get()
    task = asyncio.ensure_future(awaitable)
    if report is None:
        return await task
    loop = asyncio.get_running_loop()
    started = loop.time()
    try:
        while True:
            done, _ = await asyncio.wait({task}, timeout=PROGRESS_INTERVAL_S)
            if done:
                return task.result()
            try:
                await report(round(loop.time() - started, 1))
            except Exception:  # noqa: BLE001 - une progression perdue n'arrête pas l'attente
                pass
    finally:
        if not task.done():
            task.cancel()
            await asyncio.wait({task})


@contextlib.asynccontextmanager
async def waiting_turn(turn: asyncio.Lock) -> AsyncIterator[None]:
    """Attendre son tour avant une décision, en disant au client que l'appel attend ; l'appel annulé rend le tour."""
    acquiring = asyncio.ensure_future(turn.acquire())
    try:
        await wait_reporting(acquiring)
    except BaseException:
        if acquiring.done() and not acquiring.cancelled():
            turn.release()
        raise
    try:
        yield
    finally:
        turn.release()


class RequestLog:
    """La dernière demande de fenêtre de ce processus, telle que ``status`` la rend : jamais un texte de page."""

    def __init__(self) -> None:
        self.last: dict[str, Any] | None = None

    def requested(self, *, category: str, origin: str, destinations: dict[str, Any] | None = None) -> dict[str, Any]:
        entry: dict[str, Any] = {"category": category, "origin": origin, "decision": "requested", "at": _now(), "executed": False}
        if destinations is not None:
            entry["destinations"] = destinations
        self.last = entry
        return entry

    def destinations(self, entry: dict[str, Any], destinations: dict[str, Any] | None) -> None:
        """Les origines que le geste a fini par envoyer, vues après la décision : ce que ``status`` rend est le dernier état connu."""
        if destinations is not None:
            entry["destinations"] = destinations

    def decided(self, entry: dict[str, Any], decision: ConfirmationDecision | str) -> None:
        entry["decision"] = decision.value if isinstance(decision, ConfirmationDecision) else decision
        entry["at"] = _now()

    def executed(self, entry: dict[str, Any]) -> None:
        entry["executed"] = True

    def not_executed(self, entry: dict[str, Any]) -> None:
        entry["executed"] = False


def _now() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


class Channel(Protocol):
    language: str

    def available(self) -> bool: ...

    async def ask(self, text: WindowText | str, *, lasting: bool = True) -> ConfirmationDecision: ...

    async def ask_acknowledgement(self, window: WindowText) -> AcknowledgementAnswer: ...


Spawn = Callable[..., Awaitable[Any]]
AlertFailure = Callable[[str], None]


def is_trusted_program(path: str, *, stat_of: Callable[..., Any] = os.stat) -> bool:
    """Le programme et chaque dossier qui le contient appartiennent à ``root`` et ne s'écrivent ni par le groupe ni par les autres.

    Un dossier collant (``/tmp``, le magasin d'un gestionnaire de paquets) peut être écrit par le groupe : personne n'y remplace le
    fichier d'un autre. Le chemin est déjà résolu : un lien n'est jamais suivi ici.
    """
    try:
        info = stat_of(path)
        if info.st_uid != 0 or info.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
            return False
        directory = os.path.dirname(path)
        while True:
            info = stat_of(directory)
            writable = info.st_mode & (stat.S_IWGRP | stat.S_IWOTH)
            if info.st_uid != 0 or (writable and not info.st_mode & stat.S_ISVTX):
                return False
            parent = os.path.dirname(directory)
            if parent == directory:
                return True
            directory = parent
    except OSError:
        return False


def trusted_which(name: str, search_path: str | None = None) -> str | None:
    """Le premier exécutable de ce nom dans le ``PATH`` dont le chemin résolu est de confiance (``is_trusted_program``) ;
    la recherche continue après un programme qui ne l'est pas, qu'un dossier de l'utilisateur placé en tête ne cache pas le vrai."""
    directories = (os.environ.get("PATH", os.defpath) if search_path is None else search_path).split(os.pathsep)
    for directory in directories:
        if not directory:
            continue
        candidate = os.path.join(directory, name)
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            resolved = os.path.realpath(candidate)
            if is_trusted_program(resolved):
                return candidate
    return None


class NativeDialogChannel:
    """Une fenêtre kdialog ou zenity, démarrée sans interpréteur de commandes, que le serveur attend et tue.

    ``timeout_s`` à ``None`` : la fenêtre attend la réponse sans échéance. ``notify_command`` : le programme de
    l'opérateur lancé à l'ouverture de chaque fenêtre, avec les quatre variables de l'alerte et rien d'autre de la demande.
    """

    def __init__(
        self,
        *,
        which: Callable[[str], str | None] = trusted_which,
        spawn: Spawn = asyncio.create_subprocess_exec,
        environ: Mapping[str, str] = os.environ,
        timeout_s: float | None = None,
        label: str | None = None,
        notify_command: tuple[str, ...] = (),
        on_alert_failure: AlertFailure | None = None,
        language: str | None = None,
        language_setting: str | None = None,
        font_check: Callable[[], bool] | None = None,
        turn: asyncio.Lock | None = None,
    ) -> None:
        # Le tour des fenêtres : le serveur en donne un seul à tous ses canaux, d'où une seule fenêtre ouverte à la fois.
        self._turn = turn
        self.language = i18n.usable_language(language or i18n.resolve_language(language_setting, environ), font_check=font_check or _font_known)
        self._which = which
        self._spawn = spawn
        self._environ = environ
        self._timeout_s = timeout_s if timeout_s else None
        self._label = label
        self._notify_command = tuple(notify_command)
        self._on_alert_failure = on_alert_failure

    @property
    def label(self) -> str | None:
        return self._label

    @property
    def wait_s(self) -> int:
        return int(self._timeout_s or 0)

    def _tool(self) -> tuple[str, str] | None:
        for name in ("kdialog", "zenity"):
            path = self._which(name)
            if path:
                return name, path
        return None

    def available(self) -> bool:
        has_display = bool(self._environ.get("WAYLAND_DISPLAY") or self._environ.get("DISPLAY"))
        return has_display and self._tool() is not None

    async def ask(self, text: WindowText | str, *, lasting: bool = True) -> ConfirmationDecision:
        choices = confirm_choices(lasting=lasting, language=self.language)
        ended = await self._show(_as_window(text, self.language), choices)
        if ended.kind == "unavailable":
            return ConfirmationDecision.UNAVAILABLE
        if ended.kind == "expired":
            return ConfirmationDecision.EXPIRED
        return {
            "grant": ConfirmationDecision.GRANTED,
            "grant_session": ConfirmationDecision.GRANTED_SESSION,
            "grant_always": ConfirmationDecision.GRANTED_ALWAYS,
            "deny": ConfirmationDecision.DENIED,
        }.get(ended.tag or "", ConfirmationDecision.CANCELLED)

    async def ask_acknowledgement(self, window: WindowText) -> AcknowledgementAnswer:
        ended = await self._show(window, acknowledgement_choices(self.language))
        if ended.kind == "unavailable":
            return AcknowledgementAnswer.UNAVAILABLE
        if ended.kind == "expired":
            return AcknowledgementAnswer.EXPIRED
        return AcknowledgementAnswer.ACCEPTED if ended.tag == "accept" else AcknowledgementAnswer.REFUSED

    async def ask_origin(self, text: str, origin: str = "", *, lasting: bool = True) -> OriginAnswer:
        ended = await self._show(origin_window(text, origin, self._label, self.language), origin_choices(lasting=lasting, language=self.language))
        if ended.kind == "unavailable":
            return OriginAnswer.UNAVAILABLE
        if ended.kind == "expired":
            return OriginAnswer.EXPIRED
        answers = {"once": OriginAnswer.ONCE, "session": OriginAnswer.SESSION, "add": OriginAnswer.ADD}
        return answers.get(ended.tag or "", OriginAnswer.REFUSED)

    async def ask_handover(self, window: WindowText, choices: Choices) -> str:
        """Le repère choisi dans une fenêtre de remise, ``expired`` ou ``unavailable`` ; tout ce qui n'est pas la réponse qui
        avance vaut renoncer."""
        ended = await self._show(window, choices)
        if ended.kind in ("unavailable", "expired"):
            return ended.kind
        return choices.ok if ended.tag == choices.ok else choices.default

    async def _show(self, window: WindowText, choices: Choices) -> _Ended:
        """Montrer la fenêtre, attendre la réponse, tuer la fenêtre à l'échéance ou quand l'appel est abandonné. Tout ce
        qui n'est pas une réponse nette est la réponse par défaut : la fenêtre fermée, un code inattendu, un repère inconnu."""
        tool = self._tool()
        if tool is None or not self.available():
            return _Ended("unavailable")
        name, path = tool
        if name == "zenity" and len(choices.entries) > 2 and await self._stacks_buttons(path):
            choices = choices.for_stacked_buttons()
        arguments = await self._command(name, path, window, choices)
        if arguments is None:
            return _Ended("unavailable")
        # L'attente réglée court depuis l'ouverture : le temps passé derrière une autre fenêtre ne la consomme pas.
        async with self._turn or contextlib.nullcontext():
            return await self._open(name, arguments, window, choices)

    async def _open(self, name: str, arguments: list[str], window: WindowText, choices: Choices) -> _Ended:
        refuse_if_abandoned()
        try:
            process = await self._spawn(
                *arguments,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
                env=self._window_environment(name),
            )
        except OSError:
            return _Ended("unavailable")
        alert = asyncio.ensure_future(self._alert(window)) if self._notify_command else None
        try:
            if self._timeout_s is None:
                output, _ = await process.communicate()
            else:
                output, _ = await asyncio.wait_for(process.communicate(), self._timeout_s)
        except TimeoutError:
            await _kill(process)
            await _settle(alert)
            return _Ended("expired")
        except BaseException:
            # L'appel est abandonné : la fenêtre disparaît avec lui, rien n'est exécuté.
            await _kill(process)
            if alert is not None:
                alert.cancel()
            raise
        await _settle(alert)
        return _ended(name, process.returncode, (output or b"").decode("utf-8", errors="replace"), choices)

    async def _alert(self, window: WindowText) -> None:
        """Lancer le programme d'alerte de l'opérateur ; son échec n'empêche pas la fenêtre et se dit une ligne au journal."""
        environment = {
            **self._environ,
            "DIWALL_MCP_LABEL": (window.label if window.label is not None else self._label) or "",
            "DIWALL_MCP_ORIGIN": window.origin,
            "DIWALL_MCP_CATEGORY": window.category,
            "DIWALL_MCP_WAIT_S": str(self.wait_s),
        }
        try:
            process = await self._spawn(
                *self._notify_command,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
                env=environment,
            )
        except OSError:
            self._alert_failed("not_started")
            return
        try:
            code = await asyncio.wait_for(process.wait(), bounds.of("alert_timeout_s", ALERT_TIMEOUT_S))
        except TimeoutError:
            await _kill(process)
            self._alert_failed("timeout")
            return
        except BaseException:
            await _kill(process)
            raise
        if code != 0:
            self._alert_failed(f"exit_{code}")

    def _alert_failed(self, reason: str) -> None:
        if self._on_alert_failure is not None:
            self._on_alert_failure(reason)

    def _window_environment(self, name: str) -> dict[str, str]:
        """L'environnement de la fenêtre. Le rendu par défaut de zenity échoue à s'attacher à la mémoire partagée de l'écran quand
        le serveur tourne sous un autre compte que celui de la session : la fenêtre existe pour l'écran et reste invisible."""
        if name == "zenity":
            return {"GSK_RENDERER": "cairo", **self._environ}
        # Les deux boutons de la liste de kdialog sont les siens, et il les écrit dans la langue de ses variables : celle de la fenêtre, pas
        # celle de la session.
        return {**self._environ, "LANGUAGE": i18n.TOOLKIT_LANGUAGES[self.language]}

    async def _command(
        self, name: str, path: str, text: WindowText | str, choices: Choices | None = None
    ) -> list[str] | None:
        """La ligne de commande de la fenêtre, ou ``None`` quand l'outil ne sait pas placer la réponse par défaut.

        kdialog n'a pas d'option de bouton par défaut (``--defaultno`` y est inconnue) et son ``--yesno`` donne le
        focus à « Oui » : la liste à choix unique, dont la première entrée est cochée, est la seule de ses fenêtres où
        Entrée comme Échap rendent la réponse par défaut. Son texte et celui de zenity sont balisés pour que la première
        ligne soit la seule en grand et en gras ; ce que la page ou le modèle a écrit est échappé d'abord, montré et
        jamais lu comme balisage.
        """
        choices = choices or confirm_choices(language=self.language)
        window = _as_window(text, self.language)
        if name == "kdialog":
            command = [path, "--title", window.title, "--radiolist", _markup(window, "<br>")]
            for index, (tag, label) in enumerate(choices.entries):
                command += [tag, label, "on" if index == 0 else "off"]
            return command
        if not await self._help_mentions(path, ["--help-question"], "--default-cancel"):
            return None
        command = [
            path,
            "--question",
            f"--title={window.title}",
            "--text=" + _markup(window, "\n"),
            f"--ok-label={choices.label(choices.ok)}",
            f"--cancel-label={choices.label(choices.default)}",
        ]
        command += [f"--extra-button={label}" for _, label in choices.extras]
        if self._timeout_s is not None:
            command.append(f"--timeout={int(self._timeout_s)}")
        if window.category == "permissions":
            # Les lignes du réglage sont déjà à 72 colonnes : une fenêtre étroite les coupe une seconde fois et dépasse l'écran en hauteur.
            command.append(f"--width={ACKNOWLEDGEMENT_WINDOW_WIDTH}")
        return [*command, "--default-cancel"]

    async def _stacks_buttons(self, path: str) -> bool:
        """zenity 4 (GTK 4) empile les boutons ; zenity 3 les aligne dans l'ordre de la ligne de commande. Une version illisible
        vaut l'ordre aligné, où le bouton « valider » reste la réponse la plus étroite."""
        major = (await self._says(path, ["--version"])).split(b".")[0].strip()
        return major.isdigit() and int(major) >= 4

    async def _help_mentions(self, path: str, arguments: list[str], option: str) -> bool:
        return option.encode() in await self._says(path, arguments)

    async def _says(self, path: str, arguments: list[str]) -> bytes:
        """Ce que l'outil écrit à une question sur lui-même ; vide quand il ne répond pas."""
        try:
            process = await self._spawn(
                path,
                *arguments,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
                env=dict(self._environ),
            )
        except OSError:
            return b""
        try:
            output, _ = await asyncio.wait_for(process.communicate(), HELP_TIMEOUT_S)
        except TimeoutError:
            await _kill(process)
            return b""
        return output or b""


@dataclass(frozen=True)
class _Ended:
    """Comment une fenêtre s'est terminée : un choix (son repère), l'échéance, ou aucune fenêtre."""

    kind: str
    tag: str | None = None


def _ended(name: str, code: int | None, output: str, choices: Choices) -> _Ended:
    """La réponse lue dans la fin de l'outil. Une fenêtre fermée vaut la réponse par défaut, le refus ; une fin que l'outil
    n'annonce pas n'est la réponse de personne."""
    default = _Ended("chosen", choices.default)
    if name == "zenity":
        # Code 0 : le bouton « valider » ; code 1 : la réponse par défaut, Échap, la fenêtre fermée, ou un bouton
        # supplémentaire dont l'étiquette est écrite sur la sortie ; code 5 : l'échéance de zenity.
        if code == 5:
            return _Ended("expired")
        if code == 0:
            return _Ended("chosen", choices.ok)
        label = output.rstrip("\n")
        if code == 1 and not label:
            return default
        if code == 1:
            return next((_Ended("chosen", tag) for tag, extra in choices.extras if extra == label), _Ended("closed"))
        return _Ended("closed")
    # kdialog : code 0 et le repère de l'entrée choisie ; code 1, Annuler, Échap ou la fenêtre fermée.
    tag = output.strip()
    if code == 0 and tag in {tag for tag, _ in choices.entries}:
        return _Ended("chosen", tag)
    return default if code == 1 else _Ended("closed")


async def _kill(process: Any) -> None:
    try:
        process.kill()
    except ProcessLookupError:
        pass
    # ``asyncio.wait`` ne lève pas ce que lève l'attente : l'annulation de l'appelant, elle, traverse.
    await asyncio.wait({asyncio.ensure_future(process.wait())})


async def _settle(alert: asyncio.Future[None] | None) -> None:
    """L'alerte finit d'elle-même en cinq secondes au plus : on l'attend pour que son échec soit dit."""
    if alert is not None:
        try:
            await alert
        except Exception:  # noqa: BLE001 - une alerte qui échoue n'est qu'une ligne de journal
            pass


_MARKUP_ESCAPES = str.maketrans({"&": "&amp;", "<": "&lt;", ">": "&gt;"})


def _escape_markup(text: str) -> str:
    return text.translate(_MARKUP_ESCAPES)


def _markup(window: WindowText, separator: str) -> str:
    """Le texte balisé : la première ligne en grand et en gras, la ligne technique en petit, tout texte échappé."""
    parts = []
    if window.headline:
        parts.append(f"<big><b>{_escape_markup(window.headline)}</b></big>")
    parts += [_escape_markup(line) for line in window.lines]
    if window.technical:
        parts.append(f"<small>{_escape_markup(window.technical)}</small>")
    return separator.join(parts)


Elicit = Callable[[str], Awaitable[Any]]


class ElicitationChannel:
    """La confirmation propre du client, employée seulement quand l'opérateur a déclaré qu'il n'approuve pas automatiquement.
    Elle répond oui ou non : aucune réponse durable ne s'y donne."""

    offers_lasting = False

    def __init__(
        self,
        elicit: Elicit,
        *,
        announced: bool,
        timeout_s: float | None = None,
        language: str | None = None,
        language_setting: str | None = None,
        environ: Mapping[str, str] = os.environ,
        turn: asyncio.Lock | None = None,
    ) -> None:
        self._turn = turn
        self.language = language or i18n.resolve_language(language_setting, environ)
        self._elicit = elicit
        self._announced = announced
        self._timeout_s = timeout_s if timeout_s else None

    def available(self) -> bool:
        return self._announced

    async def ask(self, text: WindowText | str, *, lasting: bool = True) -> ConfirmationDecision:
        if not self._announced:
            return ConfirmationDecision.UNAVAILABLE
        try:
            async with self._turn or contextlib.nullcontext():
                refuse_if_abandoned()
                asking = self._elicit(str(text))
                answer = await (asking if self._timeout_s is None else asyncio.wait_for(asking, self._timeout_s))
        except TimeoutError:
            return ConfirmationDecision.EXPIRED
        except Exception:  # noqa: BLE001 - une demande échouée n'est pas un consentement
            return ConfirmationDecision.UNAVAILABLE
        if answer is True:
            return ConfirmationDecision.GRANTED
        if answer is False:
            return ConfirmationDecision.DENIED
        if answer == "cancelled":
            return ConfirmationDecision.CANCELLED
        return ConfirmationDecision.UNAVAILABLE

    async def ask_acknowledgement(self, window: WindowText) -> AcknowledgementAnswer:
        # Le client peut répondre de lui-même : le réglage qui retire des fenêtres ne s'accuse que dans la fenêtre du
        # serveur ou par l'assistant, jamais par la confirmation du client.
        return AcknowledgementAnswer.UNAVAILABLE


class UnavailableChannel:
    language = i18n.DEFAULT_LANGUAGE
    offers_lasting = False

    def available(self) -> bool:
        return False

    async def ask(self, text: WindowText | str, *, lasting: bool = True) -> ConfirmationDecision:
        return ConfirmationDecision.UNAVAILABLE

    async def ask_acknowledgement(self, window: WindowText) -> AcknowledgementAnswer:
        return AcknowledgementAnswer.UNAVAILABLE


class _Declarations(Protocol):
    client_does_not_auto_confirm: bool


class _ProfileWithDeclarations(Protocol):
    @property
    def declarations(self) -> _Declarations: ...


def choose_channel(
    profile: _ProfileWithDeclarations, native: Channel | None, elicitation: Channel | None
) -> Channel:
    """La fenêtre native si elle peut être montrée ; la confirmation du client seulement sur déclaration de l'opérateur."""
    if native is not None and native.available():
        return native
    if elicitation is not None and profile.declarations.client_does_not_auto_confirm and elicitation.available():
        return elicitation
    return UnavailableChannel()


async def request_confirmation(channel: Channel, request: ConfirmRequest, *, lasting: bool = True) -> ConfirmationDecision:
    """Demander une fois ; ``lasting`` offre les réponses durables, que l'appelant retient. Rien de la réponse n'est gardé ici."""
    if not channel.available():
        return ConfirmationDecision.UNAVAILABLE
    lasting = lasting and getattr(channel, "offers_lasting", True)
    return await wait_reporting(channel.ask(build_window(request, channel.language, lasting=lasting), lasting=lasting))


async def request_acknowledgement(channel: Channel, window: WindowText) -> AcknowledgementAnswer:
    """Demander à l'opérateur d'accuser son réglage ; sans fenêtre à montrer, la réponse est « indisponible »."""
    if not channel.available():
        return AcknowledgementAnswer.UNAVAILABLE
    return await wait_reporting(channel.ask_acknowledgement(window))


# --- ce que le modèle reçoit ---------------------------------------------------------------------------------------

_REFUSALS = {
    ConfirmationDecision.DENIED: ("confirmation_denied", "refusal_denied", None),
    ConfirmationDecision.CANCELLED: ("confirmation_cancelled", "refusal_cancelled", "operator_decides"),
    ConfirmationDecision.EXPIRED: ("confirmation_expired", "refusal_expired", "operator_returns"),
    ConfirmationDecision.UNAVAILABLE: ("confirmation_unavailable", "refusal_unavailable", "operator_installs_kdialog_or_zenity"),
}


def _target(request: ConfirmRequest, mark: int | None) -> str:
    """La cible dite par le serveur : son rôle et son repère, jamais son nom, qui est un texte de la page."""
    if request.gesture == "upload_file":
        return i18n.say("target_file", name=page_text(request.file_name, bounds.of("max_window_file_chars", NAME_LIMIT)))
    role = _role_label(bounded_text(request.element_role, 40))
    return i18n.say("target_role_mark", role=role, mark=mark) if mark is not None else role


_SOURCE_KEYS = {
    "mode": "source_mode",
    "confirm_each_change": "source_confirm_each_change",
    "ceiling": "source_ceiling",
    "unacknowledged": "source_unacknowledged",
}


def _outcome(reached: bool) -> str:
    """Ce que le refus laisse : rien, ou un geste déjà reçu par la page dont les seules écritures retenues ont échoué."""
    return i18n.say("outcome_reached" if reached else "outcome_nothing")


def _who(request: ConfirmRequest, category: str, mark: int | None) -> str:
    """Qui veut quoi, dit en tête d'un refus : la catégorie, la cible, le site et le profil."""
    who = i18n.say("refusal_who", kind=i18n.say(f"kind_{category}"), target=_target(request, mark), site=request.origin)
    return i18n.say("refusal_who_label", who=who, label=request.label) if request.label else who


def permission_denied(
    request: ConfirmRequest,
    *,
    category: str,
    mode: str,
    rule: str,
    mark: int | None = None,
    extra_server: Mapping[str, Any] | None = None,
    reached: bool = False,
) -> ToolError:
    """Le refus sans fenêtre d'un mode ou d'une règle : ce qui a refusé, la catégorie, la cible et le site. ``reached`` : le
    geste a atteint la page avant ce refus, qui ne porte que sur ce qu'il envoie."""
    if rule.startswith("rules["):
        source = i18n.say("source_rule", rule=rule)
    else:
        source = i18n.say(_SOURCE_KEYS.get(rule, "source_permissions"), mode=mode)
    message = i18n.say("permission_denied", who=_who(request, category, mark), source=source, category=category, outcome=_outcome(reached))
    return ToolError(
        "permission_denied",
        message,
        action_expected="operator_changes_permissions",
        extra_server=dict(extra_server or {}),
        error_fields={"rule": rule},
    )


def refusal(
    decision: ConfirmationDecision,
    *,
    request: ConfirmRequest | None = None,
    mark: int | None = None,
    wait_s: int = 0,
    extra_server: Mapping[str, Any] | None = None,
    reached: bool = False,
) -> ToolError:
    """Le refus qui correspond à une décision autre qu'accordée : la catégorie, la cible, le site et le profil, puis le sens.
    ``reached`` : le geste a atteint la page avant la décision, qui ne porte que sur ce qu'il envoie."""
    code, key, action = _REFUSALS[decision]
    wait = i18n.say("refusal_wait_detail", seconds=wait_s) if wait_s else ""
    message = i18n.say(key, wait=wait, outcome=_outcome(reached))
    if request is not None:
        message = i18n.say("refusal_with_who", who=_who(request, primary_category(request), mark), message=message)
    return ToolError(code, message, action_expected=action, extra_server=dict(extra_server or {}))
