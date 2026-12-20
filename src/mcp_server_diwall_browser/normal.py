"""Mettre en place le niveau normal, ou le retirer : ``mcp-server-diwall-browser-setup normal``.

Pourquoi ce module existe :
    Passer du niveau inconscient au niveau normal demande une dizaine de blocs de commande (un compte, un répertoire
    chiffré, deux fichiers du pont, une règle de pare-feu) qu'un utilisateur qui découvre Linux n'ose pas taper.
    La commande les joue à sa place, un geste à la fois, chacun annoncé et lancé par ``sudo`` qui demande lui-même le
    mot de passe au terminal, et ``gocryptfs`` demande le sien : rien de ce que l'utilisateur tape ne passe ici.
    Chaque étape lit d'abord l'état réel du poste et ne fait que ce qui manque ; la reprise et la seconde exécution
    n'ont donc besoin d'aucun journal d'avancement.
"""

from __future__ import annotations

import json
import os
import socket
import textwrap
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TextIO

from . import i18n, isolation
from .browser import ProcNetError, parse_proc_net_tcp, read_proc_net_tcp
from .mount import GOCRYPTFS_TYPE, SETUP_COMMAND, MountInfoError, parse_mountinfo

ACCOUNT = isolation.DEFAULT_SERVER_ACCOUNT
PORT = isolation.DEFAULT_DEBUG_PORT
VOLUME_DIR = "/var/lib/diwall-mcp"
CRYPT_DIR = f"{VOLUME_DIR}/Main.enc"
MOUNT_DIR = f"{VOLUME_DIR}/Main"
BRIDGE_DIR = "/run/mcp-server-diwall-browser"
BRIDGE_SOCKET = f"{BRIDGE_DIR}/mcp.sock"
UNIT_DIR = "/etc/systemd/system"
SOCKET_UNIT_NAME = "mcp-server-diwall-browser.socket"
SERVICE_UNIT_NAME = "mcp-server-diwall-browser@.service"
PORT_UNIT_NAME = "mcp-server-diwall-browser-port.service"
SOCKET_UNIT = f"{UNIT_DIR}/{SOCKET_UNIT_NAME}"
SERVICE_UNIT = f"{UNIT_DIR}/{SERVICE_UNIT_NAME}"
PORT_UNIT = f"{UNIT_DIR}/{PORT_UNIT_NAME}"
RULE_DIR = "/etc/nftables.d"
RULE_FILE = f"{RULE_DIR}/diwall-mcp.nft"
NFT_CONF = "/etc/nftables.conf"
NFT_SERVICE = "nftables.service"
NFT = "/usr/sbin/nft"
NFT_TABLE = "diwall_mcp"
INCLUDE_LINE = f'include "{RULE_FILE}"'
XHOST_ENTRY = f"SI:localuser:{ACCOUNT}"
ADMIN_GROUPS = ("sudo", "admin", "wheel")
PRIVILEGED_GROUPS = (*ADMIN_GROUPS, "disk", "input", "docker")
OS_RELEASE = "/etc/os-release"
STEPS = 8
# Chromium d'abord : Chrome ouvre au premier lancement un profil neuf sur une fenêtre de conditions d'utilisation et garde son port fermé.
BROWSER_PREFERENCE = ("chromium", "brave", "chrome")
# Le programme à installer quand l'outil manque : (outil, paquet).
TOOLS = (("socat", "socat"), ("xhost", "x11-xserver-utils"), ("nft", "nftables"))
PROBE_ATTEMPTS = 3
PROBE_WAIT_S = 2.0
BROWSER_WAIT_S = 15
DELUSER_SETTLE_S = 5.0
RECORD_VERSION = 1
# La largeur des phrases : celle du terminal, bornée pour rester lisible ; un terminal étroit ne reçoit pas un mot par ligne.
MIN_WIDTH = 40
MAX_WIDTH = 100


class NormalRefused(Exception):
    """Un refus prévu ; ``shown`` dit que le refus a déjà été écrit à l'opérateur (attente de fin d'un terminal du menu)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(code)
        self.code = code
        self.message = message
        self.shown = False


class Interrupted(Exception):
    """Ctrl-C ou terminal fermé : rien n'est défait, la même commande reprend."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


@dataclass(frozen=True)
class Outcome:
    returncode: int
    stdout: str = ""
    stderr: str = ""


@dataclass(frozen=True)
class System:
    """Ce que la commande lit du poste et les programmes qu'elle lance ; les tests lui en donnent d'autres."""

    environ: Mapping[str, str]
    euid: int
    operator: str
    groups: tuple[str, ...]
    run: Callable[..., Outcome]
    read_text: Callable[[str], str | None]
    is_dir: Callable[[str], bool]
    owner_uid: Callable[[str], int | None]
    is_mounted: Callable[[str], bool]
    listener_uids: Callable[[int], list[int]]
    bridge_status: Callable[[str], dict[str, Any] | None]
    which: Callable[[str], str | None]
    write_record: Callable[[Path, str], None]
    sleep: Callable[[float], None]
    stamp: Callable[[], str]
    is_terminal: Callable[[], bool]
    prompt: Callable[[str], str]
    record_path: Path
    families: Sequence[tuple[str, Sequence[str]]]
    isolation_report: Callable[[str, int], isolation.Report | None]
    # 0 : pas de coupure (un terminal dont la largeur est inconnue).
    columns: Callable[[], int] = field(default=lambda: 0)


# --- les textes des unités et de la règle ---------------------------------------------------------


def socket_unit_text(operator: str) -> str:
    return (
        "[Unit]\nDescription=Bridge to the browser MCP server: socket of the model account\n\n"
        f"[Socket]\nListenStream={BRIDGE_SOCKET}\nAccept=yes\nSocketUser=root\nSocketGroup={operator}\nSocketMode=0660\nDirectoryMode=0755\n\n"
        "[Install]\nWantedBy=sockets.target\n"
    )


def service_unit_text(display: str) -> str:
    return (
        "[Unit]\nDescription=Browser MCP server, one connection (%i)\n\n"
        f"[Service]\nUser={ACCOUNT}\nWorkingDirectory=~\nEnvironment=DISPLAY={display}\nExecStart=/usr/bin/mcp-server-diwall-browser\n"
        "StandardInput=socket\nStandardOutput=socket\nStandardError=journal\nNoNewPrivileges=yes\n"
    )


def port_unit_text() -> str:
    return (
        f"[Unit]\nDescription=Debugging port of the MCP browser: closed to every account but {ACCOUNT}\nAfter={NFT_SERVICE}\n\n"
        f"[Service]\nType=oneshot\nRemainAfterExit=yes\nExecStart={NFT} -f {RULE_FILE}\nExecStop=-{NFT} delete table inet {NFT_TABLE}\n\n"
        "[Install]\nWantedBy=multi-user.target\n"
    )


def rule_text() -> str:
    # Le fichier se charge autant de fois qu'on veut : la table est recréée, la règle jamais doublée ; aucun `flush ruleset`.
    return (
        f"table inet {NFT_TABLE}\ndelete table inet {NFT_TABLE}\n"
        f"table inet {NFT_TABLE} {{\n  chain output {{\n    type filter hook output priority 0; policy accept;\n"
        f'    oifname "lo" tcp dport {PORT} meta skuid != "{ACCOUNT}" reject with icmpx type admin-prohibited\n  }}\n}}\n'
    )


YES_WORDS = frozenset({"oui", "o", "yes", "y", "ja", "j", "sí", "si", "s", "是", "好", "对", "确认"})
DEFAULT_LANGUAGE = i18n.DEFAULT_LANGUAGE


def _texts(language: str) -> dict[str, str]:
    """Les phrases de ``normal`` dans cette langue, par leur nom court ; les noms de niveau et « niveau atteint » sont ceux du catalogue commun."""
    shared = i18n.catalogue(language)
    texts = i18n.subset(language, "normal_")
    texts.update({f"lvl_{level}": shared[f"level_{level}"] for level in ("reckless", "normal", "uncompromising")})
    texts["level_reached"] = shared["level_reached"]
    return texts


# --- le contexte d'une exécution -------------------------------------------------------------------


@dataclass
class Context:
    system: System
    out: TextIO
    texts: dict[str, str]
    language: str = i18n.DEFAULT_LANGUAGE
    family: str = ""
    display: str = ""
    uid: int | None = None
    record: dict[str, Any] = field(default_factory=dict)

    def width(self) -> int | None:
        columns = self.system.columns()
        return max(MIN_WIDTH, min(columns, MAX_WIDTH) - 1) if columns > 0 else None

    def line(self, text: str, *, wrap: bool = True) -> None:
        """Écrire ``text`` ligne à ligne, coupé entre deux mots à la largeur du terminal ; la suite d'une ligne garde son retrait."""
        for raw in text.split("\n"):
            if not wrap or not raw.strip() or self.width() is None:
                self.out.write(raw + "\n")
                continue
            indent = len(raw) - len(raw.lstrip())
            hanging = 2 if raw.lstrip().startswith("- ") else 0
            self.out.write(
                textwrap.fill(raw, self.width() or MAX_WIDTH, subsequent_indent=" " * (indent + hanging), break_long_words=False, break_on_hyphens=False) + "\n"
            )

    def say(self, key: str, **fields: Any) -> None:
        self.line(self.texts[key].format(**fields))

    def refuse(self, code: str, **fields: Any) -> NormalRefused:
        return NormalRefused(code, self.texts[code].format(**fields))

    def level_name(self, level: str) -> str:
        return self.texts[f"lvl_{level}"]

    def run(self, argv: Sequence[str], *, input_text: str | None = None, capture: bool = False) -> Outcome:
        return self.system.run(list(argv), input_text, capture)

    def sudo(self, argv: Sequence[str], step: int, *, input_text: str | None = None, capture: bool = True) -> Outcome:
        """Lancer ``sudo`` : sa sortie est gardée (elle n'est montrée qu'en cas d'échec) ; ``sudo`` demande son mot de passe au terminal, sortie gardée ou non."""
        outcome = self.run(["sudo", *argv], input_text=input_text, capture=capture)
        if outcome.returncode != 0:
            what = " ".join(["sudo", *argv][:5])
            detail = next((line.strip() for line in outcome.stderr.splitlines() if line.strip()), "")
            what = f"{what} : {detail}" if detail else what
            raise self.refuse("removal_failed", what=what) if step == 0 else self.refuse("step_failed", n=step, what=what)
        return outcome

    def account_uid(self) -> int | None:
        if self.uid is None:
            outcome = self.run(["id", "-u", ACCOUNT], capture=True)
            if outcome.returncode == 0 and outcome.stdout.strip().isdigit():
                self.uid = int(outcome.stdout.strip())
        return self.uid

    def account_groups(self) -> list[str] | None:
        outcome = self.run(["id", "-nG", ACCOUNT], capture=True)
        return outcome.stdout.split() if outcome.returncode == 0 else None

    def active(self, unit: str) -> bool:
        return self.run(["systemctl", "is-active", unit], capture=True).returncode == 0

    def enabled(self, unit: str) -> bool:
        return self.run(["systemctl", "is-enabled", unit], capture=True).returncode == 0

    def save_record(self) -> None:
        self.system.write_record(self.system.record_path, json.dumps(self.record, ensure_ascii=False, indent=2, sort_keys=True) + "\n")

    def note(self, key: str, value: str) -> None:
        values = self.record.setdefault(key, [])
        if value not in values:
            values.append(value)

    def write_root_file(self, path: str, text: str, step: int) -> bool:
        """Poser ``text`` dans ``path`` quand le contenu diffère, après copie de l'ancien ; dit si le fichier a changé."""
        current = self.system.read_text(path)
        if current == text:
            return False
        if current is not None:
            backup = f"{path}.avant-{self.system.stamp()}"
            self.sudo(["cp", "-p", path, backup], step)
            self.note("backups", backup)
        self.sudo(["install", "-m", "644", "-o", "root", "-g", "root", "/dev/stdin", path], step, input_text=text)
        self.note("files", path)
        return True


# --- les contrôles avant tout changement -----------------------------------------------------------


def _release_ids(text: str | None) -> set[str]:
    values: set[str] = set()
    for line in (text or "").splitlines():
        key, _, value = line.partition("=")
        if key in ("ID", "ID_LIKE"):
            values |= set(value.strip().strip("\"'").lower().split())
    return values


def _installed_family(ctx: Context) -> tuple[str, str] | None:
    """La famille de navigateur que ``create`` retiendra et le nom du programme trouvé, dans l'ordre de préférence."""
    by_family = {family: names for family, names in ctx.system.families}
    for family in BROWSER_PREFERENCE:
        for name in by_family.get(family, ()):
            if ctx.system.which(name):
                return family, name
    return None


def _preflight(ctx: Context) -> None:
    system = ctx.system
    if not system.is_terminal():
        raise ctx.refuse("no_terminal")
    if system.euid == 0 or system.operator == "root":
        raise ctx.refuse("running_as_root")
    if not set(system.groups) & set(ADMIN_GROUPS):
        raise ctx.refuse("not_administrator")
    if not _release_ids(system.read_text(OS_RELEASE)) & {"debian", "ubuntu"}:
        raise ctx.refuse("unsupported_system")
    if not system.which("sudo"):
        raise ctx.refuse("no_sudo")
    display = system.environ.get("DISPLAY", "")
    if not display:
        raise ctx.refuse("no_display")
    ctx.display = display
    found = _installed_family(ctx)
    if found is None:
        raise ctx.refuse("no_browser")
    ctx.family = found[0]
    if ctx.run(["getent", "group", system.operator], capture=True).returncode != 0:
        raise ctx.refuse("no_private_group", group=system.operator)
    groups = ctx.account_groups()
    if groups is not None:
        privileged = [group for group in groups if group in PRIVILEGED_GROUPS]
        if privileged:
            raise ctx.refuse("account_privileged", account=ACCOUNT, group=privileged[0])


def _missing_packages(ctx: Context) -> list[str]:
    return [package for tool, package in TOOLS if not ctx.system.which(tool)]


# --- l'état de chaque étape (lecture seule) --------------------------------------------------------


def _step_1_done(ctx: Context) -> bool:
    return ctx.account_groups() is not None


def _step_2_done(ctx: Context) -> bool:
    uid = ctx.account_uid()
    return uid is not None and ctx.system.owner_uid(VOLUME_DIR) == uid


def _step_3_done(ctx: Context) -> bool:
    return ctx.system.is_dir(CRYPT_DIR) and ctx.system.is_mounted(MOUNT_DIR)


def _step_4_done(ctx: Context) -> bool:
    listing = ctx.run(["xhost"], capture=True)
    return listing.returncode == 0 and XHOST_ENTRY in listing.stdout.split()


def _bridge_files(ctx: Context) -> dict[str, str]:
    return {SOCKET_UNIT: socket_unit_text(ctx.system.operator), SERVICE_UNIT: service_unit_text(ctx.display)}


def _step_5_done(ctx: Context) -> bool:
    same = all(ctx.system.read_text(path) == text for path, text in _bridge_files(ctx).items())
    return same and ctx.active(SOCKET_UNIT_NAME) and ctx.enabled(SOCKET_UNIT_NAME)


def _rule_files() -> dict[str, str]:
    return {RULE_FILE: rule_text(), PORT_UNIT: port_unit_text()}


def _nft_service_listed(ctx: Context) -> bool:
    """``nftables.service`` est actif ou activé : un rechargement futur de son fichier doit retrouver notre règle."""
    return ctx.active(NFT_SERVICE) or ctx.enabled(NFT_SERVICE)


def _include_missing(ctx: Context) -> bool:
    conf = ctx.system.read_text(NFT_CONF)
    return conf is not None and _nft_service_listed(ctx) and INCLUDE_LINE not in conf.splitlines()


def _step_6_done(ctx: Context) -> bool:
    same = all(ctx.system.read_text(path) == text for path, text in _rule_files().items())
    return same and ctx.active(PORT_UNIT_NAME) and ctx.enabled(PORT_UNIT_NAME) and not _include_missing(ctx)


def _step_7_done(ctx: Context) -> bool:
    uid = ctx.account_uid()
    return uid is not None and uid in ctx.system.listener_uids(PORT)


# --- les étapes qui agissent -----------------------------------------------------------------------


def _step_1(ctx: Context) -> None:
    ctx.sudo(["adduser", "--disabled-password", "--gecos", "", ACCOUNT], 1)
    # `adduser` met le compte dans le groupe `users` : il n'a que son propre groupe.
    ctx.run(["sudo", "gpasswd", "-d", ACCOUNT, "users"], capture=True)
    ctx.record["account"] = ACCOUNT


def _step_2(ctx: Context) -> None:
    ctx.sudo(["install", "-d", "-m", "755", "-o", ACCOUNT, "-g", ACCOUNT, VOLUME_DIR], 2)
    ctx.record["volume"] = VOLUME_DIR


def _step_3(ctx: Context) -> None:
    if ctx.system.is_dir(CRYPT_DIR):
        verb = ["open"]
    else:
        verb = ["create", "--crypt-dir", CRYPT_DIR, "--mount-dir", MOUNT_DIR, "--browser", ctx.family]
    outcome = ctx.run(["sudo", "-iu", ACCOUNT, "env", f"LC_MESSAGES={ctx.language}", SETUP_COMMAND, *verb])
    if outcome.returncode != 0 or not ctx.system.is_mounted(MOUNT_DIR):
        raise ctx.refuse("step_failed", n=3, what=f"{SETUP_COMMAND} {verb[0]}")
    # Le serveur du compte réservé tourne sans la locale de l'opérateur : la langue de l'opérateur se garde dans le profil de ce compte.
    if ctx.run(["sudo", "-iu", ACCOUNT, SETUP_COMMAND, "language", ctx.language], capture=True).returncode != 0:
        raise ctx.refuse("step_failed", n=3, what=f"{SETUP_COMMAND} language")


def _step_4(ctx: Context) -> None:
    outcome = ctx.run(["xhost", f"+{XHOST_ENTRY}"], capture=True)
    if outcome.returncode != 0:
        raise ctx.refuse("step_failed", n=4, what="xhost")


def _step_5(ctx: Context) -> None:
    written = [ctx.write_root_file(path, text, 5) for path, text in _bridge_files(ctx).items()]
    if any(written):
        ctx.sudo(["systemctl", "daemon-reload"], 5)
    if not ctx.active(SOCKET_UNIT_NAME) or not ctx.enabled(SOCKET_UNIT_NAME):
        ctx.sudo(["systemctl", "enable", "--now", SOCKET_UNIT_NAME], 5)
    elif written[0]:
        ctx.sudo(["systemctl", "restart", SOCKET_UNIT_NAME], 5)
    ctx.record["display"] = ctx.display
    ctx.record["group"] = ctx.system.operator


def _add_include(ctx: Context) -> None:
    conf = ctx.system.read_text(NFT_CONF)
    if conf is None or INCLUDE_LINE in conf.splitlines():
        return
    backup = f"{NFT_CONF}.avant-{ctx.system.stamp()}"
    ctx.sudo(["cp", "-p", NFT_CONF, backup], 6)
    ctx.note("backups", backup)
    ctx.record["nftables_backup"] = backup
    separator = "" if conf.endswith("\n") or not conf else "\n"
    # `tee` écrit dans le fichier en place : son propriétaire et ses droits restent ceux que le poste lui a donnés.
    ctx.sudo(["tee", NFT_CONF], 6, input_text=f"{conf}{separator}{INCLUDE_LINE}\n", capture=True)
    ctx.record["nftables_include"] = INCLUDE_LINE
    ctx.record["nftables_newline_added"] = bool(separator)


def _step_6(ctx: Context) -> None:
    if not ctx.system.is_dir(RULE_DIR):
        ctx.sudo(["install", "-d", "-m", "755", "-o", "root", "-g", "root", RULE_DIR], 6)
    written = [ctx.write_root_file(path, text, 6) for path, text in _rule_files().items()]
    if written[1]:
        ctx.sudo(["systemctl", "daemon-reload"], 6)
    ctx.sudo([NFT, "-c", "-f", RULE_FILE], 6, capture=True)
    if _nft_service_listed(ctx):
        _add_include(ctx)
    loaded = ctx.run(["sudo", NFT, "list", "table", "inet", NFT_TABLE], capture=True).returncode == 0
    if not (ctx.active(PORT_UNIT_NAME) and ctx.enabled(PORT_UNIT_NAME)):
        ctx.sudo(["systemctl", "enable", "--now", PORT_UNIT_NAME], 6)
    elif written[0] or written[1] or not loaded:
        ctx.sudo(["systemctl", "restart", PORT_UNIT_NAME], 6)


def _step_7(ctx: Context) -> None:
    uid = ctx.account_uid()
    foreign = [other for other in ctx.system.listener_uids(PORT) if other != uid]
    if foreign:
        raise ctx.refuse("step_failed", n=7, what=f"port {PORT}")
    if ctx.family == "chrome":
        ctx.say("chrome_terms")
    outcome = ctx.run(["sudo", "-iu", ACCOUNT, "env", f"DISPLAY={ctx.display}", SETUP_COMMAND, "browser"])
    if outcome.returncode != 0:
        raise ctx.refuse("step_failed", n=7, what=f"{SETUP_COMMAND} browser")
    for _ in range(BROWSER_WAIT_S):
        if uid in ctx.system.listener_uids(PORT):
            return
        ctx.system.sleep(1.0)
    raise ctx.refuse("step_failed", n=7, what=f"port {PORT}")


def _find_key(value: Any, key: str) -> Any:
    if isinstance(value, dict):
        if key in value:
            return value[key]
        for item in value.values():
            found = _find_key(item, key)
            if found is not None:
                return found
    return None


def _step_8(ctx: Context) -> None:
    state = "?"
    for attempt in range(PROBE_ATTEMPTS):
        status = ctx.system.bridge_status(BRIDGE_SOCKET)
        directory = _find_key(status, "encrypted_directory") if status else None
        browser = _find_key(status, "browser") if status else None
        mounted = isinstance(directory, dict) and directory.get("state") == "mounted"
        attached = isinstance(browser, dict) and bool(browser.get("attached"))
        if mounted and attached:
            return
        state = "?" if not status else f"{(directory or {}).get('state', '?') if isinstance(directory, dict) else '?'}, attached={attached}"
        if attempt + 1 < PROBE_ATTEMPTS:
            ctx.system.sleep(PROBE_WAIT_S)
    raise ctx.refuse("bridge_unreachable", state=state)


@dataclass(frozen=True)
class Step:
    number: int
    done: Callable[[Context], bool]
    apply: Callable[[Context], None]
    plan: str


STEP_LIST = (
    Step(1, _step_1_done, _step_1, "plan_account"),
    Step(2, _step_2_done, _step_2, "plan_directory"),
    Step(3, _step_3_done, _step_3, "plan_directory"),
    Step(4, _step_4_done, _step_4, "plan_screen"),
    Step(5, _step_5_done, _step_5, "plan_bridge"),
    Step(6, _step_6_done, _step_6, "plan_rule"),
    Step(7, _step_7_done, _step_7, "plan_browser"),
)


# --- la mise en place ------------------------------------------------------------------------------


def _load_record(ctx: Context) -> None:
    try:
        loaded = json.loads(ctx.system.read_text(str(ctx.system.record_path)) or "")
    except ValueError:
        loaded = None
    ctx.record = loaded if isinstance(loaded, dict) else {}
    ctx.record["version"] = RECORD_VERSION


def _shown(ctx: Context, path: Path | str) -> str:
    home = ctx.system.environ.get("HOME", "")
    text = str(path)
    return "~" + text[len(home) :] if home and text.startswith(home.rstrip("/") + "/") else text


def _tell_departure(ctx: Context) -> str:
    level = isolation.RECKLESS
    if ctx.account_groups() is not None:
        report = ctx.system.isolation_report(ACCOUNT, PORT)
        if report is not None:
            level = report.level
    ctx.say("now", level=ctx.level_name(level))
    ctx.say("target", level=ctx.level_name(isolation.NORMAL))
    ctx.say("change")
    return level


def _tell_plan(ctx: Context, pending: list[Step], packages: list[str]) -> None:
    ctx.say("plan_title")
    lines: list[str] = []
    if packages:
        lines.append(ctx.texts["plan_tools"].format(packages=", ".join(packages)))
    seen: set[str] = set()
    for step in pending:
        if step.plan in seen:
            continue
        seen.add(step.plan)
        lines.append(ctx.texts[step.plan].format(account=ACCOUNT, volume=VOLUME_DIR, rule=RULE_FILE))
    lines.append(ctx.texts["plan_record"].format(record=_shown(ctx, ctx.system.record_path)))
    for line in lines:
        ctx.line(f"  - {line}")
    ctx.say("plan_password")


def _asked_yes(ctx: Context) -> bool:
    return ctx.system.prompt(ctx.texts["confirm"]).strip().lower() in YES_WORDS


def _tell_report(ctx: Context) -> None:
    report = ctx.system.isolation_report(ACCOUNT, PORT)
    if report is None:
        raise ctx.refuse("level_not_reached", missing="?")
    ctx.out.write("\n")
    body = [line for line in isolation.render(report).splitlines() if not line.startswith("Niveau atteint")]
    ctx.line("\n".join(body).rstrip())
    ctx.out.write("\n")
    ctx.say("level_reached", level=ctx.level_name(report.level))
    if report.level not in (isolation.NORMAL, isolation.UNCOMPROMISING):
        open_routes = [finding for finding in report.findings if finding.route in isolation.NORMAL_ROUTES and finding.verdict not in isolation.CLOSED]
        ctx.say("missing_title")
        for finding in open_routes:
            ctx.line(f"  - {finding.route}. {finding.title} : {isolation.VERDICT_TEXT[finding.verdict]}\n    {finding.detail}")
        raise ctx.refuse("level_not_reached", missing=", ".join(str(finding.route) for finding in open_routes))
    ctx.say("limits")
    ctx.out.write("\n")
    ctx.say("client_title")
    ctx.line(f"  {ctx.texts['client_claude']}", wrap=False)
    ctx.line(f"  {ctx.texts['client_json']}")
    ctx.out.write("\n")
    ctx.say("retrait_record", record=_shown(ctx, ctx.system.record_path))


def _install(ctx: Context) -> None:
    packages = _missing_packages(ctx)
    if not packages:
        return
    ctx.say("tools_installing", packages=", ".join(packages))
    ctx.sudo(["apt-get", "install", "-y", *packages], 1, capture=False)
    for package in packages:
        ctx.note("packages", package)


def _setup(ctx: Context) -> None:
    _preflight(ctx)
    _load_record(ctx)
    _tell_departure(ctx)
    packages = _missing_packages(ctx)
    pending = [step for step in STEP_LIST if not step.done(ctx)]
    if pending or packages:
        _tell_plan(ctx, pending, packages)
        if not _asked_yes(ctx):
            ctx.say("declined")
            return
    else:
        ctx.say("nothing_to_do")
    _install(ctx)
    for step in STEP_LIST:
        ctx.say("step", n=step.number, title=ctx.texts[f"title_{step.number}"])
        ctx.line(f"  {ctx.texts[f'why_{step.number}']}")
        if step.done(ctx):
            ctx.line(f"  -> {ctx.texts['already']}")
            continue
        step.apply(ctx)
        ctx.save_record()
        ctx.line(f"  -> {ctx.texts['done']}")
    ctx.say("step", n=8, title=ctx.texts["title_8"])
    ctx.line(f"  {ctx.texts['why_8']}")
    _step_8(ctx)
    ctx.line(f"  -> {ctx.texts['verified']}")
    ctx.save_record()
    _tell_report(ctx)


# --- le retrait ------------------------------------------------------------------------------------


def _remove(ctx: Context) -> None:
    system = ctx.system
    if not system.is_terminal():
        raise ctx.refuse("no_terminal")
    if system.euid == 0 or system.operator == "root":
        raise ctx.refuse("running_as_root")
    if not set(system.groups) & set(ADMIN_GROUPS):
        raise ctx.refuse("not_administrator")
    ctx.display = system.environ.get("DISPLAY", "")
    _load_record(ctx)
    has_account = ctx.account_groups() is not None
    has_volume = system.is_dir(VOLUME_DIR) or system.owner_uid(VOLUME_DIR) is not None
    files = [path for path in (SOCKET_UNIT, SERVICE_UNIT, PORT_UNIT, RULE_FILE) if system.read_text(path) is not None]
    screen = _step_4_done(ctx) if ctx.display else False
    conf = system.read_text(NFT_CONF) or ""
    include = INCLUDE_LINE in conf.splitlines()
    if not (has_account or has_volume or files or screen or include):
        ctx.say("remove_nothing")
        return
    word = ctx.texts["remove_word"]
    ctx.say("remove_plan", account=ACCOUNT, volume=VOLUME_DIR)
    if system.prompt(ctx.texts["remove_confirm"].format(word=word)).strip().lower() != word.lower():
        ctx.say("remove_declined")
        return
    if screen:
        ctx.say("removing", what=ctx.texts["rm_screen"])
        ctx.run(["xhost", f"-{XHOST_ENTRY}"], capture=True)
    if has_account and (system.is_mounted(MOUNT_DIR) or system.listener_uids(PORT)):
        ctx.say("removing", what=ctx.texts["rm_volume"])
        ctx.run(["sudo", "-iu", ACCOUNT, SETUP_COMMAND, "close"])
        if system.is_mounted(MOUNT_DIR):
            # Un volume resté monté (un fichier ouvert) : la suppression du dossier traverserait le montage et effacerait le contenu en clair.
            raise ctx.refuse("removal_failed", what=f"{SETUP_COMMAND} close")
    ctx.say("removing", what=ctx.texts["rm_bridge"])
    if SOCKET_UNIT in files or ctx.enabled(SOCKET_UNIT_NAME) or ctx.active(SOCKET_UNIT_NAME):
        ctx.sudo(["systemctl", "disable", "--now", SOCKET_UNIT_NAME], 0)
    if SOCKET_UNIT in files or SERVICE_UNIT in files:
        ctx.sudo(["rm", "-f", SOCKET_UNIT, SERVICE_UNIT], 0)
    ctx.run(["sudo", "rm", "-r", "-f", BRIDGE_DIR], capture=True)
    ctx.say("removing", what=ctx.texts["rm_rule"])
    if PORT_UNIT in files or ctx.enabled(PORT_UNIT_NAME) or ctx.active(PORT_UNIT_NAME):
        ctx.sudo(["systemctl", "disable", "--now", PORT_UNIT_NAME], 0)
    if ctx.run(["sudo", NFT, "list", "table", "inet", NFT_TABLE], capture=True).returncode == 0:
        ctx.sudo([NFT, "delete", "table", "inet", NFT_TABLE], 0)
    if PORT_UNIT in files or RULE_FILE in files:
        ctx.sudo(["rm", "-f", PORT_UNIT, RULE_FILE], 0)
    if system.is_dir(RULE_DIR):
        ctx.sudo(["rmdir", "--ignore-fail-on-non-empty", RULE_DIR], 0)
    if include:
        lines = conf.split("\n")
        kept = "\n".join(line for line in lines if line != INCLUDE_LINE)
        if ctx.record.get("nftables_newline_added") and kept.endswith("\n"):
            kept = kept[:-1]
        ctx.sudo(["tee", NFT_CONF], 0, input_text=kept, capture=True)
        # La copie faite avant d'ajouter la ligne ne sert plus quand le fichier est revenu à son contenu d'alors.
        backup = ctx.record.get("nftables_backup")
        if isinstance(backup, str) and system.read_text(backup) == kept:
            ctx.sudo(["rm", "-f", backup], 0)
    if files:
        ctx.sudo(["systemctl", "daemon-reload"], 0)
    if has_account or has_volume:
        ctx.say("removing", what=ctx.texts["rm_account"])
    if has_account:
        ctx.run(["sudo", "pkill", "-u", ACCOUNT], capture=True)
        system.sleep(DELUSER_SETTLE_S)
        ctx.sudo(["deluser", "--remove-home", ACCOUNT], 0)
    if system.is_dir(VOLUME_DIR) or system.owner_uid(VOLUME_DIR) is not None:
        ctx.sudo(["rm", "-r", "--one-file-system", VOLUME_DIR], 0)
    packages = [str(name) for name in ctx.record.get("packages", [])]
    if packages:
        ctx.say("removing", what=ctx.texts["rm_tools"])
        ctx.sudo(["apt-get", "remove", "-y", *packages], 0)
    ctx.run(["rm", "-f", str(system.record_path)], capture=True)
    # Le dossier de configuration que la commande a pu créer ne reste pas vide ; celui qui garde le profil de l'opérateur n'est pas touché.
    ctx.run(["rmdir", "--ignore-fail-on-non-empty", str(system.record_path.parent)], capture=True)
    ctx.say("remove_done")


# --- le point d'entrée -----------------------------------------------------------------------------


def run(system: System, out: TextIO, *, remove: bool = False, pause: bool = False, language: str | None = None) -> None:
    """Jouer ``normal`` (ou ``normal --retirer``) ; lève ``NormalRefused`` sur un refus, ``Interrupted`` sur Ctrl-C.

    ``language`` est celle de l'opérateur (la clé de son profil, sinon la locale de sa session) ; sans elle, la locale de ``system.environ``.
    """
    language = language or i18n.resolve_language(None, system.environ)
    texts = _texts(language)
    ctx = Context(system=system, out=out, texts=texts, language=language)
    try:
        try:
            (_remove if remove else _setup)(ctx)
        except KeyboardInterrupt:
            ctx.say("interrupted")
            raise Interrupted(texts["interrupted"]) from None
    except NormalRefused as refused:
        if pause and system.is_terminal():
            out.write(i18n.text("line_refused", language, code=refused.code, message=refused.message) + "\n")
            refused.shown = True
            system.prompt(texts["pause"])
        raise
    if pause and system.is_terminal():
        system.prompt(texts["pause"])


# --- le poste réel ---------------------------------------------------------------------------------


def _read_text(path: str) -> str | None:
    try:
        return Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _owner_uid(path: str) -> int | None:
    try:
        return os.stat(path).st_uid
    except OSError:
        return None


def _is_mounted(mount_point: str) -> bool:
    try:
        entries = parse_mountinfo(Path("/proc/self/mountinfo").read_bytes().decode("utf-8", "surrogateescape"))
    except (OSError, MountInfoError):
        return False
    return any(entry.mount_point == mount_point and entry.fs_type == GOCRYPTFS_TYPE for entry in entries)


def _listener_uids(port: int) -> list[int]:
    tcp_text, tcp6_text = read_proc_net_tcp()
    try:
        if tcp_text is None or tcp6_text is None:
            return []
        entries = parse_proc_net_tcp(tcp_text, ipv6=False) + parse_proc_net_tcp(tcp6_text, ipv6=True)
    except ProcNetError:
        return []
    return sorted({entry.uid for entry in entries if entry.port == port and entry.state == "LISTEN"})


def _rpc(connection: socket.socket, buffer: bytearray, message: dict[str, Any], expect_id: int | None) -> dict[str, Any] | None:
    connection.sendall(json.dumps(message).encode() + b"\n")
    if expect_id is None:
        return None
    while True:
        newline = buffer.find(b"\n")
        if newline >= 0:
            line = bytes(buffer[:newline])
            del buffer[: newline + 1]
            try:
                reply = json.loads(line)
            except ValueError:
                continue
            if isinstance(reply, dict) and reply.get("id") == expect_id:
                return reply
            continue
        chunk = connection.recv(65536)
        if not chunk:
            return None
        buffer.extend(chunk)


def _bridge_status(path: str, timeout: float = 20.0) -> dict[str, Any] | None:
    """Demander ``status`` au serveur par le pont, comme le fera le client ; ``None`` sans réponse exploitable."""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
            connection.settimeout(timeout)
            connection.connect(path)
            buffer = bytearray()
            hello = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "setup-normal", "version": "1"}}}
            if _rpc(connection, buffer, hello, 1) is None:
                return None
            _rpc(connection, buffer, {"jsonrpc": "2.0", "method": "notifications/initialized"}, None)
            reply = _rpc(connection, buffer, {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "status", "arguments": {}}}, 2)
    except (OSError, ValueError):
        return None
    result = reply.get("result") if isinstance(reply, dict) else None
    if not isinstance(result, dict):
        return None
    if isinstance(result.get("structuredContent"), dict):
        return result["structuredContent"]
    for item in result.get("content") or []:
        if isinstance(item, dict) and item.get("type") == "text":
            try:
                parsed = json.loads(item.get("text", ""))
            except ValueError:
                continue
            if isinstance(parsed, dict):
                return parsed
    return None


def production_system(
    host: isolation.Host,
    environ: Mapping[str, str],
    families: Sequence[tuple[str, Sequence[str]]],
    record_path: Path,
    prompt: Callable[[str], str],
    is_terminal: Callable[[], bool],
    which: Callable[[str], str | None],
    write_record: Callable[[Path, str], None],
    run: Callable[..., Outcome],
    columns: Callable[[], int],
) -> System:
    """Le poste réel ; ``which``, ``write_record`` et ``run`` viennent de ``setup``, le seul module de l'assistant qui écrit un fichier ou lance un programme."""
    operator = host.account_by_uid(host.euid)
    return System(
        environ=environ,
        euid=host.euid,
        operator=operator.name if operator is not None else str(host.euid),
        groups=tuple(host.group_names()),
        run=run,
        read_text=_read_text,
        is_dir=os.path.isdir,
        owner_uid=_owner_uid,
        is_mounted=_is_mounted,
        listener_uids=_listener_uids,
        bridge_status=_bridge_status,
        which=which,
        write_record=write_record,
        sleep=time.sleep,
        stamp=lambda: time.strftime("%Y%m%d-%H%M%S"),
        is_terminal=is_terminal,
        prompt=prompt,
        record_path=record_path,
        families=families,
        isolation_report=lambda account, port: isolation.probe(host, account, port),
        columns=columns,
    )


__all__ = ["DEFAULT_LANGUAGE", "Interrupted", "NormalRefused", "Outcome", "System", "YES_WORDS", "production_system", "run"]
