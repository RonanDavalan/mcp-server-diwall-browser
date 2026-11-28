"""What a result carries that its output schema does not declare.

Why this module exists:
    The published schema stays open, so that a newer key never breaks a client that checks it. The tests need the opposite: every
    key the server emits must be declared, or a program that chains calls has to guess it. This walk finds the undeclared ones.
"""

from __future__ import annotations

from typing import Any


def _branches(schema: dict[str, Any], instance: Any) -> list[dict[str, Any]]:
    if "anyOf" in schema:
        return [branch for choice in schema["anyOf"] for branch in _branches(choice, instance)]
    kinds = schema.get("type")
    kinds = [kinds] if isinstance(kinds, str) else kinds
    wanted = "object" if isinstance(instance, dict) else "array" if isinstance(instance, list) else None
    return [schema] if kinds is None or wanted is None or wanted in kinds else []


def undeclared(schema: dict[str, Any], instance: Any, path: str = "") -> list[str]:
    """The dotted paths of the keys of ``instance`` that ``schema`` declares nowhere. An object schema without ``properties``
    declares a free map: its keys are data."""
    if not isinstance(instance, (dict, list)):
        return []
    branches = _branches(schema, instance)
    if isinstance(instance, list):
        items = [branch["items"] for branch in branches if "items" in branch]
        if not items:
            return []
        return sorted({found for item in instance for found in undeclared({"anyOf": items}, item, f"{path}[]")})
    described = [branch for branch in branches if "properties" in branch]
    if not described:
        return []
    missing: list[str] = []
    for key, value in instance.items():
        name = f"{path}.{key}" if path else key
        choices = [branch["properties"][key] for branch in described if key in branch["properties"]]
        if not choices:
            missing.append(name)
        else:
            missing.extend(undeclared({"anyOf": choices}, value, name))
    return sorted(set(missing))
