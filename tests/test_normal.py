"""`setup normal` : la mise en place du niveau normal et son retrait, sur un poste simulé qui change d'état à chaque commande jouée."""

from __future__ import annotations

import io
import json
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from mcp_server_diwall_browser import i18n, isolation, normal
from mcp_server_diwall_browser.isolation import CLOSED_BY_KERNEL, CLOSED_BY_SERVER, OPEN, Finding, Report

ACCOUNT = "diwall-mcp"
SETUP = "mcp-server-diwall-browser-setup"
VOLUME_DIR = "/var/lib/diwall-mcp"
CRYPT = "/var/lib/diwall-mcp/Main.enc"
MOUNT = "/var/lib/diwall-mcp/Main"
SOCKET_UNIT = "/etc/systemd/system/mcp-server-diwall-browser.socket"
SERVICE_UNIT = "/etc/systemd/system/mcp-server-diwall-browser@.service"
PORT_UNIT = "/etc/systemd/system/mcp-server-diwall-browser-port.service"
RULE = "/etc/nftables.d/diwall-mcp.nft"
NFT_CONF = "/etc/nftables.conf"
INCLUDE = 'include "/etc/nftables.d/diwall-mcp.nft"'
RECORD = Path("/srv/alice/.config/mcp-server-diwall-browser/niveau-normal.json")
DEBIAN = 'PRETTY_NAME="Debian GNU/Linux 13"\nID=debian\n'
UBUNTU = 'NAME="Ubuntu"\nID=ubuntu\nID_LIKE=debian\n'
FEDORA = 'NAME="Fedora Linux"\nID=fedora\n'


class Poste:
    """Un poste : il garde ce que les commandes ont posé et ne sait rien d'autre."""

    def __init__(self, *, environ: dict[str, str] | None = None) -> None:
        self.environ = {"LANG": "fr_FR.UTF-8", "DISPLAY": ":0", **(environ or {})}
        self.profile_language: str | None = None
        self.operator = "alice"
        self.groups = ("alice", "sudo")
        self.terminal = True
        self.accounts: dict[str, set[str]] = {}
        self.group_names = {"alice", "sudo", "users"}
        self.files: dict[str, str] = {"/etc/os-release": DEBIAN, NFT_CONF: "#!/usr/sbin/nft -f\nflush ruleset\n"}
        self.dirs: dict[str, str] = {}
        self.crypt = False
        self.mounted = False
        self.close_stuck = False
        self.browser_up = False
        self.xhost: set[str] = set()
        self.active: set[str] = set()
        self.enabled: set[str] = set()
        self.table = False
        self.packages = {"socat", "x11-xserver-utils", "nftables"}
        self.browsers = {"chromium"}
        self.commands: list[tuple[list[str], str | None, bool]] = []
        self.prompts: list[str] = []
        self.answers = ["oui"]
        self.slept: list[float] = []
        self.bridge_answers: list[dict[str, Any] | None] | None = None
        self.interrupt_on: tuple[str, ...] | None = None
        self.level_override: str | None = None
        self.stamp_value = "20261115-100000"
        self.columns = 0

    # --- ce que la commande lit -------------------------------------------------------------------

    def read_text(self, path: str) -> str | None:
        return self.files.get(path)

    def is_dir(self, path: str) -> bool:
        return path in self.dirs or (path == CRYPT and self.crypt) or (path == MOUNT and self.crypt)

    def owner_uid(self, path: str) -> int | None:
        owner = self.dirs.get(path)
        return None if owner is None else self.uid_of(owner)

    def uid_of(self, name: str) -> int:
        return 1000 if name == ACCOUNT else 1002

    def is_mounted(self, path: str) -> bool:
        return self.mounted and path == MOUNT

    def listener_uids(self, port: int) -> list[int]:
        return [1000] if self.browser_up and port == 9222 else []

    def which(self, name: str) -> str | None:
        if name in ("sudo", "adduser", "deluser", "systemctl", "apt-get", "gpasswd", "id", "getent", "pkill"):
            return f"/usr/bin/{name}"
        if name == "xhost":
            return "/usr/bin/xhost" if "x11-xserver-utils" in self.packages else None
        if name == "socat":
            return "/usr/bin/socat" if "socat" in self.packages else None
        if name == "nft":
            return "/usr/sbin/nft" if "nftables" in self.packages else None
        return f"/usr/bin/{name}" if name in self.browsers else None

    def bridge_status(self, path: str) -> dict[str, Any] | None:
        if self.bridge_answers is not None:
            return self.bridge_answers.pop(0) if self.bridge_answers else None
        if "mcp-server-diwall-browser.socket" in self.active and self.mounted and self.browser_up:
            return {"encrypted_directory": {"state": "mounted"}, "browser": {"attached": True, "product": "Chrome"}}
        return None

    def write_record(self, path: Path, text: str) -> None:
        self.files[str(path)] = text
        self.record_mode = 0o600

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)

    def stamp(self) -> str:
        return self.stamp_value

    def is_terminal(self) -> bool:
        return self.terminal

    def prompt(self, question: str) -> str:
        self.prompts.append(question)
        return self.answers.pop(0) if self.answers else ""

    def isolation_report(self, account: str, port: int) -> Report | None:
        closed = self.complete() and self.level_override != "reckless"
        by_kernel = (1, 2, 3, 5, 6, 8)
        findings = [
            Finding(route, f"voie {route}", (CLOSED_BY_KERNEL if route in by_kernel else CLOSED_BY_SERVER) if closed and route in (*by_kernel, 4) else OPEN, "…")
            for route in range(1, 11)
        ]
        level = isolation.level_of(findings)
        return Report("alice", 1002, account, 1000, port, findings, level)

    def complete(self) -> bool:
        return (
            ACCOUNT in self.accounts
            and self.mounted
            and self.table
            and "mcp-server-diwall-browser.socket" in self.active
            and self.browser_up
        )

    # --- ce que les commandes changent -------------------------------------------------------------

    def run(self, argv: Sequence[str], input_text: str | None = None, capture: bool = False) -> normal.Outcome:
        argv = list(argv)
        self.commands.append((argv, input_text, not capture))
        if self.interrupt_on and tuple(argv[: len(self.interrupt_on)]) == self.interrupt_on:
            self.interrupt_on = None
            raise KeyboardInterrupt
        head = argv[1:] if argv[0] == "sudo" and argv[1:2] != ["-iu"] else argv
        if argv[0] == "sudo" and argv[1:2] == ["-iu"]:
            return self.as_account(argv[3:])
        name = head[0]
        if name == "id" and head[1] == "-u":
            return normal.Outcome(0 if head[2] in self.accounts else 1, f"{self.uid_of(head[2])}\n")
        if name == "id" and head[1] == "-nG":
            who = head[2]
            return normal.Outcome(0 if who in self.accounts else 1, " ".join(sorted(self.accounts.get(who, ()))) + "\n")
        if name == "getent":
            return normal.Outcome(0 if head[2] in self.group_names else 2, "")
        if name == "systemctl":
            return self.systemctl(head[1:])
        if name == "xhost":
            return self.run_xhost(head[1:])
        if name == "apt-get":
            if head[1] == "install":
                self.packages |= set(head[3:])
            elif head[1] == "remove":
                self.packages -= set(head[3:])
            return normal.Outcome(0)
        if name == "adduser":
            self.accounts[ACCOUNT] = {ACCOUNT, "users"}
            self.group_names.add(ACCOUNT)
            return normal.Outcome(0)
        if name == "gpasswd":
            self.accounts[ACCOUNT].discard("users")
            return normal.Outcome(0)
        if name == "install":
            return self.install(head[1:], input_text)
        if name == "tee":
            self.files[head[1]] = input_text or ""
            return normal.Outcome(0, input_text or "")
        if name == "cp":
            self.files[head[-1]] = self.files[head[-2]]
            return normal.Outcome(0)
        if name == "rm":
            self.remove(head[1:])
            return normal.Outcome(0)
        if name == "rmdir":
            self.dirs.pop(head[-1], None)
            return normal.Outcome(0)
        if name == "pkill":
            self.browser_up = False
            return normal.Outcome(0)
        if name == "deluser":
            self.accounts.pop(ACCOUNT, None)
            self.group_names.discard(ACCOUNT)
            return normal.Outcome(0)
        if name == "/usr/sbin/nft":
            return self.nft(head[1:])
        raise AssertionError(f"commande inconnue du poste simulé : {argv}")

    def as_account(self, argv: list[str]) -> normal.Outcome:
        if argv[0] == "env":
            argv = argv[2:]
        assert argv[0] == SETUP
        verb = argv[1]
        if verb == "create":
            self.crypt = True
            self.mounted = True
            self.dirs[VOLUME_DIR] = ACCOUNT
        elif verb == "open":
            self.mounted = True
        elif verb == "language":
            self.profile_language = argv[2]
        elif verb == "browser":
            self.browser_up = True
        elif verb == "close":
            self.browser_up = False
            self.mounted = self.close_stuck
        return normal.Outcome(0)

    def systemctl(self, args: list[str]) -> normal.Outcome:
        verb = args[0]
        if verb == "is-active":
            return normal.Outcome(0 if args[1] in self.active else 3, "active\n" if args[1] in self.active else "inactive\n")
        if verb == "is-enabled":
            return normal.Outcome(0 if args[1] in self.enabled else 1, "enabled\n" if args[1] in self.enabled else "disabled\n")
        if verb == "enable":
            for unit in args[2:] if args[1] == "--now" else args[1:]:
                self.enabled.add(unit)
                if args[1] == "--now":
                    self.active.add(unit)
                    if unit.endswith("-port.service"):
                        self.table = True
        elif verb == "disable":
            for unit in args[2:] if args[1] == "--now" else args[1:]:
                self.enabled.discard(unit)
                self.active.discard(unit)
        elif verb == "restart":
            self.active.add(args[1])
            if args[1].endswith("-port.service"):
                self.table = True
        return normal.Outcome(0)

    def run_xhost(self, args: list[str]) -> normal.Outcome:
        if not args:
            return normal.Outcome(0, "access control enabled, only authorized clients can connect\n" + "".join(f"{x}\n" for x in sorted(self.xhost)))
        entry = args[0][1:]
        (self.xhost.add if args[0].startswith("+") else self.xhost.discard)(entry)
        return normal.Outcome(0)

    def install(self, args: list[str], input_text: str | None) -> normal.Outcome:
        if "-d" in args:
            self.dirs[args[-1]] = ACCOUNT if ACCOUNT in args else "root"
            return normal.Outcome(0)
        path = args[-1]
        self.files[path] = input_text or ""
        return normal.Outcome(0)

    def remove(self, args: list[str]) -> None:
        for path in [a for a in args if a.startswith("/")]:
            for known in [k for k in self.files if k == path or k.startswith(path + "/")]:
                del self.files[known]
            for known in [k for k in self.dirs if k == path or k.startswith(path + "/")]:
                del self.dirs[known]
            if path == VOLUME_DIR:
                self.crypt = False

    def nft(self, args: list[str]) -> normal.Outcome:
        if args[:2] == ["-f", RULE]:
            self.table = True
        elif args[:3] == ["delete", "table", "inet"]:
            self.table = False
        elif args[:3] == ["list", "table", "inet"]:
            return normal.Outcome(0 if self.table else 1, "table inet diwall_mcp {\n}\n" if self.table else "")
        return normal.Outcome(0)

    # --- l'assemblage -------------------------------------------------------------------------------

    def system(self) -> normal.System:
        return normal.System(
            environ=self.environ,
            euid=1002,
            operator=self.operator,
            groups=self.groups,
            run=self.run,
            read_text=self.read_text,
            is_dir=self.is_dir,
            owner_uid=self.owner_uid,
            is_mounted=self.is_mounted,
            listener_uids=self.listener_uids,
            bridge_status=self.bridge_status,
            which=self.which,
            write_record=self.write_record,
            sleep=self.sleep,
            stamp=self.stamp,
            is_terminal=self.is_terminal,
            prompt=self.prompt,
            record_path=RECORD,
            families=(("chrome", ("google-chrome", "google-chrome-stable")), ("chromium", ("chromium", "chromium-browser")), ("brave", ("brave-browser",))),
            isolation_report=self.isolation_report,
            columns=lambda: self.columns,
        )

    def play(self, *, remove: bool = False, pause: bool = False) -> str:
        out = io.StringIO()
        normal.run(self.system(), out, remove=remove, pause=pause)
        return out.getvalue()

    def mutations(self) -> list[list[str]]:
        """Les commandes qui changent le poste : tout `sudo` sauf les lectures de `nft`, et `xhost` avec un argument."""
        result = []
        for argv, _input, _interactive in self.commands:
            if argv[:2] == ["sudo", "/usr/sbin/nft"] and ("list" in argv or "-c" in argv):
                continue
            if argv[0] == "sudo" or (argv[0] == "xhost" and len(argv) > 1):
                result.append(argv)
        return result

    def snapshot(self) -> dict[str, Any]:
        return {
            "accounts": {k: sorted(v) for k, v in self.accounts.items()},
            "files": dict(self.files),
            "dirs": dict(self.dirs),
            "mounted": self.mounted,
            "crypt": self.crypt,
            "browser": self.browser_up,
            "xhost": sorted(self.xhost),
            "active": sorted(self.active),
            "enabled": sorted(self.enabled),
            "table": self.table,
            "packages": sorted(self.packages),
        }


def departure_lines(out: str, language: str) -> list[str]:
    """Les trois lignes de l'état de départ, reconnues par le début de leur phrase dans la langue."""
    table = i18n.subset(language, "normal_")
    starts = [table[key].split("{")[0] for key in ("now", "target", "change")]
    return [next(line for line in out.splitlines() if line.startswith(start)) for start in starts]


def refusal(poste: Poste, **options: bool) -> normal.NormalRefused:
    with pytest.raises(normal.NormalRefused) as caught:
        poste.play(**options)
    return caught.value


# --- les refus -------------------------------------------------------------------------------------


def test_without_a_terminal_nothing_is_done() -> None:
    poste = Poste()
    poste.terminal = False
    assert refusal(poste).code == "no_terminal"
    assert poste.commands == []


def test_as_root_nothing_is_done() -> None:
    poste = Poste()
    poste.operator = "root"
    poste.groups = ("root",)
    assert refusal(poste).code == "running_as_root"
    assert poste.mutations() == []


def test_without_an_administrator_account_nothing_is_done() -> None:
    poste = Poste()
    poste.groups = ("alice", "users")
    assert refusal(poste).code == "not_administrator"
    assert poste.mutations() == []


@pytest.mark.parametrize("release", [FEDORA, "ID=arch\n", ""])
def test_on_a_system_that_is_not_debian_or_a_derivative_nothing_is_done(release: str) -> None:
    poste = Poste()
    poste.files["/etc/os-release"] = release
    assert refusal(poste).code == "unsupported_system"
    assert poste.mutations() == []


def test_ubuntu_is_a_derivative_and_is_accepted() -> None:
    poste = Poste()
    poste.files["/etc/os-release"] = UBUNTU
    assert "Niveau atteint : normal" in poste.play()


def test_without_a_screen_nothing_is_done() -> None:
    poste = Poste(environ={"DISPLAY": ""})
    assert refusal(poste).code == "no_display"
    assert poste.mutations() == []


def test_without_a_browser_of_the_chromium_family_nothing_is_done() -> None:
    poste = Poste()
    poste.browsers = set()
    caught = refusal(poste)
    assert caught.code == "no_browser"
    assert "apt install chromium" in caught.message
    assert poste.mutations() == []


def test_without_a_group_of_the_name_of_the_account_nothing_is_done() -> None:
    poste = Poste()
    poste.group_names.discard("alice")
    assert refusal(poste).code == "no_private_group"
    assert poste.mutations() == []


def test_without_sudo_nothing_is_done() -> None:
    poste = Poste()
    original = poste.which
    poste.which = lambda name: None if name == "sudo" else original(name)  # type: ignore[method-assign]
    assert refusal(poste).code == "no_sudo"
    assert poste.mutations() == []


@pytest.mark.parametrize("group", ["sudo", "admin", "wheel", "disk", "input", "docker"])
def test_an_existing_account_with_a_privileged_group_is_refused(group: str) -> None:
    poste = Poste()
    poste.accounts[ACCOUNT] = {ACCOUNT, group}
    caught = refusal(poste)
    assert caught.code == "account_privileged"
    assert group in caught.message
    assert poste.mutations() == []


# --- les langues -----------------------------------------------------------------------------------


def test_every_message_exists_in_the_five_languages_with_the_same_fields() -> None:
    fields = lambda text: sorted(re.findall(r"\{[a-z_0-9]*\}", text))  # noqa: E731
    base = i18n.subset("fr", "normal_")
    assert set(i18n.LANGUAGES) == {"fr", "en", "de", "es", "zh"}
    for language in i18n.LANGUAGES:
        table = i18n.subset(language, "normal_")
        assert set(table) == set(base), language
        for key, text in table.items():
            assert fields(text) == fields(base[key]), (language, key)
            assert text.strip(), (language, key)


@pytest.mark.parametrize(
    ("environ", "language"),
    [
        ({"LANG": "fr_FR.UTF-8"}, "fr"),
        ({"LANG": "en_GB.UTF-8"}, "en"),
        ({"LANG": "de_DE.UTF-8"}, "de"),
        ({"LANG": "es_ES.UTF-8"}, "es"),
        ({"LANG": "zh_CN.UTF-8"}, "zh"),
        ({"LANG": "zh_TW.UTF-8"}, "zh"),
        ({"LANG": "ja_JP.UTF-8"}, "en"),
        ({"LANG": "C"}, "en"),
        ({"LANG": "POSIX"}, "en"),
        ({}, "en"),
        ({"LANG": "fr_FR.UTF-8", "LC_MESSAGES": "de_DE.UTF-8"}, "de"),
        ({"LANG": "fr_FR.UTF-8", "LC_MESSAGES": "de_DE.UTF-8", "LC_ALL": "es_ES.UTF-8"}, "es"),
        ({"LANG": "en_US", "LC_ALL": "C"}, "en"),
    ],
)
def test_the_language_is_the_one_of_the_system_or_english(environ: dict[str, str], language: str) -> None:
    assert i18n.language_of_locale(environ) == language


@pytest.mark.parametrize("language", ["fr", "en", "de", "es", "zh"])
def test_the_three_lines_of_the_departure_use_no_jargon(language: str) -> None:
    poste = Poste(environ={"LANG": f"{language}_XX.UTF-8"})
    poste.answers = ["nope"]
    lines = departure_lines(poste.play(), language)
    assert len(lines) == 3
    for line in lines:
        assert not re.search(r"socket|uid|unit|unité|einheit|unidad|systemd|nftables", line, re.IGNORECASE), line


@pytest.mark.parametrize(("language", "marker"), [("fr", "Étape 1 sur 8"), ("en", "Step 1 of 8"), ("de", "Schritt 1 von 8"), ("es", "Paso 1 de 8"), ("zh", "第 1 步，共 8 步")])
def test_the_steps_are_announced_in_the_language_of_the_system(language: str, marker: str) -> None:
    poste = Poste(environ={"LANG": f"{language}_XX.UTF-8"})
    poste.answers = ["yes" if language == "en" else {"fr": "oui", "de": "ja", "es": "sí", "zh": "是"}[language]]
    assert marker in poste.play()


# --- l'état de départ et la confirmation -----------------------------------------------------------


def test_the_departure_says_the_level_now_the_level_aimed_and_what_changes() -> None:
    poste = Poste()
    poste.answers = ["non"]
    lines = departure_lines(poste.play(), "fr")
    assert "inconscient" in lines[0] and "normal" in lines[1]
    assert len(lines[2]) > 60


def test_the_command_lists_what_it_will_create_then_asks() -> None:
    poste = Poste()
    poste.answers = ["non"]
    out = poste.play()
    assert ACCOUNT in out and VOLUME_DIR in out and RULE in out and str(RECORD) in out
    assert len(poste.prompts) == 1


def test_a_missing_tool_is_named_in_the_list() -> None:
    poste = Poste()
    poste.packages = {"nftables"}
    poste.answers = ["non"]
    out = poste.play()
    assert "socat" in out and "x11-xserver-utils" in out


@pytest.mark.parametrize("answer", ["non", "", "no", "peut-être", "n"])
def test_an_answer_that_is_not_a_yes_stops_without_changing_anything(answer: str) -> None:
    poste = Poste()
    poste.answers = [answer]
    out = poste.play()
    assert poste.mutations() == []
    assert RECORD.as_posix() not in poste.files
    assert "Rien n'a été changé" in out


@pytest.mark.parametrize("answer", ["oui", "o", "OUI", " oui ", "yes", "y", "ja", "sí", "si"])
def test_a_yes_in_any_of_the_four_languages_goes_on(answer: str) -> None:
    poste = Poste()
    poste.answers = [answer]
    assert "Niveau atteint : normal" in poste.play()


# --- le parcours depuis l'état inconscient ---------------------------------------------------------


def test_from_the_reckless_poste_it_reaches_the_normal_level_in_eight_announced_steps() -> None:
    poste = Poste()
    out = poste.play()
    numbers = re.findall(r"Étape (\d) sur 8", out)
    assert numbers == [str(n) for n in range(1, 9)]
    assert "Niveau atteint : normal" in out
    assert poste.accounts[ACCOUNT] == {ACCOUNT}
    assert poste.dirs[VOLUME_DIR] == ACCOUNT
    assert poste.crypt and poste.mounted and poste.browser_up
    assert poste.xhost == {"SI:localuser:diwall-mcp"}
    assert {SOCKET_UNIT, SERVICE_UNIT, PORT_UNIT, RULE} <= set(poste.files)
    assert "mcp-server-diwall-browser.socket" in poste.active
    assert poste.table


def test_each_step_says_why_before_the_command() -> None:
    poste = Poste()
    out = poste.play()
    lines = out.splitlines()
    for index, line in enumerate(lines):
        if re.match(r"Étape \d sur 8", line):
            assert lines[index + 1].startswith("  "), line
            assert lines[index + 1].strip()


def test_the_client_line_to_copy_is_given_at_the_end() -> None:
    out = Poste().play()
    assert "socat STDIO UNIX-CONNECT:/run/mcp-server-diwall-browser/mcp.sock" in out
    assert out.index("Niveau atteint : normal") < out.index("UNIX-CONNECT")


def test_the_accounts_and_the_files_are_the_ones_of_the_page() -> None:
    poste = Poste()
    poste.play()
    assert "SocketGroup=alice" in poste.files[SOCKET_UNIT]
    assert "SocketMode=0660" in poste.files[SOCKET_UNIT] and "Accept=yes" in poste.files[SOCKET_UNIT]
    service = poste.files[SERVICE_UNIT]
    assert "User=diwall-mcp" in service and "Environment=DISPLAY=:0" in service and "NoNewPrivileges=yes" in service
    assert "StandardInput=socket" in service and "WorkingDirectory=~" in service
    rule = poste.files[RULE]
    assert 'oifname "lo" tcp dport 9222 meta skuid != "diwall-mcp" reject with icmpx type admin-prohibited' in rule
    assert "flush ruleset" not in rule
    assert rule.index("delete table inet diwall_mcp") < rule.index("chain output")


def test_the_volume_is_created_and_opened_by_the_account_in_the_terminal_of_the_user() -> None:
    poste = Poste()
    poste.play()
    created = [c for c in poste.commands if c[0][:3] == ["sudo", "-iu", ACCOUNT] and "create" in c[0]]
    assert len(created) == 1
    argv, stdin, interactive = created[0]
    assert argv[3:] == ["env", "LC_MESSAGES=fr", SETUP, "create", "--crypt-dir", CRYPT, "--mount-dir", MOUNT, "--browser", "chromium"]
    assert interactive and stdin is None


def test_no_command_receives_anything_typed_by_the_user_or_a_password() -> None:
    poste = Poste()
    poste.answers = ["oui"]
    poste.play()
    typed = {"oui"}
    for argv, stdin, _interactive in poste.commands:
        assert not (typed & set(argv)), argv
        if stdin is not None:
            assert stdin not in typed
            assert argv[0] == "sudo" and argv[1] in ("install", "tee"), argv
    assert len(poste.prompts) == 1


def test_the_record_holds_what_was_made_and_no_secret() -> None:
    poste = Poste()
    poste.play()
    record = json.loads(poste.files[str(RECORD)])
    assert record["account"] == ACCOUNT
    assert RULE in record["files"] and SOCKET_UNIT in record["files"]
    assert record["display"] == ":0"
    text = poste.files[str(RECORD)].lower()
    assert "password" not in text and "mot de passe" not in text and "master" not in text


def test_the_browser_is_chromium_then_brave_then_chrome() -> None:
    for installed, family in (({"chromium", "brave-browser", "google-chrome"}, "chromium"), ({"brave-browser", "google-chrome"}, "brave"), ({"google-chrome"}, "chrome")):
        poste = Poste()
        poste.browsers = installed
        poste.play()
        created = [c[0] for c in poste.commands if "create" in c[0]]
        assert created[0][-1] == family


def test_with_only_chrome_the_terms_window_is_said() -> None:
    poste = Poste()
    poste.browsers = {"google-chrome"}
    out = poste.play()
    assert "conditions d'utilisation" in out


def test_a_missing_tool_is_installed_before_the_first_step_and_recorded() -> None:
    poste = Poste()
    poste.packages = {"nftables", "x11-xserver-utils"}
    out = poste.play()
    installs = [c[0] for c in poste.commands if c[0][:3] == ["sudo", "apt-get", "install"]]
    assert installs == [["sudo", "apt-get", "install", "-y", "socat"]]
    assert out.index("socat") < out.index("Étape 1 sur 8")
    assert json.loads(poste.files[str(RECORD)])["packages"] == ["socat"]


def test_the_display_of_the_session_is_the_one_given_to_the_bridge_and_the_browser() -> None:
    poste = Poste(environ={"DISPLAY": ":1", "WAYLAND_DISPLAY": "wayland-0"})
    poste.play()
    assert "Environment=DISPLAY=:1" in poste.files[SERVICE_UNIT]
    browser = [c[0] for c in poste.commands if c[0][-1:] == ["browser"]]
    assert browser == [["sudo", "-iu", ACCOUNT, "env", "DISPLAY=:1", SETUP, "browser"]]


def test_a_wayland_session_without_xwayland_is_refused() -> None:
    poste = Poste(environ={"DISPLAY": "", "WAYLAND_DISPLAY": "wayland-0"})
    assert refusal(poste).code == "no_display"


# --- la règle du port ------------------------------------------------------------------------------


def test_the_rule_is_loaded_alone_and_the_firewall_of_the_user_is_not_touched_when_the_service_is_off() -> None:
    poste = Poste()
    conf = poste.files[NFT_CONF]
    poste.play()
    assert poste.files[NFT_CONF] == conf
    assert "nftables.service" not in poste.active and "nftables.service" not in poste.enabled
    assert poste.table
    assert "mcp-server-diwall-browser-port.service" in poste.enabled


def test_the_rule_is_included_once_when_the_service_is_active() -> None:
    poste = Poste()
    poste.active.add("nftables.service")
    poste.play()
    assert poste.files[NFT_CONF].count(INCLUDE) == 1
    again = Poste()
    again.active.add("nftables.service")
    again.files = dict(poste.files)
    again.__dict__.update({k: v for k, v in poste.__dict__.items() if k in ("accounts", "dirs", "crypt", "mounted", "browser_up", "xhost", "active", "enabled", "table")})
    again.play()
    assert again.files[NFT_CONF].count(INCLUDE) == 1


def test_the_rule_is_included_when_the_service_is_only_enabled() -> None:
    poste = Poste()
    poste.enabled.add("nftables.service")
    poste.play()
    assert INCLUDE in poste.files[NFT_CONF]


def test_the_service_is_never_activated_by_the_command() -> None:
    poste = Poste()
    poste.play()
    for argv, _stdin, _interactive in poste.commands:
        assert not ({"enable", "start", "restart", "reload"} & set(argv) and "nftables.service" in argv), argv


def test_the_rule_is_checked_before_it_is_loaded() -> None:
    poste = Poste()
    poste.play()
    flat = [c[0] for c in poste.commands]
    check = flat.index(["sudo", "/usr/sbin/nft", "-c", "-f", RULE])
    load = flat.index(["sudo", "systemctl", "enable", "--now", "mcp-server-diwall-browser-port.service"])
    assert check < load


# --- l'idempotence et la reprise -------------------------------------------------------------------


def test_run_twice_the_second_time_changes_nothing() -> None:
    poste = Poste()
    poste.play()
    before = poste.snapshot()
    poste.commands.clear()
    poste.answers = ["oui"]
    out = poste.play()
    assert poste.mutations() == []
    assert poste.snapshot() == before
    assert out.count("-> déjà en place") == 7
    assert "Niveau atteint : normal" in out


def test_a_partial_poste_like_the_one_of_the_page_is_resumed_not_duplicated() -> None:
    poste = Poste()
    poste.play()
    # L'état du poste de développement : le compte, le pont et la règle écrite, mais ni répertoire chiffré, ni règle chargée, ni navigateur.
    poste.crypt = False
    poste.mounted = False
    poste.browser_up = False
    poste.table = False
    poste.xhost.clear()
    poste.active.discard("mcp-server-diwall-browser-port.service")
    del poste.dirs[VOLUME_DIR]
    files = {k: v for k, v in poste.files.items() if k in (SOCKET_UNIT, SERVICE_UNIT, RULE, PORT_UNIT)}
    poste.commands.clear()
    poste.answers = ["oui"]
    out = poste.play()
    assert "Niveau atteint : normal" in out
    flat = poste.mutations()
    assert not any("adduser" in c for c in flat)
    assert not any(c[:2] == ["sudo", "install"] and c[-1] in (SOCKET_UNIT, SERVICE_UNIT, RULE) for c in flat)
    assert any("create" in c for c in flat)
    for path, text in files.items():
        assert poste.files[path] == text
        assert not any(k.startswith(path + ".avant-") for k in poste.files)


def test_an_existing_volume_that_is_closed_is_opened_not_created() -> None:
    poste = Poste()
    poste.play()
    poste.mounted = False
    poste.browser_up = False
    poste.commands.clear()
    poste.answers = ["oui"]
    poste.play()
    verbs = [c[0][c[0].index(SETUP) + 1] for c in poste.commands if c[0][:3] == ["sudo", "-iu", ACCOUNT] and SETUP in c[0]]
    assert "open" in verbs and "create" not in verbs


def test_a_file_that_differs_is_copied_aside_then_rewritten() -> None:
    poste = Poste()
    poste.play()
    poste.files[SOCKET_UNIT] = "[Socket]\nSocketGroup=autre\n"
    poste.commands.clear()
    poste.answers = ["oui"]
    poste.play()
    assert poste.files[SOCKET_UNIT + ".avant-20261115-100000"] == "[Socket]\nSocketGroup=autre\n"
    assert "SocketGroup=alice" in poste.files[SOCKET_UNIT]
    assert json.loads(poste.files[str(RECORD)])["backups"] == [SOCKET_UNIT + ".avant-20261115-100000"]


def test_a_session_with_another_display_rewrites_the_unit_and_gives_the_access_again() -> None:
    poste = Poste()
    poste.play()
    poste.environ["DISPLAY"] = ":1"
    poste.xhost.clear()
    poste.commands.clear()
    poste.answers = ["oui"]
    poste.play()
    assert "Environment=DISPLAY=:1" in poste.files[SERVICE_UNIT]
    assert poste.xhost == {"SI:localuser:diwall-mcp"}


def test_an_interruption_says_how_to_go_on_and_the_rerun_resumes() -> None:
    poste = Poste()
    poste.interrupt_on = ("sudo", "-iu", ACCOUNT, "env", "LC_MESSAGES=fr", SETUP, "create")
    with pytest.raises(normal.Interrupted) as caught:
        poste.play()
    assert "relancez" in caught.value.message.lower()
    assert ACCOUNT in poste.accounts and not poste.crypt
    poste.commands.clear()
    poste.answers = ["oui"]
    out = poste.play()
    assert "Niveau atteint : normal" in out
    assert not any("adduser" in c for c in [" ".join(c[0]) for c in poste.commands])


def test_a_failing_command_stops_the_run_and_says_which_step() -> None:
    poste = Poste()
    original = poste.run

    def failing(argv: Sequence[str], input_text: str | None = None, capture: bool = False) -> normal.Outcome:
        if list(argv[:3]) == ["sudo", "systemctl", "daemon-reload"]:
            poste.commands.append((list(argv), input_text, not capture))
            return normal.Outcome(1, "")
        return original(argv, input_text, capture)

    poste.run = failing  # type: ignore[method-assign]
    caught = refusal(poste)
    assert caught.code == "step_failed"
    assert "5" in caught.message


# --- la sonde et le rapport ------------------------------------------------------------------------


def test_the_probe_is_tried_three_times_then_the_run_stops() -> None:
    poste = Poste()
    poste.bridge_answers = [None, None, None]
    caught = refusal(poste)
    assert caught.code == "bridge_unreachable"
    assert len(poste.slept) >= 2


def test_the_probe_that_answers_late_goes_on() -> None:
    poste = Poste()
    poste.bridge_answers = [None, {"encrypted_directory": {"state": "mounted"}, "browser": {"attached": True}}]
    assert "Niveau atteint : normal" in poste.play()


def test_a_probe_that_finds_the_volume_closed_is_not_a_success() -> None:
    poste = Poste()
    poste.bridge_answers = [{"encrypted_directory": {"state": "closed"}, "browser": {"attached": False}}] * 3
    assert refusal(poste).code == "bridge_unreachable"


def test_a_level_not_reached_says_what_is_missing_and_never_says_normal() -> None:
    poste = Poste()
    poste.level_override = "reckless"
    out = io.StringIO()
    with pytest.raises(normal.NormalRefused) as caught:
        normal.run(poste.system(), out)
    assert caught.value.code == "level_not_reached"
    assert "Niveau atteint : normal" not in out.getvalue()
    assert "inconscient" in out.getvalue()


# --- le retrait ------------------------------------------------------------------------------------


def test_the_removal_gives_back_the_poste_as_it_was() -> None:
    poste = Poste()
    start = poste.snapshot()
    poste.play()
    poste.answers = ["supprimer"]
    poste.commands.clear()
    out = poste.play(remove=True)
    assert poste.snapshot() == start
    assert "inconscient" in out


def test_the_removal_goes_back_in_the_reverse_order() -> None:
    poste = Poste()
    poste.play()
    poste.answers = ["supprimer"]
    poste.commands.clear()
    poste.play(remove=True)
    flat = [" ".join(c) for c in poste.mutations()]
    index = lambda needle: next(i for i, c in enumerate(flat) if needle in c)  # noqa: E731
    assert index("xhost -SI") < index(f"{SETUP} close") < index("disable --now mcp-server-diwall-browser.socket")
    assert index("disable --now mcp-server-diwall-browser.socket") < index("deluser --remove-home")
    assert index("deluser --remove-home") < index(f"rm -r --one-file-system {VOLUME_DIR}")


def test_the_removal_stops_when_the_volume_stays_mounted_and_deletes_nothing_through_the_mount() -> None:
    poste = Poste()
    poste.play()
    poste.answers = ["supprimer"]
    poste.commands.clear()
    poste.close_stuck = True
    with pytest.raises(normal.NormalRefused) as caught:
        poste.play(remove=True)
    assert caught.value.code == "removal_failed"
    flat = [" ".join(c) for c in poste.mutations()]
    assert not any(c.startswith(("sudo rm -r", "rm -r")) or "deluser" in c for c in flat)
    assert poste.accounts and poste.mounted


def test_the_removal_asks_to_type_the_word_and_a_wrong_word_removes_nothing() -> None:
    poste = Poste()
    poste.play()
    after = poste.snapshot()
    poste.commands.clear()
    for wrong in ["oui", "", "non"]:
        poste.answers = [wrong]
        out = poste.play(remove=True)
        assert poste.snapshot() == after
        assert "Rien n'a été supprimé" in out
        assert poste.mutations() == []
    assert "supprimer" in poste.prompts[-1]


@pytest.mark.parametrize(("language", "word"), [("fr", "supprimer"), ("en", "delete"), ("de", "löschen"), ("es", "borrar"), ("zh", "删除")])
def test_the_word_to_type_follows_the_language(language: str, word: str) -> None:
    first = Poste(environ={"LANG": f"{language}_XX.UTF-8"})
    first.answers = [{"fr": "oui", "en": "yes", "de": "ja", "es": "sí", "zh": "是"}[language]]
    first.play()
    first.answers = [word]
    first.commands.clear()
    first.play(remove=True)
    assert not first.accounts


def test_the_removal_on_a_poste_without_the_level_does_nothing() -> None:
    poste = Poste()
    poste.answers = []
    out = poste.play(remove=True)
    assert poste.mutations() == []
    assert "aucun" in out.lower() or "rien" in out.lower()


def test_the_removal_takes_back_the_tool_the_command_installed_and_the_include_line() -> None:
    poste = Poste()
    poste.packages = {"nftables", "x11-xserver-utils"}
    poste.active.add("nftables.service")
    conf = poste.files[NFT_CONF]
    poste.play()
    assert INCLUDE in poste.files[NFT_CONF] and "socat" in poste.packages
    poste.answers = ["supprimer"]
    poste.play(remove=True)
    assert poste.files[NFT_CONF] == conf
    assert "socat" not in poste.packages
    assert not [path for path in poste.files if path.startswith(NFT_CONF + ".avant-")]


def test_the_copy_of_the_firewall_file_stays_when_the_file_was_changed_since() -> None:
    poste = Poste()
    poste.active.add("nftables.service")
    poste.play()
    poste.files[NFT_CONF] += "# ligne ajoutée à la main\n"
    poste.answers = ["supprimer"]
    poste.play(remove=True)
    assert INCLUDE not in poste.files[NFT_CONF] and "ajoutée à la main" in poste.files[NFT_CONF]
    assert [path for path in poste.files if path.startswith(NFT_CONF + ".avant-")]


def test_the_removal_keeps_a_tool_the_command_did_not_install() -> None:
    poste = Poste()
    poste.play()
    poste.answers = ["supprimer"]
    poste.play(remove=True)
    assert {"socat", "x11-xserver-utils", "nftables"} <= poste.packages


def test_the_removal_closes_the_volume_before_the_account_goes() -> None:
    poste = Poste()
    poste.play()
    poste.answers = ["supprimer"]
    poste.play(remove=True)
    assert not poste.mounted and not poste.browser_up and not poste.crypt


def test_a_removal_run_twice_is_a_removal_once() -> None:
    poste = Poste()
    poste.play()
    poste.answers = ["supprimer"]
    poste.play(remove=True)
    poste.commands.clear()
    poste.answers = ["supprimer"]
    poste.play(remove=True)
    assert poste.mutations() == []


# --- l'attente de la fin pour un terminal ouvert par le menu --------------------------------------


def test_pause_waits_for_a_key_at_the_end_so_the_report_stays_readable() -> None:
    poste = Poste()
    poste.answers = ["oui", ""]
    poste.play(pause=True)
    assert len(poste.prompts) == 2


def test_pause_also_waits_after_a_refusal_that_a_menu_launch_would_hide() -> None:
    poste = Poste()
    poste.groups = ("alice",)
    poste.answers = [""]
    with pytest.raises(normal.NormalRefused):
        poste.play(pause=True)
    assert len(poste.prompts) == 1


# --- ce que l'utilisateur voit : ni le bruit des lectures, ni une erreur sans sa cause ---------------------


def test_only_the_commands_that_need_the_terminal_inherit_it() -> None:
    poste = Poste()
    poste.play()
    interactive = {" ".join(argv) for argv, _stdin, inherits in poste.commands if inherits}
    for argv, _stdin, inherits in poste.commands:
        if argv[0] == "sudo" and argv[1:3] != ["-iu", ACCOUNT] and argv[1:3] != ["apt-get", "install"]:
            assert not inherits, argv
    assert any("create" in command for command in interactive)
    assert any(command.endswith("browser") for command in interactive)


def test_a_failing_step_gives_the_first_line_of_the_error_of_the_program() -> None:
    poste = Poste()
    original = poste.run

    def failing(argv: Sequence[str], input_text: str | None = None, capture: bool = False) -> normal.Outcome:
        if list(argv[:3]) == ["sudo", "systemctl", "daemon-reload"]:
            return normal.Outcome(1, "", "Failed to connect to bus: Aucun fichier ou dossier de ce type\nautre ligne\n")
        return original(argv, input_text, capture)

    poste.run = failing  # type: ignore[method-assign]
    caught = refusal(poste)
    assert caught.code == "step_failed"
    assert "Failed to connect to bus" in caught.message and "autre ligne" not in caught.message


# --- la largeur du terminal : les phrases se coupent entre deux mots, jamais au milieu d'un mot ----------------


def test_long_lines_are_wrapped_between_words_at_the_width_of_the_terminal() -> None:
    poste = Poste()
    poste.columns = 60
    out = poste.play()
    for line in out.splitlines():
        if "UNIX-CONNECT" not in line and " " in line.strip():
            assert len(line) <= 60, line
    flat = " ".join(out.split())
    for key in ("change", "why_3", "limits"):
        assert " ".join(i18n.subset("fr", "normal_")[key].split()) in flat, key


def test_a_wrapped_item_keeps_its_indentation_and_continuation_is_indented() -> None:
    poste = Poste()
    poste.columns = 50
    poste.answers = ["non"]
    lines = poste.play().splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith("  - créer le compte"))
    assert lines[start + 1].startswith("    ")


def test_the_lines_to_copy_into_the_client_are_never_wrapped() -> None:
    poste = Poste()
    poste.columns = 40
    out = poste.play()
    assert "  " + i18n.subset("fr", "normal_")["client_claude"] + "\n" in out


def test_a_very_narrow_terminal_gets_the_minimal_width_not_one_word_per_line() -> None:
    poste = Poste()
    poste.columns = 5
    out = poste.play()
    assert max(len(line) for line in out.splitlines() if "UNIX-CONNECT" not in line and " " in line.strip()) <= normal.MIN_WIDTH
    assert max(len(line) for line in out.splitlines() if "UNIX-CONNECT" not in line and " " in line.strip()) > 20


def test_a_wide_terminal_does_not_stretch_the_lines_past_a_readable_width() -> None:
    poste = Poste()
    poste.columns = 400
    out = poste.play()
    assert max(len(line) for line in out.splitlines() if "UNIX-CONNECT" not in line and " " in line.strip()) <= normal.MAX_WIDTH


def test_the_removal_takes_away_the_config_folder_it_made_when_it_is_empty() -> None:
    poste = Poste()
    poste.play()
    poste.answers = ["supprimer"]
    poste.commands.clear()
    poste.play(remove=True)
    flat = [argv for argv, _stdin, _inherits in poste.commands]
    assert ["rm", "-f", str(RECORD)] in flat
    assert ["rmdir", "--ignore-fail-on-non-empty", str(RECORD.parent)] in flat


@pytest.mark.parametrize("language", ["fr", "en", "de", "es", "zh"])
def test_the_language_of_the_operator_is_written_into_the_profile_of_the_server_account(language: str) -> None:
    poste = Poste(environ={"LANG": f"{language}_XX.UTF-8"})
    poste.answers = [{"fr": "oui", "en": "yes", "de": "ja", "es": "sí", "zh": "是"}[language]]
    poste.play()
    assert poste.profile_language == language
    created = [c[0] for c in poste.commands if c[0][:3] == ["sudo", "-iu", ACCOUNT] and "create" in c[0]]
    assert created[0][3:5] == ["env", f"LC_MESSAGES={language}"]
    assert any(c[0][3:] == [SETUP, "language", language] for c in poste.commands)
