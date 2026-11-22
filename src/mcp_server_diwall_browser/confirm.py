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
import contextvars
import datetime
import enum
import os
import re
import textwrap
import stat
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from .gate import WriteSummary, destinations_of, places_of
from .output import ToolError, bounded_text
from .permissions import LIMIT_SENTENCE, RED_LIST

TITLE_PREFIX = "Diwall MCP"
CANCEL_LABEL = "Plus tard"
DENY_LABEL = "Non"
GRANT_LABEL = "Oui"
SESSION_GRANT_LABEL = "Oui, et pour ce site jusqu'à l'arrêt du serveur"
ORIGIN_DENY_LABEL = "Refuser"
SESSION_LABEL = "Cette séance"
ADD_LABEL = "Ajouter à la liste"
ORIGIN_TITLE = "Site hors de votre liste"
ACK_TITLE = "Réglage des permissions"
ACK_REFUSE_LABEL = "Refuser (rester en mode manuel)"
ACK_ACCEPT_LABEL = "Accepter ce réglage"
HELP_TIMEOUT_S = 5.0
ALERT_TIMEOUT_S = 5.0
PROGRESS_INTERVAL_S = 10.0
NAME_LIMIT = 120
# Le nom que la page donne à la cible n'occupe que ce qu'il faut pour la reconnaître dans la première ligne de la fenêtre.
HEADLINE_NAME_LIMIT = 60
# Les guillemets qu'un texte de la page ne doit pas pouvoir écrire : ceux du serveur (« ») qui ferment la citation, et les droits.
_QUOTE_MARKS = str.maketrans("", "", '«»"“”„‟‹›')
REASON_LIMIT = 200
DIGEST_SHOWN = 12
MAX_AMOUNTS = 3

GESTURES = {
    "click": "clic",
    "key": "touche",
    "enter_key": "touche Entrée",
    "space_key": "touche Espace",
    "dialog_accept": "acceptation de la boîte de dialogue",
    "fill": "saisie dans un champ",
    "select_option": "choix d'une option",
    "upload_file": "envoi d'un fichier",
}
# Les catégories d'une fenêtre, dans l'ordre où la première ligne les choisit : la plus lourde d'abord.
CATEGORY_TITLES = {
    "payment": "Paiement",
    "deletion": "Suppression",
    "secret_change": "Changement de secret",
    "submit": "Envoi de données",
    "dialog": "Question de la page",
    "upload": "Envoi de fichier",
    "edit": "Modification",
}
# Ce que le geste peut avoir pour conséquence, dit en une phrase, la plus lourde catégorie d'abord.
CONSEQUENCES = {
    "payment": "Cela peut payer.",
    "deletion": "Cela peut supprimer, sans retour possible.",
    "secret_change": "Cela change un mot de passe ou une clé.",
    "submit": "Cela envoie des données à un site.",
    "dialog": "Cela répond Oui à une question de la page.",
    "upload": "Cela envoie un fichier de votre ordinateur.",
    "edit": "Cela modifie ce site.",
}
# Un paiement que rien dans la page ne nomme et qu'un champ de carte ou de compte bancaire arme seul : la fenêtre le dit, pour qu'un
# formulaire de déclaration ne se lise pas comme un règlement.
PAYMENT_BY_FIELD = "Cela peut payer : un champ de la page demande une carte ou un compte bancaire."
FIELD_SIGNALS = frozenset({"card_field_on_page", "card_field_in_form"})
# Ce qui arme un paiement par les mots de la page ou par la déclaration du modèle : un seul d'eux et la phrase du champ ne dit plus la cause.
PAYMENT_BY_WORDS_SIGNALS = frozenset({"vocabulary_payment", "address_payment", "declared_payment"})
VERBS = {
    "click": "cliquer sur",
    "key": "appuyer sur la touche",
    "enter_key": "valider avec Entrée dans",
    "space_key": "appuyer sur Espace sur",
    "dialog_accept": "répondre Oui à",
    "fill": "écrire dans",
    "select_option": "choisir dans",
    "upload_file": "envoyer un fichier par",
}
ROLE_LABELS = {
    "button": "bouton",
    "link": "lien",
    "menuitem": "élément de menu",
    "menuitemcheckbox": "élément de menu",
    "menuitemradio": "élément de menu",
    "tab": "onglet",
    "checkbox": "case à cocher",
    "radio": "bouton radio",
    "switch": "interrupteur",
    "textbox": "champ",
    "searchbox": "champ de recherche",
    "combobox": "liste",
    "listbox": "liste",
    "option": "option",
    "slider": "curseur",
    "spinbutton": "champ numérique",
}
REASONS = frozenset({"armed", "operator_setting", "dialog_question", "declared_submit", "upload", "write_detected"})

_NUMBER = r"\d+(?:[   .,']\d+)*"
_CURRENCY = r"(?:[€$£]|\b(?:EUR|USD|GBP|CHF)\b)"
_AMOUNT_RE = re.compile(rf"{_CURRENCY}\s?{_NUMBER}|{_NUMBER}\s?{_CURRENCY}")


class ConfirmationDecision(enum.Enum):
    GRANTED = "granted"
    GRANTED_SESSION = "granted_session"
    DENIED = "denied"
    CANCELLED = "cancelled"
    EXPIRED = "expired"
    UNAVAILABLE = "unavailable"


class OriginAnswer(enum.Enum):
    """La réponse de l'opérateur à la fenêtre d'une origine hors liste (``discovery``)."""

    REFUSED = "refused"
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
    d'Entrée, d'Échap et de la fenêtre fermée ; ``ok`` est celle que zenity place sur son bouton « valider », que zenity montre
    juste après le bouton par défaut et avant ses boutons supplémentaires : c'est donc la deuxième réponse de la liste."""

    entries: tuple[tuple[str, str], ...]
    ok: str

    @property
    def default(self) -> str:
        return self.entries[0][0]

    def label(self, tag: str) -> str:
        return dict(self.entries)[tag]

    @property
    def extras(self) -> tuple[tuple[str, str], ...]:
        return tuple(entry for entry in self.entries[1:] if entry[0] != self.ok)


def confirm_choices(*, offer_session: bool = False) -> Choices:
    """Plus tard par défaut, puis non, puis autoriser ; l'accord de séance seulement quand le réglage l'offre."""
    entries = [("cancel", CANCEL_LABEL), ("deny", DENY_LABEL), ("grant", GRANT_LABEL)]
    if offer_session:
        entries.append(("grant_session", SESSION_GRANT_LABEL))
    return Choices(tuple(entries), ok="deny")


ORIGIN_CHOICES = Choices((("refuse", ORIGIN_DENY_LABEL), ("session", SESSION_LABEL), ("add", ADD_LABEL)), ok="session")
ACK_CHOICES = Choices((("refuse", ACK_REFUSE_LABEL), ("accept", ACK_ACCEPT_LABEL)), ok="accept")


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
    found: list[str] = []
    for match in _AMOUNT_RE.finditer(text):
        amount = bounded_text(match.group(0), 32)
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
        return "boîte de dialogue"
    return ROLE_LABELS.get(role, "élément")


def _title(category_title: str, label: str | None) -> str:
    title = f"{TITLE_PREFIX} — {category_title}"
    return f"{title} — {label}" if label else title


def page_text(text: object, limit: int) -> str:
    """Un texte de la page rendu montrable dans la fenêtre : nettoyé et borné comme ``bounded_text``, sans aucun guillemet.

    Le guillemet est le seul moyen de fermer le texte cité : sans lui, un nom ne peut pas passer pour la phrase du serveur.
    """
    return " ".join(bounded_text(text, limit).translate(_QUOTE_MARKS).split())


def _headline_name(name: object) -> str:
    """Le nom de la cible, nettoyé, et coupé à ``HEADLINE_NAME_LIMIT`` caractères suivis de « … » quand il est plus long."""
    cleaned = page_text(name, 10 * NAME_LIMIT)
    return cleaned[:HEADLINE_NAME_LIMIT] + "…" if len(cleaned) > HEADLINE_NAME_LIMIT else cleaned


def _host(origin: str) -> str:
    """L'adresse d'un site sans son schéma : ce que l'opérateur lit dans la barre de son navigateur."""
    return origin.split("://", 1)[-1].rstrip("/")


def _consequence(category: str, request: ConfirmRequest) -> str:
    signals = set(request.signals)
    if category == "payment" and signals & FIELD_SIGNALS and not signals & PAYMENT_BY_WORDS_SIGNALS:
        return PAYMENT_BY_FIELD
    return CONSEQUENCES[category]


def build_window(request: ConfirmRequest) -> WindowText:
    """La fenêtre construite d'après l'état lu dans le navigateur à cet instant : qui veut faire quoi, avec quelle conséquence."""
    category = primary_category(request)
    name = _headline_name(request.element_name)
    verb = VERBS[request.gesture]
    headline = f"L'assistant veut {verb} « {name} »"
    site = _host(request.origin)
    lines = [_consequence(category, request), f"Site : {site}"]
    named = destinations_of(places_of(request.writes, request.form_target_origin, request.form_target_unlisted))
    if named is not None:
        for destination, unlisted in [*((origin, True) for origin in named["unlisted"]), *((origin, False) for origin in named["listed"])]:
            if destination == request.origin and not unlisted:
                continue
            lines.append(f"Données envoyées à : {_host(destination)}" + (" — site que vous n'avez pas autorisé" if unlisted else ""))
        if named["more"]:
            lines.append(f"Données envoyées aussi à {named['more']} autre(s) site(s)")
    if request.gesture == "upload_file":
        lines.append(
            f"Fichier : {page_text(request.file_name, NAME_LIMIT)} ({request.file_size} octets), "
            f"confié à la page de {site}, qui peut le lire et le transmettre ailleurs"
        )
    if request.amounts:
        lines.append("Montant lu dans la page : " + ", ".join(page_text(amount, 32) for amount in request.amounts[:MAX_AMOUNTS]))
    if request.ceiling is not None:
        lines.append(f"Plafond atteint : {request.ceiling} gestes sans fenêtre par heure ; celui-ci en demande une.")
    return WindowText(
        title=_title(CATEGORY_TITLES[category], request.label),
        headline=headline,
        lines=tuple(lines),
        technical=None,
        category=category,
        origin=request.origin,
        label=request.label,
    )


def build_text(request: ConfirmRequest) -> str:
    """Le texte de la fenêtre, ligne par ligne, sans balisage : pour la confirmation du client et pour les essais."""
    return build_window(request).plain()


def build_origin_text(origin: str, *, navigation: bool = False) -> str:
    """Le texte de la fenêtre d'une origine hors liste : qui veut quoi, puis ce que chaque réponse garde.

    ``navigation`` : le modèle veut ouvrir une page de ce site, pas la lire ; l'adresse demandée n'est jamais montrée.
    """
    verb = "ouvrir" if navigation else "lire"
    return "\n".join(
        [
            f"L'assistant veut {verb} un site : {_host(origin)}",
            "Ce site n'est pas dans votre liste.",
            f"{SESSION_LABEL} : jusqu'à l'arrêt du serveur. Ajouter : pour toujours.",
        ]
    )


def build_acknowledgement_text(lines: Sequence[str]) -> str:
    """Le texte de la fenêtre de réglage : ce qui passera sans fenêtre, site par site, lu dans le profil par le serveur, puis la limite."""
    wrapped = [part for line in (*lines, *LIMIT_SENTENCE.split(". ")) for part in textwrap.wrap(line.rstrip(".") + ("." if line.endswith(".") or line in LIMIT_SENTENCE else ""), width=72)]
    return "\n".join(["Votre profil laisse passer sans fenêtre :", *wrapped])


def acknowledgement_window(lines: Sequence[str], label: str | None = None) -> WindowText:
    return WindowText(
        title=_title(ACK_TITLE, label),
        headline="Votre profil retire des fenêtres. Confirmez-vous ?",
        lines=tuple(build_acknowledgement_text(lines).split("\n")),
        category="permissions",
        label=label,
    )


def origin_window(text: str, origin: str, label: str | None = None) -> WindowText:
    headline, *lines = text.split("\n")
    return WindowText(title=_title(ORIGIN_TITLE, label), headline=headline, lines=tuple(lines), category="origin", origin=origin, label=label)


def _as_window(text: WindowText | str, title: str) -> WindowText:
    if isinstance(text, WindowText):
        return text
    return WindowText(title=f"{TITLE_PREFIX} — {title}", headline=None, lines=tuple(text.split("\n")))


# --- l'attente : la progression rendue au client, la trace des demandes ------------------------------------------

Progress = Callable[[float], Awaitable[None]]
# Posé par le serveur pour la durée d'un appel, quand le client a demandé la progression.
PROGRESS: contextvars.ContextVar[Progress | None] = contextvars.ContextVar("diwall_progress", default=None)


async def wait_reporting[T](awaitable: Awaitable[T]) -> T:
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
            try:
                await asyncio.shield(task)
            except BaseException:  # noqa: BLE001 - l'attente est abandonnée, sa fin ne compte plus
                pass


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
    def available(self) -> bool: ...

    async def ask(self, text: WindowText | str, *, offer_session: bool = False) -> ConfirmationDecision: ...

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
    ) -> None:
        self._which = which
        self._spawn = spawn
        self._environ = environ
        self._timeout_s = timeout_s if timeout_s else None
        self._label = label
        self._notify_command = tuple(notify_command)
        self._on_alert_failure = on_alert_failure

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

    async def ask(self, text: WindowText | str, *, offer_session: bool = False) -> ConfirmationDecision:
        choices = confirm_choices(offer_session=offer_session)
        ended = await self._show(_as_window(text, "Confirmation"), choices)
        if ended.kind == "unavailable":
            return ConfirmationDecision.UNAVAILABLE
        if ended.kind == "expired":
            return ConfirmationDecision.EXPIRED
        return {
            "grant": ConfirmationDecision.GRANTED,
            "grant_session": ConfirmationDecision.GRANTED_SESSION,
            "deny": ConfirmationDecision.DENIED,
        }.get(ended.tag or "", ConfirmationDecision.CANCELLED)

    async def ask_acknowledgement(self, window: WindowText) -> AcknowledgementAnswer:
        ended = await self._show(window, ACK_CHOICES)
        if ended.kind == "unavailable":
            return AcknowledgementAnswer.UNAVAILABLE
        if ended.kind == "expired":
            return AcknowledgementAnswer.EXPIRED
        return AcknowledgementAnswer.ACCEPTED if ended.tag == "accept" else AcknowledgementAnswer.REFUSED

    async def ask_origin(self, text: str, origin: str = "") -> OriginAnswer:
        ended = await self._show(origin_window(text, origin, self._label), ORIGIN_CHOICES)
        if ended.kind == "unavailable":
            return OriginAnswer.UNAVAILABLE
        if ended.kind == "expired":
            return OriginAnswer.EXPIRED
        return {"session": OriginAnswer.SESSION, "add": OriginAnswer.ADD}.get(ended.tag or "", OriginAnswer.REFUSED)

    async def _show(self, window: WindowText, choices: Choices) -> _Ended:
        """Montrer la fenêtre, attendre la réponse, tuer la fenêtre à l'échéance ou quand l'appel est abandonné. Tout ce
        qui n'est pas une réponse nette est la réponse par défaut : la fenêtre fermée, un code inattendu, un repère inconnu."""
        tool = self._tool()
        if tool is None or not self.available():
            return _Ended("unavailable")
        name, path = tool
        arguments = await self._command(name, path, window, choices)
        if arguments is None:
            return _Ended("unavailable")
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
            code = await asyncio.wait_for(process.wait(), ALERT_TIMEOUT_S)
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
        return dict(self._environ)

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
        choices = choices or confirm_choices()
        window = _as_window(text, "Confirmation")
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
        return [*command, "--default-cancel"]

    async def _help_mentions(self, path: str, arguments: list[str], option: str) -> bool:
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
            return False
        try:
            output, _ = await asyncio.wait_for(process.communicate(), HELP_TIMEOUT_S)
        except TimeoutError:
            await _kill(process)
            return False
        return option.encode() in (output or b"")


@dataclass(frozen=True)
class _Ended:
    """Comment une fenêtre s'est terminée : un choix (son repère), l'échéance, ou aucune fenêtre."""

    kind: str
    tag: str | None = None


def _ended(name: str, code: int | None, output: str, choices: Choices) -> _Ended:
    default = _Ended("chosen", choices.default)
    if name == "zenity":
        # Code 0 : le bouton « valider » ; code 1 : la réponse par défaut, Échap, la fenêtre fermée, ou un bouton
        # supplémentaire dont l'étiquette est écrite sur la sortie ; code 5 : l'échéance de zenity.
        if code == 5:
            return _Ended("expired")
        if code == 0:
            return _Ended("chosen", choices.ok)
        if code == 1:
            label = output.rstrip("\n")
            return next((_Ended("chosen", tag) for tag, extra in choices.extras if extra == label), default)
        return default
    tags = {tag for tag, _ in choices.entries}
    tag = output.strip()
    return _Ended("chosen", tag) if code == 0 and tag in tags else default


async def _kill(process: Any) -> None:
    try:
        process.kill()
    except ProcessLookupError:
        pass
    try:
        await asyncio.shield(process.wait())
    except BaseException:  # noqa: BLE001 - le signal est parti ; l'attente de la fin peut être elle-même annulée
        pass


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
    """La confirmation propre du client, employée seulement quand l'opérateur a déclaré qu'il n'approuve pas automatiquement."""

    def __init__(self, elicit: Elicit, *, announced: bool, timeout_s: float | None = None) -> None:
        self._elicit = elicit
        self._announced = announced
        self._timeout_s = timeout_s if timeout_s else None

    def available(self) -> bool:
        return self._announced

    async def ask(self, text: WindowText | str, *, offer_session: bool = False) -> ConfirmationDecision:
        if not self._announced:
            return ConfirmationDecision.UNAVAILABLE
        try:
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
    def available(self) -> bool:
        return False

    async def ask(self, text: WindowText | str, *, offer_session: bool = False) -> ConfirmationDecision:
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


async def request_confirmation(channel: Channel, request: ConfirmRequest, *, offer_session: bool = False) -> ConfirmationDecision:
    """Demander une fois, pour cette seule action ; ``offer_session`` ajoute la quatrième issue, qui vaut pour la séance, que
    l'appelant retient. Rien de la réponse n'est gardé ici."""
    if not channel.available():
        return ConfirmationDecision.UNAVAILABLE
    return await wait_reporting(channel.ask(build_window(request), offer_session=offer_session))


async def request_acknowledgement(channel: Channel, window: WindowText) -> AcknowledgementAnswer:
    """Demander à l'opérateur d'accuser son réglage ; sans fenêtre à montrer, la réponse est « indisponible »."""
    if not channel.available():
        return AcknowledgementAnswer.UNAVAILABLE
    return await wait_reporting(channel.ask_acknowledgement(window))


# --- ce que le modèle reçoit ---------------------------------------------------------------------------------------

_LOWER_TITLES = {key: value[0].lower() + value[1:] for key, value in CATEGORY_TITLES.items()}
_REFUSALS = {
    ConfirmationDecision.DENIED: (
        "confirmation_denied",
        "l'opérateur a pressé « Non » : ce geste-ci est refusé, rien n'a été exécuté ; ne le redemande pas ; "
        "le reste de la tâche continue, ou demande à l'opérateur ce qu'il veut",
        None,
    ),
    ConfirmationDecision.CANCELLED: (
        "confirmation_cancelled",
        "l'opérateur n'a pas tranché (Plus tard, Échap ou fenêtre fermée) : rien n'a été exécuté, ce n'est pas un refus ; "
        "dis dans la conversation ce que ce geste fait, et ne le redemande que lorsque l'opérateur te le dit",
        "operator_decides",
    ),
    ConfirmationDecision.EXPIRED: (
        "confirmation_expired",
        "personne n'a répondu dans le délai réglé{} : rien n'a été exécuté, ce n'est pas un refus ; "
        "attends le retour de l'opérateur et dis-lui ce que ce geste fait",
        "operator_returns",
    ),
    ConfirmationDecision.UNAVAILABLE: (
        "confirmation_unavailable",
        "aucune fenêtre de confirmation ne peut être ouverte (kdialog ou zenity et un affichage sont requis) : "
        "rien n'a été exécuté",
        "operator_installs_kdialog_or_zenity",
    ),
}


def _target(request: ConfirmRequest, mark: int | None) -> str:
    """La cible dite par le serveur : son rôle et son repère, jamais son nom, qui est un texte de la page."""
    if request.gesture == "upload_file":
        return f"fichier « {page_text(request.file_name, NAME_LIMIT)} »"
    role = _role_label(bounded_text(request.element_role, 40))
    return f"{role}, repère {mark}" if mark is not None else role


_SOURCES = {
    "mode": "le mode « {mode} » du profil",
    "confirm_each_change": "la liste confirm_each_change du profil",
    "ceiling": "le plafond des gestes sans fenêtre (limits.max_unprompted_per_hour), atteint, sans fenêtre à montrer pour demander",
    "unacknowledged": "le réglage des permissions, que l'opérateur n'a pas accusé",
}


def permission_denied(
    request: ConfirmRequest,
    *,
    category: str,
    mode: str,
    rule: str,
    mark: int | None = None,
    extra_server: Mapping[str, Any] | None = None,
) -> ToolError:
    """Le refus sans fenêtre d'un mode ou d'une règle : ce qui a refusé, la catégorie, la cible et le site."""
    if rule.startswith("rules["):
        source = f"la règle {rule} du profil (permissions.rules)"
    else:
        source = _SOURCES.get(rule, "le réglage des permissions").format(mode=mode)
    who = f"{_LOWER_TITLES[category]} — {_target(request, mark)} — sur {request.origin}"
    if request.label:
        who += f" — profil « {request.label} »"
    message = (
        f"{who} : {source} refuse ce geste (catégorie {category}), sans fenêtre : rien n'a été exécuté ; ne le redemande pas et "
        "ne cherche pas de détour ; dis à l'opérateur ce que ce geste aurait fait, c'est à lui de régler permissions dans son profil"
    )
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
) -> ToolError:
    """Le refus qui correspond à une décision autre qu'accordée : la catégorie, la cible, le site et le profil, puis le sens."""
    code, message, action = _REFUSALS[decision]
    if code == "confirmation_expired":
        message = message.format(f" ({wait_s} s, permissions.wait_s)" if wait_s else "")
    if request is not None:
        who = f"{_LOWER_TITLES[primary_category(request)]} — {_target(request, mark)} — sur {request.origin}"
        if request.label:
            who += f" — profil « {request.label} »"
        message = f"{who} : {message}"
    return ToolError(code, message, action_expected=action, extra_server=dict(extra_server or {}))
