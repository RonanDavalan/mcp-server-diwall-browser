"""Se glisser autour de chaque appel que le serveur envoie au navigateur : un essai place un évènement de la page à un instant choisi.

Un évènement posé par une minuterie de la page court contre la machine ; posé entre deux appels du serveur, il tombe au même
instant du geste sur toute machine.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

import pytest

Hook = Callable[[str, "str | None"], Awaitable[None]]


def around_every_call(rig: Any, monkeypatch: pytest.MonkeyPatch, *, before: Hook | None = None, after: Hook | None = None) -> None:
    """``before`` et ``after`` reçoivent la méthode et, pour un script constant, son nom dans la table."""
    connection = rig.attachment.connection
    send = connection.send

    async def traced(method: str, params: Any = None, **options: Any) -> Any:
        script = options.get("_script")
        name = next((key for key, known in connection._scripts.items() if known is script), None) if script is not None else None
        if before is not None:
            await before(method, name)
        result = await send(method, params, **options)
        if after is not None:
            await after(method, name)
        return result

    monkeypatch.setattr(connection, "send", traced)
