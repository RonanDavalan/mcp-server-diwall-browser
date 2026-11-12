"""Commande d'opérateur : créer un fichier d'identifiants dont le mot de passe est généré, sans jamais le montrer.

Pourquoi ce module existe :
    Créer un compte sur un site exige un mot de passe que le modèle ne doit pas voir. Le taper, c'est le faire passer par la
    session et par le fournisseur ; le faire écrire par un script à la main, c'est le laisser dans un historique. Cette commande
    le génère dans son processus, l'écrit dans le fichier d'identifiants que le serveur lira tel quel, et ne l'affiche nulle part.
"""

from __future__ import annotations

import argparse
import json
import secrets
import string
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import NoReturn, TextIO

from . import credentials, hardening, operator_profile
from .mount import MountChecker, Volume
from .origin import OriginError, parse_origin
from .output import ToolError, redact_text, register_secret

PASSWORD_LENGTH = 32
PASSWORD_ALPHABET = string.ascii_letters + string.digits
USERNAME_LIMIT = 256

USAGE = """\
usage: mcp-server-diwall-browser-credential-create --name NAME --origin ORIGIN [--origin ORIGIN ...]
                                                   --username VALUE --generate-password

Creates a credential file in the open encrypted directory: the origin(s) it is bound to, the user name,
and a password generated in this process and never displayed. Refuses a name already taken. Opens no connection.

  --name NAME          file name: [a-z0-9][a-z0-9._-]{0,63}
  --origin ORIGIN      exact origin, e.g. https://example.invalid (repeat for several)
  --username VALUE     the user name of the account
  --generate-password  generate the password (required: no password is ever given on the command line)
  --help               this text

Prints created: NAME on success (exit 0), error: <code> on refusal (exit 1).
"""


@dataclass(frozen=True)
class Dependencies:
    """Ce que la commande lit de son environnement ; les tests lui en donnent d'autres."""

    load_profile: Callable[[], operator_profile.Profile]
    mount_checker: MountChecker


def production_dependencies() -> Dependencies:
    return Dependencies(load_profile=operator_profile.load_profile, mount_checker=MountChecker())


class CreateRefused(Exception):
    """Un refus prévu ; ``code`` est le mot stable imprimé après ``error:``."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        # Le message d'argparse répète ce qui a été tapé : seul le mot sort.
        raise CreateRefused("invalid_arguments")


def _parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="credential_create", add_help=False, allow_abbrev=False)
    parser.add_argument("--name")
    parser.add_argument("--origin", action="append", default=[])
    parser.add_argument("--username")
    parser.add_argument("--generate-password", action="store_true")
    parser.add_argument("--help", action="store_true")
    return parser


def generate_password() -> str:
    return "".join(secrets.choice(PASSWORD_ALPHABET) for _ in range(PASSWORD_LENGTH))


def _origins(texts: Sequence[str]) -> list[str]:
    if not texts:
        raise CreateRefused("invalid_arguments")
    found: list[str] = []
    for text in texts:
        try:
            origin = parse_origin(text)
        except OriginError:
            raise CreateRefused("invalid_origin") from None
        # L'origine exacte : un chemin, un joker ou une majuscule ne sont pas une origine de liaison.
        if origin.canonical != text:
            raise CreateRefused("invalid_origin")
        if origin.canonical not in found:
            found.append(origin.canonical)
    return found


def _username(value: str | None) -> str:
    if value is None or not 1 <= len(value) <= USERNAME_LIMIT or any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise CreateRefused("invalid_username")
    return value


def _create(argv: Sequence[str], dependencies: Dependencies) -> str:
    options = _parser().parse_args(list(argv))
    if options.name is None or options.username is None:
        raise CreateRefused("invalid_arguments")
    if not options.generate_password:
        raise CreateRefused("generate_password_required")
    if not credentials.valid_name(options.name):
        raise CreateRefused("invalid_name")
    origins = _origins(options.origin)
    username = _username(options.username)
    profile = dependencies.load_profile()
    volume = Volume(dependencies.mount_checker, profile.secrets_dir, profile.secrets_crypt_dir)
    volume.require_mounted()
    password = generate_password()
    register_secret(password)
    basename = f"{options.name}.json"
    raw = (json.dumps({"allowed_origins": origins, "username": username, "password": password}, indent=2) + "\n").encode("utf-8")
    credentials.validate(basename, raw)
    volume.ensure_dir(credentials.CREDENTIALS_DIR)
    try:
        volume.publish_new(credentials.CREDENTIALS_DIR, basename, data=raw)
    except FileExistsError:
        raise CreateRefused("name_taken") from None
    del password, raw
    return options.name


def _emit(stream: TextIO, text: str) -> None:
    stream.write(redact_text(text) + "\n")
    stream.flush()


def run(argv: Sequence[str], dependencies: Dependencies, stdout: TextIO, stderr: TextIO) -> int:
    """Créer le fichier ; 0 et ``created: NOM`` en cas de succès, 1 et ``error: <code>`` en cas de refus."""
    try:
        # Avant que le mot de passe existe : un plantage ne doit laisser aucun fichier core.
        hardening.disable_core_dumps()
        if "--help" in argv:
            _emit(stdout, USAGE.rstrip("\n"))
            return 0
        name = _create(argv, dependencies)
    except CreateRefused as refused:
        _emit(stderr, f"error: {refused.code}")
        return 1
    except ToolError as refused:
        _emit(stderr, f"error: {refused.code}")
        return 1
    except Exception:  # noqa: BLE001 - rien d'un échec imprévu ne doit atteindre la sortie
        _emit(stderr, "error: internal_error")
        return 1
    _emit(stdout, f"created: {name}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    hardening.restrict_umask()
    return run(sys.argv[1:] if argv is None else argv, production_dependencies(), sys.stdout, sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
