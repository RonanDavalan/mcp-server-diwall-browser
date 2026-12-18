"""Les bornes que l'opérateur peut poser (``limits`` du profil), lues là où elles s'appliquent.

Pourquoi ce module existe :
    Aucune borne n'est écrite en dur : chaque point d'usage nomme sa clé et la valeur qui vaut quand le profil ne la dit
    pas. ``0`` dans le profil retire la borne. Ce module n'importe rien du paquet, pour que tout module puisse le lire.
"""

from __future__ import annotations

import sys
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, TypeVar

_limits: Any = None


def use(limits: Any) -> None:
    """Les limites de l'appel qui commence ; ``None`` rend les valeurs des points d'usage."""
    global _limits
    _limits = limits


def of(key: str, default: int) -> int | None:
    """La borne à appliquer, ou ``None`` quand l'opérateur l'a retirée."""
    value = default if _limits is None else getattr(_limits, key)
    return value or None


Value = TypeVar("Value", int, float)


def unless_open(key: str, fixed: Value) -> Value | None:
    """La valeur ``fixed`` d'un point d'usage, ou ``None`` quand l'opérateur a retiré la borne que dit ``key``."""
    return None if _limits is not None and not getattr(_limits, key) else fixed


@contextmanager
def deep_recursion(nodes: int) -> Iterator[None]:
    """Parcourir par récursion un document de ``nodes`` nœuds sans que l'interpréteur en borne la profondeur."""
    former = sys.getrecursionlimit()
    sys.setrecursionlimit(max(former, 8 * nodes + 1000))
    try:
        yield
    finally:
        sys.setrecursionlimit(former)
