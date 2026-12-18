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
from mcp_server_diwall_browser.operator_profile import Limits
from mcp_server_diwall_browser.output import bounded_text
from mcp_server_diwall_browser.page_saver import Ceilings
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
    assert all(value == 0 for key, value in written.items() if key != "download_window_ms")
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
    assert Ceilings() == Ceilings(max_steps=0, max_bytes=0)
    bounds.use(Limits(max_name_chars=10, save_page_max_steps=3))
    assert len(bounded_text("a" * 100, bounds.of("max_name_chars", 200))) == 10
    assert Ceilings().max_steps == 3


def test_a_profile_that_says_nothing_keeps_the_former_values() -> None:
    former = Limits()
    assert (former.upload_max_bytes, former.download_max_bytes, former.max_image_width, former.max_marks) == (
        10_485_760, 104_857_600, 1600, 150,
    )
