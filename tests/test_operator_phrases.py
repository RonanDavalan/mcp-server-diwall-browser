"""Aucune phrase destinée à l'opérateur ne s'écrit hors du catalogue ``i18n/`` (PRM-54)."""

from __future__ import annotations

import ast
import re
from pathlib import Path

from mcp_server_diwall_browser import i18n

SOURCE = Path(i18n.__file__).resolve().parent.parent

# Une phrase française : six caractères au moins, une espace, une marque de français (une lettre accentuée ou un mot courant).
FRENCH_MARK = re.compile(
    r"[àâçéèêëîïôûùüœ]|\b(vous|votre|le|la|les|sans|pour|dans|aucune?|du|des|une|est|sont|avec|erreur|interne|rien|puis|ou|et|ni|sur|par|que|qui|pas|ce|cette)\b",
    re.I,
)

# Ce qui ressemble à du français sans être une phrase lue par l'opérateur : chaque ligne dit pourquoi.
NOT_A_SENTENCE: dict[str, tuple[str, ...]] = {
    # Les mots que la détection cherche dans le texte d'une page : du vocabulaire de recherche, jamais affiché.
    "gate.py": (
        "valider le virement",
        "confirmer le virement",
        "valider la commande",
        "confirmer la commande",
        "confirmer le paiement",
        "passer la commande",
        "finaliser la commande",
        "finalizar la compra",
        "supprimer le compte",
        "vider la corbeille",
        "fermer le compte",
        "desactiver le compte",
        "cerrar la cuenta",
        "cancelar la suscripcion",
        "changer le mot de passe",
        "modifier le mot de passe",
        "mettre a jour le mot de passe",
        "reinitialiser le mot de passe",
        "regenerer la cle",
        "regenerer le jeton",
        "cambiar la contrasena",
        "restablecer la contrasena",
        "basculer sur",
    ),
}
# Du texte qui reste hors du catalogue parce que ce n'est pas du français : le guide du modèle est en anglais, la feuille de style est du CSS.
NOT_FRENCH_PREFIXES: dict[str, tuple[str, ...]] = {
    "guide.py": ("mcp-server-diwall-browser gives you", "Tools:"),
    "page_markup.py": ("body{font:",),
}


def docstring_ids(tree: ast.AST) -> set[int]:
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                found.add(id(first.value))
    return found


def french_phrases(path: Path, relative: str) -> list[tuple[int, str]]:
    tree = ast.parse(path.read_text())
    skipped = docstring_ids(tree)
    allowed = set(NOT_A_SENTENCE.get(relative, ()))
    prefixes = NOT_FRENCH_PREFIXES.get(relative, ())
    found = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in skipped):
            continue
        value = node.value
        if len(value) < 6 or " " not in value or not FRENCH_MARK.search(value):
            continue
        if value in allowed or value.startswith(prefixes):
            continue
        found.append((node.lineno, value))
    return sorted(found)


def test_no_sentence_for_the_operator_is_written_outside_the_catalogue() -> None:
    leaks = {}
    for path in sorted(SOURCE.rglob("*.py")):
        if "i18n" in path.relative_to(SOURCE).parts:
            continue
        relative = path.relative_to(SOURCE).as_posix()
        found = french_phrases(path, relative)
        if found:
            leaks[relative] = [f"{line}: {value[:70]!r}" for line, value in found[:3]] + [f"({len(found)} au total)"]
    assert leaks == {}, leaks


def test_the_control_sees_a_sentence_planted_in_a_module(tmp_path: Path) -> None:
    module = tmp_path / "planted.py"
    module.write_text(
        '"""Un docstring en français n\'est pas une phrase de l\'opérateur."""\n'
        "def refuse():\n"
        '    raise ValueError("le serveur refuse ce geste : rien n\'a été fait")\n'
    )
    assert french_phrases(module, "planted.py") == [(3, "le serveur refuse ce geste : rien n'a été fait")]


# Les classes dont le deuxième argument est la phrase que l'opérateur lit : le refus d'un outil et celui de l'assistant.
REFUSAL_CLASSES = ("ToolError", "Refused")


def literal_messages(path: Path) -> list[tuple[int, str]]:
    """Les refus (``ToolError``, ``Refused``) dont le message est écrit en toutes lettres, dans n'importe quelle langue."""
    found = []
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") in REFUSAL_CLASSES and len(node.args) >= 2:
            message = node.args[1]
            if isinstance(message, (ast.Constant, ast.JoinedStr)) and not (isinstance(message, ast.Constant) and message.value == ""):
                found.append((node.lineno, ast.unparse(message)[:70]))
    return sorted(found)


def test_no_refusal_carries_its_message_written_in_full() -> None:
    """Un refus passe son message par le catalogue : un ``ToolError`` dont le deuxième argument est un texte écrit là est une phrase hors catalogue."""
    leaks = {}
    for path in sorted(SOURCE.rglob("*.py")):
        relative = path.relative_to(SOURCE).as_posix()
        if relative.startswith("i18n/"):
            continue
        found = literal_messages(path)
        if found:
            leaks[relative] = found
    assert leaks == {}, leaks


def test_the_refusal_control_sees_a_message_written_in_full(tmp_path: Path) -> None:
    module = tmp_path / "planted.py"
    module.write_text('def refuse():\n    raise ToolError("origin_not_allowed", "the server refuses this")\n')
    assert literal_messages(module) == [(2, "'the server refuses this'")]


def _is_say(node: ast.AST) -> bool:
    return isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ("say", "text") and getattr(node.func.value, "id", "") == "i18n"


def sentences_said_too_early(path: Path) -> list[tuple[int, str]]:
    """Les phrases dites à l'import ou dans la valeur par défaut d'un paramètre : elles se figent dans la langue de celui qui a importé."""
    found: list[tuple[int, str]] = []

    def visit(node: ast.AST, inside: bool) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for default in [*child.args.defaults, *child.args.kw_defaults, *child.decorator_list]:
                    if default is not None:
                        found.extend((n.lineno, "défaut ou décorateur") for n in ast.walk(default) if _is_say(n))
            if _is_say(child) and not inside:
                found.append((child.lineno, "import"))
            visit(child, inside or isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)))

    visit(ast.parse(path.read_text()), False)
    return sorted(found)


def test_no_sentence_is_said_when_a_module_is_imported() -> None:
    leaks = {}
    for path in sorted(SOURCE.rglob("*.py")):
        relative = path.relative_to(SOURCE).as_posix()
        if relative.startswith("i18n/"):
            continue
        found = sentences_said_too_early(path)
        if found:
            leaks[relative] = found
    assert leaks == {}, leaks


def test_the_import_control_sees_a_sentence_fixed_at_import(tmp_path: Path) -> None:
    module = tmp_path / "planted.py"
    module.write_text('from . import i18n\nNOTICE = i18n.say("x")\n\n\ndef f(why=i18n.say("y")):\n    return i18n.say("z")\n')
    assert sentences_said_too_early(module) == [(2, "import"), (5, "défaut ou décorateur")]


# De la prose anglaise que ce contrôle laisse : chaque ligne dit pourquoi.
NOT_OPERATOR_PROSE: dict[str, tuple[str, ...]] = {
    # Les avis d'``status`` sont écrits pour le modèle, qui les rapporte : le guide du modèle reste en anglais.
    "tools/status.py": ("The browser profile path", "origin_policy open:", "The list is long"),
    # Des fichiers de unité d'un gestionnaire de services : leur ligne ``Description=`` est du système, en anglais.
    "normal.py": ("[Unit]",),
    # Du JavaScript que le navigateur exécute.
    "cdp.py": ("function(", "const ", "if (!named"),
    # Le mot que l'image montre au modèle sur un cadre.
    "perception.py": ("frame not shown",),
}
ENGLISH_STOPWORDS = frozenset(
    "the a an of is are to for not no never with without from in on at by it its this that these those be been was were or and as if when then than "
    "which who whose into onto out over under only also but can cannot could would should may might will".split()
)
EXCEPTIONS_OF_THE_PROGRAM = ("ToolError", "Refused", "NormalRefused", "ImportRefused", "CreateRefused")


def english_prose(path: Path, relative: str) -> list[tuple[int, str]]:
    """Les phrases anglaises à voir de l'opérateur : hors des exceptions du programmeur, des journaux de débogage, des assertions et des descriptions de champ."""
    tree = ast.parse(path.read_text())
    skipped = docstring_ids(tree)
    for node in ast.walk(tree):
        inside_a_programmer_message = (
            (isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call) and getattr(node.exc.func, "id", getattr(node.exc.func, "attr", "")) not in EXCEPTIONS_OF_THE_PROGRAM)
            or (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and getattr(node.func.value, "id", "") in ("_log", "logging", "log"))
            or isinstance(node, ast.Assert)
            or (isinstance(node, ast.Call) and getattr(node.func, "id", getattr(node.func, "attr", "")) == "Field")
        )
        if inside_a_programmer_message:
            skipped.update(id(inner) for inner in ast.walk(node))
    prefixes = NOT_OPERATOR_PROSE.get(relative, ())
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in skipped and " " in node.value and not node.value.startswith(prefixes):
            words = re.findall(r"[a-z']+", node.value.lower())
            if len(words) >= 5 and len(set(words) & ENGLISH_STOPWORDS) >= 2:
                found.append((node.lineno, node.value))
    return sorted(found)


def test_no_english_sentence_for_the_operator_is_written_outside_the_catalogue() -> None:
    leaks = {}
    for path in sorted(SOURCE.rglob("*.py")):
        relative = path.relative_to(SOURCE).as_posix()
        if relative.startswith("i18n/") or relative == "guide.py":
            continue
        found = english_prose(path, relative)
        if found:
            leaks[relative] = [f"{line}: {value[:70]!r}" for line, value in found[:3]]
    assert leaks == {}, leaks


def test_the_english_control_sees_a_progress_message_written_in_full(tmp_path: Path) -> None:
    module = tmp_path / "planted.py"
    module.write_text('async def report(context, waited):\n    await context.report_progress(waited, None, "waiting for the operator now")\n')
    assert english_prose(module, "planted.py") == [(2, "waiting for the operator now")]
