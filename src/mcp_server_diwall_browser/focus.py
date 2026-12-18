"""Où est le focus : ce que ``observe`` en dit pour que le modèle sache où le clavier l'a mené sans compter sur l'image seule.

Pourquoi ce module existe :
    Un élément visible qui n'a pas de repère (la barre haute d'un site dessinée hors de l'arbre) s'atteint par ``Tab`` puis
    ``Enter`` avec ``at_focus``. Le modèle doit savoir sur quoi le focus est tombé : le rôle, la présence d'un repère et le nom que
    le navigateur lit (nom d'accessibilité, description liée par ``aria-describedby``, ``aria-label``, ``title``). Le nom est écrit
    par la page : l'appelant le range sous ``page_content``, jamais sous ``server``. Un cadre ou un objet intégré porte un autre
    document dont rien n'est lu : seul le mot « frame » le dit.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from . import bounds
from .output import bounded_text
from .perception import FRAME_TAGS, NAME_LIMIT, Snapshot

if TYPE_CHECKING:
    from .browser import Tab, TabRegistry

# Ce qui n'est pas un élément qui a le focus : le document lui-même.
NO_FOCUS_TAGS = frozenset({"body", "html", "#document"})
FRAME_ROLE = "frame"
UNKNOWN_ROLE = "unknown"
# Les attributs lus dans l'ordre quand le navigateur ne donne ni nom ni description.
NAME_ATTRIBUTES = ("aria-label", "title")


@dataclass(frozen=True)
class Focus:
    """L'élément qui a le focus : son rôle, s'il a un repère, et son nom (vide quand aucun n'est lu)."""

    role: str
    marked: bool
    name: str

    @property
    def named(self) -> bool:
        return bool(self.name)


async def read_focus(registry: TabRegistry, tab: Tab, snapshot: Snapshot) -> Focus | None:
    """Le focus du document principal ; ``None`` quand aucun élément ne l'a. Les erreurs du protocole sont celles de l'appelant."""
    active = await registry.run_script(tab, "active_element")
    object_id = (active.get("result") or {}).get("objectId")
    if not isinstance(object_id, str):
        return None
    node = (await registry.read(tab, "DOM.describeNode", {"objectId": object_id})).get("node") or {}
    tag = str(node.get("nodeName", "")).lower()
    if not tag or tag in NO_FOCUS_TAGS:
        return None
    if tag in FRAME_TAGS:
        return Focus(FRAME_ROLE, False, "")
    backend = node.get("backendNodeId")
    flat = node.get("attributes") or []
    attributes = {str(flat[i]): str(flat[i + 1]) for i in range(0, len(flat) - 1, 2)}
    marked = next((element for element in snapshot.elements if element.backend_node_id == backend), None)
    if marked is not None:
        return Focus(marked.role or UNKNOWN_ROLE, True, marked.name or _from_attributes(attributes))
    role = name = description = ""
    if isinstance(backend, int) and not isinstance(backend, bool):
        tree: dict[str, Any] = await registry.read(
            tab, "Accessibility.getPartialAXTree", {"backendNodeId": backend, "fetchRelatives": False}
        )
        found = next((item for item in tree.get("nodes", ()) if item.get("backendDOMNodeId") == backend and not item.get("ignored")), None)
        if found is not None:
            role = str((found.get("role") or {}).get("value") or "")
            name = str((found.get("name") or {}).get("value") or "")
            description = str((found.get("description") or {}).get("value") or "")
    return Focus(role or UNKNOWN_ROLE, False, bounded_text(name or description or _from_attributes(attributes), bounds.of("max_name_chars", NAME_LIMIT)))


def _from_attributes(attributes: dict[str, str]) -> str:
    for attribute in NAME_ATTRIBUTES:
        value = attributes.get(attribute, "").strip()
        if value:
            return bounded_text(value, bounds.of("max_name_chars", NAME_LIMIT))
    return ""
