"""L'assistant de premier lancement, sur un poste simulé : tables de montage, gestionnaire de paquets, terminal et programmes."""

from __future__ import annotations

import io
import json
import os
import shutil
import time
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import pytest
from conftest import ROOT_LINE, mountinfo_line

from mcp_server_diwall_browser import mount as mount_module
from mcp_server_diwall_browser.browser import account_name
from mcp_server_diwall_browser import i18n, isolation, operator_profile, setup
from mcp_server_diwall_browser.mount import PROJECT_DIR_NAME, MountChecker, MountState

SESSION_DIR = "mcp-server-diwall-browser-session"
MOUNT_DEV, OTHER_DEV = 200, 300
PASSWORD_OPTIONS = ("-passfile", "-extpass", "-p", "-password")
CPU_X86_WITH_AES = "processor\t: 0\nmodel name\t: Test\nflags\t\t: fpu vme sse2 aes avx2\n"
CPU_ARM_WITH_AES = "processor\t: 0\nFeatures\t: fp asimd evtstrm aes pmull sha1 sha2 crc32\n"
CPU_RASPBERRY_PI_4 = "processor\t: 0\nBogoMIPS\t: 108.00\nFeatures\t: fp asimd evtstrm crc32 cpuid\nCPU part\t: 0xd08\n"


@dataclass
class Poste:
    """Un poste simulé : ce que la commande lit de lui et les programmes qu'il lance, rejoués par des fonctions."""

    tmp: Path
    home: Path = field(init=False)
    runtime: Path = field(init=False)
    mountinfo: Path = field(init=False)
    swaps: Path = field(init=False)
    fuse: Path = field(init=False)
    cpuinfo: Path = field(init=False)
    terminal: bool = True
    programs: dict[str, str] = field(default_factory=dict)
    euid: int = field(default_factory=os.geteuid)
    mounts: dict[str, str] = field(default_factory=dict)
    other_lines: list[str] = field(default_factory=list)
    calls: list[list[str]] = field(default_factory=list)
    events: list[str] = field(default_factory=list)
    spawned: list[list[str]] = field(default_factory=list)
    listening: set[int] = field(default_factory=set)
    foreign_holders: dict[int, list[int]] = field(default_factory=dict)
    browsers: dict[int, list[str]] = field(default_factory=dict)
    refuse_mount: bool = False
    busy: bool = False
    browser_stays: bool = False
    updaters: dict[int, list[str]] = field(default_factory=dict)
    updater_follows_browser: bool = False
    updater_stays: bool = False
    runtime_type: str = "tmpfs"
    waited: list[tuple[int, float]] = field(default_factory=list)
    port_opens: bool = True
    reserved_account: bool = False

    def __post_init__(self) -> None:
        self.home = self.tmp / "home"
        self.runtime = self.tmp / "run"
        self.mountinfo = self.tmp / "mountinfo"
        self.swaps = self.tmp / "swaps"
        self.fuse = self.tmp / "fuse"
        self.cpuinfo = self.tmp / "cpuinfo"
        self.cpuinfo.write_text(CPU_X86_WITH_AES)
        self.home.mkdir()
        self.runtime.mkdir(mode=0o700)
        self.fuse.write_text("")
        self.swaps.write_text("Filename\t\t\t\tType\t\tSize\t\tUsed\t\tPriority\n")
        self.programs = {name: f"/usr/bin/{name}" for name in ("gocryptfs", "fusermount3", "apt-get", "google-chrome", "zenity")}
        self.write_mountinfo()

    # --- ce que la commande lit ------------------------------------------------------------------

    def write_mountinfo(self) -> None:
        lines = [ROOT_LINE, f"30 22 0:40 / {os.path.realpath(self.runtime)} rw - {self.runtime_type} tmpfs rw"]
        lines += [mountinfo_line(point, kind) for point, kind in self.mounts.items()]
        lines += self.other_lines
        self.mountinfo.write_text("\n".join(lines) + "\n")

    def stat(self, path: str) -> os.stat_result:
        real = os.path.realpath(path)
        fields = list(os.stat(real))
        under = any(real == point or real.startswith(point + os.sep) for point in self.mounts)
        fields[2] = MOUNT_DEV if under else OTHER_DEV
        return os.stat_result(fields)

    def environment(self, **overrides: Any) -> setup.Environment:
        environ = {"HOME": str(self.home), "XDG_CONFIG_HOME": str(self.tmp / "config"), "XDG_RUNTIME_DIR": str(self.runtime), "DISPLAY": ":0", "LANG": "fr_FR.UTF-8"}
        values = dict(
            environ=environ,
            home=self.home,
            euid=self.euid,
            mountinfo_path=str(self.mountinfo),
            swaps_path=str(self.swaps),
            fuse_path=str(self.fuse),
            cpuinfo_path=str(self.cpuinfo),
            which=lambda name: self.programs.get(name),
            is_terminal=lambda: self.terminal,
            is_crypt_device=lambda source: os.path.basename(source).startswith("luks-"),
            run_interactive=self.run_interactive,
            spawn_detached=self.spawn_detached,
            port_listening=lambda port: port in self.listening,
            wait_for_port=self.wait_for_port,
            port_foreign_holders=lambda port: list(self.foreign_holders.get(port, [])),
            find_browser_pids=self.find_browser_pids,
            find_updater_pids=self.find_updater_pids,
            stop_processes=self.stop_processes,
            mount_checker=MountChecker(mountinfo_path=str(self.mountinfo), euid=self.euid, stat_fn=self.stat),
            isolation_host=replace(isolation.production_host(os.environ), account_by_name=self.account_by_name),
        )
        values.update(overrides)
        return setup.Environment(**values)

    def account_by_name(self, name: str) -> isolation.Account | None:
        if name == isolation.DEFAULT_SERVER_ACCOUNT and self.reserved_account:
            return isolation.Account(name, 990, f"/var/lib/{name}")
        return None

    # --- ce que les programmes font ---------------------------------------------------------------

    def run_interactive(self, argv: Sequence[str]) -> int:
        argv = list(argv)
        self.calls.append(argv)
        if argv[0] == "gocryptfs" and argv[1] == "-init":
            crypt = Path(argv[-1])
            crypt.mkdir(mode=0o700, exist_ok=True)
            (crypt / "gocryptfs.conf").write_text("{}")
            return 0
        if argv[0] == "gocryptfs":
            if self.refuse_mount:
                return 1
            self.mounts[os.path.realpath(argv[-1])] = "fuse.gocryptfs"
            self.write_mountinfo()
            return 0
        if argv[0] == "fusermount3":
            self.events.append("fusermount3")
            if self.busy:
                return 1
            point = os.path.realpath(argv[-1])
            self.mounts.pop(point, None)
            self.write_mountinfo()
            for entry in Path(point).iterdir():
                shutil.rmtree(entry) if entry.is_dir() else entry.unlink()
            return 0
        raise AssertionError(f"programme inattendu : {argv}")

    def spawn_detached(self, argv: Sequence[str]) -> int:
        self.spawned.append(list(argv))
        pid = 4000 + len(self.spawned)
        self.browsers[pid] = list(argv)
        return pid

    def wait_for_port(self, port: int, seconds: float) -> bool:
        """Le navigateur lancé ouvre son port, ou ne l'ouvre pas (la fenêtre d'un premier lancement l'attend) ; le délai demandé est gardé."""
        self.waited.append((port, seconds))
        if self.port_opens:
            self.listening.add(port)
        return port in self.listening

    def find_browser_pids(self, profile_dir: str) -> list[int]:
        return [pid for pid, argv in self.browsers.items() if f"--user-data-dir={profile_dir}" in argv]

    def find_updater_pids(self, profile_dir: str) -> list[int]:
        return [pid for pid, argv in self.updaters.items() if f"--user-data-dir={profile_dir}/Default" in argv]

    def stop_processes(self, pids: list[int], timeout_s: float) -> bool:
        if any(pid in self.updaters for pid in pids):
            self.events.append("stop_updater")
            if self.updater_stays:
                return False
            for pid in pids:
                self.updaters.pop(pid, None)
            return True
        self.events.append("stop_browser")
        if self.browser_stays:
            return False
        for pid in pids:
            argv = self.browsers.pop(pid, None)
            if argv is not None and self.updater_follows_browser:
                profile_dir = next(a.partition("=")[2] for a in argv if a.startswith("--user-data-dir="))
                self.updaters[9000 + pid] = ["opera_autoupdate", f"--user-data-dir={profile_dir}/Default"]
        return True


@pytest.fixture
def poste(tmp_path: Path) -> Poste:
    return Poste(tmp_path)


def play(poste: Poste, *argv: str, **overrides: Any) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = setup.run(list(argv), poste.environment(**overrides), out, err)
    return code, out.getvalue(), err.getvalue()


def tree(root: Path) -> list[str]:
    return sorted(os.path.relpath(os.path.join(base, name), root) for base, dirs, files in os.walk(root) for name in dirs + files)


def profile_path(poste: Poste) -> Path:
    return poste.tmp / "config" / PROJECT_DIR_NAME / "profile.json"


def load(poste: Poste) -> operator_profile.Profile:
    return operator_profile.load_profile({operator_profile.ENV_VAR: str(profile_path(poste))})


def report_of(poste: Poste, **overrides: Any) -> dict[str, Any]:
    code, out, _err = play(poste, "check", "--json", **overrides)
    assert code == 0
    return json.loads(out)


def mounted_profile(poste: Poste) -> Path:
    """Un profil dont le volume est déjà ouvert, comme après `create`."""
    code, _out, err = play(poste, "create", "--crypt-dir", str(poste.tmp / "Main.enc"), "--mount-dir", str(poste.tmp / "Main"))
    assert code == 0, err
    return poste.tmp / "Main"


def mounted_profile_in_place(poste: Poste) -> Path:
    """Un profil déjà en place, comme la 0.0.2 l'écrivait : sans aucune des valeurs libres d'un profil neuf."""
    mount_dir = mounted_profile(poste)
    document = json.loads(profile_path(poste).read_text())
    for key in setup.NEW_PROFILE_SETTINGS:
        del document[key]
    document["origin_policy"] = "strict"
    profile_path(poste).write_text(json.dumps(document, indent=2) + "\n")
    return mount_dir


# --- check ---------------------------------------------------------------------------------------


def test_check_reads_the_machine_and_writes_nothing(poste: Poste) -> None:
    before = tree(poste.tmp)
    report = report_of(poste)
    assert tree(poste.tmp) == before
    assert poste.calls == [] and poste.spawned == []
    assert report["profile"]["state"] == "absent"
    assert report["volume"] is None
    assert report["fuse"] == {"device_present": True}
    assert report["terminal"] == {"interactive": True}
    assert report["swap"]["present"] is False
    assert report["confirmation_window"] == {"tool": "zenity"}
    assert report["browser"]["installed"] == ["google-chrome"]
    [row] = [row for row in report["mechanisms"] if row["supported_by_server"]]
    assert (row["mechanism"], row["platform"], row["available_here"], row["how_to_obtain"]) == ("gocryptfs", "linux", True, None)
    assert "create --temporary" in report["next_step"]["command"]


def test_check_without_a_terminal_gives_the_whole_report_and_creates_nothing(poste: Poste) -> None:
    poste.terminal = False
    before = tree(poste.tmp)
    code, out, err = play(poste, "check", "--json")
    assert code == 0 and err == ""
    report = json.loads(out)
    assert out.endswith("\n") and out.count("\n") == 1
    assert report["terminal"] == {"interactive": False}
    assert report["mechanisms"] and report["next_step"]["command"]
    assert tree(poste.tmp) == before and poste.calls == []


def test_check_in_text_names_the_next_step_and_the_swap_without_inventing_its_encryption(poste: Poste) -> None:
    poste.swaps.write_text("Filename Type Size Used Priority\n/dev/sda3 partition 8388604 0 -2\n")
    code, out, _err = play(poste, "check")
    assert code == 0
    assert "espace d'échange" in out and "non déterminé" in out
    assert "mcp-server-diwall-browser-setup create --temporary" in out
    assert str(poste.home) not in out and "~/" in out


def test_check_in_text_says_so_when_there_is_no_swap_area(poste: Poste) -> None:
    code, out, _err = play(poste, "check")
    assert code == 0
    assert "- espace d'échange : absent" in out.splitlines()
    assert "non déterminé" not in out


def test_check_in_text_gives_the_swap_area_on_one_line_whether_present_or_absent(poste: Poste) -> None:
    _code, absent, _err = play(poste, "check")
    poste.swaps.write_text("Filename Type Size Used Priority\n/dev/sda3 partition 8388604 0 -2\n")
    _code, present, _err = play(poste, "check")
    [line] = [line for line in present.splitlines() if line.startswith("- espace d'échange")]
    assert line.startswith("- espace d'échange : présent ;") and "non déterminé" in line
    assert len([line for line in absent.splitlines() if line.startswith("- espace d'échange")]) == 1


@pytest.mark.parametrize(
    ("manager", "expected"),
    [
        ("apt-get", "sudo apt install gocryptfs fuse3"),
        ("dnf", "sudo dnf install gocryptfs fuse3"),
        ("zypper", "sudo zypper install gocryptfs fuse3"),
        ("pacman", "sudo pacman -S gocryptfs fuse3"),
    ],
)
def test_check_gives_the_install_command_of_the_package_manager_it_finds(poste: Poste, manager: str, expected: str) -> None:
    poste.programs = {manager: f"/usr/bin/{manager}", "fusermount3": "/usr/bin/fusermount3"}
    row = report_of(poste)["mechanisms"][0]
    assert row["available_here"] is False
    assert row["how_to_obtain"] == expected
    assert report_of(poste)["package_manager"] == {"name": manager.replace("-get", "")}


def test_check_gives_no_sudo_to_root_and_names_the_project_when_no_manager_is_known(poste: Poste) -> None:
    poste.programs = {"apt-get": "/usr/bin/apt-get"}
    poste.euid = 0
    assert report_of(poste)["mechanisms"][0]["how_to_obtain"] == "apt install gocryptfs fuse3"
    poste.programs = {}
    row = report_of(poste)["mechanisms"][0]
    assert row["available_here"] is False
    assert "gocryptfs fuse3" in row["how_to_obtain"] and "guide" in row["how_to_obtain"]
    assert report_of(poste)["package_manager"] == {"name": None}


def test_a_post_without_gocryptfs_is_told_what_to_install_and_never_what_to_skip(poste: Poste) -> None:
    del poste.programs["gocryptfs"]
    report = report_of(poste)
    assert report["next_step"]["command"] == "sudo apt install gocryptfs fuse3"
    text = play(poste, "check")[1]
    assert "sudo apt install gocryptfs fuse3" in text
    assert "sans chiffrement" not in text and "en clair" not in text.replace("jamais en clair", "")


def test_a_post_without_dev_fuse_is_not_refused_dry(poste: Poste) -> None:
    poste.fuse.unlink()
    report = report_of(poste)
    assert report["fuse"] == {"device_present": False}
    assert report["mechanisms"][0]["available_here"] is False
    step = report["next_step"]
    assert "fuse" in step["why"].lower() and step["command"]
    assert "modprobe fuse" in step["command"] or "--device /dev/fuse" in step["why"]


def test_check_lists_the_closed_volumes_it_finds_and_the_ones_the_server_does_not_support(poste: Poste) -> None:
    crypt = poste.home / "Vaults" / "Old.enc"
    crypt.mkdir(parents=True)
    (crypt / "gocryptfs.conf").write_text("{}")
    poste.other_lines = [
        f"31 22 0:50 / {poste.home}/safe rw - ext4 /dev/mapper/luks-1234 rw",
        f"32 22 0:51 / {poste.home}/enc rw - ecryptfs {poste.home}/.private rw",
    ]
    poste.write_mountinfo()
    report = report_of(poste)
    assert report["volumes"]["closed"] == ["~/Vaults/Old.enc"]
    kinds = {row["mount_point"]: row["type"] for row in report["volumes"]["unsupported"]}
    assert kinds == {"~/safe": "device-mapper", "~/enc": "ecryptfs"}
    rows = {row["mechanism"]: row for row in report["mechanisms"]}
    assert rows["device-mapper (LUKS)"]["supported_by_server"] is False
    assert "gocryptfs" in rows["device-mapper (LUKS)"]["how_to_obtain"]
    assert "~/Vaults/Old.enc" in report["next_step"]["command"] and "--crypt-dir" in report["next_step"]["command"]


def test_a_declared_luks_volume_is_not_gocryptfs_never_mounted(poste: Poste) -> None:
    safe = poste.tmp / "safe"
    safe.mkdir()
    poste.other_lines = [f"31 22 0:50 / {safe} rw - ext4 /dev/mapper/luks-1234 rw"]
    poste.write_mountinfo()
    profile_path(poste).parent.mkdir(parents=True, mode=0o700)
    profile_path(poste).write_text(json.dumps({
        "schema_version": 1, "secrets_dir": str(safe), "allowed_origins": [],
        "browser": {"family": "chrome", "profile_dir": str(safe / "browser-profile")},
    }))
    os.chmod(profile_path(poste), 0o600)
    report = report_of(poste)
    assert report["profile"]["state"] == "valid"
    assert report["volume"]["state"] == "not_gocryptfs"
    assert "gocryptfs" in report["next_step"]["why"] and "LUKS" in report["next_step"]["why"]
    assert play(poste, "browser")[0] == 1 and poste.spawned == []


def test_check_with_a_fake_mountinfo_says_mounted_closed_and_unreadable(poste: Poste) -> None:
    mount_dir = mounted_profile(poste)
    assert report_of(poste)["volume"]["state"] == "mounted"
    assert "browser" in report_of(poste)["next_step"]["command"]
    poste.mounts.clear()
    poste.write_mountinfo()
    closed = report_of(poste)
    assert closed["volume"]["state"] == "closed" and closed["next_step"]["command"].endswith("setup open")
    poste.mountinfo.write_text("garbage\n")
    assert report_of(poste)["volume"]["state"] == "unreadable"
    assert mount_dir.exists()


def test_check_with_a_profile_that_cannot_be_read_says_why_and_shows_no_value(poste: Poste) -> None:
    profile_path(poste).parent.mkdir(parents=True, mode=0o700)
    profile_path(poste).write_text('{"schema_version": 1, "secrets_dir": "relative"}')
    os.chmod(profile_path(poste), 0o600)
    report = report_of(poste)
    assert report["profile"]["state"] == "invalid" and report["profile"]["reason"]
    assert "relative" not in json.dumps(report)


# --- create, open, browser, close sans terminal --------------------------------------------------


@pytest.mark.parametrize("subcommand", [["create"], ["create", "--temporary"], ["open"], ["close"]])
def test_the_commands_that_act_refuse_without_a_terminal_and_say_why(poste: Poste, subcommand: list[str]) -> None:
    poste.terminal = False
    before = tree(poste.tmp)
    code, out, err = play(poste, *subcommand)
    assert code == 1 and out == ""
    assert "no_terminal" in err and "mot de passe" in err
    assert tree(poste.tmp) == before and poste.calls == [] and poste.spawned == []


# --- create --------------------------------------------------------------------------------------


def test_create_makes_the_volume_then_the_profile_that_the_server_reads(poste: Poste) -> None:
    crypt, mount_dir = poste.tmp / "Main.enc", poste.tmp / "Main"
    code, out, err = play(poste, "create", "--crypt-dir", str(crypt), "--mount-dir", str(mount_dir))
    assert code == 0, err
    assert poste.calls == [["gocryptfs", "-init", str(crypt)], ["gocryptfs", str(crypt), str(mount_dir)]]
    assert "clé maître" in out and out.index("clé maître") < out.index("mcp-server-diwall-browser-setup browser")
    project = mount_dir / PROJECT_DIR_NAME
    for directory in (project, project / "credentials", project / "browser-profile", project / "depot"):
        assert directory.is_dir() and (directory.stat().st_mode & 0o777) == 0o700, directory
    profile = load(poste)
    assert profile.deposit_dir == project / "depot"
    assert (profile.secrets_dir, profile.secrets_crypt_dir) == (mount_dir, crypt)
    assert profile.allowed_origins == () and profile.confirm_each_change == () and profile.local_model_origins == ()
    assert profile.origin_policy == "open" and json.loads(profile_path(poste).read_text())["origin_policy"] == "open"
    assert "permissions" in out
    assert profile.browser.family == "chrome" and profile.browser.debug_port == 9222
    assert Path(profile.browser.profile_dir) == project / "browser-profile" / "chrome"
    assert (profile_path(poste).stat().st_mode & 0o777) == 0o600 and (profile_path(poste).parent.stat().st_mode & 0o777) == 0o700
    state = poste.environment().mount_checker.check(profile.secrets_dir, profile.secrets_crypt_dir)
    assert (state.state, state.error_code) == (MountState.MOUNTED, None)


def test_create_never_gives_the_password_a_way_into_the_command_line_or_the_output(poste: Poste) -> None:
    code, out, err = play(poste, "create", "--crypt-dir", str(poste.tmp / "Main.enc"), "--mount-dir", str(poste.tmp / "Main"))
    assert code == 0
    for argv in poste.calls:
        assert not any(option in argv for option in PASSWORD_OPTIONS)
    assert "mot de passe" in out
    source = Path(setup.__file__).read_text()
    assert "getpass" not in source and "input(" not in source and "sys.stdin" not in source and "readline" not in source


def test_create_writes_the_profile_only_after_it_has_seen_the_volume_mounted(poste: Poste) -> None:
    poste.refuse_mount = True
    code, _out, err = play(poste, "create", "--crypt-dir", str(poste.tmp / "Main.enc"), "--mount-dir", str(poste.tmp / "Main"))
    assert code == 1 and "mount_failed" in err
    assert not profile_path(poste).exists()
    assert not (poste.tmp / "Main" / PROJECT_DIR_NAME).exists()


def test_create_refuses_to_replace_the_profile_of_a_usable_volume(poste: Poste) -> None:
    mounted_profile(poste)
    before = profile_path(poste).read_text()
    calls = len(poste.calls)
    code, _out, err = play(poste, "create", "--crypt-dir", str(poste.tmp / "Other.enc"), "--mount-dir", str(poste.tmp / "Other"))
    assert code == 1 and "profile_exists" in err
    assert profile_path(poste).read_text() == before and len(poste.calls) == calls
    assert not (poste.tmp / "Other.enc").exists()


def test_create_adopts_a_volume_that_already_exists_without_initialising_it(poste: Poste) -> None:
    crypt = poste.tmp / "Diwall.enc"
    crypt.mkdir()
    (crypt / "gocryptfs.conf").write_text("{}")
    code, out, err = play(poste, "create", "--crypt-dir", str(crypt), "--mount-dir", str(poste.tmp / "Diwall"))
    assert code == 0, err
    assert poste.calls == [["gocryptfs", str(crypt), str(poste.tmp / "Diwall")]]
    assert "clé maître" not in out
    assert load(poste).secrets_crypt_dir == crypt


def test_create_refuses_a_mount_point_that_is_not_empty_and_a_relative_path(poste: Poste) -> None:
    occupied = poste.tmp / "Main"
    occupied.mkdir()
    (occupied / "stray").write_text("x")
    code, _out, err = play(poste, "create", "--crypt-dir", str(poste.tmp / "Main.enc"), "--mount-dir", str(occupied))
    assert code == 1 and "mount_point_not_empty" in err and poste.calls == []
    code, _out, err = play(poste, "create", "--crypt-dir", "Main.enc", "--mount-dir", str(poste.tmp / "M"))
    assert code == 1 and "path_not_absolute" in err and poste.calls == []


def test_create_without_gocryptfs_refuses_with_the_install_command_and_creates_nothing(poste: Poste) -> None:
    del poste.programs["gocryptfs"]
    before = tree(poste.tmp)
    code, _out, err = play(poste, "create")
    assert code == 1 and "mechanism_missing" in err and "sudo apt install gocryptfs fuse3" in err
    assert tree(poste.tmp) == before and poste.calls == []


def test_create_picks_the_browser_it_finds_and_the_default_paths_are_under_the_home(poste: Poste) -> None:
    poste.programs["brave-browser"] = "/usr/bin/brave-browser"
    del poste.programs["google-chrome"]
    code, _out, err = play(poste, "create")
    assert code == 0, err
    profile = load(poste)
    assert profile.secrets_dir == poste.home / "Vaults" / "Main" and profile.secrets_crypt_dir == poste.home / "Vaults" / "Main.enc"
    assert profile.browser.family == "brave"
    assert (poste.home / "Vaults").stat().st_mode & 0o777 == 0o700


def _create_calls(poste: Poste, *options: str) -> tuple[str, list[str]]:
    code, out, err = play(poste, "create", *options)
    assert code == 0, err
    return out, [call for call in poste.calls if call[:2] == ["gocryptfs", "-init"]][0]


def test_create_asks_gocryptfs_for_xchacha_on_a_processor_without_aes_and_says_so(poste: Poste) -> None:
    poste.cpuinfo.write_text(CPU_RASPBERRY_PI_4)
    crypt, mount_dir = poste.tmp / "Main.enc", poste.tmp / "Main"
    out, init = _create_calls(poste, "--crypt-dir", str(crypt), "--mount-dir", str(mount_dir))
    assert init == ["gocryptfs", "-init", "-xchacha", str(crypt)]
    assert "AES" in out and "-xchacha" in out and out.index("-xchacha") < out.index("Vous allez choisir un mot de passe")


def test_the_temporary_session_asks_for_xchacha_on_a_processor_without_aes_and_says_so(poste: Poste) -> None:
    poste.cpuinfo.write_text(CPU_RASPBERRY_PI_4)
    out, init = _create_calls(poste, "--temporary")
    assert init == ["gocryptfs", "-init", "-q", "-xchacha", str(poste.runtime / SESSION_DIR / "crypt")]
    assert "AES" in out and "-xchacha" in out


def test_one_core_without_aes_among_cores_with_it_asks_for_xchacha(poste: Poste) -> None:
    poste.cpuinfo.write_text(CPU_ARM_WITH_AES + CPU_RASPBERRY_PI_4)
    _, init = _create_calls(poste, "--temporary")
    assert "-xchacha" in init


@pytest.mark.parametrize("cpuinfo", [CPU_X86_WITH_AES, CPU_ARM_WITH_AES, "processor\t: 0\nisa\t\t: rv64imafdc\n", None], ids=["x86 with aes", "arm with aes", "no flags line", "file missing"])
def test_the_defaults_of_gocryptfs_stay_when_the_processor_has_aes_or_says_nothing(poste: Poste, cpuinfo: str | None) -> None:
    if cpuinfo is None:
        poste.cpuinfo.unlink()
    else:
        poste.cpuinfo.write_text(cpuinfo)
    crypt, mount_dir = poste.tmp / "Main.enc", poste.tmp / "Main"
    out, init = _create_calls(poste, "--crypt-dir", str(crypt), "--mount-dir", str(mount_dir))
    assert init == ["gocryptfs", "-init", str(crypt)]
    assert "xchacha" not in out


def test_a_flag_that_only_contains_aes_in_its_name_is_not_aes(poste: Poste) -> None:
    poste.cpuinfo.write_text("processor\t: 0\nflags\t\t: fpu vaesx sse2\n")
    _, init = _create_calls(poste, "--temporary")
    assert "-xchacha" in init


# --- la séance temporaire ------------------------------------------------------------------------


def test_the_temporary_session_lives_in_memory_and_says_what_it_costs_before_it_creates(poste: Poste) -> None:
    poste.swaps.write_text("Filename Type Size Used Priority\n/dev/zram0 partition 100 0 100\n")
    code, out, err = play(poste, "create", "--temporary")
    assert code == 0, err
    session = poste.runtime / SESSION_DIR
    assert poste.calls == [["gocryptfs", "-init", "-q", str(session / "crypt")], ["gocryptfs", str(session / "crypt"), str(session / "mount")]]
    cost = out[: out.index("mcp-server-diwall-browser-setup browser")]
    for words in ("connexions aux sites", "journal", "preuves", "perdu", "recopier une partie de sa mémoire", "ne savons pas", "create`"):
        assert words in cost, words
    profile = load(poste)
    assert profile.secrets_dir == session / "mount" and profile.secrets_crypt_dir == session / "crypt"
    assert Path(profile.browser.profile_dir) == session / "mount" / PROJECT_DIR_NAME / "browser-profile" / "chrome"
    assert os.path.dirname(os.fspath(profile.secrets_dir)).startswith(str(poste.runtime))


def test_the_temporary_session_refuses_a_runtime_directory_that_is_not_in_memory(poste: Poste) -> None:
    poste.runtime_type = "ext4"
    poste.write_mountinfo()
    before = tree(poste.tmp)
    code, _out, err = play(poste, "create", "--temporary")
    assert code == 1 and "runtime_dir_not_memory" in err
    assert tree(poste.tmp) == before and poste.calls == []
    poste.runtime_type = "tmpfs"
    poste.write_mountinfo()
    code, _out, err = play(poste, "create", "--temporary", environ={"HOME": str(poste.home), "LANG": "fr_FR.UTF-8"})
    assert code == 1 and "no_runtime_dir" in err


def test_closing_a_temporary_session_leaves_no_volume_and_the_next_create_keeps_the_sites(poste: Poste) -> None:
    assert play(poste, "create", "--temporary")[0] == 0
    document = json.loads(profile_path(poste).read_text())
    document["allowed_origins"] = ["https://example.invalid"]
    document["origin_policy"] = "discovery"
    profile_path(poste).write_text(json.dumps(document))
    assert play(poste, "close")[0] == 0
    assert not (poste.runtime / SESSION_DIR).exists() and os.listdir(poste.runtime) == []
    assert poste.calls[-1][:2] == ["fusermount3", "-u"]
    assert report_of(poste)["volume"]["state"] == "never_initialized"
    code, _out, err = play(poste, "create", "--crypt-dir", str(poste.tmp / "Main.enc"), "--mount-dir", str(poste.tmp / "Main"))
    assert code == 0, err
    profile = load(poste)
    assert [entry.canonical for entry in profile.allowed_origins] == ["https://example.invalid"]
    assert profile.origin_policy == "discovery"
    assert profile.secrets_dir == poste.tmp / "Main"


# --- open ----------------------------------------------------------------------------------------


def test_open_hands_the_terminal_to_gocryptfs_and_checks_the_mount(poste: Poste) -> None:
    mount_dir = mounted_profile(poste)
    assert play(poste, "close")[0] == 0
    poste.calls.clear()
    code, out, err = play(poste, "open")
    assert code == 0, err
    assert poste.calls == [["gocryptfs", str(poste.tmp / "Main.enc"), str(mount_dir)]]
    assert play(poste, "open")[0] == 0 and len(poste.calls) == 1
    assert "déjà ouvert" in play(poste, "open")[1]


def test_open_refuses_a_failed_mount_and_a_profile_without_a_volume(poste: Poste) -> None:
    code, _out, err = play(poste, "open")
    assert code == 1 and "profile_absent" in err and "create" in err
    mounted_profile(poste)
    play(poste, "close")
    poste.refuse_mount = True
    code, _out, err = play(poste, "open")
    assert code == 1 and "mount_failed" in err


# --- browser -------------------------------------------------------------------------------------


def test_the_browser_starts_detached_on_the_profile_of_the_volume(poste: Poste) -> None:
    mounted_profile(poste)
    code, out, err = play(poste, "browser")
    assert code == 0, err
    profile = load(poste)
    assert poste.spawned == [
        ["/usr/bin/google-chrome", f"--user-data-dir={profile.browser.profile_dir}", "--remote-debugging-port=9222", "--password-store=basic", "--disable-features=FetchLaterAPI"]
    ]
    assert "remote-debugging-address" not in " ".join(poste.spawned[0])
    assert "Navigateur lancé" in out


def test_the_browser_starts_without_a_terminal_because_it_reads_no_password(poste: Poste) -> None:
    mounted_profile(poste)
    poste.terminal = False
    code, out, err = play(poste, "browser")
    assert code == 0, err
    assert len(poste.spawned) == 1 and "Navigateur lancé" in out


def test_the_browser_without_a_terminal_keeps_every_other_refusal(poste: Poste) -> None:
    mounted_profile(poste)
    play(poste, "close")
    poste.terminal = False
    code, _out, err = play(poste, "browser")
    assert code == 1 and "volume_not_mounted" in err and "no_terminal" not in err
    assert poste.spawned == []


def test_the_browser_is_never_started_outside_the_mounted_state(poste: Poste) -> None:
    code, _out, err = play(poste, "browser")
    assert code == 1 and "profile_absent" in err
    mounted_profile(poste)
    play(poste, "close")
    code, _out, err = play(poste, "browser")
    assert code == 1 and "volume_not_mounted" in err and "setup open" in err
    assert poste.spawned == []
    poste.mountinfo.write_text("garbage\n")
    assert play(poste, "browser")[0] == 1 and poste.spawned == []


def test_the_browser_that_already_answers_is_not_started_twice(poste: Poste) -> None:
    mounted_profile(poste)
    poste.listening.add(9222)
    code, out, _err = play(poste, "browser")
    assert code == 0 and "déjà" in out and poste.spawned == []


def test_the_browser_is_not_taken_for_ours_when_another_account_holds_the_port(poste: Poste) -> None:
    mounted_profile(poste)
    poste.listening.add(9222)
    poste.foreign_holders[9222] = [poste.euid + 1]
    code, out, err = play(poste, "browser")
    assert code == 1 and "port_held_by_other_account" in err and "déjà" not in out
    assert str(poste.euid + 1) in err and poste.spawned == []


def test_check_does_not_say_all_is_in_place_when_another_account_holds_the_port(poste: Poste) -> None:
    mounted_profile(poste)
    poste.listening.add(9222)
    assert report_of(poste)["next_step"]["why"].startswith("tout est en place")
    poste.foreign_holders[9222] = [poste.euid + 1]
    report = report_of(poste)
    assert report["browser"]["held_by_other_account"] == [{"uid": poste.euid + 1, "name": account_name(poste.euid + 1)}]
    assert report["next_step"]["command"] is None and "tout est en place" not in report["next_step"]["why"]
    assert "autre compte" in report["next_step"]["why"]
    code, out, _err = play(poste, "check")
    assert "tenu par un autre compte" in out


def test_the_real_holder_probe_finds_no_foreign_account_for_our_own_listener() -> None:
    import socket

    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        port = server.getsockname()[1]
        assert setup._port_foreign_holders(port) == []
        assert setup._port_foreign_holders(port, euid=os.geteuid() + 1) == [os.geteuid()]
    assert setup._port_foreign_holders(port) == []


def test_the_browser_needs_a_browser_and_a_screen(poste: Poste) -> None:
    mounted_profile(poste)
    del poste.programs["google-chrome"]
    code, _out, err = play(poste, "browser")
    assert code == 1 and "browser_missing" in err and poste.spawned == []
    poste.programs["google-chrome"] = "/usr/bin/google-chrome"
    code, _out, err = play(poste, "browser", environ={"HOME": str(poste.home), "XDG_CONFIG_HOME": str(poste.tmp / "config"), "LANG": "fr_FR.UTF-8"})
    assert code == 1 and "no_display" in err and poste.spawned == []


# --- browser : le port attendu, la fenêtre d'un premier lancement, le trousseau ---------------------------


FIRST_START_WORDS = ("Conditions d'utilisation supplémentaires", "Bienvenue")


def test_the_browser_waits_for_its_port_and_says_when_it_answers(poste: Poste) -> None:
    mounted_profile(poste)
    code, out, err = play(poste, "browser")
    assert code == 0, err
    assert poste.waited and poste.waited[0][0] == 9222
    assert "Le navigateur est prêt (port 9222)." in out


def test_a_new_google_chrome_profile_says_the_windows_before_it_waits_and_waits_longer(poste: Poste) -> None:
    mounted_profile(poste)
    code, out, _err = play(poste, "browser")
    assert code == 0
    assert all(words in out for words in FIRST_START_WORDS)
    assert out.index("Conditions d'utilisation supplémentaires") < out.index("Le navigateur est prêt")
    assert "le serveur ne le fait jamais" in out
    assert poste.waited == [(9222, 40.0)]


def test_a_google_chrome_profile_that_has_started_before_has_no_first_start_message_and_waits_less(poste: Poste) -> None:
    mounted_profile(poste)
    profile_dir = Path(load(poste).browser.profile_dir)
    profile_dir.mkdir(parents=True, exist_ok=True)
    (profile_dir / "Local State").write_text("{}")
    code, out, _err = play(poste, "browser")
    assert code == 0
    assert not any(words in out for words in FIRST_START_WORDS)
    assert poste.waited == [(9222, 10.0)]


def test_chromium_has_no_first_start_window_to_announce(poste: Poste) -> None:
    del poste.programs["google-chrome"]
    poste.programs["chromium"] = "/usr/bin/chromium"
    mounted_profile(poste)
    assert load(poste).browser.family == "chromium"
    code, out, _err = play(poste, "browser")
    assert code == 0
    assert not any(words in out for words in FIRST_START_WORDS)
    assert poste.waited == [(9222, 10.0)]


def test_a_port_that_stays_closed_is_said_with_its_likely_cause_and_the_command_still_succeeds(poste: Poste) -> None:
    mounted_profile(poste)
    poste.port_opens = False
    code, out, err = play(poste, "browser")
    assert code == 0, err
    assert "ne répond pas encore (port 9222)" in out
    assert "fenêtre de premier démarrage" in out and "check" in out
    assert "Le navigateur répond" not in out
    assert "Il reste deux étapes" not in out


def test_an_interrupted_wait_leaves_the_browser_started_and_says_so(poste: Poste) -> None:
    mounted_profile(poste)

    def interrupted(_port: int, _seconds: float) -> bool:
        raise KeyboardInterrupt

    code, out, err = play(poste, "browser", wait_for_port=interrupted)
    assert code == 0, err
    assert len(poste.spawned) == 1
    assert "Attente interrompue : le navigateur reste lancé" in out
    assert "Il reste deux étapes" not in out and "Traceback" not in err


def test_the_browser_that_already_answers_is_not_waited_for(poste: Poste) -> None:
    mounted_profile(poste)
    poste.listening.add(9222)
    code, out, _err = play(poste, "browser")
    assert code == 0 and "déjà" in out
    assert poste.waited == []


def test_the_browser_says_the_two_steps_that_remain_once_it_answers(poste: Poste) -> None:
    mounted_profile(poste)
    code, out, _err = play(poste, "browser")
    assert code == 0
    assert "Il reste deux étapes" in out
    assert "claude mcp add --scope user diwall-browser -- mcp-server-diwall-browser" in out
    assert "mcp-server-diwall-browser-setup allow https://example.invalid" in out


def test_the_browser_starts_without_the_password_store_of_the_desktop(poste: Poste) -> None:
    mounted_profile(poste)
    play(poste, "browser")
    assert "--password-store=basic" in poste.spawned[0]


# --- allow -----------------------------------------------------------------------------------------


def allowed_origins_of(poste: Poste) -> list[str]:
    return json.loads(profile_path(poste).read_text())["allowed_origins"]


@pytest.mark.parametrize("language", ["en", "fr", "de", "es", "zh", "auto"])
def test_language_writes_the_key_of_the_profile_and_changes_nothing_else(poste: Poste, language: str) -> None:
    mounted_profile(poste)
    before = json.loads(profile_path(poste).read_text())
    code, out, err = play(poste, "language", language)
    assert code == 0, err
    after = json.loads(profile_path(poste).read_text())
    # ``auto`` est la valeur de départ : rien n'est écrit pour la dire.
    assert after.get("language", "auto") == language
    assert {k: v for k, v in after.items() if k != "language"} == {k: v for k, v in before.items() if k != "language"}
    assert oct(profile_path(poste).stat().st_mode & 0o777) == "0o600"
    assert sorted(p.name for p in profile_path(poste).parent.iterdir()) == ["profile.json"]
    assert load(poste).language == language


def test_language_says_so_and_writes_nothing_when_the_profile_already_has_it(poste: Poste) -> None:
    mounted_profile(poste)
    play(poste, "language", "de")
    first = profile_path(poste).read_bytes()
    code, out, _err = play(poste, "language", "de")
    assert code == 0 and "bereits de" in out
    assert profile_path(poste).read_bytes() == first


def test_language_refuses_a_language_the_catalogue_does_not_have_and_writes_nothing(poste: Poste) -> None:
    mounted_profile(poste)
    before = profile_path(poste).read_bytes()
    code, _out, err = play(poste, "language", "ja")
    assert code == 2 and "usage :" in err
    assert profile_path(poste).read_bytes() == before


def test_the_assistant_speaks_the_language_of_the_profile_before_the_one_of_the_system(poste: Poste) -> None:
    mounted_profile(poste)
    play(poste, "language", "de")
    code, out, _err = play(poste, "check")
    assert code == 0 and out.startswith("Erster Start: Zustand des Rechners")


def test_allow_adds_one_site_to_the_list_and_changes_nothing_else(poste: Poste) -> None:
    mounted_profile(poste)
    before = json.loads(profile_path(poste).read_text())
    code, out, err = play(poste, "allow", "https://example.invalid")
    assert code == 0, err
    after = json.loads(profile_path(poste).read_text())
    assert after["allowed_origins"] == ["https://example.invalid"]
    assert {k: v for k, v in after.items() if k != "allowed_origins"} == {k: v for k, v in before.items() if k != "allowed_origins"}
    assert "https://example.invalid" in out and "sans rien relancer" in out
    assert oct(profile_path(poste).stat().st_mode & 0o777) == "0o600"
    assert sorted(p.name for p in profile_path(poste).parent.iterdir()) == ["profile.json"]
    assert load(poste).allowed_origins


def test_allow_reduces_an_address_to_its_origin_and_says_so(poste: Poste) -> None:
    mounted_profile(poste)
    code, out, err = play(poste, "allow", "https://example.invalid/compte/ouvrir?x=1#haut")
    assert code == 0, err
    assert allowed_origins_of(poste) == ["https://example.invalid"]
    assert "Seul le site est gardé" in out


def test_allow_keeps_a_port_and_a_local_address(poste: Poste) -> None:
    mounted_profile(poste)
    assert play(poste, "allow", "http://127.0.0.1:8765/index.html")[0] == 0
    assert allowed_origins_of(poste) == ["http://127.0.0.1:8765"]


def test_allow_does_not_write_a_site_twice(poste: Poste) -> None:
    mounted_profile(poste)
    play(poste, "allow", "https://example.invalid")
    first = profile_path(poste).read_bytes()
    code, out, _err = play(poste, "allow", "https://example.invalid/autre")
    assert code == 0 and "déjà autorisé" in out
    assert profile_path(poste).read_bytes() == first


def test_allow_needs_a_terminal_because_the_profile_is_a_security_setting(poste: Poste) -> None:
    mounted_profile(poste)
    before = profile_path(poste).read_bytes()
    poste.terminal = False
    code, _out, err = play(poste, "allow", "https://example.invalid")
    assert code == 1 and "no_terminal" in err
    assert profile_path(poste).read_bytes() == before


@pytest.mark.parametrize(
    "address",
    ["https://*.example.invalid", "*", "ftp://example.invalid", "javascript:alert(1)", "not an address", "https://user:secret@example.invalid", "", "example.invalid"],
)
def test_allow_refuses_what_is_not_one_plain_origin_and_writes_nothing(poste: Poste, address: str) -> None:
    mounted_profile(poste)
    before = profile_path(poste).read_bytes()
    code, out, err = play(poste, "allow", address)
    assert code == 1 and "invalid_origin" in err, (out, err)
    assert "secret" not in err
    assert profile_path(poste).read_bytes() == before


def test_allow_takes_exactly_one_address(poste: Poste) -> None:
    mounted_profile(poste)
    assert play(poste, "allow", "https://a.example.invalid")[0] == 0
    written = profile_path(poste).read_bytes()
    assert play(poste, "allow")[0] == 2
    assert play(poste, "allow", "https://b.example.invalid", "https://c.example.invalid")[0] == 2
    assert profile_path(poste).read_bytes() == written


def test_allow_without_a_profile_points_to_create(poste: Poste) -> None:
    code, _out, err = play(poste, "allow", "https://example.invalid")
    assert code == 1 and "profile_absent" in err


def test_allow_keeps_the_origin_policy(poste: Poste) -> None:
    mounted_profile(poste)
    assert play(poste, "allow", "https://example.invalid")[0] == 0
    assert allowed_origins_of(poste) == ["https://example.invalid"]
    assert load(poste).origin_policy == "open"


def test_the_usage_line_names_allow(poste: Poste) -> None:
    code, _out, err = play(poste, "not-a-command")
    assert code == 2 and "allow ADRESSE" in err


def test_the_report_names_every_command_that_asks_for_a_terminal(poste: Poste) -> None:
    poste.terminal = False
    code, out, _err = play(poste, "check")
    assert code == 0
    line = next(line for line in out.splitlines() if line.startswith("- terminal interactif"))
    for command in ("create", "open", "close", "allow"):
        assert command in line, line
    assert "browser" not in line


# --- close ---------------------------------------------------------------------------------------


def test_close_stops_the_browser_before_it_unmounts_and_never_unmounts_lazily(poste: Poste) -> None:
    mount_dir = mounted_profile(poste)
    play(poste, "browser")
    assert poste.browsers
    code, out, err = play(poste, "close")
    assert code == 0, err
    assert poste.events == ["stop_browser", "fusermount3"]
    assert poste.calls[-1] == ["fusermount3", "-u", str(mount_dir)]
    assert not poste.browsers
    assert report_of(poste)["volume"]["state"] == "closed"
    source = Path(setup.__file__).read_text()
    assert '"-z"' not in source and "'-z'" not in source and '"-uz"' not in source


def test_close_does_not_unmount_while_the_browser_is_still_there(poste: Poste) -> None:
    mounted_profile(poste)
    play(poste, "browser")
    poste.browser_stays = True
    code, _out, err = play(poste, "close")
    assert code == 1 and "browser_still_running" in err
    assert poste.events == ["stop_browser"] and report_of(poste)["volume"]["state"] == "mounted"


def opera_profile(poste: Poste) -> Path:
    poste.programs["opera"] = "/usr/bin/opera"
    code, _out, err = play(poste, "create", "--crypt-dir", str(poste.tmp / "Main.enc"), "--mount-dir", str(poste.tmp / "Main"), "--browser", "opera")
    assert code == 0, err
    return poste.tmp / "Main"


def test_close_stops_the_updater_that_opera_starts_when_it_exits_before_it_unmounts(poste: Poste, monkeypatch: pytest.MonkeyPatch) -> None:
    # Mesuré sur Opera 140 : l'assistant `opera_autoupdate` naît à l'arrêt du navigateur, survit à `close` et recrée des dossiers
    # sur le point de montage nu une fois le volume démonté.
    monkeypatch.setattr(setup, "UPDATER_POLL_S", 0.0)
    mount_dir = opera_profile(poste)
    play(poste, "browser")
    poste.updater_follows_browser = True
    code, out, err = play(poste, "close")
    assert code == 0, err
    assert poste.events == ["stop_browser", "stop_updater", "fusermount3"]
    assert not poste.updaters and "programme de mise à jour" in out
    assert poste.calls[-1] == ["fusermount3", "-u", str(mount_dir)]


def test_close_does_not_unmount_while_the_updater_is_still_there(poste: Poste, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(setup, "UPDATER_POLL_S", 0.0)
    opera_profile(poste)
    play(poste, "browser")
    poste.updater_follows_browser = True
    poste.updater_stays = True
    code, _out, err = play(poste, "close")
    assert code == 1 and "browser_still_running" in err and "mise à jour" in err
    assert poste.events == ["stop_browser", "stop_updater"] and report_of(poste)["volume"]["state"] == "mounted"


def test_close_of_another_family_does_not_wait_for_an_updater(poste: Poste, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(setup, "UPDATER_WAIT_S", 3600.0)
    mounted_profile(poste)
    play(poste, "browser")
    poste.updater_follows_browser = True
    code, _out, err = play(poste, "close")
    assert code == 0, err
    assert poste.events == ["stop_browser", "fusermount3"]


def test_the_updater_finder_reads_the_data_directory_of_the_updater_only(tmp_path: Path) -> None:
    profile = str(tmp_path / "profile")
    (tmp_path / "proc-updater").mkdir()
    updater = "/usr/lib/x86_64-linux-gnu/opera-stable/opera_autoupdate"
    proc = fake_proc(
        tmp_path / "proc-updater",
        {
            31: b"\0".join([updater.encode(), f"--user-data-dir={profile}/Default".encode(), b"--pipeid=/run/x"]) + b"\0",
            32: b"\0".join([updater.encode(), f"--user-data-dir={profile}".encode()]) + b"\0",
            33: b"\0".join([updater.encode(), f"--user-data-dir={profile}-copy/Default".encode()]) + b"\0",
            34: b"\0".join([updater.encode(), f"--user-data-dir={tmp_path / 'other'}/Default".encode()]) + b"\0",
            35: b"\0".join([b"/usr/lib/opera/opera", f"--user-data-dir={profile}".encode(), b"--remote-debugging-port=9222"]) + b"\0",
        },
    )
    assert sorted(setup._find_updater_pids(profile, os.geteuid(), proc_dir=proc)) == [31, 32]
    assert sorted(setup._find_updater_pids(profile + "/", os.geteuid(), proc_dir=proc)) == [31, 32]


def test_close_says_what_to_do_when_the_volume_is_busy(poste: Poste) -> None:
    mounted_profile(poste)
    poste.busy = True
    code, _out, err = play(poste, "close")
    assert code == 1 and "volume_busy" in err
    assert report_of(poste)["volume"]["state"] == "mounted"
    assert all("-z" not in argv for argv in poste.calls)


def test_close_of_a_volume_that_is_not_open_says_so(poste: Poste) -> None:
    mounted_profile(poste)
    play(poste, "close")
    code, out, _err = play(poste, "close")
    assert code == 0 and "déjà fermé" in out and poste.calls[-1][0] == "fusermount3" and poste.calls.count(poste.calls[-1]) == 1


# --- ce que la commande ne récrit pas ----------------------------------------------------------


def test_the_command_imports_the_mount_detection_and_does_not_rewrite_it() -> None:
    source = Path(setup.__file__).read_text()
    assert "from .mount import" in source
    assert "fuse.gocryptfs" not in source and "def parse_mountinfo" not in source and "class MountChecker" not in source and "def check(" not in source
    assert setup.MountChecker is mount_module.MountChecker


def test_the_default_environment_is_the_real_one() -> None:
    env = setup.production_environment()
    assert env.mountinfo_path == "/proc/self/mountinfo" and env.fuse_path == "/dev/fuse" and env.swaps_path == "/proc/swaps"
    assert isinstance(env.mount_checker, MountChecker)


def test_an_unknown_subcommand_or_option_is_a_usage_error_that_repeats_nothing(poste: Poste) -> None:
    for argv in (["frobnicate"], ["check", "--password=secret-value"], ["create", "--temporary", "--crypt-dir", "/x"]):
        code, out, err = play(poste, *argv)
        assert code == 2 and out == "" and "secret-value" not in err
        assert "usage" in err


def test_the_bare_command_is_the_read_only_report(poste: Poste) -> None:
    before = tree(poste.tmp)
    code, out, err = play(poste)
    assert code == 0 and err == ""
    assert out == play(poste, "check")[1]
    assert "Prochaine étape" in out and tree(poste.tmp) == before and poste.calls == []


def test_main_is_declared_as_a_console_script() -> None:
    text = (Path(__file__).parent.parent / "pyproject.toml").read_text()
    assert 'mcp-server-diwall-browser-setup = "mcp_server_diwall_browser.setup:main"' in text
    assert callable(setup.main)


# --- les fonctions de production, sur de vrais processus et de vraies prises -----------------------


def test_a_mounted_volume_is_never_entered_by_the_search_for_closed_volumes(poste: Poste) -> None:
    mounted = poste.home / "Vaults" / "Open"
    mounted.mkdir(parents=True)
    (mounted / "gocryptfs.conf").write_text("{}")
    poste.mounts[os.path.realpath(mounted)] = "fuse.gocryptfs"
    poste.write_mountinfo()
    assert report_of(poste)["volumes"]["closed"] == []


def test_the_real_browser_finder_and_stopper_work_on_real_processes(tmp_path: Path) -> None:
    import subprocess
    import sys

    sleeper = "import time; time.sleep(60)"
    profile_dir = str(tmp_path / "profile")
    main = subprocess.Popen([sys.executable, "-c", sleeper, f"--user-data-dir={profile_dir}"])
    child = subprocess.Popen([sys.executable, "-c", sleeper, f"--user-data-dir={profile_dir}", "--type=renderer"])
    other = subprocess.Popen([sys.executable, "-c", sleeper, f"--user-data-dir={tmp_path / 'other'}"])
    try:
        assert setup._find_browser_pids(profile_dir) == [main.pid]
        assert setup._find_browser_pids(profile_dir + "/") == [main.pid]
        assert setup._stop_processes([main.pid], 5.0) is True
        assert main.wait(timeout=5) != 0
        assert other.poll() is None
        assert setup._stop_processes([other.pid], 0.0) is False or other.poll() is not None
    finally:
        for process in (main, child, other):
            process.kill()
            process.wait()


def test_a_browser_that_ignores_the_first_termination_signal_is_stopped_by_the_next_one(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import subprocess
    import sys

    ready = tmp_path / "ready"
    stubborn_browser = (
        "import pathlib, signal, sys, time\n"
        "received = []\n"
        "def on_term(signum, frame):\n"
        "    received.append(signum)\n"
        "    if len(received) > 1:\n"
        "        sys.exit(0)\n"
        "signal.signal(signal.SIGTERM, on_term)\n"
        f"pathlib.Path({str(ready)!r}).write_text('ok')\n"
        "time.sleep(60)\n"
    )
    stubborn = subprocess.Popen([sys.executable, "-c", stubborn_browser, f"--user-data-dir={tmp_path / 'profile'}"])
    try:
        deadline = time.monotonic() + 10
        while not ready.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        assert ready.exists()
        monkeypatch.setattr(setup, "STOP_RESEND_S", 0.5)
        assert setup._stop_processes([stubborn.pid], 10.0) is True
        assert stubborn.wait(timeout=5) == 0
    finally:
        stubborn.kill()
        stubborn.wait()


def fake_proc(root: Path, processes: dict[int, bytes]) -> str:
    for pid, command_line in processes.items():
        (root / str(pid)).mkdir()
        (root / str(pid) / "cmdline").write_bytes(command_line)
    return str(root)


def test_the_finder_reads_a_command_line_the_browser_rewrote_as_one_string(tmp_path: Path) -> None:
    # Chromium et Chrome réécrivent leur titre de processus : ni octet nul, les arguments séparés par des espaces.
    profile = str(tmp_path / "profile")
    spaced = str(tmp_path / "mon profil")
    proc = fake_proc(
        tmp_path / "proc-title",
        {
            11: f"/usr/lib/chromium/chromium --enable-gpu-rasterization --user-data-dir={profile} --remote-debugging-port=9222".encode(),
            12: f"/usr/lib/chromium/chromium --type=zygote --user-data-dir={profile}".encode(),
            13: f"/usr/lib/chromium/chromium --user-data-dir={tmp_path / 'other'} --remote-debugging-port=9222".encode(),
            14: f"/usr/lib/chromium/chromium --user-data-dir={spaced} --remote-debugging-port=9222".encode(),
            15: f"/usr/lib/chromium/chromium --user-data-dir={profile}-copy --remote-debugging-port=9222".encode(),
        },
    ) if (tmp_path / "proc-title").mkdir() is None else ""
    assert setup._find_browser_pids(profile, os.geteuid(), proc_dir=proc) == [11]
    assert setup._find_browser_pids(profile + "/", os.geteuid(), proc_dir=proc) == [11]
    assert setup._find_browser_pids(spaced, os.geteuid(), proc_dir=proc) == [14]


def test_the_finder_still_reads_a_command_line_made_of_separate_arguments(tmp_path: Path) -> None:
    profile = str(tmp_path / "profile")
    (tmp_path / "proc-args").mkdir()
    proc = fake_proc(
        tmp_path / "proc-args",
        {21: b"\0".join([b"chromium", f"--user-data-dir={profile}".encode(), b"--remote-debugging-port=9222"]) + b"\0"},
    )
    assert setup._find_browser_pids(profile, os.geteuid(), proc_dir=proc) == [21]


def test_the_real_detached_start_gives_the_browser_a_session_of_its_own() -> None:
    import sys

    pid = setup._spawn_detached([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        assert os.getsid(pid) == pid != os.getsid(0)
    finally:
        os.kill(pid, 9)
        os.waitpid(pid, 0)


def test_the_real_port_probe_sees_a_listening_socket_and_a_closed_one() -> None:
    import socket

    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        port = server.getsockname()[1]
        assert setup._port_listening(port) is True
    assert setup._port_listening(port) is False


def test_the_real_wait_sees_a_port_that_opens_late_and_gives_up_on_one_that_never_opens() -> None:
    import socket
    import sys
    import time

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    program = (
        "import socket, sys, time; time.sleep(0.8); s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); "
        f"s.bind(('127.0.0.1', {port})); s.listen(1); time.sleep(20)"
    )
    pid = setup._spawn_detached([sys.executable, "-c", program])
    try:
        started = time.monotonic()
        assert setup._wait_for_port(port, 10.0) is True
        assert 0.5 < time.monotonic() - started < 6.0
    finally:
        os.kill(pid, 9)
        os.waitpid(pid, 0)
    started = time.monotonic()
    assert setup._wait_for_port(port, 0.6) is False
    assert 0.5 <= time.monotonic() - started < 3.0


def test_a_device_mapper_named_luks_is_an_encrypted_device_when_sysfs_cannot_say() -> None:
    assert setup._is_crypt_device("/dev/mapper/luks-0000") is True
    assert setup._is_crypt_device("/dev/mapper/vg-root") is False


# --- la famille Opera et le produit du dossier ----------------------------------------------------

OPERA_UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/157.0.0.0 Safari/537.36 OPR/140.0.0.0"
CHROME_UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/157.0.0.0 Safari/537.36"


def declare_family(poste: Poste, family: str) -> Path:
    """Réécrit la famille du profil du poste et rend son dossier de profil du navigateur."""
    path = profile_path(poste)
    document = json.loads(path.read_text())
    document["browser"]["family"] = family
    path.write_text(json.dumps(document))
    return Path(document["browser"]["profile_dir"])


def mark_directory(directory: Path, keys: tuple[str, ...]) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "Local State").write_text(json.dumps({key: {} for key in keys}))


def test_create_proposes_opera_only_when_nothing_else_is_installed(poste: Poste) -> None:
    poste.programs["opera"] = "/usr/bin/opera"
    code, _out, err = play(poste, "create")
    assert code == 0, err
    assert load(poste).browser.family == "chrome"
    play(poste, "close")
    profile_path(poste).unlink()
    del poste.programs["google-chrome"]
    code, _out, err = play(poste, "create", "--crypt-dir", str(poste.tmp / "Seul.enc"), "--mount-dir", str(poste.tmp / "Seul"))
    assert code == 0, err
    assert load(poste).browser.family == "opera"


def test_create_accepts_opera_by_name(poste: Poste) -> None:
    poste.programs["opera"] = "/usr/bin/opera"
    code, _out, err = play(poste, "create", "--browser", "opera")
    assert code == 0, err
    assert load(poste).browser.family == "opera"


def test_check_lists_opera_among_the_browsers_it_finds(poste: Poste) -> None:
    poste.programs["opera"] = "/usr/bin/opera"
    assert "opera" in report_of(poste)["browser"]["installed"]


def test_the_browser_of_the_family_opera_starts_the_opera_executable(poste: Poste) -> None:
    poste.programs["opera"] = "/usr/bin/opera"
    mounted_profile(poste)
    profile_dir = declare_family(poste, "opera")
    code, out, err = play(poste, "browser")
    assert code == 0, err
    assert poste.spawned == [["/usr/bin/opera", f"--user-data-dir={profile_dir}", "--remote-debugging-port=9222", "--password-store=basic", "--disable-features=FetchLaterAPI"]]
    assert "Navigateur lancé" in out


def test_the_browser_refuses_the_directory_of_another_product_and_starts_nothing(poste: Poste) -> None:
    mounted_profile(poste)
    profile_dir = declare_family(poste, "chromium")
    poste.programs["chromium"] = "/usr/bin/chromium"
    mark_directory(profile_dir, ("browserjs", "earlybird", "os_crypt"))
    code, _out, err = play(poste, "browser")
    assert code == 1 and "profile_dir_of_another_browser" in err
    assert "Opera" in err and "browser.family" in err and "browser.profile_dir" in err
    assert poste.spawned == []
    poste.terminal = False
    code, _out, err = play(poste, "browser")
    assert code == 1 and "profile_dir_of_another_browser" in err and poste.spawned == []


def test_the_browser_refuses_opera_on_the_directory_of_brave(poste: Poste) -> None:
    poste.programs["opera"] = "/usr/bin/opera"
    mounted_profile(poste)
    profile_dir = declare_family(poste, "opera")
    mark_directory(profile_dir, ("brave", "os_crypt"))
    code, _out, err = play(poste, "browser")
    assert code == 1 and "profile_dir_of_another_browser" in err and "Brave" in err and poste.spawned == []


def test_the_browser_starts_on_a_directory_with_no_mark_of_another_product(poste: Poste) -> None:
    mounted_profile(poste)
    profile_dir = declare_family(poste, "chrome")
    mark_directory(profile_dir, ("legacy", "os_crypt"))
    code, _out, err = play(poste, "browser")
    assert code == 0, err
    assert len(poste.spawned) == 1


def test_the_browser_that_already_answers_is_not_refused_for_the_mark_of_its_directory(poste: Poste) -> None:
    mounted_profile(poste)
    mark_directory(declare_family(poste, "chromium"), ("browserjs", "os_crypt"))
    poste.listening.add(9222)
    code, out, _err = play(poste, "browser")
    assert code == 0 and "déjà" in out and poste.spawned == []


def test_check_says_the_declared_family_and_the_product_it_finds(poste: Poste) -> None:
    mounted_profile(poste)
    mark_directory(declare_family(poste, "chromium"), ("browserjs", "os_crypt"))
    poste.listening.add(9222)
    report = report_of(poste, port_user_agent=lambda port: OPERA_UA)
    browser = report["browser"]
    assert browser["declared_family"] == "chromium"
    assert browser["profile_dir_brand"] == "opera" and browser["product_brand"] == "opera"
    assert "Opera" in browser["notice"] and "chromium" in browser["notice"]
    code, out, _err = play(poste, "check", port_user_agent=lambda port: OPERA_UA)
    assert code == 0 and "famille déclarée : chromium" in out and "Opera" in out


def test_check_has_no_notice_when_the_family_and_the_product_agree(poste: Poste) -> None:
    poste.programs["opera"] = "/usr/bin/opera"
    mounted_profile(poste)
    mark_directory(declare_family(poste, "opera"), ("browserjs", "os_crypt"))
    poste.listening.add(9222)
    browser = report_of(poste, port_user_agent=lambda port: OPERA_UA)["browser"]
    assert browser["declared_family"] == "opera" and browser["notice"] is None
    browser = report_of(poste, port_user_agent=lambda port: CHROME_UA)["browser"]
    assert "opera" in browser["notice"]
    browser = report_of(poste)["browser"]
    assert browser["product_brand"] is None and browser["notice"] is None


def test_check_asks_nothing_of_a_port_that_does_not_answer_or_belongs_to_another_account(poste: Poste) -> None:
    mounted_profile(poste)
    asked: list[int] = []

    def agent(port: int) -> str:
        asked.append(port)
        return OPERA_UA

    report_of(poste, port_user_agent=agent)
    assert asked == []
    poste.listening.add(9222)
    poste.foreign_holders[9222] = [poste.euid + 1]
    report_of(poste, port_user_agent=agent)
    assert asked == []


# --- le niveau du poste dans le rapport du premier lancement ----------------------------------------------------------


LEVEL_COMMAND = "mcp-server-diwall-browser-setup normal"
MENU_ENTRY = "Diwall MCP : sécuriser mon poste"


def test_check_says_the_level_is_not_in_place_and_gives_the_command_and_the_menu_entry(poste: Poste) -> None:
    code, out, _err = play(poste, "check")
    assert code == 0
    [line] = [line for line in out.splitlines() if line.startswith("- niveau du poste")]
    assert "niveau normal n'est pas en place" in line and "diwall-mcp" in line
    assert f"`{LEVEL_COMMAND}`" in line and f"« {MENU_ENTRY} »" in line


def test_check_json_carries_the_same_level_fact(poste: Poste) -> None:
    level = report_of(poste)["level"]
    assert level == {"reserved_account": False, "account": "diwall-mcp", "command": LEVEL_COMMAND, "menu_entry": MENU_ENTRY}


def test_check_with_the_reserved_account_sends_to_isolation_for_the_level_reached(poste: Poste) -> None:
    poste.reserved_account = True
    code, out, _err = play(poste, "check")
    assert code == 0
    [line] = [line for line in out.splitlines() if line.startswith("- niveau du poste")]
    assert "diwall-mcp" in line and "`mcp-server-diwall-browser-setup isolation`" in line
    assert LEVEL_COMMAND not in line
    level = report_of(poste)["level"]
    assert level["reserved_account"] is True and level["command"] == "mcp-server-diwall-browser-setup isolation"


def test_check_level_line_changes_nothing_and_runs_no_program(poste: Poste) -> None:
    before = tree(poste.tmp)
    play(poste, "check")
    assert tree(poste.tmp) == before and poste.calls == [] and poste.spawned == []


def test_check_level_line_does_not_replace_the_next_step(poste: Poste) -> None:
    report = report_of(poste)
    assert "create --temporary" in report["next_step"]["command"]


def test_the_menu_entry_named_by_the_report_is_the_one_the_package_installs() -> None:
    desktop = Path(__file__).resolve().parents[1] / "data" / "fr.davalan.mcp-server-diwall-browser.desktop"
    names = dict(line.split("=", 1) for line in desktop.read_text(encoding="utf-8").splitlines() if line.startswith("Name"))
    for language, key in (("fr", "Name[fr]"), ("en", "Name"), ("de", "Name[de]"), ("es", "Name[es]"), ("zh", "Name[zh_CN]")):
        assert names[key] == i18n.text("menu_entry_name", language), language
    exec_line = next(line for line in desktop.read_text(encoding="utf-8").splitlines() if line.startswith("Exec="))
    assert exec_line == "Exec=" + LEVEL_COMMAND + " --pause"



def test_check_names_the_confirmation_program_the_server_would_run_not_the_first_one_in_the_path(poste: Poste) -> None:
    """A ``kdialog`` of the user in the PATH is not the one the server runs: the report must not announce it."""
    untrusted = report_of(poste, which=lambda name: f"/opt/u/bin/{name}" if name in ("kdialog", "zenity") else poste.programs.get(name), window_which=lambda name: None)
    assert untrusted["confirmation_window"] == {"tool": None}
    only_zenity = report_of(poste, window_which=lambda name: f"/usr/bin/{name}" if name == "zenity" else None)
    assert only_zenity["confirmation_window"] == {"tool": "zenity"}
