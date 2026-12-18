"""Ce que le serveur fait d'un geste soumis à décision : le laisser passer, demander une fenêtre ou le refuser.

Pourquoi ce module existe :
    Le serveur détecte (la porte lit la page, ``gate``) ; ce qu'il fait d'un geste détecté est le réglage de l'opérateur :
    six modes, des règles par site, l'accusé qui garde un réglage ouvert d'être posé par autre que l'opérateur, et un
    plafond de gestes sans fenêtre. Ces règles de décision sont écrites ici et nulle part ailleurs : ``actions`` et ``status``
    les appellent, l'assistant ``setup permissions`` les redit, aucun outil du modèle n'y touche.
"""

from __future__ import annotations

import asyncio
import collections
import datetime
import functools
import hashlib
import json
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import Any

from . import i18n
from .mount import Volume, VolumeFileError
from .gate import CATEGORIES as GATE_CATEGORIES
from .operator_profile import ALL_ORIGINS, PERMISSION_CATEGORIES, PermissionRule, Permissions, Profile, grant_site_always
from .origin import Origin, OriginEntry, origin_allowed, parse_origin_pattern
from .output import ToolError

CATEGORIES = PERMISSION_CATEGORIES
RED_LIST = GATE_CATEGORIES
# Les catégories où la liste ``confirm_each_change`` de l'opérateur garde au moins une fenêtre.
FLOOR_CATEGORIES = frozenset({"edit", "submit", "dialog"})
# Du plus ouvert au plus fermé : le rang dit quelle décision l'emporte quand plusieurs s'appliquent.
RANK = MappingProxyType({"allow": 0, "ask_once": 1, "ask": 2, "deny": 3})

_RED_ASKS = dict.fromkeys(RED_LIST, "ask")
MODE_TABLE: Mapping[str, Mapping[str, str]] = MappingProxyType(
    {
        "read_only": MappingProxyType(dict.fromkeys(CATEGORIES, "deny")),
        "manual": MappingProxyType({"edit": "allow", "submit": "ask", "dialog": "ask", "upload": "ask", **_RED_ASKS}),
        "accept_submits": MappingProxyType({"edit": "allow", "submit": "allow", "dialog": "allow", "upload": "ask", **_RED_ASKS}),
        "session": MappingProxyType(
            {"edit": "allow", "submit": "ask_once", "dialog": "ask_once", "upload": "ask", **dict.fromkeys(RED_LIST, "ask_once")}
        ),
        "dont_ask": MappingProxyType({"edit": "allow", **dict.fromkeys(("submit", "dialog", "upload", *RED_LIST), "deny")}),
        "bypass": MappingProxyType(dict.fromkeys(CATEGORIES, "allow")),
    }
)
MANUAL = MODE_TABLE["manual"]
LISTS = ("allow", "ask_once", "ask", "deny")

ACK_DIR = "run"
ACK_FILE = "permissions-ack.json"
ACK_MAX_BYTES = 8192
HOUR_S = 3600.0
# Dans quel ordre une catégorie en nomme d'autres : la liste rouge d'abord, parce que c'est elle que l'opérateur ne peut pas défaire.
PRIMARY_ORDER = (*RED_LIST, "upload", "submit", "dialog", "edit")
# Les mots de la raison que le modèle et le journal lisent, quand la décision ne vient d'aucune règle écrite.
SOURCE_MODE = "mode"
SOURCE_FLOOR = "confirm_each_change"
SOURCE_UNACKNOWLEDGED = "unacknowledged"
SOURCE_CEILING = "ceiling"
SOURCE_UNLISTED = "unlisted_origin"


def limit_lines(language: str) -> tuple[str, str]:
    """Ce que la détection ne promet pas, dit à l'opérateur avant qu'il ouvre un réglage : les mêmes phrases dans la fenêtre de
    réglage et dans l'assistant, sans un mot venu d'une page ou du modèle."""
    return i18n.text("limit_1", language), i18n.text("limit_2", language)


def limit_sentence(language: str) -> str:
    return " ".join(limit_lines(language))


@dataclass(frozen=True)
class Choice:
    """La décision pour un geste d'une catégorie sur une origine, le mode en vigueur et ce qui l'a donnée (``mode``,
    ``rules[i]``, ``confirm_each_change``, ``unacknowledged``, ``ceiling``). ``held`` : une liste écrite par l'opérateur ou un
    garde-fou retient la fenêtre, qu'aucun accord pour le site ne supprime et qui n'offre donc que « non » et « cette fois »."""

    decision: str
    mode: str
    rule: str
    category: str = ""
    held: bool = False


@functools.lru_cache(maxsize=256)
def _entry(text: str) -> OriginEntry:
    return parse_origin_pattern(text)


def _covers(rule: PermissionRule, origin: Origin | None) -> bool:
    if ALL_ORIGINS in rule.origins:
        return True
    return origin_allowed(origin, (_entry(text) for text in rule.origins))


def decide(
    setting: Permissions,
    confirm_each_change: Iterable[OriginEntry],
    origin: Origin | None,
    category: str,
    *,
    acknowledged: bool = True,
) -> Choice:
    """La décision d'un geste de cette catégorie sur cette origine.

    La base est celle du mode de la première règle qui couvre l'origine et porte un mode, sinon celle du mode général ;
    les listes de catégories des règles qui couvrent l'origine la remplacent, la plus restrictive l'emportant ; la liste
    ``confirm_each_change`` garde au moins une fenêtre pour une modification, un envoi et une question de la page. Sans
    accusé, un réglage qui ouvre ce que ``manual`` demande ne décide pas moins strictement que ``manual``.
    """
    if category not in MANUAL:
        raise ValueError(f"unknown category: {category!r}")
    mode, source = setting.mode, SOURCE_MODE
    for index, rule in enumerate(setting.rules):
        if rule.mode is not None and _covers(rule, origin):
            mode, source = rule.mode, f"rules[{index}]"
            break
    decision = MODE_TABLE[mode][category]
    named: tuple[str, str] | None = None
    for index, rule in enumerate(setting.rules):
        if not _covers(rule, origin):
            continue
        for name in LISTS:
            if category in getattr(rule, name) and (named is None or RANK[name] > RANK[named[0]]):
                named = (name, f"rules[{index}]")
    if named is not None:
        decision, source = named
    held = named is not None and named[0] == "ask"
    always = always_rule(setting, origin)
    if always is not None and not held and decision in ("ask", "ask_once"):
        decision, source = "allow", f"rules[{always}]"
    if category in FLOOR_CATEGORIES and origin_allowed(origin, confirm_each_change):
        held = True
        if RANK[decision] < RANK["ask"]:
            decision, source = "ask", SOURCE_FLOOR
    if not acknowledged and opens_up(setting, ()):
        if RANK[decision] < RANK[MANUAL[category]]:
            decision, source = MANUAL[category], SOURCE_UNACKNOWLEDGED
        mode = unacknowledged_mode(mode)
    return Choice(decision, mode, source, category, held)


def always_rule(setting: Permissions, origin: Origin | None) -> int | None:
    """Le rang de la règle « Toujours » qui couvre cette origine, ou ``None``."""
    return next((index for index, rule in enumerate(setting.rules) if rule.always and _covers(rule, origin)), None)


def unacknowledged_mode(mode: str) -> str:
    """Le mode qui décide quand le réglage n'a pas son accusé : un mode qui n'ouvre rien reste lui-même (``dont_ask`` et
    ``read_only`` refusent toujours), un mode qui ouvre décide comme ``manual``."""
    opens = any(RANK[MODE_TABLE[mode][category]] < RANK[MANUAL[category]] for category in CATEGORIES)
    return "manual" if opens else mode


def require_window(choice: Choice) -> Choice:
    """Une écriture vers un site que la liste n'admet pas ouvre au moins une fenêtre, dans tous les modes, ``bypass`` compris :
    aucun mode n'ouvre un site (PRM-04). Un refus reste un refus."""
    if RANK[choice.decision] >= RANK["ask"]:
        return choice
    return Choice("ask", choice.mode, SOURCE_UNLISTED, choice.category, choice.held)


def primary(categories: Iterable[str]) -> str:
    """La catégorie qui nomme un geste qui en relève de plusieurs."""
    present = set(categories)
    return next(category for category in PRIMARY_ORDER if category in present)


def uncategorised(
    setting: Permissions, confirm_each_change: Iterable[OriginEntry], origin: Origin | None, *, acknowledged: bool = True
) -> Choice | None:
    """Un geste que rien ne catégorise n'est soumis à aucune décision, sauf si la liste ``confirm_each_change`` retient son
    origine : une fenêtre, dans tous les modes. ``None`` quand il n'est pas retenu."""
    if not origin_allowed(origin, confirm_each_change):
        return None
    return Choice("ask", decide(setting, (), origin, "edit", acknowledged=acknowledged).mode, SOURCE_FLOOR, "edit", True)


def combine(choices: Sequence[Choice]) -> Choice:
    """La plus restrictive des décisions d'un geste qui relève de plusieurs catégories ; à égalité, la première. Elle est
    retenue (``held``) dès qu'une des catégories qui demandent l'est."""
    chosen = choices[0]
    for choice in choices[1:]:
        if RANK[choice.decision] > RANK[chosen.decision]:
            chosen = choice
    held = any(choice.held and choice.decision != "allow" for choice in choices)
    return replace(chosen, held=held) if held != chosen.held else chosen


def opens_up(setting: Permissions, confirm_each_change: Iterable[OriginEntry]) -> bool:
    """Le réglage retire-t-il une fenêtre que ``manual`` ouvrirait ? Seul un tel réglage demande l'accusé de l'opérateur."""
    if any(rule.always for rule in setting.rules):
        return True
    modes = [setting.mode, *(rule.mode for rule in setting.rules if rule.mode is not None)]
    if any(RANK[MODE_TABLE[mode][category]] < RANK[MANUAL[category]] for mode in modes for category in CATEGORIES):
        return True
    return any(
        RANK[name] < RANK[MANUAL[category]]
        for rule in setting.rules
        for name in ("allow", "ask_once")
        for category in getattr(rule, name)
    )


# --- l'accusé ------------------------------------------------------------------------------------


def _origin_text(text: str) -> str:
    return text if text == ALL_ORIGINS else _entry(text).canonical


def canonical(setting: Permissions, confirm_each_change: Iterable[OriginEntry]) -> dict[str, Any]:
    """La forme canonique de ce que le réglage décide : l'ordre des règles est gardé (il compte), celui des origines et des
    catégories d'une règle ne l'est pas. L'attente et l'alerte ne décident rien et n'y entrent pas."""
    return {
        "mode": setting.mode,
        "rules": [canonical_rule(rule) for rule in setting.rules],
        "confirm_each_change": sorted({entry.canonical for entry in confirm_each_change}),
    }


def canonical_rule(rule: PermissionRule) -> dict[str, Any]:
    item: dict[str, Any] = {"origins": sorted({_origin_text(text) for text in rule.origins})}
    if rule.mode is not None:
        item["mode"] = rule.mode
    if rule.always:
        item["always"] = True
    for name in LISTS:
        if getattr(rule, name):
            item[name] = sorted(set(getattr(rule, name)))
    return item


def digest(setting: Permissions, confirm_each_change: Iterable[OriginEntry]) -> str:
    text = json.dumps(canonical(setting, confirm_each_change), sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(text.encode("ascii")).hexdigest()


def is_acknowledged(volume: Volume, setting: Permissions, confirm_each_change: Iterable[OriginEntry]) -> bool:
    """Vrai quand le réglage n'ouvre rien, quand le profil ne demande pas d'accusé (``require_ack`` faux), ou quand
    l'accusé du volume est celui de ce réglage. Un volume fermé, un accusé absent ou abîmé : faux."""
    entries = tuple(confirm_each_change)
    if not setting.require_ack or not opens_up(setting, entries):
        return True
    try:
        stored = volume.read_file(ACK_DIR, ACK_FILE, max_bytes=ACK_MAX_BYTES)
        record = json.loads(stored.data)
    except (ToolError, VolumeFileError, OSError, ValueError):
        return False
    return isinstance(record, dict) and record.get("digest") == digest(setting, entries)


def acknowledge(volume: Volume, setting: Permissions, confirm_each_change: Iterable[OriginEntry], *, channel: str) -> None:
    """Écrire l'accusé de l'opérateur pour ce réglage (condensat, date, canal : ``window`` ou ``setup``) ; lève sur un volume fermé."""
    record = {
        "digest": digest(setting, confirm_each_change),
        "at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "channel": channel,
    }
    volume.ensure_dir(ACK_DIR)
    volume.replace_file(ACK_DIR, ACK_FILE, data=(json.dumps(record, ensure_ascii=True, indent=2) + "\n").encode("ascii"))


def write_always(
    volume: Volume | None, profile: Profile, origin: Origin, *, list_it: bool, reload: Callable[[], Profile]
) -> None:
    """La réponse « Toujours » de l'opérateur : la règle du site dans le profil, puis l'accusé du réglage ainsi complété quand le
    réglage d'avant l'avait. ``list_it`` : le site entre aussi dans ``allowed_origins``. Lève quand le profil ne s'écrit pas."""
    accused = volume is not None and is_acknowledged(volume, profile.permissions, profile.confirm_each_change)
    grant_site_always(profile, origin, list_it=list_it)
    if volume is None or not accused:
        return
    written = reload()
    if not is_acknowledged(volume, written.permissions, written.confirm_each_change):
        acknowledge(volume, written.permissions, written.confirm_each_change, channel="window")


# --- le réglage dit en langue courante -----------------------------------------------------------


def _list_nouns(categories: Sequence[str], language: str) -> str:
    nouns = [i18n.text(f"perm_noun_{category}", language) for category in categories]
    if len(nouns) == 1:
        return nouns[0]
    return i18n.text("perm_list_sep", language).join(nouns[:-1]) + i18n.text("perm_list_and", language) + nouns[-1]


def _decisions_of(setting: Permissions, rule: PermissionRule | None) -> dict[str, str]:
    mode = rule.mode if rule is not None and rule.mode is not None else setting.mode
    decisions = dict(MODE_TABLE[mode])
    if rule is not None:
        for category in CATEGORIES:
            named = [name for name in LISTS if category in getattr(rule, name)]
            if named:
                decisions[category] = max(named, key=lambda name: RANK[name])
            if rule.always and decisions[category] != "deny" and "ask" not in named:
                decisions[category] = "allow"
    return decisions


def _tell(decisions: Mapping[str, str], language: str) -> str:
    """Les gestes dont la décision diffère de ``manual``, dits par décision ; ``manual`` lui-même se dit en une phrase."""
    if all(decision == "allow" for decision in decisions.values()):
        return i18n.text("perm_tell_allow_all", language)
    if all(decision == "deny" for decision in decisions.values()):
        return i18n.text("perm_tell_deny_all", language)
    parts = []
    for name in ("allow", "ask_once", "ask", "deny"):
        moved = [category for category in CATEGORIES if decisions[category] == name and decisions[category] != MANUAL[category]]
        if moved:
            parts.append(i18n.text("perm_part", language, nouns=_list_nouns(moved, language), way=i18n.text(f"perm_way_{name}", language)))
    ending = i18n.text("perm_end", language)
    if parts:
        return i18n.text("perm_parts_sep", language).join(parts) + ending
    return i18n.text("perm_everything_asked", language) + ending


def _looser(decisions: Mapping[str, str]) -> bool:
    return any(RANK[decisions[category]] < RANK[MANUAL[category]] for category in CATEGORIES)


def _where(origins: Iterable[str], language: str) -> str:
    """Les origines d'une règle, dites : « tous les sites » pour le joker, jointes par le mot « et » de la langue."""
    names = [i18n.text("perm_all_sites", language) if text == ALL_ORIGINS else text for text in origins]
    return i18n.text("perm_list_and", language).join(names)


def describe(setting: Permissions, confirm_each_change: Iterable[OriginEntry], language: str) -> list[str]:
    """Le réglage en langue courante : une ligne pour le mode général, une par règle, une par site de ``confirm_each_change``."""
    everywhere = i18n.text("perm_everywhere", language)
    lines = [i18n.text("perm_line", language, where=everywhere, tell=_tell(_decisions_of(setting, None), language))]
    for rule in setting.rules:
        where = i18n.text("perm_on", language, where=_where(rule.origins, language))
        lines.append(i18n.text("perm_line", language, where=where, tell=_tell(_decisions_of(setting, rule), language)))
    entries = [entry.canonical for entry in confirm_each_change]
    if entries:
        lines.append(i18n.text("perm_confirm_each", language, where=i18n.text("perm_list_and", language).join(entries)))
    return lines


def _same_write(lead: str, language: str) -> str:
    return i18n.text("perm_same_write", language, lead=lead)


def open_lines(setting: Permissions, confirm_each_change: Iterable[OriginEntry], language: str) -> list[str]:
    """Seulement ce qui passe sans fenêtre alors que ``manual`` en ouvrirait une : ce que l'accusé de l'opérateur couvre.

    Là où les envois partent sans fenêtre, une ligne dit au nom du site qu'un « j'aime » et une publication sont la même écriture.
    """
    lines = []
    if _looser(_decisions_of(setting, None)):
        everywhere = i18n.text("perm_everywhere", language)
        lines.append(i18n.text("perm_line", language, where=everywhere, tell=_tell(_decisions_of(setting, None), language)))
        if _decisions_of(setting, None)["submit"] == "allow":
            lines.append(_same_write(everywhere, language))
    for rule in setting.rules:
        decisions = _decisions_of(setting, rule)
        if _looser(decisions):
            where = i18n.text("perm_on", language, where=_where(rule.origins, language))
            lines.append(i18n.text("perm_line", language, where=where, tell=_tell(decisions, language)))
            if decisions["submit"] == "allow":
                lines.append(_same_write(where, language))
    return lines


# --- ce que le processus retient -------------------------------------------------------------------


class PermissionGuard:
    """Ce que le serveur retient d'un appel à l'autre, pour ce processus : les sites accordés « tant que le navigateur est
    ouvert », les gestes sans fenêtre de l'heure, l'accusé refusé. Rien de cela n'est écrit : l'arrêt du serveur l'efface, et la
    perte du navigateur efface les accords."""

    def __init__(self, *, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._grants: dict[str, None] = {}
        self._unprompted: collections.deque[float] = collections.deque()
        self._refused: set[str] = set()
        # Une seule fenêtre de réglage à la fois : deux gestes en vol ne la posent pas deux fois.
        self.acknowledgement_lock = asyncio.Lock()
        # Les gestes qui peuvent demander un accord pour la séance passent un à la fois.
        self.session_turn = asyncio.Lock()

    def has_site_grant(self, origin: Origin | None) -> bool:
        return origin is not None and origin.canonical in self._grants

    def grant_site(self, origin: Origin) -> None:
        self._grants[origin.canonical] = None

    def forget_browser_grants(self) -> None:
        """Le navigateur est parti : ce qui valait tant qu'il était ouvert ne vaut plus."""
        self._grants.clear()

    def session_grants(self) -> list[dict[str, str]]:
        """Un accord vaut pour tout le site : chaque catégorie de gestes y figure."""
        return [{"origin": origin, "category": category} for origin in self._grants for category in CATEGORIES]

    def unprompted_count(self) -> int:
        horizon = self._clock() - HOUR_S
        while self._unprompted and self._unprompted[0] < horizon:
            self._unprompted.popleft()
        return len(self._unprompted)

    def record_unprompted(self) -> None:
        self._unprompted.append(self._clock())

    def ceiling_reached(self, limit: int) -> bool:
        return limit > 0 and self.unprompted_count() >= limit

    def acknowledgement_refused(self, digest_text: str) -> bool:
        return digest_text in self._refused

    def refuse_acknowledgement(self, digest_text: str) -> None:
        self._refused.add(digest_text)
