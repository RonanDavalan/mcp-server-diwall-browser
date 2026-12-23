"""Commande d'opérateur : guider le premier lancement, du volume chiffré au navigateur dédié.

Pourquoi ce module existe :
    Le serveur refuse de travailler sans répertoire chiffré, et il ne monte, ne démonte ni ne crée
    jamais rien : un premier utilisateur n'a ni volume ni profil, et un refus sans commande suivante
    le laisse conclure qu'il ne peut pas avancer. Cette commande est lancée par l'humain dans un
    terminal. Elle lit le poste (``check``), crée ou ouvre le volume gocryptfs, écrit le profil,
    lance le navigateur sur le profil du volume et ferme le tout. Le mot de passe n'a qu'un guichet,
    le terminal que la commande passe à gocryptfs : elle ne le lit, ne le garde ni ne le transmet.
"""

from __future__ import annotations

import argparse
import contextlib
import http.client
import json
import os
import re
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import time
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NoReturn, TextIO, cast

from . import browser_product, hardening, i18n, isolation, normal, operator_profile, permissions
from .browser import ProcNetError, account_name, parse_proc_net_tcp, read_proc_net_tcp
from .confirm import trusted_which
from .operator_profile import ENV_VAR
from .mount import (
    GOCRYPTFS_TYPE,
    PROJECT_DIR_NAME,
    SETUP_COMMAND,
    MountChecker,
    MountEntry,
    MountInfoError,
    MountState,
    MountVerdict,
    Volume,
    parse_mountinfo,
)
from .origin import Origin, OriginError, parse_origin, parse_origin_pattern, split_url
from .output import ToolError, name_profile

SESSION_DIR_NAME = "mcp-server-diwall-browser-session"
DEFAULT_CRYPT = ("Vaults", "Main.enc")
DEFAULT_MOUNT = ("Vaults", "Main")
CRYPT_SUFFIX = ".enc"
STOP_TIMEOUT_S = 30.0
# Un Opera qui porte beaucoup d'onglets ignore le premier SIGTERM et sort au suivant (mesuré sur Opera 140) : le signal est renvoyé à ce rythme.
STOP_RESEND_S = 5.0
# Le navigateur de premier lancement attend l'opérateur (une fenêtre à accepter) : le délai est celui d'une personne qui lit et clique.
PORT_WAIT_S = 10.0
PORT_WAIT_FIRST_START_S = 40.0
PORT_POLL_S = 0.25
# Les lignes de /proc/cpuinfo qui listent les instructions du processeur (x86 : flags ; ARM : Features).
CPU_FLAG_LINES = frozenset({"flags", "features"})
# Sans service de secrets qui réponde, le navigateur attend le bus 25 s avant sa première page ; son profil est dans le volume chiffré, qui garde les clés au repos.
PASSWORD_STORE_FLAG = "--password-store=basic"
# `fetchLater` confie un envoi au navigateur lui-même : il part hors de la page, sans que la garde des envois puisse le retenir (mesuré sur Chrome 159).
DEFERRED_FETCH_FLAG = "--disable-features=FetchLaterAPI"
# Opera lance en s'arrêtant un assistant de mise à jour qui écrit dans le profil (mesuré sur Opera 140) : `close` l'attend ce temps au plus.
UPDATER_NAMES = frozenset({"opera_autoupdate"})
UPDATER_WAIT_S = 6.0
UPDATER_POLL_S = 0.5
# Les paquets qui apportent le mécanisme, par gestionnaire reconnu : (programme, nom court, verbe d'installation).
PACKAGE_MANAGERS = (
    ("apt-get", "apt", "apt install"),
    ("dnf", "dnf", "dnf install"),
    ("zypper", "zypper", "zypper install"),
    ("pacman", "pacman", "pacman -S"),
)
MECHANISM_PACKAGES = "gocryptfs fuse3"
# Le paquet d'un navigateur de la famille Chromium porte ce nom chez les quatre gestionnaires reconnus.
BROWSER_PACKAGE = "chromium"
BROWSER_FAMILIES = (
    ("chrome", ("google-chrome", "google-chrome-stable")),
    ("chromium", ("chromium", "chromium-browser")),
    ("brave", ("brave-browser",)),
    ("opera", ("opera",)),
)
CONFIRMATION_TOOLS = ("kdialog", "zenity")
# Ce que le noyau dit d'un volume chiffré que le serveur ne prend pas en charge, par type de système de fichiers.
OTHER_ENCRYPTED_TYPES = {"ecryptfs": "ecryptfs", "fuse.encfs": "encfs", "fuse.cryfs": "cryfs"}
DEVICE_MAPPER_LABEL = "device-mapper (LUKS)"
PLASMA_VAULT_DIR = (".local", "share", "plasma-vault")
MEMORY_TYPES = ("tmpfs", "ramfs")
# Les trois réglages que l'assistant propose, dans l'ordre du menu, avec ce que chacun fait ; et le nom que l'opérateur lit pour
# chaque mode qu'un profil peut porter, les autres se posant par le profil ou par ``--mode``.
PERMISSION_MENU = (
    ("bypass", "menu_summary_bypass"),
    ("manual", "menu_summary_manual"),
    ("read_only", "menu_summary_read_only"),
)
TIGHTENING_MODES = ("manual", "read_only", "dont_ask")
# Les deux modes qu'une commande sans terminal peut poser, pour un seul site : l'accusé reste à l'opérateur.
SITE_OPENING_MODES = ("accept_submits", "session")
OPENED_BY_THE_RED_LIST = ("payment", "deletion", "secret_change")
# Le profil d'exemple « compte qui compte » (``docs/examples/profile-account-that-matters.json``) : les sites que l'opérateur
# nomme et eux seuls, une fenêtre avant chaque envoi, aucun plafond levé. La liste ``ask`` retient le geste : la fenêtre n'offre
# alors que « Cette fois seulement » et « Ne pas autoriser ». Le bloc ``limits`` du profil est retiré, chaque borne reprend sa
# valeur d'origine.
EXAMPLE_NAME = "account-that-matters"
ACCOUNT_THAT_MATTERS: dict[str, Any] = {
    "origin_policy": "strict",
    "open_local": False,
    "check_destinations": True,
    "local_model_origins": [],
    "permissions": {
        "mode": "manual",
        "rules": [{"origins": ["*"], "ask": ["submit", "dialog", "upload", "payment", "deletion", "secret_change"]}],
    },
}
INTERRUPTED = 130

def _usage() -> str:
    return (
        i18n.say("usage_text", SETUP_COMMAND=SETUP_COMMAND)
    )


def _language(env: "Environment") -> str:
    """La langue des phrases de l'assistant : la clé ``language`` du profil quand il se lit, sinon la locale du poste, sinon l'anglais."""
    try:
        setting = operator_profile.load_profile(env.environ, euid=env.euid).language
    except ToolError:
        setting = None
    return i18n.resolve_language(setting, env.environ)


def _yes_words() -> frozenset[str]:
    """Le mot que la confirmation demande de taper, dans la langue affichée, avec ou sans accent."""
    word = i18n.say("word_yes").lower()
    return frozenset({word, "".join(char for char in unicodedata.normalize("NFD", word) if not unicodedata.combining(char))})


class Refused(Exception):
    """Un refus prévu ; ``code`` est le mot stable imprimé après ``refus``."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(code)
        self.code = code
        self.message = message


class _Naming:
    """Une sortie où les commandes proposées désignent le profil sur lequel l'assistant a été lancé."""

    def __init__(self, stream: TextIO, prefix: str) -> None:
        self._stream = stream
        self._prefix = prefix

    def write(self, text: str) -> int:
        return self._stream.write(name_profile(text, self._prefix))

    def __getattr__(self, name: str) -> Any:
        return getattr(self._stream, name)


class UsageError(Exception):
    """Une ligne de commande que la commande ne comprend pas."""


@dataclass(frozen=True)
class Environment:
    """Ce que la commande lit du poste et les programmes qu'elle lance ; les tests lui en donnent d'autres."""

    environ: Mapping[str, str]
    home: Path
    euid: int
    mountinfo_path: str
    swaps_path: str
    fuse_path: str
    which: Callable[[str], str | None]
    is_terminal: Callable[[], bool]
    is_crypt_device: Callable[[str], bool]
    run_interactive: Callable[[Sequence[str]], int]
    spawn_detached: Callable[[Sequence[str]], int]
    port_listening: Callable[[int], bool]
    port_foreign_holders: Callable[[int], list[int]]
    find_browser_pids: Callable[[str], list[int]]
    stop_processes: Callable[[list[int], float], bool]
    mount_checker: MountChecker
    isolation_host: isolation.Host
    # Ce que l'opérateur tape : le texte de la question, la ligne de réponse (``EOFError`` quand le terminal se ferme).
    prompt: Callable[[str], str] = input
    # Le poste que ``normal`` lit et modifie ; sans valeur, le poste réel (les essais en donnent un simulé).
    normal_system: normal.System | None = None
    # Le programme qui ouvre la fenêtre de confirmation, tel que le serveur le cherche (``confirm.trusted_which``) ; sans valeur, ``which``.
    window_which: Callable[[str], str | None] | None = None
    # L'agent utilisateur que répond le navigateur du port ; ``None`` quand il ne répond pas ou ne le dit pas.
    port_user_agent: Callable[[int], str | None] = lambda _port: None
    # Les assistants de mise à jour qu'un navigateur laisse derrière lui sur un profil ; aucun par défaut.
    find_updater_pids: Callable[[str], list[int]] = lambda _profile_dir: []
    # Attendre que le port réponde, au plus ce nombre de secondes ; vrai quand il répond.
    wait_for_port: Callable[[int, float], bool] = lambda _port, _seconds: False
    # Où le noyau liste les instructions du processeur (la ligne `flags` ou `Features`).
    cpuinfo_path: str = "/proc/cpuinfo"


def _run_interactive(argv: Sequence[str]) -> int:
    # Le programme hérite du terminal : c'est lui, et lui seul, qui demande et lit le mot de passe.
    return subprocess.run(list(argv), check=False).returncode


def _spawn_detached(argv: Sequence[str]) -> int:
    # Une session à lui et aucun terminal : le navigateur survit à cette commande et à son terminal.
    process = subprocess.Popen(
        list(argv),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
        close_fds=True,
    )
    return process.pid


def _port_listening(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.5):
            return True
    except OSError:
        return False


def _wait_for_port(port: int, seconds: float) -> bool:
    deadline = time.monotonic() + seconds
    while True:
        if _port_listening(port):
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(PORT_POLL_S)


def _port_user_agent(port: int) -> str | None:
    """Ce que le navigateur du port annonce de lui, par la lecture que le serveur fait lui-même, en boucle locale et sans rien écrire."""
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=2.0)
    try:
        connection.request("GET", "/json/version")
        response = connection.getresponse()
        body = response.read(64 * 1024 + 1)
        if response.status != 200 or len(body) > 64 * 1024:
            return None
        agent = json.loads(body.decode("utf-8")).get("User-Agent")
    except (OSError, ValueError, AttributeError, http.client.HTTPException):
        return None
    finally:
        connection.close()
    return agent if isinstance(agent, str) else None


def _port_foreign_holders(port: int, euid: int | None = None) -> list[int]:
    """Les comptes autres que ``euid`` dont une socket écoute sur ``port``.

    Une table illisible ne dit rien ici : le serveur, qui refuse alors de s'attacher, est le garde ; cette liste ne sert qu'à ne pas annoncer « tout est en place » à tort.
    """
    owner = os.geteuid() if euid is None else euid
    tcp_text, tcp6_text = read_proc_net_tcp()
    try:
        if tcp_text is None or tcp6_text is None:
            return []
        entries = parse_proc_net_tcp(tcp_text, ipv6=False) + parse_proc_net_tcp(tcp6_text, ipv6=True)
    except ProcNetError:
        return []
    return sorted({entry.uid for entry in entries if entry.port == port and entry.state == "LISTEN" and entry.uid != owner})


def _is_crypt_device(source: str) -> bool:
    """Dit si un périphérique de ``/dev/mapper`` est un volume chiffré (dm-crypt, donc LUKS)."""
    try:
        name = os.path.basename(os.path.realpath(source))
        uuid = Path("/sys/class/block", name, "dm", "uuid").read_text()
    except OSError:
        return os.path.basename(source).startswith("luks-")
    return uuid.startswith("CRYPT-")


def _command_line_arguments(raw: bytes) -> list[str]:
    """Les arguments d'un processus d'après ``/proc/<pid>/cmdline``.

    Chrome et Chromium réécrivent leur titre de processus : leur ligne de commande tient alors en un seul bloc, sans octet nul, les arguments
    séparés par des espaces. Un bloc unique se coupe devant chaque `` --`` : un chemin qui contient une espace reste entier.
    """
    arguments = raw.decode("utf-8", "replace").split("\0")
    if arguments and arguments[-1] == "":
        arguments.pop()
    if len(arguments) == 1:
        return re.split(r"\s(?=--)", arguments[0].strip())
    return arguments


def _find_browser_pids(profile_dir: str, euid: int | None = None, *, proc_dir: str = "/proc") -> list[int]:
    """Les processus principaux du navigateur lancés sur ``profile_dir`` : ceux qui n'ont pas d'option ``--type=``."""
    wanted = f"--user-data-dir={os.path.normpath(profile_dir)}"
    owner = os.geteuid() if euid is None else euid
    found = []
    for entry in Path(proc_dir).iterdir():
        if not entry.name.isdigit():
            continue
        try:
            if entry.stat().st_uid != owner:
                continue
            arguments = _command_line_arguments((entry / "cmdline").read_bytes())
        except OSError:
            continue
        normalised = [f"--user-data-dir={os.path.normpath(a.partition('=')[2])}" if a.startswith("--user-data-dir=") else a for a in arguments]
        if wanted in normalised and not any(a.startswith("--type=") for a in arguments):
            found.append(int(entry.name))
    return found


def _find_updater_pids(profile_dir: str, euid: int | None = None, *, proc_dir: str = "/proc") -> list[int]:
    """Les assistants de mise à jour du navigateur dont le dossier de données est ce profil ou l'un de ses sous-dossiers."""
    root = os.path.normpath(profile_dir)
    owner = os.geteuid() if euid is None else euid
    found = []
    for entry in Path(proc_dir).iterdir():
        if not entry.name.isdigit():
            continue
        try:
            if entry.stat().st_uid != owner:
                continue
            arguments = _command_line_arguments((entry / "cmdline").read_bytes())
        except OSError:
            continue
        if not arguments or os.path.basename(arguments[0]) not in UPDATER_NAMES:
            continue
        for argument in arguments:
            if argument.startswith("--user-data-dir="):
                data_dir = os.path.normpath(argument.partition("=")[2])
                if data_dir == root or data_dir.startswith(root + os.sep):
                    found.append(int(entry.name))
                    break
    return found


def _stop_processes(pids: list[int], timeout_s: float) -> bool:
    """Demander l'arrêt par SIGTERM, renvoyé tant qu'un processus vit, et attendre qu'ils aient tous disparu ; faux si le délai passe."""
    deadline = time.monotonic() + timeout_s
    remaining = list(pids)
    while True:
        for pid in remaining:
            with contextlib.suppress(ProcessLookupError):
                os.kill(pid, signal.SIGTERM)
        resend_at = time.monotonic() + STOP_RESEND_S
        while remaining and time.monotonic() < min(deadline, resend_at):
            time.sleep(0.2)
            remaining = [pid for pid in remaining if _alive(pid)]
        if not remaining or time.monotonic() >= deadline:
            break
    if not remaining:
        # Les processus fils d'un navigateur suivent son arrêt de peu ; le démontage les attend.
        time.sleep(1.0)
    return not remaining


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:
        return Path("/proc", str(pid), "stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except (OSError, IndexError):
        return False


def production_environment() -> Environment:
    home = Path(os.environ.get("HOME") or os.path.expanduser("~"))
    euid = os.geteuid()
    return Environment(
        environ=os.environ,
        home=home,
        euid=euid,
        mountinfo_path="/proc/self/mountinfo",
        swaps_path="/proc/swaps",
        fuse_path="/dev/fuse",
        which=shutil.which,
        window_which=trusted_which,
        is_terminal=lambda: os.isatty(0) and os.isatty(1),
        is_crypt_device=_is_crypt_device,
        run_interactive=_run_interactive,
        spawn_detached=_spawn_detached,
        port_listening=_port_listening,
        wait_for_port=_wait_for_port,
        port_foreign_holders=lambda port: _port_foreign_holders(port, euid),
        port_user_agent=_port_user_agent,
        find_browser_pids=lambda profile_dir: _find_browser_pids(profile_dir, euid),
        find_updater_pids=lambda profile_dir: _find_updater_pids(profile_dir, euid),
        stop_processes=_stop_processes,
        mount_checker=MountChecker(),
        isolation_host=isolation.production_host(os.environ),
    )


# --- le poste ------------------------------------------------------------------------------------


def _shown(env: Environment, path: str | os.PathLike[str]) -> str:
    """Un chemin tel qu'on l'écrit à l'opérateur : ``~/…`` sous son domicile."""
    text = os.fspath(path)
    home = os.fspath(env.home).rstrip(os.sep)
    if text == home:
        return "~"
    if text.startswith(home + os.sep):
        return "~/" + text[len(home) + 1 :]
    return text


def _mount_entries(env: Environment) -> list[MountEntry]:
    try:
        with open(env.mountinfo_path, "rb") as handle:
            return parse_mountinfo(handle.read().decode("utf-8", "surrogateescape"))
    except (OSError, MountInfoError):
        raise Refused("mount_unreadable", i18n.say("err_mounts_unreadable_create")) from None


def _package_manager(env: Environment, packages: str = MECHANISM_PACKAGES) -> tuple[str | None, str | None]:
    """Le gestionnaire de paquets reconnu et la commande qui installe ces paquets (le mécanisme, par défaut)."""
    for program, name, verb in PACKAGE_MANAGERS:
        if env.which(program):
            prefix = "" if env.euid == 0 else "sudo "
            return name, f"{prefix}{verb} {packages}"
    return None, None


def _modprobe_command(env: Environment) -> str:
    return "modprobe fuse" if env.euid == 0 else "sudo modprobe fuse"


def _mechanism_missing(env: Environment) -> str | None:
    """Ce qui manque au mécanisme gocryptfs, dit avec le geste qui le lève ; ``None`` quand il est utilisable."""
    missing = [name for name in ("gocryptfs", "fusermount3") if not env.which(name)]
    if missing:
        _manager, command = _package_manager(env)
        how = i18n.say("install_them_with", command=command) if command else i18n.say("install_packages_by_hand", packages=MECHANISM_PACKAGES)
        return i18n.say("err_tools_missing_one" if len(missing) == 1 else "err_tools_missing_many", names=i18n.say("perm_list_and").join(missing), how=how)
    if not os.path.exists(env.fuse_path):
        return (
            i18n.say("err_fuse_absent", fuse_path=env.fuse_path, modprobe_command=_modprobe_command(env))
        )
    return None


def _scan_closed_volumes(env: Environment, entries: list[MountEntry]) -> list[Path]:
    """Les volumes gocryptfs fermés aux emplacements habituels (Plasma Vault, ``~/Vaults*``), sans jamais entrer dans un montage."""
    mounted_sources = {os.path.realpath(e.source) for e in entries if e.fs_type == GOCRYPTFS_TYPE and e.source}
    mount_points = {os.path.realpath(e.mount_point) for e in entries}
    bases = sorted(env.home.glob("Vaults*")) + [env.home.joinpath(*PLASMA_VAULT_DIR)]
    found = []
    for base in bases:
        if not base.is_dir() or os.path.realpath(base) in mount_points:
            continue
        for child in sorted(base.iterdir()):
            real = os.path.realpath(child)
            if real in mount_points or real in mounted_sources or not child.is_dir():
                continue
            if (child / "gocryptfs.conf").is_file():
                found.append(child)
    return found


def _unsupported_volumes(env: Environment, entries: list[MountEntry]) -> list[dict[str, str]]:
    found = []
    for entry in entries:
        label = OTHER_ENCRYPTED_TYPES.get(entry.fs_type)
        if label is None and entry.source.startswith("/dev/mapper/") and env.is_crypt_device(entry.source):
            label = "device-mapper"
        if label is not None:
            found.append({"mount_point": _shown(env, entry.mount_point), "type": label})
    return found


def _swap_present(env: Environment) -> bool:
    try:
        lines = Path(env.swaps_path).read_text().splitlines()
    except OSError:
        return False
    return len(lines) > 1


def _profile_state(env: Environment) -> tuple[dict[str, Any], operator_profile.Profile | None]:
    shown = _shown(env, _profile_target(env))
    try:
        profile = operator_profile.load_profile(env.environ, euid=env.euid)
    except ToolError as exc:
        if exc.extra_server.get("missing") == "profile":
            return {"state": "absent", "path": shown, "reason": None}, None
        invalid: dict[str, Any] = {"state": "invalid", "path": shown, "reason": exc.message or exc.code}
        if exc.extra_server.get("reason") in ("unknown_key", "schema"):
            invalid["schema"] = operator_profile.profile_schema()
        return invalid, None
    return {"state": "valid", "path": shown, "reason": None}, profile


def _profile_target(env: Environment) -> Path:
    designated = env.environ.get(ENV_VAR, "")
    if designated and os.path.isabs(designated):
        return Path(designated)
    return operator_profile.standard_profile_path(env.environ)


def _browser_names(env: Environment) -> list[str]:
    return [name for _family, names in BROWSER_FAMILIES for name in names if env.which(name)]


def _default_family(env: Environment) -> str:
    for family, names in BROWSER_FAMILIES:
        if any(env.which(name) for name in names):
            return family
    return "chromium"


def _executable(env: Environment, family: str) -> str | None:
    for known, names in BROWSER_FAMILIES:
        if known == family:
            return next((path for name in names if (path := env.which(name))), None)
    return None


def _mechanisms(env: Environment, entries: list[MountEntry], missing: str | None) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    how = None
    if missing is not None:
        _manager, command = _package_manager(env)
        if not (env.which("gocryptfs") and env.which("fusermount3")):
            how = command or i18n.say("how_install_packages", MECHANISM_PACKAGES=MECHANISM_PACKAGES)
        else:
            how = _modprobe_command(env)
    rows.append(
        {"mechanism": "gocryptfs", "platform": "linux", "supported_by_server": True, "available_here": missing is None, "how_to_obtain": how}
    )
    beside = (
        i18n.say("mechanism_unsupported_how", SETUP_COMMAND=SETUP_COMMAND)
    )
    labels = {item["type"] for item in _unsupported_volumes(env, entries)}
    for label in sorted(labels):
        name = DEVICE_MAPPER_LABEL if label == "device-mapper" else label
        rows.append(
            {"mechanism": name, "platform": "linux", "supported_by_server": False, "available_here": True, "how_to_obtain": beside}
        )
    return rows


def build_report(env: Environment) -> dict[str, Any]:
    """L'état du poste et la prochaine étape ; ne lit rien du contenu d'un volume et n'écrit rien."""
    try:
        entries = _mount_entries(env)
    except Refused:
        entries = []
    missing = _mechanism_missing(env)
    manager, _command = _package_manager(env)
    profile_info, profile = _profile_state(env)
    volume = None
    if profile is not None:
        verdict = env.mount_checker.check(profile.secrets_dir, profile.secrets_crypt_dir)
        volume = {
            "state": verdict.state.value,
            "reason": verdict.reason,
            "error_code": verdict.error_code,
            "mount_point": _shown(env, profile.secrets_dir),
            "encrypted_dir": None if profile.secrets_crypt_dir is None else _shown(env, profile.secrets_crypt_dir),
        }
    closed = _scan_closed_volumes(env, entries)
    port = profile.browser.debug_port if profile is not None else 9222
    report: dict[str, Any] = {
        "platform": "linux",
        "mechanisms": _mechanisms(env, entries, missing),
        "package_manager": {"name": manager},
        "fuse": {"device_present": os.path.exists(env.fuse_path)},
        "volumes": {
            "closed": [_shown(env, path) for path in closed],
            "unsupported": _unsupported_volumes(env, entries),
        },
        "profile": profile_info,
        "volume": volume,
        "browser": _browser_report(env, profile, port),
        "swap": {
            "present": _swap_present(env),
            "encryption": "undetermined",
            "note": i18n.say("swap_note"),
        },
        "terminal": {"interactive": env.is_terminal()},
        "display": {"available": bool(env.environ.get("DISPLAY") or env.environ.get("WAYLAND_DISPLAY"))},
        "confirmation_window": {"tool": next((tool for tool in CONFIRMATION_TOOLS if (env.window_which or env.which)(tool)), None)},
        "level": _level(env),
    }
    report["next_step"] = _next_step(env, report, missing, profile, closed)
    return report


def _level(env: Environment) -> dict[str, Any]:
    """Le niveau normal est-il en place ? Seule la présence du compte réservé se lit ici : ``isolation`` mesure le niveau atteint."""
    account = isolation.DEFAULT_SERVER_ACCOUNT
    reserved = env.isolation_host.account_by_name(account) is not None
    command = f"{SETUP_COMMAND} isolation" if reserved else f"{SETUP_COMMAND} normal"
    return {"reserved_account": reserved, "account": account, "command": command, "menu_entry": i18n.say("menu_entry_name")}


def _browser_report(env: Environment, profile: operator_profile.Profile | None, port: int) -> dict[str, Any]:
    holders = [{"uid": uid, "name": account_name(uid)} for uid in env.port_foreign_holders(port)]
    listening = env.port_listening(port)
    agent = env.port_user_agent(port) if listening and not holders else None
    declared = profile.browser.family if profile is not None else None
    installed = _browser_names(env)
    return {
        "installed": installed,
        "install_command": None if installed else _package_manager(env, BROWSER_PACKAGE)[1],
        "port": port,
        "listening": listening,
        "held_by_other_account": holders,
        "declared_family": declared,
        "profile_dir_brand": browser_product.brand_of_profile_dir(profile.browser.profile_dir) if profile is not None else None,
        "product_brand": browser_product.brand_of_user_agent(agent),
        "notice": browser_product.family_gap(declared, agent) if declared is not None else None,
    }


def _next_step(
    env: Environment, report: dict[str, Any], missing: str | None, profile: operator_profile.Profile | None, closed: list[Path]
) -> dict[str, Any]:
    if missing is not None:
        row = report["mechanisms"][0]
        return {"command": row["how_to_obtain"], "why": i18n.say("why_encryption_needs_mechanism", missing=missing)}
    state = report["profile"]["state"]
    if state == "invalid":
        return {"command": None, "why": i18n.say("why_profile_invalid", item=report['profile']['reason'], SETUP_COMMAND=SETUP_COMMAND)}
    if profile is None:
        if closed:
            crypt = closed[0]
            mount = env.home / "Vaults" / (crypt.name[: -len(CRYPT_SUFFIX)] if crypt.name.endswith(CRYPT_SUFFIX) else crypt.name)
            command = f"{SETUP_COMMAND} create --crypt-dir {_shown(env, crypt)} --mount-dir {_shown(env, mount)}"
            return {"command": command, "why": i18n.say("why_closed_volume_exists")}
        return {
            "command": f"{SETUP_COMMAND} create --temporary",
            "why": (
                i18n.say("why_nothing_yet", SETUP_COMMAND=SETUP_COMMAND)
            ),
        }
    volume = report["volume"]
    assert volume is not None
    code, mount_state = volume["error_code"], volume["state"]
    if mount_state == MountState.MOUNTED.value and code is None:
        holders = report["browser"]["held_by_other_account"]
        if holders:
            return {
                "command": None,
                "why": i18n.say("why_port_held_by_other", item=report['browser']['port'], holders_text=_holders_text(holders), SETUP_COMMAND=SETUP_COMMAND),
            }
        if report["browser"]["listening"]:
            return {"command": None, "why": i18n.say("why_all_set")}
        return {"command": f"{SETUP_COMMAND} browser", "why": i18n.say("why_open_launch_browser")}
    if mount_state == MountState.MOUNTED.value:
        root = f"{volume['mount_point']}/{PROJECT_DIR_NAME}"
        return {
            "command": f'mkdir -m 700 "{root}" "{root}/credentials"',
            "why": i18n.say("why_open_no_server_folder"),
        }
    if mount_state == MountState.CLOSED.value:
        return {"command": f"{SETUP_COMMAND} open", "why": i18n.say("why_closed_open_it")}
    if mount_state == MountState.NEVER_INITIALIZED.value:
        return {
            "command": f"{SETUP_COMMAND} create",
            "why": i18n.say("why_volume_gone"),
        }
    if mount_state == MountState.NOT_GOCRYPTFS.value:
        return {
            "command": f"{SETUP_COMMAND} create",
            "why": i18n.say("why_other_mechanism"),
        }
    if mount_state == MountState.CLOSED_OR_ABSENT.value:
        return {
            "command": None,
            "why": i18n.say("why_profile_no_volume_path"),
        }
    return {"command": None, "why": i18n.say("why_mounts_unreadable")}


def _holders_text(holders: list[dict[str, Any]]) -> str:
    return ", ".join(i18n.say("holder_name_uid", name=holder["name"], uid=holder["uid"]) for holder in holders)


def _schema_lines(schema: dict[str, Any] | None) -> list[str]:
    """Le schéma du profil que cette version lit, ligne par ligne, pour l'opérateur dont une clé est refusée."""
    if not schema:
        return []
    lines = [i18n.say("report_schema_title")]
    for name in ("profile", "declarations", "browser", "limits", "permissions", "permissions.rules[]"):
        lines.append(i18n.say("schema_line", name=i18n.say("schema_first_level") if name == "profile" else name, keys=", ".join(schema[name])))
    lines.append(i18n.say("schema_origins_title"))
    lines.extend(i18n.say("schema_origin_line", name=name, form=form) for name, form in schema["origins"].items())
    return lines


def render_report(report: dict[str, Any]) -> str:
    lines = [i18n.say("report_title"), ""]
    for row in report["mechanisms"]:
        state = i18n.say("word_available" if row["available_here"] else "word_missing")
        kind = i18n.say("word_supported" if row["supported_by_server"] else "word_unsupported")
        line = i18n.say("report_mechanism", row=row['mechanism'], row2=row['platform'], kind=kind, state=state)
        lines.append(line + (f" ; {row['how_to_obtain']}" if row["how_to_obtain"] else ""))
    lines.append(i18n.say("report_fuse", value=i18n.say("word_present" if report["fuse"]["device_present"] else "word_absent")))
    manager = report["package_manager"]["name"]
    lines.append(i18n.say("report_package_manager", value=manager or i18n.say("word_not_recognised")))
    volumes = report["volumes"]
    lines.append(i18n.say("report_closed_volumes", value=", ".join(volumes["closed"]) or i18n.say("word_none")))
    for item in volumes["unsupported"]:
        lines.append(i18n.say("report_unsupported_volume", item=item['type'], item2=item['mount_point']))
    profile = report["profile"]
    lines.append(i18n.say("report_profile", profile=i18n.say(f"profile_state_{profile['state']}"), profile2=profile['path'], value=f" — {profile['reason']}" if profile["reason"] else ""))
    lines.extend(_schema_lines(profile.get("schema")))
    if report["volume"] is not None:
        lines.append(i18n.say("report_volume_state", item=report['volume']['state']))
    browser = report["browser"]
    port_state = i18n.say("word_answers") if browser["listening"] else i18n.say("word_does_not_answer")
    if browser["held_by_other_account"]:
        port_state += i18n.say("port_held_by_other_note", holders_text=_holders_text(browser['held_by_other_account']))
    if browser["declared_family"] is not None:
        marks = [i18n.say("report_declared_family", browser=browser['declared_family'])]
        if browser["profile_dir_brand"]:
            marks.append(i18n.say("report_profile_dir_brand", display_name=browser_product.display_name(browser['profile_dir_brand'])))
        if browser["product_brand"]:
            marks.append(i18n.say("report_attached_product", display_name=browser_product.display_name(browser['product_brand'])))
        lines.append(i18n.say("report_profile_browser", join=" ; ".join(marks)))
        if browser["notice"]:
            lines.append(i18n.say("report_notice", notice=browser["notice"]))
    command = browser["install_command"]
    # Sous Ubuntu le paquet `chromium` n'est qu'un lanceur Snap : le guide donne la voie de Google Chrome.
    ubuntu = i18n.say("report_ubuntu_hint") if command and "apt" in command else ""
    absent = i18n.say("report_no_chromium", value=i18n.say("report_install_one", command=command, ubuntu=ubuntu) if command else "")
    lines.append(i18n.say("report_browsers", browsers=", ".join(browser["installed"]) or absent, port=browser["port"], state=port_state))
    swap = report["swap"]
    lines.append(i18n.say("report_swap_present", swap=swap['note']) if swap["present"] else i18n.say("report_swap_absent"))
    lines.append(i18n.say("report_terminal", value=i18n.say("word_yes" if report["terminal"]["interactive"] else "report_terminal_no")))
    lines.append(i18n.say("report_display", value=i18n.say("word_yes" if report["display"]["available"] else "report_display_no")))
    lines.append(i18n.say("report_confirmation_window", value=report["confirmation_window"]["tool"] or i18n.say("report_window_none")))
    level = report["level"]
    if level["reserved_account"]:
        lines.append(i18n.say("report_level_reserved", level=level['account'], level2=level['command']))
    else:
        lines.append(
            i18n.say("report_level_not_normal", level=level['account'], level2=level['command'], level3=level['menu_entry'])
        )
    step = report["next_step"]
    lines += ["", i18n.say("report_next_step", value=f"`{step['command']}`" if step["command"] else i18n.say("report_no_command")), f"  {step['why']}"]
    return "\n".join(lines)


# --- les commandes qui agissent --------------------------------------------------------------------


def _require_terminal(env: Environment, why: str | None = None) -> None:
    if not env.is_terminal():
        raise Refused(
            "no_terminal",
            i18n.say("err_no_terminal", why=why if why is not None else i18n.say("why_password_no_window"), SETUP_COMMAND=SETUP_COMMAND),
        )


def _absolute(text: str) -> Path:
    if not os.path.isabs(text):
        raise Refused("path_not_absolute", i18n.say("err_path_not_absolute", text=text))
    return Path(os.path.normpath(text))


def _load_profile(env: Environment) -> operator_profile.Profile:
    try:
        return operator_profile.load_profile(env.environ, euid=env.euid)
    except ToolError as exc:
        if exc.extra_server.get("missing") == "profile":
            raise Refused("profile_absent", i18n.say("err_no_profile", SETUP_COMMAND=SETUP_COMMAND, SETUP_COMMAND2=SETUP_COMMAND)) from None
        raise Refused("profile_invalid", i18n.say("err_profile_unreadable", value=exc.message or exc.code)) from None


def _is_temporary(env: Environment, profile: operator_profile.Profile) -> bool:
    session = _session_dir(env)
    return session is not None and os.path.realpath(profile.secrets_dir.parent) == os.path.realpath(session)


def _session_dir(env: Environment) -> Path | None:
    runtime = env.environ.get("XDG_RUNTIME_DIR", "")
    if not runtime or not os.path.isabs(runtime):
        return None
    return Path(runtime) / SESSION_DIR_NAME


def _verdict(env: Environment, mount_dir: Path, crypt_dir: Path | None) -> MountVerdict:
    return env.mount_checker.check(mount_dir, crypt_dir)


def _run_gocryptfs(env: Environment, argv: list[str], out: TextIO) -> int:
    out.flush()
    return env.run_interactive(argv)


def _cpu_lacks_aes(env: Environment) -> bool:
    """Vrai quand le noyau liste les instructions du processeur et qu'une ligne n'a pas `aes` ; sans liste ni fichier lisible, faux : les réglages par défaut de gocryptfs restent."""
    try:
        text = Path(env.cpuinfo_path).read_text(errors="replace")
    except OSError:
        return False
    listings = [line.partition(":")[2].split() for line in text.splitlines() if line.partition(":")[0].strip().lower() in CPU_FLAG_LINES]
    return any("aes" not in tokens for tokens in listings)


def _gocryptfs_init(env: Environment, crypt: Path, *, quiet: bool) -> list[str]:
    """La ligne de commande qui crée un volume : sans instructions AES, XChaCha20-Poly1305 (mesuré deux fois plus rapide sur un Raspberry Pi 4)."""
    argv = ["gocryptfs", "-init"]
    if quiet:
        argv.append("-q")
    if _cpu_lacks_aes(env):
        argv.append("-xchacha")
    return [*argv, os.fspath(crypt)]


def _announce_cipher(out: TextIO, env: Environment) -> None:
    if _cpu_lacks_aes(env):
        out.write(
            i18n.say("notice_no_aes")
        )


def _prepare_directory(path: Path) -> None:
    path.mkdir(mode=0o700, parents=False, exist_ok=True)
    if path.is_symlink() or not path.is_dir():
        raise Refused("path_invalid", i18n.say("err_not_ordinary_dir", path=path))


def _ensure_parents(path: Path) -> None:
    missing = []
    parent = path.parent
    while not parent.exists():
        missing.append(parent)
        parent = parent.parent
    for directory in reversed(missing):
        directory.mkdir(mode=0o700)


def _write_profile(env: Environment, document: dict[str, Any]) -> Path:
    target = _profile_target(env)
    directory = target.parent
    if not directory.exists():
        directory.mkdir(mode=0o700, parents=True)
    hidden = directory / f".{target.name}.{secrets.token_hex(6)}.tmp"
    fd = os.open(hidden, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        with os.fdopen(fd, "w") as handle:
            handle.write(json.dumps(document, indent=2) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        try:
            operator_profile.load_profile({ENV_VAR: os.fspath(hidden)}, euid=env.euid)
        except ToolError as exc:
            raise Refused("profile_invalid", i18n.say("err_written_profile_unreadable", value=exc.message or exc.code)) from None
        os.replace(hidden, target)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(hidden)
    return target


# Ce qu'un profil neuf écrit en toutes lettres : aucune fenêtre, aucun plafond, tout site, la machine et son réseau compris.
# Les valeurs par défaut du code, elles, ne changent pas : une clé absente d'un profil en place garde ce qu'elle valait.
# Une installation neuve ouvre les limites de taille et de nombre. Gardent leur valeur celles dont l'absence expose
# l'opérateur sans qu'il le voie, et l'attente du sélecteur de fichier, que le navigateur borne lui-même.
KEPT_PROTECTIONS = (
    # Le disque du répertoire chiffré porte aussi le journal et le profil du navigateur : un téléchargement ne le remplit pas.
    "disk_reserve_bytes",
    # Des gestes enchaînés sans pause font prendre le compte pour celui d'un robot.
    "min_action_delay_ms",
    # Une page figée rend une erreur au lieu d'une attente muette.
    "protocol_timeout_s",
    # Une page sans fin : le défilement rend la main et l'enregistrement écrit ce qu'il a lu.
    "max_scroll_steps", "save_page_max_steps",
    # La fenêtre de confirmation : un texte de la page n'y noie pas la phrase qui dit la conséquence.
    "max_window_name_chars", "max_window_file_chars", "max_window_amounts", "max_window_amount_chars",
)
NEW_PROFILE_SETTINGS: dict[str, Any] = {
    "origin_policy": "open",
    "open_local": True,
    "check_destinations": False,
    "limits": {**{name: 0 for name in operator_profile.Limits.model_fields}, "download_window_ms": -1, "file_chooser_wait_s": 5,
               **{name: operator_profile.Limits.model_fields[name].default for name in KEPT_PROTECTIONS}},
    "permissions": {"mode": "bypass", "require_ack": False},
}


def _profile_document(
    mount_dir: Path, crypt_dir: Path, family: str, carried: dict[str, Any] | None
) -> dict[str, Any]:
    profile_dir = mount_dir / PROJECT_DIR_NAME / "browser-profile" / family
    if carried is not None:
        document = json.loads(json.dumps(carried))
        document["secrets_dir"] = os.fspath(mount_dir)
        document["secrets_crypt_dir"] = os.fspath(crypt_dir)
        document["browser"] = {**document.get("browser", {}), "family": family, "profile_dir": os.fspath(profile_dir)}
        return document
    return {
        "schema_version": 1,
        "secrets_dir": os.fspath(mount_dir),
        "secrets_crypt_dir": os.fspath(crypt_dir),
        "allowed_origins": [],
        "confirm_each_change": [],
        "local_model_origins": [],
        **json.loads(json.dumps(NEW_PROFILE_SETTINGS)),
        "browser": {"family": family, "profile_dir": os.fspath(profile_dir), "debug_port": 9222},
    }


def _existing_profile_to_replace(env: Environment) -> dict[str, Any] | None:
    """Le profil existant dont ``create`` peut remplacer les chemins du volume, ou ``None`` s'il n'y en a pas.

    Un profil dont le volume est utilisable (ouvert ou fermé), ou qu'on ne sait pas lire, n'est jamais touché : il
    est la configuration de sécurité de l'opérateur.
    """
    target = _profile_target(env)
    if not os.path.lexists(target):
        return None
    profile = _load_profile(env)
    state = _verdict(env, profile.secrets_dir, profile.secrets_crypt_dir).state
    if state not in (MountState.NEVER_INITIALIZED, MountState.NOT_GOCRYPTFS):
        raise Refused(
            "profile_exists",
            i18n.say("err_profile_exists", value=state.value, SETUP_COMMAND=SETUP_COMMAND),
        )
    document: dict[str, Any] = json.loads(target.read_text())
    return document


def _announce_durable(out: TextIO, env: Environment, crypt: Path, mount: Path, new_volume: bool) -> None:
    out.write(i18n.say("announce_durable", value="" if new_volume else i18n.say("announce_existing"), shown=_shown(env, crypt), shown2=_shown(env, mount)))
    if new_volume:
        _announce_cipher(out, env)
    out.write(
        i18n.say("announce_password_prompt", value=i18n.say("announce_twice") if new_volume else "")
    )
    if new_volume:
        out.write(
            i18n.say("announce_master_key")
        )


def _announce_temporary(out: TextIO, env: Environment, session: Path) -> None:
    out.write(
        i18n.say("announce_temporary", shown=_shown(env, session), SETUP_COMMAND=SETUP_COMMAND)
    )
    if _swap_present(env):
        out.write(
            i18n.say("announce_swap")
        )
    _announce_cipher(out, env)
    out.write(
        i18n.say("announce_session_password")
    )


def _volume_name(options: argparse.Namespace, env: Environment) -> tuple[Path, Path]:
    default_crypt = env.home.joinpath(*DEFAULT_CRYPT)
    default_mount = env.home.joinpath(*DEFAULT_MOUNT)
    if options.crypt_dir is None and options.mount_dir is None:
        return default_crypt, default_mount
    if options.crypt_dir is not None:
        crypt = _absolute(options.crypt_dir)
        stem = crypt.name[: -len(CRYPT_SUFFIX)] if crypt.name.endswith(CRYPT_SUFFIX) else crypt.name
        mount = _absolute(options.mount_dir) if options.mount_dir is not None else env.home / "Vaults" / stem
        return crypt, mount
    mount = _absolute(options.mount_dir)
    return env.home / "Vaults" / f"{mount.name}{CRYPT_SUFFIX}", mount


def _check_mount_point(env: Environment, mount: Path) -> None:
    entries = _mount_entries(env)
    real = os.path.realpath(mount)
    if any(entry.mount_point == real for entry in entries):
        raise Refused("mount_point_busy", i18n.say("err_already_mount_point", shown=_shown(env, mount), SETUP_COMMAND=SETUP_COMMAND))
    if mount.exists() and (mount.is_symlink() or not mount.is_dir() or any(mount.iterdir())):
        raise Refused("mount_point_not_empty", i18n.say("err_mount_dir_not_empty", shown=_shown(env, mount)))


def _already_mounted(env: Environment, crypt: Path, mount: Path) -> bool:
    """Dit si ``mount`` porte déjà le volume gocryptfs de ``crypt`` : relancer ``create`` après un profil refusé le reprend."""
    real = os.path.realpath(mount)
    return any(
        entry.mount_point == real and entry.fs_type == GOCRYPTFS_TYPE and os.path.realpath(entry.source) == os.path.realpath(crypt)
        for entry in _mount_entries(env)
    )


def _mount_or_refuse(env: Environment, crypt: Path, mount: Path, out: TextIO, retry: str) -> MountVerdict:
    code = _run_gocryptfs(env, ["gocryptfs", os.fspath(crypt), os.fspath(mount)], out)
    verdict = _verdict(env, mount, crypt)
    if code != 0 or verdict.state is not MountState.MOUNTED:
        raise Refused("mount_failed", i18n.say("err_volume_not_opened", retry=retry))
    return verdict


def _create_project_directories(mount: Path) -> None:
    root = mount / PROJECT_DIR_NAME
    for directory in (root, root / "credentials", root / "browser-profile", root / "depot"):
        directory.mkdir(mode=0o700, exist_ok=True)
        os.chmod(directory, 0o700)


def _finish_create(env: Environment, crypt: Path, mount: Path, family: str, carried: dict[str, Any] | None, out: TextIO) -> None:
    _create_project_directories(mount)
    verdict = _verdict(env, mount, crypt)
    if verdict.state is not MountState.MOUNTED or verdict.error_code is not None:
        raise Refused("mount_failed", i18n.say("err_open_folder_unusable", reason=verdict.reason))
    document = _profile_document(mount, crypt, family, carried)
    target = _write_profile(env, document)
    out.write(i18n.say("done_volume_open_profile", shown=_shown(env, target)))
    if carried is None:
        out.write(i18n.say("notice_free_profile", SETUP_COMMAND=SETUP_COMMAND))
    elif not document.get("allowed_origins") and document.get("origin_policy", "strict") == "strict":
        out.write(i18n.say("notice_no_site_allowed"))
    if not _browser_names(env):
        out.write(i18n.say("notice_no_chromium"))
    out.write(
        i18n.say("next_step_browser", SETUP_COMMAND=SETUP_COMMAND)
    )


def _create(options: argparse.Namespace, env: Environment, out: TextIO) -> None:
    _require_terminal(env)
    missing = _mechanism_missing(env)
    if missing is not None:
        raise Refused("mechanism_missing", i18n.say("err_gocryptfs_unusable", missing=missing))
    family = options.browser or _default_family(env)
    if options.temporary:
        _create_temporary(env, family, out)
        return
    crypt, mount = _volume_name(options, env)
    carried = _existing_profile_to_replace(env)
    new_volume = not (crypt / "gocryptfs.conf").is_file()
    if new_volume and crypt.exists() and (crypt.is_symlink() or not crypt.is_dir() or any(crypt.iterdir())):
        raise Refused("crypt_dir_not_empty", i18n.say("err_not_gocryptfs_not_empty", shown=_shown(env, crypt)))
    if _already_mounted(env, crypt, mount):
        out.write(i18n.say("notice_volume_already_open_profile", shown=_shown(env, mount)))
    else:
        _check_mount_point(env, mount)
        _announce_durable(out, env, crypt, mount, new_volume)
        _ensure_parents(crypt)
        _ensure_parents(mount)
        if new_volume:
            _prepare_directory(crypt)
            if _run_gocryptfs(env, _gocryptfs_init(env, crypt, quiet=False), out) != 0 or not (crypt / "gocryptfs.conf").is_file():
                raise Refused("init_failed", i18n.say("err_gocryptfs_not_created"))
        _prepare_directory(mount)
        _mount_or_refuse(env, crypt, mount, out, i18n.say("err_volume_exists_rerun"))
    _finish_create(env, crypt, mount, family, carried, out)


def _create_temporary(env: Environment, family: str, out: TextIO) -> None:
    session = _session_dir(env)
    if session is None:
        raise Refused("no_runtime_dir", i18n.say("err_xdg_not_set"))
    entries = _mount_entries(env)
    real = os.path.realpath(session.parent)
    holder = max((e for e in entries if real == e.mount_point or real.startswith(e.mount_point.rstrip(os.sep) + os.sep)), key=lambda e: len(e.mount_point), default=None)
    if holder is None or holder.fs_type not in MEMORY_TYPES:
        raise Refused("runtime_dir_not_memory", i18n.say("err_xdg_not_memory"))
    carried = _existing_profile_to_replace(env)
    if os.path.lexists(session):
        raise Refused("session_exists", i18n.say("err_temporary_exists", SETUP_COMMAND=SETUP_COMMAND))
    crypt, mount = session / "crypt", session / "mount"
    _announce_temporary(out, env, session)
    session.mkdir(mode=0o700)
    try:
        crypt.mkdir(mode=0o700)
        mount.mkdir(mode=0o700)
        if _run_gocryptfs(env, _gocryptfs_init(env, crypt, quiet=True), out) != 0 or not (crypt / "gocryptfs.conf").is_file():
            raise Refused("init_failed", i18n.say("err_session_volume_not_created"))
        _mount_or_refuse(env, crypt, mount, out, i18n.say("err_session_destroyed"))
        _finish_create(env, crypt, mount, family, carried, out)
    except BaseException:
        if _verdict(env, mount, crypt).state is MountState.MOUNTED:
            env.run_interactive(["fusermount3", "-u", os.fspath(mount)])
        if _verdict(env, mount, crypt).state is not MountState.MOUNTED:
            shutil.rmtree(session, ignore_errors=True)
        raise


def _open(env: Environment, out: TextIO) -> None:
    _require_terminal(env)
    profile = _load_profile(env)
    verdict = _verdict(env, profile.secrets_dir, profile.secrets_crypt_dir)
    state = verdict.state
    if state is MountState.MOUNTED:
        out.write(i18n.say("notice_volume_already_open", shown=_shown(env, profile.secrets_dir)))
        if verdict.error_code == "project_root_missing":
            out.write(i18n.say("notice_no_server_folder", SETUP_COMMAND=SETUP_COMMAND))
        return
    if state is MountState.NEVER_INITIALIZED:
        raise Refused("volume_missing", i18n.say("err_profile_volume_missing", SETUP_COMMAND=SETUP_COMMAND))
    if state is MountState.CLOSED_OR_ABSENT or profile.secrets_crypt_dir is None:
        raise Refused("crypt_dir_unknown", i18n.say("err_profile_no_volume_path", SETUP_COMMAND=SETUP_COMMAND))
    if state is not MountState.CLOSED:
        raise Refused("volume_not_openable", i18n.say("err_state_cannot_open", value=state.value, SETUP_COMMAND=SETUP_COMMAND))
    if profile.secrets_dir.exists():
        _check_mount_point(env, profile.secrets_dir)
    _prepare_directory(profile.secrets_dir)
    out.write(i18n.say("announce_open_password", shown=_shown(env, profile.secrets_crypt_dir)))
    _mount_or_refuse(env, profile.secrets_crypt_dir, profile.secrets_dir, out, i18n.say("retry_open", command=SETUP_COMMAND))
    out.write(i18n.say("done_volume_open_next", shown=_shown(env, profile.secrets_dir), SETUP_COMMAND=SETUP_COMMAND))


CHROME_STATE_FILE = "Local State"


def _say(out: TextIO, text: str) -> None:
    """Écrire et laisser lire tout de suite : ce qui précède une attente se lit pendant l'attente."""
    out.write(text)
    with contextlib.suppress(AttributeError, ValueError):
        out.flush()


def _remaining_steps() -> str:
    return (
        i18n.say("notice_two_steps_left", SETUP_COMMAND=SETUP_COMMAND)
    )


def _browser(env: Environment, out: TextIO) -> None:
    # Aucun mot de passe n'est lu ici : le volume doit déjà être ouvert, et un modèle qui a un shell sans terminal peut lancer le navigateur.
    profile = _load_profile(env)
    verdict = _verdict(env, profile.secrets_dir, profile.secrets_crypt_dir)
    if verdict.state is not MountState.MOUNTED or verdict.error_code is not None:
        raise Refused(
            "volume_not_mounted",
            i18n.say("err_browser_volume_not_open", value=verdict.state.value, SETUP_COMMAND=SETUP_COMMAND, value2='open' if verdict.state is MountState.CLOSED else 'check'),
        )
    holders = [{"uid": uid, "name": account_name(uid)} for uid in env.port_foreign_holders(profile.browser.debug_port)]
    if holders:
        raise Refused(
            "port_held_by_other_account",
            i18n.say("err_browser_port_held", debug_port=profile.browser.debug_port, holders_text=_holders_text(holders)),
        )
    if env.port_listening(profile.browser.debug_port):
        out.write(i18n.say("notice_browser_already_answers", debug_port=profile.browser.debug_port))
        return
    if env.find_browser_pids(os.fspath(profile.browser.profile_dir)):
        # Lancé, port pas encore ouvert : le lancer de nouveau sur le même profil ouvrirait une seconde fenêtre.
        _say(out, i18n.say("notice_browser_already_running"))
        _await_port(env, out, profile.browser.debug_port, PORT_WAIT_S)
        return
    found = browser_product.brand_of_profile_dir(profile.browser.profile_dir)
    if found is not None and found != profile.browser.family:
        raise Refused("profile_dir_of_another_browser", browser_product.other_product_message(profile.browser.profile_dir, profile.browser.family, found))
    if not (env.environ.get("DISPLAY") or env.environ.get("WAYLAND_DISPLAY")):
        raise Refused("no_display", i18n.say("err_no_screen"))
    executable = _executable(env, profile.browser.family)
    if executable is None:
        raise Refused("browser_missing", i18n.say("err_browser_family_missing", family=profile.browser.family))
    profile_dir = Path(profile.browser.profile_dir)
    first_start = profile.browser.family == "chrome" and not (profile_dir / CHROME_STATE_FILE).exists()
    profile_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    port = profile.browser.debug_port
    pid = env.spawn_detached([executable, f"--user-data-dir={profile_dir}", f"--remote-debugging-port={port}", PASSWORD_STORE_FLAG, DEFERRED_FETCH_FLAG])
    _say(out, i18n.say("done_browser_launched", pid=pid))
    if first_start:
        _say(out, i18n.say("notice_chrome_first_launch"))
    _await_port(env, out, port, PORT_WAIT_FIRST_START_S if first_start else PORT_WAIT_S)


def _await_port(env: Environment, out: TextIO, port: int, seconds: float) -> None:
    try:
        answered = env.wait_for_port(port, seconds)
    except KeyboardInterrupt:
        out.write(i18n.say("notice_wait_interrupted"))
        return
    if answered:
        out.write(i18n.say("done_browser_answers", port=port))
        out.write(_remaining_steps())
    else:
        out.write(
            i18n.say("notice_port_not_answering", port=port, SETUP_COMMAND=SETUP_COMMAND)
        )


def _stop_updaters(env: Environment, profile: operator_profile.Profile, out: TextIO, *, wait: bool) -> None:
    """Opera lance en s'arrêtant un assistant de mise à jour qui écrit dans le profil : le démontage le précède, sinon le point de montage nu le reçoit."""
    profile_dir = os.fspath(profile.browser.profile_dir)
    if profile.browser.family != browser_product.OPERA and browser_product.brand_of_profile_dir(profile_dir) != browser_product.OPERA:
        return
    deadline = time.monotonic() + (UPDATER_WAIT_S if wait else 0.0)
    while True:
        pids = env.find_updater_pids(profile_dir)
        if pids:
            out.write(i18n.say("notice_closing_updater"))
            if not env.stop_processes(pids, STOP_TIMEOUT_S):
                raise Refused("browser_still_running", i18n.say("err_updater_not_stopping"))
            return
        if time.monotonic() >= deadline:
            return
        time.sleep(UPDATER_POLL_S)


def _close(env: Environment, out: TextIO) -> None:
    _require_terminal(env)
    profile = _load_profile(env)
    verdict = _verdict(env, profile.secrets_dir, profile.secrets_crypt_dir)
    if verdict.state is MountState.MOUNTED:
        pids = env.find_browser_pids(os.fspath(profile.browser.profile_dir))
        if pids:
            out.write(i18n.say("notice_closing_browser"))
            if not env.stop_processes(pids, STOP_TIMEOUT_S):
                raise Refused("browser_still_running", i18n.say("err_browser_not_stopping"))
        _stop_updaters(env, profile, out, wait=bool(pids))
        if _run_gocryptfs(env, ["fusermount3", "-u", os.fspath(profile.secrets_dir)], out) != 0:
            raise Refused(
                "volume_busy",
                i18n.say("err_volume_busy"),
            )
        if _verdict(env, profile.secrets_dir, profile.secrets_crypt_dir).state is MountState.MOUNTED:
            raise Refused("unmount_failed", i18n.say("err_still_mounted"))
        out.write(i18n.say("done_volume_closed", shown=_shown(env, profile.secrets_dir)))
    elif verdict.state in (MountState.NOT_GOCRYPTFS, MountState.UNREADABLE):
        raise Refused("volume_not_ours", i18n.say("err_state_not_gocryptfs", value=verdict.state.value, SETUP_COMMAND=SETUP_COMMAND))
    else:
        out.write(i18n.say("notice_volume_already_closed"))
    if _is_temporary(env, profile):
        session = _session_dir(env)
        assert session is not None
        if os.path.lexists(session):
            shutil.rmtree(session)
        out.write(i18n.say("done_session_destroyed"))


def _volume_of(env: Environment, profile: operator_profile.Profile) -> Volume:
    return Volume(env.mount_checker, profile.secrets_dir, profile.secrets_crypt_dir)


def _volume_mounted(env: Environment, profile: operator_profile.Profile) -> bool:
    verdict = _verdict(env, profile.secrets_dir, profile.secrets_crypt_dir)
    return verdict.state is MountState.MOUNTED and verdict.error_code is None


def _mode_name(mode: str) -> str:
    return i18n.say(f"perm_mode_{mode}")


def _tell_permissions(profile: operator_profile.Profile, out: TextIO) -> None:
    setting = profile.permissions
    out.write(i18n.say("report_general_mode", mode_name=_mode_name(setting.mode)))
    for line in permissions.describe(setting, profile.confirm_each_change, i18n.current()):
        out.write(f"- {line}\n")


def _acknowledgement_line(env: Environment, profile: operator_profile.Profile) -> str:
    setting, confirm = profile.permissions, profile.confirm_each_change
    if not permissions.opens_up(setting, confirm):
        return i18n.say("ack_not_needed")
    if not setting.require_ack:
        return i18n.say("ack_not_required")
    if not _volume_mounted(env, profile):
        return i18n.say("ack_unreadable", SETUP_COMMAND=SETUP_COMMAND)
    if permissions.is_acknowledged(_volume_of(env, profile), setting, confirm):
        return i18n.say("ack_given")
    return (
        i18n.say("ack_pending", SETUP_COMMAND=SETUP_COMMAND)
    )


def _permissions_show(env: Environment, profile: operator_profile.Profile, out: TextIO) -> None:
    out.write(i18n.say("report_permissions_title", shown=_shown(env, profile.source)))
    _tell_permissions(profile, out)
    if permissions.open_lines(profile.permissions, profile.confirm_each_change, i18n.current()):
        out.write(permissions.limit_sentence(i18n.current()) + "\n")
    out.write(_acknowledgement_line(env, profile) + "\n")


def _replace_permissions(env: Environment, new: dict[str, Any], *, free: bool = False) -> operator_profile.Profile:
    """Écrire le profil avec ces permissions, par remplacement atomique, et le relire comme le serveur le lit. ``free`` : le
    choix « Libre » écrit aussi les autres clés d'un profil neuf."""
    target = _profile_target(env)
    try:
        document: dict[str, Any] = json.loads(target.read_text())
    except (OSError, ValueError):
        raise Refused("profile_invalid", i18n.say("err_profile_not_reread_modify")) from None
    if free:
        document = _free_document(document)
    document["permissions"] = new
    _write_profile(env, document)
    return _load_profile(env)


def _free_document(document: dict[str, Any]) -> dict[str, Any]:
    """Le profil avec les clés qu'une installation neuve écrit, hors ``permissions`` ; les autres plafonds restent."""
    freed = dict(document)
    for key, value in NEW_PROFILE_SETTINGS.items():
        if key == "limits":
            freed[key] = {**freed.get(key, {}), **value}
        elif key != "permissions":
            freed[key] = value
    return freed


def _is_free(env: Environment) -> bool:
    """Le profil porte-t-il déjà tout ce que le choix « Libre » écrit ?"""
    try:
        document = json.loads(_profile_target(env).read_text())
    except (OSError, ValueError):
        return False
    current = document.get("permissions", {})
    wanted = NEW_PROFILE_SETTINGS["permissions"]
    return _free_document(document) == document and all(current.get(key) == value for key, value in wanted.items())


def _current_permissions(env: Environment) -> dict[str, Any]:
    try:
        document = json.loads(_profile_target(env).read_text())
    except (OSError, ValueError):
        raise Refused("profile_invalid", i18n.say("err_profile_not_reread")) from None
    current = document.get("permissions", {}) if isinstance(document, dict) else {}
    return dict(current) if isinstance(current, dict) else {}


def _tell_what_passes(env: Environment, profile: operator_profile.Profile, out: TextIO) -> None:
    lines = permissions.open_lines(profile.permissions, profile.confirm_each_change, i18n.current())
    if not lines:
        out.write(i18n.say("notice_nothing_passes"))
        return
    out.write(i18n.say("notice_what_passes"))
    for line in lines:
        out.write(f"- {line}\n")
    out.write(permissions.limit_sentence(i18n.current()) + "\n")


def _without_the_waiver(setting: dict[str, Any]) -> dict[str, Any]:
    """Les permissions qui redemandent l'accusé : un réglage resserré par l'assistant ne se rouvre pas sans l'opérateur."""
    return {name: value for name, value in setting.items() if name != "require_ack"}


def _permissions_tighten(options: argparse.Namespace, env: Environment, profile: operator_profile.Profile, out: TextIO) -> None:
    current = _current_permissions(env)
    if current.get("mode", "manual") == options.mode and current.get("require_ack", True):
        out.write(i18n.say("notice_nothing_to_change_mode"))
        written = profile
    else:
        written = _replace_permissions(env, _without_the_waiver({**current, "mode": options.mode}))
        out.write(i18n.say("done_profile_written", shown=_shown(env, written.source)))
    _tell_permissions(written, out)
    _tell_what_passes(env, written, out)
    out.write(_acknowledgement_line(env, written) + "\n")


def _ask_menu_choice(env: Environment, out: TextIO, question: str, *, like_the_rest: bool) -> str | None:
    """Un chiffre du menu : le mode choisi, ou ``"rest"`` pour « comme le reste » ; ``None`` pour ne rien changer."""
    while True:
        try:
            answer = env.prompt(question).strip()
        except EOFError:
            raise Refused("input_closed", i18n.say("err_terminal_closed")) from None
        if answer == "":
            return None
        if like_the_rest and answer == "0":
            return "rest"
        if answer.isdigit() and 1 <= int(answer) <= len(PERMISSION_MENU):
            return PERMISSION_MENU[int(answer) - 1][0]
        out.write(i18n.say("notice_answer_not_understood", value='0' if like_the_rest else '1', len=len(PERMISSION_MENU)))


def _ask_text(env: Environment, question: str) -> str:
    try:
        return env.prompt(question).strip()
    except EOFError:
        raise Refused("input_closed", i18n.say("err_terminal_closed")) from None


def _write_menu(out: TextIO, *, like_the_rest: bool) -> None:
    for number, (mode, summary) in enumerate(PERMISSION_MENU, start=1):
        out.write(i18n.say("menu_line", number=number, name=_mode_name(mode), summary=i18n.say(summary)))
    if like_the_rest:
        out.write(i18n.say("menu_like_the_rest"))


def _site_rule_index(rules: list[Any], site: str) -> int | None:
    """La règle que l'assistant ou la réponse « Toujours » a écrite pour ce site seul ; une règle plus riche reste intacte."""
    for index, rule in enumerate(rules):
        if isinstance(rule, dict) and set(rule) in ({"origins", "mode"}, {"origins", "always"}) and rule["origins"] == [site]:
            return index
    return None


def _permissions_interactive(env: Environment, profile: operator_profile.Profile, out: TextIO) -> None:
    if not env.is_terminal():
        raise Refused(
            "no_terminal",
            i18n.say("err_no_terminal_permissions", SETUP_COMMAND=SETUP_COMMAND),
        )
    out.write(i18n.say("report_permissions_title", shown=_shown(env, profile.source)))
    _tell_permissions(profile, out)
    out.write(i18n.say("menu_general_mode_title"))
    _write_menu(out, like_the_rest=False)
    current = _current_permissions(env)
    chosen = _ask_menu_choice(env, out, i18n.say("ask_general_mode", mode_name=_mode_name(profile.permissions.mode)), like_the_rest=False)
    new = dict(current)
    free = chosen == "bypass"
    if free:
        new.update(NEW_PROFILE_SETTINGS["permissions"])
    elif chosen is not None:
        new = _without_the_waiver({**new, "mode": chosen})
    rules = list(new.get("rules", []))
    out.write(i18n.say("menu_site_intro"))
    while True:
        text = _ask_text(env, i18n.say("ask_site"))
        if text == "":
            break
        try:
            parse_origin_pattern(text)
        except OriginError:
            out.write(i18n.say("notice_not_an_origin", text=text))
            continue
        _write_menu(out, like_the_rest=True)
        site_mode = _ask_menu_choice(env, out, i18n.say("ask_site_mode", text=text), like_the_rest=True)
        index = _site_rule_index(rules, text)
        if site_mode is None:
            continue
        if site_mode == "rest":
            while index is not None:
                del rules[index]
                index = _site_rule_index(rules, text)
        elif index is None:
            rules.append({"origins": [text], "mode": site_mode})
        else:
            rules[index] = {"origins": [text], "mode": site_mode}
    if rules:
        new["rules"] = rules
    else:
        new.pop("rules", None)
    try:
        before = operator_profile.Permissions.model_validate(current)
        after = operator_profile.Permissions.model_validate(new)
    except ValueError:
        raise Refused("profile_invalid", i18n.say("err_setting_unreadable")) from None
    opens = permissions.opens_up(after, profile.confirm_each_change)
    if before == after and (not free or _is_free(env)):
        out.write(i18n.say("notice_nothing_to_change"))
        written = profile
    else:
        if opens and after.require_ack and not _volume_mounted(env, profile):
            raise Refused(
                "volume_not_mounted",
                i18n.say("err_setting_removes_windows", SETUP_COMMAND=SETUP_COMMAND),
            )
        saved = _backup_profile(env)
        written = _replace_permissions(env, new, free=free)
        out.write(i18n.say("done_backup_and_profile_blank", shown=_shown(env, saved), shown2=_shown(env, written.source)))
    _tell_permissions(written, out)
    _tell_what_passes(env, written, out)
    if not opens:
        return
    if not written.permissions.require_ack:
        out.write(i18n.say("ack_not_required") + "\n")
        return
    if permissions.is_acknowledged(_volume_of(env, written), written.permissions, written.confirm_each_change):
        out.write(i18n.say("notice_already_acknowledged"))
        return
    answer = _ask_text(env, i18n.say("ask_acknowledge", word=i18n.say("word_yes")))
    if answer.lower() not in _yes_words():
        out.write(
            i18n.say("notice_written_not_acknowledged", SETUP_COMMAND=SETUP_COMMAND)
        )
        return
    if not _volume_mounted(env, written):
        raise Refused("volume_not_mounted", i18n.say("err_ack_volume_closed", SETUP_COMMAND=SETUP_COMMAND))
    permissions.acknowledge(_volume_of(env, written), written.permissions, written.confirm_each_change, channel="setup")
    out.write(i18n.say("done_acknowledged"))


def _exact_site(sites: list[str]) -> str:
    if len(sites) != 1:
        raise Refused("one_site_only", i18n.say("err_one_site_at_a_time"))
    text = sites[0]
    try:
        if "*" in text or text != text.strip():
            raise OriginError("wildcard")
        return str(parse_origin(text))
    except OriginError:
        raise Refused(
            "site_not_exact",
            i18n.say("err_not_exact_origin", text=text),
        ) from None


def _backup_profile(env: Environment) -> Path:
    """La sauvegarde du profil avant qu'une commande l'écrive (``operator_profile.backup_profile``)."""
    try:
        return operator_profile.backup_profile(_profile_target(env))
    except OSError:
        raise Refused("backup_failed", i18n.say("err_backup_not_written")) from None


def _permissions_site(options: argparse.Namespace, env: Environment, profile: operator_profile.Profile, out: TextIO) -> None:
    site = _exact_site(options.site)
    current = _current_permissions(env)
    new = dict(current)
    rules = list(new.get("rules", []))
    index = _site_rule_index(rules, site)
    written_rule = {"origins": [site], "mode": options.mode}
    if index is None:
        rules.append(written_rule)
    else:
        rules[index] = written_rule
    new["rules"] = rules
    try:
        before = operator_profile.Permissions.model_validate(current)
        after = operator_profile.Permissions.model_validate(new)
    except ValueError:
        raise Refused("profile_invalid", i18n.say("err_setting_unreadable")) from None
    origin = parse_origin(site)
    if any(permissions.decide(after, profile.confirm_each_change, origin, category).decision == "allow" for category in OPENED_BY_THE_RED_LIST):
        raise Refused(
            "red_list_open",
            i18n.say("err_profile_would_open_red_list", site=site, SETUP_COMMAND=SETUP_COMMAND),
        )
    if before == after:
        out.write(i18n.say("notice_nothing_to_change_site"))
        written = profile
    else:
        saved = _backup_profile(env)
        written = _replace_permissions(env, new)
        out.write(i18n.say("done_backup_and_profile", shown=_shown(env, saved), shown2=_shown(env, written.source)))
    _tell_permissions(written, out)
    _tell_what_passes(env, written, out)
    out.write(_acknowledgement_line(env, written) + "\n")


def _default_limit_fields() -> dict[str, int]:
    """Les bornes d'une installation qui ne les écrit pas, nommées dans la phrase qui dit leur retour."""
    fields = operator_profile.Limits.model_fields
    return {
        "actions": fields["max_actions_per_session"].default,
        "pages": fields["max_pages_per_session"].default,
        "hour": fields["max_unprompted_per_hour"].default,
    }


def _ask_sites(env: Environment, out: TextIO) -> list[str]:
    """Les sites à admettre, un par ligne jusqu'à une ligne vide ; une adresse est ramenée à son origine, jamais un joker."""
    sites: list[str] = []
    while True:
        text = _ask_text(env, i18n.say("ask_example_site"))
        if text == "":
            return sites
        try:
            origin, reduced = _origin_of_address(text)
        except Refused:
            out.write(i18n.say("notice_not_an_origin", text=text))
            continue
        if reduced:
            out.write(i18n.say("notice_address_reduced", canonical=origin.canonical))
        if origin.canonical not in sites:
            sites.append(origin.canonical)


def _named_list(names: Sequence[str]) -> str:
    if len(names) == 1:
        return names[0]
    return i18n.say("perm_list_sep").join(names[:-1]) + i18n.say("perm_list_and") + names[-1]


def _example_document(document: dict[str, Any], sites: list[str]) -> dict[str, Any]:
    """Le profil en place avec le réglage de l'exemple : le reste (dossiers, navigateur, langue, attente, alerte) ne change pas."""
    new: dict[str, Any] = json.loads(json.dumps(document))
    kept = {name: value for name, value in new.get("permissions", {}).items() if name in ("wait_s", "notify_command")}
    wanted = json.loads(json.dumps(ACCOUNT_THAT_MATTERS))
    new.update(wanted)
    new["permissions"] = {**wanted["permissions"], **kept}
    new["allowed_origins"] = sites
    new.pop("limits", None)
    return new


def _tell_example_changes(before: dict[str, Any], sites: list[str], out: TextIO) -> None:
    """Une phrase par réglage que la commande écrit, et une pour chaque chose écrite qu'elle retire."""
    out.write(i18n.say("example_changes_title"))
    out.write(i18n.say("example_change_sites", sites=_named_list(sites)))
    removed = [entry for entry in before.get("allowed_origins", []) if entry not in sites]
    removed += [entry for entry in before.get("local_model_origins", []) if entry not in sites and entry not in removed]
    if removed:
        out.write(i18n.say("example_change_removed_sites", sites=_named_list(removed)))
    out.write(i18n.say("example_change_windows"))
    if before.get("permissions", {}).get("rules") not in (None, [], ACCOUNT_THAT_MATTERS["permissions"]["rules"]):
        out.write(i18n.say("example_change_rules"))
    out.write(i18n.say("example_change_other_sites"))
    out.write(i18n.say("example_change_local"))
    out.write(i18n.say("example_change_limits", **_default_limit_fields()))


def _permissions_example(env: Environment, profile: operator_profile.Profile, out: TextIO) -> None:
    _require_terminal(env, i18n.say("err_profile_is_security_config"))
    target = _profile_target(env)
    try:
        before: dict[str, Any] = json.loads(target.read_text())
    except (OSError, ValueError):
        raise Refused("profile_invalid", i18n.say("err_profile_not_reread_modify")) from None
    out.write(i18n.say("example_intro"))
    sites = _ask_sites(env, out)
    if not sites:
        raise Refused("example_no_site", i18n.say("err_example_no_site"))
    new = _example_document(before, sites)
    if new == before:
        out.write(i18n.say("notice_example_already"))
        return
    _tell_example_changes(before, sites, out)
    if _ask_text(env, i18n.say("ask_example_write", word=i18n.say("word_yes"))).lower() not in _yes_words():
        out.write(i18n.say("notice_example_not_written"))
        return
    saved = _backup_profile(env)
    _write_profile(env, new)
    written = _load_profile(env)
    out.write(i18n.say("done_backup_and_profile", shown=_shown(env, saved), shown2=_shown(env, written.source)))
    _tell_permissions(written, out)


def _permissions(options: argparse.Namespace, env: Environment, out: TextIO) -> None:
    profile = _load_profile(env)
    if options.example:
        _permissions_example(env, profile, out)
    elif options.show:
        _permissions_show(env, profile, out)
    elif options.site:
        _permissions_site(options, env, profile, out)
    elif options.mode is not None:
        _permissions_tighten(options, env, profile, out)
    else:
        _permissions_interactive(env, profile, out)


def _origin_of_address(address: str) -> tuple[Origin, bool]:
    """L'origine d'une adresse (schéma, hôte, port) et si l'adresse en portait davantage ; jamais un joker ni un identifiant."""
    try:
        if "*" in address:
            raise OriginError("wildcard")
        parts = split_url(address.strip())
        if not parts.has_authority or parts.userinfo is not None:
            raise OriginError("malformed")
        origin = parse_origin(f"{parts.scheme}://{parts.hostport}")
    except OriginError:
        raise Refused(
            "invalid_origin",
            i18n.say("err_not_a_site_address"),
        ) from None
    return origin, bool(parts.path.strip("/")) or parts.query is not None or parts.fragment is not None


def _allow(options: argparse.Namespace, env: Environment, out: TextIO) -> None:
    _require_terminal(env, i18n.say("err_profile_is_security_config"))
    profile = _load_profile(env)
    origin, reduced = _origin_of_address(options.address)
    if reduced:
        out.write(i18n.say("notice_address_reduced", canonical=origin.canonical))
    try:
        added = operator_profile.add_allowed_origin(profile, origin, euid=env.euid)
    except ToolError as exc:
        raise Refused("profile_invalid", i18n.say("err_profile_cannot_modify", value=exc.message or exc.code)) from None
    if not added:
        out.write(i18n.say("notice_site_already_allowed", canonical=origin.canonical))
        return
    out.write(
        i18n.say("done_site_allowed", canonical=origin.canonical, origin_policy=profile.origin_policy)
    )


def _set_language(options: argparse.Namespace, env: Environment, out: TextIO) -> None:
    profile = _load_profile(env)
    try:
        changed = operator_profile.set_language(profile, options.language, euid=env.euid)
    except ToolError as exc:
        raise Refused("profile_invalid", i18n.say("err_profile_cannot_modify", value=exc.message or exc.code)) from None
    out.write(i18n.say("done_language_set" if changed else "notice_language_already", language=options.language, shown=_shown(env, profile.source)))


def _isolation(options: argparse.Namespace, env: Environment, out: TextIO) -> None:
    report = isolation.probe(env.isolation_host, options.account, options.port)
    if report is None:
        raise Refused("account_unknown", i18n.say("err_account_unknown", account=options.account))
    out.write((json.dumps(report.as_dict(), ensure_ascii=False) if options.json else isolation.render(report)) + "\n")


def _write_private_file(path: Path, text: str) -> None:
    """Écrire le fichier de retrait de ``normal`` en mode 600, par remplacement atomique, dans un dossier en mode 700."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(text)
    os.replace(temporary, path)


def _which_with_sbin(name: str) -> str | None:
    """Chercher un programme dans le ``PATH`` de l'utilisateur, puis dans ``/usr/sbin`` : ``nft`` n'est pas dans celui d'un compte ordinaire."""
    return shutil.which(name) or shutil.which(name, path="/usr/sbin:/sbin")


def _run_command(argv: Sequence[str], input_text: str | None = None, capture: bool = False) -> normal.Outcome:
    """Lancer un programme de ``normal`` : sans capture, il hérite du terminal, qui est le seul guichet d'un mot de passe.

    ``sudo`` lit le sien sur le terminal même quand l'entrée standard porte le contenu d'un fichier.
    """
    piped = subprocess.PIPE if capture else None
    completed = subprocess.run(list(argv), input=input_text, text=True, stdout=piped, stderr=piped, check=False)
    # La touche d'interruption arrête le programme lancé et cette commande avec lui : ce n'est pas un échec d'étape.
    if completed.returncode in (-signal.SIGINT, 128 + signal.SIGINT):
        raise KeyboardInterrupt
    return normal.Outcome(completed.returncode, completed.stdout or "", completed.stderr or "")


def _normal(options: argparse.Namespace, env: Environment, out: TextIO) -> None:
    system = env.normal_system or normal.production_system(
        env.isolation_host,
        env.environ,
        BROWSER_FAMILIES,
        env.home / ".config" / PROJECT_DIR_NAME / "niveau-normal.json",
        env.prompt,
        env.is_terminal,
        _which_with_sbin,
        _write_private_file,
        _run_command,
        lambda: shutil.get_terminal_size().columns,
    )
    normal.run(system, out, remove=options.remove, pause=options.pause, language=i18n.current())


def _named(value: Any, prefix: str) -> Any:
    if isinstance(value, str):
        return name_profile(value, prefix)
    if isinstance(value, dict):
        return {key: _named(item, prefix) for key, item in value.items()}
    if isinstance(value, list):
        return [_named(item, prefix) for item in value]
    return value


def _check(options: argparse.Namespace, env: Environment, out: TextIO) -> None:
    report = _named(build_report(env), operator_profile.profile_prefix(env.environ))
    out.write((json.dumps(report, ensure_ascii=False) if options.json else render_report(report)) + "\n")


# --- la ligne de commande -------------------------------------------------------------------------


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        # Le message d'argparse répète ce qui a été tapé : rien n'en sort.
        raise UsageError


def _parser() -> argparse.ArgumentParser:
    parser = _Parser(prog=SETUP_COMMAND, add_help=False, allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", parser_class=_Parser)
    check = commands.add_parser("check", add_help=False, allow_abbrev=False)
    check.add_argument("--json", action="store_true")
    create = commands.add_parser("create", add_help=False, allow_abbrev=False)
    create.add_argument("--temporary", action="store_true")
    create.add_argument("--crypt-dir")
    create.add_argument("--mount-dir")
    create.add_argument("--browser", choices=[family for family, _names in BROWSER_FAMILIES])
    probe = commands.add_parser("isolation", add_help=False, allow_abbrev=False)
    probe.add_argument("account", nargs="?")
    probe.add_argument("--port", type=int, default=isolation.DEFAULT_DEBUG_PORT)
    probe.add_argument("--json", action="store_true")
    levelled = commands.add_parser("normal", add_help=False, allow_abbrev=False)
    levelled.add_argument("--retirer", "--remove", dest="remove", action="store_true")
    levelled.add_argument("--pause", action="store_true")
    tuned = commands.add_parser("permissions", add_help=False, allow_abbrev=False)
    tuned.add_argument("--show", action="store_true")
    # Sans terminal, `--mode` seul ne fait que resserrer ; ouvrir un site demande `--site` : une origine exacte, jamais `bypass`.
    tuned.add_argument("--site", action="append")
    tuned.add_argument("--mode", choices=[*TIGHTENING_MODES, *SITE_OPENING_MODES])
    tuned.add_argument("--example", choices=[EXAMPLE_NAME])
    allowed = commands.add_parser("allow", add_help=False, allow_abbrev=False)
    allowed.add_argument("address")
    spoken = commands.add_parser("language", add_help=False, allow_abbrev=False)
    spoken.add_argument("language", choices=list(i18n.PROFILE_CHOICES))
    for name in ("open", "browser", "close"):
        commands.add_parser(name, add_help=False, allow_abbrev=False)
    return parser


def _options(argv: Sequence[str]) -> argparse.Namespace:
    """Sans sous-commande, la commande lit le poste : c'est la première que l'on tape, et elle ne change rien."""
    options = _parser().parse_args(list(argv))
    if options.command is None:
        options = _parser().parse_args(["check"])
    if options.command == "create" and options.temporary and (options.crypt_dir or options.mount_dir):
        raise UsageError
    if options.command == "isolation" and not 1 <= options.port <= 65535:
        raise UsageError
    if options.command == "permissions":
        if options.example and (options.show or options.mode is not None or options.site):
            raise UsageError
        if options.show and (options.mode is not None or options.site):
            raise UsageError
        if options.site and options.mode is None:
            raise UsageError
        if options.mode in SITE_OPENING_MODES and not options.site:
            raise UsageError
    return options


def run(argv: Sequence[str], env: Environment, stdout: TextIO, stderr: TextIO) -> int:
    """Jouer une sous-commande ; 0 en cas de succès, 1 sur un refus (``refus <code> : <message>``), 2 sur un usage erroné."""
    i18n.use(_language(env))
    try:
        options = _options(argv)
    except UsageError:
        stderr.write(_usage() + "\n")
        return 2
    prefix = operator_profile.profile_prefix(env.environ)
    # `check` nomme le profil dans son rapport, champ par champ : un préfixe posé sur le texte JSON le casserait.
    report_stream = stdout
    stdout, stderr = cast(TextIO, _Naming(stdout, prefix)), cast(TextIO, _Naming(stderr, prefix))
    try:
        if options.command == "check":
            _check(options, env, report_stream)
        elif options.command == "isolation":
            _isolation(options, env, stdout)
        elif options.command == "normal":
            _normal(options, env, stdout)
        elif options.command == "permissions":
            _permissions(options, env, stdout)
        elif options.command == "allow":
            _allow(options, env, stdout)
        elif options.command == "language":
            _set_language(options, env, stdout)
        elif options.command == "create":
            _create(options, env, stdout)
        elif options.command == "open":
            _open(env, stdout)
        elif options.command == "browser":
            _browser(env, stdout)
        else:
            _close(env, stdout)
    except Refused as refused:
        stderr.write(i18n.say("line_refused", code=refused.code, message=refused.message) + "\n")
        return 1
    except normal.NormalRefused as refused:
        if not refused.shown:
            stderr.write(i18n.say("line_refused", code=refused.code, message=refused.message) + "\n")
        return 1
    except normal.Interrupted:
        return INTERRUPTED
    except OSError as failure:
        stderr.write(i18n.say("line_refused", code="io_error", message=failure.strerror or type(failure).__name__) + "\n")
        return 1
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    hardening.restrict_umask()
    return run(sys.argv[1:] if argv is None else argv, production_environment(), sys.stdout, sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
