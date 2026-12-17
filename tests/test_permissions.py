"""Les modes de permission : la table des décisions, les règles par site, l'accusé, le plafond, le schéma."""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from conftest import ROOT_LINE, mounted_volume, write_profile

from mcp_server_diwall_browser import permissions
from mcp_server_diwall_browser.mount import Volume
from mcp_server_diwall_browser.operator_profile import Permissions, load_profile
from mcp_server_diwall_browser.origin import parse_origin, parse_origin_pattern
from mcp_server_diwall_browser.output import ToolError
from mcp_server_diwall_browser.permissions import PermissionGuard, decide

SITE = "https://chat.example.invalid"
OTHER = "https://autre.example.invalid"
SUBDOMAIN = "https://dossier.administration.example.invalid"
APEX = "https://administration.example.invalid"
CATEGORIES = ("edit", "submit", "dialog", "upload", "payment", "deletion", "secret_change")


def config(mode: str = "manual", rules: list[dict[str, Any]] | None = None, **more: Any) -> Permissions:
    return Permissions.model_validate({"mode": mode, "rules": rules or [], **more})


def listed(*texts: str) -> tuple[Any, ...]:
    return tuple(parse_origin_pattern(text) for text in texts)


def decision_of(
    setting: Permissions,
    category: str,
    *,
    origin: str = SITE,
    confirm: tuple[str, ...] = (),
    acknowledged: bool = True,
) -> str:
    return decide(setting, listed(*confirm), parse_origin(origin), category, acknowledged=acknowledged).decision


# --- le tableau des six modes : chaque cellule --------------------------------------------------

TABLE = {
    "read_only": dict.fromkeys(CATEGORIES, "deny"),
    "manual": {"edit": "allow", "submit": "ask", "dialog": "ask", "upload": "ask", "payment": "ask", "deletion": "ask", "secret_change": "ask"},
    "accept_submits": {"edit": "allow", "submit": "allow", "dialog": "allow", "upload": "ask", "payment": "ask", "deletion": "ask", "secret_change": "ask"},
    "session": {"edit": "allow", "submit": "ask_once", "dialog": "ask_once", "upload": "ask", "payment": "ask_once", "deletion": "ask_once", "secret_change": "ask_once"},
    "dont_ask": {"edit": "allow", "submit": "deny", "dialog": "deny", "upload": "deny", "payment": "deny", "deletion": "deny", "secret_change": "deny"},
    "bypass": dict.fromkeys(CATEGORIES, "allow"),
}


@pytest.mark.parametrize("mode", sorted(TABLE))
@pytest.mark.parametrize("category", CATEGORIES)
def test_every_cell_of_the_table_of_the_six_modes(mode: str, category: str) -> None:
    assert decision_of(config(mode), category) == TABLE[mode][category]


def test_the_table_of_the_code_is_the_table_of_the_decision() -> None:
    assert {mode: dict(cells) for mode, cells in permissions.MODE_TABLE.items()} == TABLE


def test_a_profile_without_the_key_is_manual() -> None:
    assert Permissions().mode == "manual" and Permissions().rules == ()
    assert all(decision_of(Permissions(), category) == TABLE["manual"][category] for category in CATEGORIES)


# --- les règles : l'ordre, le joker, « * », la plus restrictive ---------------------------------


def test_a_rule_with_a_mode_changes_that_site_only() -> None:
    setting = config("manual", [{"origins": [SITE], "mode": "accept_submits"}])
    assert decision_of(setting, "submit") == "allow"
    assert decision_of(setting, "submit", origin=OTHER) == "ask"


def test_the_first_rule_that_carries_a_mode_and_covers_the_origin_gives_the_base() -> None:
    first = config("manual", [{"origins": [SITE], "mode": "bypass"}, {"origins": ["*"], "mode": "read_only"}])
    assert decision_of(first, "payment") == "allow"
    assert decision_of(first, "payment", origin=OTHER) == "deny"
    swapped = config("manual", [{"origins": ["*"], "mode": "read_only"}, {"origins": [SITE], "mode": "bypass"}])
    assert decision_of(swapped, "payment") == "deny"


def test_a_rule_without_a_mode_does_not_take_the_place_of_the_base_of_a_later_one() -> None:
    setting = config("manual", [{"origins": ["*"], "ask": ["edit"]}, {"origins": [SITE], "mode": "bypass"}])
    assert decision_of(setting, "payment") == "allow"
    assert decision_of(setting, "edit") == "ask"


def test_a_subdomain_wildcard_covers_the_subdomains_and_not_the_apex() -> None:
    setting = config("manual", [{"origins": ["https://*.administration.example.invalid"], "mode": "session"}])
    assert decision_of(setting, "payment", origin=SUBDOMAIN) == "ask_once"
    assert decision_of(setting, "payment", origin=APEX) == "ask"
    assert decision_of(setting, "payment", origin="http://dossier.administration.example.invalid") == "ask"


def test_the_star_covers_every_site() -> None:
    setting = config("manual", [{"origins": ["*"], "deny": ["deletion"]}])
    assert decision_of(setting, "deletion", origin=SITE) == "deny"
    assert decision_of(setting, "deletion", origin=OTHER) == "deny"
    assert decision_of(setting, "payment") == "ask"


def test_a_list_names_a_category_and_replaces_the_base() -> None:
    assert decision_of(config("manual", [{"origins": [SITE], "allow": ["submit"]}]), "submit") == "allow"
    assert decision_of(config("bypass", [{"origins": [SITE], "ask": ["payment"]}]), "payment") == "ask"
    assert decision_of(config("manual", [{"origins": [SITE], "ask_once": ["upload"]}]), "upload") == "ask_once"
    assert decision_of(config("manual", [{"origins": [SITE], "deny": ["upload"]}]), "upload") == "deny"


@pytest.mark.parametrize(
    ("lists", "expected"),
    [
        ({"allow": "x", "ask_once": "x", "ask": "x", "deny": "x"}, "deny"),
        ({"allow": "x", "ask_once": "x", "ask": "x"}, "ask"),
        ({"allow": "x", "ask_once": "x"}, "ask_once"),
        ({"allow": "x"}, "allow"),
        ({"allow": "x", "deny": "x"}, "deny"),
        ({"ask": "x", "ask_once": "x"}, "ask"),
    ],
)
def test_the_most_restrictive_listing_wins_whatever_the_order_of_the_rules(lists: dict[str, str], expected: str) -> None:
    rules = [{"origins": [SITE], name: ["submit"]} for name in lists]
    assert decision_of(config("manual", rules), "submit") == expected
    assert decision_of(config("manual", list(reversed(rules))), "submit") == expected


def test_a_rule_that_does_not_cover_the_origin_changes_nothing() -> None:
    setting = config("manual", [{"origins": [OTHER], "deny": ["submit"]}])
    assert decision_of(setting, "submit") == "ask"


def test_the_listing_of_a_wildcard_and_of_the_exact_origin_both_count() -> None:
    setting = config(
        "bypass",
        [{"origins": ["https://*.example.invalid"], "ask": ["deletion"]}, {"origins": [SITE], "deny": ["deletion"]}],
    )
    assert decision_of(setting, "deletion") == "deny"
    assert decision_of(setting, "deletion", origin=OTHER) == "ask"


# --- confirm_each_change garde au moins ask -----------------------------------------------------


@pytest.mark.parametrize("mode", ["manual", "accept_submits", "session", "bypass"])
@pytest.mark.parametrize("category", ["edit", "submit", "dialog"])
def test_the_operators_list_keeps_at_least_ask_for_edit_submit_and_dialog(mode: str, category: str) -> None:
    assert decision_of(config(mode), category, confirm=(SITE,)) == "ask"
    assert decision_of(config(mode), category, origin=OTHER, confirm=(SITE,)) == TABLE[mode][category]


def test_the_operators_list_never_opens_what_a_mode_closes() -> None:
    assert decision_of(config("read_only"), "edit", confirm=(SITE,)) == "deny"
    assert decision_of(config("dont_ask"), "submit", confirm=(SITE,)) == "deny"


def test_the_operators_list_leaves_the_red_list_to_the_mode() -> None:
    assert decision_of(config("bypass"), "payment", confirm=(SITE,)) == "allow"


def test_a_wildcard_of_the_operators_list_asks_on_a_subdomain() -> None:
    assert decision_of(config("bypass"), "edit", origin=SUBDOMAIN, confirm=("https://*.administration.example.invalid",)) == "ask"


def test_the_origin_and_the_rule_that_gave_the_decision_are_named() -> None:
    plain = decide(config("manual"), (), parse_origin(SITE), "submit")
    assert (plain.decision, plain.mode, plain.rule) == ("ask", "manual", "mode")
    by_rule = decide(config("manual", [{"origins": [SITE], "mode": "accept_submits"}]), (), parse_origin(SITE), "submit")
    assert (by_rule.decision, by_rule.mode, by_rule.rule) == ("allow", "accept_submits", "rules[0]")
    listed_rule = decide(config("bypass", [{"origins": ["*"], "deny": ["deletion"]}]), (), parse_origin(SITE), "deletion")
    assert (listed_rule.decision, listed_rule.mode, listed_rule.rule) == ("deny", "bypass", "rules[0]")
    floor = decide(config("bypass"), listed(SITE), parse_origin(SITE), "edit")
    assert (floor.decision, floor.rule) == ("ask", "confirm_each_change")


# --- l'accusé -----------------------------------------------------------------------------------


@pytest.mark.parametrize("mode", ["accept_submits", "session", "bypass"])
def test_an_opening_mode_needs_the_acknowledgement(mode: str) -> None:
    assert permissions.opens_up(config(mode), ()) is True


@pytest.mark.parametrize("mode", ["read_only", "manual", "dont_ask"])
def test_a_mode_that_does_not_open_does_not(mode: str) -> None:
    assert permissions.opens_up(config(mode), ()) is False


def test_the_rules_that_open_and_the_rules_that_close() -> None:
    assert permissions.opens_up(config("manual", [{"origins": [SITE], "mode": "accept_submits"}]), ()) is True
    assert permissions.opens_up(config("manual", [{"origins": [SITE], "allow": ["submit"]}]), ()) is True
    assert permissions.opens_up(config("manual", [{"origins": [SITE], "ask_once": ["payment"]}]), ()) is True
    assert permissions.opens_up(config("manual", [{"origins": [SITE], "allow": ["edit"]}]), ()) is False
    assert permissions.opens_up(config("manual", [{"origins": ["*"], "ask": ["edit"], "deny": ["payment"]}]), ()) is False
    assert permissions.opens_up(config("manual", [{"origins": [SITE], "mode": "read_only"}]), ()) is False


def test_an_unacknowledged_opening_setting_leaves_manual_and_keeps_what_closes() -> None:
    setting = config("bypass", [{"origins": ["*"], "deny": ["deletion"]}])
    for category in ("payment", "submit", "secret_change"):
        assert decision_of(setting, category, acknowledged=False) == "ask"
    assert decision_of(setting, "edit", acknowledged=False) == "allow"
    assert decision_of(setting, "deletion", acknowledged=False) == "deny"
    assert decide(setting, (), parse_origin(SITE), "payment", acknowledged=False).mode == "manual"
    assert decide(setting, (), parse_origin(SITE), "payment", acknowledged=True).mode == "bypass"


def test_an_unacknowledged_session_mode_asks_each_time() -> None:
    assert decision_of(config("session"), "payment", acknowledged=False) == "ask"


def test_the_digest_follows_what_is_decided_and_nothing_else() -> None:
    base = permissions.digest(config("session"), ())
    assert permissions.digest(config("session", wait_s=30), ()) == base
    assert permissions.digest(config("session", notify_command=["/bin/true"]), ()) == base
    assert permissions.digest(config("bypass"), ()) != base
    assert permissions.digest(config("session", [{"origins": [SITE], "mode": "bypass"}]), ()) != base
    assert permissions.digest(config("session"), listed(SITE)) != base
    one = permissions.digest(config("manual", [{"origins": [SITE, OTHER], "allow": ["submit", "dialog"]}]), ())
    same = permissions.digest(config("manual", [{"origins": [OTHER, SITE], "allow": ["dialog", "submit"]}]), ())
    assert one == same


def test_the_acknowledgement_is_read_and_written_in_the_encrypted_directory(tmp_path: Path) -> None:
    paths, _mount, volume = mounted_volume(tmp_path)
    opening = config("accept_submits")
    assert permissions.is_acknowledged(volume, opening, ()) is False
    permissions.acknowledge(volume, opening, (), channel="window")
    assert permissions.is_acknowledged(volume, opening, ()) is True
    written = paths.project / "run" / "permissions-ack.json"
    record = json.loads(written.read_text())
    assert set(record) == {"digest", "at", "channel"} and record["channel"] == "window"
    assert record["digest"] == permissions.digest(opening, ())
    assert (written.stat().st_mode & 0o777) == 0o600
    # Un réglage modifié rouvre l'accusé ; un réglage qui n'ouvre rien n'en a pas besoin.
    assert permissions.is_acknowledged(volume, config("bypass"), ()) is False
    assert permissions.is_acknowledged(volume, config("accept_submits", [{"origins": [SITE], "mode": "bypass"}]), ()) is False
    assert permissions.is_acknowledged(volume, config("accept_submits", wait_s=60), ()) is True
    assert permissions.is_acknowledged(volume, config("read_only"), ()) is True
    assert permissions.is_acknowledged(volume, config("manual"), ()) is True


def test_a_closed_volume_acknowledges_nothing(tmp_path: Path) -> None:
    paths, mount, _volume = mounted_volume(tmp_path)
    crypt = tmp_path / "Main.enc"
    crypt.mkdir(mode=0o700)
    fd = os.open(crypt / "gocryptfs.conf", os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    os.close(fd)
    volume = Volume(mount.checker, paths.mount_point, crypt)
    mount.rewrite(ROOT_LINE + "\n")
    assert permissions.is_acknowledged(volume, config("bypass"), ()) is False
    with pytest.raises(ToolError):
        permissions.acknowledge(volume, config("bypass"), (), channel="window")


def test_a_damaged_acknowledgement_is_no_acknowledgement(tmp_path: Path) -> None:
    paths, _mount, volume = mounted_volume(tmp_path)
    run = paths.project / "run"
    run.mkdir(mode=0o700, exist_ok=True)
    (run / "permissions-ack.json").write_text("{ not json", encoding="utf-8")
    (run / "permissions-ack.json").chmod(0o600)
    assert permissions.is_acknowledged(volume, config("bypass"), ()) is False


# --- les mots du réglage, dits en français courant ----------------------------------------------


def test_the_setting_is_told_in_plain_words() -> None:
    lines = permissions.describe(config("bypass"), (), "fr")
    assert lines == ["Partout : il ne vous demande rien, même pour payer, effacer ou changer un mot de passe."]
    site = permissions.describe(config("manual", [{"origins": [SITE], "mode": "accept_submits"}]), (), "fr")
    assert "Sur https://chat.example.invalid : les envois" in " ".join(site) and "sans vous demander" in " ".join(site)
    assert any(line.startswith("Partout : ") for line in site)


def test_what_passes_without_a_window_is_told_apart_from_the_rest() -> None:
    lines = permissions.open_lines(config("manual", [{"origins": [SITE], "mode": "accept_submits"}, {"origins": [OTHER], "mode": "read_only"}]), (), "fr")
    assert len(lines) == 2 and lines[0].startswith("Sur https://chat.example.invalid : ")
    assert lines[1].startswith("Sur https://chat.example.invalid, un « j'aime » et un message publié partent de la même façon")
    assert permissions.open_lines(config("manual"), (), "fr") == []


def test_the_site_sentence_is_said_only_where_the_sends_leave_without_a_window() -> None:
    session = permissions.open_lines(config("manual", [{"origins": [SITE], "mode": "session"}]), (), "fr")
    assert len(session) == 1 and "j'aime" not in session[0]
    everywhere = permissions.open_lines(config("accept_submits"), (), "fr")
    assert len(everywhere) == 2 and everywhere[1].startswith("Partout, un « j'aime » et un message publié")
    named = permissions.open_lines(config("manual", [{"origins": [SITE], "allow": ["submit"]}]), (), "fr")
    assert len(named) == 2 and "ne peut pas les distinguer" in named[1]


# --- le plafond des gestes sans fenêtre et les accords de séance --------------------------------


class Clock:
    def __init__(self) -> None:
        self.now = 5000.0

    def __call__(self) -> float:
        return self.now


def test_the_ceiling_counts_the_unprompted_gestures_of_the_last_hour() -> None:
    clock = Clock()
    guard = PermissionGuard(clock=clock)
    for _ in range(3):
        assert guard.ceiling_reached(3) is False
        guard.record_unprompted()
    assert guard.ceiling_reached(3) is True and guard.unprompted_count() == 3
    clock.now += 3599
    assert guard.ceiling_reached(3) is True
    clock.now += 2
    assert guard.ceiling_reached(3) is False and guard.unprompted_count() == 0


def test_a_grant_is_for_one_site_and_ends_with_the_browser() -> None:
    guard = PermissionGuard()
    site, other = parse_origin(SITE), parse_origin(OTHER)
    assert guard.has_site_grant(site) is False
    guard.grant_site(site)
    assert guard.has_site_grant(site) is True and guard.has_site_grant(other) is False
    assert guard.session_grants() == [{"origin": SITE, "category": category} for category in permissions.CATEGORIES]
    guard.forget_browser_grants()
    assert guard.has_site_grant(site) is False and guard.session_grants() == []


def test_a_refused_acknowledgement_is_remembered_for_the_process() -> None:
    guard = PermissionGuard()
    assert guard.acknowledgement_refused("abc") is False
    guard.refuse_acknowledgement("abc")
    assert guard.acknowledgement_refused("abc") is True and guard.acknowledgement_refused("def") is False


# --- le schéma ----------------------------------------------------------------------------------


def refused(tmp_path: Path, **settings: Any) -> ToolError:
    path = write_profile(tmp_path, **settings)
    env = {"HOME": str(tmp_path / "home"), "XDG_CONFIG_HOME": str(path.parent.parent)}
    with pytest.raises(ToolError) as caught:
        load_profile(env)
    return caught.value


def loaded(tmp_path: Path, **settings: Any) -> Permissions:
    path = write_profile(tmp_path, **settings)
    return load_profile({"HOME": str(tmp_path / "home"), "XDG_CONFIG_HOME": str(path.parent.parent)}).permissions


def test_a_complete_key_is_read(tmp_path: Path) -> None:
    setting = loaded(
        tmp_path,
        permissions={
            "mode": "session",
            "wait_s": 30,
            "rules": [{"origins": [SITE, "https://*.administration.example.invalid", "*"], "mode": "read_only", "ask": ["upload"], "deny": ["deletion"]}],
        },
    )
    assert setting.mode == "session" and setting.wait_s == 30 and len(setting.rules) == 1
    assert setting.rules[0].deny == ("deletion",) and setting.rules[0].origins == (SITE, "https://*.administration.example.invalid", "*")


def test_the_limit_of_the_ceiling_has_a_default_and_a_range(tmp_path: Path) -> None:
    path = write_profile(tmp_path)
    env = {"HOME": str(tmp_path / "home"), "XDG_CONFIG_HOME": str(path.parent.parent)}
    assert load_profile(env).limits.max_unprompted_per_hour == 30
    write_profile(tmp_path, limits={"max_unprompted_per_hour": 3})
    assert load_profile(env).limits.max_unprompted_per_hour == 3
    for wrong in (-1, "3", 3.5, True):
        error = refused(tmp_path, limits={"max_unprompted_per_hour": wrong})
        assert error.code == "profile_invalid" and "limits.max_unprompted_per_hour" in error.message


@pytest.mark.parametrize(
    ("setting", "where"),
    [
        ({"mode": "automatic"}, "permissions.mode"),
        ({"mode": None}, "permissions.mode"),
        ({"mode": "BYPASS"}, "permissions.mode"),
        ({"rules": [{"origins": [SITE], "mode": "automatic"}]}, "permissions.rules[0].mode"),
        ({"rules": [{"origins": [SITE], "allow": ["purchase"]}]}, "permissions.rules[0].allow[0]"),
        ({"rules": [{"origins": [SITE], "deny": ["Payment"]}]}, "permissions.rules[0].deny[0]"),
        ({"rules": [{"origins": [SITE], "allow": "submit"}]}, "permissions.rules[0].allow"),
        ({"rules": [{"origins": [SITE], "mode": "bypass", "colour": "red"}]}, "permissions.rules[0].colour"),
        ({"rules": [{"mode": "bypass"}]}, "permissions.rules[0].origins"),
        ({"rules": [{"origins": [], "mode": "bypass"}]}, "permissions.rules[0].origins"),
        ({"rules": [{"origins": [SITE]}]}, "permissions.rules[0]"),
        ({"rules": "all"}, "permissions.rules"),
        ({"rules": [{"origins": ["https://*"], "mode": "bypass"}]}, "permissions.rules[0].origins"),
        ({"rules": [{"origins": ["*.example.invalid"], "mode": "bypass"}]}, "permissions.rules[0].origins"),
        ({"rules": [{"origins": ["https://a.*.example.invalid"], "mode": "bypass"}]}, "permissions.rules[0].origins"),
        ({"rules": [{"origins": ["https://*.invalid"], "mode": "bypass"}]}, "permissions.rules[0].origins"),
        ({"rules": [{"origins": ["chat.example.invalid"], "mode": "bypass"}]}, "permissions.rules[0].origins"),
        ({"rules": [{"origins": [SITE + "/path"], "mode": "bypass"}]}, "permissions.rules[0].origins"),
        ({"rules": [{"origins": [3], "mode": "bypass"}]}, "permissions.rules[0].origins"),
    ],
)
def test_the_schema_refuses_what_it_does_not_know(tmp_path: Path, setting: dict[str, Any], where: str) -> None:
    error = refused(tmp_path, permissions=setting)
    assert error.code == "profile_invalid" and where in error.message, error.message


def test_any_number_of_rules_is_read(tmp_path: Path) -> None:
    rule: Callable[[int], dict[str, Any]] = lambda index: {"origins": [f"https://site{index}.example.invalid"], "deny": ["payment"]}
    assert len(loaded(tmp_path, permissions={"rules": [rule(index) for index in range(51)]}).rules) == 51


@pytest.mark.parametrize("name", ["payment", "deletion", "delete", "secret_rotation", "rotate_secret", "red_list", "redlist"])
def test_a_key_named_like_an_action_of_the_red_list_is_still_refused(tmp_path: Path, name: str) -> None:
    assert refused(tmp_path, permissions={"rules": [{"origins": [SITE], name: ["allow"]}]}).code == "redlist_in_profile"
    assert refused(tmp_path, permissions={name: {"mode": "bypass"}}).code == "redlist_in_profile"


def test_the_categories_appear_only_as_values(tmp_path: Path) -> None:
    setting = loaded(tmp_path, permissions={"rules": [{"origins": [SITE], "deny": ["payment", "deletion", "secret_change"]}]})
    assert setting.rules[0].deny == ("payment", "deletion", "secret_change")


def test_the_profile_trace_names_the_permissions_it_compares() -> None:
    from mcp_server_diwall_browser import profile_watch

    assert "permissions" in profile_watch.COMPARED_NAMES


# --- une écriture vers un site hors de la liste ouvre au moins une fenêtre ---------------------------------

from mcp_server_diwall_browser.permissions import SOURCE_UNLISTED, Choice, require_window  # noqa: E402


@pytest.mark.parametrize(
    ("decision", "expected"),
    [("allow", "ask"), ("ask_once", "ask"), ("ask", "ask"), ("deny", "deny")],
)
def test_a_write_to_an_unlisted_site_asks_at_least_and_a_refusal_stays_a_refusal(decision: str, expected: str) -> None:
    chosen = require_window(Choice(decision, "bypass", "mode", "submit"))
    assert chosen.decision == expected
    assert chosen.mode == "bypass" and chosen.category == "submit"
    assert chosen.rule == (SOURCE_UNLISTED if decision in ("allow", "ask_once") else "mode")


# --- la réponse « Toujours » : ce qu'elle ouvre, et ce qu'elle n'ouvre pas ------------------------


@pytest.mark.parametrize("mode", ["manual", "session", "accept_submits"])
def test_always_opens_every_category_of_one_site_and_no_other(mode: str) -> None:
    setting = config(mode, [{"origins": [SITE], "always": True}])
    for category in permissions.CATEGORIES:
        choice = decide(setting, (), parse_origin(SITE), category, acknowledged=True)
        assert (choice.decision, choice.held) == ("allow", False), category
    assert decide(setting, (), parse_origin(OTHER), "payment", acknowledged=True).decision != "allow"


def test_always_lifts_no_refusal_and_no_window_the_operator_wrote() -> None:
    site = parse_origin(SITE)
    rules = [{"origins": [SITE], "always": True}, {"origins": [SITE], "deny": ["deletion"], "ask": ["payment"]}]
    setting = config("manual", rules)
    assert decide(setting, (), site, "deletion", acknowledged=True).decision == "deny"
    paid = decide(setting, (), site, "payment", acknowledged=True)
    assert (paid.decision, paid.held) == ("ask", True)
    watched = decide(config("manual", rules[:1]), (parse_origin_pattern(SITE),), site, "submit", acknowledged=True)
    assert (watched.decision, watched.held) == ("ask", True)
    assert decide(config("read_only", rules[:1]), (), site, "submit", acknowledged=True).decision == "deny"


def test_always_counts_as_an_opening_setting_and_changes_the_digest() -> None:
    plain, always = config("manual"), config("manual", [{"origins": [SITE], "always": True}])
    assert permissions.opens_up(always, ()) and not permissions.opens_up(plain, ())
    assert permissions.digest(plain, ()) != permissions.digest(always, ())
    assert decide(always, (), parse_origin(SITE), "payment", acknowledged=False).decision == "ask"
    assert permissions.describe(always, (), "fr")[1] == f"Sur {SITE} : il ne vous demande rien, même pour payer, effacer ou changer un mot de passe."


def test_a_window_of_several_categories_is_held_when_one_of_those_that_ask_is() -> None:
    free = Choice("ask", "manual", "mode", "submit")
    held = Choice("ask", "manual", "rules[0]", "payment", True)
    assert permissions.combine([free, held]).held is True and permissions.combine([free]).held is False
