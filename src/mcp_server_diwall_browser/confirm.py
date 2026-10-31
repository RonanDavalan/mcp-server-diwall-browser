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
import enum
import os
import re
import shutil
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any, Protocol

from .output import ToolError, bounded_text

WINDOW_TITLE = "Confirmation du serveur MCP"
GRANT_LABEL = "Autoriser"
DENY_LABEL = "Refuser"
SESSION_LABEL = "Cette séance"
ADD_LABEL = "Ajouter à la liste"
TIMEOUT_S = 90.0
HELP_TIMEOUT_S = 5.0
NAME_LIMIT = 120
DIGEST_SHOWN = 12
MAX_AMOUNTS = 3

GESTURES = {
    "click": "clic",
    "enter_key": "touche Entrée",
    "dialog_accept": "acceptation de la boîte de dialogue",
    "fill": "saisie dans un champ",
    "select_option": "choix d'une option",
    "upload_file": "envoi d'un fichier",
}
CATEGORY_LABELS = {
    "payment": "paiement",
    "deletion": "suppression irréversible",
    "secret_change": "changement de secret",
    "submit": "envoi",
}
REASONS = frozenset({"armed", "operator_setting", "dialog_question", "declared_submit", "upload"})

_NUMBER = r"\d+(?:[   .,']\d+)*"
_CURRENCY = r"(?:[€$£]|\b(?:EUR|USD|GBP|CHF)\b)"
_AMOUNT_RE = re.compile(rf"{_CURRENCY}\s?{_NUMBER}|{_NUMBER}\s?{_CURRENCY}")


class ConfirmationDecision(enum.Enum):
    GRANTED = "granted"
    DENIED = "denied"
    EXPIRED = "expired"
    UNAVAILABLE = "unavailable"


class OriginAnswer(enum.Enum):
    """La réponse de l'opérateur à la fenêtre d'une origine hors liste (``discovery``)."""

    REFUSED = "refused"
    SESSION = "session"
    ADD = "add"
    EXPIRED = "expired"
    UNAVAILABLE = "unavailable"


# Les réponses d'une fenêtre : le repère que la fenêtre rend et son étiquette. La première est le refus, réponse par
# défaut et réponse de la fenêtre fermée ; la dernière est celle que zenity place sur le bouton « valider ».
CONFIRM_CHOICES = (("deny", DENY_LABEL), ("grant", GRANT_LABEL))
ORIGIN_CHOICES = (("refuse", DENY_LABEL), ("session", SESSION_LABEL), ("add", ADD_LABEL))


@dataclass(frozen=True)
class ConfirmRequest:
    """Ce que dit la fenêtre. Chaque champ vient du navigateur ou du serveur, aucun du modèle."""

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
    # Le fichier d'un ``upload_file`` : son nom, sa taille et son empreinte SHA-256 entière, lus dans le dépôt.
    file_name: str | None = None
    file_size: int | None = None
    file_digest: str | None = None

    def __post_init__(self) -> None:
        if self.gesture not in GESTURES:
            raise ValueError(f"unknown gesture: {self.gesture!r}")
        if self.reason not in REASONS:
            raise ValueError(f"unknown reason: {self.reason!r}")
        if self.gesture == "upload_file" and (self.file_name is None or self.file_size is None or self.file_digest is None):
            raise ValueError("an upload request names its file")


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


def build_upload_text(request: ConfirmRequest) -> str:
    """Le texte de la fenêtre d'un envoi de fichier : le fichier lu dans le dépôt, le site, la destination du formulaire."""
    assert request.file_digest is not None
    lines = [
        "Envoyer un fichier à un site",
        f"Fichier : {bounded_text(request.file_name, NAME_LIMIT)}",
        f"Taille : {request.file_size} octets",
        f"Empreinte SHA-256 : {request.file_digest[:DIGEST_SHOWN]}",
        f"Site : {request.origin}",
    ]
    if request.form_target_origin:
        lines.append(f"Destination du formulaire : {request.form_target_origin}")
    lines.append("Ce fichier quitte la machine.")
    return "\n".join(lines)


def build_text(request: ConfirmRequest) -> str:
    """Le texte français de la fenêtre, construit d'après l'état lu dans le navigateur à cet instant."""
    if request.gesture == "upload_file":
        return build_upload_text(request)
    name = bounded_text(request.element_name, NAME_LIMIT)
    role = bounded_text(request.element_role, 40)
    lines = [
        f"Origine : {request.origin}",
        f"Outil : {request.tool} — geste : {GESTURES[request.gesture]}",
        f'Texte tiré de la page : {role} "{name}"',
    ]
    if request.form_target_origin:
        lines.append(f"Cible du formulaire : {request.form_target_origin}")
    if request.amounts:
        amounts = ", ".join(bounded_text(amount, 32) for amount in request.amounts[:MAX_AMOUNTS])
        lines.append(f"Montants détectés (heuristique) : {amounts}")
    if request.categories:
        lines.append("Catégories : " + ", ".join(CATEGORY_LABELS.get(c, c) for c in request.categories))
    if request.signals:
        lines.append("Signaux : " + ", ".join(request.signals))
    if request.reason == "operator_setting":
        lines.append("Demandé par le réglage de l'opérateur pour cette origine (confirm_each_change).")
    if request.reason == "declared_submit":
        lines.append("Le modèle déclare que ce geste envoie quelque chose à un tiers : candidature, message ou formulaire.")
    if request.reason == "dialog_question":
        lines.append("La page pose une question par une boîte de dialogue : l'accepter lui répond oui, sans que la page dise ce que ce oui déclenche.")
    return "\n".join(lines)


def build_origin_text(origin: str) -> str:
    """Le texte de la fenêtre d'une origine hors liste : l'origine, lue par le serveur, et des phrases fixes."""
    return "\n".join(
        [
            f"Origine : {origin}",
            "Cette origine n'est pas dans votre liste de sites autorisés ; le modèle veut la lire ou y agir.",
            f"« {DENY_LABEL} » (réponse par défaut) : rien n'en est lu.",
            f"« {SESSION_LABEL} » : lue jusqu'à l'arrêt du serveur, rien n'est écrit.",
            f"« {ADD_LABEL} » : ajoutée à allowed_origins de votre profil.",
        ]
    )


class Channel(Protocol):
    def available(self) -> bool: ...

    async def ask(self, text: str) -> ConfirmationDecision: ...


Spawn = Callable[..., Awaitable[Any]]


class NativeDialogChannel:
    """Une fenêtre kdialog ou zenity, démarrée sans interpréteur de commandes, que le serveur attend et tue."""

    def __init__(
        self,
        *,
        which: Callable[[str], str | None] = shutil.which,
        spawn: Spawn = asyncio.create_subprocess_exec,
        environ: Mapping[str, str] = os.environ,
        timeout_s: float = TIMEOUT_S,
    ) -> None:
        self._which = which
        self._spawn = spawn
        self._environ = environ
        self._timeout_s = timeout_s

    def _tool(self) -> tuple[str, str] | None:
        for name in ("kdialog", "zenity"):
            path = self._which(name)
            if path:
                return name, path
        return None

    def available(self) -> bool:
        has_display = bool(self._environ.get("WAYLAND_DISPLAY") or self._environ.get("DISPLAY"))
        return has_display and self._tool() is not None

    async def ask(self, text: str) -> ConfirmationDecision:
        ended = await self._show(text, CONFIRM_CHOICES)
        if ended.kind == "unavailable":
            return ConfirmationDecision.UNAVAILABLE
        if ended.kind == "expired":
            return ConfirmationDecision.EXPIRED
        return ConfirmationDecision.GRANTED if ended.tag == "grant" else ConfirmationDecision.DENIED

    async def ask_origin(self, text: str) -> OriginAnswer:
        ended = await self._show(text, ORIGIN_CHOICES)
        if ended.kind == "unavailable":
            return OriginAnswer.UNAVAILABLE
        if ended.kind == "expired":
            return OriginAnswer.EXPIRED
        return {"session": OriginAnswer.SESSION, "add": OriginAnswer.ADD}.get(ended.tag or "", OriginAnswer.REFUSED)

    async def _show(self, text: str, choices: tuple[tuple[str, str], ...]) -> _Ended:
        """Montrer la fenêtre, attendre la réponse, tuer la fenêtre à l'échéance. Tout ce qui n'est pas une réponse
        nette est le refus : la fenêtre fermée, un code de sortie inattendu, un repère inconnu."""
        tool = self._tool()
        if tool is None or not self.available():
            return _Ended("unavailable")
        name, path = tool
        arguments = await self._command(name, path, text, choices)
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
        try:
            output, _ = await asyncio.wait_for(process.communicate(), self._timeout_s)
        except TimeoutError:
            await _kill(process)
            return _Ended("expired")
        except BaseException:
            await _kill(process)
            raise
        return _ended(name, process.returncode, (output or b"").decode("utf-8", errors="replace"), choices)

    def _window_environment(self, name: str) -> dict[str, str]:
        """L'environnement de la fenêtre. Le rendu par défaut de zenity échoue à s'attacher à la mémoire partagée de l'écran quand
        le serveur tourne sous un autre compte que celui de la session : la fenêtre existe pour l'écran et reste invisible."""
        if name == "zenity":
            return {"GSK_RENDERER": "cairo", **self._environ}
        return dict(self._environ)

    async def _command(
        self, name: str, path: str, text: str, choices: tuple[tuple[str, str], ...] = CONFIRM_CHOICES
    ) -> list[str] | None:
        """La ligne de commande de la fenêtre, ou ``None`` quand l'outil ne sait pas placer le refus par défaut.

        kdialog n'a pas d'option de bouton par défaut (``--defaultno`` y est inconnue) et son ``--yesno`` donne le
        focus à « Oui » : la liste à choix unique, dont la première entrée est cochée, est la seule de ses fenêtres où
        Entrée comme Échap rendent le refus. Son texte y est du texte riche, où un saut de ligne n'est qu'une espace :
        les lignes sont jointes par ``<br>``, ce que la page a écrit étant échappé d'abord, montré et jamais lu
        comme balisage.
        """
        if name == "kdialog":
            command = [path, "--title", WINDOW_TITLE, "--radiolist", "<br>".join(_escape_markup(line) for line in text.split("\n"))]
            for index, (tag, label) in enumerate(choices):
                command += [tag, label, "on" if index == 0 else "off"]
            return command
        if not await self._help_mentions(path, ["--help-question"], "--default-cancel"):
            return None
        command = [
            path,
            "--question",
            f"--title={WINDOW_TITLE}",
            "--text=" + text,
            f"--ok-label={choices[-1][1]}",
            f"--cancel-label={choices[0][1]}",
        ]
        command += [f"--extra-button={label}" for _, label in choices[1:-1]]
        return [*command, "--no-markup", f"--timeout={int(self._timeout_s)}", "--default-cancel"]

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


def _ended(name: str, code: int | None, output: str, choices: tuple[tuple[str, str], ...]) -> _Ended:
    refusal = _Ended("chosen", choices[0][0])
    if name == "zenity":
        # Code 0 : le bouton « valider » ; code 1 : « Refuser », Échap, ou un bouton supplémentaire dont
        # l'étiquette est écrite sur la sortie ; code 5 : l'échéance de zenity.
        if code == 5:
            return _Ended("expired")
        if code == 0:
            return _Ended("chosen", choices[-1][0])
        if code == 1:
            label = output.rstrip("\n")
            return next((_Ended("chosen", tag) for tag, extra in choices[1:-1] if extra == label), refusal)
        return refusal
    tags = {tag for tag, _ in choices}
    tag = output.strip()
    return _Ended("chosen", tag) if code == 0 and tag in tags else refusal


async def _kill(process: Any) -> None:
    try:
        process.kill()
    except ProcessLookupError:
        pass
    await process.wait()


_MARKUP_ESCAPES = str.maketrans({"&": "&amp;", "<": "&lt;", ">": "&gt;"})


def _escape_markup(text: str) -> str:
    return text.translate(_MARKUP_ESCAPES)


Elicit = Callable[[str], Awaitable[bool | None]]


class ElicitationChannel:
    """La confirmation propre du client, employée seulement quand l'opérateur a déclaré qu'il n'approuve pas automatiquement."""

    def __init__(self, elicit: Elicit, *, announced: bool, timeout_s: float = TIMEOUT_S) -> None:
        self._elicit = elicit
        self._announced = announced
        self._timeout_s = timeout_s

    def available(self) -> bool:
        return self._announced

    async def ask(self, text: str) -> ConfirmationDecision:
        if not self._announced:
            return ConfirmationDecision.UNAVAILABLE
        try:
            answer = await asyncio.wait_for(self._elicit(text), self._timeout_s)
        except TimeoutError:
            return ConfirmationDecision.EXPIRED
        except Exception:  # noqa: BLE001 - une demande échouée n'est pas un consentement
            return ConfirmationDecision.UNAVAILABLE
        if answer is True:
            return ConfirmationDecision.GRANTED
        if answer is False:
            return ConfirmationDecision.DENIED
        return ConfirmationDecision.UNAVAILABLE


class UnavailableChannel:
    def available(self) -> bool:
        return False

    async def ask(self, text: str) -> ConfirmationDecision:
        return ConfirmationDecision.UNAVAILABLE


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


async def request_confirmation(channel: Channel, request: ConfirmRequest) -> ConfirmationDecision:
    """Demander une fois, pour cette seule action ; rien de la réponse n'est gardé pour une autre."""
    if not channel.available():
        return ConfirmationDecision.UNAVAILABLE
    return await channel.ask(build_text(request))


_REFUSALS = {
    ConfirmationDecision.DENIED: ("confirmation_denied", "l'opérateur a refusé l'action : rien n'a été exécuté", None),
    ConfirmationDecision.EXPIRED: (
        "confirmation_expired",
        "la confirmation n'a pas été donnée dans le délai : rien n'a été exécuté",
        None,
    ),
    ConfirmationDecision.UNAVAILABLE: (
        "confirmation_unavailable",
        "aucune fenêtre de confirmation ne peut être ouverte (kdialog ou zenity et un affichage sont requis) : "
        "rien n'a été exécuté",
        "operator_installs_kdialog_or_zenity",
    ),
}


def refusal(decision: ConfirmationDecision, *, extra_server: Mapping[str, Any] | None = None) -> ToolError:
    """Le refus qui correspond à une décision autre qu'accordée."""
    code, message, action = _REFUSALS[decision]
    return ToolError(code, message, action_expected=action, extra_server=dict(extra_server or {}))
