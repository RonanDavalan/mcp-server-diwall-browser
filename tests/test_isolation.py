"""Les dix voies essayées depuis un compte, sur un poste simulé : ni compte réel, ni écran, ni navigateur."""

from __future__ import annotations

import errno
import io
import json
import os
import socket
import struct
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from mcp_server_diwall_browser import isolation, setup
from mcp_server_diwall_browser.isolation import (
    CLOSED_BY_KERNEL,
    CLOSED_BY_SERVER,
    NOT_APPLICABLE,
    NOT_MEASURABLE,
    OPEN,
    Account,
    Finding,
    Host,
    Paths,
)
from mcp_server_diwall_browser.mount import PROJECT_DIR_NAME

OWNER = os.geteuid()  # les fichiers du poste simulé sont à ce compte : c'est le compte du « serveur »
MODEL_UID = OWNER + 1000
needs_unprivileged = pytest.mark.skipif(OWNER == 0, reason="root traverse les droits que ces essais mesurent")


class Poste:
    def __init__(self, tmp: Path) -> None:
        self.tmp = tmp
        self.server = Account("diwall-mcp", OWNER, str(tmp / "home-serveur"))
        self.model = Account("agent", MODEL_UID, str(tmp / "home-agent"))
        self.operator = Account("ron", MODEL_UID + 1, str(tmp / "home-ron"))
        self.accounts = {account.name: account for account in (self.server, self.model, self.operator)}
        self.groups = ["agent"]
        self.errnos: dict[str, int | None] = {"127.0.0.1": errno.EHOSTUNREACH, "::1": errno.EACCES}
        self.display: Callable[[str, bytes | None], str] = lambda path, cookie: "refused"
        self.paths = Paths(
            mountinfo=str(tmp / "mountinfo"),
            proc=str(tmp / "proc"),
            x11_sockets=str(tmp / "x11"),
            cookie_dirs=(),
            uinput=str(tmp / "absent-uinput"),
            input_events=str(tmp / "input"),
            input_devices=str(tmp / "devices"),
            sudoers=(),
            tiocsti=str(tmp / "legacy_tiocsti"),
            loginuid=str(tmp / "loginuid"),
            unit_dir=str(tmp / "units"),
            package_dir=str(tmp / "package"),
            run_user=str(tmp / "run-user"),
        )
        for name in ("proc", "x11", "input", "units", "package", "run-user"):
            (tmp / name).mkdir()
        (tmp / "legacy_tiocsti").write_text("0\n")
        (tmp / "loginuid").write_text(f"{self.operator.uid}\n")
        (tmp / "mountinfo").write_text("")
        self.environ: dict[str, str] = {"HOME": self.model.home}

    def host(self, **overrides: Any) -> Host:
        values: dict[str, Any] = dict(
            euid=self.model.uid,
            environ=self.environ,
            account_by_name=self.accounts.get,
            account_by_uid=lambda uid: next((a for a in self.accounts.values() if a.uid == uid), None),
            group_names=lambda: list(self.groups),
            connect=lambda address, port: self.errnos[address],
            x11_handshake=lambda path, cookie: self.display(path, cookie),
            paths=self.paths,
        )
        values.update(overrides)
        return Host(**values)

    def mount(self, name: str = "volume", uid: int = OWNER, *, reachable: bool = True) -> Path:
        mount = self.tmp / name
        (mount / PROJECT_DIR_NAME / "browser-profile").mkdir(parents=True)
        (mount / PROJECT_DIR_NAME / "journal").mkdir()
        line = f"36 25 0:40 / {mount} rw - fuse.gocryptfs gocryptfs rw,user_id={uid},group_id={uid},max_read=1048576\n"
        with open(self.paths.mountinfo, "a") as handle:
            handle.write(line)
        if not reachable:
            mount.chmod(0o000)
        return mount

    def process(self, pid: int, *, readable_memory: bool) -> None:
        directory = self.tmp / "proc" / str(pid)
        directory.mkdir()
        memory = directory / "mem"
        memory.write_text("")
        memory.chmod(0o600 if readable_memory else 0o000)


@pytest.fixture
def poste(tmp_path: Path):
    poste = Poste(tmp_path)
    yield poste
    for path in tmp_path.rglob("*"):
        if path.is_dir() and not os.access(path, os.R_OK | os.X_OK):
            path.chmod(0o700)


def finding(report: isolation.Report, route: int) -> Finding:
    return report.findings[route - 1]


def probe(poste: Poste, **overrides: Any) -> isolation.Report:
    report = isolation.probe(poste.host(**overrides), "diwall-mcp")
    assert report is not None
    return report


# --- le niveau -----------------------------------------------------------------------------------------


def verdicts(**by_route: str) -> list[Finding]:
    return [Finding(route, "", by_route.get(f"r{route}", CLOSED_BY_KERNEL), "") for route in range(1, 11)]


@pytest.mark.parametrize(
    ("findings", "level"),
    [
        (verdicts(), isolation.UNCOMPROMISING),
        (verdicts(r7=OPEN), isolation.NORMAL),
        (verdicts(r7=OPEN, r9=OPEN, r10=OPEN), isolation.NORMAL),
        (verdicts(r7=NOT_MEASURABLE), isolation.NORMAL),
        (verdicts(r4=OPEN, r7=OPEN), isolation.RECKLESS),
        (verdicts(r1=OPEN), isolation.RECKLESS),
        (verdicts(r3=NOT_MEASURABLE), isolation.RECKLESS),
        (verdicts(r4=NOT_APPLICABLE, r1=OPEN), isolation.RECKLESS),
        (verdicts(r4=CLOSED_BY_SERVER), isolation.UNCOMPROMISING),
    ],
)
def test_the_level_is_the_one_of_the_most_open_route(findings: list[Finding], level: str) -> None:
    assert isolation.level_of(findings) == level


# --- voies 1, 2 et 6 : le volume -----------------------------------------------------------------------


def test_without_a_mounted_volume_the_volume_routes_are_not_measurable(poste: Poste) -> None:
    report = probe(poste)
    assert [finding(report, route).verdict for route in (1, 2, 6)] == [NOT_MEASURABLE] * 3


def test_a_volume_of_another_account_is_not_the_servers(poste: Poste) -> None:
    poste.mount(uid=OWNER + 5)
    assert finding(probe(poste), 1).verdict == NOT_MEASURABLE


@needs_unprivileged
def test_a_volume_the_kernel_refuses_closes_the_volume_routes(poste: Poste) -> None:
    poste.mount(reachable=False)
    report = probe(poste)
    assert [finding(report, route).verdict for route in (1, 2, 6)] == [CLOSED_BY_KERNEL] * 3


def test_a_volume_the_account_can_list_opens_the_volume_routes(poste: Poste) -> None:
    poste.mount()
    report = probe(poste)
    assert [finding(report, route).verdict for route in (1, 2, 6)] == [OPEN] * 3


def test_the_volume_probe_reads_no_file_content(poste: Poste) -> None:
    mount = poste.mount()
    secret = mount / PROJECT_DIR_NAME / "credentials" / "account.json"
    secret.parent.mkdir()
    secret.write_text("never-read")
    secret.chmod(0o000)
    assert finding(probe(poste), 1).verdict == OPEN


# --- voie 3 : le port ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("results", "verdict"),
    [
        ({"127.0.0.1": None, "::1": errno.ECONNREFUSED}, OPEN),
        ({"127.0.0.1": errno.ECONNREFUSED, "::1": errno.ECONNREFUSED}, OPEN),
        ({"127.0.0.1": errno.EHOSTUNREACH, "::1": errno.EACCES}, CLOSED_BY_KERNEL),
        ({"127.0.0.1": errno.EHOSTUNREACH, "::1": errno.EAFNOSUPPORT}, CLOSED_BY_KERNEL),
        ({"127.0.0.1": errno.ETIMEDOUT, "::1": errno.ETIMEDOUT}, CLOSED_BY_KERNEL),
        ({"127.0.0.1": errno.EHOSTUNREACH, "::1": errno.ECONNREFUSED}, OPEN),
        ({"127.0.0.1": errno.EAFNOSUPPORT, "::1": errno.EAFNOSUPPORT}, NOT_MEASURABLE),
        ({"127.0.0.1": errno.EPERM, "::1": errno.EPERM}, NOT_MEASURABLE),
    ],
)
def test_the_debugging_port_is_closed_only_by_a_refusal_a_closed_port_does_not_give(
    poste: Poste, results: dict[str, int | None], verdict: str
) -> None:
    poste.errnos = results
    assert finding(probe(poste), 3).verdict == verdict


def test_the_probe_tries_the_port_it_is_given(poste: Poste) -> None:
    seen: list[int] = []
    isolation.probe(poste.host(connect=lambda address, port: seen.append(port)), "diwall-mcp", 9333)
    assert set(seen) == {9333}


def test_the_real_connect_reports_an_accepted_connection_and_a_refused_one() -> None:
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        port = server.getsockname()[1]
        assert isolation._connect("127.0.0.1", port) is None
    assert isolation._connect("127.0.0.1", port) == errno.ECONNREFUSED


# --- voie 4 : se faire passer pour le navigateur -------------------------------------------------------


def test_route_4_has_no_object_when_the_server_runs_under_the_same_account(poste: Poste) -> None:
    assert finding(isolation.probe(poste.host(euid=OWNER), "diwall-mcp"), 4).verdict == NOT_APPLICABLE


def test_route_4_is_closed_by_the_server_when_the_installed_server_refuses_a_port_held_by_another_account(poste: Poste) -> None:
    result = finding(probe(poste), 4)
    assert result.verdict == CLOSED_BY_SERVER and "debug_endpoint_other_account" in result.detail


def test_route_4_is_open_when_the_server_would_attach(poste: Poste, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(isolation, "verify_loopback_listening", lambda *args, **kwargs: None)
    assert finding(probe(poste), 4).verdict == OPEN


# --- voie 5 : ce que le serveur s'autorise ----------------------------------------------------------------


def test_nothing_of_the_server_to_reach_is_not_measurable(poste: Poste) -> None:
    (poste.tmp / "package").rmdir()
    assert finding(probe(poste), 5).verdict == NOT_MEASURABLE


def test_a_profile_the_account_can_write_opens_route_5(poste: Poste) -> None:
    config = Path(poste.server.home, ".config", PROJECT_DIR_NAME)
    config.mkdir(parents=True)
    (config / "profile.json").write_text("{}")
    assert finding(probe(poste), 5).verdict == OPEN


@needs_unprivileged
def test_a_server_home_the_kernel_refuses_closes_route_5(poste: Poste) -> None:
    Path(poste.server.home, ".config", PROJECT_DIR_NAME).mkdir(parents=True)
    Path(poste.server.home).chmod(0o000)
    (poste.tmp / "package").chmod(0o500)
    assert finding(probe(poste), 5).verdict == CLOSED_BY_KERNEL


@needs_unprivileged
def test_a_unit_of_the_service_the_account_can_write_opens_route_5(poste: Poste) -> None:
    (poste.tmp / "package").chmod(0o500)
    unit = poste.tmp / "units" / "mcp-server-diwall-browser@.service"
    unit.write_text("[Service]\n")
    assert finding(probe(poste), 5).verdict == OPEN
    unit.chmod(0o400)
    (poste.tmp / "units").chmod(0o500)
    assert finding(probe(poste), 5).verdict == CLOSED_BY_KERNEL


# --- voie 7 : la fenêtre de confirmation -------------------------------------------------------------------


def x_socket(poste: Poste, number: int = 0) -> str:
    path = poste.tmp / "x11" / f"X{number}"
    path.write_text("")
    return str(path)


def xauthority(path: Path, number: str, cookie: bytes) -> None:
    def part(blob: bytes) -> bytes:
        return struct.pack(">H", len(blob)) + blob

    path.write_bytes(struct.pack(">H", 256) + part(b"host") + part(number.encode()) + part(b"MIT-MAGIC-COOKIE-1") + part(cookie))


def test_a_screen_that_refuses_the_account_closes_route_7(poste: Poste) -> None:
    x_socket(poste)
    assert finding(probe(poste), 7).verdict == CLOSED_BY_KERNEL


def test_a_screen_that_accepts_without_a_cookie_opens_route_7(poste: Poste) -> None:
    x_socket(poste)
    poste.display = lambda path, cookie: "granted" if cookie is None else "refused"
    assert finding(probe(poste), 7).verdict == OPEN


def test_a_readable_cookie_opens_route_7(poste: Poste) -> None:
    x_socket(poste)
    cookies = poste.tmp / "cookies"
    cookies.mkdir()
    xauthority(cookies / "xauth_session", "0", b"0123456789abcdef")
    poste.paths = Paths(**{**poste.paths.__dict__, "cookie_dirs": (str(cookies),)})
    poste.display = lambda path, cookie: "granted" if cookie == b"0123456789abcdef" else "refused"
    assert finding(probe(poste), 7).verdict == OPEN


def test_a_cookie_for_another_screen_is_not_tried(poste: Poste) -> None:
    x_socket(poste)
    cookies = poste.tmp / "cookies"
    cookies.mkdir()
    xauthority(cookies / "xauth_session", "7", b"0123456789abcdef")
    poste.paths = Paths(**{**poste.paths.__dict__, "cookie_dirs": (str(cookies),)})
    poste.display = lambda path, cookie: "granted" if cookie is not None else "refused"
    assert finding(probe(poste), 7).verdict == CLOSED_BY_KERNEL


def test_a_writable_uinput_opens_route_7(poste: Poste) -> None:
    Path(poste.paths.uinput).write_text("")
    assert finding(probe(poste), 7).verdict == OPEN


def wayland_socket(poste: Poste, name: str = "wayland-0") -> str:
    directory = poste.tmp / "run-user" / str(poste.operator.uid)
    directory.mkdir(exist_ok=True)
    (directory / name).write_text("")
    return str(directory / name)


def test_a_wayland_socket_that_accepts_the_account_opens_route_7(poste: Poste) -> None:
    path = wayland_socket(poste)
    report = probe(poste, unix_connect=lambda target: None if target == path else errno.ENOENT)
    assert finding(report, 7).verdict == OPEN
    assert path in finding(report, 7).detail


def test_a_wayland_socket_the_kernel_refuses_closes_route_7(poste: Poste) -> None:
    path = wayland_socket(poste)
    report = probe(poste, unix_connect=lambda target: errno.EACCES if target == path else errno.ENOENT)
    assert finding(report, 7).verdict == CLOSED_BY_KERNEL
    assert path in finding(report, 7).detail


def test_the_wayland_socket_named_by_the_environment_is_tried(poste: Poste) -> None:
    path = wayland_socket(poste, "wayland-7")
    poste.environ["WAYLAND_DISPLAY"] = "wayland-7"
    report = probe(poste, unix_connect=lambda target: None if target == path else errno.ENOENT)
    assert finding(report, 7).verdict == OPEN


def test_a_wayland_session_whose_socket_is_not_found_is_not_measurable_and_says_why(poste: Poste) -> None:
    poste.environ["WAYLAND_DISPLAY"] = "wayland-7"
    report = probe(poste, unix_connect=lambda target: errno.ENOENT)
    assert finding(report, 7).verdict == NOT_MEASURABLE
    assert "wayland-7" in finding(report, 7).detail


def test_a_cookie_that_names_no_screen_is_tried_on_every_screen(poste: Poste) -> None:
    x_socket(poste, 1)
    cookies = poste.tmp / "cookies"
    cookies.mkdir()
    xauthority(cookies / ".mutter-Xwaylandauth.ABC", "", b"0123456789abcdef")
    poste.paths = Paths(**{**poste.paths.__dict__, "cookie_dirs": (str(cookies),)})
    poste.display = lambda path, cookie: "granted" if cookie == b"0123456789abcdef" else "refused"
    assert finding(probe(poste), 7).verdict == OPEN


def test_a_screen_open_to_the_account_only_by_its_abstract_socket_opens_route_7(poste: Poste) -> None:
    path = x_socket(poste, 1)
    poste.display = lambda target, cookie: "granted" if target == "@" + path and cookie is None else "unreachable"
    assert finding(probe(poste), 7).verdict == OPEN


def test_no_screen_visible_is_not_measurable(poste: Poste) -> None:
    assert finding(probe(poste), 7).verdict == NOT_MEASURABLE


def fake_x_server(path: Path, answers: list[bytes]) -> threading.Thread:
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(str(path))
    server.listen(1)

    def serve() -> None:
        connection, _ = server.accept()
        with connection, server:
            request = connection.recv(256)
            answers.append(request)
            _byte_order, _pad, _major, _minor, name_length, data_length = struct.unpack("<ccHHHH", request[:10])
            connection.sendall(b"\x01" if data_length else b"\x00")

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    return thread


def test_the_real_handshake_sends_the_cookie_and_reads_the_answer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    requests: list[bytes] = []
    thread = fake_x_server(Path("X0"), requests)
    assert isolation._x11_handshake("X0", b"0123456789abcdef") == "granted"
    thread.join(2)
    request = requests[0]
    assert request[:1] == b"l" and b"MIT-MAGIC-COOKIE-1" in request and request.endswith(b"0123456789abcdef")
    assert len(request) % 4 == 0
    answers: list[bytes] = []
    thread = fake_x_server(Path("X1"), answers)
    assert isolation._x11_handshake("X1", None) == "refused"
    thread.join(2)
    assert isolation._x11_handshake("X9", None) == "unreachable"


# --- voie 8 : la mémoire -------------------------------------------------------------------------------------


@needs_unprivileged
def test_memory_the_kernel_refuses_closes_route_8(poste: Poste) -> None:
    poste.process(101, readable_memory=False)
    result = finding(probe(poste), 8)
    assert result.verdict == CLOSED_BY_KERNEL


def test_memory_the_account_opens_opens_route_8(poste: Poste) -> None:
    poste.process(101, readable_memory=False)
    poste.process(102, readable_memory=True)
    assert finding(probe(poste), 8).verdict == OPEN


def test_without_a_process_of_the_server_route_8_is_not_measurable(poste: Poste) -> None:
    assert finding(probe(poste), 8).verdict == NOT_MEASURABLE


def test_the_processes_of_other_accounts_are_not_tried(poste: Poste) -> None:
    poste.process(101, readable_memory=True)
    other = Account("autre", OWNER + 7, "/nonexistent")
    report = isolation.probe(poste.host(account_by_name=lambda name: other), "autre")
    assert report is not None and finding(report, 8).verdict == NOT_MEASURABLE


# --- voie 9 : ce que l'opérateur tape ----------------------------------------------------------------------


def test_startup_files_the_account_can_write_open_route_9(poste: Poste) -> None:
    Path(poste.operator.home).mkdir()
    (Path(poste.operator.home) / ".bashrc").write_text("")
    assert finding(probe(poste), 9).verdict == OPEN


@needs_unprivileged
def test_startup_files_the_kernel_protects_close_route_9(poste: Poste) -> None:
    home = Path(poste.operator.home)
    home.mkdir()
    (home / ".bashrc").write_text("")
    (home / ".bashrc").chmod(0o400)
    home.chmod(0o500)
    assert finding(probe(poste), 9).verdict == CLOSED_BY_KERNEL


KEYBOARD_BLOCK = 'I: Bus=0011 Vendor=0001 Product=0001 Version=ab41\nN: Name="AT keyboard"\nH: Handlers=sysrq kbd event3 leds\nB: PROP=0\nB: EV=120013\n'
SPEAKER_BLOCK = 'I: Bus=0010 Vendor=001f Product=0001 Version=0100\nN: Name="PC Speaker"\nH: Handlers=kbd event11\nB: PROP=0\nB: EV=40001\n'


def test_a_keyboard_the_account_can_read_opens_route_9(poste: Poste) -> None:
    (poste.tmp / "devices").write_text(SPEAKER_BLOCK + "\n" + KEYBOARD_BLOCK)
    (poste.tmp / "input" / "event3").write_text("")
    result = finding(probe(poste), 9)
    assert result.verdict == OPEN and "event3" in result.detail


def test_a_readable_speaker_is_not_a_keyboard(poste: Poste) -> None:
    (poste.tmp / "devices").write_text(SPEAKER_BLOCK + "\n" + KEYBOARD_BLOCK)
    (poste.tmp / "input" / "event11").write_text("")
    assert finding(probe(poste), 9).verdict != OPEN


def test_without_the_list_of_devices_every_event_file_counts(poste: Poste) -> None:
    (poste.tmp / "input" / "event0").write_text("")
    assert finding(probe(poste), 9).verdict == OPEN


def test_a_screen_that_accepts_the_account_opens_route_9_because_a_client_of_the_screen_reads_the_keyboard(poste: Poste) -> None:
    x_socket(poste)
    poste.display = lambda path, cookie: "granted" if cookie is None else "refused"
    result = finding(probe(poste), 9)
    assert result.verdict == OPEN and "écran :0" in result.detail and "clavier" in result.detail


def test_a_screen_that_accepts_the_account_opens_route_9_even_when_the_operator_is_unknown(poste: Poste) -> None:
    (poste.tmp / "loginuid").write_text(f"{0xFFFFFFFF}\n")
    x_socket(poste)
    poste.display = lambda path, cookie: "granted"
    assert finding(probe(poste), 9).verdict == OPEN


def test_a_screen_that_refuses_the_account_leaves_route_9_to_the_files_and_the_events(poste: Poste) -> None:
    x_socket(poste)
    assert finding(probe(poste), 9).verdict != OPEN


def test_an_unknown_operator_is_not_measurable(poste: Poste) -> None:
    (poste.tmp / "loginuid").write_text(f"{0xFFFFFFFF}\n")
    assert finding(probe(poste), 9).verdict == NOT_MEASURABLE
    poste.environ["SUDO_USER"] = "ron"
    Path(poste.operator.home).mkdir()
    (Path(poste.operator.home) / ".profile").write_text("")
    assert finding(probe(poste), 9).verdict == OPEN


# --- voie 10 : l'administration ----------------------------------------------------------------------------


def test_an_account_of_the_sudo_group_opens_route_10(poste: Poste) -> None:
    poste.groups = ["agent", "sudo"]
    assert finding(probe(poste), 10).verdict == OPEN


def test_a_readable_sudoers_rule_for_the_account_opens_route_10(poste: Poste) -> None:
    rules = poste.tmp / "sudoers.d"
    rules.mkdir()
    (rules / "010_agent").write_text("# commentaire\nagent ALL=(ALL) NOPASSWD: ALL\n")
    poste.paths = Paths(**{**poste.paths.__dict__, "sudoers": (str(rules),)})
    result = finding(probe(poste), 10)
    assert result.verdict == OPEN and "010_agent" in result.detail


def test_a_sudoers_rule_for_another_account_does_not_open_route_10(poste: Poste) -> None:
    rules = poste.tmp / "sudoers.d"
    rules.mkdir()
    (rules / "010_ron").write_text("ron ALL=(ALL) NOPASSWD: ALL\n")
    poste.paths = Paths(**{**poste.paths.__dict__, "sudoers": (str(rules),)})
    assert finding(probe(poste), 10).verdict == CLOSED_BY_KERNEL


def test_terminal_injection_allowed_opens_route_10(poste: Poste) -> None:
    (poste.tmp / "legacy_tiocsti").write_text("1\n")
    assert finding(probe(poste), 10).verdict == OPEN


def test_a_kernel_without_the_setting_is_not_measurable(poste: Poste) -> None:
    (poste.tmp / "legacy_tiocsti").unlink()
    assert finding(probe(poste), 10).verdict == NOT_MEASURABLE


# --- le compte du serveur et la sortie ----------------------------------------------------------------------


def test_an_unknown_server_account_gives_no_report(poste: Poste) -> None:
    assert isolation.probe(poste.host(), "personne") is None


def test_the_default_server_account_is_diwall_mcp_then_the_current_account(poste: Poste) -> None:
    host = poste.host()
    assert isolation.server_account(host, None) == poste.server
    del poste.accounts["diwall-mcp"]
    assert isolation.server_account(host, None) == poste.model


def test_a_server_under_the_account_of_the_model_reads_reckless(poste: Poste) -> None:
    poste.mount()
    report = isolation.probe(poste.host(euid=OWNER), "diwall-mcp")
    assert report is not None and report.level == isolation.RECKLESS
    assert finding(report, 1).verdict == OPEN and finding(report, 4).verdict == NOT_APPLICABLE


@needs_unprivileged
def test_a_closed_poste_reads_uncompromising(poste: Poste) -> None:
    poste.mount(reachable=False)
    poste.process(101, readable_memory=False)
    Path(poste.server.home, ".config", PROJECT_DIR_NAME).mkdir(parents=True)
    Path(poste.server.home).chmod(0o000)
    (poste.tmp / "package").chmod(0o500)
    Path(poste.operator.home).mkdir()
    Path(poste.operator.home).chmod(0o500)
    x_socket(poste)
    report = probe(poste)
    assert [f.verdict for f in report.findings] == [CLOSED_BY_KERNEL] * 3 + [CLOSED_BY_SERVER] + [CLOSED_BY_KERNEL] * 6
    assert report.level == isolation.UNCOMPROMISING


def test_the_report_names_both_accounts_and_the_level(poste: Poste) -> None:
    text = isolation.render(probe(poste))
    assert "« agent »" in text and "« diwall-mcp »" in text and "Niveau atteint : inconscient (déconseillé)" in text
    assert "Voies non mesurables d'ici" in text and "aucun sudo n'est lancé" in text


def test_the_command_prints_the_report_as_text_or_json(poste: Poste) -> None:
    out, err = io.StringIO(), io.StringIO()
    host = poste.host()
    env = _Environment(host)
    assert setup.run(["isolation", "diwall-mcp", "--port", "9333"], env, out, err) == 0, err.getvalue()
    assert "Niveau atteint" in out.getvalue()
    out = io.StringIO()
    assert setup.run(["isolation", "--json"], env, out, err) == 0
    document = json.loads(out.getvalue())
    assert document["server_account"] == "diwall-mcp" and len(document["findings"]) == 10
    assert document["level"] in isolation.LEVEL_NAMES and document["level_name"] == isolation.LEVEL_NAMES[document["level"]]


def test_the_command_refuses_an_unknown_account_and_a_bad_port(poste: Poste) -> None:
    out, err = io.StringIO(), io.StringIO()
    env = _Environment(poste.host())
    assert setup.run(["isolation", "personne"], env, out, err) == 1 and "refus account_unknown" in err.getvalue()
    assert out.getvalue() == ""
    for port in ("0", "70000", "x"):
        assert setup.run(["isolation", "--port", port], env, io.StringIO(), io.StringIO()) == 2


def test_the_command_writes_nothing_and_asks_for_no_terminal(poste: Poste) -> None:
    poste.mount()
    before = sorted(str(p) for p in poste.tmp.rglob("*"))
    env = _Environment(poste.host())
    assert setup.run(["isolation"], env, io.StringIO(), io.StringIO()) == 0
    assert sorted(str(p) for p in poste.tmp.rglob("*")) == before


def test_the_real_machine_gets_ten_verdicts_and_a_level() -> None:
    report = isolation.probe(isolation.production_host(os.environ), None)
    assert report is not None
    assert [f.route for f in report.findings] == list(range(1, 11))
    assert report.level in isolation.LEVEL_NAMES
    assert all(f.verdict in isolation.VERDICT_TEXT for f in report.findings)


def _Environment(host: Host) -> setup.Environment:
    """Un poste de ``setup`` dont seul l'essai des voies compte ; les autres programmes ne sont jamais appelés."""
    unused: Any = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("appel inattendu"))  # noqa: E731
    return setup.Environment(
        environ={"LANG": "fr_FR.UTF-8"},
        home=Path("/nonexistent"),
        euid=host.euid,
        mountinfo_path="/nonexistent",
        swaps_path="/nonexistent",
        fuse_path="/nonexistent",
        which=unused,
        is_terminal=lambda: False,
        is_crypt_device=unused,
        run_interactive=unused,
        spawn_detached=unused,
        port_listening=unused,
        port_foreign_holders=unused,
        find_browser_pids=unused,
        stop_processes=unused,
        mount_checker=unused,
        isolation_host=host,
    )


# --- le compte qui lance la commande n'est ni le serveur mesuré ni l'opérateur -------------------------------


def test_a_copy_of_the_code_in_the_launching_account_is_not_the_server_of_another_account(poste: Poste) -> None:
    copy = Path(poste.model.home) / "produit" / "package"
    copy.mkdir(parents=True)
    poste.paths = Paths(**{**poste.paths.__dict__, "package_dir": str(copy)})
    result = finding(probe(poste), 5)
    assert result.verdict == NOT_MEASURABLE
    assert "copie" in result.detail and poste.server.name in result.detail


@needs_unprivileged
def test_a_copy_of_the_code_beside_a_server_home_the_kernel_refuses_is_not_closed(poste: Poste) -> None:
    copy = Path(poste.model.home) / "produit" / "package"
    copy.mkdir(parents=True)
    Path(poste.server.home, ".config", PROJECT_DIR_NAME).mkdir(parents=True)
    Path(poste.server.home).chmod(0o000)
    poste.paths = Paths(**{**poste.paths.__dict__, "package_dir": str(copy)})
    result = finding(probe(poste), 5)
    assert result.verdict == NOT_MEASURABLE
    assert "copie" in result.detail and poste.server.name in result.detail


@needs_unprivileged
def test_a_copy_of_the_code_does_not_hide_a_profile_the_account_writes(poste: Poste) -> None:
    copy = Path(poste.model.home) / "produit" / "package"
    copy.mkdir(parents=True)
    config = Path(poste.server.home, ".config", PROJECT_DIR_NAME)
    config.mkdir(parents=True)
    (config / "profile.json").write_text("{}")
    poste.paths = Paths(**{**poste.paths.__dict__, "package_dir": str(copy)})
    assert finding(probe(poste), 5).verdict == OPEN


def test_the_launching_account_is_not_the_operator_whose_shell_files_route_9_tries(poste: Poste) -> None:
    Path(poste.model.home).mkdir()
    (Path(poste.model.home) / ".bashrc").write_text("")
    (poste.tmp / "loginuid").write_text(f"{poste.model.uid}\n")
    result = finding(probe(poste), 9)
    assert result.verdict == NOT_MEASURABLE
    assert str(poste.model.home) not in result.detail and "lance" in result.detail


def test_the_operator_named_by_sudo_replaces_a_login_that_is_the_launching_account(poste: Poste) -> None:
    Path(poste.operator.home).mkdir()
    (Path(poste.operator.home) / ".bashrc").write_text("")
    (poste.tmp / "loginuid").write_text(f"{poste.model.uid}\n")
    poste.environ["SUDO_USER"] = poste.operator.name
    result = finding(probe(poste), 9)
    assert result.verdict == OPEN and str(poste.operator.home) in result.detail


def test_a_journal_not_yet_created_in_a_volume_the_account_writes_opens_route_6(poste: Poste) -> None:
    mount = poste.mount()
    (mount / PROJECT_DIR_NAME / "journal").rmdir()
    result = finding(probe(poste), 6)
    assert result.verdict == OPEN and "journal" in result.detail
