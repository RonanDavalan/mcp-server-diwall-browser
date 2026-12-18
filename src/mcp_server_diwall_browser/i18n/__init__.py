"""Ce que l'opérateur lit, dans la langue qu'il lit : le catalogue des phrases et le choix de la langue.

Pourquoi ce module existe :
    Une fenêtre qui décide d'un paiement doit se lire dans la langue de celui qui décide. Toute phrase destinée à
    l'opérateur est écrite une seule fois par langue, dans le fichier de cette langue, sous une clé : aucun module n'en
    porte une autre. Le choix de la langue est fait ici et nulle part ailleurs.
"""

from __future__ import annotations

import contextvars
import importlib
import re
import textwrap
import unicodedata
from collections.abc import Callable, Iterator, Mapping

LANGUAGES = ("en", "fr", "de", "es", "zh")
DEFAULT_LANGUAGE = "en"
# Ce que la clé ``language`` du profil accepte : une des cinq langues, ou ``auto`` (la langue du système).
PROFILE_CHOICES = ("auto", *LANGUAGES)
LOCALE_VARIABLES = ("LC_ALL", "LC_MESSAGES", "LANG")
ELLIPSIS = "…"
# Le code de chaque langue pour la variable ``LANGUAGE`` d'un outil de fenêtre, qui choisit la langue de ses propres textes.
TOOLKIT_LANGUAGES = {"en": "en", "fr": "fr", "de": "de", "es": "es", "zh": "zh_CN"}

# Les signes qu'un texte de la page ne doit jamais pouvoir écrire dans la fenêtre : ceux dont le serveur borne sa citation, dans
# chaque langue, et ceux que les langues d'Asie de l'Est et la pleine chasse font lire comme des guillemets.
QUOTE_MARKS = frozenset(
    '«»"“”„‟‹›'
    "「」『』﹁﹂﹃﹄｢｣"
    "《》〈〉"
    "＂〝〞〟"
)

_catalogues: dict[str, dict[str, str]] = {}


def catalogue(language: str) -> Mapping[str, str]:
    """Les phrases d'une langue, chargées une fois."""
    if language not in LANGUAGES:
        raise ValueError(f"unknown language: {language!r}")
    if language not in _catalogues:
        _catalogues[language] = importlib.import_module(f".{language}", __name__).TEXTS
    return _catalogues[language]


def text(key: str, language: str, /, **fields: object) -> str:
    """La phrase de cette clé dans cette langue, ses champs remplis. Une clé inconnue ou un champ absent est une erreur."""
    return catalogue(language)[key].format(**fields)


def subset(language: str, prefix: str) -> dict[str, str]:
    """Les phrases d'une langue dont la clé commence par ``prefix``, le préfixe retiré : le jeu d'un seul sujet."""
    return {key[len(prefix) :]: phrase for key, phrase in catalogue(language).items() if key.startswith(prefix)}


# La langue dans laquelle parle le code qui n'a pas reçu la sienne en paramètre (un refus, un message d'erreur, l'assistant) :
# posée une fois par appel d'outil et une fois au lancement d'une commande de l'assistant, jamais lue dans l'environnement ici.
_current: contextvars.ContextVar[str] = contextvars.ContextVar("diwall_language", default=DEFAULT_LANGUAGE)


def use(language: str) -> None:
    """Fixe la langue des phrases dites par ``say`` dans le contexte courant."""
    if language not in LANGUAGES:
        raise ValueError(f"unknown language: {language!r}")
    _current.set(language)


def current() -> str:
    """La langue des phrases dites par ``say``."""
    return _current.get()


def say(key: str, /, **fields: object) -> str:
    """La phrase de cette clé dans la langue courante."""
    return text(key, _current.get(), **fields)


class Phrases(Mapping[str, str]):
    """Un dictionnaire de noms vers des phrases du catalogue, dites dans la langue courante à chaque lecture."""

    def __init__(self, keys: Mapping[str, str]) -> None:
        self._keys = dict(keys)

    def __getitem__(self, name: str) -> str:
        return say(self._keys[name])

    def __iter__(self) -> Iterator[str]:
        return iter(self._keys)

    def __len__(self) -> int:
        return len(self._keys)


def language_of_locale(environ: Mapping[str, str]) -> str:
    """La langue du système : la première variable non vide parmi ``LC_ALL``, ``LC_MESSAGES`` et ``LANG``.

    Toute locale ``zh*`` rend le chinois simplifié ; une langue que le catalogue n'a pas, ``C`` et ``POSIX`` rendent l'anglais,
    comme l'absence de variable (le service d'un gestionnaire de services n'en reçoit aucune).
    """
    for name in LOCALE_VARIABLES:
        value = environ.get(name, "")
        if value:
            prefix = re.split(r"[_.@-]", value, maxsplit=1)[0].lower()
            return prefix if prefix in LANGUAGES else DEFAULT_LANGUAGE
    return DEFAULT_LANGUAGE


def resolve_language(setting: str | None, environ: Mapping[str, str]) -> str:
    """La langue choisie : la clé ``language`` du profil si elle en nomme une, sinon la langue du système, sinon l'anglais."""
    if setting in LANGUAGES:
        return str(setting)
    return language_of_locale(environ)


def usable_language(language: str, *, font_check: Callable[[], bool]) -> str:
    """La langue que la fenêtre peut dessiner : le chinois se dit en anglais quand aucune police ne le dessine."""
    if language == "zh" and not font_check():
        return DEFAULT_LANGUAGE
    return language


def display_width(value: str) -> int:
    """La largeur affichée en colonnes : deux pour un caractère large ou pleine chasse, zéro pour un signe combinant."""
    width = 0
    for char in value:
        if unicodedata.combining(char) or unicodedata.category(char) in ("Mn", "Me", "Cf"):
            continue
        width += 2 if unicodedata.east_asian_width(char) in ("W", "F") else 1
    return width


def cut_to_width(value: str, limit: int | None) -> str:
    """Le texte coupé à ``limit`` colonnes au plus, suivi de « … » quand il a été coupé."""
    if limit is None or display_width(value) <= limit:
        return value
    kept: list[str] = []
    used = 0
    for char in value:
        step = display_width(char)
        if used + step > limit:
            break
        kept.append(char)
        used += step
    return "".join(kept) + ELLIPSIS


def wrap_text(value: str, limit: int, language: str) -> list[str]:
    """Le texte en lignes d'au plus ``limit`` colonnes : aux espaces pour les langues qui en ont, entre deux caractères pour le chinois.

    Une ligne chinoise ne commence jamais par une ponctuation de fermeture.
    """
    if language != "zh":
        return textwrap.wrap(value, width=limit)
    lines: list[list[str]] = []
    current: list[str] = []
    for token in re.findall(r"[（「『“《【]*[A-Za-z0-9_./:-]+[）」』”》】，。；：！？、]*|\s+|.", value):
        if display_width("".join(current) + token) > limit and "".join(current).strip():
            carried: list[str] = []
            if current and (token in _NOT_AT_LINE_START or current[-1] in _NOT_AT_LINE_END) and len(current) > 1:
                carried = [current.pop()]
            while len(current) > 1 and current[-1] in _NOT_AT_LINE_END:
                carried.insert(0, current.pop())
            lines.append(current)
            current = carried
            if token.isspace():
                continue
        current.append(token)
    if current:
        lines.append(current)
    return [text for text in ("".join(line).rstrip() for line in lines) if text]


_NOT_AT_LINE_END = frozenset("（「『“《【")
_NOT_AT_LINE_START = frozenset("，。；：！？、）」』”》】")
