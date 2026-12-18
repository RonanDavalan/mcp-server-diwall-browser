"""Les bornes que l'opérateur peut poser (``limits`` du profil), lues là où elles s'appliquent.

Pourquoi ce module existe :
    Aucune borne n'est écrite en dur : chaque point d'usage nomme sa clé et la valeur qui vaut quand le profil ne la dit
    pas. ``0`` dans le profil retire la borne. Ce module n'importe rien du paquet, pour que tout module puisse le lire.
"""

from __future__ import annotations

from typing import Any

_limits: Any = None


def use(limits: Any) -> None:
    """Les limites de l'appel qui commence ; ``None`` rend les valeurs des points d'usage."""
    global _limits
    _limits = limits


def of(key: str, default: int) -> int | None:
    """La borne à appliquer, ou ``None`` quand l'opérateur l'a retirée."""
    value = default if _limits is None else getattr(_limits, key)
    return value or None
