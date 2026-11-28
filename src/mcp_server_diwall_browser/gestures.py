"""Ce que le serveur retient des gestes d'un onglet, d'un appel à l'autre : celui qui est en cours, ceux qui ont déjà eu lieu.

Pourquoi ce module existe :
    Un code qui enchaîne les appels peut en lancer deux à la fois ou rejouer le même sans avoir lu le résultat. Un second geste
    dans un onglet lèverait la retenue des requêtes dont le premier attend la décision, et un clic répété enverrait deux fois. Les
    deux refus se tiennent ici, quel que soit l'appelant.
"""

from __future__ import annotations

import contextlib
import itertools
from collections.abc import Iterator

from . import i18n
from .output import ToolError


@contextlib.contextmanager
def one_gesture(busy: set[str], tab_id: str) -> Iterator[None]:
    """Prendre l'onglet pour un geste ; un onglet déjà pris refuse sur-le-champ, sans rien exécuter."""
    if tab_id in busy:
        raise ToolError("gesture_in_progress", i18n.say("err_gesture_in_progress"))
    busy.add(tab_id)
    try:
        yield
    finally:
        busy.discard(tab_id)


class Activations:
    """Les éléments qu'un clic, Entrée ou Espace a activés avec un effet possible ailleurs (une écriture partie, un envoi, un
    paiement, une suppression, un changement de secret, un geste interrompu), depuis la dernière observation de leur onglet.

    Un tel élément ne se réactive qu'après une observation commencée une fois le geste fini : le modèle a alors pu lire ce que
    le premier geste a changé. Une observation commencée avant le geste, ou pendant qu'il court, n'en a pas vu la fin : elle ne
    le libère pas.
    """

    def __init__(self) -> None:
        self._order = itertools.count(1)
        # Par onglet, par nœud : le rang du geste et l'identifiant de l'appel qui l'a fait.
        self._done: dict[str, dict[int, tuple[int, str]]] = {}

    def refuse_replay(self, tab_id: str, node: int) -> None:
        found = self._done.get(tab_id, {}).get(node)
        if found is not None:
            raise ToolError(
                "gesture_already_executed",
                i18n.say("err_gesture_already_executed"),
                extra_server={"previous_operation_id": found[1]},
            )

    def executed(self, tab_id: str, node: int, operation_id: str) -> None:
        self._done.setdefault(tab_id, {})[node] = (next(self._order), operation_id)

    def unreached(self, tab_id: str, node: int, operation_id: str) -> None:
        """Ce geste n'a rien à retenir (annulé avant la page, ou mené au bout sans effet ailleurs) : ce qu'il avait noté s'efface."""
        found = self._done.get(tab_id, {}).get(node)
        if found is not None and found[1] == operation_id:
            del self._done[tab_id][node]

    def now(self) -> int:
        """Le rang à prendre avant une lecture de la page, pour ``observed``."""
        return next(self._order)

    def observed(self, tab_id: str, since: int) -> None:
        """Une lecture commencée au rang ``since`` a abouti : ce qui a été activé avant elle est libéré."""
        kept = {node: found for node, found in self._done.get(tab_id, {}).items() if found[0] > since}
        if kept:
            self._done[tab_id] = kept
        else:
            self._done.pop(tab_id, None)

    def forget(self, tab_id: str) -> None:
        """L'onglet a changé de page sur la demande du modèle, ou n'existe plus."""
        self._done.pop(tab_id, None)
