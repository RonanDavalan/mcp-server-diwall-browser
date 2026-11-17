"""Les sites dont `save_page` sait lire les tours d'une conversation, et les repères de chacun.

Pourquoi ce module existe :
    Le tour d'une conversation n'est pas un nœud que le navigateur désigne : chaque site l'écrit à sa façon.
    Les repères de chaque site (balise ou classe d'un tour, attribut qui dit le rôle, attribut d'identifiant
    stable, sous-arbres qui ne sont pas la conversation) sont des constantes de ce module, mesurées sur la
    page réelle. Un modèle ne fournit jamais un sélecteur ni un script : l'extracteur est celui du serveur
    ou il n'y en a pas, et la page s'enregistre alors entière.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .perception import Dom, DomNode


@dataclass(frozen=True)
class Marker:
    """Un nœud désigné par sa balise, par une classe, ou par les deux (les deux doivent s'accorder)."""

    tag: str | None = None
    css_class: str | None = None

    def matches(self, node: DomNode) -> bool:
        if node.node_type != 1:
            return False
        if self.tag is not None and node.tag != self.tag:
            return False
        return self.css_class is None or self.css_class in node.attributes.get("class", "").split()


@dataclass(frozen=True)
class SiteExtractor:
    name: str
    origin: str
    turn: Marker
    # Où le site écrit le rôle : un attribut du tour ou de l'un de ses descendants, sinon une classe du tour.
    role_attribute: str | None = None
    role_classes: tuple[tuple[str, str], ...] = ()
    # Où le site écrit un identifiant stable : (nœud désigné, attribut) ; ``None`` pour le tour lui-même.
    id_sources: tuple[tuple[Marker | None, str], ...] = ()
    # Une classe du tour qui en fait un tour d'une autre sorte que ce que son rôle dit, avec son étiquette.
    variant_classes: tuple[tuple[str, str], ...] = ()
    # Ce qui, dans un tour, n'est pas la conversation : boutons, icônes, pieds, en-têtes de bloc de code.
    skipped: tuple[Marker, ...] = ()
    # Les classes dont le mot suivant, dans l'attribut `class` d'un élément d'un bloc de code, est la langue du code.
    language_after: tuple[str, ...] = ()

    def turns(self, dom: Dom) -> list[DomNode]:
        return [node for node in dom.nodes if self.turn.matches(node)]


AI_STUDIO = SiteExtractor(
    name="aistudio",
    origin="https://aistudio.google.com",
    turn=Marker(tag="ms-chat-turn"),
    role_attribute="data-turn-role",
    id_sources=((None, "id"),),
    variant_classes=(("thought-activity-host", "thoughts"),),
    skipped=(
        Marker(tag="button"),
        Marker(tag="mat-menu"),
        Marker(tag="ms-chat-turn-options"),
        Marker(css_class="actions-container"),
        Marker(css_class="turn-footer"),
        Marker(css_class="turn-information"),
        Marker(css_class="author-label"),
        Marker(css_class="material-symbols-outlined"),
    ),
)

QWEN = SiteExtractor(
    name="qwen",
    origin="https://chat.qwen.ai",
    turn=Marker(tag="div", css_class="qwen-chat-message"),
    role_classes=(("qwen-chat-message-user", "user"), ("qwen-chat-message-assistant", "assistant")),
    id_sources=(
        (Marker(css_class="chat-user-message-container"), "data-msg-id"),
        (Marker(css_class="chat-response-message"), "id"),
    ),
    skipped=(
        Marker(tag="button"),
        Marker(css_class="user-message-footer"),
        Marker(css_class="response-message-footer"),
        Marker(css_class="message-hoc-container"),
        Marker(css_class="qwen-markdown-code-header"),
    ),
    language_after=("qwen-markdown-code-body", "qwen-markdown-code-body-streaming"),
)

EXTRACTORS: tuple[SiteExtractor, ...] = (AI_STUDIO, QWEN)


def extractor_for(origin: str) -> SiteExtractor | None:
    """L'extracteur du site de cette origine canonique, s'il y en a un."""
    return next((extractor for extractor in EXTRACTORS if extractor.origin == origin), None)
