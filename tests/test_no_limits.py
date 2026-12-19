"""No bound is left on a new installation, and each one stays available to the operator.

Why this module exists:
    A bound written in the code cannot be lifted by the person it stops. Every bound is a key of ``limits``: a new
    profile writes them all open, a profile that does not say a key keeps the former value, and a value written by the
    operator still bounds.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from test_upload import deposit, put, refusal_of  # noqa: F401 - deposit is a fixture

from mcp_server_diwall_browser import bounds
from mcp_server_diwall_browser.confirm import _headline_name, find_amounts
from mcp_server_diwall_browser.gate import destinations_of
from mcp_server_diwall_browser.mount import NAME_ROOM, label_name
from mcp_server_diwall_browser.operator_profile import Limits
from mcp_server_diwall_browser.output import bounded_text
from mcp_server_diwall_browser.page_saver import Ceilings
from mcp_server_diwall_browser.server import journal_intent
from mcp_server_diwall_browser.setup import NEW_PROFILE_SETTINGS
from mcp_server_diwall_browser.upload import ensure_deposit, inspect_deposit_file


@pytest.fixture(autouse=True)
def _forget_bounds():
    yield
    bounds.use(None)


def test_a_new_profile_leaves_every_limit_open() -> None:
    written = NEW_PROFILE_SETTINGS["limits"]
    assert set(written) == set(Limits.model_fields)
    assert written["download_window_ms"] == -1
    # Seule attente gardée avec un terme : le sélecteur de fichier peut ne jamais venir, et le navigateur ne l'ouvre plus
    # cinq secondes après le geste.
    assert written["file_chooser_wait_s"] == 5
    # Les protections : disque, rythme, page figée, page sans fin, fenêtre de confirmation.
    kept = {"min_action_delay_ms": 250, "disk_reserve_bytes": 67108864, "protocol_timeout_s": 30, "max_scroll_steps": 20, "save_page_max_steps": 1200,
            "max_window_name_chars": 60, "max_window_file_chars": 120, "max_window_amounts": 3, "max_window_amount_chars": 32}
    assert {key: written[key] for key in kept} == kept
    assert all(value == 0 for key, value in written.items() if key not in ("download_window_ms", "file_chooser_wait_s", *kept))
    Limits(**written)


def test_a_new_profile_accepts_a_file_of_any_size(deposit: tuple) -> None:  # noqa: F811
    volume, directory = deposit
    ensure_deposit(volume, directory)
    big = put(directory, "big.bin", b"")
    with Path(big).open("r+b") as handle:
        handle.truncate(Limits().upload_max_bytes + 1)
    bounds.use(Limits())
    assert refusal_of(volume, directory, "big.bin") == "too_large"
    bounds.use(Limits(**NEW_PROFILE_SETTINGS["limits"]))
    assert inspect_deposit_file(volume, directory, "big.bin").size == Limits().upload_max_bytes + 1


def test_texts_and_saved_pages_are_whole_unless_the_operator_bounds_them() -> None:
    bounds.use(Limits(**NEW_PROFILE_SETTINGS["limits"]))
    assert bounds.of("max_marks", 150) is None
    assert len(bounded_text("a" * 100_000, bounds.of("max_name_chars", 200))) == 100_000
    assert Ceilings() == Ceilings(max_steps=1200, max_bytes=0)
    bounds.use(Limits(max_name_chars=10, save_page_max_steps=3))
    assert len(bounded_text("a" * 100, bounds.of("max_name_chars", 200))) == 10
    assert Ceilings().max_steps == 3


def test_a_profile_that_says_nothing_keeps_the_former_values() -> None:
    former = Limits()
    assert (former.upload_max_bytes, former.download_max_bytes, former.max_image_width, former.max_marks) == (
        10_485_760, 104_857_600, 1600, 150,
    )


def test_the_window_shows_a_name_whole_when_the_operator_lifts_the_cut() -> None:
    name = "a" * 300
    assert len(_headline_name(name)) == 61
    bounds.use(Limits(**NEW_PROFILE_SETTINGS["limits"]))
    assert len(_headline_name(name)) == 61
    bounds.use(Limits(max_window_name_chars=0, max_window_amounts=0))
    assert _headline_name(name) == name
    assert find_amounts("1 € 2 € 3 € 4 € 5 €") == ("1 €", "2 €", "3 €", "4 €", "5 €")


def test_the_places_of_a_write_are_all_named_unless_the_operator_bounds_them() -> None:
    hosts = [f"https://h{index}.example.invalid" for index in range(9)]
    assert len(destinations_of({host: True for host in hosts})["unlisted"]) == 4
    bounds.use(Limits(**NEW_PROFILE_SETTINGS["limits"]))
    assert len(destinations_of({host: True for host in hosts})["unlisted"]) == 9


def test_a_long_label_and_a_long_intent_are_kept_whole() -> None:
    assert len(label_name("a" * 150)) == 64
    assert len(journal_intent("i" * 900, None)) == 500
    bounds.use(Limits(**NEW_PROFILE_SETTINGS["limits"]))
    assert len(label_name("a" * 150)) == 150
    assert len(label_name("a" * 900)) == NAME_ROOM
    assert len(journal_intent("i" * 900, None)) == 900
    assert len(journal_intent("i" * 900, "3 characters")) == 900 + len(" [input: 3 characters]")


def test_a_recursive_walk_follows_a_document_deeper_than_the_interpreter_allows() -> None:
    def down(level: int) -> int:
        return 0 if level == 0 else down(level - 1) + 1

    with pytest.raises(RecursionError):
        down(5000)
    with bounds.deep_recursion(5000):
        assert down(5000) == 5000
