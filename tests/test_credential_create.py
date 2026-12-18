"""The command that creates a credential file with a generated password, without ever showing the password.

Each refusal has a test. The generated password is read from the file the command wrote, and is looked for in everything the
command prints and in every file of the tree except that file; the checks answer yes or no and never print it.
"""

from __future__ import annotations

import ast
import io
import json
import stat
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from conftest import FakeMount, VolumePaths, fake_mountinfo, make_volume, write_profile

from mcp_server_diwall_browser import credential_create, credentials, operator_profile
from mcp_server_diwall_browser.credential_create import PASSWORD_ALPHABET, PASSWORD_LENGTH, Dependencies, run
from mcp_server_diwall_browser.mount import MountChecker, Volume

SOURCE = Path(credential_create.__file__)
ORIGIN = "https://fosdem.example.invalid"
GOOD = ("--name", "fosdem-pretalx", "--origin", ORIGIN, "--username", "ronan-test", "--generate-password")


@dataclass
class Outcome:
    code: int
    out: str
    err: str


@dataclass
class Rig:
    tmp: Path
    paths: VolumePaths
    fake: FakeMount
    environ: dict[str, str]

    def deps(self, checker: MountChecker | None = None) -> Dependencies:
        return Dependencies(load_profile=lambda: operator_profile.load_profile(self.environ), mount_checker=checker or self.fake.checker)

    def run(self, *argv: str, deps: Dependencies | None = None) -> Outcome:
        out, err = io.StringIO(), io.StringIO()
        code = run(list(argv), deps or self.deps(), out, err)
        return Outcome(code, out.getvalue(), err.getvalue())

    def target(self, name: str = "fosdem-pretalx") -> Path:
        return self.paths.credentials / f"{name}.json"

    def password(self, name: str = "fosdem-pretalx") -> str:
        return str(json.loads(self.target(name).read_text())["password"])

    def entries(self) -> list[str]:
        return sorted(entry.name for entry in self.paths.credentials.iterdir())


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    paths = make_volume(tmp_path)
    fake = fake_mountinfo(paths.mount_point)
    write_profile(tmp_path, secrets_dir=str(paths.mount_point))
    environ = {"XDG_CONFIG_HOME": str(tmp_path / "config"), "HOME": str(tmp_path / "home")}
    return Rig(tmp_path, paths, fake, environ)


# --- the file produced ----------------------------------------------------------------------------


def test_the_file_holds_the_origin_the_user_name_and_a_generated_password_the_server_reads_as_it_is(rig: Rig) -> None:
    outcome = rig.run(*GOOD)
    assert outcome.code == 0 and outcome.err == "" and outcome.out.split() == ["created:", "fosdem-pretalx"]
    document = json.loads(rig.target().read_text())
    assert list(document) == ["allowed_origins", "username", "password"]
    assert document["allowed_origins"] == [ORIGIN] and document["username"] == "ronan-test"
    assert len(document["password"]) == PASSWORD_LENGTH and set(document["password"]) <= set(PASSWORD_ALPHABET)
    volume = Volume(rig.fake.checker, rig.paths.mount_point, None)
    resolved = credentials.resolve(volume, parse_origin_of(ORIGIN), "password", "fosdem-pretalx")
    assert resolved.reveal() == document["password"]


def parse_origin_of(text: str):  # type: ignore[no-untyped-def]
    from mcp_server_diwall_browser.origin import parse_origin

    return parse_origin(text)


def test_the_file_is_in_mode_600_in_a_directory_in_mode_700_and_nothing_else_is_left(rig: Rig) -> None:
    rig.run(*GOOD)
    assert stat.S_IMODE(rig.target().stat().st_mode) == 0o600
    assert stat.S_IMODE(rig.paths.credentials.stat().st_mode) == 0o700
    assert rig.entries() == ["fosdem-pretalx.json"]


def test_two_runs_generate_two_different_passwords(rig: Rig) -> None:
    rig.run(*GOOD)
    rig.run("--name", "second", "--origin", ORIGIN, "--username", "x", "--generate-password")
    assert rig.password() != rig.password("second")


def test_several_origins_are_bound_in_the_order_given_without_a_repeat(rig: Rig) -> None:
    other = "https://pretalx.example.invalid:8443"
    rig.run("--name", "multi", "--origin", ORIGIN, "--origin", other, "--origin", ORIGIN, "--username", "x", "--generate-password")
    assert json.loads(rig.target("multi").read_text())["allowed_origins"] == [ORIGIN, other]


# --- one test per refusal ---------------------------------------------------------------------------------


def refused(rig: Rig, code: str, *argv: str, deps: Dependencies | None = None) -> None:
    before = rig.entries() if rig.paths.credentials.exists() else None
    outcome = rig.run(*argv, deps=deps)
    assert outcome.code == 1 and outcome.out == "" and outcome.err.split() == ["error:", code], outcome.err
    assert (rig.entries() if rig.paths.credentials.exists() else None) == before


def test_a_name_already_taken_is_refused_and_the_file_is_untouched(rig: Rig) -> None:
    rig.run(*GOOD)
    first = rig.target().read_bytes()
    refused(rig, "name_taken", *GOOD)
    assert rig.target().read_bytes() == first


@pytest.mark.parametrize("name", ["Bad", "_x", "a" * 251, "a/b", ".hidden", ""])
def test_an_invalid_name_is_refused(rig: Rig, name: str) -> None:
    refused(rig, "invalid_name", "--name", name, "--origin", ORIGIN, "--username", "x", "--generate-password")


@pytest.mark.parametrize(
    "origin",
    ["fosdem.example.invalid", "https://fosdem.example.invalid/path", "https://*.example.invalid", "HTTPS://Fosdem.example.invalid", "ftp://x.invalid", "https://x.invalid:99999"],
)
def test_an_origin_that_is_not_exact_is_refused(rig: Rig, origin: str) -> None:
    refused(rig, "invalid_origin", "--name", "x", "--origin", origin, "--username", "x", "--generate-password")


@pytest.mark.parametrize("username", ["", "a" * 257, "tab\there", "nul\x00x"])
def test_an_invalid_user_name_is_refused(rig: Rig, username: str) -> None:
    refused(rig, "invalid_username", "--name", "x", "--origin", ORIGIN, "--username", username, "--generate-password")


def test_without_the_generate_password_flag_nothing_is_created(rig: Rig) -> None:
    refused(rig, "generate_password_required", "--name", "x", "--origin", ORIGIN, "--username", "x")


@pytest.mark.parametrize(
    "argv",
    [
        ("--name", "x", "--username", "x", "--generate-password"),
        ("--origin", ORIGIN, "--username", "x", "--generate-password"),
        ("--name", "x", "--origin", ORIGIN, "--generate-password"),
        ("--name", "x", "--origin", ORIGIN, "--username", "x", "--password", "given", "--generate-password"),
        ("--name", "x", "--origin", ORIGIN, "--username", "x", "--generate-pass"),
        ("--unknown",),
    ],
)
def test_a_wrong_command_line_is_refused_with_one_word_and_no_echo(rig: Rig, argv: tuple[str, ...]) -> None:
    outcome = rig.run(*argv)
    assert outcome.code == 1 and outcome.err.split() == ["error:", "invalid_arguments"] and outcome.out == ""
    assert "given" not in outcome.err


def test_a_volume_that_is_not_mounted_is_refused_and_creates_nothing(rig: Rig) -> None:
    rig.fake.rewrite("")
    outcome = rig.run(*GOOD)
    assert outcome.code == 1 and outcome.out == "" and outcome.err.startswith("error: ")
    assert outcome.err.split()[1] in ("encrypted_dir_closed", "encrypted_dir_undetermined", "mount_not_gocryptfs", "mount_unreadable")
    assert not (rig.paths.credentials / "fosdem-pretalx.json").exists()


# --- the generated password appears nowhere ----------------------------------------------------------------


def test_the_generated_password_is_in_no_output_and_in_no_other_file_of_the_tree(rig: Rig) -> None:
    outcome = rig.run(*GOOD)
    password = rig.password()
    assert password not in outcome.out and password not in outcome.err
    for path in rig.tmp.rglob("*"):
        if path.is_file() and path != rig.target():
            assert password not in path.read_text(errors="ignore"), "the password is in a file other than the credential file"


def test_the_generated_password_is_in_no_output_of_a_process_and_the_help_exits_0(rig: Rig) -> None:
    env = {**rig.environ, "MCP_DIWALL_BROWSER_PROFILE": str(rig.tmp / "config" / "mcp-server-diwall-browser" / "profile.json"), "PYTHONDONTWRITEBYTECODE": "1"}
    help_run = subprocess.run([sys.executable, "-m", "mcp_server_diwall_browser.credential_create", "--help"], capture_output=True, text=True, env=env, timeout=60, check=False)
    assert help_run.returncode == 0 and "--generate-password" in help_run.stdout and help_run.stderr == ""
    unmounted = subprocess.run([sys.executable, "-m", "mcp_server_diwall_browser.credential_create", *GOOD], capture_output=True, text=True, env=env, timeout=60, check=False)
    assert unmounted.returncode == 1 and unmounted.stdout == "" and unmounted.stderr.split() == ["error:", "encrypted_dir_undetermined"]


def test_the_command_has_no_password_option_with_a_value() -> None:
    tree = ast.parse(SOURCE.read_text())
    options = [
        node.args[0].value
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "add_argument" and node.args and isinstance(node.args[0], ast.Constant)
    ]
    assert "--password" not in options and "--generate-password" in options


def imported_modules(source: str) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            found.add(node.module.split(".")[0])
    return found


def test_the_command_opens_no_connection_and_starts_no_program() -> None:
    forbidden = {"socket", "subprocess", "http", "urllib", "ssl", "ftplib", "smtplib", "requests", "asyncio", "websockets", "ctypes", "pty"}
    assert not imported_modules(SOURCE.read_text()) & forbidden
    assert "gocryptfs" not in SOURCE.read_text() and "os.system" not in SOURCE.read_text()


def test_everything_the_command_writes_leaves_through_its_one_function() -> None:
    source = SOURCE.read_text()
    tree = ast.parse(source)
    emit = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "_emit")
    inside = set(range(emit.lineno, emit.end_lineno + 1))  # type: ignore[operator]
    writes = [node.lineno for node in ast.walk(tree) if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "write"]
    assert writes and set(writes) <= inside


@pytest.mark.parametrize("language", ["en", "fr", "de", "es", "zh"])
def test_the_help_is_written_in_the_language_of_the_session(language: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from mcp_server_diwall_browser import credential_create, i18n
    from mcp_server_diwall_browser.output import ToolError

    def no_profile() -> Any:
        raise ToolError("not_configured")

    monkeypatch.setenv("LANG", f"{language}_XX.UTF-8")
    out, err = io.StringIO(), io.StringIO()
    code = credential_create.run(["--help"], credential_create.Dependencies(load_profile=no_profile, mount_checker=MountChecker()), out, err)
    assert code == 0 and err.getvalue() == ""
    assert out.getvalue() == i18n.text("usage_credential_create", language) + "\n"
    assert "--generate-password" in out.getvalue() and "[a-z0-9][a-z0-9._-]{0,63}" in out.getvalue()
