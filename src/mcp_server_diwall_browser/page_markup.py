"""Du document d'une page à des unités de texte structuré : tours d'une conversation ou blocs de la page.

Pourquoi ce module existe :
    `save_page` garde le contenu d'une page sans que le modèle le lise. Ce module lit les nœuds que l'opérateur
    voit (jamais la valeur d'un champ, jamais un texte caché, jamais un cadre d'une autre origine) et en fait un
    arbre de blocs (paragraphes, titres, listes, tableaux, code) que deux rendus écrivent, en markdown et en
    html. La lecture est celle de `reading`, avec une différence : la visibilité se juge par rapport au tour et non
    à la fenêtre d'affichage, parce qu'un tour que le conteneur de défilement a remonté au-dessus de la page est
    du texte que la personne lit.

Forme des blocs : ("p", inline), ("h", niveau, inline), ("pre", langue, texte), ("list", ordonnée, [items]),
("quote", blocs), ("table", [[(en-tête, blocs), ...], ...]), ("hr",). Forme des éléments en ligne : une chaîne,
("strong", inline), ("em", inline), ("code", texte), ("a", adresse, inline), ("br",), ("img", alt, source data:
ou None), ("mark", texte).
"""

from __future__ import annotations

import hashlib
import html
import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from . import bounds as limits
from . import i18n
from .origin import Origin
from .output import INVALID_URL, needs_redaction, redact_text, sanitize_url
from .page_sites import Marker, SiteExtractor
from .perception import FIELD_TAGS, FRAME_TAGS, MIN_BOX_SIZE, MIN_OPACITY, Box, Dom, DomNode, field_verdicts
from .reading import (
    ELEMENT_NODE,
    HIDDEN_VISIBILITY,
    INLINE_DISPLAYS,
    KEEP_NEWLINES,
    KEEP_SPACES,
    SKIPPED_TAGS,
    TEXT_NODE,
    clean_text,
    same_origin,
)

if TYPE_CHECKING:
    from collections.abc import Iterator

MAX_DEPTH = 300
# Les balises dont le contenu n'est pas du texte à lire, hors celles que `reading` écarte déjà.
NON_TEXT_TAGS = frozenset({"svg", "canvas", "video", "audio", "object", "embed", "map", "math", "picture"})
OUT_OF_FLOW = frozenset({"absolute", "fixed"})
EMPHASIS = {"strong": "strong", "b": "strong", "em": "em", "i": "em"}
HEADINGS = {f"h{level}": level for level in range(1, 7)}
# Une image en `data:` plus grande que ceci n'est pas gardée ; le total d'un fichier html est borné par l'appelant.
MAX_INLINE_IMAGE_CHARS = 2_000_000
_SPACES = re.compile(r"[^\S\n]+")
_LANGUAGE = "language-"
_LANGUAGE_NAME = re.compile(r"[A-Za-z0-9+#_.-]{1,30}")
_NO_BREAK_SPACE = {0xA0: " "}


@dataclass
class Tally:
    """Ce qu'une lecture n'a pas pu garder."""

    masked: int = 0
    frames: int = 0
    images: int = 0
    # Les blocs de code qu'un éditeur de la page ne rend qu'en partie (son défilement interne est visible).
    partial: int = 0

    def add(self, other: Tally) -> None:
        self.masked += other.masked
        self.frames += other.frames
        self.images += other.images
        self.partial += other.partial


@dataclass
class Unit:
    """Un tour de conversation, ou un bloc d'une page sans extracteur."""

    key: str
    role: str | None
    variant: str | None
    blocks: list[tuple[Any, ...]]
    text_len: int
    pos: float
    box: Box | None
    keyed: bool
    tally: Tally = field(default_factory=Tally)


# --- lecture d'un sous-arbre ---------------------------------------------------------------


class _Flow:
    """Les blocs d'un sous-arbre, avec la ligne de texte en cours."""

    def __init__(self) -> None:
        self.blocks: list[tuple[Any, ...]] = []
        self.ys: list[float] = []
        self.run: list[Any] = []
        self.run_y: float | None = None

    def text(self, value: str, y: float | None, *, keep_spaces: bool) -> None:
        if not value:
            return
        if not keep_spaces and self.run and isinstance(self.run[-1], str) and self.run[-1].endswith(" ") and value.startswith(" "):
            value = value[1:]
        if self.run and isinstance(self.run[-1], str):
            self.run[-1] += value
        else:
            self.run.append(value)
        if self.run_y is None and y is not None and value.strip():
            self.run_y = y

    def inline(self, item: Any, y: float | None) -> None:
        self.run.append(item)
        if self.run_y is None and y is not None:
            self.run_y = y

    def flush(self) -> None:
        run, y = self.run, self.run_y
        self.run, self.run_y = [], None
        run = _trim(run)
        if run:
            self.emit(("p", run), y)

    def emit(self, block: tuple[Any, ...], y: float | None) -> None:
        self.blocks.append(block)
        self.ys.append(y if y is not None else (self.ys[-1] if self.ys else 0.0))


def _trim(run: list[Any]) -> list[Any]:
    """La ligne sans espaces aux bouts ; vide quand elle ne porte rien à lire."""
    items = list(run)
    while items and isinstance(items[0], str) and not items[0].strip():
        items.pop(0)
    while items and isinstance(items[-1], str) and not items[-1].strip():
        items.pop()
    if items and isinstance(items[0], str):
        items[0] = items[0].lstrip(" ")
    if items and isinstance(items[-1], str):
        items[-1] = items[-1].rstrip(" ")
    return items if any(not isinstance(item, str) or item.strip() for item in items) else []


def _edge_spaces(run: list[Any]) -> tuple[str, str]:
    """L'espace qu'un élément en ligne porte à son début et à sa fin : elle appartient à la phrase autour de lui."""
    first = run[0] if run and isinstance(run[0], str) else ""
    last = run[-1] if run and isinstance(run[-1], str) else ""
    return (" " if first[:1].isspace() else ""), (" " if last[-1:].isspace() else "")


@dataclass
class _Ctx:
    keep_newlines: bool = False
    keep_spaces: bool = False
    out_of_flow: bool = False
    hidden: bool = False
    depth: int = 0


class Reader:
    """Lit un document en blocs ; chaque instance est liée à un document, à une origine et à une borne de lecture."""

    def __init__(
        self, dom: Dom, origin: Origin, *, skipped: tuple[Marker, ...] = (), language_after: tuple[str, ...] = ()
    ) -> None:
        self.dom = dom
        self.origin = origin
        self.skipped = skipped
        self.language_after = language_after
        self.bounds: Box | None = None
        self.tally = Tally()
        self.sensitive = {
            index for index, verdict in field_verdicts(dom).items() if verdict.sensitive and dom.nodes[index].box is not None
        }

    # --- ce qui se lit ----------------------------------------------------------------

    def shown(self, node: DomNode, ctx: _Ctx) -> bool:
        """Le nœud est-il rendu à une personne ? Une boîte, ni caché, ni transparent, ni minuscule, dans la page."""
        dom, box = self.dom, node.box
        if ctx.hidden or box is None or not box.finite():
            return False
        if node.styles.get("visibility") in HIDDEN_VISIBILITY:
            return False
        if round(dom.effective_opacity(node), 9) <= MIN_OPACITY:
            return False
        if box.width < MIN_BOX_SIZE or box.height < MIN_BOX_SIZE:
            return False
        if box.right <= 0 or box.x >= dom.content_width:
            return False
        if self.bounds is None:
            return self._within_page(node)
        if ctx.out_of_flow:
            return box.bottom > self.bounds.y - 1 and box.y < self.bounds.bottom + 1
        return True

    def _within_page(self, node: DomNode) -> bool:
        """Dans la hauteur de la page, ou dans celle du contenu du conteneur qui défile et le porte.

        Ce qu'un conteneur a fait sortir de la fenêtre reste lisible à une personne qui le fait défiler ; ce qu'une
        page pose hors de ce contenu ne l'est pas.
        """
        box = node.box
        assert box is not None
        parent = node.parent
        while parent >= 0:
            holder = self.dom.nodes[parent]
            scroll = self.dom.scrollers.get(parent)
            if scroll is not None and holder.box is not None:
                top = holder.box.y - scroll[0]
                return box.bottom > top and box.y < top + scroll[1] and self._within_page(holder)
            parent = holder.parent
        return not (box.bottom <= 0 or box.y >= self.dom.content_height)

    def _skipped(self, node: DomNode) -> bool:
        return any(marker.matches(node) for marker in self.skipped)

    # --- parcours ---------------------------------------------------------------------

    def read(self, root: DomNode, *, bounds: Box | None = None) -> _Flow:
        """Les blocs sous ce nœud ; ``bounds`` est la boîte du tour, ``None`` quand la page entière se lit."""
        self.bounds = bounds
        self.tally = Tally()
        flow = _Flow()
        with limits.deep_recursion(len(self.dom.nodes)):
            self._children(root, flow, _Ctx())
        flow.flush()
        return flow

    def _children(self, node: DomNode, flow: _Flow, ctx: _Ctx) -> None:
        for child in self.dom.children(node):
            self._visit(child, flow, ctx)

    def _visit(self, node: DomNode, flow: _Flow, ctx: _Ctx) -> None:
        if ctx.depth > (limits.of("max_markup_depth", MAX_DEPTH) or ctx.depth):
            return
        if node.node_type == TEXT_NODE:
            self._text(node, flow, ctx)
            return
        if node.node_type != ELEMENT_NODE:
            self._children(node, flow, _replace(ctx, depth=ctx.depth + 1))
            return
        tag = node.tag
        if tag.startswith(":") or tag in NON_TEXT_TAGS or (tag in SKIPPED_TAGS and tag not in FIELD_TAGS and tag not in FRAME_TAGS):
            return
        if self._skipped(node) or node.styles.get("display") == "none":
            return
        if node.index in self.sensitive:
            flow.inline(("mark", i18n.say("mark_masked")), node.box.y if node.box else None)
            self.tally.masked += 1
            return
        if tag in FIELD_TAGS:
            return
        if tag in FRAME_TAGS:
            self._frame(node, flow)
            return
        style = node.styles
        visibility = style.get("visibility")
        white_space = style.get("white-space")
        inner = _Ctx(
            keep_newlines=ctx.keep_newlines if not white_space else white_space in KEEP_NEWLINES,
            keep_spaces=ctx.keep_spaces if not white_space else white_space in KEEP_SPACES,
            out_of_flow=ctx.out_of_flow or style.get("position") in OUT_OF_FLOW,
            hidden=ctx.hidden if not visibility else visibility in HIDDEN_VISIBILITY,
            depth=ctx.depth + 1,
        )
        y = node.box.y if node.box is not None else None
        if tag == "br":
            flow.inline(("br",), y)
        elif tag == "hr":
            flow.flush()
            flow.emit(("hr",), y)
        elif tag == "pre":
            self._pre(node, flow, inner)
        elif tag in HEADINGS:
            flow.flush()
            sub = self._sub(node, inner)
            run = _trim(sub.run)
            if run:
                flow.emit(("h", HEADINGS[tag], run), sub.run_y if sub.run_y is not None else y)
        elif tag in ("ul", "ol"):
            self._list(node, flow, inner)
        elif tag == "blockquote":
            flow.flush()
            sub = self.read_under(node, inner)
            if sub.blocks:
                flow.emit(("quote", sub.blocks), sub.ys[0] if sub.ys else y)
        elif tag == "table":
            self._table(node, flow, inner)
        elif tag == "img":
            self._image(node, flow, inner)
        elif tag == "a":
            self._link(node, flow, inner)
        elif tag == "code":
            text = self._plain(node, inner, keep_all=True)
            if text:
                flow.inline(("code", text), y)
        elif tag in EMPHASIS:
            sub = self._sub(node, inner)
            run = _trim(sub.run)
            before, after = _edge_spaces(sub.run)
            flow.text(before, None, keep_spaces=False)
            if run:
                flow.inline((EMPHASIS[tag], run), sub.run_y if sub.run_y is not None else y)
            flow.text(after, None, keep_spaces=False)
        elif style.get("display", "") in INLINE_DISPLAYS:
            self._children(node, flow, inner)
        else:
            flow.flush()
            self._children(node, flow, inner)
            flow.flush()

    # --- texte ------------------------------------------------------------------------

    def _text(self, node: DomNode, flow: _Flow, ctx: _Ctx) -> None:
        # Une espace repliée en fin de ligne n'a pas de boîte : elle sépare pourtant les deux mots.
        if not ctx.keep_spaces and not ctx.keep_newlines and node.text and node.text.isspace():
            flow.text(" ", None, keep_spaces=False)
            return
        if not self.shown(node, ctx):
            return
        raw = node.text
        if needs_redaction(raw):
            flow.inline(("mark", i18n.say("mark_masked")), node.box.y if node.box else None)
            self.tally.masked += 1
            return
        flow.text(_normalise(raw, ctx.keep_newlines, ctx.keep_spaces), node.box.y if node.box else None, keep_spaces=ctx.keep_spaces)

    def _plain(self, node: DomNode, ctx: _Ctx, *, keep_all: bool = False) -> str:
        """Le texte brut des nœuds rendus sous ce nœud, sauts de ligne et espaces gardés."""
        pieces: list[str] = []
        stack: list[tuple[DomNode, _Ctx]] = [(node, ctx)]
        while stack:
            current, state = stack.pop()
            if state.depth > (limits.of("max_markup_depth", MAX_DEPTH) or state.depth):
                continue
            if current.node_type == TEXT_NODE:
                if self.shown(current, state):
                    text = current.text
                    if needs_redaction(text):
                        self.tally.masked += 1
                        text = i18n.say("mark_masked")
                    pieces.append(clean_text(text))
                continue
            if current.node_type == ELEMENT_NODE:
                if current.tag == "br":
                    pieces.append("\n")
                    continue
                if current.index in self.sensitive:
                    self.tally.masked += 1
                    pieces.append(i18n.say("mark_masked"))
                    continue
                if (
                    current.tag.startswith(":")
                    or current.tag in NON_TEXT_TAGS
                    or current.tag in FIELD_TAGS
                    or current.tag in FRAME_TAGS
                    or (current.tag in SKIPPED_TAGS)
                    or self._skipped(current)
                    or current.styles.get("display") == "none"
                ):
                    continue
                visibility = current.styles.get("visibility")
                state = _replace(
                    state,
                    hidden=state.hidden if not visibility else visibility in HIDDEN_VISIBILITY,
                    out_of_flow=state.out_of_flow or current.styles.get("position") in OUT_OF_FLOW,
                    depth=state.depth + 1,
                )
            else:
                state = _replace(state, depth=state.depth + 1)
            stack.extend((child, state) for child in reversed(self.dom.children(current)))
        text = "".join(pieces)
        return text if keep_all else text.strip("\n")

    # --- structures -------------------------------------------------------------------

    def _sub(self, node: DomNode, ctx: _Ctx) -> _Flow:
        """Le contenu en ligne d'un nœud, lu dans une ligne à part."""
        sub = _Flow()
        self._children(node, sub, ctx)
        # Un bloc dans un contenu en ligne (un paragraphe dans un titre) se lit à la suite, séparé par une espace.
        before: list[Any] = []
        for block in sub.blocks:
            if block[0] == "p":
                before.extend([*block[1], " "])
        sub.run = before + sub.run
        sub.blocks, sub.ys = [], []
        return sub

    def read_under(self, node: DomNode, ctx: _Ctx) -> _Flow:
        flow = _Flow()
        self._children(node, flow, ctx)
        flow.flush()
        return flow

    def _pre(self, node: DomNode, flow: _Flow, ctx: _Ctx) -> None:
        flow.flush()
        kept = _replace(ctx, keep_newlines=True, keep_spaces=True)
        editor = next((item for item in _below(self.dom, node) if "monaco-editor" in item.attributes.get("class", "").split()), None)
        if editor is not None:
            text = self._editor_text(editor, kept)
        else:
            text = self._plain(node, kept, keep_all=True)
        text = text.translate(_NO_BREAK_SPACE).strip("\n")
        if not text.strip():
            return
        flow.emit(("pre", _language(self.dom, node, self.language_after), text), node.box.y if node.box else None)

    def _editor_text(self, editor: DomNode, ctx: _Ctx) -> str:
        """Le code d'un éditeur de la page : ses lignes, dans l'ordre de leur place, jamais les numéros de ligne.

        Un éditeur de ce genre garde ses lignes dans le désordre et ne rend que celles qui sont en vue ; un défilement
        interne visible dit qu'il en cache : le bloc est alors compté comme gardé en partie.
        """
        members = list(_below(self.dom, editor))
        lines = [item for item in members if "view-line" in item.attributes.get("class", "").split()]
        lines.sort(key=lambda item: (item.box is None, item.box.y if item.box is not None else 0.0))
        if any(
            {"scrollbar", "vertical"} <= set(item.attributes.get("class", "").split())
            and "invisible" not in item.attributes.get("class", "").split()
            for item in members
        ):
            self.tally.partial += 1
        return "\n".join(self._plain(line, ctx, keep_all=True).strip("\n") for line in lines)

    def _list(self, node: DomNode, flow: _Flow, ctx: _Ctx) -> None:
        flow.flush()
        items: list[list[tuple[Any, ...]]] = []
        first_y: float | None = None
        for item in self._list_items(node):
            sub = self.read_under(item, _replace(ctx, depth=ctx.depth + 1))
            if sub.blocks:
                items.append(sub.blocks)
                if first_y is None:
                    first_y = sub.ys[0]
        if items:
            flow.emit(("list", node.tag == "ol", items), first_y if first_y is not None else (node.box.y if node.box else None))

    def _list_items(self, node: DomNode) -> Iterator[DomNode]:
        stack = list(reversed(self.dom.children(node)))
        while stack:
            current = stack.pop()
            if current.node_type == ELEMENT_NODE and current.tag == "li":
                yield current
            elif current.node_type == ELEMENT_NODE and current.tag in ("ul", "ol"):
                continue
            else:
                stack.extend(reversed(self.dom.children(current)))

    def _table(self, node: DomNode, flow: _Flow, ctx: _Ctx) -> None:
        flow.flush()
        rows: list[list[tuple[bool, list[tuple[Any, ...]]]]] = []
        for row in self._descendants(node, ("tr",), stop=("table",)):
            cells = []
            for cell in self._descendants(row, ("td", "th"), stop=("table", "tr")):
                sub = self.read_under(cell, _replace(ctx, depth=ctx.depth + 1))
                cells.append((cell.tag == "th", sub.blocks))
            if cells:
                rows.append(cells)
        if rows:
            flow.emit(("table", rows), node.box.y if node.box else None)

    def _descendants(self, node: DomNode, tags: tuple[str, ...], stop: tuple[str, ...]) -> Iterator[DomNode]:
        stack = list(reversed(self.dom.children(node)))
        while stack:
            current = stack.pop()
            if current.node_type == ELEMENT_NODE and current.tag in tags:
                yield current
            elif current.node_type == ELEMENT_NODE and current.tag in stop:
                continue
            else:
                stack.extend(reversed(self.dom.children(current)))

    def _link(self, node: DomNode, flow: _Flow, ctx: _Ctx) -> None:
        href = node.attributes.get("href", "").strip()
        sub = self._sub(node, ctx)
        run = _trim(sub.run)
        before, after = _edge_spaces(sub.run)
        flow.text(before, None, keep_spaces=False)
        if run:
            address = sanitize_url(href) if href.lower().startswith(("http://", "https://")) else ""
            if address and address != INVALID_URL:
                flow.inline(("a", address, run), sub.run_y)
            else:
                for item in run:
                    flow.inline(item, sub.run_y)
        flow.text(after, None, keep_spaces=False)

    def _image(self, node: DomNode, flow: _Flow, ctx: _Ctx) -> None:
        if not self.shown(node, ctx):
            return
        source = node.attributes.get("src", "")
        kept = source if source.startswith("data:image/") and len(source) <= (limits.of("save_page_max_image_chars", MAX_INLINE_IMAGE_CHARS) or len(source)) else None
        if kept is None:
            self.tally.images += 1
        alt = clean_text(node.attributes.get("alt", "")).strip()
        flow.inline(("img", redact_text(alt), kept), node.box.y if node.box else None)

    def _frame(self, node: DomNode, flow: _Flow) -> None:
        if node.box is None or not self.dom.paints(node):
            return
        child = self.dom.content_document(node)
        if child is None or not same_origin(node, child, self.origin):
            flow.flush()
            flow.emit(("p", [("mark", i18n.say("mark_frame"))]), node.box.y)
            self.tally.frames += 1
            return
        inner = Reader(child, self.origin, skipped=self.skipped, language_after=self.language_after)
        body = next((item for item in child.nodes if item.tag == "body" and item.node_type == ELEMENT_NODE), None)
        sub = inner.read(body if body is not None else child.nodes[0]) if child.nodes else _Flow()
        self.tally.add(inner.tally)
        flow.flush()
        for block, y in zip(sub.blocks, sub.ys, strict=True):
            flow.emit(block, node.box.y if node.box else y)


def _replace(ctx: _Ctx, **changes: Any) -> _Ctx:
    return _Ctx(**{**ctx.__dict__, **changes})


def _normalise(text: str, keep_newlines: bool, keep_spaces: bool) -> str:
    if keep_newlines:
        lines = text.split("\n")
        if not keep_spaces:
            lines = [_SPACES.sub(" ", line) for line in lines]
        text = "\n".join(lines)
    else:
        text = re.sub(r"\s+", " ", text)
    return clean_text(text)


def _language(dom: Dom, node: DomNode, after: tuple[str, ...] = ()) -> str:
    """La langue d'un bloc de code : une classe `language-...` sur le bloc ou son `code`, ou le mot qui suit, dans la classe d'un
    de ses éléments, l'un des mots que le site de l'extracteur désigne."""
    for candidate in (node, *(child for child in dom.children(node) if child.node_type == ELEMENT_NODE and child.tag == "code")):
        for token in candidate.attributes.get("class", "").split():
            if token.startswith(_LANGUAGE) and _LANGUAGE_NAME.fullmatch(token[len(_LANGUAGE) :]):
                return token[len(_LANGUAGE) :]
    if after:
        for item in _below(dom, node):
            tokens = item.attributes.get("class", "").split()
            for position, token in enumerate(tokens[:-1]):
                if token in after and _LANGUAGE_NAME.fullmatch(tokens[position + 1]):
                    return tokens[position + 1]
    return ""


# --- texte brut et empreinte ---------------------------------------------------------------


def plain_text(blocks: list[tuple[Any, ...]]) -> str:
    """Le texte d'une suite de blocs sans balisage, pour mesurer et pour reconnaître."""
    return "\n".join(_block_text(block) for block in blocks)


def _block_text(block: tuple[Any, ...]) -> str:
    kind = block[0]
    if kind in ("p", "h"):
        return _inline_text(block[-1])
    if kind == "pre":
        return block[2]
    if kind == "list":
        return "\n".join(plain_text(item) for item in block[2])
    if kind == "quote":
        return plain_text(block[1])
    if kind == "table":
        return "\n".join(" ".join(plain_text(cell[1]) for cell in row) for row in block[1])
    return ""


def _inline_text(run: list[Any]) -> str:
    parts = []
    for item in run:
        if isinstance(item, str):
            parts.append(item)
        elif item[0] in ("strong", "em"):
            parts.append(_inline_text(item[1]))
        elif item[0] == "code":
            parts.append(item[1])
        elif item[0] == "a":
            parts.append(_inline_text(item[2]))
        elif item[0] == "br":
            parts.append("\n")
        elif item[0] == "img":
            parts.append(item[1])
        elif item[0] == "mark":
            parts.append(item[1])
    return "".join(parts)


def fingerprint(role: str | None, blocks: list[tuple[Any, ...]]) -> str:
    return "fp:" + hashlib.sha256(f"{role or ''}\0{plain_text(blocks)}".encode()).hexdigest()[:24]


# --- unités --------------------------------------------------------------------------------


def turn_units(dom: Dom, origin: Origin, extractor: SiteExtractor, within: set[int] | None = None) -> list[Unit]:
    """Les tours de la conversation, dans l'ordre de la page ; un tour sans boîte n'est pas rendu et n'est pas gardé."""
    units = []
    reader = Reader(dom, origin, skipped=extractor.skipped, language_after=extractor.language_after)
    for turn in extractor.turns(dom):
        if turn.box is None or (within is not None and turn.index not in within):
            continue
        blocks = reader.read(turn, bounds=turn.box).blocks
        tally = reader.tally
        role = _role(dom, turn, extractor)
        identifier = _identifier(dom, turn, extractor)
        parent = dom.parent(turn)
        offset = turn.box.y - (parent.box.y if parent is not None and parent.box is not None else 0.0)
        units.append(
            Unit(
                key=f"id:{identifier}" if identifier else fingerprint(role, blocks),
                role=role,
                variant=next((label for css, label in extractor.variant_classes if css in turn.attributes.get("class", "").split()), None),
                blocks=[_redacted(block) for block in blocks],
                text_len=len(plain_text(blocks).strip()),
                pos=offset,
                box=turn.box,
                keyed=bool(identifier),
                tally=tally,
            )
        )
    return units


def page_units(dom: Dom, origin: Origin, within: set[int] | None = None) -> list[Unit]:
    """Les blocs de la page entière, quand le site n'a pas d'extracteur ; ``within`` les borne aux nœuds d'une région."""
    body = next((node for node in dom.nodes if node.tag == "body" and node.node_type == ELEMENT_NODE), None)
    if body is None and not dom.nodes:
        return []
    reader = Reader(dom, origin)
    if within is None:
        roots = [body if body is not None else dom.nodes[0]]
    else:
        roots = [node for node in dom.nodes if node.index in within and node.parent not in within]
    blocks: list[tuple[Any, ...]] = []
    ys: list[float] = []
    tally = Tally()
    for root in roots:
        flow = reader.read(root)
        tally.add(reader.tally)
        blocks.extend(flow.blocks)
        ys.extend(flow.ys)
    units = []
    for block, y in zip(blocks, ys, strict=True):
        redacted = _redacted(block)
        units.append(Unit(key=fingerprint(None, [redacted]), role=None, variant=None, blocks=[redacted], text_len=len(plain_text([redacted]).strip()), pos=y, box=None, keyed=False))
    if units:
        units[0].tally = tally
    return units


def _role(dom: Dom, turn: DomNode, extractor: SiteExtractor) -> str | None:
    nodes = [turn, *_below(dom, turn)]
    if extractor.role_attribute:
        for node in nodes:
            value = node.attributes.get(extractor.role_attribute, "").strip().lower()
            if value:
                return value[: limits.unless_open("max_name_chars", 32)]
    for css, role in extractor.role_classes:
        if any(css in node.attributes.get("class", "").split() for node in nodes):
            return role
    return None


def _identifier(dom: Dom, turn: DomNode, extractor: SiteExtractor) -> str:
    for marker, attribute in extractor.id_sources:
        node = turn if marker is None else next((item for item in _below(dom, turn) if marker.matches(item)), None)
        value = node.attributes.get(attribute, "").strip() if node is not None else ""
        if value:
            return value[: limits.unless_open("max_name_chars", 200)]
    return ""


def _below(dom: Dom, node: DomNode) -> Iterator[DomNode]:
    stack = list(reversed(dom.children(node)))
    while stack:
        current = stack.pop()
        if current.node_type == ELEMENT_NODE:
            yield current
        stack.extend(reversed(dom.children(current)))


def _redacted(block: tuple[Any, ...]) -> tuple[Any, ...]:
    """Le bloc avec chaque secret enregistré remplacé par son marqueur, jusque dans les chaînes les plus profondes."""
    return tuple(_redact_part(part) for part in block)


def _redact_part(part: Any) -> Any:
    if isinstance(part, str):
        return redact_text(part)
    if isinstance(part, tuple):
        return tuple(_redact_part(item) for item in part)
    if isinstance(part, list):
        return [_redact_part(item) for item in part]
    return part


# --- rendu markdown ------------------------------------------------------------------------


def render_markdown_blocks(blocks: list[tuple[Any, ...]], *, heading_shift: int = 0) -> str:
    return "\n\n".join(text for text in (_md_block(block, heading_shift) for block in blocks) if text)


def _md_block(block: tuple[Any, ...], shift: int) -> str:
    kind = block[0]
    if kind == "p":
        return _md_inline(block[1]).strip()
    if kind == "h":
        return "#" * min(6, block[1] + shift) + " " + " ".join(_md_inline(block[2]).splitlines()).strip()
    if kind == "pre":
        fence = "`" * max(3, _longest_run(block[2], "`") + 1)
        return f"{fence}{_FENCE_INFO.sub('', block[1])}\n{block[2]}\n{fence}"
    if kind == "list":
        return _md_list(block[1], block[2], shift)
    if kind == "quote":
        inner = render_markdown_blocks(block[1], heading_shift=shift)
        return "\n".join(("> " + line).rstrip() for line in inner.split("\n"))
    if kind == "table":
        return _md_table(block[1])
    if kind == "hr":
        return "---"
    return ""


def _md_list(ordered: bool, items: list[list[tuple[Any, ...]]], shift: int) -> str:
    lines = []
    for number, item in enumerate(items, start=1):
        marker = f"{number}. " if ordered else "- "
        indent = " " * len(marker)
        body = _md_item(item, shift).split("\n")
        lines.append(marker + body[0])
        lines.extend((indent + line) if line else line for line in body[1:])
    return "\n".join(lines)


def _md_item(item: list[tuple[Any, ...]], shift: int) -> str:
    """Le contenu d'un élément de liste : une sous-liste suit son paragraphe sans ligne vide."""
    parts: list[str] = []
    for index, block in enumerate(item):
        text = _md_block(block, shift)
        if not text:
            continue
        parts.append(("\n" if block[0] == "list" and index > 0 else "\n\n") + text if parts else text)
    return "".join(parts)


def _md_table(rows: list[list[tuple[bool, list[tuple[Any, ...]]]]]) -> str:
    width = max(len(row) for row in rows)

    def cells(row: list[tuple[bool, list[tuple[Any, ...]]]]) -> str:
        values = [_md_cell(cell[1]) for cell in row] + [""] * (width - len(row))
        return "| " + " | ".join(values) + " |"

    lines = [cells(rows[0]), "| " + " | ".join("---" for _ in range(width)) + " |"]
    lines.extend(cells(row) for row in rows[1:])
    return "\n".join(lines)


def _md_cell(blocks: list[tuple[Any, ...]]) -> str:
    return "\\|".join(" ".join(render_markdown_blocks(blocks).split()).split("|"))


# Ce qu'un texte de la page garde de sa syntaxe s'il entre tel quel dans le Markdown : une image distante (``![x](adresse)``), un lien
# de référence ou du HTML brut (``<img>``) font charger une adresse choisie par la page quand un lecteur ouvre le fichier. Les crochets
# et les chevrons échappés ferment les trois ; le pipe est échappé par la cellule d'un tableau, qui le connaît.
_MD_SYNTAX = re.compile(r"([\\`*_\[\]<>])")
_LINK_UNSAFE = {"(": "%28", ")": "%29", " ": "%20", "<": "%3C", ">": "%3E", "`": "%60", "\\": "%5C", "\n": "%0A", "\t": "%09"}
_FENCE_INFO = re.compile(r"[^A-Za-z0-9_+.#-]")


def _md_escape(text: str) -> str:
    return _MD_SYNTAX.sub(r"\\\1", text)


def _md_address(address: str) -> str:
    return "".join(_LINK_UNSAFE.get(char, char) for char in address)


def _md_inline(run: list[Any]) -> str:
    out = []
    for item in run:
        if isinstance(item, str):
            out.append("  \n".join(_md_escape(item).split("\n")))
        elif item[0] == "strong":
            out.append("**" + _md_inline(item[1]).strip() + "**")
        elif item[0] == "em":
            out.append("*" + _md_inline(item[1]).strip() + "*")
        elif item[0] == "code":
            fence = "`" * (_longest_run(item[1], "`") + 1)
            pad = " " if item[1].startswith("`") or item[1].endswith("`") else ""
            out.append(f"{fence}{pad}{item[1]}{pad}{fence}")
        elif item[0] == "a":
            out.append("[" + _md_inline(item[2]).strip() + "](" + _md_address(item[1]) + ")")
        elif item[0] == "br":
            out.append("  \n")
        elif item[0] == "img":
            out.append(f"[image : {_md_escape(item[1])}]" if item[1] else "[image]")
        elif item[0] == "mark":
            out.append(item[1])
    return "".join(out)


def _longest_run(text: str, char: str) -> int:
    best = current = 0
    for letter in text:
        current = current + 1 if letter == char else 0
        best = max(best, current)
    return best


# --- rendu html ----------------------------------------------------------------------------

HTML_STYLE = (
    "body{font:16px/1.55 system-ui,sans-serif;max-width:52rem;margin:2rem auto;padding:0 1rem;color:#222;background:#fff}"
    "section.turn{border-top:1px solid #ccc;padding-top:.5rem;margin-top:1.5rem}"
    "section.turn>h2{font-size:1rem;color:#555}"
    "pre{background:#f4f4f4;padding:.75rem;overflow:auto;white-space:pre-wrap}"
    "code{background:#f4f4f4;padding:0 .2em}pre code{padding:0}"
    "table{border-collapse:collapse}td,th{border:1px solid #bbb;padding:.25rem .5rem}"
    "blockquote{border-left:3px solid #bbb;margin-left:0;padding-left:1rem;color:#444}"
    ".mark{background:#eee;color:#555}"
    "@media (prefers-color-scheme:dark){body{background:#1b1b1b;color:#ddd}pre,code{background:#2a2a2a}"
    "td,th,section.turn{border-color:#555}blockquote{color:#bbb}section.turn>h2{color:#aaa}.mark{background:#333;color:#aaa}}"
)
HTML_POLICY = "default-src 'none'; img-src data:; style-src 'unsafe-inline'"


def render_html_blocks(blocks: list[tuple[Any, ...]], *, heading_shift: int = 0) -> str:
    return "\n".join(text for text in (_html_block(block, heading_shift) for block in blocks) if text)


def _html_block(block: tuple[Any, ...], shift: int) -> str:
    kind = block[0]
    if kind == "p":
        return "<p>" + _html_inline(block[1]) + "</p>"
    if kind == "h":
        level = min(6, block[1] + shift)
        return f"<h{level}>" + _html_inline(block[2]) + f"</h{level}>"
    if kind == "pre":
        css = f' class="language-{html.escape(block[1])}"' if block[1] else ""
        return f"<pre><code{css}>" + html.escape(block[2]) + "</code></pre>"
    if kind == "list":
        tag = "ol" if block[1] else "ul"
        items = "".join("<li>" + render_html_blocks(item, heading_shift=shift) + "</li>" for item in block[2])
        return f"<{tag}>{items}</{tag}>"
    if kind == "quote":
        return "<blockquote>" + render_html_blocks(block[1], heading_shift=shift) + "</blockquote>"
    if kind == "table":
        rows = "".join(
            "<tr>" + "".join(f"<{'th' if header else 'td'}>{render_html_blocks(cell)}</{'th' if header else 'td'}>" for header, cell in row) + "</tr>"
            for row in block[1]
        )
        return f"<table>{rows}</table>"
    if kind == "hr":
        return "<hr>"
    return ""


def _html_inline(run: list[Any]) -> str:
    out = []
    for item in run:
        if isinstance(item, str):
            out.append("<br>".join(html.escape(item).split("\n")))
        elif item[0] == "strong":
            out.append("<strong>" + _html_inline(item[1]) + "</strong>")
        elif item[0] == "em":
            out.append("<em>" + _html_inline(item[1]) + "</em>")
        elif item[0] == "code":
            out.append("<code>" + html.escape(item[1]) + "</code>")
        elif item[0] == "a":
            out.append('<a href="' + html.escape(item[1], quote=True) + '" rel="noopener noreferrer">' + _html_inline(item[2]) + "</a>")
        elif item[0] == "br":
            out.append("<br>")
        elif item[0] == "img":
            alt = html.escape(item[1], quote=True)
            out.append(f'<img alt="{alt}" src="{html.escape(item[2], quote=True)}">' if item[2] else f'<img alt="{alt}">')
        elif item[0] == "mark":
            out.append('<span class="mark">' + html.escape(item[1]) + "</span>")
    return "".join(out)
