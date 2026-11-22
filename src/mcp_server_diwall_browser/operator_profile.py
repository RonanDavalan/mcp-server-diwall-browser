"""Lire le profil de l'opérateur, la seule configuration du serveur.

Pourquoi ce module existe :
    Quels sites sont autorisés, où vit le volume chiffré et jusqu'où le modèle peut aller sont des
    décisions de l'opérateur. Elles doivent être lues dans un seul fichier, par un seul module,
    strictement : une faute de frappe ou une clé inattendue est refusée plutôt qu'ignorée en silence,
    et rien des actions irréversibles ne peut être configuré du tout.
"""

from __future__ import annotations

import errno
import json
import os
import stat
import tempfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, Literal, NoReturn, get_args

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr, StringConstraints, ValidationError, field_validator, model_validator

from .mount import SETUP_COMMAND
from .origin import Origin, OriginEntry, OriginError, parse_origin, parse_origin_pattern
from .output import ToolError, bounded_text
from .version import server_version

ENV_VAR = "MCP_DIWALL_BROWSER_PROFILE"
PROFILE_DIR_NAME = "mcp-server-diwall-browser"
PROFILE_FILE_NAME = "profile.json"
ORIGIN_POLICIES = ("strict", "discovery", "open")
DEFAULT_ORIGIN_POLICY = "strict"
MAX_PROFILE_BYTES = 256 * 1024
MAX_PATH_LENGTH = 4096
DEPOSIT_DIR_NAME = "depot"
# Les répertoires que le serveur écrit lui-même : un fichier de l'un d'eux ne doit jamais pouvoir partir par ``upload_file``
# (les identifiants, le journal, les preuves, les téléchargements de pages, le profil du navigateur).
SERVER_DIR_NAMES = ("credentials", "journal", "evidence", "downloads", "run", "browser-profile")
MAX_WAIT_S = 86400
MAX_NOTIFY_ARGUMENTS = 16
MAX_PERMISSION_RULES = 50
# Les six modes, du plus fermé au plus ouvert, et les sept catégories de gestes que l'opérateur règle ; ce que chaque mode
# décide pour chaque catégorie est dit à un seul endroit, ``permissions.MODE_TABLE``.
PermissionMode = Literal["read_only", "manual", "accept_submits", "session", "dont_ask", "bypass"]
PermissionCategory = Literal["edit", "submit", "dialog", "upload", "payment", "deletion", "secret_change"]
PERMISSION_MODES: tuple[str, ...] = get_args(PermissionMode)
PERMISSION_CATEGORIES: tuple[str, ...] = get_args(PermissionCategory)
ALL_ORIGINS = "*"
# Au-delà, une chaîne de liens est refusée : le noyau n'en suit pas davantage (ELOOP).
MAX_LINK_HOPS = 40
REDLIST_KEYS = frozenset(
    {"payment", "deletion", "delete", "secret_rotation", "rotate_secret", "red_list", "redlist"}
)


def _absolute_path(value: str) -> str:
    if len(value) > MAX_PATH_LENGTH:
        raise ValueError("path_too_long")
    if "\x00" in value:
        raise ValueError("path_invalid")
    if value.startswith("~") or not os.path.isabs(value):
        raise ValueError("path_not_absolute")
    return value


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class Declarations(_Strict):
    local_model_client: StrictBool = False
    client_does_not_auto_confirm: StrictBool = False


class BrowserSettings(_Strict):
    family: Literal["chrome", "chromium", "brave", "opera"]
    profile_dir: StrictStr
    debug_port: StrictInt = Field(default=9222, ge=1024, le=65535)

    @field_validator("profile_dir")
    @classmethod
    def _path(cls, value: str) -> str:
        return _absolute_path(value)


class Limits(_Strict):
    # 0 pour max_actions_per_session et max_pages_per_session : aucun plafond, le disjoncteur contre une boucle est retiré par l'opérateur.
    min_action_delay_ms: StrictInt = Field(default=250, ge=0, le=60000)
    max_actions_per_session: StrictInt = Field(default=1000, ge=0, le=100000)
    max_pages_per_session: StrictInt = Field(default=200, ge=0, le=100000)
    max_unprompted_per_hour: StrictInt = Field(default=30, ge=1, le=100000)
    max_text_chars: StrictInt = Field(default=20000, ge=1000, le=2000000)
    download_max_bytes: StrictInt = Field(default=104857600, ge=1048576, le=10737418240)


def _as_tuple(value: Any, reason: str) -> Any:
    # Le JSON n'a pas de n-uplet : la liste écrite par l'opérateur en devient un, rien d'autre.
    if not isinstance(value, list):
        raise ValueError(reason)
    return tuple(value)


class PermissionRule(_Strict):
    """Une règle de ``permissions.rules`` : des origines, puis un mode et des listes de catégories (``allow``, ``ask``,
    ``ask_once``, ``deny``) qui ne valent que pour ces origines."""

    origins: tuple[StrictStr, ...] = Field(default=(), validate_default=True)
    mode: PermissionMode | None = None
    allow: tuple[PermissionCategory, ...] = ()
    ask: tuple[PermissionCategory, ...] = ()
    ask_once: tuple[PermissionCategory, ...] = ()
    deny: tuple[PermissionCategory, ...] = ()

    @field_validator("origins", "allow", "ask", "ask_once", "deny", mode="before")
    @classmethod
    def _lists(cls, value: Any, info: Any) -> Any:
        return _as_tuple(value, f"{info.field_name}_not_a_list")

    @field_validator("mode", mode="before")
    @classmethod
    def _mode_written(cls, value: Any) -> Any:
        if value is None:
            raise ValueError("mode_null")
        return value

    @field_validator("origins")
    @classmethod
    def _origins(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if not value:
            raise ValueError("origins_empty")
        for text in value:
            if text == ALL_ORIGINS:
                continue
            try:
                parse_origin_pattern(text)
            except OriginError:
                raise ValueError("bad_origin") from None
        return value

    @model_validator(mode="after")
    def _does_something(self) -> PermissionRule:
        if self.mode is None and not (self.allow or self.ask or self.ask_once or self.deny):
            raise ValueError("rule_empty")
        return self


class Permissions(_Strict):
    """Ce que l'opérateur règle de la fenêtre et des gestes : le mode, les règles par site, l'attente de la fenêtre
    (0, sans échéance) et l'alerte lancée à son ouverture."""

    mode: PermissionMode = "manual"
    rules: tuple[PermissionRule, ...] = Field(default=(), max_length=MAX_PERMISSION_RULES)
    wait_s: StrictInt = Field(default=0, ge=0, le=MAX_WAIT_S)
    notify_command: tuple[StrictStr, ...] = ()

    @field_validator("rules", mode="before")
    @classmethod
    def _rules_list(cls, value: Any) -> Any:
        return _as_tuple(value, "rules_not_a_list")

    @field_validator("notify_command", mode="before")
    @classmethod
    def _list(cls, value: Any) -> Any:
        return _as_tuple(value, "notify_command_not_a_list")

    @field_validator("notify_command")
    @classmethod
    def _command(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if not value:
            # Une liste vide est le défaut écrit en toutes lettres (l'exemple du guide) : aucune alerte.
            return value
        if len(value) > MAX_NOTIFY_ARGUMENTS:
            raise ValueError("notify_command_length")
        for argument in value:
            if len(argument) > MAX_PATH_LENGTH or "\x00" in argument:
                raise ValueError("notify_command_argument")
        _absolute_path(value[0])
        return value


Label = Annotated[str, StringConstraints(strict=True, pattern=r"^[a-z0-9-]{1,24}$")]


class _ProfileModel(_Strict):
    schema_version: StrictInt
    secrets_dir: StrictStr
    secrets_crypt_dir: StrictStr | None = None
    allowed_origins: list[StrictStr] = Field(max_length=200)
    confirm_each_change: list[StrictStr] = Field(default_factory=list)
    local_model_origins: list[StrictStr] = Field(default_factory=list)
    declarations: Declarations = Field(default_factory=Declarations)
    browser: BrowserSettings
    limits: Limits = Field(default_factory=Limits)
    origin_policy: Literal["strict", "discovery", "open"] = DEFAULT_ORIGIN_POLICY
    upload_dir: StrictStr | None = None
    label: Label | None = None
    permissions: Permissions = Field(default_factory=Permissions)

    @field_validator("label", mode="before")
    @classmethod
    def _label_written(cls, value: Any) -> Any:
        if value is None:
            raise ValueError("label_null")
        return value

    @field_validator("schema_version")
    @classmethod
    def _version(cls, value: int) -> int:
        if value != 1:
            raise ValueError("unsupported_schema_version")
        return value

    @field_validator("secrets_dir", "secrets_crypt_dir", "upload_dir")
    @classmethod
    def _paths(cls, value: str | None) -> str | None:
        return None if value is None else _absolute_path(value)


@dataclass(frozen=True)
class Profile:
    source: Path
    schema_version: int
    secrets_dir: Path
    secrets_crypt_dir: Path | None
    allowed_origins: tuple[OriginEntry, ...]
    confirm_each_change: tuple[OriginEntry, ...]
    local_model_origins: tuple[Origin, ...]
    declarations: Declarations
    browser: BrowserSettings
    limits: Limits
    origin_policy: str = DEFAULT_ORIGIN_POLICY
    upload_dir: Path | None = None
    label: str | None = None
    permissions: Permissions = Permissions()

    @property
    def deposit_dir(self) -> Path:
        """Le dépôt de fichiers de ``upload_file`` : la clé du profil, ou le dossier ``depot`` du projet dans le volume."""
        return self.upload_dir if self.upload_dir is not None else self.secrets_dir / PROFILE_DIR_NAME / DEPOSIT_DIR_NAME


@dataclass(frozen=True)
class EnvironmentDirs:
    """Les répertoires que l'environnement du processus nomme, où les navigateurs gardent leurs données par défaut."""

    home: str
    config_home: str | None


def environment_dirs(environ: Mapping[str, str] | None = None) -> EnvironmentDirs:
    """Lu dans l'environnement dans ce module seulement : aucun autre module ne le regarde."""
    env = os.environ if environ is None else environ
    return EnvironmentDirs(
        home=env.get("HOME") or os.path.expanduser("~"),
        config_home=env.get("XDG_CONFIG_HOME") or None,
    )


def standard_profile_path(environ: Mapping[str, str] | None = None) -> Path:
    env = os.environ if environ is None else environ
    config_home = env.get("XDG_CONFIG_HOME", "")
    if not config_home or not os.path.isabs(config_home):
        home = env.get("HOME") or os.path.expanduser("~")
        config_home = os.path.join(home, ".config")
    return Path(config_home, PROFILE_DIR_NAME, PROFILE_FILE_NAME)


def load_profile(environ: Mapping[str, str] | None = None, *, euid: int | None = None) -> Profile:
    """Localiser, contrôler et valider le profil ; relu à chaque appel.

    Ordre : les droits du fichier et de son répertoire (propriétaire, mode 600, répertoire 700) sont
    contrôlés sur le descripteur ouvert avant qu'un seul octet soit lu, si bien que le contenu d'un
    fichier que d'autres peuvent écrire n'est jamais lu ; puis les clés qui configureraient la liste
    rouge ; puis le schéma.
    """
    env = os.environ if environ is None else environ
    standard = standard_profile_path(env)
    designated = env.get(ENV_VAR, "")
    if designated:
        if not os.path.isabs(designated):
            _invalid(f"la variable {ENV_VAR} doit désigner un chemin absolu", "env_path_not_absolute")
        path = Path(designated)
    else:
        path = standard
    owner = os.geteuid() if euid is None else euid
    data = _read_json(path, standard, owner)
    _reject_redlist_keys(data)
    return _validate(data, path, standard, owner)


def add_allowed_origin(profile: Profile, origin: Origin, *, euid: int | None = None) -> bool:
    """Ajouter une origine exacte à la fin de ``allowed_origins``, dans le fichier d'où ce profil a été lu ; faux quand elle y était déjà.

    C'est la seule écriture de cette liste, et elle n'est appelée que par la réponse de l'opérateur à la fenêtre de ``discovery``
    et par la commande ``allow`` de l'assistant, qu'il tape dans un terminal : aucun outil du modèle n'y mène. Le fichier est relu avec les contrôles de droits de
    ``load_profile``, le résultat est validé par le schéma avant d'être écrit, puis écrit dans un fichier voisin en
    mode 600 et mis en place par un remplacement atomique : un échec laisse l'ancien profil entier.
    """
    standard = standard_profile_path()
    data = _read_json(profile.source, standard, os.geteuid() if euid is None else euid)
    _reject_redlist_keys(data)
    if not isinstance(data, dict) or not isinstance(data.get("allowed_origins"), list):
        _invalid("le profil doit porter une liste allowed_origins", "schema")
    if origin.canonical in data["allowed_origins"]:
        return False
    updated = {**data, "allowed_origins": [*data["allowed_origins"], origin.canonical]}
    _validate(updated, profile.source, standard)
    real = Path(os.path.realpath(profile.source))
    fd, temporary = tempfile.mkstemp(prefix=".profile-", suffix=".tmp", dir=real.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(updated, indent=2, ensure_ascii=False) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, real)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise
    _sync_directory(real.parent)
    return True


def _sync_directory(directory: Path) -> None:
    descriptor = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _how_to_provide(standard: Path) -> str:
    return (
        f"le fournir dans le fichier {standard} (mode 600, répertoire 700) "
        f"ou désigner un fichier par la variable d'environnement {ENV_VAR} (chemin absolu)"
    )


def _read_json(path: Path, standard: Path, euid: int) -> Any:
    try:
        real = Path(os.path.realpath(path))
        fd = os.open(real, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
    except FileNotFoundError:
        raise ToolError(
            "not_configured",
            f"profil de l'opérateur introuvable{'' if path == standard else f' ({path})'} : "
            f"{_how_to_provide(standard)}",
            extra_server={"missing": "profile"},
        ) from None
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            _invalid(f"le profil {path} n'est pas un fichier ordinaire", "permissions")
        raise
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            _invalid(f"le profil {real} n'est pas un fichier ordinaire", "permissions")
        if info.st_uid != euid:
            _invalid(f"le profil {real} doit appartenir à l'utilisateur du serveur", "permissions")
        if info.st_mode & 0o077:
            _invalid(f"le profil {real} est lisible par d'autres : corriger avec : chmod 600 {real}", "permissions")
        parent = real.parent
        parent_info = os.stat(parent)
        if parent_info.st_uid != euid or parent_info.st_mode & 0o077:
            _invalid(
                f"le répertoire du profil {parent} n'est pas privé : corriger avec : chmod 700 {parent}",
                "permissions",
            )
        raw = os.read(fd, MAX_PROFILE_BYTES + 1)
    finally:
        os.close(fd)
    if len(raw) > MAX_PROFILE_BYTES:
        _invalid("le profil est trop volumineux", "too_large")
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=_no_duplicates)
    except (UnicodeDecodeError, ValueError):
        _invalid("le profil n'est pas un document JSON valide (clés en double comprises)", "not_json")


def _no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def _reject_redlist_keys(data: Any) -> None:
    """Refuser toute clé qui ressemblerait à un réglage de la liste rouge.

    La liste rouge est fixée dans le code ; un profil qui essaie de la configurer montre un
    malentendu que l'opérateur doit entendre, pas une faute de frappe.
    """
    stack = [data]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            for key, value in item.items():
                if isinstance(key, str) and key.lower() in REDLIST_KEYS:
                    raise ToolError(
                        "redlist_in_profile",
                        f"le profil contient la clé « {key} » : la liste rouge n'est pas configurable, "
                        "retirer cette clé",
                    )
                stack.append(value)
        elif isinstance(item, list):
            stack.extend(item)


def _validate(data: Any, path: Path, standard: Path, euid: int | None = None) -> Profile:
    if not isinstance(data, dict):
        _invalid("le profil doit être un objet JSON", "not_object")
    try:
        model = _ProfileModel.model_validate(data)
    except ValidationError as exc:
        _raise_from_validation(exc, standard)
    if model.permissions.notify_command:
        problem = _safe_program(Path(model.permissions.notify_command[0]), os.geteuid() if euid is None else euid)
        if problem is not None:
            _invalid(
                "profil refusé : permissions.notify_command[0] doit être un programme existant, à vous ou au système, "
                "que ni le groupe ni les autres ne peuvent modifier, dans un répertoire qu'eux non plus ne peuvent modifier",
                problem,
            )
    return Profile(
        source=path,
        schema_version=model.schema_version,
        secrets_dir=Path(model.secrets_dir),
        secrets_crypt_dir=None if model.secrets_crypt_dir is None else Path(model.secrets_crypt_dir),
        allowed_origins=_origins(model.allowed_origins, "allowed_origins", parse_origin_pattern),
        confirm_each_change=_origins(model.confirm_each_change, "confirm_each_change", parse_origin_pattern),
        local_model_origins=_origins(model.local_model_origins, "local_model_origins", parse_origin),
        declarations=model.declarations,
        browser=model.browser,
        limits=model.limits,
        origin_policy=model.origin_policy,
        upload_dir=_deposit(Path(model.secrets_dir), model.upload_dir),
        label=model.label,
        permissions=model.permissions,
    )


def _safe_program(program: Path, euid: int) -> str | None:
    """``None`` quand le programme d'alerte ne peut être remplacé que par le compte du serveur ou par le système.

    Le programme est lancé à chaque fenêtre avec l'environnement du serveur : un fichier, ou un répertoire, que le groupe
    ou les autres peuvent écrire laisserait un autre compte décider de ce qui tourne sous celui du serveur.
    """
    # Chaque lien de la chaîne se remplace par quiconque écrit son répertoire : chaque maillon est vérifié chez lui.
    current = program
    try:
        for _ in range(MAX_LINK_HOPS):
            parent = os.stat(current.parent)
            if parent.st_uid not in (euid, 0) or parent.st_mode & 0o022:
                return "notify_command_unsafe"
            if not stat.S_ISLNK(os.lstat(current).st_mode):
                break
            target = Path(os.readlink(current))
            current = target if target.is_absolute() else current.parent / target
        else:
            return "notify_command_unsafe"
        info = os.stat(current)
    except OSError:
        return "notify_command_unsafe"
    if not stat.S_ISREG(info.st_mode) or not info.st_mode & stat.S_IXUSR:
        return "notify_command_unsafe"
    if info.st_uid not in (euid, 0) or info.st_mode & 0o022:
        return "notify_command_unsafe"
    return None


def _deposit(secrets_dir: Path, value: str | None) -> Path:
    """Le dépôt de fichiers, liens résolus : sous le volume, hors des répertoires que le serveur écrit lui-même."""
    root = Path(os.path.realpath(secrets_dir))
    real = root / PROFILE_DIR_NAME / DEPOSIT_DIR_NAME if value is None else Path(os.path.realpath(value))
    if real != root and root not in real.parents:
        _invalid("profil refusé : upload_dir doit se trouver dans le volume chiffré (secrets_dir), liens résolus", "upload_dir_outside_volume")
    for name in SERVER_DIR_NAMES:
        reserved = root / PROFILE_DIR_NAME / name
        if real == reserved or reserved in real.parents:
            _invalid(f"profil refusé : upload_dir ne peut pas être le répertoire « {name} » du serveur ni l'un de ses sous-répertoires", "upload_dir_reserved")
    return real


def _origins[T](texts: list[str], key: str, parse: Callable[[str], T]) -> tuple[T, ...]:
    """Analyser une liste d'origines. Seules ``allowed_origins`` et ``confirm_each_change`` admettent un joker de
    sous-domaine : ``local_model_origins`` désigne des origines exactes."""
    parsed = []
    for index, text in enumerate(texts):
        try:
            parsed.append(parse(text))
        except OriginError as error:
            _invalid(f"profil refusé : {key}[{index}] ({error.reason})", "bad_origin")
    return tuple(parsed)


def _raise_from_validation(exc: ValidationError, standard: Path) -> NoReturn:
    # Le texte pydantic par défaut cite les valeurs d'entrée ; seuls les emplacements et nos propres
    # mots de raison passent.
    errors = exc.errors(include_url=False, include_input=False)
    missing = [_location(e["loc"]) for e in errors if e["type"] == "missing"]
    if missing:
        raise ToolError(
            "not_configured",
            f"valeur obligatoire absente du profil : {', '.join(missing)} ; {_how_to_provide(standard)}",
            extra_server={"missing": missing},
        )
    first = errors[0]
    if first["type"] == "extra_forbidden":
        _invalid(_unknown_key_message(first["loc"]), "unknown_key")
    if first["type"] == "value_error" and "error" in first.get("ctx", {}):
        detail = str(first["ctx"]["error"])
    else:
        detail = first["type"]
    _invalid(f"profil refusé : {_location(first['loc'])} ({detail})", "schema")


def _unknown_key_message(loc: tuple[int | str, ...]) -> str:
    """Une clé que cette version ne lit pas : la clé et sa place, la version qui la refuse, la raison la plus probable (une version
    plus récente du serveur l'a écrite), les clés lues à cet endroit et la commande qui dit le schéma entier. Jamais une valeur."""
    place = bounded_text(_location(loc), 120)
    known = _keys_at(tuple(part for part in loc[:-1] if isinstance(part, str)))
    reads = f" ; clés lues ici : {', '.join(known)}" if known else ""
    return (
        f"profil refusé : {place} (clé inconnue de la version {server_version()} du serveur : elle peut venir d'une version plus récente, "
        f"mettre le serveur à jour ou retirer la clé{reads} ; {SETUP_COMMAND} check donne le schéma complet du profil)"
    )


def _model_class(annotation: Any) -> type[BaseModel] | None:
    """La classe de modèle qu'une annotation désigne, à travers ``Annotated``, ``Optional`` et les listes."""
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        return annotation
    for argument in get_args(annotation):
        found = _model_class(argument)
        if found is not None:
            return found
    return None


def _keys_at(path: tuple[str, ...]) -> list[str]:
    """Les clés que le schéma lit à l'endroit ``path`` (``()`` : le premier niveau), ou rien quand l'endroit n'est pas un objet."""
    model: type[BaseModel] | None = _ProfileModel
    for name in path:
        field = model.model_fields.get(name) if model is not None else None
        model = _model_class(field.annotation) if field is not None else None
    return list(model.model_fields) if model is not None else []


_ORIGIN_FORMS = {
    "allowed_origins": "origines exactes https://hôte[:port], ou joker de sous-domaine https://*.hôte[:port] ; 200 au plus",
    "confirm_each_change": "mêmes formes que allowed_origins",
    "local_model_origins": "origines exactes http(s)://hôte[:port], sans joker",
    "permissions.rules[].origins": "mêmes formes que allowed_origins, ou * pour tous les sites",
}


def profile_schema() -> dict[str, Any]:
    """Le schéma du profil que cette version lit, tiré des modèles qui le valident : les clés de premier niveau, celles de chaque
    bloc et de chaque règle par site, et la forme des origines. ``setup check`` le rend quand le profil ne passe pas la lecture."""
    return {
        "profile": _keys_at(()),
        "declarations": _keys_at(("declarations",)),
        "browser": _keys_at(("browser",)),
        "limits": _keys_at(("limits",)),
        "permissions": _keys_at(("permissions",)),
        "permissions.rules[]": _keys_at(("permissions", "rules")),
        "origins": dict(_ORIGIN_FORMS),
    }


def _location(loc: tuple[int | str, ...]) -> str:
    text = ""
    for part in loc:
        text += f"[{part}]" if isinstance(part, int) else (f".{part}" if text else str(part))
    return text


def _invalid(message: str, reason: str) -> NoReturn:
    raise ToolError("profile_invalid", message, extra_server={"reason": reason})
