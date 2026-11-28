"""La famille que le profil déclare, le produit que le serveur trouve et la marque que porte un dossier de profil.

Pourquoi ce module existe :
    Opera, Brave, Chrome et Chromium parlent le même protocole : seul le jeton ``OPR/`` de l'agent utilisateur nomme
    Opera, et seul ``Local State`` du dossier de profil garde la marque du produit qui l'a écrit (Chrome et Chromium
    n'en ont aucune). Un navigateur lancé sur le dossier d'un autre produit le lit et peut le migrer, avec des cookies
    chiffrés par un autre trousseau : ce contrôle se tient à un seul endroit, pour ``setup browser``, ``setup check``
    et ``status``.
"""

from __future__ import annotations

import json
import os
import re

from . import i18n

LOCAL_STATE = "Local State"
MAX_LOCAL_STATE_BYTES = 8 * 1024 * 1024
OPERA = "opera"
BRAVE = "brave"
DISPLAY_NAMES = {OPERA: "Opera", BRAVE: "Brave"}
# Les clés de premier niveau que ``Local State`` n'a que sous Opera, et que sous Brave ; Chrome et Chromium n'écrivent aucune des deux.
_MARKS = ((OPERA, frozenset({"browserjs", "earlybird", "partner_content", "clipboard_injection_guard"})), (BRAVE, frozenset({"brave"})))
# Les fichiers de la racine qu'Opera écrit au démarrage (mesuré sur Opera 140) et que Chrome, Chromium et Brave n'écrivent pas.
_FILE_MARKS = ((OPERA, ("browser.js", "partner_speeddials.json", "default_partner_content.json")),)
_OPERA_TOKEN = re.compile(r"(?:^|\s)OPR/\d")


def brand_of_user_agent(user_agent: object) -> str | None:
    """``opera`` quand l'agent utilisateur porte le jeton d'Opera ; ``None`` pour tout autre, qu'il soit Chrome, Chromium ou Brave."""
    if isinstance(user_agent, str) and _OPERA_TOKEN.search(user_agent):
        return OPERA
    return None


def brand_of_profile_dir(profile_dir: str) -> str | None:
    """La marque du produit qui a écrit ce dossier de profil, ou ``None`` : dossier neuf, Chrome, Chromium, ou fichier illisible.

    Ne lit que les noms des clés de premier niveau de ``Local State``, jamais une valeur, puis les noms des fichiers de la racine :
    Opera écrit les siens dès le démarrage et ``Local State`` plus tard.
    """
    return _brand_of_local_state(profile_dir) or _brand_of_root_files(profile_dir)


def _brand_of_local_state(profile_dir: str) -> str | None:
    path = os.path.join(profile_dir, LOCAL_STATE)
    try:
        with open(path, "rb") as handle:
            raw = handle.read(MAX_LOCAL_STATE_BYTES + 1)
    except OSError:
        return None
    if len(raw) > MAX_LOCAL_STATE_BYTES:
        return None
    try:
        document = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(document, dict):
        return None
    for brand, keys in _MARKS:
        if keys & document.keys():
            return brand
    return None


def _brand_of_root_files(profile_dir: str) -> str | None:
    for brand, names in _FILE_MARKS:
        if any(os.path.lexists(os.path.join(profile_dir, name)) for name in names):
            return brand
    return None


def display_name(brand: str) -> str:
    return DISPLAY_NAMES.get(brand, brand)


def family_gap(declared: str, user_agent: object) -> str | None:
    """Une phrase quand le produit rattaché n'est pas celui de la famille déclarée, ``None`` sinon ou quand l'agent ne dit rien."""
    if not isinstance(user_agent, str) or not user_agent:
        return None
    seen = brand_of_user_agent(user_agent)
    if seen == OPERA and declared != OPERA:
        return (
            i18n.say("notice_family_not_opera", declared=declared)
        )
    if seen != OPERA and declared == OPERA:
        return (
            i18n.say("notice_family_opera_wrong")
        )
    return None


def other_product_message(profile_dir: str, declared: str, found: str) -> str:
    """Le refus de lancer le navigateur déclaré sur le dossier d'un autre produit, avec la voie de sortie."""
    shown = display_name(found)
    return (
        i18n.say("err_other_product", profile_dir=profile_dir, declared=declared, found=found, shown=shown)
    )
