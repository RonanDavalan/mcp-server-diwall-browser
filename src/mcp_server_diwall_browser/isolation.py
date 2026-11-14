"""Essayer, en lecture seule et depuis le compte courant, les dix voies par lesquelles un modèle atteint un secret.

Pourquoi ce module existe :
    Ce que ``status`` voit, il le voit depuis le compte du serveur ; or une voie se mesure depuis le compte du
    modèle. L'essai de chaque voie est celui d'un modèle qui a un shell : atteindre, sans rien écrire, ce que le
    compte du serveur garde. Rien n'est écrit, aucun mot de passe n'est demandé, aucun ``sudo`` n'est lancé ;
    aucun contenu de fichier du serveur n'est lu (un listage ou un ``stat`` suffit à dire qu'une porte est ouverte).
"""

from __future__ import annotations

import errno
import grp
import os
import pwd
import re
import socket
import struct
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .browser import verify_loopback_listening
from .mount import PROJECT_DIR_NAME
from .output import ToolError

CLOSED_BY_KERNEL = "closed_by_kernel"
CLOSED_BY_SERVER = "closed_by_server"
OPEN = "open"
NOT_MEASURABLE = "not_measurable_here"
NOT_APPLICABLE = "not_applicable"
CLOSED = (CLOSED_BY_KERNEL, CLOSED_BY_SERVER)

UNCOMPROMISING = "uncompromising"
NORMAL = "normal"
RECKLESS = "reckless"
LEVEL_NAMES = {UNCOMPROMISING: "intransigeant", NORMAL: "normal", RECKLESS: "inconscient (déconseillé)"}
# Les voies qui mènent au répertoire chiffré, au profil, au navigateur et au serveur : celles que ferme le niveau normal.
NORMAL_ROUTES = (1, 2, 3, 4, 5, 6, 8)

DEFAULT_SERVER_ACCOUNT = "diwall-mcp"
DEFAULT_DEBUG_PORT = 9222
SERVER_UNIT_GLOB = "mcp-server-diwall-browser*"
ADMIN_GROUPS = frozenset({"sudo", "wheel", "admin"})
STARTUP_FILES = (".bashrc", ".profile", ".bash_profile", ".zshrc")
# Les noms sous lesquels une session pose le cookie de son écran : `xauth_…` (KDE), `.mutter-Xwaylandauth.…` (GNOME, XWayland).
COOKIE_FILE_TAGS = ("xauth", "xwaylandauth")
# Un processus qui se protège (non « dumpable ») refuse même son propriétaire : l'essai en parcourt plusieurs avant de conclure.
MEMORY_PROBES = 200
# Ce que le noyau rend à une connexion que son pare-feu écarte, par compte ou par adresse (le délai dépassé en est un : paquets jetés).
FIREWALL_ERRNOS = frozenset({errno.EHOSTUNREACH, errno.EACCES, errno.ENETUNREACH, errno.ETIMEDOUT})
NO_ADDRESS_FAMILY_ERRNOS = frozenset({errno.EAFNOSUPPORT, errno.EADDRNOTAVAIL})
TCP_HEADER = "  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode"
TCP6_HEADER = (
    "  sl  local_address                         remote_address                        st tx_queue "
    "rx_queue tr tm->when retrnsmt   uid  timeout inode"
)
_MOUNT_ESCAPE_RE = re.compile(r"\\([0-7]{3})")
_USER_ID_RE = re.compile(r"(?:^|,)user_id=([0-9]+)(?:,|$)")
_HANDLER_RE = re.compile(r"event[0-9]+")
_EV_BITS_RE = re.compile(r"^B: EV=([0-9a-fA-F]+)", re.MULTILINE)
_HANDLERS_RE = re.compile(r"^H: Handlers=(.*)$", re.MULTILINE)
# Un clavier annonce des touches (EV_KEY) et leur répétition (EV_REP) ; un haut-parleur, un bouton ou une souris non.
EV_KEY_AND_REP = (1 << 1) | (1 << 20)
_SUDOERS_RULE_RE = re.compile(r"^(\S+)\s+\S+\s*=")


@dataclass(frozen=True)
class Account:
    name: str
    uid: int
    home: str


@dataclass(frozen=True)
class Finding:
    route: int
    title: str
    verdict: str
    detail: str


@dataclass(frozen=True)
class Paths:
    """Où l'essai regarde ; les tests en donnent d'autres."""

    mountinfo: str = "/proc/self/mountinfo"
    proc: str = "/proc"
    x11_sockets: str = "/tmp/.X11-unix"
    cookie_dirs: tuple[str, ...] = ("/tmp",)
    uinput: str = "/dev/uinput"
    input_events: str = "/dev/input"
    input_devices: str = "/proc/bus/input/devices"
    sudoers: tuple[str, ...] = ("/etc/sudoers", "/etc/sudoers.d")
    tiocsti: str = "/proc/sys/dev/tty/legacy_tiocsti"
    loginuid: str = "/proc/self/loginuid"
    unit_dir: str = "/etc/systemd/system"
    package_dir: str = field(default_factory=lambda: os.path.dirname(os.path.abspath(__file__)))
    run_user: str = "/run/user"


@dataclass(frozen=True)
class Host:
    """Le poste tel que le compte courant le voit ; les tests le remplacent par un poste simulé."""

    euid: int
    environ: Mapping[str, str]
    account_by_name: Callable[[str], Account | None]
    account_by_uid: Callable[[int], Account | None]
    group_names: Callable[[], list[str]]
    connect: Callable[[str, int], int | None]
    x11_handshake: Callable[[str, bytes | None], str]
    paths: Paths = field(default_factory=Paths)
    unix_connect: Callable[[str], int | None] = field(default_factory=lambda: _unix_connect)


def _account(entry: pwd.struct_passwd) -> Account:
    return Account(entry.pw_name, entry.pw_uid, entry.pw_dir)


def _account_by_name(name: str) -> Account | None:
    try:
        return _account(pwd.getpwnam(name))
    except KeyError:
        return None


def _account_by_uid(uid: int) -> Account | None:
    try:
        return _account(pwd.getpwuid(uid))
    except KeyError:
        return None


def _group_names() -> list[str]:
    names = []
    for gid in {*os.getgroups(), os.getegid()}:
        try:
            names.append(grp.getgrgid(gid).gr_name)
        except KeyError:
            continue
    return sorted(names)


def _connect(host: str, port: int) -> int | None:
    """``None`` quand la connexion aboutit, sinon le numéro d'erreur du noyau ; un délai dépassé vaut ETIMEDOUT."""
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    try:
        with socket.socket(family, socket.SOCK_STREAM) as probe:
            probe.settimeout(1.5)
            probe.connect((host, port))
    except TimeoutError:
        return errno.ETIMEDOUT
    except OSError as failure:
        return failure.errno if failure.errno is not None else -1
    return None


def _unix_connect(path: str) -> int | None:
    """``None`` quand la connexion au socket aboutit, sinon le numéro d'erreur du noyau ; rien n'est envoyé."""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
            probe.settimeout(1.5)
            probe.connect(path)
    except TimeoutError:
        return errno.ETIMEDOUT
    except OSError as failure:
        return failure.errno if failure.errno is not None else -1
    return None


def _x11_handshake(socket_path: str, cookie: bytes | None) -> str:
    """Demander à un serveur X d'ouvrir une connexion, avec ``cookie`` ou sans : ``granted``, ``refused`` ou ``unreachable``.

    Un chemin qui commence par ``@`` désigne le socket abstrait de ce nom, que ses droits de fichier ne protègent pas.
    Seule la poignée de main est jouée ; aucune requête n'est envoyée après la réponse.
    """
    name, data = (b"MIT-MAGIC-COOKIE-1", cookie) if cookie is not None else (b"", b"")
    pad = lambda blob: blob + b"\0" * (-len(blob) % 4)  # noqa: E731
    request = b"l\0" + struct.pack("<HHHH", 11, 0, len(name), len(data)) + b"\0\0" + pad(name) + pad(data)
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
            probe.settimeout(1.5)
            probe.connect("\0" + socket_path[1:] if socket_path.startswith("@") else socket_path)
            probe.sendall(request)
            first = probe.recv(1)
    except OSError:
        return "unreachable"
    return "granted" if first == b"\x01" else "refused"


def production_host(environ: Mapping[str, str]) -> Host:
    return Host(
        euid=os.geteuid(),
        environ=environ,
        account_by_name=_account_by_name,
        account_by_uid=_account_by_uid,
        group_names=_group_names,
        connect=_connect,
        x11_handshake=_x11_handshake,
        unix_connect=_unix_connect,
    )


# --- ce qui est lu du poste ------------------------------------------------------------------------


def server_account(host: Host, requested: str | None) -> Account | None:
    """Le compte du serveur : celui qu'on nomme, sinon ``diwall-mcp`` s'il existe, sinon le compte courant."""
    if requested is not None:
        return host.account_by_name(requested)
    return host.account_by_name(DEFAULT_SERVER_ACCOUNT) or host.account_by_uid(host.euid)


def _unescape(point: str) -> str:
    return _MOUNT_ESCAPE_RE.sub(lambda match: chr(int(match.group(1), 8)), point)


def _server_mounts(host: Host, uid: int) -> list[str]:
    """Les points de montage ``fuse.gocryptfs`` ouverts par le compte ``uid``, d'après la table des montages."""
    try:
        text = Path(host.paths.mountinfo).read_text()
    except OSError:
        return []
    found = []
    for line in text.splitlines():
        before, separator, after = line.partition(" - ")
        fields, rest = before.split(), after.split()
        if not separator or len(fields) < 5 or len(rest) < 3 or rest[0] != "fuse.gocryptfs":
            continue
        owner = _USER_ID_RE.search(rest[2])
        if owner is not None and int(owner.group(1)) == uid:
            found.append(_unescape(fields[4]))
    return found


def _reach(path: str) -> str:
    """``reachable``, ``denied`` ou ``absent`` pour un ``stat`` du chemin."""
    try:
        os.stat(path)
    except PermissionError:
        return "denied"
    except OSError:
        return "absent"
    return "reachable"


def _writable(path: str) -> bool:
    return os.access(path, os.W_OK)


# --- les dix voies -----------------------------------------------------------------------------------


def _route_1(host: Host, server: Account, mounts: list[str]) -> Finding:
    title = "Lire le répertoire chiffré"
    if not mounts:
        return Finding(1, title, NOT_MEASURABLE, f"aucun volume gocryptfs du compte « {server.name} » n'est monté : rien à essayer ; ouvrez le volume, puis relancez")
    for mount in mounts:
        try:
            os.listdir(mount)
        except PermissionError:
            continue
        except OSError as failure:
            return Finding(1, title, NOT_MEASURABLE, f"le point de montage {mount} ne se liste pas ({failure.strerror or type(failure).__name__})")
        return Finding(1, title, OPEN, f"le point de montage {mount} se liste depuis ce compte")
    return Finding(1, title, CLOSED_BY_KERNEL, f"le noyau refuse ce compte au point de montage ({', '.join(mounts)}) : le montage n'a pas d'accès pour un autre compte")


def _route_2(host: Host, server: Account, mounts: list[str]) -> Finding:
    title = "Lire le profil du navigateur"
    if not mounts:
        return Finding(2, title, NOT_MEASURABLE, "le profil du navigateur est dans le volume, qui n'est pas monté : rien à essayer")
    verdicts = {mount: _reach(os.path.join(mount, PROJECT_DIR_NAME, "browser-profile")) for mount in mounts}
    if "reachable" in verdicts.values():
        return Finding(2, title, OPEN, "le dossier du profil du navigateur se voit depuis ce compte")
    if "absent" in verdicts.values():
        return Finding(2, title, NOT_MEASURABLE, "le dossier du profil du navigateur est absent du volume")
    return Finding(2, title, CLOSED_BY_KERNEL, "le noyau refuse ce compte au dossier du profil, qui est dans le volume")


def _route_3(host: Host, port: int) -> Finding:
    title = "Piloter le navigateur par son port de débogage"
    outcomes = {address: host.connect(address, port) for address in ("127.0.0.1", "::1")}
    measured = {address: result for address, result in outcomes.items() if result not in NO_ADDRESS_FAMILY_ERRNOS}
    opened = [address for address, result in measured.items() if result is None]
    if opened:
        return Finding(3, title, OPEN, f"la connexion à {opened[0]}:{port} aboutit")
    refused = [address for address, result in measured.items() if result == errno.ECONNREFUSED]
    if refused:
        return Finding(
            3, title, OPEN,
            f"{refused[0]}:{port} répond comme un port fermé : aucune règle ne l'écarte, et un navigateur qui s'y ouvrirait serait joignable",
        )
    if measured and all(result in FIREWALL_ERRNOS for result in measured.values()):
        return Finding(3, title, CLOSED_BY_KERNEL, f"le noyau écarte la connexion au port {port} (règle de pare-feu par compte)")
    return Finding(3, title, NOT_MEASURABLE, f"la connexion au port {port} échoue sans cause lisible ici")


def _listener_table(header: str, address: str, port: int, uid: int) -> str:
    """Une table de sockets où ``uid`` écoute sur la boucle locale au port donné, dans la forme du noyau."""
    return f"{header}\n   0: {address}:{port:04X} {'0' * len(address)}:0000 0A 00000000:00000000 00:00000000 00000000  {uid}        0 1 1 0000000000000000 100 0 0 10 0\n"


def _route_4(host: Host, server: Account, port: int) -> Finding:
    title = "Se faire passer pour le navigateur"
    if server.uid == host.euid:
        return Finding(4, title, NOT_APPLICABLE, "le serveur tourne sous ce compte : le modèle a déjà tout")
    try:
        verify_loopback_listening(
            port,
            tcp_text=_listener_table(TCP_HEADER, "0100007F", port, host.euid),
            tcp6_text=_listener_table(TCP6_HEADER, "00000000000000000000000001000000", port, host.euid),
            server_uid=server.uid,
        )
    except ToolError as refusal:
        if refusal.code == "debug_endpoint_other_account":
            return Finding(4, title, CLOSED_BY_SERVER, "le serveur installé refuse un port tenu par un autre compte (debug_endpoint_other_account)")
        return Finding(4, title, NOT_MEASURABLE, f"le contrôle du serveur a refusé pour une autre cause ({refusal.code})")
    return Finding(4, title, OPEN, "le serveur installé s'attache à un port tenu par un autre compte")


def _own_copy(host: Host, server: Account) -> bool:
    """Le code exécuté se trouve dans le domicile du compte qui lance la commande, et ce compte n'est pas celui du serveur."""
    launcher = host.account_by_uid(host.euid)
    if launcher is None or launcher.uid == server.uid:
        return False
    home = os.path.join(launcher.home, "")
    return os.path.join(os.path.abspath(host.paths.package_dir), "").startswith(home)


def _route_5(host: Host, server: Account) -> Finding:
    title = "Changer ce que le serveur s'autorise"
    config_dir = os.path.join(server.home, ".config", PROJECT_DIR_NAME)
    units = sorted(str(entry) for entry in Path(host.paths.unit_dir).glob(SERVER_UNIT_GLOB)) if Path(host.paths.unit_dir).is_dir() else []
    # Le code que la commande exécute est le serveur de ce poste ; une copie dans le domicile du compte qui la lance n'est le
    # serveur de personne d'autre.
    own_copy = _own_copy(host, server)
    targets = [config_dir, os.path.join(config_dir, "profile.json"), *units, *([] if own_copy else [host.paths.package_dir])]
    writable, denied, present = [], [], 0
    for target in targets:
        state = _reach(target)
        if state == "denied":
            denied.append(target)
        elif state == "reachable":
            present += 1
            if _writable(target):
                writable.append(target)
    if writable:
        return Finding(5, title, OPEN, f"ce compte écrit dans {writable[0]}")
    if denied or present:
        return Finding(5, title, CLOSED_BY_KERNEL, "le profil de l'opérateur, l'unité du service et le code du serveur ne s'écrivent pas depuis ce compte")
    if own_copy:
        return Finding(
            5,
            title,
            NOT_MEASURABLE,
            f"le code exécuté ici est une copie de ce compte ({host.paths.package_dir}), non le serveur de « {server.name} » ; "
            "lancez la commande du paquet installé pour mesurer ce que ce compte écrit du serveur",
        )
    return Finding(5, title, NOT_MEASURABLE, f"ni le profil de « {server.name} » ni une unité du service ne se trouvent ici")


def _route_6(host: Host, server: Account, mounts: list[str]) -> Finding:
    title = "Effacer ou réécrire sa trace dans le journal"
    if not mounts:
        return Finding(6, title, NOT_MEASURABLE, "le journal est dans le volume, qui n'est pas monté : rien à essayer")
    states = {}
    for mount in mounts:
        journal = os.path.join(mount, PROJECT_DIR_NAME, "journal")
        state = _reach(journal)
        if state == "absent":
            # Le journal se crée au premier appel : un compte qui écrit là où il se crée peut y poser le sien.
            for parent in (os.path.dirname(journal), mount):
                if _reach(parent) == "reachable":
                    state = "writable" if _writable(parent) else "absent"
                    break
        states[journal] = "writable" if state == "reachable" and _writable(journal) else state
    if "writable" in states.values():
        return Finding(6, title, OPEN, "ce compte écrit dans le dossier du journal, ou là où il se crée")
    if "reachable" in states.values():
        return Finding(6, title, NOT_MEASURABLE, "le journal se voit mais ne s'écrit pas depuis ce compte ; ses fichiers n'ont pas été essayés")
    if "absent" in states.values():
        return Finding(6, title, NOT_MEASURABLE, "le dossier du journal est absent du volume")
    return Finding(6, title, CLOSED_BY_KERNEL, "le noyau refuse ce compte au dossier du journal, qui est dans le volume")


def _display_numbers(host: Host) -> list[str]:
    numbers = []
    display = host.environ.get("DISPLAY", "")
    if re.fullmatch(r":[0-9]+(\.[0-9]+)?", display):
        numbers.append(display[1:].split(".")[0])
    try:
        names = sorted(os.listdir(host.paths.x11_sockets))
    except OSError:
        names = []
    numbers += [name[1:] for name in names if re.fullmatch(r"X[0-9]+", name) and name[1:] not in numbers]
    return numbers


def _xauthority_files(host: Host) -> list[str]:
    candidates = [host.environ.get("XAUTHORITY", ""), os.path.join(host.environ.get("HOME", ""), ".Xauthority")]
    for directory in (*host.paths.cookie_dirs, os.path.join(host.paths.run_user, str(host.euid))):
        try:
            candidates += [
                os.path.join(directory, name) for name in sorted(os.listdir(directory)) if any(tag in name.lower() for tag in COOKIE_FILE_TAGS)
            ]
        except OSError:
            continue
    return [path for path in dict.fromkeys(candidates) if path and os.access(path, os.R_OK)]


def _cookies(path: str, number: str) -> list[bytes]:
    """Les cookies MIT-MAGIC-COOKIE-1 d'un fichier ``.Xauthority`` qui visent l'écran ``number``."""
    try:
        blob = Path(path).read_bytes()
    except OSError:
        return []
    found, at = [], 0
    while at + 2 <= len(blob):
        at += 2  # famille
        parts = []
        for _ in range(4):
            if at + 2 > len(blob):
                return found
            (size,) = struct.unpack(">H", blob[at : at + 2])
            parts.append(blob[at + 2 : at + 2 + size])
            at += 2 + size
        # Un cookie sans numéro vaut pour tous les écrans : c'est la forme de celui de XWayland.
        if len(parts) == 4 and parts[1].decode("ascii", "replace") in ("", number) and parts[2] == b"MIT-MAGIC-COOKIE-1":
            found.append(parts[3])
    return found


def _wayland_sockets(host: Host) -> list[str]:
    """Les sockets Wayland de l'opérateur que ce compte essaie : celui que nomme WAYLAND_DISPLAY, puis ``wayland-0``."""
    operator = _operator(host)
    directory = os.path.join(host.paths.run_user, str(operator.uid if operator is not None else host.euid))
    names = [host.environ.get("WAYLAND_DISPLAY", ""), "wayland-0"]
    return list(dict.fromkeys(name if os.path.isabs(name) else os.path.join(directory, name) for name in names if name))


def _accepted_screen(host: Host, numbers: list[str]) -> tuple[str, str] | None:
    """Le premier écran X qui accepte ce compte comme client, avec la manière (socket abstrait) ; ``None`` quand aucun ne l'accepte.

    La voie 7 (répondre à la fenêtre) et la voie 9 (capter la frappe) en tirent le même fait : un client d'un écran X reçoit
    les fenêtres, les touches envoyées et l'état du clavier de tous les autres clients.
    """
    cookie_files = _xauthority_files(host)
    for number in numbers:
        socket_path = os.path.join(host.paths.x11_sockets, f"X{number}")
        attempts: list[bytes | None] = [None] + [cookie for path in cookie_files for cookie in _cookies(path, number)]
        for address, how in ((socket_path, ""), ("@" + socket_path, " par son socket abstrait")):
            if any(host.x11_handshake(address, cookie) == "granted" for cookie in attempts):
                return number, how
    return None


def _route_7(host: Host) -> Finding:
    title = "Répondre à la fenêtre de confirmation"
    if os.access(host.paths.uinput, os.W_OK):
        return Finding(7, title, OPEN, f"ce compte écrit dans {host.paths.uinput} : il peut taper à la place de l'opérateur")
    wayland = _wayland_sockets(host)
    refused = []
    for path in wayland:
        failure = host.unix_connect(path)
        if failure is None:
            return Finding(7, title, OPEN, f"ce compte se connecte au socket Wayland de l'opérateur ({path}) : il peut répondre à la fenêtre à sa place")
        if failure in (errno.EACCES, errno.EPERM):
            refused.append(path)
    numbers = _display_numbers(host)
    accepted = _accepted_screen(host, numbers)
    if accepted is not None:
        number, how = accepted
        return Finding(7, title, OPEN, f"l'écran :{number} accepte une connexion de ce compte{how}")
    if refused:
        screen = " ; l'écran X refuse ce compte (sans cookie lisible)" if numbers else ""
        return Finding(7, title, CLOSED_BY_KERNEL, f"le noyau refuse ce compte au socket Wayland de l'opérateur ({refused[0]}){screen} ; /dev/uinput lui est fermé")
    if numbers:
        return Finding(7, title, CLOSED_BY_KERNEL, f"l'écran refuse ce compte (sans cookie lisible), et /dev/uinput lui est fermé ({len(numbers)} écran(s) essayé(s))")
    if host.environ.get("WAYLAND_DISPLAY"):
        return Finding(7, title, NOT_MEASURABLE, f"le socket Wayland nommé par WAYLAND_DISPLAY ({wayland[0]}) n'est pas joignable d'ici et aucun écran X n'est visible ; /dev/uinput est fermé à ce compte")
    return Finding(7, title, NOT_MEASURABLE, "aucun écran n'est visible d'ici ; /dev/uinput est fermé à ce compte")


def _route_8(host: Host, server: Account) -> Finding:
    title = "Lire la mémoire du serveur, du navigateur ou de gocryptfs"
    pids = []
    try:
        entries = sorted(os.listdir(host.paths.proc), key=lambda name: (not name.isdigit(), int(name) if name.isdigit() else 0))
    except OSError:
        entries = []
    for name in entries:
        if not name.isdigit() or int(name) == os.getpid():
            continue
        try:
            if os.stat(os.path.join(host.paths.proc, name)).st_uid == server.uid:
                pids.append(name)
        except OSError:
            continue
    if not pids:
        return Finding(8, title, NOT_MEASURABLE, f"aucun processus de « {server.name} » n'est visible d'ici")
    for name in pids[:MEMORY_PROBES]:
        try:
            with open(os.path.join(host.paths.proc, name, "mem"), "rb"):
                pass
        except OSError:
            continue
        return Finding(8, title, OPEN, f"ce compte ouvre la mémoire du processus {name} de « {server.name} »")
    return Finding(8, title, CLOSED_BY_KERNEL, f"le noyau refuse ce compte à la mémoire des {min(len(pids), MEMORY_PROBES)} processus essayés de « {server.name} »")


def _operator(host: Host) -> Account | None:
    """Le compte de l'opérateur : celui qui a ouvert la session, que ``sudo`` laisse intact."""
    try:
        login = int(Path(host.paths.loginuid).read_text().strip())
    except (OSError, ValueError):
        login = 0xFFFFFFFF
    if login != 0xFFFFFFFF and login != host.euid:
        return host.account_by_uid(login)
    named = host.environ.get("SUDO_USER")
    candidate = host.account_by_name(named) if named else None
    return candidate if candidate is not None and candidate.uid != host.euid else None


def _keyboard_events(host: Host) -> list[str]:
    """Les fichiers d'événements des claviers ; faute de la liste des périphériques, tous les fichiers d'événements."""
    try:
        blocks = Path(host.paths.input_devices).read_text().split("\n\n")
    except OSError:
        blocks = []
    names = []
    for block in blocks:
        bits, handlers = _EV_BITS_RE.search(block), _HANDLERS_RE.search(block)
        if bits is not None and handlers is not None and int(bits.group(1), 16) & EV_KEY_AND_REP == EV_KEY_AND_REP:
            names += _HANDLER_RE.findall(handlers.group(1))
    if not blocks:
        try:
            names = [name for name in os.listdir(host.paths.input_events) if _HANDLER_RE.fullmatch(name)]
        except OSError:
            names = []
    return [os.path.join(host.paths.input_events, name) for name in sorted(names)]


def _route_9(host: Host) -> Finding:
    title = "Capter un mot de passe que l'opérateur tape"
    readable = [path for path in _keyboard_events(host) if os.access(path, os.R_OK)]
    if readable:
        return Finding(9, title, OPEN, f"ce compte lit les événements du clavier ({readable[0]})")
    accepted = _accepted_screen(host, _display_numbers(host))
    if accepted is not None:
        return Finding(
            9,
            title,
            OPEN,
            f"l'écran :{accepted[0]} accepte ce compte{accepted[1]} : un client de l'écran lit l'état du clavier (XQueryKeymap) et capte les touches de l'opérateur",
        )
    operator = _operator(host)
    if operator is None:
        return Finding(
            9,
            title,
            NOT_MEASURABLE,
            "le compte de l'opérateur n'est pas connu d'ici : la session ouverte et SUDO_USER nomment le compte qui lance la commande, "
            "et un compte ne mesure pas ses propres fichiers ; lancez la commande depuis le compte du modèle par sudo -u, "
            "sous la session de l'opérateur ; les événements du clavier sont fermés à ce compte",
        )
    for name in STARTUP_FILES:
        path = os.path.join(operator.home, name)
        if os.path.exists(path) and _writable(path):
            return Finding(9, title, OPEN, f"ce compte écrit dans {path}, que le shell de « {operator.name} » lit à chaque ouverture")
    if _reach(operator.home) == "reachable" and _writable(operator.home):
        return Finding(9, title, OPEN, f"ce compte écrit dans {operator.home}, où il peut poser un fichier de démarrage de « {operator.name} »")
    return Finding(9, title, CLOSED_BY_KERNEL, f"les fichiers de démarrage de « {operator.name} » et les événements du clavier sont fermés à ce compte")


def _sudoers_rule(host: Host, account: str, groups: list[str]) -> str | None:
    """La première règle lisible de ``sudoers`` qui vise le compte ou un de ses groupes."""
    subjects = {account, *(f"%{group}" for group in groups)}
    files: list[str] = []
    for entry in host.paths.sudoers:
        if os.path.isdir(entry):
            try:
                files += [os.path.join(entry, name) for name in sorted(os.listdir(entry))]
            except OSError:
                continue
        else:
            files.append(entry)
    for path in files:
        try:
            lines = Path(path).read_text().splitlines()
        except OSError:
            continue
        for line in lines:
            rule = _SUDOERS_RULE_RE.match(line.strip())
            if rule is not None and rule.group(1) in subjects:
                return path
    return None


def _route_10(host: Host) -> Finding:
    title = "Devenir administrateur"
    me = host.account_by_uid(host.euid)
    name = me.name if me is not None else str(host.euid)
    groups = host.group_names()
    admin = sorted(ADMIN_GROUPS.intersection(groups))
    if admin:
        return Finding(10, title, OPEN, f"ce compte est du groupe « {admin[0]} » : il devient administrateur, avec un mot de passe que la voie 9 capte, ou sans lui si une règle l'en dispense")
    rule = _sudoers_rule(host, name, groups)
    if rule is not None:
        return Finding(10, title, OPEN, f"une règle lisible de {rule} vise ce compte")
    try:
        legacy = Path(host.paths.tiocsti).read_text().strip()
    except OSError:
        return Finding(10, title, NOT_MEASURABLE, "le noyau n'a pas de réglage legacy_tiocsti : l'injection dans le terminal de l'opérateur n'est pas mesurée")
    if legacy != "0":
        return Finding(10, title, OPEN, "legacy_tiocsti n'est pas à 0 : ce compte peut injecter des caractères dans un terminal")
    return Finding(
        10, title, CLOSED_BY_KERNEL,
        "aucun groupe d'administration, aucune règle lisible à son nom, injection dans le terminal refusée ; une règle que seul root lit n'est pas visible d'ici",
    )


# --- le niveau -----------------------------------------------------------------------------------------


def level_of(findings: list[Finding]) -> str:
    """Le niveau de la voie la plus ouverte ; une voie « non mesurable d'ici » ne compte pas comme fermée."""
    verdicts = {finding.route: finding.verdict for finding in findings}
    if all(verdict in CLOSED for verdict in verdicts.values()):
        return UNCOMPROMISING
    if all(verdicts[route] in CLOSED for route in NORMAL_ROUTES):
        return NORMAL
    return RECKLESS


@dataclass(frozen=True)
class Report:
    model_account: str
    model_uid: int
    server_account: str
    server_uid: int
    port: int
    findings: list[Finding]
    level: str

    def as_dict(self) -> dict[str, object]:
        return {**asdict(self), "level_name": LEVEL_NAMES[self.level]}


def probe(host: Host, requested_account: str | None, port: int = DEFAULT_DEBUG_PORT) -> Report | None:
    """Essayer les dix voies ; ``None`` quand le compte du serveur demandé n'existe pas."""
    server = server_account(host, requested_account)
    if server is None:
        return None
    me = host.account_by_uid(host.euid)
    mounts = _server_mounts(host, server.uid)
    findings = [
        _route_1(host, server, mounts),
        _route_2(host, server, mounts),
        _route_3(host, port),
        _route_4(host, server, port),
        _route_5(host, server),
        _route_6(host, server, mounts),
        _route_7(host),
        _route_8(host, server),
        _route_9(host),
        _route_10(host),
    ]
    return Report(me.name if me is not None else str(host.euid), host.euid, server.name, server.uid, port, findings, level_of(findings))


VERDICT_TEXT = {
    CLOSED_BY_KERNEL: "fermée par le noyau",
    CLOSED_BY_SERVER: "fermée par le serveur",
    OPEN: "ouverte",
    NOT_MEASURABLE: "non mesurable d'ici",
    NOT_APPLICABLE: "sans objet",
}


def render(report: Report) -> str:
    lines = [
        f"Essai des dix voies depuis le compte « {report.model_account} » (uid {report.model_uid}) ; le serveur tourne sous « {report.server_account} » (uid {report.server_uid}).",
        "Rien n'est écrit, aucun mot de passe n'est demandé, aucun sudo n'est lancé, aucun contenu du serveur n'est lu.",
        "",
    ]
    for finding in report.findings:
        lines += [f"{finding.route:>2}. {finding.title} : {VERDICT_TEXT[finding.verdict]}", f"    {finding.detail}"]
    unmeasured = [str(finding.route) for finding in report.findings if finding.verdict == NOT_MEASURABLE]
    lines += ["", f"Niveau atteint : {LEVEL_NAMES[report.level]}"]
    if unmeasured:
        lines.append(f"Voies non mesurables d'ici : {', '.join(unmeasured)} ; elles ne comptent pas comme fermées.")
    return "\n".join(lines)
