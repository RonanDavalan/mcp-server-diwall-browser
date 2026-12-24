"""Ce que le modèle voit d'une page : une image avec des repères, un arbre de texte, une liste d'éléments.

Pourquoi ce module existe :
    Le modèle doit voir ce que l'humain voit, et rien de ce que l'humain ne peut
    voir : un texte caché à l'œil est un canal pour des instructions que l'opérateur
    ne lit jamais. Les valeurs des champs sensibles doivent avoir disparu avant que
    quoi que ce soit quitte ce module, et l'image porte des masques dessus, ou il n'y a
    pas d'image. Tout vient d'un seul instantané, lu seulement après avoir vérifié
    que la page appartient à un site que l'opérateur a autorisé, et l'origine est
    relue ensuite pour qu'une page qui a bougé entre-temps ne soit pas montrée.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import collections
import functools
import hashlib
import io
import math
import os
import time
import unicodedata
from collections.abc import Awaitable, Callable, Iterable, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from PIL import Image, ImageDraw, ImageFile, ImageFont

from . import bounds
from . import i18n, observation_filter
from . import reading as reading_module
from .browser import DialogBlocking, FrameInfo, Tab, TabRegistry, origin_label
from .cdp import CdpError
from .confusables import fold
from .origin import Origin, OriginError, origin_of_url
from .origin_policy import origin_not_allowed
from .output import ToolError, ToolOutput, bounded_text, needs_redaction, redact_text, redaction_active
from .sensitive_field import ATTRIBUTE_ARGUMENTS, account_hints, is_sensitive

# Les rôles qui font d'un nœud visible un élément que le modèle peut désigner.
MARKABLE_ROLES = frozenset(
    {
        "button",
        "link",
        "textbox",
        "searchbox",
        "combobox",
        "checkbox",
        "radio",
        "switch",
        "slider",
        "spinbutton",
        "tab",
        "menuitem",
        "menuitemcheckbox",
        "menuitemradio",
        "option",
        "treeitem",
        "DisclosureTriangle",
    }
)
STATES = ("checked", "disabled", "expanded", "focused", "required")
MAX_MARKS = 150
MAX_TREE_LINES = 400
NAME_LIMIT = 200
VALUE_LIMIT = 120
HREF_LIMIT = 2048
# Dit au modèle qu'un champ est masqué, pour qu'il ne prenne pas une valeur absente pour un champ vide.
# La voie d'un élément visible qui n'a pas de repère : dite à chaque endroit où le modèle pourrait s'arrêter.


def layer_not_in_tree_notice() -> str:
    return i18n.say("notice_layer_not_in_tree") + i18n.say("notice_keyboard_route")


def text_area_unmarked_notice(count: int) -> str:
    return i18n.say("notice_text_area_unmarked", count=count) + i18n.say("notice_keyboard_route")


PDF_MIME_TYPE = "application/pdf"
# Un texte long (zone de texte, zone éditable) se lit en entier jusqu'à la limite de chaîne d'une page (output.PAGE_STRING_LIMIT).
LONG_VALUE_LIMIT = 4000
EDITABLE_VALUES = ("", "true", "plaintext-only")
MIN_OPACITY = 0.01
MIN_BOX_SIZE = 2.0
MAX_IMAGE_WIDTH = 1600
# De combien, dans chacune des deux directions, l'image que rend le navigateur peut s'écarter de la vue en pixels de l'appareil :
# le navigateur arrondit la découpe qu'il fait à des pixels entiers, et on l'a mesuré un pixel trop court dans une direction.
IMAGE_SIZE_SLACK_PX = 2
SNAPSHOTS_KEPT = 3
POLL_INTERVAL_S = 0.3
DEFAULT_WAIT_S = 10.0
MAX_WAIT_S = 60.0
# Pixels de l'appareil par pixel CSS : un facteur d'échelle d'écran, un zoom de page, ou les deux. Hors de
# cette plage, les deux fenêtres d'affichage que le navigateur rapporte ne décrivent pas la même page.
DEVICE_SCALE_RANGE = (0.1, 20.0)
COMPUTED_STYLES = (
    "display",
    "visibility",
    "opacity",
    "font-size",
    "position",
    "pointer-events",
    "white-space",
    "overflow-x",
    "overflow-y",
    "clip",
    "clip-path",
    "contain",
    "flex-direction",
)
SCROLLING_OVERFLOWS = ("auto", "scroll", "overlay")
SNAPSHOT_PARAMS = {"computedStyles": list(COMPUTED_STYLES), "includeDOMRects": True, "includePaintOrder": True}
LIGHT_SNAPSHOT_PARAMS = {"computedStyles": list(COMPUTED_STYLES)}

# Ce qui se tient au-dessus de la page : ces rôles, un nœud modal, ou un nœud sorti du flux qui peint
# par-dessus d'autre contenu.
LAYER_ROLES = frozenset({"dialog", "alertdialog"})
LAYER_POSITIONS = frozenset({"fixed", "sticky"})
# Nœuds positionnés examinés pour savoir s'ils sont une couche ; une page qui en a davantage est lue comme si le reste n'existait pas.
MAX_LAYER_CANDIDATES = 100
OVERLAY_LINE = 'overlay "layer above the page"'

FIELD_TAGS = frozenset({"input", "textarea", "select"})
# Les éléments qui portent le document d'un autre site : une seule définition, que le masque de l'image, le focus et les gestes
# lisent ; un nom absent d'ici laisserait les pixels d'un autre site dans l'image publiée.
FRAME_TAGS = frozenset({"iframe", "frame", "object", "embed", "fencedframe", "portal"})
# Éléments qui ne sont jamais rendus, quelle que soit la page : non comptés comme cachés.
NEVER_RENDERED_TAGS = frozenset({"head", "script", "style", "meta", "link", "title", "template", "noscript", "base"})
# Raisons pour lesquelles le navigateur cache un nœud aux technologies d'assistance
# parce qu'il est caché (et non simplement parce qu'il est sans intérêt).
HIDING_REASONS = frozenset({"ariaHiddenElement", "inertElement", "notRendered", "notVisible"})
# Les conteneurs que la page n'a ni nommés ni dotés d'un rôle : leur boîte n'est que celle de leur place dans la mise en page.
PASS_THROUGH_ROLES = frozenset({"generic", "none"})
# Rôles qui ne portent pas de texte propre : sans nom, ils ne produisent aucune ligne.
STRUCTURAL_ROLES = frozenset({"generic", "none", "LabelText", "LineBreak", "paragraph"})
TEXT_ROLE = "StaticText"
# Ce qu'une couche peut être dite recouvrir : des choses sur lesquelles agir ou à lire, pas les conteneurs autour d'elles.
CONTENT_ROLES = MARKABLE_ROLES | {TEXT_ROLE, "heading", "image", "img"}
NO_DOM_ROLES = frozenset({"InlineTextBox"})

MASK_COLOUR = (40, 40, 40)
MASK_TEXT_COLOUR = (255, 255, 255)
MARK_COLOUR = (220, 0, 120, 255)
BADGE_TEXT_COLOUR = (255, 255, 255, 255)
# Le mot écrit dans l'image pour le modèle : de l'anglais sans accent, que toute police dessine, quelle que soit la langue de l'opérateur.
FRAME_NOTICE = "frame not shown to the model"
NOTICE_FONTS = ("DejaVuSans.ttf", "LiberationSans-Regular.ttf")


# --- Données remises au reste du serveur --------------------------------------------------


@dataclass(frozen=True)
class Box:
    """Un rectangle en pixels CSS du document."""

    x: float
    y: float
    width: float
    height: float

    @property
    def right(self) -> float:
        return self.x + self.width

    @property
    def bottom(self) -> float:
        return self.y + self.height

    def finite(self) -> bool:
        return all(math.isfinite(v) for v in (self.x, self.y, self.width, self.height))

    def intersects(self, other: Box) -> bool:
        return self.x < other.right and other.x < self.right and self.y < other.bottom and other.y < self.bottom

    def contains_point(self, x: float, y: float) -> bool:
        return self.x <= x < self.right and self.y <= y < self.bottom

    def contains(self, other: Box, slack: float = 0.5) -> bool:
        return (
            self.x - slack <= other.x
            and self.y - slack <= other.y
            and other.right <= self.right + slack
            and other.bottom <= self.bottom + slack
        )


@dataclass(frozen=True)
class ElementRef:
    """Un élément repéré tel que la porte de sécurité le lit ; jamais envoyé tel quel au modèle."""

    mark: int
    backend_node_id: int
    role: str
    name: str
    name_hash: str
    tag: str
    input_type: str | None
    sensitive: bool
    bounds: Box
    in_viewport: bool
    form_backend_id: int | None
    form_has_card_field: bool
    is_submit_like: bool
    origin: Origin
    # Ce que le modèle reçoit pour ce repère (nettoyé, valeur retenue si elle est sensible).
    public: dict[str, Any] = field(repr=False, compare=False)
    # Textes de la page autour de l'élément, lus par la porte seule (jamais envoyés tels quels).
    button_value: str = field(default="", repr=False)
    title: str = field(default="", repr=False)
    form_name: str = field(default="", repr=False)
    heading: str = field(default="", repr=False)
    # Adresse d'un lien, lue par la porte seule : un lien qui mène à une page n'envoie rien.
    href: str = field(default="", repr=False)
    # Zone éditable : un textbox à contenteditable, qui reçoit un texte comme un champ.
    editable: bool = False
    # Contrôle masqué derrière son libellé : le clic vise le libellé, que l'opérateur voit.
    press_backend_id: int | None = None
    # Le nom vient de l'invite du champ (``placeholder``), qu'une page fait tourner : ce n'est pas l'identité du champ.
    name_from_placeholder: bool = False
    # Les symboles que dessine un contrôle qui n'a ni texte ni étiquette, un par ligne : son nom vient d'eux.
    icons: str = field(default="", repr=False)
    # Ce que certains attributs d'un champ disent de lui (``sensitive_field.account_hints``), lu par la porte seule.
    field_hints: tuple[str, ...] = field(default=(), repr=False)

    @property
    def click_backend_id(self) -> int:
        return self.press_backend_id if self.press_backend_id is not None else self.backend_node_id

    @property
    def gate_texts(self) -> tuple[str, ...]:
        """Les textes qui peuvent dire ce qu'une action fait : nom, valeur du bouton, titre, formulaire, section."""
        return (self.name, self.button_value, self.title, self.form_name, self.heading)


@dataclass(frozen=True)
class Snapshot:
    snapshot_id: str
    tab_id: str
    loader_id: str
    origin: Origin
    viewport: Box
    elements: tuple[ElementRef, ...]
    tree_lines: tuple[str, ...]
    counters: dict[str, Any]
    page_has_card_field: bool
    image_png: bytes | None = field(repr=False)

    def element(self, mark: int) -> ElementRef | None:
        for element in self.elements:
            if element.mark == mark:
                return element
        return None


@dataclass
class Observation:
    """Une observation : ce que le serveur affirme, le contenu de la page, l'image."""

    server: dict[str, Any]
    page_content: dict[str, Any] | None
    image_png: bytes | None
    snapshot: Snapshot | None

    def to_tool_output(self) -> ToolOutput:
        return ToolOutput(server=self.server, page_content=self.page_content, image_png=self.image_png)


@dataclass(frozen=True)
class WaitResult:
    met: bool
    dialog_open: bool = False


# --- Lecture de l'instantané --------------------------------------------------------------


@dataclass
class DomNode:
    index: int
    backend_id: int
    parent: int
    node_type: int
    tag: str
    text: str
    attributes: dict[str, str]
    input_value: str | None
    text_value: str | None
    clickable: bool
    box: Box | None
    styles: dict[str, str]
    # Position dans l'ordre où le navigateur peint, le plus tardif peignant par-dessus le précédent ; None quand elle n'est pas demandée.
    paint_order: int | None = None


class SnapshotFormatError(ValueError):
    """La réponse du navigateur n'a pas la forme que ce module lit."""


class Dom:
    """Le document principal d'une réponse DOMSnapshot.captureSnapshot ; les autres documents sont écartés.

    Le navigateur donne les boîtes et les tailles en pixels de l'appareil ; chaque boîte et chaque taille
    que cette classe expose est en pixels CSS, l'unité de la fenêtre d'affichage et des clics.
    ``device_scale`` est le nombre de pixels de l'appareil dans un pixel CSS : le laisser à 1
    seulement pour un instantané pris à l'échelle 1.
    """

    def __init__(self, raw: dict[str, Any], device_scale: float = 1.0, document_index: int = 0) -> None:
        if not math.isfinite(device_scale) or not DEVICE_SCALE_RANGE[0] <= device_scale <= DEVICE_SCALE_RANGE[1]:
            raise SnapshotFormatError("device_scale")
        self.raw = raw
        self.device_scale = device_scale
        self.document_url = ""
        self.title = ""
        self._frames: dict[int, int] = {}
        self._frame_documents: dict[int, Dom] = {}
        try:
            strings = raw["strings"]
            document = raw["documents"][document_index]
            nodes = document["nodes"]
            layout = document["layout"]
            url = document.get("documentURL")
            self.document_url = strings[url] if isinstance(url, int) and url >= 0 else ""
            title = document.get("title")
            self.title = strings[title] if isinstance(title, int) and title >= 0 else ""
            frames = nodes.get("contentDocumentIndex") or {}
            self._frames = dict(zip(frames.get("index", ()), frames.get("value", ()), strict=False))
            self.content_width = float(document.get("contentWidth", 0)) / device_scale
            self.content_height = float(document.get("contentHeight", 0)) / device_scale
            self.nodes = self._read_nodes(strings, nodes, layout, device_scale)
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise SnapshotFormatError(type(exc).__name__) from None
        self.by_backend = {node.backend_id: node for node in self.nodes}
        self._opacity: dict[int, float] = {}
        self.scrollers = self._read_scrollers(layout)
        self._children: dict[int, list[int]] | None = None
        self._ids: dict[str, DomNode] | None = None
        self._labels: dict[str, list[DomNode]] | None = None

    def _read_scrollers(self, layout: dict[str, Any]) -> dict[int, tuple[float, float, float]]:
        """Les conteneurs qui défilent en hauteur à l'intérieur de la page : position, hauteur du contenu et hauteur vue.

        Seul l'instantané complet donne ces rectangles ; la racine n'en est pas, c'est la fenêtre.
        """
        scroll, client = layout.get("scrollRects") or [], layout.get("clientRects") or []
        found: dict[int, tuple[float, float, float]] = {}
        for position, index in enumerate(layout.get("nodeIndex") or []):
            if position >= len(scroll) or position >= len(client) or len(scroll[position]) < 4 or len(client[position]) < 4:
                continue
            node = self.nodes[index]
            if node.tag == "html" or node.styles.get("overflow-y") not in SCROLLING_OVERFLOWS:
                continue
            # Une fenêtre fermée reste dans le document, invisible : personne ne la fait défiler.
            if node.styles.get("visibility") == "hidden" or self.effective_opacity(node) <= 0:
                continue
            top, height = float(scroll[position][1]) / self.device_scale, float(scroll[position][3]) / self.device_scale
            seen = float(client[position][3]) / self.device_scale
            if seen > 0 and height > seen + 2:
                # Une colonne inversée s'ouvre en bas, à la position 0, et remonte dans les positions négatives : la position rendue
                # ici se compte toujours depuis le haut du contenu.
                if node.styles.get("flex-direction") == "column-reverse" and node.styles.get("display") in ("flex", "inline-flex"):
                    top += height - seen
                found[index] = (top, height, seen)
        return found

    @staticmethod
    def _read_nodes(strings: list[str], nodes: dict[str, Any], layout: dict[str, Any], device_scale: float) -> list[DomNode]:
        def text(index: int) -> str:
            return strings[index] if isinstance(index, int) and index >= 0 else ""

        def rare(name: str) -> dict[int, Any]:
            data = nodes.get(name)
            if not data:
                return {}
            values = data.get("value")
            return dict(zip(data["index"], values if values is not None else [True] * len(data["index"]), strict=True))

        count = len(nodes["backendNodeId"])
        input_values, text_values, clickable = rare("inputValue"), rare("textValue"), rare("isClickable")
        boxes: dict[int, Box] = {}
        styles: dict[int, dict[str, str]] = {}
        paint_orders: dict[int, int] = {}
        orders = layout.get("paintOrders") or []
        for position, node_index in enumerate(layout["nodeIndex"]):
            if position < len(orders):
                paint_orders[node_index] = int(orders[position])
            x, y, width, height = (float(v) / device_scale for v in layout["bounds"][position])
            boxes[node_index] = Box(x, y, width, height)
            values = layout["styles"][position]
            styles[node_index] = {name: text(v) for name, v in zip(COMPUTED_STYLES, values, strict=False)}
        result = []
        for i in range(count):
            pairs = nodes["attributes"][i]
            attributes = {text(pairs[k]).lower(): text(pairs[k + 1]) for k in range(0, len(pairs) - 1, 2)}
            input_value = input_values.get(i)
            text_value = text_values.get(i)
            result.append(
                DomNode(
                    index=i,
                    backend_id=int(nodes["backendNodeId"][i]),
                    parent=int(nodes["parentIndex"][i]),
                    node_type=int(nodes["nodeType"][i]),
                    tag=text(nodes["nodeName"][i]).lower(),
                    text=text(nodes["nodeValue"][i]) if "nodeValue" in nodes else "",
                    attributes=attributes,
                    input_value=text(input_value) if input_value is not None else None,
                    text_value=text(text_value) if text_value is not None else None,
                    clickable=bool(clickable.get(i, False)),
                    box=boxes.get(i),
                    styles=styles.get(i, {}),
                    paint_order=paint_orders.get(i),
                )
            )
        return result

    def parent(self, node: DomNode) -> DomNode | None:
        return self.nodes[node.parent] if 0 <= node.parent < len(self.nodes) else None

    def ancestors(self, node: DomNode) -> Iterable[DomNode]:
        current = self.parent(node)
        seen = 0
        while current is not None and seen <= len(self.nodes):
            yield current
            current = self.parent(current)
            seen += 1

    def effective_opacity(self, node: DomNode) -> float:
        """Produit des opacités calculées du nœud et de ses ancêtres.

        L'opacité n'est pas héritée : un enfant d'un parent transparent calcule 1 alors qu'il ne montre
        rien. Un nœud de texte porte le style de son parent, si bien que seuls les éléments sont comptés.
        """
        cached = self._opacity.get(node.index)
        if cached is not None:
            return cached
        own = 1.0
        if node.node_type == 1 and node.styles:
            try:
                own = float(node.styles.get("opacity", "1") or "1")
            except ValueError:
                own = 0.0
            if not math.isfinite(own):
                own = 0.0
        parent = self.parent(node)
        value = own * (self.effective_opacity(parent) if parent is not None else 1.0)
        self._opacity[node.index] = value
        return value

    def visible(self, node: DomNode) -> bool:
        """Conditions 1 à 5 : une boîte, pas cachée, pas transparente, pas minuscule, sur la page."""
        box = node.box
        if box is None or not box.finite():
            return False
        if node.styles.get("visibility") in ("hidden", "collapse"):
            return False
        # Arrondi : 0,1 x 0,1 vaut 0,01, pas 0,010000000000000002.
        if round(self.effective_opacity(node), 9) <= MIN_OPACITY:
            return False
        if box.width < MIN_BOX_SIZE or box.height < MIN_BOX_SIZE:
            return False
        if box.right <= 0 or box.bottom <= 0:
            return False
        return not (box.x >= self.content_width or box.y >= self.content_height)

    def paints(self, node: DomNode) -> bool:
        """Vrai quand le nœud peut se peindre : ni caché par sa visibilité, ni transparent ; sa taille ne compte pas."""
        if node.styles.get("visibility") in ("hidden", "collapse"):
            return False
        return round(self.effective_opacity(node), 9) > MIN_OPACITY

    def paints_at_all(self, node: DomNode) -> bool:
        """Vrai quand le nœud met le moindre pixel à l'écran : seul l'opacité exactement nulle ne peint rien, un filtre d'un ancêtre
        (``contrast``) rend sinon visible un nœud d'opacité 0,01."""
        if node.styles.get("visibility") in ("hidden", "collapse"):
            return False
        return round(self.effective_opacity(node), 9) > 0

    def by_id(self, identifier: str) -> DomNode | None:
        if self._ids is None:
            self._ids = {}
            for node in self.nodes:
                value = node.attributes.get("id")
                if value and node.node_type == 1:
                    self._ids.setdefault(value, node)
        return self._ids.get(identifier)

    def labels_for(self, identifier: str) -> list[DomNode]:
        """Les ``label`` qui désignent un champ par son identifiant."""
        if self._labels is None:
            self._labels = {}
            for node in self.nodes:
                target = node.attributes.get("for")
                if node.tag == "label" and node.node_type == 1 and target:
                    self._labels.setdefault(target, []).append(node)
        return self._labels.get(identifier, [])

    def content_document(self, node: DomNode) -> Dom | None:
        """Le document d'un cadre que le navigateur a mis dans le même instantané (même processus), sinon ``None``."""
        index = self._frames.get(node.index)
        if index is None:
            return None
        if node.index not in self._frame_documents:
            try:
                self._frame_documents[node.index] = Dom(self.raw, self.device_scale, document_index=index)
            except (SnapshotFormatError, IndexError):
                return None
        return self._frame_documents[node.index]

    def enclosing(self, node: DomNode, tag: str) -> DomNode | None:
        for ancestor in self.ancestors(node):
            if ancestor.tag == tag and ancestor.node_type == 1:
                return ancestor
        return None

    def children(self, node: DomNode) -> list[DomNode]:
        if self._children is None:
            self._children = {}
            for item in self.nodes:
                self._children.setdefault(item.parent, []).append(item.index)
        return [self.nodes[index] for index in self._children.get(node.index, [])]

    def text_content(self, node: DomNode, limit: int | None) -> str:
        """Le texte des nœuds sous ``node``, dans l'ordre du document, borné."""
        pieces: list[str] = []
        stack = [node]
        size = 0
        while stack and (not limit or size <= limit):
            current = stack.pop()
            if current.node_type == 3:
                pieces.append(current.text)
                size += len(current.text)
            elif current.tag not in NEVER_RENDERED_TAGS:
                stack.extend(reversed(self.children(current)))
        return bounded_text(" ".join(pieces), limit)

    def inside_field(self, node: DomNode) -> bool:
        return any(ancestor.tag in FIELD_TAGS for ancestor in self.ancestors(node))


def _ax_nodes(raw: dict[str, Any]) -> tuple[dict[str, dict[str, Any]], str]:
    try:
        nodes = {str(node["nodeId"]): node for node in raw["nodes"]}
        root = next(str(node["nodeId"]) for node in raw["nodes"] if not node.get("parentId"))
    except (KeyError, TypeError, StopIteration) as exc:
        raise SnapshotFormatError(type(exc).__name__) from None
    return nodes, root


def _ax_value(node: dict[str, Any], key: str) -> Any:
    item = node.get(key)
    return item.get("value") if isinstance(item, dict) else None


def name_from_placeholder(node: dict[str, Any]) -> bool:
    """La source du nom que le navigateur a retenue est-elle l'invite du champ ?"""
    name = node.get("name")
    for source in name.get("sources", ()) if isinstance(name, dict) else ():
        if isinstance(source, dict) and "value" in source and not source.get("superseded"):
            return source.get("type") == "placeholder"
    return False


def _ax_property(node: dict[str, Any], name: str) -> Any:
    for item in node.get("properties", ()):
        if isinstance(item, dict) and item.get("name") == name:
            return _ax_value(item, "value")
    return None


# --- Noms ---------------------------------------------------------------------------------


def normalized_name(name: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", name).casefold().split())


def name_hash(name: str) -> str:
    return hashlib.sha256(normalized_name(name).encode("utf-8")).hexdigest()


_QUOTE_ESCAPES = str.maketrans({"\\": "\\\\", '"': '\\"'})


def _quoted(name: str) -> str:
    return '"' + name.translate(_QUOTE_ESCAPES) + '"'


# --- Construction d'un instantané ---------------------------------------------------------


@dataclass
class _Shown:
    ax: dict[str, Any]
    dom: DomNode
    role: str
    name: str
    line: str | None
    in_viewport: bool
    # Posé par _classify : fait partie d'une couche au-dessus de la page, et recouvert en son centre
    # par une couche qui n'est pas la sienne.
    layer: bool = False
    covered: bool = False
    # Le libellé que l'opérateur voit à la place d'un contrôle masqué (bouton radio, case) : c'est lui qui prend le clic.
    press: DomNode | None = None
    # Le nom que la page donne à un conteneur d'image que le navigateur ne nomme pas (aria-label, texte, alt de l'image).
    label: str = ""
    # None : pas un conteneur d'image (la règle du conteneur cliquable s'applique) ; sinon, vrai quand c'est un contrôle.
    image_container: bool | None = None

    @property
    def target(self) -> DomNode:
        """Le nœud dont la boîte est ce que l'opérateur voit : le libellé d'un contrôle masqué, sinon le nœud lui-même."""
        return self.press if self.press is not None else self.dom


@dataclass
class _Field:
    sensitive: bool
    card: bool


@dataclass
class Built:
    """Tout ce qui dérive d'un instantané, avant tout travail sur l'image."""

    elements: list[ElementRef]
    tree_lines: list[str]
    counters: dict[str, Any]
    page_has_card_field: bool
    sensitive_boxes: list[Box]
    frame_boxes: list[Box]
    unmaskable: bool
    title: str
    notices: list[str]


@dataclass
class _Walk:
    shown: list[_Shown]
    depths: list[int]
    omitted: int
    root: dict[str, Any]
    ax: dict[str, dict[str, Any]]


def _walk(ax_raw: dict[str, Any], dom: Dom, viewport: Box) -> _Walk:
    """Les nœuds montrés au modèle, dans l'ordre de l'arbre, et le compte des nœuds cachés.

    Un nœud n'est montré que si l'arbre d'accessibilité ne l'ignore pas et que sa boîte passe chaque
    condition de visibilité ; un nœud caché emporte tout son sous-arbre et compte une fois. Rien sous
    un champ n'est visité : c'est la valeur du champ.
    """
    ax, root_id = _ax_nodes(ax_raw)
    secret = {index for index, verdict in field_verdicts(dom, ax).items() if verdict.sensitive and dom.nodes[index].tag not in FIELD_TAGS}
    shown: list[_Shown] = []
    depths: list[int] = []
    omitted_roots: set[int] = set()
    ax_backends: set[int] = set()
    omitted = 0

    def speak_through(
        node_id: str, dom_node: DomNode | None, children: list[str], depth: int, line_parent_name: str | None, name: str, role: str
    ) -> None:
        nonlocal omitted
        before = (len(shown), omitted)
        for child in children:
            visit(child, depth, line_parent_name)
        if (len(shown), omitted) == before and (name or role in MARKABLE_ROLES):
            omitted += 1
            if dom_node is not None:
                omitted_roots.add(dom_node.index)

    def visit(node_id: str, depth: int, line_parent_name: str | None) -> None:
        nonlocal omitted
        node = ax.get(node_id)
        if node is None:
            return
        role = str(_ax_value(node, "role") or "")
        if role in NO_DOM_ROLES:
            return
        backend = node.get("backendDOMNodeId")
        dom_node = dom.by_backend.get(backend) if isinstance(backend, int) else None
        if isinstance(backend, int):
            ax_backends.add(backend)
        children = [str(child) for child in node.get("childIds", ())]
        if dom_node is not None and dom_node.index in secret and (node.get("ignored") or dom_node.box is None or not dom.visible(dom_node)):
            # Un éditeur sensible qui n'est pas montré ne laisse pas parler son contenu.
            omitted += 1
            omitted_roots.add(dom_node.index)
            return
        if node.get("ignored"):
            reasons = {r.get("name") for r in node.get("ignoredReasons", ()) if isinstance(r, dict)}
            if reasons & HIDING_REASONS:
                omitted += 1
                if dom_node is not None:
                    omitted_roots.add(dom_node.index)
                return
            for child in children:
                visit(child, depth, line_parent_name)
            return
        name = bounded_text(_ax_value(node, "name"), bounds.of("max_name_chars", NAME_LIMIT))
        if dom_node is None or dom_node.box is None:
            # Pas de boîte propre (display: contents, par exemple) : ses enfants parlent pour eux-mêmes. Si rien
            # d'elle n'apparaît du tout, c'était un nœud caché qui avait quelque chose à dire, et il compte une fois.
            speak_through(node_id, dom_node, children, depth, line_parent_name, name, role)
            return
        if not dom.visible(dom_node):
            label = _masked_choice_label(dom, dom_node, role, name)
            if label is None:
                if _lets_children_speak(dom, dom_node, role, name):
                    speak_through(node_id, dom_node, children, depth, line_parent_name, name, role)
                    return
                omitted += 1
                omitted_roots.add(dom_node.index)
                # Ce que l'arbre range sous ce nœud sans que le document l'y mette (``aria-owns`` : l'ancre d'un menu adopte son
                # portail) n'est pas ce qu'il cache.
                for child in children:
                    if _adopted_by(ax, dom, child, dom_node):
                        visit(child, depth, line_parent_name)
                return
            shown.append(
                _Shown(
                    ax=node,
                    dom=dom_node,
                    role=role,
                    name=name,
                    line=_line(role, name, node, line_parent_name),
                    in_viewport=bool(label.box and label.box.intersects(viewport)),
                    press=label,
                )
            )
            depths.append(depth)
            return
        line = _line(role, name, node, line_parent_name)
        shown.append(
            _Shown(ax=node, dom=dom_node, role=role, name=name, line=line, in_viewport=dom_node.box.intersects(viewport))
        )
        depths.append(depth)
        if dom_node.tag in FIELD_TAGS or dom_node.index in secret:
            return
        for child in children:
            visit(child, depth + 1 if line is not None else depth, name if line is not None else line_parent_name)

    with bounds.deep_recursion(len(ax) + len(dom.nodes)):
        visit(root_id, 0, None)
    omitted += _hidden_without_ax_node(dom, ax_backends, omitted_roots)
    return _Walk(shown=shown, depths=depths, omitted=omitted, root=ax[root_id], ax=ax)


def _overflow_goes_to_the_window(dom: Dom, node: DomNode) -> bool:
    """Vrai quand l'``overflow`` du nœud rogne la fenêtre et non sa boîte : ``html``, et ``body`` quand ``html`` ne le fait pas.

    Le navigateur ne reporte celui de ``body`` que si ``html`` ne rogne rien et qu'aucun des deux ne déclare ``contain``.
    """
    if node.tag == "html":
        return True
    root = dom.parent(node)
    if node.tag != "body" or root is None or root.tag != "html":
        return False
    styles = root.styles
    return (
        styles.get("overflow-x") == "visible"
        and styles.get("overflow-y") == "visible"
        and styles.get("contain") == "none"
        and node.styles.get("contain") == "none"
    )


def _clips(dom: Dom, node: DomNode) -> bool:
    """Vrai quand le nœud rogne ce qui dépasse sa boîte, ou quand le navigateur ne dit pas s'il le rogne."""
    styles = node.styles
    contain = styles.get("contain")
    overflows = styles.get("overflow-x") != "visible" or styles.get("overflow-y") != "visible"
    return (
        (overflows and not _overflow_goes_to_the_window(dom, node))
        or styles.get("clip") != "auto"
        or styles.get("clip-path") != "none"
        or contain is None
        or any(word in ("paint", "strict", "content") for word in contain.split())
    )


def _lets_children_speak(dom: Dom, node: DomNode, role: str, name: str) -> bool:
    """Un conteneur sans nom dont la boîte est vide ou hors du document, et qui ne rogne rien, laisse ses enfants parler.

    Une racine de portail est ainsi : de hauteur nulle, posée sous la page, elle porte un menu ou une liste que la page
    dessine ailleurs ; chaque enfant passe ses propres conditions de visibilité. Un conteneur qui rogne, qui ne peint pas ou
    qui porte un nom garde tout son sous-arbre caché.
    """
    return node.node_type == 1 and role in PASS_THROUGH_ROLES and not name and node.tag not in FIELD_TAGS and dom.paints(node) and not _clips(dom, node)


def _adopted_by(ax: dict[str, dict[str, Any]], dom: Dom, child_id: str, owner: DomNode) -> bool:
    """Vrai quand l'enfant que l'arbre d'accessibilité donne à ``owner`` n'est pas sous lui dans le document."""
    child = ax.get(child_id)
    backend = child.get("backendDOMNodeId") if child else None
    node = dom.by_backend.get(backend) if isinstance(backend, int) else None
    return node is not None and all(ancestor.index != owner.index for ancestor in dom.ancestors(node))


CHOICE_ROLES = frozenset({"radio", "checkbox", "switch"})
CHOICE_TYPES = frozenset({"radio", "checkbox"})


def _masked_choice_label(dom: Dom, node: DomNode, role: str, name: str) -> DomNode | None:
    """Le libellé visible d'un bouton radio ou d'une case que la page rend invisible, ou ``None``.

    Le contrôle reste le repère ; c'est le libellé qui prend le clic et que l'image montre. Le nom que voit le modèle
    est celui du libellé : un contrôle dont le nom vient d'ailleurs (``aria-label``) est un texte que seul le modèle
    lit, et reste omis. Un contrôle retiré de la mise en page (``display: none``) n'a pas de nœud d'accessibilité
    et n'est pas repéré.
    """
    if role not in CHOICE_ROLES or node.tag != "input" or node.attributes.get("type", "").lower() not in CHOICE_TYPES or not name:
        return None
    labels = list(dom.labels_for(node.attributes["id"])) if node.attributes.get("id") else []
    enclosing = dom.enclosing(node, "label")
    if enclosing is not None:
        labels.append(enclosing)
    wanted = normalized_name(name)
    for label in labels:
        if label.box is not None and dom.visible(label) and normalized_name(dom.text_content(label, bounds.of("max_name_chars", NAME_LIMIT))) == wanted:
            return label
    return None


@dataclass(frozen=True)
class _Cover:
    """Une boîte d'une couche qui prend le pointeur, et quand le navigateur la peint."""

    box: Box
    paint: int
    layer: int


def _paint_key(node: DomNode) -> int:
    # Sans ordre de peinture, l'ordre du document est la meilleure estimation de ce qui peint plus tard.
    return node.paint_order if node.paint_order is not None else node.index


def _classify(walk: _Walk, dom: Dom, viewport: Box) -> int:
    """Dire quels nœuds montrés appartiennent à une couche au-dessus de la page, et lesquels une telle couche recouvre.

    Une couche est une boîte de dialogue, un nœud modal, ou un nœud fixe ou collant qui peint par-dessus
    d'autre contenu en vue. Un nœud est recouvert quand le centre de sa boîte se trouve dans une boîte
    d'une couche qui prend le pointeur, peinte après lui et qui n'est pas la sienne. Tout vient du seul
    instantané : aucun appel par nœud. Rend le nombre de couches qui recouvrent quelque chose sans avoir
    aucune ligne dans l'arbre (un bandeau que la page cache aux technologies d'assistance).
    """
    roots = _layer_roots(walk, dom, viewport)
    if not roots:
        return 0
    members: set[int] = set()
    members_of: dict[int, set[int]] = {}
    covers: list[_Cover] = []
    for root in roots:
        stack = [root]
        own_members = members_of.setdefault(root.index, set())
        while stack:
            node = stack.pop()
            members.add(node.index)
            own_members.add(node.index)
            stack.extend(dom.children(node))
        covers.extend(_covers(root, dom))
    root_ids = {root.index for root in roots}
    covering: set[int] = set()
    for item in walk.shown:
        node = item.target
        item.layer = item.dom.index in members
        if not item.in_viewport or node.box is None:
            continue
        own = {item.dom.index, *(ancestor.index for ancestor in dom.ancestors(item.dom))} & root_ids if item.layer else set()
        x, y = node.box.x + node.box.width / 2, node.box.y + node.box.height / 2
        paint = _paint_key(node)
        for cover in covers:
            if cover.layer not in own and cover.paint > paint and cover.box.contains_point(x, y):
                item.covered = True
                covering.add(cover.layer)
    listed = {item.dom.index for item in walk.shown}
    return sum(1 for root in covering if not members_of[root] & listed)


def _layer_roots(walk: _Walk, dom: Dom, viewport: Box) -> list[DomNode]:
    def in_view(node: DomNode) -> bool:
        return node.box is not None and dom.visible(node) and node.box.intersects(viewport)

    roots: dict[int, DomNode] = {}
    for item in walk.shown:
        if item.role in LAYER_ROLES and in_view(item.dom):
            roots[item.dom.index] = item.dom
    positioned: list[DomNode] = []
    for node in dom.nodes:
        if node.node_type != 1 or node.index in roots:
            continue
        if node.attributes.get("aria-modal", "").lower() == "true":
            if in_view(node):
                roots[node.index] = node
        elif node.styles.get("position") in LAYER_POSITIONS and len(positioned) < (bounds.of("max_layer_candidates", MAX_LAYER_CANDIDATES) or math.inf) and in_view(node):
            positioned.append(node)
    seen = [item.target for item in walk.shown if item.in_viewport and item.role in CONTENT_ROLES]
    for node in positioned:
        if _paints_over_content(node, seen, dom):
            roots[node.index] = node
    return sorted(roots.values(), key=lambda root: root.index)


def _paints_over_content(layer: DomNode, seen: list[DomNode], dom: Dom) -> bool:
    """Dit si du contenu en vue, hors de la couche, se trouve sous sa boîte et est peint avant elle."""
    assert layer.box is not None
    for node in seen:
        if node.box is None or node.index == layer.index or not node.box.intersects(layer.box):
            continue
        if _paint_key(node) < _paint_key(layer) and all(a.index != layer.index for a in dom.ancestors(node)):
            return True
    return False


def _covers(root: DomNode, dom: Dom) -> list[_Cover]:
    """Les boîtes d'une couche qui prennent le pointeur : une enveloppe transparente qui laisse passer les clics ne recouvre rien."""
    found: list[_Cover] = []
    stack: list[tuple[DomNode, Box | None]] = [(root, None)]
    while stack:
        node, outer = stack.pop()
        inside = outer
        if node.node_type == 1 and node.box is not None and dom.visible(node) and node.styles.get("pointer-events") != "none":
            if outer is None or not outer.contains(node.box):
                found.append(_Cover(box=node.box, paint=_paint_key(node), layer=root.index))
                inside = node.box
        stack.extend((child, inside) for child in dom.children(node))
    return found


def _rank(item: _Shown) -> int:
    """0 dans une couche au-dessus de la page ; 1 en vue ; 2 en vue et recouvert ; 3 le reste."""
    if item.layer:
        return 0
    if item.in_viewport:
        return 2 if item.covered else 1
    return 3


def is_editing_host(node: DomNode) -> bool:
    """Vrai pour l'élément qui ouvre une zone éditable (``contenteditable`` actif) sans être un champ de formulaire."""
    return node.node_type == 1 and node.tag not in FIELD_TAGS and node.attributes.get("contenteditable", "none").lower() in EDITABLE_VALUES


def _editor_labels(dom: Dom, node: DomNode, ax_name: str) -> list[str]:
    """Ce qui libelle une zone éditable : un ``label`` HTML ne la nomme pas, la page passe par ces attributs."""
    attributes = node.attributes
    named = [dom.by_id(identifier) for identifier in attributes.get("aria-labelledby", "").split()]
    return [
        ax_name,
        *(dom.text_content(element, NAME_LIMIT) for element in named if element is not None),
        *(attributes.get(name, "") for name in ("title", "aria-placeholder", "data-placeholder")),
    ]


def field_verdicts(dom: Dom, ax: dict[str, dict[str, Any]] | None = None) -> dict[int, _Field]:
    """Le prédicat de champ sensible, demandé une fois pour chaque input, textarea, select et zone éditable sensible."""
    roles: dict[int, str] = {}
    names: dict[int, str] = {}
    for node in (ax or {}).values():
        backend = node.get("backendDOMNodeId")
        if isinstance(backend, int):
            roles[backend] = str(_ax_value(node, "role") or "")
            names[backend] = str(_ax_value(node, "name") or "")
    verdicts = {
        node.index: _labelled_verdict(dom, node, ax_role=roles.get(node.backend_id), ax_name=names.get(node.backend_id, ""))
        for node in dom.nodes
        if node.tag in FIELD_TAGS and node.node_type == 1
    }
    for node in dom.nodes:
        if not is_editing_host(node):
            continue
        found = [_field_verdict(node, ax_role=roles.get(node.backend_id))]
        found += [_Field(v.sensitive, v.card) for label in _editor_labels(dom, node, names.get(node.backend_id, "")) if label for v in [is_sensitive(aria_label=label)]]
        if any(verdict.sensitive for verdict in found):
            verdicts[node.index] = _Field(sensitive=True, card=any(verdict.card for verdict in found))
    return verdicts


# Un dessin n'a pas de texte que l'on puisse comparer à un secret : dans un document qui porte un identifiant, il est masqué.
DRAWING_TAGS = frozenset({"canvas", "svg"})


def mask_boxes(dom: Dom, viewport: Box, fields: dict[int, _Field], *, drawings: bool = False) -> tuple[list[Box], list[Box]]:
    """Boîtes des champs sensibles et des cadres qui traversent la fenêtre d'affichage ; ``drawings`` : celles des ``canvas``
    et des ``svg`` aussi, pour un document qui porte un identifiant."""
    sensitive = [
        dom.nodes[index].box
        for index, verdict in fields.items()
        if verdict.sensitive
        and dom.nodes[index].box is not None
        and dom.nodes[index].box.finite()  # type: ignore[union-attr]
        and dom.nodes[index].box.intersects(viewport)  # type: ignore[union-attr]
    ]
    editors = {index for index, verdict in fields.items() if verdict.sensitive and dom.nodes[index].tag not in FIELD_TAGS}
    if editors:
        sensitive += [
            node.box
            for node in dom.nodes
            if node.box is not None
            and node.box.finite()
            and node.box.intersects(viewport)
            and any(ancestor.index in editors for ancestor in dom.ancestors(node))
        ]
    sensitive += _echo_boxes(dom, viewport)
    if drawings:
        sensitive += [
            node.box
            for node in dom.nodes
            if node.node_type == 1 and node.tag in DRAWING_TAGS and node.box is not None and node.box.finite() and node.box.intersects(viewport)
        ]  # type: ignore[misc]
    frames = [
        node.box
        for node in dom.nodes
        if node.tag in FRAME_TAGS
        and node.node_type == 1
        and node.box is not None
        and node.box.finite()
        and node.box.intersects(viewport)
        and dom.paints_at_all(node)
    ]
    return sensitive, frames  # type: ignore[return-value]


_SHOWN_ATTRIBUTES = frozenset({"title", "aria-label", "aria-description", "alt", "placeholder", "value", "label", "style"})


def _echo_boxes(dom: Dom, viewport: Box) -> list[Box]:
    """Les boîtes où la page recopie un secret saisi (un aperçu, un récapitulatif, un champ qui reprend la valeur) : le texte
    en est rédigé, l'image les masque comme le champ qui l'a reçu."""
    boxes = []
    for node in dom.nodes:
        carried = node.text if node.node_type == 3 else (node.input_value or "") + (node.text_value or "")
        if node.node_type == 1 and not (carried and needs_redaction(carried)):
            # Un secret recopié dans un attribut que la page montre (``title``, ``aria-label``, ``data-*``, ``style`` d'un contenu
            # produit par ``content: attr(...)``) : la boîte de l'élément est masquée.
            carried = " ".join(value for name, value in node.attributes.items() if name in _SHOWN_ATTRIBUTES or name.startswith("data-"))
        if not carried or not needs_redaction(carried):
            continue
        owner = dom.nodes[node.parent] if node.box is None and 0 <= node.parent < len(dom.nodes) else node
        box = owner.box
        if box is not None and box.finite() and box.intersects(viewport):
            boxes.append(box)
    boxes += _container_boxes(dom, viewport)
    return boxes


# Une recopie répartie sur plusieurs éléments (une lettre par ``span``) n'est dans aucun nœud de texte : le texte de chaque élément est
# lu, borné, et le plus petit élément qui porte la recopie est masqué. Un budget de caractères borne le coût sur une grande page.
CONTAINER_TEXT_LIMIT = 400
CONTAINER_BUDGET = 400_000


def _container_boxes(dom: Dom, viewport: Box) -> list[Box]:
    if not redaction_active():
        return []
    pieces: dict[int, list[str]] = {}
    sizes: dict[int, int] = {}
    budget = CONTAINER_BUDGET
    count = len(dom.nodes)
    for node in dom.nodes:
        if node.node_type != 3 or not node.text or budget <= 0:
            continue
        parent = node.parent
        while 0 <= parent < count and budget > 0:
            if sizes.get(parent, 0) < CONTAINER_TEXT_LIMIT:
                pieces.setdefault(parent, []).append(node.text)
                sizes[parent] = sizes.get(parent, 0) + len(node.text)
                budget -= len(node.text)
            parent = dom.nodes[parent].parent
    matched = {index for index, parts in pieces.items() if needs_redaction("".join(parts)[:CONTAINER_TEXT_LIMIT])}
    with_a_matching_child = {dom.nodes[index].parent for index in matched}
    # Un élément dont un seul nœud de texte porte déjà la recopie est masqué par la lecture des nœuds, non par celle-ci.
    holding_it_whole = {node.parent for node in dom.nodes if node.node_type == 3 and node.text and needs_redaction(node.text)}
    boxes = []
    for index in sorted(matched - with_a_matching_child - holding_it_whole):
        box = dom.nodes[index].box
        if box is not None and box.finite() and box.intersects(viewport):
            boxes.append(box)
    return boxes


def _published_line(item: _Shown) -> str:
    """Le texte d'une ligne de l'arbre tel qu'il quitte le module : la valeur d'un champ n'y figure pas."""
    return redact_text(item.line or "")


def _filtered(
    walk: _Walk, region: str | None, contains: str | None, role: str | None, filter_text: Callable[[_Shown], str]
) -> tuple[_Walk, observation_filter.Selection]:
    """Le parcours réduit à ce que le filtre garde ; les profondeurs repartent de la plus haute ligne gardée."""
    shown = walk.shown
    selection = observation_filter.select(
        walk.ax,
        [item.ax.get("nodeId") for item in shown],
        [item.line is not None for item in shown],
        walk.depths,
        region=region,
        contains=contains,
        text_of=lambda position: filter_text(shown[position]),
        role=role,
        roles=[item.role for item in shown],
    )
    kept = selection.positions
    base = min((walk.depths[p] for p in kept if shown[p].line is not None), default=0)
    reduced = _Walk(
        shown=[shown[p] for p in kept],
        depths=[max(walk.depths[p] - base, 0) for p in kept],
        omitted=walk.omitted,
        root=walk.root,
        ax=walk.ax,
    )
    return reduced, selection


def build(
    ax_raw: dict[str, Any],
    dom: Dom,
    viewport: Box,
    origin: Origin,
    *,
    tree_builder: Callable[..., list[str]] | None = None,
    region: str | None = None,
    contains: str | None = None,
    role: str | None = None,
    filter_text: Callable[[_Shown], str] | None = None,
    drawings: bool = False,
) -> Built:
    """Fusionne l'arbre d'accessibilité et l'instantané du document principal.

    ``counters.redacted_fields`` compte les champs sensibles visibles dont la valeur n'était pas vide
    et a été retenue ; un champ sensible vide est marqué sensible mais ne compte rien, puisqu'il n'y a
    rien à retenir. ``counters.omitted_not_visible`` compte chaque sous-arbre caché une fois.

    ``region``, ``contains`` et ``role`` réduisent l'arbre et les éléments avant les plafonds ; ils lisent les lignes
    déjà rédigées, ``filter_text`` ne sert qu'aux tests. La porte lit toute la page, filtrée ou non.
    """
    full_walk = _walk(ax_raw, dom, viewport)
    _name_containers(full_walk, dom)
    walk = full_walk
    selection: observation_filter.Selection | None = None
    if observation_filter.active(region, contains, role):
        walk, selection = _filtered(full_walk, region, contains, role, filter_text or _published_line)
    # Les doubles se jugent sur toute la page : un filtre qui écarte le contrôle ne ramène pas le conteneur qui le doublait.
    doubles = _doubles(full_walk, dom)
    candidates = sorted(
        (item for item in walk.shown if _is_candidate(item) and item.dom.index not in doubles),
        key=lambda item: item.dom.index,
    )
    lines_shown = sum(1 for item in walk.shown if item.line is not None)
    hidden_layers = _classify(walk, dom, viewport)
    max_marks = bounds.of("max_marks", MAX_MARKS)
    max_lines = bounds.of("max_tree_lines", MAX_TREE_LINES)
    if (not max_marks or len(candidates) <= max_marks) and (not max_lines or lines_shown <= max_lines):
        # Sous les plafonds, l'ordre de l'arbre ne change pas ; seul `covered` est dit.
        for item in walk.shown:
            item.layer = False
    counters: dict[str, Any] = {
        "omitted_not_visible": walk.omitted,
        "redacted_fields": 0,
        "frames_masked": 0,
        "marks": 0,
        "marks_truncated": False,
        "tree_lines": 0,
        "tree_truncated": False,
    }
    if selection is not None:
        counters["lines_before_filter"] = selection.lines_before
        counters["lines_after_filter"] = selection.lines_after
        if selection.region_found is not None:
            counters["region_found"] = selection.region_found
    fields = field_verdicts(dom, walk.ax)

    # Les éléments que le modèle peut désigner : quand il y en a trop, ceux au-dessus de la page d'abord,
    # puis ceux en vue ; ceux qui sont gardés sont numérotés dans l'ordre du document.
    kept, counters["marks_truncated"] = _keep(candidates, max_marks or len(candidates), key=lambda item: item.dom.index, rank=_rank)
    elements = [
        _with_gate_texts(_element(mark, item, dom, fields, origin, counters), item, dom, full_walk)
        for mark, item in enumerate(kept, start=1)
    ]
    # En vue, mais sous une couche qui prend le clic : un clic sur lui est refusé.
    for element, item in zip(elements, kept, strict=True):
        if item.covered:
            element.public["covered"] = True
    counters["marks"] = len(elements)
    masked_notices = [f"masked_field : {i18n.say('notice_masked_field')}"] if any(element.sensitive for element in elements) else []
    page_has_card_field = any(
        fields[item.dom.index].card for item in full_walk.shown if item.dom.index in fields
    )

    notices: list[str] = masked_notices
    if hidden_layers:
        notices.append(layer_not_in_tree_notice())
        counters["layers_not_in_tree"] = hidden_layers
    shown, depths = _without_repeated_drafts(walk, dom, elements, kept)
    try:
        tree_lines = (tree_builder or _tree)(shown, depths, counters)
    except Exception:  # noqa: BLE001 - un arbre en échec est retenu, jamais publié à moitié nettoyé
        tree_lines = []
        counters["tree_truncated"] = False
        notices.append(i18n.say("notice_tree_unavailable"))
    counters["tree_lines"] = len(tree_lines)
    if selection is None:
        unmarked = _unmarked_text_areas(dom, {element.backend_node_id for element in elements})
        if unmarked:
            counters["text_areas_unmarked"] = unmarked
            notices.append(text_area_unmarked_notice(unmarked))
        if counters["tree_lines"] <= 1 and not elements and not walk.omitted:
            notices.append(i18n.say("notice_page_not_painted"))

    sensitive_boxes, frame_boxes = mask_boxes(dom, viewport, fields, drawings=drawings)
    counters["frames_masked"] = len(frame_boxes)
    return Built(
        elements=elements,
        tree_lines=tree_lines,
        counters=counters,
        page_has_card_field=page_has_card_field,
        sensitive_boxes=sensitive_boxes,
        frame_boxes=frame_boxes,
        unmaskable=_unmaskable(dom, fields, walk.ax),
        title=redact_text(bounded_text(_ax_value(walk.root, "name"), bounds.of("max_name_chars", NAME_LIMIT))),
        notices=notices,
    )


# Nœuds lus sous un conteneur pour y trouver une image : une vignette n'en a qu'une, une page entière n'est pas un conteneur.
MAX_CONTAINER_NODES = 200
MAX_CONTENT_DEPTH = 50


def _tab_stop(node: DomNode) -> bool:
    """Vrai quand la page met le nœud dans l'ordre de la touche Tab (``tabindex`` entier, zéro ou positif)."""
    value = node.attributes.get("tabindex", "").strip()
    try:
        return int(value) >= 0
    except ValueError:
        return False


def _holds_image(dom: Dom, node: DomNode) -> bool:
    stack = list(dom.children(node))
    seen = 0
    most = bounds.of("max_container_nodes", MAX_CONTAINER_NODES) or math.inf
    while stack and seen < most:
        current = stack.pop()
        seen += 1
        if current.node_type == 1 and current.tag == "img":
            return True
        stack.extend(dom.children(current))
    return False


def _content_text(dom: Dom, node: DomNode, depth: int = 0) -> str:
    """Le texte qu'un conteneur tire de ses enfants : texte, ``aria-label`` ou ``alt`` d'image, comme le contrôle d'identité le relit."""
    if depth > (bounds.of("max_content_depth", MAX_CONTENT_DEPTH) or depth):
        return ""
    parts: list[str] = []
    for child in dom.children(node):
        if child.node_type == 3:
            parts.append(child.text)
        elif child.node_type == 1 and child.attributes.get("aria-hidden") != "true":
            inner = child.attributes.get("aria-label") or (child.attributes.get("alt", "") if child.tag == "img" else "")
            parts.append(f" {inner or _content_text(dom, child, depth + 1)} ")
    return "".join(parts)


def _container_label(dom: Dom, node: DomNode) -> str:
    label = bounded_text(node.attributes.get("aria-label", ""), bounds.of("max_name_chars", NAME_LIMIT))
    with bounds.deep_recursion(len(dom.nodes)):
        return label or bounded_text(_content_text(dom, node), bounds.of("max_name_chars", NAME_LIMIT))


def _name_containers(walk: _Walk, dom: Dom) -> None:
    """Pose ``label`` sur les conteneurs de texte ou d'image que le navigateur ne nomme pas, et ``image_container`` sur ceux qui sont des contrôles.

    Un conteneur sans rôle qui enveloppe une image est un contrôle quand la page l'écoute ou le met dans l'ordre de Tab, et
    qu'aucun contrôle déjà repéré ne le contient ni ne s'y trouve : le lien ou le bouton qu'il porte est alors le repère.
    Un conteneur de texte seul, cliquable et atteint par Tab (une puce à bascule), prend son texte s'il tient dans un nom :
    au-delà, c'est un bloc de contenu et non un libellé.
    """
    controls = {item.dom.index for item in walk.shown if item.role in MARKABLE_ROLES}
    holders = {ancestor.index for index in controls for ancestor in dom.ancestors(dom.nodes[index])}
    editors = {node.index for node in dom.nodes if is_editing_host(node)}
    for item in walk.shown:
        if item.role != "generic" or not (item.dom.clickable or _tab_stop(item.dom)):
            continue
        if item.dom.index in editors or any(a.index in editors for a in dom.ancestors(item.dom)):
            continue
        alone = item.dom.index not in holders and not any(a.index in controls for a in dom.ancestors(item.dom))
        if _holds_image(dom, item.dom):
            item.image_container = alone
            item.label = _container_label(dom, item.dom) if alone and not item.name else ""
        elif alone and not item.name and item.dom.clickable and _tab_stop(item.dom):
            with bounds.deep_recursion(len(dom.nodes)):
                whole = bounded_text(item.dom.attributes.get("aria-label") or _content_text(dom, item.dom), None)
            item.label = _container_label(dom, item.dom) if len(whole) <= NAME_LIMIT else ""


def _is_candidate_generic(item: _Shown) -> bool:
    """Un conteneur sans rôle est un repère s'il est cliquable ; un conteneur d'image suit sa propre règle."""
    return item.image_container if item.image_container is not None else item.dom.clickable


def _is_candidate(item: _Shown) -> bool:
    return item.role in MARKABLE_ROLES or (item.role == "generic" and _is_candidate_generic(item))


def _doubles(walk: _Walk, dom: Dom) -> set[int]:
    """Les conteneurs sans rôle ni nom qui redisent un contrôle nommé : ils l'enveloppent seul, ou il les enveloppe.

    Restent ceux que la page met dans l'ordre de la touche Tab, et ceux qui portent leur propre texte à côté du contrôle (la
    carte d'une annonce et son bouton « Ajouter aux favoris ») : ils sont une cible à part.
    """
    candidates = [item for item in walk.shown if _is_candidate(item)]
    nameless = [item for item in candidates if item.role == "generic" and not (item.name or item.label)]
    if not nameless:
        return set()
    skipped = {item.dom.index for item in nameless}
    named = {item.dom.index: item.name or item.label or "" for item in candidates if item.dom.index not in skipped}
    inside: dict[int, list[int]] = collections.defaultdict(list)
    for index in named:
        for ancestor in dom.ancestors(dom.nodes[index]):
            inside[ancestor.index].append(index)

    def wraps_it_alone(wrapper: DomNode) -> bool:
        held = inside.get(wrapper.index, [])
        return len(held) == 1 and bool(named[held[0]]) and not _says_more(dom, wrapper, held[0], named[held[0]])

    return {
        item.dom.index
        for item in nameless
        if not _tab_stop(item.dom)
        and (wraps_it_alone(item.dom) or any(named.get(ancestor.index) for ancestor in dom.ancestors(item.dom)))
    }


def _says_more(dom: Dom, wrapper: DomNode, control: int, name: str) -> bool:
    """Le conteneur montre-t-il, hors du contrôle qu'il enveloppe, un texte que le nom de ce contrôle ne dit pas ?"""
    pieces: list[str] = []
    stack = [wrapper]
    while stack:
        node = stack.pop()
        if node.index == control:
            continue
        if node.node_type == 3 and node.box is not None:
            pieces.append(node.text)
        stack.extend(reversed(dom.children(node)))
    own, said = ("".join(char for char in fold(text) if char.isalnum()) for text in ("".join(pieces), name))
    return bool(own) and own not in said


def _without_repeated_drafts(walk: _Walk, dom: Dom, elements: list[ElementRef], kept: list[_Shown]) -> tuple[list[_Shown], list[int]]:
    """Retire de l'arbre le texte d'un brouillon long que la liste des éléments rend entier, et donne la longueur de la valeur.

    Seulement quand la valeur est entière et le champ montré : ce qu'un plafond coupe, ou un champ sans repère, reste
    dans l'arbre. Ce que l'éditeur porte d'autre que du texte (un lien, un bouton) y reste aussi.
    """
    editors: set[int] = set()
    for element, item in zip(elements, kept, strict=True):
        value = element.public["value"]
        if element.sensitive or len(value) <= VALUE_LIMIT:
            continue
        whole = dom.text_content(item.dom, None) if element.editable else _raw_value(item, item.dom, element.input_type)
        if value != redact_text(bounded_text(whole, None)):
            continue
        element.public["value_length"] = len(value)
        if element.editable:
            editors.add(item.dom.index)
    if not editors:
        return walk.shown, walk.depths
    positions = [
        position
        for position, item in enumerate(walk.shown)
        if item.role != TEXT_ROLE or not any(ancestor.index in editors for ancestor in dom.ancestors(item.dom))
    ]
    return [walk.shown[p] for p in positions], [walk.depths[p] for p in positions]


def _line(role: str, name: str, node: dict[str, Any], parent_name: str | None) -> str | None:
    if not name and role in STRUCTURAL_ROLES:
        return None
    if role == TEXT_ROLE and (not name or name == parent_name):
        return None
    text = f"{bounded_text(role, 64)} {_quoted(name)}"
    if role == "heading":
        level = _ax_property(node, "level")
        if isinstance(level, (int, float)) and not isinstance(level, bool):
            text += f" level={int(level)}"
    return text


def _tree(shown: list[_Shown], depths: list[int], counters: dict[str, Any]) -> list[str]:
    lines = [(position, item) for position, item in enumerate(shown) if item.line is not None]
    by_rank: Callable[[tuple[int, _Shown]], int] = lambda pair: _rank(pair[1])  # noqa: E731
    max_lines = bounds.of("max_tree_lines", MAX_TREE_LINES) or len(lines) + 1
    kept, counters["tree_truncated"] = _keep(lines, max_lines, key=lambda pair: pair[0], rank=by_rank)
    if any(item.layer for _position, item in kept):
        # La ligne qui introduit la couche prend l'une des lignes.
        kept, counters["tree_truncated"] = _keep(lines, max_lines - 1, key=lambda pair: pair[0], rank=by_rank)
    layer = [(position, item) for position, item in kept if item.layer]
    # Rédaction des secrets enregistrés, avant que les lignes quittent le module.
    output = []
    if layer:
        output.append(redact_text(OVERLAY_LINE))
        base = min(depths[position] for position, _item in layer)
        output += [redact_text("  " * (depths[position] - base + 1) + (item.line or "")) for position, item in layer]
    output += [redact_text("  " * depths[position] + (item.line or "")) for position, item in kept if not item.layer]
    return output


def _keep(items: list[Any], limit: int, *, key: Callable[[Any], int], rank: Callable[[Any], int]) -> tuple[list[Any], bool]:
    """Au plus ``limit`` éléments : les rangs les plus bas d'abord, puis l'ordre du document ; ceux qui sont gardés le sont dans l'ordre du document."""
    if len(items) <= limit:
        return items, False
    ordered = sorted(items, key=lambda item: (rank(item), key(item)))
    return sorted(ordered[:limit], key=key), True


def _field_verdict(node: DomNode, *, ax_role: str | None, labels: Iterable[str] = ()) -> _Field:
    arguments = {keyword: node.attributes.get(attribute) for attribute, keyword in ATTRIBUTE_ARGUMENTS.items()}
    verdict = is_sensitive(tag=node.tag, role=ax_role, labels=labels, **arguments)
    return _Field(sensitive=verdict.sensitive, card=verdict.card)


# Ces contrôles n'ont pas de texte saisi : leur libellé dit ce qu'ils font (« Afficher le mot de passe »), pas ce qu'ils contiennent.
_VALUELESS_TYPES = frozenset({"submit", "button", "reset", "image", "checkbox", "radio", "file", "range", "color"})


def _labelled_verdict(dom: Dom, node: DomNode, *, ax_role: str | None, ax_name: str) -> _Field:
    """Le prédicat sur les attributs du champ, puis sur ce que la personne lit devant lui : son ``label`` et son nom accessible."""
    if node.attributes.get("type", "").lower() in _VALUELESS_TYPES:
        return _field_verdict(node, ax_role=ax_role)
    labels = list(dom.labels_for(node.attributes["id"])) if node.attributes.get("id") else []
    enclosing = dom.enclosing(node, "label")
    if enclosing is not None:
        labels.append(enclosing)
    texts = [ax_name, *(dom.text_content(label, NAME_LIMIT) for label in labels)]
    return _field_verdict(node, ax_role=ax_role, labels=texts)


def _element(
    mark: int, item: _Shown, dom: Dom, fields: dict[int, _Field], origin: Origin, counters: dict[str, Any]
) -> ElementRef:
    node = item.dom
    verdict = fields.get(node.index)
    sensitive = verdict is not None and verdict.sensitive
    input_type = node.attributes.get("type", "").lower() if node.tag == "input" else None
    editable = item.role == "textbox" and node.attributes.get("contenteditable", "none").lower() in EDITABLE_VALUES
    raw_value = dom.text_content(node, bounds.of("max_string_chars", LONG_VALUE_LIMIT)) if editable else _raw_value(item, node, input_type)
    if item.role == "combobox" and node.tag not in FIELD_TAGS:
        raw_value = _chosen_option(dom, node) or raw_value
    if sensitive:
        if raw_value:
            counters["redacted_fields"] += 1
        value = ""
    else:
        long_value = editable or node.tag == "textarea"
        value = redact_text(bounded_text(raw_value, bounds.of("max_string_chars", LONG_VALUE_LIMIT) if long_value else bounds.of("max_value_chars", VALUE_LIMIT)))
    form = dom.enclosing(node, "form")
    form_has_card = form is not None and any(
        fields[index].card for index in fields if dom.enclosing(dom.nodes[index], "form") is form
    )
    button_type = node.attributes.get("type", "").lower()
    submit_like = form is not None and (
        (node.tag == "button" and button_type in ("", "submit")) or (node.tag == "input" and button_type in ("submit", "image"))
    )
    in_viewport = item.in_viewport
    public: dict[str, Any] = {
        "mark": mark,
        "role": redact_text(bounded_text(item.role, 64)),
        "name": redact_text(item.name or item.label),
        "value": value,
    }
    if sensitive:
        public["masked"] = True
    states = [state for state in STATES if _ax_property(item.ax, state) in (True, "true")]
    if states:
        public["state"] = states
    public["in_viewport"] = in_viewport
    clickable_generic = item.role == "generic" and (node.clickable or bool(item.image_container))
    if clickable_generic:
        public["clickable_generic"] = True
    target = item.target
    assert target.box is not None
    return ElementRef(
        mark=mark,
        backend_node_id=node.backend_id,
        role=item.role,
        name=item.name or item.label,
        name_hash=name_hash(item.name),
        tag=node.tag,
        input_type=input_type,
        sensitive=sensitive,
        bounds=target.box,
        in_viewport=in_viewport,
        form_backend_id=form.backend_id if form is not None else None,
        form_has_card_field=form_has_card,
        is_submit_like=submit_like,
        origin=origin,
        public=public,
        editable=editable,
        press_backend_id=item.press.backend_id if item.press is not None else None,
        field_hints=_field_hints(node, editable),
        name_from_placeholder=name_from_placeholder(item.ax),
        icons=_icons(dom, node),
    )


def _icons(dom: Dom, node: DomNode) -> str:
    """Les cibles des ``use`` sous un contrôle sans texte ni étiquette, dans l'ordre du document ; ``""`` sinon."""
    if node.attributes.get("aria-label") or node.attributes.get("aria-labelledby"):
        return ""
    found: list[str] = []
    stack = [node]
    while stack:
        current = stack.pop()
        if current.node_type == 3 and current.text.strip():
            return ""
        if current.tag == "use":
            found.append(current.attributes.get("href") or current.attributes.get("xlink:href") or "")
        else:
            stack.extend(reversed(dom.children(current)))
    return "\n".join(found)


def _field_hints(node: DomNode, editable: bool) -> tuple[str, ...]:
    """Les attributs d'un champ qui disent ce qu'il règle, lus par la porte seule (``sensitive_field.account_hints``)."""
    if node.tag not in FIELD_TAGS and not editable:
        return ()
    return account_hints(node.attributes)


def _chosen_option(dom: Dom, node: DomNode) -> str:
    """Le texte de l'option retenue d'une liste personnalisée, lue dans la liste que le composant contrôle, ouverte ou non."""
    owned = " ".join(node.attributes.get(name, "") for name in ("aria-controls", "aria-owns")).split()
    for identifier in owned:
        root = dom.by_id(identifier)
        if root is None:
            continue
        stack = [root]
        while stack:
            current = stack.pop()
            if current.attributes.get("aria-selected", "").lower() == "true" and (
                current.attributes.get("role") == "option" or current.tag == "option"
            ):
                return dom.text_content(current, bounds.of("max_value_chars", VALUE_LIMIT))
            stack.extend(reversed(dom.children(current)))
    return ""


NON_TEXT_INPUT_TYPES = frozenset({"hidden", "checkbox", "radio", "button", "submit", "reset", "image", "file", "range", "color"})


def _unmarked_text_areas(dom: Dom, marked: set[int]) -> int:
    """Les zones de texte que l'opérateur voit et qui n'ont pas de repère : le modèle ne peut pas les viser."""
    count = 0
    for node in dom.nodes:
        if node.node_type != 1 or node.backend_id in marked or not dom.visible(node):
            continue
        if node.tag == "textarea" or (node.tag == "input" and node.attributes.get("type", "").lower() not in NON_TEXT_INPUT_TYPES):
            count += 1
        elif node.attributes.get("contenteditable", "none").lower() in EDITABLE_VALUES:
            parent = dom.parent(node)
            if parent is None or parent.attributes.get("contenteditable", "none").lower() not in EDITABLE_VALUES:
                count += 1
    return count


def _with_gate_texts(element: ElementRef, item: _Shown, dom: Dom, walk: _Walk) -> ElementRef:
    """Ajoute les textes autour de l'élément que la porte lit pour décider s'il faut armer."""
    node = item.dom
    button_value = ""
    if node.tag == "button" or (node.tag == "input" and (element.input_type or "") in ("submit", "button", "image", "reset")):
        button_value = bounded_text(node.attributes.get("value", ""), bounds.of("max_name_chars", NAME_LIMIT))
    form_name = ""
    form = dom.enclosing(node, "form")
    if form is not None:
        form_name = _ax_name_of(walk.ax, form.backend_id) or bounded_text(form.attributes.get("aria-label", ""), bounds.of("max_name_chars", NAME_LIMIT))
    fieldset = dom.enclosing(node, "fieldset")
    if fieldset is not None:
        legend = next((child for child in dom.children(fieldset) if child.tag == "legend"), None)
        if legend is not None:
            most = bounds.of("max_name_chars", NAME_LIMIT)
            form_name = bounded_text(f"{form_name} {dom.text_content(legend, most)}", most)
    heading = ""
    for shown in walk.shown:
        if shown.role == "heading" and shown.dom.index < node.index:
            heading = shown.name
    return replace(
        element,
        button_value=button_value,
        title=bounded_text(node.attributes.get("title", ""), bounds.of("max_name_chars", NAME_LIMIT)),
        form_name=form_name,
        heading=heading,
        href=node.attributes.get("href", "")[:bounds.of("max_address_chars", HREF_LIMIT)] if node.tag in ("a", "area") else "",
    )


def _ax_name_of(ax: dict[str, dict[str, Any]], backend_id: int) -> str:
    for node in ax.values():
        if node.get("backendDOMNodeId") == backend_id and not node.get("ignored"):
            return bounded_text(_ax_value(node, "name"), bounds.of("max_name_chars", NAME_LIMIT))
    return ""


def _raw_value(item: _Shown, node: DomNode, input_type: str | None) -> str:
    if node.tag in FIELD_TAGS:
        if input_type in ("checkbox", "radio"):
            return ""
        if node.tag == "textarea":
            return node.text_value or node.input_value or ""
        if node.tag == "select":
            value = _ax_value(item.ax, "value")
            return value if isinstance(value, str) else ""
        return node.input_value or ""
    value = _ax_value(item.ax, "value")
    return value if isinstance(value, str) else ""


def _hidden_without_ax_node(dom: Dom, ax_backends: set[int], omitted_roots: set[int]) -> int:
    """Les éléments sans boîte (display: none) que l'arbre d'accessibilité laisse entièrement de côté.

    Chaque sous-arbre caché compte une fois, à son élément de tête.
    """
    count = 0
    for node in dom.nodes:
        if node.node_type != 1 or node.box is not None or node.tag in NEVER_RENDERED_TAGS:
            continue
        if node.backend_id in ax_backends:
            continue
        parent = dom.parent(node)
        if parent is None or parent.box is None:
            continue
        if parent.tag in FIELD_TAGS or dom.inside_field(node):
            continue
        if node.index in omitted_roots or any(a.index in omitted_roots for a in dom.ancestors(node)):
            continue
        count += 1
    return count


def _unmaskable(dom: Dom, fields: dict[int, _Field], ax: dict[str, dict[str, Any]]) -> bool:
    """Vrai quand un champ sensible que l'arbre montre n'a pas de boîte utilisable : il n'a pas pu être masqué."""
    shown_by_tree = {
        node.get("backendDOMNodeId") for node in ax.values() if not node.get("ignored") and isinstance(node.get("backendDOMNodeId"), int)
    }
    for index, verdict in fields.items():
        node = dom.nodes[index]
        if verdict.sensitive and (node.box is None or not node.box.finite()) and node.backend_id in shown_by_tree:
            return True
    return False


# --- Image --------------------------------------------------------------------------------

MaskDrawer = Callable[[Image.Image, tuple[int, int, int, int], str], None]


def draw_mask(image: Image.Image, rect: tuple[int, int, int, int], kind: str) -> None:
    """Un rectangle plein ; sur un cadre, avec l'avis écrit dedans."""
    x0, y0, x1, y1 = rect
    if x1 <= x0 or y1 <= y0:
        return
    tile = Image.new("RGB", (x1 - x0, y1 - y0), MASK_COLOUR)
    if kind == "frame":
        pen = ImageDraw.Draw(tile)
        pen.fontmode = "1"  # deux couleurs seulement : aucun mélange avec le remplissage
        font, text = _notice_font()
        pen.text((6, 6), text, fill=MASK_TEXT_COLOUR, font=font)
    image.paste(tile, (x0, y0))


@functools.cache
def _notice_font() -> tuple[ImageFont.FreeTypeFont | ImageFont.ImageFont, str]:
    # La police fournie avec Pillow n'a pas de lettres accentuées.
    for name in NOTICE_FONTS:
        try:
            return ImageFont.truetype(name, 14), FRAME_NOTICE
        except OSError:
            continue
    return ImageFont.load_default(size=14), FRAME_NOTICE


def _decode_png(png: bytes) -> Image.Image:
    # Décodée depuis la mémoire : l'image ne touche jamais un fichier.
    parser = ImageFile.Parser()
    parser.feed(png)
    image = parser.close()
    if image.format != "PNG":
        raise ValueError("the browser did not return a PNG image")
    return image.convert("RGB")


class CaptureFailed(Exception):
    """Un masque n'a pas pu être placé : l'image ne doit pas quitter le serveur."""


@dataclass(frozen=True)
class Rendered:
    png: bytes
    width: int
    height: int
    scale: float
    mask_rects: tuple[tuple[int, int, int, int], ...]
    mark_rects: dict[int, tuple[int, int, int, int]]


def _image_rect(box: Box, viewport: Box, sx: float, sy: float, size: tuple[int, int]) -> tuple[int, int, int, int]:
    # Arrondi vers l'extérieur, rogné à l'image : un masque ne laisse jamais un pixel de sa boîte découvert.
    x0 = max(0, math.floor((box.x - viewport.x) * sx))
    y0 = max(0, math.floor((box.y - viewport.y) * sy))
    x1 = min(size[0], math.ceil((box.right - viewport.x) * sx))
    y1 = min(size[1], math.ceil((box.bottom - viewport.y) * sy))
    return x0, y0, max(x0, x1), max(y0, y1)


def render(
    png: bytes,
    viewport: Box,
    *,
    sensitive_boxes: Sequence[Box],
    frame_boxes: Sequence[Box],
    marks: Sequence[tuple[int, Box]],
    mask_drawer: MaskDrawer = draw_mask,
    max_width: int | None = -1,
    device_view: tuple[float, float] | None = None,
) -> Rendered:
    """D'abord les masques, sur l'image entière ; puis la réduction ; puis les repères, jamais sur un masque.

    ``device_view`` est la taille de la vue en pixels de l'appareil, telle que le navigateur l'énonce.
    L'image est une découpe de la vue depuis son coin supérieur gauche, arrondie à des pixels entiers,
    pas la vue étirée pour s'y ajuster : quand elle est un pixel trop courte, une boîte est tout de même
    placée avec le rapport du navigateur entre la vue et sa taille CSS, et le rapport de l'image à la vue
    déplacerait une boîte du bord lointain jusqu'à un pixel, loin de son champ. Sans lui, l'image est
    supposée couvrir la fenêtre d'affichage.
    """
    try:
        image = _decode_png(png)
        span_width, span_height = device_view if device_view is not None else image.size
        sx = span_width / viewport.width if viewport.width > 0 else 1.0
        sy = span_height / viewport.height if viewport.height > 0 else 1.0
        masks = [(box, "field") for box in sensitive_boxes] + [(box, "frame") for box in frame_boxes]
        for box, kind in masks:
            mask_drawer(image, _image_rect(box, viewport, sx, sy, image.size), kind)
        scale = 1.0
        if max_width == -1:
            max_width = bounds.of("max_image_width", MAX_IMAGE_WIDTH)
        if max_width is not None and image.width > max_width:
            scale = max_width / image.width
            image = image.resize((max_width, max(1, round(image.height * scale))), Image.Resampling.LANCZOS)
            sx, sy = sx * scale, sy * scale
            # La réduction mélange les bords de chaque masque avec leurs voisins :
            # les masques sont posés de nouveau à la taille réduite.
            for box, kind in masks:
                mask_drawer(image, _image_rect(box, viewport, sx, sy, image.size), kind)
        mask_rects = tuple(_image_rect(box, viewport, sx, sy, image.size) for box, _kind in masks)
    except CaptureFailed:
        raise
    except Exception as exc:  # noqa: BLE001 - tout échec pendant le masquage garde l'image chez soi
        raise CaptureFailed(type(exc).__name__) from None
    mark_rects = _draw_marks(image, marks, viewport, sx, sy, mask_rects)
    output = io.BytesIO()
    image.save(output, format="PNG")
    return Rendered(output.getvalue(), image.width, image.height, scale, mask_rects, mark_rects)


def _draw_marks(
    image: Image.Image,
    marks: Sequence[tuple[int, Box]],
    viewport: Box,
    sx: float,
    sy: float,
    mask_rects: Sequence[tuple[int, int, int, int]],
) -> dict[int, tuple[int, int, int, int]]:
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    pen = ImageDraw.Draw(overlay)
    font = ImageFont.load_default(size=12)
    placed: dict[int, tuple[int, int, int, int]] = {}
    for mark, box in marks:
        x0, y0, x1, y1 = _image_rect(box, viewport, sx, sy, image.size)
        if x1 <= x0 or y1 <= y0:
            continue
        placed[mark] = (x0, y0, x1, y1)
        pen.rectangle((x0 - 2, y0 - 2, x1 + 1, y1 + 1), outline=MARK_COLOUR, width=2)
        label = str(mark)
        left, top, right, bottom = pen.textbbox((0, 0), label, font=font)
        width, height = right - left + 6, bottom - top + 4
        for bx, by in ((x0 - 2, y0 - height - 2), (x0 - width - 2, y0 - 2), (x0, y0), (x0 - 2, y1 + 2)):
            badge = (bx, by, bx + width, by + height)
            if bx < 0 or by < 0 or badge[2] > image.width or badge[3] > image.height:
                continue
            if any(_overlap(badge, rect) for rect in mask_rects):
                continue
            pen.rectangle(badge, fill=MARK_COLOUR)
            pen.text((bx + 3 - left, by + 2 - top), label, fill=BADGE_TEXT_COLOUR, font=font)
            break
    # Les repères sont dessinés après les masques mais jamais dessus.
    for x0, y0, x1, y1 in mask_rects:
        if x1 > x0 and y1 > y0:
            overlay.paste((0, 0, 0, 0), (x0, y0, x1, y1))
    base = image.convert("RGBA")
    base.alpha_composite(overlay)
    image.paste(base.convert("RGB"))
    return placed


def _overlap(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


# --- Le module qu'utilisent les outils ----------------------------------------------------

Admit = Callable[[Origin | None], Awaitable[bool]]


class _PageChanged(Exception):
    pass


@dataclass(frozen=True)
class DocumentReading:
    """Le document d'un onglet à un instant : son cadre principal, son origine, la vue et le DOM."""

    frame: FrameInfo
    origin: Origin
    viewport: Box
    dom: Dom
    # Les nœuds sous la région demandée ; None sans région.
    within: set[int] | None = None


@dataclass
class _Reading:
    frame: FrameInfo
    origin: Origin
    viewport: Box
    ax: dict[str, Any]
    dom: Dom
    png: bytes | None
    # La vue en pixels de l'appareil, telle que le navigateur l'énonce ; lue avec l'image, qui est placée d'après elle.
    device_view: tuple[float, float] | None = None
    # Faux quand les boîtes à masquer ont bougé entre l'instantané et l'image.
    masks_stable: bool = True
    # Le document porte un identifiant : ses dessins sont masqués.
    drawings: bool = False


class Perception:
    """Observations des onglets possédés, filtrées par les sites autorisés par l'opérateur."""

    def __init__(
        self,
        registry: TabRegistry,
        *,
        admit: Admit,
        mask_drawer: MaskDrawer = draw_mask,
        tree_builder: Callable[..., list[str]] | None = None,
        bound: Callable[[Tab], Awaitable[bool]] | None = None,
    ) -> None:
        self._registry = registry
        self._admit = admit
        # Dit si le document d'un onglet porte un identifiant saisi (``DocumentGuards``) ; posé après coup par ce qui tient les gardes.
        self.bound = bound
        self._mask_drawer = mask_drawer
        self._tree_builder = tree_builder
        self._snapshots: dict[str, collections.deque[Snapshot]] = {}
        self._background_told: set[str] = set()

    # --- opérations publiques -----------------------------------------------------------------

    async def observe(
        self,
        tab: Tab,
        *,
        image: bool = True,
        region: str | None = None,
        contains: str | None = None,
        role: str | None = None,
        text_limit: int | None = None,
        focus: bool = False,
    ) -> Observation:
        """Lit la page une fois, vérifie son origine avant et après, et construit ce que voit le modèle.

        ``region``, ``contains`` et ``role`` réduisent l'arbre et les éléments rendus (``observation_filter``).
        ``text_limit`` demande aussi le texte entier de la page, sous ce nombre de caractères (``reading``).
        ``focus`` dit aussi quel élément a le focus (``server.focused``, ``page_content.focused``) ; une observation qui sert
        une action ne le demande pas."""
        changed = 0
        unreachable_retry = True
        while True:
            try:
                reading = await self._read(tab, image=image, full=True)
            except DialogBlocking:
                return await self._dialog_observation(tab)
            except _PageChanged:
                changed += 1
                if changed >= 2:
                    raise ToolError("page_changed_during_capture", i18n.say("err_page_changed_during_read")) from None
                continue
            except ToolError as exc:
                # Une lecture qui n'a pas abouti alors que la connexion tient : un seul nouvel essai ; un navigateur
                # perdu se dit tout de suite, sans second essai.
                if exc.code == "browser_unreachable" and unreachable_retry and self._registry.connected:
                    unreachable_retry = False
                    continue
                raise
            observation = self._observation(
                tab, reading, image=image, region=region, contains=contains, role=role, text_limit=text_limit
            )
            if await self._in_background(tab):
                observation.server.setdefault("notices", []).append(self._background_notice(tab))
            if focus:
                await self._add_focus(tab, observation)
            return observation

    async def _add_focus(self, tab: Tab, observation: Observation) -> None:
        """Ajouter où est le focus. Le nom lu est écrit par la page : il va sous ``page_content``, jamais sous ``server``.
        Une lecture que le navigateur ne rend pas laisse l'observation sans ``focused``."""
        from .focus import read_focus

        if observation.snapshot is None:
            return
        try:
            found = await read_focus(self._registry, tab, observation.snapshot)
        except (DialogBlocking, ToolError, CdpError):
            return
        if found is None:
            observation.server["focused"] = None
            return
        observation.server["focused"] = {"role": found.role, "marked": found.marked, "named": found.named}
        if found.named and observation.page_content is not None:
            observation.page_content["focused"] = {"name": redact_text(found.name)}

    def _background_notice(self, tab: Tab) -> str:
        """L'avis en entier la première fois pour cet onglet, puis en une ligne."""
        if tab.tab_id in self._background_told:
            return i18n.say("notice_tab_in_background_again")
        self._background_told.add(tab.tab_id)
        return i18n.say("notice_tab_in_background")

    async def _in_background(self, tab: Tab) -> bool:
        """Le document de l'onglet est-il caché ? Illisible : non."""
        try:
            result = await self._registry.run_script(tab, "tab_visibility")
        except (DialogBlocking, ToolError, CdpError):
            return False
        return (result.get("result") or {}).get("value") == "hidden"

    def forget(self, tab_id: str) -> None:
        """Oublier les instantanés d'un onglet que la personne a eu en main : ses anciens repères ne servent plus."""
        self._snapshots.pop(tab_id, None)

    def latest_snapshot(self, tab_id: str) -> Snapshot | None:
        """Le dernier instantané de l'onglet, s'il y en a un ; il peut décrire une page qui a bougé depuis."""
        kept = self._snapshots.get(tab_id)
        return kept[-1] if kept else None

    def snapshot(self, tab_id: str, snapshot_id: str) -> Snapshot:
        """L'un des derniers instantanés de l'onglet, ou ``snapshot_stale``."""
        for snapshot in self._snapshots.get(tab_id, ()):
            if snapshot.snapshot_id == snapshot_id:
                return snapshot
        raise ToolError("snapshot_stale", i18n.say("err_snapshot_gone"))

    async def capture_masked_png(self, tab: Tab) -> bytes:
        """La fenêtre d'affichage avec les mêmes masques et sans repères, pour la preuve ; rien d'autre n'en fait une."""
        for _attempt in range(2):
            try:
                reading = await self._read(tab, image=True, full=True)
            except DialogBlocking:
                raise ToolError("capture_unavailable", i18n.say("err_image_not_published")) from None
            except _PageChanged:
                continue
            built = build(reading.ax, reading.dom, reading.viewport, reading.origin, drawings=reading.drawings)
            if built.unmaskable or reading.png is None or not reading.masks_stable:
                raise ToolError("capture_unavailable", i18n.say("err_image_not_published"))
            try:
                rendered = render(
                    reading.png,
                    reading.viewport,
                    sensitive_boxes=built.sensitive_boxes,
                    frame_boxes=built.frame_boxes,
                    marks=(),
                    mask_drawer=self._mask_drawer,
                    max_width=None,
                    device_view=reading.device_view,
                )
            except CaptureFailed:
                raise ToolError("capture_unavailable", i18n.say("err_image_not_published")) from None
            return rendered.png
        raise ToolError("page_changed_during_capture", i18n.say("err_page_changed_during_read"))

    async def wait_for(
        self, tab: Tab, *, kind: str, value: Any = None, timeout_s: float = DEFAULT_WAIT_S
    ) -> WaitResult:
        """Attend le chargement, un texte ou un élément, par des lectures légères toutes les 300 ms.

        N'attend jamais un réseau calme. ``wait_timeout`` à l'échéance.
        """
        limit = _wait_timeout(timeout_s)
        if kind == "load":
            try:
                await self._gate(tab)
                loaded = await self._registry.wait_loaded(tab, timeout_s=limit)
                if loaded:
                    await self._gate(tab)
            except DialogBlocking:
                return WaitResult(met=False, dialog_open=True)
            if loaded:
                return WaitResult(met=True)
            raise ToolError("wait_timeout", i18n.say("err_wait_timeout"))
        if kind == "text":
            if not isinstance(value, str) or not value:
                raise ValueError("a text wait needs a non-empty text")
            wanted = bounded_text(value, bounds.of("max_name_chars", NAME_LIMIT))

            def met(names: list[tuple[str, str]]) -> bool:
                return any(wanted in name for _role, name in names)

        elif kind == "element":
            if not isinstance(value, dict) or not isinstance(value.get("role"), str) or not isinstance(value.get("name"), str):
                raise ValueError("an element wait needs {'role': ..., 'name': ...}")
            role, name = value["role"], bounded_text(value["name"], bounds.of("max_name_chars", NAME_LIMIT))

            def met(names: list[tuple[str, str]]) -> bool:
                return (role, name) in names

        else:
            raise ValueError("kind is load, text or element")
        deadline = time.monotonic() + limit
        first: _TreeState | None = None
        last: _TreeState | None = None
        changed = False
        while True:
            try:
                reading = await self._read(tab, image=False, full=False)
            except DialogBlocking:
                return WaitResult(met=False, dialog_open=True)
            except _PageChanged:
                reading = None
            if reading is not None:
                names, state = _wait_view(reading.ax, reading.dom, reading.viewport)
                if last is None:
                    first = state
                elif state.signature != last.signature:
                    changed = True
                last = state
                if met(names):
                    return WaitResult(met=True)
            if time.monotonic() + POLL_INTERVAL_S > deadline:
                raise ToolError(
                    "wait_timeout", i18n.say("err_wait_timeout"), extra_server={"wait": _wait_report(first, last, changed)}
                )
            await asyncio.sleep(POLL_INTERVAL_S)

    # --- lecture ------------------------------------------------------------------------------

    async def _gate(self, tab: Tab) -> tuple[FrameInfo, Origin]:
        """L'origine du cadre principal, refusée sauf si la politique d'origines l'admet."""
        frame = await self._registry.main_frame_info(tab, stop_on_dialog=True)
        if not await self._admit(frame.origin):
            raise origin_not_allowed(origin_label(frame))
        return frame, frame.origin

    async def read_document(self, tab: Tab, region: str | None = None) -> DocumentReading:
        """Le document seul, sans arbre d'accessibilité ni image : l'instantané du DOM et les mesures de la vue.

        Ce que `save_page` relit à chaque pas. L'origine est vérifiée avant et après, comme pour une observation ; une
        page qui a changé de document pendant la lecture est relue une fois, puis refusée.
        """
        for _attempt in range(2):
            try:
                reading = await self._read(tab, image=False, full=True, with_ax=region is not None)
            except _PageChanged:
                continue
            within = None if region is None else _region_within(reading.ax, reading.dom, region)
            return DocumentReading(
                frame=reading.frame, origin=reading.origin, viewport=reading.viewport, dom=reading.dom, within=within
            )
        raise ToolError("page_changed_during_capture", i18n.say("err_page_changed_during_read"))

    async def _read(self, tab: Tab, *, image: bool, full: bool, with_ax: bool = True) -> _Reading:
        frame, origin = await self._gate(tab)
        metrics = await self._registry.read(tab, "Page.getLayoutMetrics")
        viewport = _viewport(metrics)
        ax = await self._registry.read(tab, "Accessibility.getFullAXTree") if with_ax else {}
        raw = await self._registry.read(tab, "DOMSnapshot.captureSnapshot", SNAPSHOT_PARAMS if full else LIGHT_SNAPSHOT_PARAMS)
        png = None
        zoom = _page_zoom(metrics) if image else None
        if zoom is not None:
            shot = await self._registry.read(
                tab,
                "Page.captureScreenshot",
                {"format": "png", "clip": _screenshot_clip(viewport, zoom), "captureBeyondViewport": False},
            )
            try:
                png = base64.b64decode(shot.get("data", ""), validate=True)
            except (binascii.Error, ValueError, TypeError):
                png = None
            if png is not None and not _image_fits_view(png, metrics):
                png = None
        dom = Dom(raw, _device_scale(metrics))
        drawings = bool(self.bound is not None and await self.bound(tab))
        masks_stable = True
        if png is not None:
            # L'image est prise après l'instantané : si un champ sensible ou un cadre a bougé entre-temps, son masque
            # le manquerait. Relire les boîtes et ne garder l'image que si elles n'ont pas bougé, ni le zoom
            # auquel la découpe a été faite.
            metrics_after = await self._registry.read(tab, "Page.getLayoutMetrics")
            dom_after = Dom(
                await self._registry.read(tab, "DOMSnapshot.captureSnapshot", LIGHT_SNAPSHOT_PARAMS), _device_scale(metrics_after)
            )
            masks_stable = (
                _viewport(metrics_after) == viewport
                and _page_zoom(metrics_after) == zoom
                and mask_boxes(dom, viewport, field_verdicts(dom), drawings=drawings)
                == mask_boxes(dom_after, viewport, field_verdicts(dom_after), drawings=drawings)
            )
        after = await self._registry.main_frame_info(tab, stop_on_dialog=True)
        if after.origin != frame.origin or after.loader_id != frame.loader_id:
            raise _PageChanged()
        return _Reading(
            frame=frame,
            origin=origin,
            viewport=viewport,
            ax=ax,
            dom=dom,
            png=png,
            device_view=_device_view(metrics) if png is not None else None,
            masks_stable=masks_stable,
            drawings=drawings,
        )

    # --- construction des sorties -------------------------------------------------------------

    def _observation(
        self,
        tab: Tab,
        reading: _Reading,
        *,
        image: bool,
        region: str | None = None,
        contains: str | None = None,
        role: str | None = None,
        text_limit: int | None = None,
    ) -> Observation:
        built = build(
            reading.ax,
            reading.dom,
            reading.viewport,
            reading.origin,
            tree_builder=self._tree_builder,
            region=region,
            contains=contains,
            role=role,
            drawings=reading.drawings,
        )
        notices = list(built.notices)
        if reading.frame.mime_type == PDF_MIME_TYPE:
            notices = [notice for notice in notices if not notice.startswith("page_not_painted")] + [i18n.say("notice_pdf_in_tab")]
        text_read: reading_module.TextRead | None = None
        if text_limit is not None:
            text_read = reading_module.read_text(
                reading.dom,
                limit=text_limit,
                origin=reading.origin,
                within=_region_within(reading.ax, reading.dom, region) if region is not None else None,
                contains=contains,
            )
            built.counters.update(
                {"text_chars": text_read.chars, "text_truncated": text_read.truncated, "frames_read": text_read.frames_read}
            )
        published: bytes | None = None
        server_image: dict[str, Any] | None = None
        if not image:
            capture = "not_requested"
        elif reading.png is None or built.unmaskable or not reading.masks_stable:
            capture = "unavailable"
        else:
            marks = [(element.mark, element.bounds) for element in built.elements if element.in_viewport]
            try:
                rendered = render(
                    reading.png,
                    reading.viewport,
                    sensitive_boxes=built.sensitive_boxes,
                    frame_boxes=built.frame_boxes,
                    marks=marks,
                    mask_drawer=self._mask_drawer,
                    device_view=reading.device_view,
                )
            except CaptureFailed:
                capture = "unavailable"
            else:
                capture = "ok"
                published = rendered.png
                server_image = {"width": rendered.width, "height": rendered.height, "scale": rendered.scale}
        if capture == "unavailable":
            notices.append(f"capture_unavailable : {i18n.say('err_image_not_published')}")
        snapshot = Snapshot(
            snapshot_id=os.urandom(16).hex(),
            tab_id=tab.tab_id,
            loader_id=reading.frame.loader_id,
            origin=reading.origin,
            viewport=reading.viewport,
            elements=tuple(built.elements),
            tree_lines=tuple(built.tree_lines),
            counters=dict(built.counters),
            page_has_card_field=built.page_has_card_field,
            image_png=published,
        )
        self._snapshots.setdefault(tab.tab_id, collections.deque(maxlen=SNAPSHOTS_KEPT)).append(snapshot)
        server: dict[str, Any] = {
            "tab_id": tab.tab_id,
            "snapshot_id": snapshot.snapshot_id,
            "origin": reading.origin.canonical,
            # Le document auquel appartiennent les repères : une navigation en donne un nouveau.
            "loader_id": snapshot.loader_id,
            # La partie de la page en vue et jusqu'où le document s'étend, en pixels CSS.
            "viewport": {
                "width": reading.viewport.width,
                "height": reading.viewport.height,
                "scroll_x": reading.viewport.x,
                "scroll_y": reading.viewport.y,
                "content_height": reading.dom.content_height,
            },
            "capture": capture,
            "counters": dict(built.counters),
            "dialog_open": False,
            "notices": notices,
        }
        if server_image is not None:
            server["image"] = server_image
        page_content: dict[str, Any] = {
            "url": reading.frame.url,
            "title": built.title,
            "tree": list(built.tree_lines),
            "elements": [dict(element.public) for element in built.elements],
        }
        if text_read is not None:
            page_content["text"] = text_read.blocks
            if text_read.frames:
                page_content["frames"] = [{"title": frame.title, "text": frame.blocks} for frame in text_read.frames]
        return Observation(server=server, page_content=page_content, image_png=published, snapshot=snapshot)

    async def _dialog_observation(self, tab: Tab) -> Observation:
        dialog = tab.dialog or {}
        try:
            origin: Origin | None = origin_of_url(tab.dialog_url or "")
        except OriginError:
            origin = None
        allowed = await self._admit(origin)
        server: dict[str, Any] = {
            "tab_id": tab.tab_id,
            "capture": "unavailable",
            "dialog_open": True,
            "notices": [i18n.say("notice_dialog_open")],
        }
        page_content = None
        if allowed:
            server["origin"] = origin.canonical  # type: ignore[union-attr]
            page_content = {
                "dialog": {
                    "type": bounded_text(dialog.get("type", ""), 32),
                    "message": redact_text(bounded_text(dialog.get("message", ""), NAME_LIMIT * 5)),
                }
            }
        return Observation(server=server, page_content=page_content, image_png=None, snapshot=None)


def _region_within(ax_raw: dict[str, Any], dom: Dom, region: str) -> set[int]:
    """Les nœuds du document qui sont sous un repère de page de ce nom."""
    ax, _root = _ax_nodes(ax_raw)
    within: set[int] = set()
    for node in ax.values():
        if node.get("ignored") or _ax_value(node, "role") != region:
            continue
        backend = node.get("backendDOMNodeId")
        start = dom.by_backend.get(backend) if isinstance(backend, int) else None
        stack = [start] if start is not None else []
        while stack:
            current = stack.pop()
            within.add(current.index)
            stack.extend(dom.children(current))
    return within


def _viewport(metrics: dict[str, Any]) -> Box:
    try:
        css = metrics["cssVisualViewport"]
        box = Box(float(css["pageX"]), float(css["pageY"]), float(css["clientWidth"]), float(css["clientHeight"]))
    except (KeyError, TypeError, ValueError) as exc:
        raise SnapshotFormatError(type(exc).__name__) from None
    if not box.finite():
        raise SnapshotFormatError("viewport")
    if box.width <= 0 or box.height <= 0:
        raise ToolError("capture_unavailable", i18n.say("err_no_surface", size=f"{box.width:g}×{box.height:g}"))
    return box


def _device_scale(metrics: dict[str, Any]) -> float:
    """Pixels de l'appareil par pixel CSS, d'après les deux descriptions de la fenêtre d'affichage visuelle.

    L'instantané est en pixels de l'appareil et la fenêtre en pixels CSS, donc aucun des deux ne donne le
    facteur seul ; le navigateur donne la fenêtre dans les deux unités et leur rapport est le facteur. Un
    zoom par pincement divise les deux par le même nombre : le rapport ne bouge pas. Une page qui ne peut
    pas être mise dans une seule unité est refusée, pas lue comme si le facteur valait 1 : un masque mal
    placé publierait le champ qu'il devait cacher.
    """
    try:
        device = float(metrics["visualViewport"]["clientWidth"])
        css = float(metrics["cssVisualViewport"]["clientWidth"])
    except (KeyError, TypeError, ValueError) as exc:
        raise SnapshotFormatError(type(exc).__name__) from None
    if not (math.isfinite(device) and math.isfinite(css)) or device <= 0 or css <= 0:
        raise SnapshotFormatError("device_scale")
    return device / css


def _page_zoom(metrics: dict[str, Any]) -> float | None:
    """Le zoom de page (la touche Ctrl + du navigateur), ou None quand les métriques n'en donnent pas d'utilisable.

    La découpe d'une image se fait en pixels CSS multipliés par ce nombre. Le lire comme 1 quand il manque
    découperait une autre partie de la page que celle sur laquelle les masques sont posés, et l'image
    partirait avec ses champs sensibles en vue : sans zoom, il n'y a pas d'image.
    """
    try:
        zoom = metrics["visualViewport"]["zoom"]
    except (KeyError, TypeError):
        return None
    if isinstance(zoom, bool) or not isinstance(zoom, (int, float)):
        return None
    zoom = float(zoom)
    return zoom if math.isfinite(zoom) and zoom > 0 else None


def _screenshot_clip(viewport: Box, zoom: float) -> dict[str, float]:
    """La partie de la page à capturer, dans l'unité où le navigateur lit une découpe : pixels CSS multipliés par le zoom."""
    return {"x": viewport.x * zoom, "y": viewport.y * zoom, "width": viewport.width * zoom, "height": viewport.height * zoom, "scale": 1}


def _device_view(metrics: dict[str, Any]) -> tuple[float, float]:
    """La taille de la vue en pixels de l'appareil, telle que le navigateur l'énonce ; refusée si ce n'est pas une taille utilisable."""
    try:
        device = metrics["visualViewport"]
        size = (float(device["clientWidth"]), float(device["clientHeight"]))
    except (KeyError, TypeError, ValueError) as exc:
        raise SnapshotFormatError(type(exc).__name__) from None
    if not all(math.isfinite(side) and side > 0 for side in size):
        raise SnapshotFormatError("device_view")
    return size


def _image_fits_view(png: bytes, metrics: dict[str, Any]) -> bool:
    """Vrai quand l'image a la taille de la vue en pixels de l'appareil, à l'arrondi de la découpe près.

    Quelle qu'en soit la raison, une image d'une autre taille ne montre pas la vue sur laquelle les masques sont posés.
    """
    try:
        wanted = _device_view(metrics)
        size = _decode_png(png).size
    except Exception:  # noqa: BLE001 - une taille illisible est une taille qu'on ne peut pas contrôler
        return False
    return all(abs(got - want) <= IMAGE_SIZE_SLACK_PX for got, want in zip(size, wanted, strict=True))


@dataclass(frozen=True)
class _TreeState:
    """Ce qu'une relecture légère garde de l'arbre pour dire ce que la page faisait : des comptes et une empreinte, jamais un texte."""

    lines: int
    signature: str
    busy: int


def _wait_view(ax_raw: dict[str, Any], dom: Dom, viewport: Box) -> tuple[list[tuple[str, str]], _TreeState]:
    shown = _walk(ax_raw, dom, viewport).shown
    lines = [item.line for item in shown if item.line is not None]
    # Le navigateur rend la propriété busy comme un booléen dont la valeur est 1 ou 0 (Chrome 155), pas true ou false.
    busy = sum(1 for item in shown if _ax_property(item.ax, "busy") in (True, 1))
    signature = hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()
    return [(item.role, item.name) for item in shown], _TreeState(len(lines), signature, busy)


def _wait_report(first: _TreeState | None, last: _TreeState | None, changed: bool) -> dict[str, Any]:
    """Les quatre comptes de `server.wait`, nuls quand aucune relecture n'a abouti (la page n'a cessé de changer d'adresse)."""
    if first is None or last is None:
        return {"tree_lines_start": None, "tree_lines_end": None, "changed": None, "busy": None}
    return {"tree_lines_start": first.lines, "tree_lines_end": last.lines, "changed": changed, "busy": last.busy}


def _wait_timeout(timeout_s: object) -> float:
    if isinstance(timeout_s, bool) or not isinstance(timeout_s, (int, float)) or not timeout_s >= 0:
        raise ValueError("timeout_s is a non-negative number of seconds")
    return min(float(timeout_s), bounds.of("max_wait_s", int(MAX_WAIT_S)) or float("inf"))
