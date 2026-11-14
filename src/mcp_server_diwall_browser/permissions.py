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
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

from .mount import Volume, VolumeFileError
from .gate import CATEGORIES as GATE_CATEGORIES
from .operator_profile import ALL_ORIGINS, PERMISSION_CATEGORIES, PermissionRule, Permissions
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
# Ce que la détection ne promet pas, dit à l'opérateur avant qu'il ouvre un réglage : la même phrase dans la fenêtre de réglage et
# dans l'assistant, sans un mot venu d'une page ou du modèle.
LIMIT_SENTENCE = (
    "Limite : un paiement que ni un mot, ni un champ de carte, ni la déclaration du modèle ne signalent part comme un envoi "
    "accepté, sans fenêtre. Sur un site où rien ne doit partir, refusez les envois et les paiements de ce site "
    "(règle « deny » sur payment et submit)."
)


@dataclass(frozen=True)
class Choice:
    """La décision pour un geste d'une catégorie sur une origine, le mode en vigueur et ce qui l'a donnée (``mode``,
    ``rules[i]``, ``confirm_each_change``, ``unacknowledged``, ``ceiling``)."""

    decision: str
    mode: str
    rule: str
    category: str = ""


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
    if category in FLOOR_CATEGORIES and RANK[decision] < RANK["ask"] and origin_allowed(origin, confirm_each_change):
        decision, source = "ask", SOURCE_FLOOR
    if not acknowledged and opens_up(setting, ()):
        if RANK[decision] < RANK[MANUAL[category]]:
            decision, source = MANUAL[category], SOURCE_UNACKNOWLEDGED
        mode = "manual"
    return Choice(decision, mode, source, category)


def require_window(choice: Choice) -> Choice:
    """Une écriture vers un site que la liste n'admet pas ouvre au moins une fenêtre, dans tous les modes, ``bypass`` compris :
    aucun mode n'ouvre un site (PRM-04). Un refus reste un refus."""
    if RANK[choice.decision] >= RANK["ask"]:
        return choice
    return Choice("ask", choice.mode, SOURCE_UNLISTED, choice.category)


def primary(categories: Iterable[str]) -> str:
    """La catégorie qui nomme un geste qui en relève de plusieurs."""
    present = set(categories)
    return next(category for category in PRIMARY_ORDER if category in present)


def uncategorised(setting: Permissions, confirm_each_change: Iterable[OriginEntry], origin: Origin | None) -> Choice | None:
    """Un geste que rien ne catégorise n'est soumis à aucune décision, sauf si la liste ``confirm_each_change`` retient son
    origine : une fenêtre, dans tous les modes. ``None`` quand il n'est pas retenu."""
    if not origin_allowed(origin, confirm_each_change):
        return None
    return Choice("ask", decide(setting, (), origin, "edit").mode, SOURCE_FLOOR, "edit")


def combine(choices: Sequence[Choice]) -> Choice:
    """La plus restrictive des décisions d'un geste qui relève de plusieurs catégories ; à égalité, la première."""
    chosen = choices[0]
    for choice in choices[1:]:
        if RANK[choice.decision] > RANK[chosen.decision]:
            chosen = choice
    return chosen


def opens_up(setting: Permissions, confirm_each_change: Iterable[OriginEntry]) -> bool:
    """Le réglage retire-t-il une fenêtre que ``manual`` ouvrirait ? Seul un tel réglage demande l'accusé de l'opérateur."""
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
    for name in LISTS:
        if getattr(rule, name):
            item[name] = sorted(set(getattr(rule, name)))
    return item


def digest(setting: Permissions, confirm_each_change: Iterable[OriginEntry]) -> str:
    text = json.dumps(canonical(setting, confirm_each_change), sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(text.encode("ascii")).hexdigest()


def is_acknowledged(volume: Volume, setting: Permissions, confirm_each_change: Iterable[OriginEntry]) -> bool:
    """Vrai quand le réglage n'ouvre rien, ou quand l'accusé du volume est celui de ce réglage. Un volume fermé, un accusé
    absent ou abîmé : faux."""
    entries = tuple(confirm_each_change)
    if not opens_up(setting, entries):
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


# --- le réglage dit en français courant -----------------------------------------------------------

_NOUNS = {
    "edit": "les modifications de champs",
    "submit": "les envois à un tiers",
    "dialog": "les réponses aux questions de la page",
    "upload": "les envois de fichier",
    "payment": "les paiements",
    "deletion": "les suppressions",
    "secret_change": "les changements de secret",
}
_EVERYTHING_ASKED = "une fenêtre pour chaque envoi déclaré, question de la page, fichier, paiement, suppression et changement de secret (mode « chaque geste »)"


def _list_nouns(categories: Sequence[str]) -> str:
    nouns = [_NOUNS[category] for category in categories]
    return nouns[0] if len(nouns) == 1 else ", ".join(nouns[:-1]) + " et " + nouns[-1]


def _decisions_of(setting: Permissions, rule: PermissionRule | None) -> dict[str, str]:
    mode = rule.mode if rule is not None and rule.mode is not None else setting.mode
    decisions = dict(MODE_TABLE[mode])
    if rule is not None:
        for category in CATEGORIES:
            named = [name for name in LISTS if category in getattr(rule, name)]
            if named:
                decisions[category] = max(named, key=lambda name: RANK[name])
    return decisions


def _tell(decisions: Mapping[str, str]) -> str:
    """Les gestes dont la décision diffère de ``manual``, dits par décision ; ``manual`` lui-même se dit en une phrase."""
    if all(decision == "allow" for decision in decisions.values()):
        return "rien n'est demandé, paiements, suppressions et changements de secret compris."
    if all(decision == "deny" for decision in decisions.values()):
        return "tout geste qui modifie ou envoie est refusé, sans fenêtre."
    parts = []
    for name, wording in (
        ("allow", "partent sans fenêtre"),
        ("ask_once", "demandent une fenêtre la première fois, puis plus rien sur ce site jusqu'à l'arrêt du serveur"),
        ("ask", "demandent une fenêtre à chaque fois"),
        ("deny", "sont refusés sans fenêtre"),
    ):
        moved = [category for category in CATEGORIES if decisions[category] == name and decisions[category] != MANUAL[category]]
        if moved:
            parts.append(f"{_list_nouns(moved)} {wording}")
    return ("; ".join(parts) + ".") if parts else _EVERYTHING_ASKED + "."


def _looser(decisions: Mapping[str, str]) -> bool:
    return any(RANK[decisions[category]] < RANK[MANUAL[category]] for category in CATEGORIES)


def describe(setting: Permissions, confirm_each_change: Iterable[OriginEntry]) -> list[str]:
    """Le réglage en français courant : une ligne pour le mode général, une par règle, une par site de ``confirm_each_change``."""
    lines = [f"Partout : {_tell(_decisions_of(setting, None))}"]
    for rule in setting.rules:
        where = " et ".join("tous les sites" if text == ALL_ORIGINS else text for text in rule.origins)
        lines.append(f"Sur {where} : {_tell(_decisions_of(setting, rule))}")
    entries = [entry.canonical for entry in confirm_each_change]
    if entries:
        lines.append(
            f"Sur {' et '.join(entries)} : chaque modification, envoi et question de la page demande toujours une fenêtre (confirm_each_change)."
        )
    return lines


def _same_write(lead: str) -> str:
    return (
        f"{lead}, un « j'aime » et une publication partent de la même façon : le serveur ne les distingue pas, "
        "et ouvrir les envois ouvre les deux ; le mode « Une fois par séance » garde une fenêtre."
    )


def open_lines(setting: Permissions, confirm_each_change: Iterable[OriginEntry]) -> list[str]:
    """Seulement ce qui passe sans fenêtre alors que ``manual`` en ouvrirait une : ce que l'accusé de l'opérateur couvre.

    Là où les envois partent sans fenêtre, une ligne dit au nom du site qu'un « j'aime » et une publication sont la même écriture.
    """
    lines = []
    if _looser(_decisions_of(setting, None)):
        lines.append(f"Partout : {_tell(_decisions_of(setting, None))}")
        if _decisions_of(setting, None)["submit"] == "allow":
            lines.append(_same_write("Partout"))
    for rule in setting.rules:
        decisions = _decisions_of(setting, rule)
        if _looser(decisions):
            where = " et ".join("tous les sites" if text == ALL_ORIGINS else text for text in rule.origins)
            lines.append(f"Sur {where} : {_tell(decisions)}")
            if decisions["submit"] == "allow":
                lines.append(_same_write(f"Sur {where}"))
    return lines


# --- ce que le processus retient -------------------------------------------------------------------


class PermissionGuard:
    """Ce que le serveur retient d'un appel à l'autre, pour ce processus : les accords « jusqu'à l'arrêt du serveur », les
    gestes sans fenêtre de l'heure, l'accusé refusé. Rien de cela n'est écrit : l'arrêt du serveur l'efface."""

    def __init__(self, *, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._grants: dict[tuple[str, str], None] = {}
        self._unprompted: collections.deque[float] = collections.deque()
        self._refused: set[str] = set()
        # Une seule fenêtre de réglage à la fois : deux gestes en vol ne la posent pas deux fois.
        self.acknowledgement_lock = asyncio.Lock()

    def has_session_grant(self, origin: Origin | None, category: str) -> bool:
        return origin is not None and (origin.canonical, category) in self._grants

    def grant_session(self, origin: Origin, categories: Iterable[str]) -> None:
        for category in categories:
            self._grants[(origin.canonical, category)] = None

    def session_grants(self) -> list[dict[str, str]]:
        return [{"origin": origin, "category": category} for origin, category in self._grants]

    def unprompted_count(self) -> int:
        horizon = self._clock() - HOUR_S
        while self._unprompted and self._unprompted[0] < horizon:
            self._unprompted.popleft()
        return len(self._unprompted)

    def record_unprompted(self) -> None:
        self._unprompted.append(self._clock())

    def ceiling_reached(self, limit: int) -> bool:
        return self.unprompted_count() >= limit

    def acknowledgement_refused(self, digest_text: str) -> bool:
        return digest_text in self._refused

    def refuse_acknowledgement(self, digest_text: str) -> None:
        self._refused.add(digest_text)
