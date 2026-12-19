# Debian 12 porte Python 3.11, le plancher de requires-python ; la suite se joue avec une version plus récente, qui
# accepte dans une f-string des écritures que 3.11 refuse au chargement du module.
import io
import subprocess
import sys
import tokenize
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def sources() -> list[Path]:
    listed = subprocess.run(["git", "ls-files", "*.py"], cwd=ROOT, capture_output=True, text=True)
    if listed.returncode:
        return sorted([*ROOT.glob("src/**/*.py"), *ROOT.glob("scripts/**/*.py"), *ROOT.glob("tests/**/*.py")])
    return [ROOT / name for name in listed.stdout.split()]


def newer_than_311(source: str) -> list[int]:
    """Les lignes où une f-string réemploie son guillemet, ou met une barre oblique inverse ou un commentaire
    dans une expression."""
    found: list[int] = []
    quotes: list[str] = []
    depth: list[int] = []
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        name = tokenize.tok_name[token.type]
        inside = bool(depth) and depth[-1] > 0
        if name in ("FSTRING_START", "STRING"):
            quote = token.string.lstrip("rRbBuUfF")
            if inside and (quote.startswith(quotes[-1]) or "\\" in token.string):
                found.append(token.start[0])
        if name == "COMMENT" and inside:
            found.append(token.start[0])
        if name == "FSTRING_START":
            quote = token.string.lstrip("rRfF")
            quotes.append(quote)
            depth.append(0)
        elif name == "FSTRING_END":
            quotes.pop()
            depth.pop()
        elif quotes and token.string == "{":
            depth[-1] += 1
        elif quotes and token.string == "}":
            depth[-1] -= 1
    return found


@pytest.mark.skipif(sys.version_info < (3, 12), reason="Python 3.11 refuse ces écritures en chargeant le module")
def test_no_source_needs_a_python_newer_than_the_floor() -> None:
    assert newer_than_311('f"{a["b"]}"') == [1]
    assert newer_than_311('f"{a[\'b\']} {{x}}"') == []
    wrong = [f"{path.relative_to(ROOT)}:{line}" for path in sources() for line in newer_than_311(path.read_text())]
    assert wrong == []
