"""`setup normal` côté ligne de commande, et les fonctions du poste réel : le socket du pont, le fichier de retrait, les droits."""

from __future__ import annotations

import io
import json
import os
import socket
import stat
import sys
import threading
from pathlib import Path
from typing import Any

import pytest
from test_normal import Poste

from mcp_server_diwall_browser import i18n, normal, setup


def _environment(poste: Poste) -> setup.Environment:
    unused: Any = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("appel inattendu"))  # noqa: E731
    return setup.Environment(
        environ=poste.environ,
        home=Path("/srv/alice"),
        euid=1002,
        mountinfo_path="/nonexistent",
        swaps_path="/nonexistent",
        fuse_path="/nonexistent",
        which=unused,
        is_terminal=poste.is_terminal,
        is_crypt_device=unused,
        run_interactive=unused,
        spawn_detached=unused,
        port_listening=unused,
        port_foreign_holders=unused,
        find_browser_pids=unused,
        stop_processes=unused,
        mount_checker=unused,
        isolation_host=unused,
        normal_system=poste.system(),
    )


def _run(poste: Poste, *argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = setup.run(list(argv), _environment(poste), out, err)
    return code, out.getvalue(), err.getvalue()


def test_the_command_is_listed_in_the_usage_of_the_assistant() -> None:
    assert "normal [--retirer] [--pause]" in setup._usage()
    assert "{check,isolation,normal," in setup._usage()


def test_normal_runs_through_the_assistant_and_ends_on_the_level() -> None:
    code, out, err = _run(Poste(), "normal")
    assert code == 0, err
    assert "Niveau atteint : normal" in out


@pytest.mark.parametrize("flag", ["--retirer", "--remove"])
def test_the_removal_has_a_french_name_and_an_english_one(flag: str) -> None:
    poste = Poste()
    _run(poste, "normal")
    poste.answers = ["supprimer"]
    code, out, err = _run(poste, "normal", flag)
    assert code == 0, err
    assert not poste.accounts and "Retrait terminé" in out


@pytest.mark.parametrize("argv", [["normal", "--yes"], ["normal", "extra"], ["normal", "--password", "x"], ["normal", "--retirer=oui"]])
def test_an_unknown_option_is_a_usage_error_and_nothing_runs(argv: list[str]) -> None:
    poste = Poste()
    code, _out, err = _run(poste, *argv)
    assert code == 2 and "usage" in err
    assert poste.commands == []


def test_a_refusal_is_written_as_the_other_refusals_and_exits_one() -> None:
    poste = Poste()
    poste.groups = ("alice",)
    code, out, err = _run(poste, "normal")
    assert code == 1 and err.startswith("refus not_administrator : ") and out == ""


def test_a_refusal_already_shown_by_the_pause_is_not_written_twice() -> None:
    poste = Poste()
    poste.groups = ("alice",)
    poste.answers = [""]
    code, out, err = _run(poste, "normal", "--pause")
    assert code == 1 and err == "" and "refus not_administrator" in out


def test_an_interruption_exits_130_and_says_to_run_again() -> None:
    poste = Poste()
    poste.interrupt_on = ("sudo", "adduser")
    code, out, err = _run(poste, "normal")
    assert code == 130 and "relancez" in out.lower() and err == ""


def test_the_command_never_asks_for_anything_but_its_confirmation_in_a_default_run() -> None:
    poste = Poste()
    _run(poste, "normal")
    assert len(poste.prompts) == 1


# --- le fichier de retrait réel -----------------------------------------------------------------------


def test_the_record_is_written_in_mode_600_and_replaced_atomically(tmp_path: Path) -> None:
    path = tmp_path / "config" / "mcp-server-diwall-browser" / "niveau-normal.json"
    setup._write_private_file(path, '{"a": 1}\n')
    setup._write_private_file(path, '{"a": 2}\n')
    assert json.loads(path.read_text()) == {"a": 2}
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    assert [p.name for p in path.parent.iterdir()] == ["niveau-normal.json"]


# --- le socket du pont réel ---------------------------------------------------------------------------


def _serve(path: str, status: dict[str, Any] | None, *, style: str = "text") -> threading.Thread:
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(path)
    server.listen(1)

    def answer() -> None:
        connection, _ = server.accept()
        with connection, server:
            reader = connection.makefile("rb")
            for raw in reader:
                message = json.loads(raw)
                if message.get("method") == "initialize":
                    reply = {"jsonrpc": "2.0", "id": message["id"], "result": {"protocolVersion": "2025-06-18", "capabilities": {}, "serverInfo": {"name": "s", "version": "1"}}}
                elif message.get("method") == "tools/call":
                    if status is None:
                        return
                    body = {"content": [{"type": "text", "text": json.dumps(status)}]} if style == "text" else {"content": [], "structuredContent": status}
                    reply = {"jsonrpc": "2.0", "id": message["id"], "result": body}
                else:
                    continue
                connection.sendall(json.dumps(reply).encode() + b"\n")

    thread = threading.Thread(target=answer, daemon=True)
    thread.start()
    return thread


@pytest.mark.parametrize("style", ["text", "structured"])
def test_the_probe_reads_the_status_the_server_gives_through_the_bridge(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, style: str) -> None:
    status = {"ok": True, "server": {"encrypted_directory": {"state": "mounted"}, "browser": {"attached": True}}}
    monkeypatch.chdir(tmp_path)
    path = "mcp.sock"
    thread = _serve(path, status, style=style)
    assert normal._bridge_status(path, timeout=5.0) == status
    thread.join(2)


def test_the_probe_gives_none_when_the_socket_is_absent_or_the_server_stays_silent(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    assert normal._bridge_status("absent.sock", timeout=1.0) is None
    path = "mute.sock"
    thread = _serve(path, None)
    assert normal._bridge_status(path, timeout=2.0) is None
    thread.join(3)


def test_the_status_found_under_server_is_read_by_the_steps() -> None:
    poste = Poste()
    poste.bridge_answers = [{"ok": True, "server": {"encrypted_directory": {"state": "mounted"}, "browser": {"attached": True}}}]
    out = io.StringIO()
    normal.run(poste.system(), out)
    assert "Niveau atteint : normal" in out.getvalue()


# --- les fonctions du poste réel ----------------------------------------------------------------------


def test_the_real_runner_gives_the_terminal_to_the_program_and_returns_its_code() -> None:
    assert setup._run_command(["true"]).returncode == 0
    assert setup._run_command(["false"]).returncode == 1
    assert setup._run_command(["printf", "a b"], capture=True).stdout == "a b"
    assert setup._run_command(["cat"], "contenu\n", capture=True).stdout == "contenu\n"
    captured = setup._run_command(["sh", "-c", "echo bruit >&2; echo sortie; exit 3"], capture=True)
    assert (captured.returncode, captured.stdout, captured.stderr) == (3, "sortie\n", "bruit\n")


def test_the_real_reads_say_none_for_what_is_absent(tmp_path: Path) -> None:
    assert normal._read_text(str(tmp_path / "absent")) is None
    assert normal._owner_uid(str(tmp_path / "absent")) is None
    assert normal._owner_uid(str(tmp_path)) == os.geteuid()
    assert not normal._is_mounted(str(tmp_path))


def test_the_listeners_of_a_port_are_the_accounts_that_listen_on_it() -> None:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        port = listener.getsockname()[1]
        assert normal._listener_uids(port) == [os.geteuid()]
    assert normal._listener_uids(port) == []


def test_the_real_system_is_built_with_the_operator_and_the_chromium_preference(tmp_path: Path) -> None:
    from mcp_server_diwall_browser import isolation

    host = isolation.production_host({})
    system = normal.production_system(host, {"PATH": "/usr/bin"}, setup.BROWSER_FAMILIES, tmp_path / "r.json", input, lambda: True, setup._which_with_sbin, setup._write_private_file, setup._run_command, lambda: 80)
    assert system.euid == os.geteuid() and system.operator
    assert system.which("sh")
    assert normal.BROWSER_PREFERENCE[0] == "chromium"
    assert set(i18n.LANGUAGES) == {"fr", "en", "de", "es", "zh"}


def test_a_program_stopped_by_the_interrupt_key_is_an_interruption_not_a_failed_step() -> None:
    with pytest.raises(KeyboardInterrupt):
        setup._run_command([sys.executable, "-c", "import os, signal; signal.signal(signal.SIGINT, signal.SIG_DFL); os.kill(os.getpid(), signal.SIGINT)"], capture=True)
    with pytest.raises(KeyboardInterrupt):
        setup._run_command(["sh", "-c", "exit 130"])
    assert setup._run_command(["sh", "-c", "exit 1"], capture=True).returncode == 1
