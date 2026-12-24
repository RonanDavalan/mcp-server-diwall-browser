"""Décider si un champ de formulaire porte un secret ou des données de paiement.

Pourquoi ce module existe :
    Masquer un champ dans la perception, refuser d'y taper et armer la porte de paiement dépendent de
    la même question. Deux listes divergeraient et l'une d'elles manquerait un champ : il y a donc un
    seul prédicat et chaque appelant l'interroge.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from .confusables import fold

SENSITIVE_AUTOCOMPLETE = frozenset(
    {
        "current-password",
        "new-password",
        "one-time-code",
        "cc-number",
        "cc-csc",
        "cc-exp",
        "cc-exp-month",
        "cc-exp-year",
    }
)
CARD_AUTOCOMPLETE = frozenset({"cc-number", "cc-csc", "cc-exp", "cc-exp-month", "cc-exp-year"})

SENSITIVE_WORDS = frozenset(
    {"pass", "pwd", "mdp", "pin", "otp", "totp", "cvv", "cvc", "iban", "bic", "ssn", "nir"}
)
CARD_WORDS = frozenset({"cvv", "cvc", "iban", "bic"})

# ``bic`` désigne aussi les bénéfices industriels et commerciaux : avec l'un de ces mots, il nomme une somme, pas un
# identifiant bancaire.
AMOUNT_WORDS = frozenset(
    {"montant", "amount", "somme", "total", "prix", "price", "chiffre", "revenu", "revenue", "recette", "recettes", "tarif"}
)

SENSITIVE_SUBSTRINGS = (
    "password",
    "passwd",
    "passcode",
    "passphrase",
    "passkey",
    "motdepasse",
    "secret",
    "token",
    "jeton",
    "apikey",
    "cardnumber",
    "creditcard",
    "numerodecarte",
    "numerocarte",
    "numcarte",
    "cardno",
    "cryptogramme",
    "securitycode",
    "onetimecode",
    "verificationcode",
    "codepin",
    "codeverification",
    "codedeverification",
    "socialsecurity",
    "securitesociale",
    # Les mots des libellés, tels qu'une personne les lit devant le champ, dans les langues à lettres latines du serveur.
    "passwort", "kennwort", "contrasena", "usageunique", "onetimepass", "einmalcode", "einmalpasswort", "codigodeunsolouso",
    "codeconfirmation", "codedeconfirmation", "confirmationcode", "bestatigungscode", "codigodeconfirmacion", "verifizierungscode",
    "codigodeverificacion", "coderecu", "codesecret", "numerodesecuritesociale", "sozialversicherungsnummer",
    "codedesecurite", "sicherheitscode", "codigodeseguridad", "kartennummer", "kreditkarte", "numerodetarjeta", "numerotarjeta", "prufnummer",
)
CARD_SUBSTRINGS = (
    "cardnumber",
    "creditcard",
    "numerodecarte",
    "numerocarte",
    "numcarte",
    "cardno",
    "cryptogramme",
    "kartennummer", "kreditkarte", "numerodetarjeta", "numerotarjeta", "prufnummer",
)
# Le « code de sécurité » est celui d'une carte ou celui qu'un site envoie pour se connecter : il compte pour une carte, sauf quand
# le champ dit lui-même que le code a été reçu, ou en attend plus de chiffres qu'une carte n'en porte.
SECURITY_CODE_SUBSTRINGS = ("securitycode", "codedesecurite", "sicherheitscode", "codigodeseguridad")
CJK_SECURITY_CODE_SUBSTRINGS = ("安全码", "安全碼")
RECEIVED_WORDS = frozenset(
    {"sms", "otp", "totp", "mail", "email", "sent", "received", "recu", "envoye", "erhalten", "gesendet", "recibido", "enviado", "correo"}
)
CJK_RECEIVED_SUBSTRINGS = ("短信", "简讯", "簡訊", "邮件", "郵件", "收到")
CARD_CODE_DIGITS = 4

# Ce qu'un champ dit contenir par son type ou par ``autocomplete`` : une aide qui parle d'un mot de passe dans son libellé (« nous ne
# demandons jamais votre mot de passe ») n'en fait pas un secret. ``text``, ``tel`` et ``search`` n'y sont pas : des sites y font
# saisir un code ou un mot de passe.
ORDINARY_TYPES = frozenset({"email", "url", "date", "month", "week", "time", "datetime-local"})
ORDINARY_AUTOCOMPLETE = frozenset(
    {
        "email", "username", "url", "name", "given-name", "additional-name", "family-name", "nickname", "organization",
        "organization-title", "street-address", "address-line1", "address-line2", "address-line3", "address-level1",
        "address-level2", "postal-code", "country", "country-name", "bday",
    }
)

# Le chinois s'écrit sans espaces et ne passe pas par le découpage en lettres latines : chaque expression (caractères simplifiés
# et traditionnels) se cherche comme sous-chaîne du texte plié, réduit à ses lettres et à ses chiffres.
CJK_CARD_SUBSTRINGS = ("卡号", "卡號", "银行账号", "銀行帳號", "银行账户", "銀行帳戶")
CJK_SENSITIVE_SUBSTRINGS = (
    "密码", "密碼", "口令", "验证码", "驗證碼", "动态码", "動態碼", "动态密码", "動態密碼", "密钥", "金鑰", "令牌", "权杖", "權杖",
    "身份证", "身分證", *CJK_CARD_SUBSTRINGS, *CJK_SECURITY_CODE_SUBSTRINGS,
)

_WORD_SPLIT_RE = re.compile(r"[^a-z0-9]+")

# Attribut HTML -> mot-clé de is_sensitive. Un appelant qui n'a que les attributs d'un élément les passe
# par cette table, pour que les noms que le prédicat regarde soient écrits ici et nulle part ailleurs.
ATTRIBUTE_ARGUMENTS = {
    "type": "input_type",
    "name": "name",
    "id": "element_id",
    "autocomplete": "autocomplete",
    "aria-label": "aria_label",
    "placeholder": "placeholder",
    "maxlength": "max_length",
}


@dataclass(frozen=True)
class SensitiveVerdict:
    sensitive: bool
    reason: str
    card: bool


def is_sensitive(
    *,
    tag: str | None = None,
    input_type: str | None = None,
    name: str | None = None,
    element_id: str | None = None,
    autocomplete: str | None = None,
    aria_label: str | None = None,
    placeholder: str | None = None,
    max_length: str | None = None,
    labels: Iterable[str] = (),
    role: str | None = None,
) -> SensitiveVerdict:
    """Rendre si le champ est sensible, pourquoi, et s'il s'agit d'un champ de carte.

    ``labels`` : ce que la personne lit devant le champ, son libellé et son nom accessible.

    ``tag`` et ``role`` sont acceptés pour que chaque appelant passe la même description d'un élément ;
    aucune règle n'en dépend aujourd'hui.
    """
    del tag, role
    reasons: list[str] = []
    card = False

    if (input_type or "").strip().lower() == "password":
        reasons.append("type_password")

    tokens = set((autocomplete or "").lower().split())
    if tokens & SENSITIVE_AUTOCOMPLETE:
        reasons.append("autocomplete")
    if tokens & CARD_AUTOCOMPLETE:
        card = True

    ordinary = ((input_type or "").strip().lower() in ORDINARY_TYPES or bool(tokens & ORDINARY_AUTOCOMPLETE)) and not tokens & SENSITIVE_AUTOCOMPLETE
    word_hit = False
    substring_hit = False
    security_code = False
    received = "one-time-code" in tokens or (max_length or "").isdecimal() and int(max_length or 0) > CARD_CODE_DIGITS
    for text in (name, element_id, placeholder, *(() if ordinary else (aria_label, *labels))):
        if not text:
            continue
        words, compact = _normalize(text)
        if "bic" in words and words & AMOUNT_WORDS:
            words = words - {"bic"}
        matched_words = words & SENSITIVE_WORDS
        letters = "".join(char for char in fold(text) if char.isalnum())
        matched_substrings = [s for s in SENSITIVE_SUBSTRINGS if s in compact] + [s for s in CJK_SENSITIVE_SUBSTRINGS if s in letters]
        word_hit = word_hit or bool(matched_words)
        substring_hit = substring_hit or bool(matched_substrings)
        if matched_words & CARD_WORDS or any(s in compact for s in CARD_SUBSTRINGS) or any(s in letters for s in CJK_CARD_SUBSTRINGS):
            card = True
        security_code = security_code or any(s in compact for s in SECURITY_CODE_SUBSTRINGS) or any(s in letters for s in CJK_SECURITY_CODE_SUBSTRINGS)
        received = received or bool(words & RECEIVED_WORDS) or any(s in letters for s in CJK_RECEIVED_SUBSTRINGS)
    card = card or security_code and not received
    if word_hit:
        reasons.append("name_token")
    if substring_hit:
        reasons.append("compact_substring")

    if not reasons:
        return SensitiveVerdict(sensitive=False, reason="none", card=False)
    return SensitiveVerdict(sensitive=True, reason=reasons[0], card=card)


def _split_camel_case(text: str) -> str:
    """Couper ``userPin`` en ``user Pin`` et ``APIKey`` en ``API Key``.

    Sans cela, un mot comme ``pin`` caché dans un nom en camelCase n'est jamais un mot à part, et le
    champ reste sans masque.
    """
    pieces = []
    for index, char in enumerate(text):
        if index and char.isupper():
            previous = text[index - 1]
            following = text[index + 1] if index + 1 < len(text) else ""
            if previous.islower() or previous.isdigit() or (previous.isupper() and following.islower()):
                pieces.append(" ")
        pieces.append(char)
    return "".join(pieces)


def _normalize(text: str) -> tuple[set[str], str]:
    words = [w for w in _WORD_SPLIT_RE.split(fold(_split_camel_case(text))) if w]
    return set(words), "".join(words)


_HINT_ATTRIBUTES = ("name", "autocomplete", "id", "placeholder")
_HINT_LIMIT = 80


def account_hints(attributes: Mapping[str, str]) -> tuple[str, ...]:
    """Ce que les attributs d'un champ disent de lui (``name``, ``autocomplete``, ``id``, ``placeholder``), bornés : la porte les lit pour
    savoir si le champ règle la récupération ou l'identité du compte, comme elle lit le nom que le champ montre."""
    return tuple(attributes[name][:_HINT_LIMIT] for name in _HINT_ATTRIBUTES if attributes.get(name))
