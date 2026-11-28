"""The two tests that read the list of tracked files are skipped, with a message, where the folder is not a git repository (a copy made by ``git archive``)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from conftest import git_tracked_files


def test_outside_a_repository_the_list_of_tracked_files_skips_the_test_with_a_message(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    (tmp_path / "a.txt").write_text("x")
    with pytest.raises(pytest.skip.Exception) as caught:
        git_tracked_files(tmp_path)
    assert "git" in str(caught.value) and "dépôt" in str(caught.value)


def test_inside_a_repository_the_list_is_the_one_git_gives(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / "a.txt").write_text("x")
    subprocess.run(["git", "add", "a.txt"], cwd=tmp_path, check=True)
    assert git_tracked_files(tmp_path) == ["a.txt"]


def test_a_missing_git_program_skips_the_test_too(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(pytest.skip.Exception):
        git_tracked_files(tmp_path)
