"""Décider si une origine est lue et agie : la liste du profil, et la politique que l'opérateur a choisie.

Pourquoi ce module existe :
    La liste des sites autorisés borne ce que le modèle lit, ce sur quoi il agit et les adresses où il va : aller sur
    une page que le modèle n'a pas le droit de lire ne sert qu'à y porter quelque chose. Trois politiques déplacent
    cette frontière : ``strict`` (la liste seule), ``discovery`` (l'opérateur répond dans une fenêtre à chaque origine
    nouvelle) et ``open`` (toute origine publique, et la machine et son réseau quand ``open_local`` le dit). Cette décision vit ici, à un seul endroit : la perception, les
    actions et les deux outils qui chargent une adresse l'appellent et ne comparent jamais une origine à la liste
    eux-mêmes. Une navigation que la page lance elle-même (redirection, lien cliqué) n'est pas le choix du modèle :
    son origine est jugée à la lecture.
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
from collections.abc import Callable, Mapping
from typing import Protocol

from . import bounds
from . import i18n
from .confirm import OriginAnswer, build_origin_text, wait_reporting, waiting_turn
from .mount import SETUP_COMMAND, Volume, VolumeFileError
from .operator_profile import Profile
from .origin import Origin, origin_allowed
from .output import ToolError
from .permissions import PermissionGuard, is_acknowledged, write_always

# Au plus cinq fenêtres par séance : l'opérateur qui répond par lassitude est le maillon faible.
MAX_WINDOWS = 5

_log = logging.getLogger(__name__)


class OriginWindow(Protocol):
    language: str

    def available(self) -> bool: ...

    async def ask_origin(self, text: str, origin: str = "", *, lasting: bool = True) -> OriginAnswer: ...


Record = Callable[[str, Mapping[str, str]], None]


# Les fins de nom que personne ne peut enregistrer pour le réseau public : réservées (``.local``, ``.localhost``, ``.home.arpa``,
# ``.internal``) ou d'usage privé établi des réseaux d'entreprise et de maison.
LOCAL_SUFFIXES = (
    ".localhost", ".local", ".lan", ".home.arpa", ".internal", ".corp", ".localdomain", ".intranet", ".home", ".private",
)


def is_local_origin(origin: Origin) -> bool:
    """Vrai pour une origine qui désigne la machine ou son réseau : ``localhost``, un nom sans point (il ne se résout que par le
    réseau local), les noms qui finissent par un des ``LOCAL_SUFFIXES``, et toute adresse IP littérale qui n'est pas routable
    publiquement (boucle locale, réseau privé, lien local, partage d'adresses, documentation, réservée).

    Un nom public qui résout vers une adresse privée n'est pas détecté : le serveur ne résout aucun nom.
    """
    host = origin.host.rstrip(".")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return "." not in host or host.endswith(LOCAL_SUFFIXES)
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    return not address.is_global


def is_debug_port(origin: Origin, port: int) -> bool:
    """Vrai pour le port de débogage du navigateur sur une adresse de cette machine ou de son réseau, quel que soit le
    nom qui la désigne : une page ou le modèle qui l'atteint commande le navigateur."""
    return origin.port == port and is_local_origin(origin)


def open_reaches(profile: Profile, origin: Origin) -> bool:
    """Ce que la politique ``open`` admet hors de la liste : toute origine publique, et la machine et son réseau quand
    ``open_local`` est vrai, sauf le port de débogage du navigateur."""
    if not is_local_origin(origin):
        return True
    return profile.open_local and not is_debug_port(origin, profile.browser.debug_port)


def _admit_command(origin: str) -> str:
    return f"{SETUP_COMMAND} allow {origin}"


def navigation_refused(origin: str, *, session: bool, local: bool = False) -> ToolError:
    """Le refus d'une adresse que le modèle a demandée : rien n'a été ouvert ni envoyé. Refusée pour la séance quand
    l'opérateur a répondu non dans la fenêtre ; ``local`` : une adresse de cette machine ou de son réseau, que la politique
    ``open`` elle-même laisse sur la liste."""
    if local:
        message = i18n.say("err_origin_local", origin=origin, command=_admit_command(origin))
    elif session:
        message = i18n.say("err_origin_refused_session", origin=origin, command=_admit_command(origin))
    else:
        message = i18n.say("err_origin_navigation_not_listed", origin=origin, command=_admit_command(origin))
    return ToolError("origin_not_allowed", message, extra_server={"origin": origin})


def origin_not_allowed(origin: str | None) -> ToolError:
    """Le refus d'une origine, le même pour une lecture et pour une action : il nomme l'origine et dit à l'opérateur
    ce qu'il peut faire, sans nom de fichier."""
    if origin is None:
        message = i18n.say("err_origin_unreadable")
    else:
        message = i18n.say("err_origin_not_listed", origin=origin, command=_admit_command(origin))
    return ToolError("origin_not_allowed", message, extra_server={"origin": origin})


class OriginPolicy:
    """Ce que le serveur sait des origines admises, d'un appel à l'autre.

    Le profil est relu à chaque décision : une modification de la liste ou de ``origin_policy`` prend effet sans
    redémarrage. Ce que l'opérateur a admis « tant que le navigateur est ouvert » ou « cette fois », et ce qu'il a refusé, vit
    en mémoire, avec le nombre de fenêtres montrées ; ``expire`` retire ce qui ne vaut que tant que le navigateur est ouvert.
    """

    def __init__(
        self,
        *,
        profile: Callable[[], Profile],
        window: Callable[[], OriginWindow],
        record: Record | None = None,
        guard: PermissionGuard | None = None,
        volume: Callable[[Profile], Volume] | None = None,
        expire: Callable[[], None] | None = None,
    ) -> None:
        self._guard = guard
        self._volume = volume
        self._expire = expire
        # « Cette fois seulement » : le temps de la visite, jusqu'à ce que le modèle demande un autre site.
        self._once: set[str] = set()
        self._profile = profile
        self._window = window
        self._record = record
        self._session: set[str] = set()
        self._refused: set[str] = set()
        self._windows = 0
        self._lock = asyncio.Lock()

    @property
    def session_origins(self) -> tuple[str, ...]:
        return tuple(sorted(self._session))

    def forget_browser(self) -> None:
        """Le navigateur est parti : les sites admis « tant qu'il est ouvert » et la visite en cours ne le sont plus."""
        self._session.clear()
        self._once.clear()

    def _expired(self) -> None:
        if self._expire is not None:
            self._expire()

    async def admit(self, origin: Origin | None, *, navigation: bool = False) -> bool:
        """Vrai si le modèle peut lire cette origine et y agir. Aucune origine (``about:blank``, une adresse
        illisible) n'est jamais admise. ``navigation`` : la fenêtre, si elle s'ouvre, dit que le modèle veut y aller."""
        if not isinstance(origin, Origin):
            return False
        self._expired()
        profile = self._profile()
        if origin_allowed(origin, profile.allowed_origins):
            return True
        if profile.origin_policy == "open":
            return open_reaches(profile, origin)
        if profile.origin_policy == "discovery":
            return await self._ask(origin, profile, navigation=navigation)
        return False

    async def require_navigation(self, origin: Origin) -> None:
        """Laisser le modèle ouvrir ou charger une adresse de cette origine, ou le refuser avant qu'une requête parte.

        ``strict`` : la liste seule. ``discovery`` : la fenêtre d'admission s'ouvre avant la navigation, et un refus vaut pour la
        séance. ``open`` : toute origine publique passe ; une adresse de cette machine ou de son réseau reste sur la liste,
        comme pour la lecture, sauf si ``open_local`` est vrai.
        """
        self._once &= {origin.canonical}
        if self.listed(origin):
            return
        if await self.admit(origin, navigation=True):
            return
        profile = self._profile()
        local = profile.origin_policy == "open" and is_local_origin(origin)
        if local and profile.open_local:
            raise ToolError("origin_not_allowed", i18n.say("err_origin_debug_port", origin=origin.canonical), extra_server={"origin": origin.canonical})
        raise navigation_refused(origin.canonical, session=origin.canonical in self._refused, local=local)

    def listed(self, origin: Origin | None) -> bool:
        """Cette origine est-elle admise sans rien demander ? La liste, ce que la séance a admis sous la politique ``discovery``,
        ou la politique ``open`` pour une origine publique. Aucune fenêtre ne s'ouvre : c'est la question d'une écriture déjà partie de la page."""
        if not isinstance(origin, Origin):
            return False
        self._expired()
        profile = self._profile()
        if origin_allowed(origin, profile.allowed_origins):
            return True
        if profile.origin_policy == "discovery":
            # Ce qu'une fenêtre a admis est une notion de la découverte : hors d'elle l'opérateur n'a rien admis.
            return origin.canonical in self._session or origin.canonical in self._once
        return profile.origin_policy == "open" and open_reaches(profile, origin)

    def guards_destination(self, origin: Origin | None) -> bool:
        """Une écriture de la page vers cette origine hors liste demande-t-elle une fenêtre ? Toujours, sauf quand
        ``check_destinations`` est faux ; le port de débogage du navigateur reste gardé."""
        profile = self._profile()
        if profile.check_destinations:
            return True
        return origin is not None and is_debug_port(origin, profile.browser.debug_port)

    def lets_leave(self, origin: Origin | None, *, covered: bool = False) -> bool:
        """Une écriture retenue que la décision n'a pas vue part-elle ? Vers une origine admise, ou que rien ne garde.
        ``covered`` : l'opérateur a accordé le site de l'onglet pour tout ce que sa page fait ; le port de débogage reste gardé."""
        if self.listed(origin):
            return True
        if covered and origin is not None and not is_debug_port(origin, self._profile().browser.debug_port):
            return True
        return not self.guards_destination(origin)

    async def _ask(self, origin: Origin, profile: Profile, *, navigation: bool = False) -> bool:
        key = origin.canonical
        if key in self._session or key in self._once:
            return True
        if key in self._refused:
            return False
        async with waiting_turn(self._lock):
            # Un autre appel a pu répondre pendant l'attente du verrou : une origine ne reçoit qu'une fenêtre.
            if key in self._session or key in self._once:
                return True
            most = bounds.of("max_origin_windows", MAX_WINDOWS)
            if key in self._refused or (most and self._windows >= most):
                return False
            window = self._window()
            if not window.available():
                return False
            lasting = self._lasting(profile)
            text = build_origin_text(key, language=window.language, lasting=lasting)
            answer = await wait_reporting(window.ask_origin(text, origin=key, lasting=lasting))
            if answer is OriginAnswer.UNAVAILABLE:
                return False
            self._windows += 1
            self._say("origin_decision", {"origin": key, "answer": answer.value, "policy": profile.origin_policy})
            if answer is OriginAnswer.ADD:
                self._write_always(origin, profile)
                return True
            if answer is OriginAnswer.SESSION:
                self._grant_while_open(origin)
                return True
            if answer is OriginAnswer.ONCE:
                self._once.add(key)
                return True
            self._refused.add(key)
            return False

    def _lasting(self, profile: Profile) -> bool:
        """Les réponses durables sont-elles offertes ? Pas quand le réglage des permissions attend son accusé : elles n'auraient pas d'effet."""
        if self._volume is None:
            return True
        return is_acknowledged(self._volume(profile), profile.permissions, profile.confirm_each_change)

    def _grant_while_open(self, origin: Origin) -> None:
        self._session.add(origin.canonical)
        if self._guard is not None:
            self._guard.grant_site(origin)

    def _write_always(self, origin: Origin, profile: Profile) -> None:
        """Écrire la réponse « Toujours ». Un échec ne retire pas ce que l'opérateur vient d'accorder : le site reste admis tant
        que le navigateur est ouvert, et le journal dit que le profil n'a pas été écrit."""
        try:
            volume = None if self._volume is None else self._volume(profile)
            write_always(volume, profile, origin, list_it=True, reload=self._profile)
        except (OSError, ToolError, VolumeFileError) as exc:
            _log.warning("the answer could not be written to the profile (%s)", type(exc).__name__)
            self._say("origin_not_saved", {"origin": origin.canonical, "policy": profile.origin_policy})
            self._grant_while_open(origin)

    def _say(self, event: str, changes: Mapping[str, str]) -> None:
        if self._record is not None:
            self._record(event, changes)
