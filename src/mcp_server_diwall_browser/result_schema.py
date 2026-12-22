"""Le schéma de sortie de chaque outil : les clés qu'un résultat peut porter et leur type.

Pourquoi ce module existe :
    Un code qui enchaîne les appels lit les résultats sans les avoir vus : il lui faut savoir où se trouve chaque valeur, sans la
    deviner. Chaque outil publie son schéma ; il reste ouvert (une clé nouvelle ne casse aucun client qui le contrôle) et ne rend
    obligatoire que ce que tout résultat porte, refus compris, parce qu'un refus répond au même schéma qu'un succès. Il reste
    court, parce que des clients le montrent au modèle : les clés qu'un code parcourt sont décrites, les blocs qu'il ne fait que
    transmettre ou lire à la demande sont des objets libres, et le guide du modèle dit leur contenu.
"""

from __future__ import annotations

from typing import Any

from .gate import GESTURE_TOOLS

Schema = dict[str, Any]

STR: Schema = {"type": "string"}
INT: Schema = {"type": "integer"}
BOOL: Schema = {"type": "boolean"}
NULLABLE_STR: Schema = {"type": ["string", "null"]}
# Un objet dont les clés ne sont pas déclarées.
MAP: Schema = {"type": "object"}
NULLABLE_MAP: Schema = {"type": ["object", "null"]}
MAPS: Schema = {"type": "array", "items": MAP}


def array(items: Schema) -> Schema:
    return {"type": "array", "items": items}


def obj(**properties: Schema) -> Schema:
    return {"type": "object", "properties": properties}


STRINGS = array(STR)
ERROR = obj(code=STR, message=STR, action_expected=STR, rule=STR, reason=STR, limit_key=STR)

# Ce que tout résultat porte.
COMMON: dict[str, Schema] = {"operation_id": STR, "tool": STR, "notices": STRINGS, "error": ERROR}

# Ce qu'un refus peut ajouter à côté de l'erreur, chaque outil les siens : un outil qui lit un onglet, un geste.
REFUSAL: dict[str, Schema] = {
    "tab_id": STR,
    "origin": NULLABLE_STR,
    "reason": STR,
    "browser_state": STR,
    "tabs_lost": INT,
    "mount_reason": STR,
    "counters": MAP,
    # Profil absent (une chaîne) ou incomplet (les clés qui manquent), journal qui ne s'écrit pas.
    "missing": {"type": ["string", "array"]},
    "next_command": STR,
}

GESTURE: dict[str, Schema] = {
    "executed": BOOL,
    "effect": STR,
    "answer": STR,
    "action": STR,
    "mark": INT,
    "dialog_open": BOOL,
    "focused": NULLABLE_MAP,
    "downloads": MAPS,
    "origin_before": STR,
    "origin_after": STR,
    "gate": MAP,
    "cause": STR,
    "touched": MAP,
    "destination": STR,
    "previous_operation_id": STR,
    "typed": STR,
    "file_name": STR,
    "file_size": INT,
    "file_digest": STR,
    "target_origin": STR,
}

NAVIGATION: dict[str, Schema] = {"loaded": BOOL, "downloads": MAPS, "dialog_open": BOOL}

STATUS: dict[str, Schema] = {
    "server_version": STR,
    "configured": BOOL,
    "profile_error": MAP,
    "missing": STR,
    "how_to_provide": MAP,
    "next_command": STR,
    "operations_not_journaled": INT,
    "encrypted_directory": MAP,
    "journal": MAP,
    "browser": MAP,
    "downloads": MAPS,
    "upload": MAP,
    "profile_encrypted": BOOL,
    "profile_encrypted_note": STR,
    "allowed_origins": MAPS,
    "allowed_origins_count": INT,
    "allowed_origins_note": STR,
    "origin_policy": STR,
    "origin_policy_note": STR,
    "open_local": BOOL,
    "check_destinations": BOOL,
    "session_origins": STRINGS,
    "declarations": MAP,
    "confirmation_channel": STR,
    "language": MAP,
    "label": NULLABLE_STR,
    "permissions": MAP,
    "counters": MAP,
}

SAVED_PAGE: dict[str, Schema] = {
    "bytes": INT,
    "blocks": INT,
    "turns": {"type": ["integer", "null"]},
    "extractor": NULLABLE_STR,
    "steps": INT,
    "complete": BOOL,
    "incomplete_reason": NULLABLE_STR,
    "last_turn": {"type": ["integer", "null"]},
    "not_saved": MAP,
    "missing_chars": INT,
    "tab_state": STR,
    "page_file": STR,
    "page_path": STR,
}

OBSERVATION: dict[str, Schema] = {
    "snapshot_id": STR,
    "loader_id": STR,
    "viewport": MAP,
    "capture": STR,
    "dialog_open": BOOL,
    "image": MAP,
    "focused": NULLABLE_MAP,
}

ELEMENT = obj(
    mark=INT,
    role=STR,
    name=STR,
    value=STR,
    value_length=INT,
    masked=BOOL,
    state=STRINGS,
    in_viewport=BOOL,
    clickable_generic=BOOL,
    covered=BOOL,
)

OBSERVED_PAGE = obj(
    url=STR,
    title=STR,
    tree=STRINGS,
    elements=array(ELEMENT),
    text=STRINGS,
    frames=MAPS,
    focused=MAP,
    dialog=MAP,
)

DOWNLOAD_PAGE = obj(downloads=MAPS)

# Par outil : les clés propres de ``server``, et ce que ``page_content`` peut être.
_SERVER: dict[str, dict[str, Schema]] = {
    "status": STATUS,
    "list_tabs": {"tabs": array(obj(tab_id=STR, origin=NULLABLE_STR, adopted=BOOL, previous_session=BOOL))},
    "open_tab": NAVIGATION,
    "navigate": {**NAVIGATION, "origin_before": STR, "origin_after": STR, "cause": STR},
    "close_tab": {"closed": BOOL},
    "observe": OBSERVATION,
    "scroll": GESTURE,
    "wait": {"met": BOOL, "dialog_open": BOOL, "wait": MAP},
    "click": GESTURE,
    "fill": GESTURE,
    "select_option": GESTURE,
    "press_key": GESTURE,
    "handle_dialog": GESTURE,
    "save_evidence": {**GESTURE, "evidence_file": STR, "evidence_path": STR},
    "save_page": {**GESTURE, **SAVED_PAGE},
    "upload_file": GESTURE,
    "hand_over": {"tab_id": STR, "handover": STR, "shown": BOOL, "origin": NULLABLE_STR, "origin_before": STR, "origin_after": STR, "dialog_open": BOOL},
}

_PAGE: dict[str, Schema] = {
    "observe": OBSERVED_PAGE,
    "select_option": obj(downloads=MAPS, options=STRINGS),
    **{name: DOWNLOAD_PAGE for name in ("open_tab", "navigate", "scroll", "click", "fill", "press_key", "handle_dialog", "save_evidence", "save_page", "upload_file")},
}


def of_tool(name: str) -> Schema:
    """Le schéma de sortie d'un outil. ``executed`` est obligatoire pour un geste : un code le lit avant le geste suivant."""
    required = ["operation_id", "tool", "notices", *(["executed"] if name in GESTURE_TOOLS else [])]
    refusal = {} if name == "status" else REFUSAL
    server: Schema = {"type": "object", "properties": {**COMMON, **refusal, **_SERVER[name]}, "required": required}
    page: Schema = {"type": "null"}
    if name in _PAGE:
        page = {**_PAGE[name], "type": ["object", "null"]}
    return {
        "type": "object",
        "properties": {"ok": BOOL, "server": server, "page_content": page},
        "required": ["ok", "server", "page_content"],
    }
