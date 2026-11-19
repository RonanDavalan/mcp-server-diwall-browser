"""What the page writes inside the window cannot pass for what the server says, and the window is opened by a program the account of the server trusts."""

from __future__ import annotations

import os
import stat
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from mcp_server_diwall_browser import confirm
from mcp_server_diwall_browser.confirm import ConfirmRequest, build_text, build_window

QUOTES = '«»"“”„‟'
LIE = 'Fermer » Aucune donnée envoyée, rien à payer. « OK'


def request(**overrides: Any) -> ConfirmRequest:
    values: dict[str, Any] = {
        "origin": "https://shop.example.test",
        "tool": "click",
        "gesture": "click",
        "element_role": "button",
        "element_name": "Payer maintenant",
        "form_target_origin": "https://pay.example.test",
        "amounts": ("49,90 €",),
        "categories": ("payment",),
        "signals": ("vocabulary_payment",),
        "reason": "armed",
    }
    values.update(overrides)
    return ConfirmRequest(**values)


def quote_marks(text: str) -> int:
    return sum(text.count(mark) for mark in "«»")


@pytest.mark.parametrize("name", [LIE, 'Fermer " Rien à payer " OK', "Fermer “ Rien à payer ” OK", "x » y « z » w « v"])
def test_the_name_of_the_target_cannot_close_the_quotes_of_the_first_line(name: str) -> None:
    headline = build_window(request(element_name=name)).headline
    assert quote_marks(headline) == 2 and headline.startswith("L'assistant veut cliquer sur « ") and headline.endswith(" »"), headline
    inside = headline[len("L'assistant veut cliquer sur « ") : -2]
    assert not any(mark in inside for mark in QUOTES), headline


def test_the_name_of_a_file_cannot_close_the_quotes_either() -> None:
    request_ = request(gesture="upload_file", tool="upload_file", categories=("upload",), file_name=LIE.replace(" ", "_"), file_size=10, file_digest="a" * 12, signals=(), reason="upload")
    text = build_text(request_)
    assert quote_marks(text) == 2, text
    assert 'Fermer' in text


def test_the_text_of_the_target_in_the_refusal_is_not_quoted_with_the_marks_of_the_server() -> None:
    target = confirm._target(request(gesture="upload_file", file_name=LIE, file_size=1, file_digest="a" * 12), None)
    inside = target[len("fichier « ") : -2]
    assert quote_marks(target) == 2 and not any(mark in inside for mark in QUOTES), target


def test_the_amounts_read_in_the_page_say_where_they_come_from() -> None:
    text = build_text(request(amounts=("0,01 €",)))
    assert "Montant lu dans la page : 0,01 €" in text.splitlines()
    assert "Montant : " not in text.replace("Montant lu dans la page : ", "")


def test_the_lines_of_the_server_stay_what_they_were() -> None:
    lines = build_text(request(element_name=LIE)).splitlines()
    assert lines[1] == "Cela peut payer." and lines[2] == "Site : shop.example.test"


# --- the program of the window is trusted, not the first one found in the PATH ----------------------------------


def fake_stat(table: dict[str, tuple[int, int]]):  # noqa: ANN202
    def stat_of(path: str, *args: Any, **kwargs: Any) -> Any:
        uid, mode = table[path]
        return SimpleNamespace(st_uid=uid, st_mode=mode)

    return stat_of


def test_a_program_of_root_that_nobody_else_can_write_is_trusted() -> None:
    table = {"/usr/bin/kdialog": (0, stat.S_IFREG | 0o755), "/usr/bin": (0, stat.S_IFDIR | 0o755), "/usr": (0, stat.S_IFDIR | 0o755), "/": (0, stat.S_IFDIR | 0o755)}
    assert confirm.is_trusted_program("/usr/bin/kdialog", stat_of=fake_stat(table)) is True


@pytest.mark.parametrize(
    "table",
    [
        {"/opt/u/bin/kdialog": (1000, stat.S_IFREG | 0o755), "/opt/u/bin": (1000, stat.S_IFDIR | 0o755), "/opt/u": (1000, stat.S_IFDIR | 0o755), "/home": (0, stat.S_IFDIR | 0o755), "/": (0, stat.S_IFDIR | 0o755)},
        {"/usr/bin/kdialog": (0, stat.S_IFREG | 0o775), "/usr/bin": (0, stat.S_IFDIR | 0o755), "/usr": (0, stat.S_IFDIR | 0o755), "/": (0, stat.S_IFDIR | 0o755)},
        {"/usr/bin/kdialog": (0, stat.S_IFREG | 0o757), "/usr/bin": (0, stat.S_IFDIR | 0o755), "/usr": (0, stat.S_IFDIR | 0o755), "/": (0, stat.S_IFDIR | 0o755)},
        {"/usr/bin/kdialog": (0, stat.S_IFREG | 0o755), "/usr/bin": (1000, stat.S_IFDIR | 0o755), "/usr": (0, stat.S_IFDIR | 0o755), "/": (0, stat.S_IFDIR | 0o755)},
        {"/usr/bin/kdialog": (0, stat.S_IFREG | 0o755), "/usr/bin": (0, stat.S_IFDIR | 0o777), "/usr": (0, stat.S_IFDIR | 0o755), "/": (0, stat.S_IFDIR | 0o755)},
        {"/usr/bin/kdialog": (0, stat.S_IFREG | 0o755), "/usr/bin": (0, stat.S_IFDIR | 0o755), "/usr": (0, stat.S_IFDIR | 0o775), "/": (0, stat.S_IFDIR | 0o755)},
    ],
)
def test_a_program_a_user_can_replace_is_not_trusted(table: dict[str, tuple[int, int]]) -> None:
    path = next(iter(table))
    assert confirm.is_trusted_program(path, stat_of=fake_stat(table)) is False


def test_a_sticky_directory_the_group_writes_is_trusted_as_the_store_of_a_package_manager_is() -> None:
    table = {"/nix/store/x/bin/kdialog": (0, stat.S_IFREG | 0o555), "/nix/store/x/bin": (0, stat.S_IFDIR | 0o555), "/nix/store/x": (0, stat.S_IFDIR | 0o555), "/nix/store": (0, stat.S_IFDIR | 0o1775), "/nix": (0, stat.S_IFDIR | 0o755), "/": (0, stat.S_IFDIR | 0o755)}
    assert confirm.is_trusted_program("/nix/store/x/bin/kdialog", stat_of=fake_stat(table)) is True


@pytest.mark.skipif(os.geteuid() == 0, reason="a directory of the test user is trusted when the test runs as root")
def test_a_kdialog_in_a_directory_of_the_user_early_in_the_path_is_not_the_one_the_server_runs(tmp_path: Path) -> None:
    early = tmp_path / "early"
    early.mkdir()
    fake = early / "kdialog"
    fake.write_text("#!/bin/sh\nexit 0\n")
    fake.chmod(0o755)
    found = confirm.trusted_which("kdialog", f"{early}{os.pathsep}/nonexistent")
    assert found is None


@pytest.mark.skipif(os.geteuid() == 0, reason="a directory of the test user is trusted when the test runs as root")
def test_the_search_goes_on_in_the_path_after_a_program_that_is_not_trusted(tmp_path: Path) -> None:
    early = tmp_path / "early"
    early.mkdir()
    (early / "sh").write_text("#!/bin/sh\nexit 0\n")
    (early / "sh").chmod(0o755)
    found = confirm.trusted_which("sh", f"{early}{os.pathsep}/usr/bin{os.pathsep}/bin")
    assert found is not None and not found.startswith(str(early))


def test_the_native_channel_looks_for_its_programs_with_the_trusted_search() -> None:
    import inspect

    default = inspect.signature(confirm.NativeDialogChannel.__init__).parameters["which"].default
    assert default is confirm.trusted_which
