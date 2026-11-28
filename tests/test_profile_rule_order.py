"""L'avis d'un changement des permissions nomme la règle qui bouge, pas toutes celles qu'elle décale."""

from __future__ import annotations

from typing import Any

from mcp_server_diwall_browser.operator_profile import Permissions
from mcp_server_diwall_browser.profile_watch import OriginLists, compare, notice_text


def rule(name: str, **more: Any) -> dict[str, Any]:
    return {"origins": [f"https://{name}.example.invalid"], **(more or {"mode": "manual"})}


def lists(*rules: dict[str, Any]) -> OriginLists:
    setting = Permissions.model_validate({"mode": "manual", "rules": list(rules)})
    from mcp_server_diwall_browser import profile_watch

    return OriginLists(permissions=profile_watch._permission_lines(setting))


def moved(before: OriginLists, after: OriginLists) -> tuple[list[str], list[str]]:
    change = compare(before, after).get("permissions", {"added": [], "removed": []})
    return change["added"], change["removed"]


NAMES = [f"site{index:02d}" for index in range(12)]


def test_a_rule_added_at_the_head_is_the_only_one_announced() -> None:
    old = [rule(name) for name in NAMES]
    added, removed = moved(lists(*old), lists(rule("neuf", mode="dont_ask"), *old))
    assert removed == [] and len(added) == 1 and added[0].startswith("rules[0]=") and "neuf" in added[0]
    assert "…" not in notice_text(compare(lists(*old), lists(rule("neuf"), *old)))


def test_a_rule_removed_from_the_middle_is_the_only_one_announced() -> None:
    old = [rule(name) for name in NAMES]
    added, removed = moved(lists(*old), lists(*old[:4], *old[5:]))
    assert added == [] and len(removed) == 1 and removed[0].startswith("rules[4]=")


def test_a_rule_changed_in_place_leaves_the_others_unsaid() -> None:
    old = [rule(name) for name in NAMES]
    added, removed = moved(lists(*old), lists(*old[:2], rule("site02", mode="dont_ask"), *old[3:]))
    assert len(added) == 1 and len(removed) == 1 and added[0].startswith("rules[2]=") and removed[0].startswith("rules[2]=")


def test_a_change_of_order_stays_announced() -> None:
    first, second = rule("un", mode="bypass"), rule("deux", mode="dont_ask")
    added, removed = moved(lists(first, second), lists(second, first))
    assert len(added) == 1 and len(removed) == 1


def test_the_same_rules_give_no_change() -> None:
    old = [rule(name) for name in NAMES]
    assert compare(lists(*old), lists(*old)) == {}


def test_a_fingerprint_read_from_disk_orders_the_rules_by_their_place_not_by_their_text() -> None:
    old = [rule(name) for name in NAMES]
    stored = OriginLists.of_document(lists(*old).as_document())
    assert stored is not None
    added, removed = moved(stored, lists(rule("neuf"), *old))
    assert removed == [] and len(added) == 1
