"""The deposit of files that upload_file may send: its directory, its checks, its listing."""

from __future__ import annotations

import hashlib
import os
import stat
from pathlib import Path

import pytest
from conftest import mounted_volume

from mcp_server_diwall_browser.mount import Volume
from mcp_server_diwall_browser.operator_profile import DEPOSIT_DIR_NAME
from mcp_server_diwall_browser.output import ToolError
from mcp_server_diwall_browser.upload import (
    MAX_UPLOAD_BYTES,
    STATUS_LIST_LIMIT,
    DepositFile,
    describe_deposit,
    ensure_deposit,
    inspect_deposit_file,
    recheck,
)


@pytest.fixture
def deposit(tmp_path: Path) -> tuple[Volume, Path]:
    paths, _fake, volume = mounted_volume(tmp_path)
    return volume, paths.project / DEPOSIT_DIR_NAME


def put(directory: Path, name: str, data: bytes) -> Path:
    path = directory / name
    path.write_bytes(data)
    os.chmod(path, 0o644)
    return path


def refusal_of(volume: Volume, directory: Path, name: object) -> str:
    with pytest.raises(ToolError) as caught:
        inspect_deposit_file(volume, directory, name)  # type: ignore[arg-type]
    assert caught.value.code == "upload_file_refused"
    return str(caught.value.error_fields["reason"])


def test_the_deposit_directory_is_created_private_when_the_volume_is_mounted(deposit: tuple[Volume, Path]) -> None:
    volume, directory = deposit
    assert not directory.exists()
    assert ensure_deposit(volume, directory) == directory
    info = os.lstat(directory)
    assert stat.S_ISDIR(info.st_mode) and stat.S_IMODE(info.st_mode) == 0o700 and info.st_uid == os.geteuid()
    assert ensure_deposit(volume, directory) == directory


def test_a_deposit_directory_the_group_can_read_is_refused(deposit: tuple[Volume, Path]) -> None:
    volume, directory = deposit
    directory.mkdir(mode=0o750)
    os.chmod(directory, 0o750)
    with pytest.raises(ToolError) as caught:
        ensure_deposit(volume, directory)
    assert caught.value.code == "volume_path_refused"


def test_a_deposit_directory_that_is_a_link_is_refused(deposit: tuple[Volume, Path], tmp_path: Path) -> None:
    volume, directory = deposit
    elsewhere = directory.parent / "elsewhere"
    elsewhere.mkdir(mode=0o700)
    directory.symlink_to(elsewhere)
    with pytest.raises(ToolError) as caught:
        ensure_deposit(volume, directory)
    assert caught.value.code == "volume_path_refused"


def test_a_closed_volume_is_refused_as_such(tmp_path: Path) -> None:
    from conftest import ROOT_LINE

    paths, fake, volume = mounted_volume(tmp_path)
    fake.rewrite(ROOT_LINE + "\n")
    with pytest.raises(ToolError) as caught:
        ensure_deposit(volume, paths.project / DEPOSIT_DIR_NAME)
    assert caught.value.code.startswith("encrypted_dir_") or caught.value.code == "mount_not_gocryptfs"


def test_a_file_of_the_deposit_is_described_by_its_name_size_and_digest(deposit: tuple[Volume, Path]) -> None:
    volume, directory = deposit
    ensure_deposit(volume, directory)
    content = "%PDF-1.4 synthetic résumé".encode()
    put(directory, "cv.pdf", content)
    found = inspect_deposit_file(volume, directory, "cv.pdf")
    assert isinstance(found, DepositFile)
    assert found.name == "cv.pdf" and found.path == directory / "cv.pdf"
    assert found.size == len(content)
    assert found.digest == hashlib.sha256(content).hexdigest()


@pytest.mark.parametrize("name", ["../cv.pdf", "a/b.pdf", "/etc/passwd", "..", ".", "", "cv\x00.pdf", "sub/../cv.pdf"])
def test_a_name_outside_the_deposit_is_refused_outside_dir(deposit: tuple[Volume, Path], name: str) -> None:
    volume, directory = deposit
    ensure_deposit(volume, directory)
    put(directory.parent, "cv.pdf", b"outside")
    assert refusal_of(volume, directory, name) == "outside_dir"


@pytest.mark.parametrize("name", [None, 3, ["cv.pdf"]])
def test_a_name_that_is_not_a_text_is_refused_outside_dir(deposit: tuple[Volume, Path], name: object) -> None:
    volume, directory = deposit
    ensure_deposit(volume, directory)
    assert refusal_of(volume, directory, name) == "outside_dir"


def test_a_symbolic_link_is_refused_even_when_it_points_into_the_deposit(deposit: tuple[Volume, Path]) -> None:
    volume, directory = deposit
    ensure_deposit(volume, directory)
    put(directory, "real.pdf", b"data")
    (directory / "link.pdf").symlink_to("real.pdf")
    assert refusal_of(volume, directory, "link.pdf") == "link"


def test_a_file_with_several_hard_links_is_refused_as_a_link(deposit: tuple[Volume, Path]) -> None:
    volume, directory = deposit
    ensure_deposit(volume, directory)
    put(directory.parent, "elsewhere.pdf", b"data")
    os.link(directory.parent / "elsewhere.pdf", directory / "twin.pdf")
    assert refusal_of(volume, directory, "twin.pdf") == "link"


def test_a_directory_is_not_a_regular_file(deposit: tuple[Volume, Path]) -> None:
    volume, directory = deposit
    ensure_deposit(volume, directory)
    (directory / "folder").mkdir(mode=0o700)
    assert refusal_of(volume, directory, "folder") == "not_regular"


def test_a_named_pipe_is_not_a_regular_file_and_is_not_opened(deposit: tuple[Volume, Path]) -> None:
    volume, directory = deposit
    ensure_deposit(volume, directory)
    os.mkfifo(directory / "pipe.pdf", 0o600)
    assert refusal_of(volume, directory, "pipe.pdf") == "not_regular"


def test_a_file_over_ten_megabytes_is_too_large_and_the_limit_is_exact(deposit: tuple[Volume, Path]) -> None:
    volume, directory = deposit
    ensure_deposit(volume, directory)
    assert MAX_UPLOAD_BYTES == 10_485_760
    exact = put(directory, "exact.bin", b"")
    os.truncate(exact, MAX_UPLOAD_BYTES)
    assert inspect_deposit_file(volume, directory, "exact.bin").size == MAX_UPLOAD_BYTES
    big = put(directory, "big.bin", b"")
    os.truncate(big, MAX_UPLOAD_BYTES + 1)
    assert refusal_of(volume, directory, "big.bin") == "too_large"


def test_an_empty_file_is_refused(deposit: tuple[Volume, Path]) -> None:
    volume, directory = deposit
    ensure_deposit(volume, directory)
    put(directory, "empty.pdf", b"")
    assert refusal_of(volume, directory, "empty.pdf") == "empty"


def test_a_missing_file_is_refused(deposit: tuple[Volume, Path]) -> None:
    volume, directory = deposit
    ensure_deposit(volume, directory)
    assert refusal_of(volume, directory, "missing.pdf") == "not_found"


def test_a_file_changed_after_the_window_is_refused_as_changed(deposit: tuple[Volume, Path]) -> None:
    volume, directory = deposit
    ensure_deposit(volume, directory)
    path = put(directory, "cv.pdf", b"first version")
    found = inspect_deposit_file(volume, directory, "cv.pdf")
    recheck(volume, directory, found)
    path.write_bytes(b"other version")
    with pytest.raises(ToolError) as caught:
        recheck(volume, directory, found)
    assert caught.value.code == "upload_file_refused" and caught.value.error_fields["reason"] == "changed"


def test_a_file_replaced_by_a_link_after_the_window_is_refused(deposit: tuple[Volume, Path]) -> None:
    volume, directory = deposit
    ensure_deposit(volume, directory)
    path = put(directory, "cv.pdf", b"first version")
    found = inspect_deposit_file(volume, directory, "cv.pdf")
    other = put(directory.parent, "secret.txt", b"first version")
    path.unlink()
    path.symlink_to(other)
    with pytest.raises(ToolError) as caught:
        recheck(volume, directory, found)
    assert caught.value.error_fields["reason"] == "link"


def test_the_listing_gives_names_and_sizes_only_and_at_most_fifty(deposit: tuple[Volume, Path]) -> None:
    volume, directory = deposit
    ensure_deposit(volume, directory)
    for index in range(STATUS_LIST_LIMIT + 3):
        put(directory, f"f{index:03d}.pdf", b"x" * (index + 1))
    (directory / "folder").mkdir(mode=0o700)
    put(directory, "bad name‮.pdf", b"abc")
    listing = describe_deposit(volume, directory)
    assert listing["state"] == "ready" and listing["max_bytes"] == MAX_UPLOAD_BYTES
    assert len(listing["files"]) == STATUS_LIST_LIMIT and listing["omitted"] == 4
    first = listing["files"][0]
    assert set(first) == {"name", "size"} and first["name"].startswith("bad_name")
    assert all("‮" not in item["name"] for item in listing["files"])
    assert str(directory) not in repr(listing)


def test_the_count_of_omitted_files_follows_the_ceiling_of_the_profile(deposit: tuple[Volume, Path]) -> None:
    from mcp_server_diwall_browser import bounds
    from mcp_server_diwall_browser.operator_profile import Limits

    volume, directory = deposit
    ensure_deposit(volume, directory)
    for index in range(STATUS_LIST_LIMIT + 10):
        put(directory, f"f{index:03d}.pdf", b"x")
    try:
        bounds.use(Limits(max_listed_files=0))
        free = describe_deposit(volume, directory)
        bounds.use(Limits(max_listed_files=7))
        short = describe_deposit(volume, directory)
    finally:
        bounds.use(None)
    assert len(free["files"]) == STATUS_LIST_LIMIT + 10 and free["omitted"] == 0
    assert len(short["files"]) == 7 and short["omitted"] == STATUS_LIST_LIMIT + 3


def test_the_listing_of_a_closed_volume_says_so_and_creates_nothing(tmp_path: Path) -> None:
    from conftest import ROOT_LINE

    paths, fake, volume = mounted_volume(tmp_path)
    fake.rewrite(ROOT_LINE + "\n")
    listing = describe_deposit(volume, paths.project / DEPOSIT_DIR_NAME)
    assert listing == {"state": "volume_closed", "max_bytes": MAX_UPLOAD_BYTES, "files": [], "omitted": 0}
    assert not (paths.project / DEPOSIT_DIR_NAME).exists()
