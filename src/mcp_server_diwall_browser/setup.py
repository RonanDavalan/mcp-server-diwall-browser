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
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NoReturn, TextIO

from . import browser_product, hardening, isolation, normal, operator_profile, permissions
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
from .output import ToolError

SESSION_DIR_NAME = "mcp-server-diwall-browser-session"
DEFAULT_CRYPT = ("Vaults", "Main.enc")
DEFAULT_MOUNT = ("Vaults", "Main")
CRYPT_SUFFIX = ".enc"
STOP_TIMEOUT_S = 30.0
# Le navigateur de premier lancement attend l'opérateur (une fenêtre à accepter) : le délai est celui d'une personne qui lit et clique.
PORT_WAIT_S = 10.0
PORT_WAIT_FIRST_START_S = 40.0
PORT_POLL_S = 0.25
# Les lignes de /proc/cpuinfo qui listent les instructions du processeur (x86 : flags ; ARM : Features).
CPU_FLAG_LINES = frozenset({"flags", "features"})
# Sans service de secrets qui réponde, le navigateur attend le bus 25 s avant sa première page ; son profil est dans le volume chiffré, qui garde les clés au repos.
PASSWORD_STORE_FLAG = "--password-store=basic"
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
# Les modes que l'assistant propose, dans l'ordre du menu, avec le nom que l'opérateur lit et ce que chacun fait.
PERMISSION_MENU = (
    ("read_only", "Lecture seule", "aucun geste qui modifie ou envoie n'est permis"),
    ("manual", "Chaque geste", "une fenêtre pour chaque envoi déclaré, fichier, paiement, suppression et changement de secret (le défaut)"),
    ("accept_submits", "Envois acceptés", "les envois déclarés et les questions de la page partent sans fenêtre ; fichiers, paiements, suppressions et changements de secret en demandent encore une"),
    ("session", "Une fois par séance", "une fenêtre la première fois par site et par catégorie, puis plus rien jusqu'à l'arrêt du serveur ; un fichier demande toujours une fenêtre"),
    ("dont_ask", "Sans demander", "les modifications passent, tout le reste est refusé sans fenêtre"),
    ("bypass", "Sans verrou", "plus aucune fenêtre : pour un conteneur, une machine virtuelle, un banc d'essai, ou un site que vous avez pesé"),
)
TIGHTENING_MODES = ("manual", "read_only", "dont_ask")
# Les deux modes qu'une commande sans terminal peut poser, pour un seul site : l'accusé reste à l'opérateur.
SITE_OPENING_MODES = ("accept_submits", "session")
OPENED_BY_THE_RED_LIST = ("payment", "deletion", "secret_change")
YES = "oui"
INTERRUPTED = 130
# Le nom, en français, de l'entrée du menu des applications que livre le paquet (``data/*.desktop``, clé ``Name[fr]``).
LEVEL_MENU_ENTRY = "Diwall MCP : sécuriser mon poste"

USAGE = (
    f"usage : {SETUP_COMMAND} {{check,isolation,normal,create,open,browser,close,permissions,allow}}\n"
    "  check [--json]\n"
    "  isolation [COMPTE_DU_SERVEUR] [--port PORT] [--json]\n"
    "  normal [--retirer] [--pause]\n"
    "  create [--temporary | --crypt-dir CHEMIN --mount-dir CHEMIN] [--browser chrome|chromium|brave|opera]\n"
    "  permissions [--show | --mode manual|read_only|dont_ask | --site ORIGINE --mode accept_submits|session]\n"
    "  allow ADRESSE\n"
    "  open | browser | close\n"
    "Les messages sont en français quelle que soit la langue du poste ; les codes de refus et les clés de --json sont en anglais."
)


class Refused(Exception):
    """Un refus prévu ; ``code`` est le mot stable imprimé après ``refus``."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(code)
        self.code = code
        self.message = message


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
    """Demander l'arrêt par SIGTERM et attendre que chaque processus ait disparu ; faux si le délai passe."""
    for pid in pids:
        with contextlib.suppress(ProcessLookupError):
            os.kill(pid, signal.SIGTERM)
    deadline = time.monotonic() + timeout_s
    remaining = list(pids)
    while remaining and time.monotonic() < deadline:
        remaining = [pid for pid in remaining if _alive(pid)]
        if remaining:
            time.sleep(0.2)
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
        raise Refused("mount_unreadable", "la table des montages ne peut pas être lue : rien n'est créé par précaution") from None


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
        how = f"installez-les : {command}" if command else f"installez les paquets {MECHANISM_PACKAGES} avec le gestionnaire de paquets du poste (guide de l'opérateur, section 1)"
        return f"{' et '.join(missing)} {'est absent' if len(missing) == 1 else 'sont absents'} : {how}"
    if not os.path.exists(env.fuse_path):
        return (
            f"{env.fuse_path} est absent : le noyau ou le conteneur n'offre pas FUSE ; sur un poste ordinaire "
            f"`{_modprobe_command(env)}` le charge, dans un conteneur il faut le lancer avec `--device /dev/fuse` et, pour un compte ordinaire, `--cap-add SYS_ADMIN`"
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
            how = command or f"installer les paquets {MECHANISM_PACKAGES} avec le gestionnaire de paquets du poste (guide de l'opérateur, section 1)"
        else:
            how = _modprobe_command(env)
    rows.append(
        {"mechanism": "gocryptfs", "platform": "linux", "supported_by_server": True, "available_here": missing is None, "how_to_obtain": how}
    )
    beside = (
        f"non pris en charge : le serveur exige un montage gocryptfs ; la voie est un volume gocryptfs à côté "
        f"(`{SETUP_COMMAND} create`)"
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
            "note": "l'espace d'échange peut recevoir le contenu de la mémoire vive ; son chiffrement est non déterminé (non confirmé dans la documentation)",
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
    return {"reserved_account": reserved, "account": account, "command": command, "menu_entry": LEVEL_MENU_ENTRY}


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
        return {"command": row["how_to_obtain"], "why": f"le chiffrement ne se saute pas, il se rend possible : {missing}"}
    state = report["profile"]["state"]
    if state == "invalid":
        return {"command": None, "why": f"le profil ne se lit pas ({report['profile']['reason']}) : le corriger, ou le supprimer puis relancer `{SETUP_COMMAND} check`"}
    if profile is None:
        if closed:
            crypt = closed[0]
            mount = env.home / "Vaults" / (crypt.name[: -len(CRYPT_SUFFIX)] if crypt.name.endswith(CRYPT_SUFFIX) else crypt.name)
            command = f"{SETUP_COMMAND} create --crypt-dir {_shown(env, crypt)} --mount-dir {_shown(env, mount)}"
            return {"command": command, "why": "un volume gocryptfs fermé existe : cette commande le prend, l'ouvre (son mot de passe est le vôtre) et écrit le profil"}
        return {
            "command": f"{SETUP_COMMAND} create --temporary",
            "why": (
                "aucun profil ni volume : un essai immédiat se fait sur un volume temporaire en mémoire vive, détruit à sa fermeture ; "
                f"`{SETUP_COMMAND} create` fait un volume durable (~/Vaults/Main.enc, ouvert sur ~/Vaults/Main)"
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
                "why": f"le port {report['browser']['port']} est tenu par un autre compte ({_holders_text(holders)}), pas par le vôtre : le serveur ne s'y attache pas ; arrêtez ce processus, puis `{SETUP_COMMAND} browser`",
            }
        if report["browser"]["listening"]:
            return {"command": None, "why": "tout est en place : le volume est ouvert et le navigateur répond ; redémarrez le client MCP si le serveur vient d'y être ajouté"}
        return {"command": f"{SETUP_COMMAND} browser", "why": "le volume est ouvert : cette commande lance le navigateur sur son profil ; vous y ouvrez vous-même vos sessions"}
    if mount_state == MountState.MOUNTED.value:
        root = f"{volume['mount_point']}/{PROJECT_DIR_NAME}"
        return {
            "command": f'mkdir -m 700 "{root}" "{root}/credentials"',
            "why": "le volume est ouvert mais le dossier du serveur n'y est pas : cette commande le crée",
        }
    if mount_state == MountState.CLOSED.value:
        return {"command": f"{SETUP_COMMAND} open", "why": "le volume est fermé : l'ouvrir demande votre mot de passe, que vous tapez vous-même"}
    if mount_state == MountState.NEVER_INITIALIZED.value:
        return {
            "command": f"{SETUP_COMMAND} create",
            "why": "le profil désigne un volume qui n'existe plus (une séance temporaire terminée, par exemple) : create en fait un durable, et garde vos sites autorisés",
        }
    if mount_state == MountState.NOT_GOCRYPTFS.value:
        return {
            "command": f"{SETUP_COMMAND} create",
            "why": "le répertoire du profil est monté par un autre mécanisme (LUKS, fscrypt, un autre FUSE) que le serveur ne prend pas en charge : la voie est un volume gocryptfs à côté, que create fait et que le profil désigne ensuite",
        }
    if mount_state == MountState.CLOSED_OR_ABSENT.value:
        return {
            "command": None,
            "why": "le profil ne dit pas où est le volume chiffré sur le disque : ajoutez-le au profil (guide, section 5), ou ouvrez votre volume avec votre outil habituel",
        }
    return {"command": None, "why": "la table des montages ne se lit pas : rien n'est tenté par précaution"}


def _holders_text(holders: list[dict[str, Any]]) -> str:
    return ", ".join(f"« {holder['name']} », uid {holder['uid']}" for holder in holders)


def _schema_lines(schema: dict[str, Any] | None) -> list[str]:
    """Le schéma du profil que cette version lit, ligne par ligne, pour l'opérateur dont une clé est refusée."""
    if not schema:
        return []
    lines = ["- schéma du profil lu par cette version du serveur :"]
    for name in ("profile", "declarations", "browser", "limits", "permissions", "permissions.rules[]"):
        lines.append(f"  - {'premier niveau' if name == 'profile' else name} : {', '.join(schema[name])}")
    lines.append("  - origines :")
    lines.extend(f"    - {name} : {form}" for name, form in schema["origins"].items())
    return lines


def render_report(report: dict[str, Any]) -> str:
    lines = ["Premier lancement : état du poste", ""]
    for row in report["mechanisms"]:
        state = "disponible" if row["available_here"] else "manquant"
        kind = "pris en charge" if row["supported_by_server"] else "non pris en charge"
        line = f"- mécanisme {row['mechanism']} ({row['platform']}) : {kind}, {state}"
        lines.append(line + (f" ; {row['how_to_obtain']}" if row["how_to_obtain"] else ""))
    lines.append(f"- /dev/fuse : {'présent' if report['fuse']['device_present'] else 'absent'}")
    manager = report["package_manager"]["name"]
    lines.append(f"- gestionnaire de paquets : {manager or 'non reconnu'}")
    volumes = report["volumes"]
    lines.append(f"- volumes gocryptfs fermés trouvés : {', '.join(volumes['closed']) or 'aucun'}")
    for item in volumes["unsupported"]:
        lines.append(f"- volume {item['type']} monté sur {item['mount_point']} : non pris en charge par le serveur")
    profile = report["profile"]
    lines.append(f"- profil du serveur : {profile['state']} ({profile['path']})" + (f" — {profile['reason']}" if profile["reason"] else ""))
    lines.extend(_schema_lines(profile.get("schema")))
    if report["volume"] is not None:
        lines.append(f"- répertoire chiffré du profil : {report['volume']['state']}")
    browser = report["browser"]
    port_state = "répond" if browser["listening"] else "ne répond pas"
    if browser["held_by_other_account"]:
        port_state += f", tenu par un autre compte ({_holders_text(browser['held_by_other_account'])})"
    if browser["declared_family"] is not None:
        marks = [f"famille déclarée : {browser['declared_family']}"]
        if browser["profile_dir_brand"]:
            marks.append(f"le dossier de profil porte la marque de {browser_product.display_name(browser['profile_dir_brand'])}")
        if browser["product_brand"]:
            marks.append(f"produit rattaché : {browser_product.display_name(browser['product_brand'])}")
        lines.append("- navigateur du profil : " + " ; ".join(marks))
        if browser["notice"]:
            lines.append(f"  notice : {browser['notice']}")
    command = browser["install_command"]
    # Sous Ubuntu le paquet `chromium` n'est qu'un lanceur Snap : le guide donne la voie de Google Chrome.
    ubuntu = " ; sous Ubuntu, le guide donne la voie de Google Chrome" if command and "apt" in command else ""
    absent = "aucun de la famille Chromium trouvé" + (f" : installez-en un avec `{command}`{ubuntu}" if command else "") + " (guide, section 1)"
    lines.append(f"- navigateurs : {', '.join(browser['installed']) or absent} ; port {browser['port']} {port_state}")
    swap = report["swap"]
    lines.append(f"- espace d'échange : présent ; {swap['note']}" if swap["present"] else "- espace d'échange : absent")
    lines.append(f"- terminal interactif : {'oui' if report['terminal']['interactive'] else 'non (create, open, close et allow le demandent)'}")
    lines.append(f"- écran : {'oui' if report['display']['available'] else 'non (le navigateur en demande un)'}")
    lines.append(f"- fenêtre de confirmation : {report['confirmation_window']['tool'] or 'aucune (kdialog ou zenity à installer)'}")
    level = report["level"]
    if level["reserved_account"]:
        lines.append(f"- niveau du poste : un compte réservé « {level['account']} » existe ; `{level['command']}` dit le niveau atteint")
    else:
        lines.append(
            f"- niveau du poste : le niveau normal n'est pas en place (aucun compte réservé « {level['account']} ») ; pour y passer : "
            f"`{level['command']}` ou l'entrée « {level['menu_entry']} » du menu des applications"
        )
    step = report["next_step"]
    lines += ["", "Prochaine étape : " + (f"`{step['command']}`" if step["command"] else "aucune commande"), f"  {step['why']}"]
    return "\n".join(lines)


# --- les commandes qui agissent --------------------------------------------------------------------


def _require_terminal(env: Environment, why: str = "le mot de passe n'a pas de guichet") -> None:
    if not env.is_terminal():
        raise Refused(
            "no_terminal",
            f"aucun terminal interactif : {why} ; lancez cette commande vous-même dans un terminal "
            f"(`{SETUP_COMMAND} check` se lit sans terminal)",
        )


def _absolute(text: str) -> Path:
    if not os.path.isabs(text):
        raise Refused("path_not_absolute", f"le chemin « {text} » doit être absolu (écrivez ~/… ou /…)")
    return Path(os.path.normpath(text))


def _load_profile(env: Environment) -> operator_profile.Profile:
    try:
        return operator_profile.load_profile(env.environ, euid=env.euid)
    except ToolError as exc:
        if exc.extra_server.get("missing") == "profile":
            raise Refused("profile_absent", f"aucun profil : `{SETUP_COMMAND} create` en écrit un avec le volume, `{SETUP_COMMAND} check` dit par où commencer") from None
        raise Refused("profile_invalid", f"le profil ne se lit pas : {exc.message or exc.code}") from None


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
            "Ce processeur n'a pas d'instructions AES : le volume est créé avec `-xchacha` (chiffrement XChaCha20-Poly1305), plus rapide "
            "sans elles (environ deux fois sur un Raspberry Pi 4) ; un volume ainsi créé ne s'ouvre qu'avec gocryptfs 2.x.\n"
        )


def _prepare_directory(path: Path) -> None:
    path.mkdir(mode=0o700, parents=False, exist_ok=True)
    if path.is_symlink() or not path.is_dir():
        raise Refused("path_invalid", f"« {path} » n'est pas un répertoire ordinaire")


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
            raise Refused("profile_invalid", f"le profil écrit ne passe pas la lecture du serveur : {exc.message or exc.code}") from None
        os.replace(hidden, target)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(hidden)
    return target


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
        "origin_policy": "strict",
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
            f"un profil existe déjà et son volume est utilisable ou à confirmer (état {state.value}) : il n'est pas remplacé ; "
            f"`{SETUP_COMMAND} check` dit quoi faire",
        )
    document: dict[str, Any] = json.loads(target.read_text())
    return document


def _announce_durable(out: TextIO, env: Environment, crypt: Path, mount: Path, new_volume: bool) -> None:
    out.write(f"Volume chiffré gocryptfs{'' if new_volume else ' existant'} : {_shown(env, crypt)}, ouvert sur {_shown(env, mount)}.\n")
    if new_volume:
        _announce_cipher(out, env)
    out.write(
        "gocryptfs va vous demander le mot de passe : tapez-le vous-même, l'assistant ne le lit, ne le garde ni ne le transmet"
        + (" (deux fois à la création, pour le confirmer, puis une fois à l'ouverture)" if new_volume else "")
        + ".\n"
    )
    if new_volume:
        out.write(
            "Il affichera ensuite une clé maître : notez-la sur papier ou dans un gestionnaire de mots de passe, jamais dans un fichier "
            "de ce disque ; c'est le seul recours si vous perdez le mot de passe.\n"
        )


def _announce_temporary(out: TextIO, env: Environment, session: Path) -> None:
    out.write(
        f"Séance temporaire : le volume vit dans la mémoire vive ({_shown(env, session)}), rien n'est écrit sur le disque.\n"
        "Elle est détruite à `close`, à l'arrêt de la machine ou à la fin de votre session ; sont alors perdus : les sessions des sites "
        "ouvertes dans le navigateur, le journal d'audit et les preuves.\n"
        f"Pour un volume durable : `{SETUP_COMMAND} create`.\n"
    )
    if _swap_present(env):
        out.write(
            "Cette machine a un espace d'échange : la mémoire vive peut y être écrite, et son chiffrement est non déterminé "
            "(non confirmé dans la documentation).\n"
        )
    _announce_cipher(out, env)
    out.write(
        "gocryptfs va vous demander un mot de passe de séance : tapez-le vous-même, l'assistant ne le lit, ne le garde ni ne le transmet "
        "(deux fois à la création, pour le confirmer, puis une fois à l'ouverture).\n"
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
        raise Refused("mount_point_busy", f"« {_shown(env, mount)} » est déjà un point de montage : `{SETUP_COMMAND} check` dit ce qui y est ouvert")
    if mount.exists() and (mount.is_symlink() or not mount.is_dir() or any(mount.iterdir())):
        raise Refused("mount_point_not_empty", f"« {_shown(env, mount)} » n'est pas un répertoire vide : gocryptfs refuse de s'y monter")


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
        raise Refused("mount_failed", f"le volume ne s'est pas ouvert (mot de passe erroné, volume illisible, ou, dans un conteneur, capacité manquante : un compte ordinaire y demande `--device /dev/fuse` et `--cap-add SYS_ADMIN`) ; {retry}")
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
        raise Refused("mount_failed", f"le volume est ouvert mais le dossier du serveur n'y est pas utilisable ({verdict.reason})")
    target = _write_profile(env, _profile_document(mount, crypt, family, carried))
    out.write(f"Volume ouvert. Profil écrit : {_shown(env, target)}.\n")
    out.write(
        "Aucun site n'est autorisé et la politique d'origines est strict : le serveur n'agit sur aucun site tant que vous n'en avez pas ajouté à "
        "allowed_origins, ou choisi la politique discovery ou open dans origin_policy (guide, section 5).\n"
    )
    if not _browser_names(env):
        out.write("Aucun navigateur de la famille Chromium n'est installé : installez-en un (guide, section 1) avant l'étape suivante.\n")
    out.write(
        f"Étape suivante : `{SETUP_COMMAND} browser` lance le navigateur sur ce volume ; vous y ouvrez vous-même vos sessions sur les sites. "
        "Si le serveur vient d'être ajouté à votre client MCP, redémarrez le client.\n"
    )


def _create(options: argparse.Namespace, env: Environment, out: TextIO) -> None:
    _require_terminal(env)
    missing = _mechanism_missing(env)
    if missing is not None:
        raise Refused("mechanism_missing", f"gocryptfs n'est pas utilisable sur ce poste : {missing}")
    family = options.browser or _default_family(env)
    if options.temporary:
        _create_temporary(env, family, out)
        return
    crypt, mount = _volume_name(options, env)
    carried = _existing_profile_to_replace(env)
    new_volume = not (crypt / "gocryptfs.conf").is_file()
    if new_volume and crypt.exists() and (crypt.is_symlink() or not crypt.is_dir() or any(crypt.iterdir())):
        raise Refused("crypt_dir_not_empty", f"« {_shown(env, crypt)} » n'est pas un volume gocryptfs et n'est pas vide : gocryptfs n'y crée rien")
    if _already_mounted(env, crypt, mount):
        out.write(f"Ce volume est déjà ouvert sur {_shown(env, mount)} : le profil est écrit sans le rouvrir.\n")
    else:
        _check_mount_point(env, mount)
        _announce_durable(out, env, crypt, mount, new_volume)
        _ensure_parents(crypt)
        _ensure_parents(mount)
        if new_volume:
            _prepare_directory(crypt)
            if _run_gocryptfs(env, _gocryptfs_init(env, crypt, quiet=False), out) != 0 or not (crypt / "gocryptfs.conf").is_file():
                raise Refused("init_failed", "gocryptfs n'a pas créé le volume (mots de passe différents ou refus) : rien d'autre n'est fait")
        _prepare_directory(mount)
        _mount_or_refuse(env, crypt, mount, out, "le volume existe : relancez la même commande pour l'ouvrir et écrire le profil")
    _finish_create(env, crypt, mount, family, carried, out)


def _create_temporary(env: Environment, family: str, out: TextIO) -> None:
    session = _session_dir(env)
    if session is None:
        raise Refused("no_runtime_dir", "XDG_RUNTIME_DIR n'est pas défini : la séance temporaire n'a pas de mémoire vive où vivre ; `create` fait un volume durable")
    entries = _mount_entries(env)
    real = os.path.realpath(session.parent)
    holder = max((e for e in entries if real == e.mount_point or real.startswith(e.mount_point.rstrip(os.sep) + os.sep)), key=lambda e: len(e.mount_point), default=None)
    if holder is None or holder.fs_type not in MEMORY_TYPES:
        raise Refused("runtime_dir_not_memory", "XDG_RUNTIME_DIR n'est pas en mémoire vive : rien ne serait détruit à la fermeture, rien n'est créé ; `create` fait un volume durable")
    carried = _existing_profile_to_replace(env)
    if os.path.lexists(session):
        raise Refused("session_exists", f"une séance temporaire existe déjà : `{SETUP_COMMAND} close` la détruit")
    crypt, mount = session / "crypt", session / "mount"
    _announce_temporary(out, env, session)
    session.mkdir(mode=0o700)
    try:
        crypt.mkdir(mode=0o700)
        mount.mkdir(mode=0o700)
        if _run_gocryptfs(env, _gocryptfs_init(env, crypt, quiet=True), out) != 0 or not (crypt / "gocryptfs.conf").is_file():
            raise Refused("init_failed", "gocryptfs n'a pas créé le volume de séance : rien n'est gardé")
        _mount_or_refuse(env, crypt, mount, out, "la séance est détruite : relancez la commande")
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
        out.write(f"Le volume est déjà ouvert sur {_shown(env, profile.secrets_dir)}.\n")
        if verdict.error_code == "project_root_missing":
            out.write(f"Le dossier du serveur n'y est pas : `{SETUP_COMMAND} check` donne la commande qui le crée.\n")
        return
    if state is MountState.NEVER_INITIALIZED:
        raise Refused("volume_missing", f"le volume du profil n'existe pas (ou plus : une séance temporaire est détruite à son arrêt) : `{SETUP_COMMAND} create` en fait un")
    if state is MountState.CLOSED_OR_ABSENT or profile.secrets_crypt_dir is None:
        raise Refused("crypt_dir_unknown", f"le profil ne dit pas où est le volume sur le disque : `{SETUP_COMMAND} check` dit quoi faire")
    if state is not MountState.CLOSED:
        raise Refused("volume_not_openable", f"l'état du volume ({state.value}) ne permet pas de l'ouvrir : `{SETUP_COMMAND} check` dit pourquoi")
    if profile.secrets_dir.exists():
        _check_mount_point(env, profile.secrets_dir)
    _prepare_directory(profile.secrets_dir)
    out.write(f"gocryptfs va vous demander le mot de passe de {_shown(env, profile.secrets_crypt_dir)} : tapez-le vous-même.\n")
    _mount_or_refuse(env, profile.secrets_crypt_dir, profile.secrets_dir, out, f"relancez `{SETUP_COMMAND} open`")
    out.write(f"Volume ouvert sur {_shown(env, profile.secrets_dir)}. Étape suivante : `{SETUP_COMMAND} browser`.\n")


CHROME_STATE_FILE = "Local State"
FIRST_START_NOTICE = (
    "Premier lancement de Google Chrome sur ce profil : il ouvre d'abord la fenêtre « Conditions d'utilisation supplémentaires » et n'ouvre "
    "le port de débogage qu'une fois qu'elle est acceptée ; acceptez-la vous-même, le serveur ne le fait jamais. Une fenêtre « Bienvenue » suit : "
    "deux cases y sont cochées d'office (navigateur par défaut, envoi de statistiques à Google), décochez ce que vous ne voulez pas.\n"
)


def _say(out: TextIO, text: str) -> None:
    """Écrire et laisser lire tout de suite : ce qui précède une attente se lit pendant l'attente."""
    out.write(text)
    with contextlib.suppress(AttributeError, ValueError):
        out.flush()


def _remaining_steps() -> str:
    return (
        "Il reste deux étapes :\n"
        "1. ajouter le serveur à votre client MCP, puis le redémarrer (avec Claude Code : "
        "`claude mcp add --scope user diwall-browser -- mcp-server-diwall-browser` ; un autre client : guide, section 2.1) ;\n"
        f"2. donner un site au modèle : `{SETUP_COMMAND} allow https://example.invalid` (l'adresse de votre site à la place de celle-ci).\n"
    )


def _browser(env: Environment, out: TextIO) -> None:
    # Aucun mot de passe n'est lu ici : le volume doit déjà être ouvert, et un modèle qui a un shell sans terminal peut lancer le navigateur.
    profile = _load_profile(env)
    verdict = _verdict(env, profile.secrets_dir, profile.secrets_crypt_dir)
    if verdict.state is not MountState.MOUNTED or verdict.error_code is not None:
        raise Refused(
            "volume_not_mounted",
            f"le volume n'est pas ouvert (état {verdict.state.value}) : le navigateur garde ses sessions dans le volume et ne se lance pas hors de lui ; "
            f"`{SETUP_COMMAND} {'open' if verdict.state is MountState.CLOSED else 'check'}`",
        )
    holders = [{"uid": uid, "name": account_name(uid)} for uid in env.port_foreign_holders(profile.browser.debug_port)]
    if holders:
        raise Refused(
            "port_held_by_other_account",
            f"le port {profile.browser.debug_port} est tenu par un autre compte ({_holders_text(holders)}) : le serveur ne s'attache pas au navigateur d'un autre compte ; "
            "arrêtez ce processus, puis relancez `browser`",
        )
    if env.port_listening(profile.browser.debug_port):
        out.write(f"Un navigateur répond déjà sur le port {profile.browser.debug_port} : il n'est pas relancé.\n")
        return
    found = browser_product.brand_of_profile_dir(profile.browser.profile_dir)
    if found is not None and found != profile.browser.family:
        raise Refused("profile_dir_of_another_browser", browser_product.other_product_message(profile.browser.profile_dir, profile.browser.family, found))
    if not (env.environ.get("DISPLAY") or env.environ.get("WAYLAND_DISPLAY")):
        raise Refused("no_display", "aucun écran (DISPLAY ni WAYLAND_DISPLAY) : le navigateur n'a pas où s'afficher")
    executable = _executable(env, profile.browser.family)
    if executable is None:
        raise Refused("browser_missing", f"aucun navigateur « {profile.browser.family} » n'est installé : voir le guide, section 1")
    profile_dir = Path(profile.browser.profile_dir)
    first_start = profile.browser.family == "chrome" and not (profile_dir / CHROME_STATE_FILE).exists()
    profile_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    port = profile.browser.debug_port
    pid = env.spawn_detached([executable, f"--user-data-dir={profile_dir}", f"--remote-debugging-port={port}", PASSWORD_STORE_FLAG])
    _say(out, f"Navigateur lancé (processus {pid}) sur le profil du volume, détaché de ce terminal. Ouvrez-y vous-même vos sessions sur les sites.\n")
    if first_start:
        _say(out, FIRST_START_NOTICE)
    try:
        answered = env.wait_for_port(port, PORT_WAIT_FIRST_START_S if first_start else PORT_WAIT_S)
    except KeyboardInterrupt:
        out.write("\nAttente interrompue : le navigateur reste lancé.\n")
        return
    if answered:
        out.write(f"Le navigateur répond sur le port {port} : le serveur peut s'y attacher.\n")
        out.write(_remaining_steps())
    else:
        out.write(
            f"Le port {port} ne répond pas encore : le navigateur est lancé, mais une fenêtre de premier lancement attend peut-être votre réponse. "
            f"Répondez-y, puis `{SETUP_COMMAND} check` dit si le port répond.\n"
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
            out.write("Fermeture de l'assistant de mise à jour du navigateur avant le démontage.\n")
            if not env.stop_processes(pids, STOP_TIMEOUT_S):
                raise Refused("browser_still_running", "l'assistant de mise à jour du navigateur ne s'arrête pas : relancez `close` ; le volume reste ouvert")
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
            out.write("Fermeture du navigateur avant le démontage.\n")
            if not env.stop_processes(pids, STOP_TIMEOUT_S):
                raise Refused("browser_still_running", "le navigateur ne s'arrête pas : fermez sa fenêtre, puis relancez `close` ; le volume reste ouvert")
        _stop_updaters(env, profile, out, wait=bool(pids))
        if _run_gocryptfs(env, ["fusermount3", "-u", os.fspath(profile.secrets_dir)], out) != 0:
            raise Refused(
                "volume_busy",
                "le volume est occupé : fermez les programmes qui l'utilisent, puis relancez `close` ; un démontage forcé laisserait un programme écrire hors du chiffrement",
            )
        if _verdict(env, profile.secrets_dir, profile.secrets_crypt_dir).state is MountState.MOUNTED:
            raise Refused("unmount_failed", "le volume est toujours monté après le démontage : `check` dit ce qui y est ouvert")
        out.write(f"Volume fermé : {_shown(env, profile.secrets_dir)}.\n")
    elif verdict.state in (MountState.NOT_GOCRYPTFS, MountState.UNREADABLE):
        raise Refused("volume_not_ours", f"l'état du volume ({verdict.state.value}) n'est pas celui d'un volume gocryptfs de cet utilisateur : rien n'est démonté ; `{SETUP_COMMAND} check`")
    else:
        out.write("Le volume est déjà fermé.\n")
    if _is_temporary(env, profile):
        session = _session_dir(env)
        assert session is not None
        if os.path.lexists(session):
            shutil.rmtree(session)
        out.write("Séance temporaire détruite : plus de volume en mémoire vive.\n")


def _volume_of(env: Environment, profile: operator_profile.Profile) -> Volume:
    return Volume(env.mount_checker, profile.secrets_dir, profile.secrets_crypt_dir)


def _volume_mounted(env: Environment, profile: operator_profile.Profile) -> bool:
    verdict = _verdict(env, profile.secrets_dir, profile.secrets_crypt_dir)
    return verdict.state is MountState.MOUNTED and verdict.error_code is None


def _mode_name(mode: str) -> str:
    return next(name for key, name, _summary in PERMISSION_MENU if key == mode)


def _tell_permissions(profile: operator_profile.Profile, out: TextIO) -> None:
    setting = profile.permissions
    out.write(f"Mode général : {_mode_name(setting.mode)} ({setting.mode}).\n")
    for line in permissions.describe(setting, profile.confirm_each_change):
        out.write(f"- {line}\n")


def _acknowledgement_line(env: Environment, profile: operator_profile.Profile) -> str:
    setting, confirm = profile.permissions, profile.confirm_each_change
    if not permissions.opens_up(setting, confirm):
        return "Accusé : sans objet, ce réglage ne retire aucune fenêtre."
    if not _volume_mounted(env, profile):
        return f"Accusé : illisible, le volume est fermé (`{SETUP_COMMAND} open`) ; tant qu'il l'est, le serveur reste en mode manual."
    if permissions.is_acknowledged(_volume_of(env, profile), setting, confirm):
        return "Accusé : donné, ce réglage s'applique."
    return (
        "Accusé : pas encore accusé ; le serveur reste en mode manual tant que vous ne l'accusez pas "
        f"(`{SETUP_COMMAND} permissions`, ou la fenêtre que le serveur ouvre au premier geste concerné)."
    )


def _permissions_show(env: Environment, profile: operator_profile.Profile, out: TextIO) -> None:
    out.write(f"Permissions du profil {_shown(env, profile.source)} :\n")
    _tell_permissions(profile, out)
    if permissions.open_lines(profile.permissions, profile.confirm_each_change):
        out.write(permissions.LIMIT_SENTENCE + "\n")
    out.write(_acknowledgement_line(env, profile) + "\n")


def _replace_permissions(env: Environment, new: dict[str, Any]) -> operator_profile.Profile:
    """Écrire le profil avec ces permissions, par remplacement atomique, et le relire comme le serveur le lit."""
    target = _profile_target(env)
    try:
        document: dict[str, Any] = json.loads(target.read_text())
    except (OSError, ValueError):
        raise Refused("profile_invalid", "le profil ne se relit pas pour être modifié : rien n'a été écrit") from None
    document["permissions"] = new
    _write_profile(env, document)
    return _load_profile(env)


def _current_permissions(env: Environment) -> dict[str, Any]:
    try:
        document = json.loads(_profile_target(env).read_text())
    except (OSError, ValueError):
        raise Refused("profile_invalid", "le profil ne se relit pas : rien n'a été écrit") from None
    current = document.get("permissions", {}) if isinstance(document, dict) else {}
    return dict(current) if isinstance(current, dict) else {}


def _tell_what_passes(env: Environment, profile: operator_profile.Profile, out: TextIO) -> None:
    lines = permissions.open_lines(profile.permissions, profile.confirm_each_change)
    if not lines:
        out.write("Ce réglage ne laisse rien passer sans fenêtre que le mode « Chaque geste » n'ouvre : le serveur demande ou refuse comme avant.\n")
        return
    out.write("Ce qui passera sans fenêtre :\n")
    for line in lines:
        out.write(f"- {line}\n")
    out.write(permissions.LIMIT_SENTENCE + "\n")


def _permissions_tighten(options: argparse.Namespace, env: Environment, profile: operator_profile.Profile, out: TextIO) -> None:
    current = _current_permissions(env)
    if current.get("mode", "manual") == options.mode:
        out.write("Rien à changer : ce mode est déjà celui du profil.\n")
        written = profile
    else:
        written = _replace_permissions(env, {**current, "mode": options.mode})
        out.write(f"Profil écrit : {_shown(env, written.source)}.\n")
    _tell_permissions(written, out)
    _tell_what_passes(env, written, out)
    out.write(_acknowledgement_line(env, written) + "\n")


def _ask_menu_choice(env: Environment, out: TextIO, question: str, *, like_the_rest: bool) -> str | None:
    """Un chiffre du menu : le mode choisi, ``None`` pour « comme le reste » (ou garder, selon la question)."""
    while True:
        try:
            answer = env.prompt(question).strip()
        except EOFError:
            raise Refused("input_closed", "le terminal s'est fermé : rien n'a été écrit") from None
        if answer == "":
            return None
        if like_the_rest and answer == "0":
            return None
        if answer.isdigit() and 1 <= int(answer) <= len(PERMISSION_MENU):
            return PERMISSION_MENU[int(answer) - 1][0]
        out.write(f"Réponse non comprise : tapez un chiffre de {'0' if like_the_rest else '1'} à {len(PERMISSION_MENU)}.\n")


def _ask_text(env: Environment, question: str) -> str:
    try:
        return env.prompt(question).strip()
    except EOFError:
        raise Refused("input_closed", "le terminal s'est fermé : rien n'a été écrit") from None


def _write_menu(out: TextIO, *, like_the_rest: bool) -> None:
    for number, (_mode, name, summary) in enumerate(PERMISSION_MENU, start=1):
        out.write(f"  {number}. {name} : {summary}.\n")
    if like_the_rest:
        out.write("  0. Comme le reste : ce site n'a plus de réglage à part.\n")


def _site_rule_index(rules: list[Any], site: str) -> int | None:
    for index, rule in enumerate(rules):
        if isinstance(rule, dict) and set(rule) == {"origins", "mode"} and rule["origins"] == [site]:
            return index
    return None


def _permissions_interactive(env: Environment, profile: operator_profile.Profile, out: TextIO) -> None:
    if not env.is_terminal():
        raise Refused(
            "no_terminal",
            "aucun terminal interactif : ce réglage se pose vous-même dans un terminal "
            f"(`{SETUP_COMMAND} permissions --show` se lit sans terminal, `--mode manual` resserre sans question)",
        )
    out.write(f"Permissions du profil {_shown(env, profile.source)} :\n")
    _tell_permissions(profile, out)
    out.write("\nMode général, pour tous les sites :\n")
    _write_menu(out, like_the_rest=False)
    current = _current_permissions(env)
    chosen = _ask_menu_choice(env, out, f"Mode général [1-6, Entrée garde « {_mode_name(profile.permissions.mode)} »] : ", like_the_rest=False)
    new = dict(current)
    if chosen is not None:
        new["mode"] = chosen
    rules = list(new.get("rules", []))
    out.write("\nUn site peut avoir son propre mode (adresse exacte, ou jokers comme https://*.example.invalid).\n")
    while True:
        text = _ask_text(env, "Un site à régler à part (adresse, ou Entrée pour finir) : ")
        if text == "":
            break
        try:
            parse_origin_pattern(text)
        except OriginError:
            out.write(f"« {text} » n'est pas une origine : écrivez-la avec son schéma, par exemple https://chat.example.invalid.\n")
            continue
        _write_menu(out, like_the_rest=True)
        site_mode = _ask_menu_choice(env, out, f"Mode pour {text} [0-6, Entrée = comme le reste] : ", like_the_rest=True)
        index = _site_rule_index(rules, text)
        if site_mode is None:
            if index is not None:
                del rules[index]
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
        raise Refused("profile_invalid", "ce réglage ne passe pas la lecture du serveur : rien n'a été écrit") from None
    opens = permissions.opens_up(after, profile.confirm_each_change)
    if before == after:
        out.write("\nRien à changer.\n")
        written = profile
    else:
        if opens and not _volume_mounted(env, profile):
            raise Refused(
                "volume_not_mounted",
                f"ce réglage retire des fenêtres : son accusé s'écrit dans le volume chiffré, et il est fermé ; `{SETUP_COMMAND} open`, puis relancez cette commande ; rien n'a été écrit",
            )
        written = _replace_permissions(env, new)
        out.write(f"\nProfil écrit : {_shown(env, written.source)}.\n")
    _tell_permissions(written, out)
    _tell_what_passes(env, written, out)
    if not opens:
        return
    if permissions.is_acknowledged(_volume_of(env, written), written.permissions, written.confirm_each_change):
        out.write("Ce réglage est déjà accusé.\n")
        return
    answer = _ask_text(env, f"Pour accuser ce réglage et le mettre en vigueur, tapez {YES} : ")
    if answer.lower() != YES:
        out.write(
            "Réglage écrit, pas accusé : le serveur reste en mode manual tant que vous ne l'accusez pas "
            f"(relancez `{SETUP_COMMAND} permissions`, ou répondez à la fenêtre du serveur).\n"
        )
        return
    if not _volume_mounted(env, written):
        raise Refused("volume_not_mounted", f"le volume chiffré est fermé : l'accusé n'a pas pu être écrit ; `{SETUP_COMMAND} open`, puis relancez cette commande")
    permissions.acknowledge(_volume_of(env, written), written.permissions, written.confirm_each_change, channel="setup")
    out.write("Réglage accusé : il s'applique.\n")


def _exact_site(sites: list[str]) -> str:
    if len(sites) != 1:
        raise Refused("one_site_only", "un seul site à la fois : `--site` se donne une fois, avec l'adresse exacte du site")
    text = sites[0]
    try:
        if "*" in text or text != text.strip():
            raise OriginError("wildcard")
        return str(parse_origin(text))
    except OriginError:
        raise Refused(
            "site_not_exact",
            f"« {text} » n'est pas une origine exacte : écrivez le schéma, le nom et rien d'autre (https://chat.example.invalid) ; "
            "ni joker ni « * », ce réglage ne se pose que pour un site",
        ) from None


def _backup_profile(env: Environment) -> Path:
    """Copier le profil tel qu'il est vers ``<profil>.bak-<date>`` (droits 600), sans jamais écraser une sauvegarde."""
    target = _profile_target(env)
    stamp = time.strftime("%Y-%m-%d")
    candidates = [target.with_name(f"{target.name}.bak-{stamp}")]
    candidates.extend(target.with_name(f"{target.name}.bak-{stamp}-{time.strftime('%H%M%S')}-{n}") for n in range(1, 100))
    content = target.read_bytes()
    for destination in candidates:
        try:
            fd = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        except FileExistsError:
            continue
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        return destination
    raise Refused("backup_failed", "la sauvegarde du profil n'a pas pu être écrite : rien n'a été modifié")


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
        raise Refused("profile_invalid", "ce réglage ne passe pas la lecture du serveur : rien n'a été écrit") from None
    origin = parse_origin(site)
    if any(permissions.decide(after, profile.confirm_each_change, origin, category).decision == "allow" for category in OPENED_BY_THE_RED_LIST):
        raise Refused(
            "red_list_open",
            f"le profil laisserait passer sans fenêtre un paiement, une suppression ou un changement de secret sur {site} : "
            f"`{SETUP_COMMAND} permissions` dans un terminal règle ce site ; rien n'a été écrit",
        )
    if before == after:
        out.write("Rien à changer : ce site a déjà ce réglage.\n")
        written = profile
    else:
        saved = _backup_profile(env)
        written = _replace_permissions(env, new)
        out.write(f"Sauvegarde : {_shown(env, saved)}.\nProfil écrit : {_shown(env, written.source)}.\n")
    _tell_permissions(written, out)
    _tell_what_passes(env, written, out)
    out.write(_acknowledgement_line(env, written) + "\n")


def _permissions(options: argparse.Namespace, env: Environment, out: TextIO) -> None:
    profile = _load_profile(env)
    if options.show:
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
            "ce n'est pas l'adresse d'un site : écrivez le schéma et le nom du site (https://example.invalid), sans identifiant ni joker ; "
            "un joker de sous-domaine s'écrit dans le profil (guide, section 5)",
        ) from None
    return origin, bool(parts.path.strip("/")) or parts.query is not None or parts.fragment is not None


def _allow(options: argparse.Namespace, env: Environment, out: TextIO) -> None:
    _require_terminal(env, "le profil est une configuration de sécurité, qu'une commande tapée par vous écrit")
    profile = _load_profile(env)
    origin, reduced = _origin_of_address(options.address)
    if reduced:
        out.write(f"Adresse réduite à son origine : {origin.canonical}.\n")
    try:
        added = operator_profile.add_allowed_origin(profile, origin, euid=env.euid)
    except ToolError as exc:
        raise Refused("profile_invalid", f"le profil ne se laisse pas modifier : {exc.message or exc.code} ; rien n'a été écrit") from None
    if not added:
        out.write(f"Site déjà admis : {origin.canonical}. Rien n'a été écrit.\n")
        return
    out.write(
        f"Site admis : {origin.canonical}. Le serveur le lit à l'appel suivant, sans redémarrer ni le serveur ni le client. "
        f"Politique d'origines : {profile.origin_policy}.\n"
    )


def _isolation(options: argparse.Namespace, env: Environment, out: TextIO) -> None:
    report = isolation.probe(env.isolation_host, options.account, options.port)
    if report is None:
        raise Refused("account_unknown", f"le compte « {options.account} » n'existe pas sur ce poste : nommez le compte sous lequel tourne le serveur")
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
    normal.run(system, out, remove=options.remove, pause=options.pause)


def _check(options: argparse.Namespace, env: Environment, out: TextIO) -> None:
    report = build_report(env)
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
    allowed = commands.add_parser("allow", add_help=False, allow_abbrev=False)
    allowed.add_argument("address")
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
        if options.show and (options.mode is not None or options.site):
            raise UsageError
        if options.site and options.mode is None:
            raise UsageError
        if options.mode in SITE_OPENING_MODES and not options.site:
            raise UsageError
    return options


def run(argv: Sequence[str], env: Environment, stdout: TextIO, stderr: TextIO) -> int:
    """Jouer une sous-commande ; 0 en cas de succès, 1 sur un refus (``refus <code> : <message>``), 2 sur un usage erroné."""
    try:
        options = _options(argv)
    except UsageError:
        stderr.write(USAGE + "\n")
        return 2
    try:
        if options.command == "check":
            _check(options, env, stdout)
        elif options.command == "isolation":
            _isolation(options, env, stdout)
        elif options.command == "normal":
            _normal(options, env, stdout)
        elif options.command == "permissions":
            _permissions(options, env, stdout)
        elif options.command == "allow":
            _allow(options, env, stdout)
        elif options.command == "create":
            _create(options, env, stdout)
        elif options.command == "open":
            _open(env, stdout)
        elif options.command == "browser":
            _browser(env, stdout)
        else:
            _close(env, stdout)
    except Refused as refused:
        stderr.write(f"refus {refused.code} : {refused.message}\n")
        return 1
    except normal.NormalRefused as refused:
        if not refused.shown:
            stderr.write(f"refus {refused.code} : {refused.message}\n")
        return 1
    except normal.Interrupted:
        return INTERRUPTED
    except OSError as failure:
        stderr.write(f"refus io_error : {failure.strerror or type(failure).__name__}\n")
        return 1
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    hardening.restrict_umask()
    return run(sys.argv[1:] if argv is None else argv, production_environment(), sys.stdout, sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
