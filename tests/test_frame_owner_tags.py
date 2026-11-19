"""A single definition of the elements that carry another site's document, read by the mask, the focus and the gestures."""

from __future__ import annotations

import ast
from pathlib import Path

from mcp_server_diwall_browser import actions, focus, perception

PACKAGE = Path(perception.__file__).parent


def test_the_owners_of_another_document_are_six_and_named_once() -> None:
    assert perception.FRAME_TAGS == frozenset({"iframe", "frame", "object", "embed", "fencedframe", "portal"})
    assert actions.FRAME_TAGS is perception.FRAME_TAGS
    assert focus.FRAME_TAGS is perception.FRAME_TAGS


def test_no_other_module_defines_its_own_list_of_frame_owners() -> None:
    for path in PACKAGE.glob("*.py"):
        if path.name == "perception.py":
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "FRAME_TAGS" for t in node.targets):
                raise AssertionError(f"{path.name} defines FRAME_TAGS")


def test_the_script_that_hides_the_frame_owners_names_the_same_six_tags() -> None:
    import re

    from mcp_server_diwall_browser.cdp import INTERNAL_SCRIPTS

    named = re.search(r"const selector = '([^']+)'", INTERNAL_SCRIPTS["hide_frames"].text)
    assert named is not None
    assert set(named.group(1).split(",")) == set(perception.FRAME_TAGS)
