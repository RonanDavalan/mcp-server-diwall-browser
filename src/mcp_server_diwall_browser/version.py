"""La version du serveur, lue dans les métadonnées du paquet installé.

Pourquoi ce module existe :
    ``status`` et le message d'un profil refusé disent tous deux la version du serveur : celle d'un profil écrit par un serveur plus
    récent se compare à elle. Elle se lit à un seul endroit, sans que le module du profil dépende du module du serveur.
"""

from __future__ import annotations

from importlib import metadata

PACKAGE_NAME = "mcp-server-diwall-browser"


def server_version() -> str:
    try:
        return metadata.version(PACKAGE_NAME)
    except metadata.PackageNotFoundError:
        return "unknown"
