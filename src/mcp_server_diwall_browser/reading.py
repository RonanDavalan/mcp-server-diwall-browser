"""Le texte entier que voit l'opérateur : paragraphes, lignes et blocs de code relus mot pour mot.

Pourquoi ce module existe :
    L'arbre d'accessibilité coupe un texte à 200 caractères et réunit en une ligne ce que la page écrit sur
    plusieurs. Pour lire un article, une réponse ou un bloc de code, le modèle demande le texte lui-même,
    lu dans les nœuds de texte du document : seul ce qu'un humain voit, jamais la valeur d'un champ, jamais
    le contenu d'un cadre d'une autre origine, et sous un plafond que l'opérateur règle.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from . import bounds
from .gate import normalize
from .origin import Origin, OriginError, origin_of_url
from .output import bounded_text, redact_text

if TYPE_CHECKING:
    from .perception import Dom, DomNode

# Un texte d'une page ne dépasse pas la limite de chaîne du point de sortie (output.PAGE_STRING_LIMIT) : au-delà,
# un bloc est rendu en morceaux consécutifs, coupés sur une fin de ligne ou une espace.
PIECE_CHARS = 3900
MAX_FRAME_DEPTH = 3
FRAME_TITLE_LIMIT = 200
# Un élément dont l'affichage est l'un de ceux-là se lit dans la ligne qui l'entoure ; tout autre ouvre un bloc.
INLINE_DISPLAYS = frozenset({"", "inline", "contents", "inline-block", "inline-flex", "inline-grid", "inline-table", "ruby", "ruby-text"})
# La mise en forme de la page qui garde les sauts de ligne, et celle qui garde aussi les espaces.
KEEP_NEWLINES = frozenset({"pre", "pre-wrap", "pre-line", "break-spaces"})
KEEP_SPACES = frozenset({"pre", "pre-wrap", "break-spaces"})
SKIPPED_TAGS = frozenset(
    {"head", "script", "style", "meta", "link", "title", "template", "noscript", "base", "input", "textarea", "select", "iframe", "frame", "datalist"}
)
HIDDEN_VISIBILITY = frozenset({"hidden", "collapse"})
TEXT_NODE = 3
ELEMENT_NODE = 1
_WHITESPACE = re.compile(r"\s+")
_MANY_SPACES = re.compile(r" {2,}")


@dataclass
class FrameText:
    title: str
    blocks: list[str]


@dataclass
class TextRead:
    blocks: list[str] = field(default_factory=list)
    frames: list[FrameText] = field(default_factory=list)
    chars: int = 0
    truncated: bool = False
    frames_read: int = 0


def read_text(
    dom: Dom,
    *,
    limit: int,
    origin: Origin,
    within: set[int] | None = None,
    contains: str | None = None,
) -> TextRead:
    """Le texte de la page, puis celui de ses cadres de la même origine, sous ``limit`` caractères au total.

    ``within`` borne la lecture aux nœuds d'une région (indices du document) ; ``contains`` ne garde que les blocs
    dont le texte entier porte ce texte, comparé comme la porte (casse, accents et espaces ignorés).
    """
    result = TextRead()
    budget = _Budget(limit)
    needle = normalize(contains)
    _read_document(dom, within=within, needle=needle, budget=budget, result=result.blocks)
    if within is None and not needle:
        _read_frames(dom, origin=origin, depth=0, budget=budget, result=result)
    result.chars = budget.used
    result.truncated = budget.truncated
    return result


class _Budget:
    """Le plafond total de caractères, partagé par la page et ses cadres."""

    def __init__(self, limit: int) -> None:
        self.limit = limit
        self.used = 0
        self.truncated = False

    def take(self, text: str) -> list[str]:
        """Le texte, en morceaux qui tiennent dans une chaîne de page et dans ce qui reste du plafond."""
        pieces: list[str] = []
        for piece in _pieces(text):
            room = self.limit - self.used if self.limit else len(piece)
            if room <= 0:
                self.truncated = True
                break
            if len(piece) > room:
                pieces.append(piece[:room])
                self.used += room
                self.truncated = True
                break
            pieces.append(piece)
            self.used += len(piece)
        return pieces


def _pieces(text: str) -> list[str]:
    pieces = []
    while len(text) > PIECE_CHARS:
        cut = max(text.rfind("\n", 0, PIECE_CHARS), text.rfind(" ", 0, PIECE_CHARS))
        cut = cut if cut > 0 else PIECE_CHARS
        pieces.append(text[:cut].rstrip())
        text = text[cut:].lstrip(" \n")
    if text:
        pieces.append(text)
    return pieces


def _read_document(dom: Dom, *, within: set[int] | None, needle: str, budget: _Budget, result: list[str]) -> None:
    for text in _blocks(dom, within):
        if needle and needle not in normalize(text):
            continue
        taken = budget.take(redact_text(text))
        result.extend(taken)
        if budget.truncated:
            return


def _blocks(dom: Dom, within: set[int] | None) -> list[str]:
    """Les blocs de texte visibles du document, dans l'ordre où la page les écrit."""
    collector = _Collector()
    from .perception import FIELD_TAGS, field_verdicts  # perception importe ce module

    secret = {index for index, verdict in field_verdicts(dom).items() if verdict.sensitive and dom.nodes[index].tag not in FIELD_TAGS}
    stack: list[tuple[Any, ...]] = [("node", child, False, False, False) for child in reversed(dom.children(dom.nodes[0]))] if dom.nodes else []
    while stack:
        entry = stack.pop()
        if entry[0] == "close":
            collector.boundary()
            continue
        _kind, node, hidden, keep_newlines, keep_spaces = entry
        if node.node_type == TEXT_NODE:
            if not hidden and dom.visible(node) and (within is None or node.index in within):
                collector.add(node.text, keep_newlines, keep_spaces)
            continue
        if node.node_type != ELEMENT_NODE:
            stack.extend(("node", child, hidden, keep_newlines, keep_spaces) for child in reversed(dom.children(node)))
            continue
        if node.tag in SKIPPED_TAGS or node.index in secret:
            continue
        if node.tag == "br":
            collector.line_break()
            continue
        style = node.styles
        visibility = style.get("visibility")
        child_hidden = hidden if not visibility else visibility in HIDDEN_VISIBILITY
        white_space = style.get("white-space")
        child_newlines = keep_newlines if not white_space else white_space in KEEP_NEWLINES
        child_spaces = keep_spaces if not white_space else white_space in KEEP_SPACES
        if style.get("display", "") not in INLINE_DISPLAYS:
            collector.boundary()
            stack.append(("close",))
        stack.extend(("node", child, child_hidden, child_newlines, child_spaces) for child in reversed(dom.children(node)))
    collector.boundary()
    return collector.blocks


class _Collector:
    def __init__(self) -> None:
        self.blocks: list[str] = []
        self._parts: list[str] = []
        self._preserved = False

    def add(self, text: str, keep_newlines: bool, keep_spaces: bool) -> None:
        if keep_newlines:
            lines = text.split("\n")
            if not keep_spaces:
                lines = [_WHITESPACE.sub(" ", line) for line in lines]
            text = "\n".join(lines)
            self._preserved = self._preserved or keep_spaces
        else:
            text = _WHITESPACE.sub(" ", text)
        self._parts.append(text)

    def line_break(self) -> None:
        self._parts.append("\n")

    def boundary(self) -> None:
        text = "".join(self._parts)
        self._parts = []
        preserved, self._preserved = self._preserved, False
        text = clean_text(text)
        if preserved:
            text = text.strip("\n")
        else:
            text = "\n".join(_MANY_SPACES.sub(" ", line).strip() for line in text.split("\n")).strip("\n")
        if text.strip():
            self.blocks.append(text)


def clean_text(text: str) -> str:
    """Le texte sans caractères de contrôle ni de format, sauf le saut de ligne et la tabulation."""
    return "".join(
        char for char in text if char in "\n\t" or unicodedata.category(char) not in ("Cc", "Cf")
    )


def _read_frames(dom: Dom, *, origin: Origin, depth: int, budget: _Budget, result: TextRead) -> None:
    """Le texte des cadres de la même origine, visibles et sans bac à sable : jamais celui d'une autre origine."""
    max_depth = bounds.of("max_frame_depth", MAX_FRAME_DEPTH)
    if (max_depth and depth >= max_depth) or budget.truncated:
        return
    for node in dom.nodes:
        if node.tag not in ("iframe", "frame") or node.node_type != ELEMENT_NODE or not dom.visible(node):
            continue
        child = dom.content_document(node)
        if child is None or not same_origin(node, child, origin):
            continue
        blocks: list[str] = []
        _read_document(child, within=None, needle="", budget=budget, result=blocks)
        result.frames_read += 1
        if blocks:
            result.frames.append(FrameText(title=bounded_text(node.attributes.get("title", ""), bounds.unless_open("max_name_chars", FRAME_TITLE_LIMIT)), blocks=blocks))
        _read_frames(child, origin=origin, depth=depth + 1, budget=budget, result=result)
        if budget.truncated:
            return


def same_origin(frame: DomNode, child: Dom, origin: Origin) -> bool:
    """Le contenu d'un cadre est-il de l'origine de la page, et lisible (pas de bac à sable qui l'isole) ?"""
    sandbox = frame.attributes.get("sandbox")
    if sandbox is not None and "allow-same-origin" not in sandbox.split():
        return False
    url = child.document_url
    if url.startswith("about:") or url == "":
        return True
    try:
        return origin_of_url(url) == origin
    except OriginError:
        return False
