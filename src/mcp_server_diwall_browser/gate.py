"""La porte de sécurité : quelles actions exigent un humain, et à quelle vitesse le modèle peut agir.

Pourquoi ce module existe :
    Une page écrit le texte de ses boutons et peut mentir au modèle sur ce que fait un clic. Quoi
    que croie le modèle, un paiement, une suppression irréversible ou un changement de secret ne
    doit pas partir sans le consentement d'un humain ; et une page hostile ne doit pas entraîner le
    modèle dans une boucle sans fin. Les deux règles sont fixées ici, dans le code, et nulle part ailleurs.
"""

from __future__ import annotations

import math
import asyncio
import json
import re
import time
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from urllib.parse import unquote_plus
from typing import Any, Protocol

from . import bounds, i18n
from .confusables import fold
from .operator_profile import Limits
from .origin import Origin
from .output import ToolError

CATEGORIES = ("payment", "deletion", "secret_change")
INTENT_CATEGORIES = frozenset({"read", "edit", "submit", *CATEGORIES})

# Gestes que la porte regarde. Remplir un champ, choisir une option, aller à une page, défiler et
# attendre ne sont jamais verrouillés.
EVALUATED_GESTURES = frozenset({"click", "enter_key", "dialog_accept"})

# Les boîtes de dialogue par lesquelles la page pose une question : l'accepter lui répond oui, que son message
# dise ou non ce que ce oui déclenche.
QUESTION_DIALOGS = frozenset({"confirm", "prompt"})

# Expressions qui arment la porte, comparées mot à mot après normalisation, dans les quatre langues du projet (français, anglais,
# allemand, espagnol). Un faux positif ajoute une confirmation, un faux négatif laisse partir une action sans confirmation :
# la liste penche vers l'armement. Une expression d'un seul mot trop courant (« fermer », « close », « cancel ») n'y entre pas
# seule : elle y entre avec le nom de ce qu'elle ferme.
VOCABULARY: Mapping[str, tuple[str, ...]] = MappingProxyType(
    {
        "payment": (
            # français
            "payer",
            "paiement",
            "regler",
            "reglement",
            "virement",
            "valider le virement",
            "confirmer le virement",
            "effectuer un virement",
            "envoyer de l'argent",
            "transferer",
            "valider la commande",
            "confirmer la commande",
            "confirmer le paiement",
            "passer la commande",
            "finaliser la commande",
            "finaliser ma commande",
            "commander",
            "acheter",
            "finaliser l'achat",
            "valider mon panier",
            "faire un don",
            # English
            "pay",
            "pay now",
            "payment",
            "checkout",
            "place order",
            "place your order",
            "confirm order",
            "complete order",
            "complete purchase",
            "buy now",
            "purchase",
            "order now",
            "donate",
            "transfer funds",
            "transfer money",
            "confirm transfer",
            "send money",
            "send funds",
            "wire transfer",
            # Deutsch
            "bezahlen",
            "zahlen",
            "zahlung",
            "zahlungspflichtig",
            "kostenpflichtig",
            "kaufen",
            "bestellen",
            "bestellung abschließen",
            "bestellung abschliessen",
            "uberweisung",
            "uberweisen",
            "geld senden",
            "spenden",
            # español
            "pagar",
            "pago",
            "comprar",
            "transferir",
            "transferencia",
            "enviar dinero",
            "finalizar la compra",
            "realizar pedido",
            "confirmar pedido",
            "confirmar compra",
            "donar",
        ),
        "deletion": (
            # français
            "supprimer definitivement",
            "supprimer le compte",
            "supprimer",
            "effacer",
            "vider la corbeille",
            "cloturer",
            "fermer le compte",
            "fermer mon compte",
            "desactiver le compte",
            "desactiver mon compte",
            "resilier",
            # English
            "delete",
            "delete account",
            "delete permanently",
            "erase",
            "empty trash",
            "remove",
            "remove permanently",
            "trash",
            "close account",
            "close your account",
            "close my account",
            "deactivate account",
            "deactivate your account",
            "cancel subscription",
            "cancel my subscription",
            "terminate",
            # Deutsch
            "loschen",
            "entfernen",
            "konto schließen",
            "konto schliessen",
            "konto deaktivieren",
            "abo kundigen",
            "kundigen",
            # español
            "eliminar",
            "borrar",
            "cerrar la cuenta",
            "cerrar cuenta",
            "cerrar mi cuenta",
            "dar de baja",
            "cancelar la suscripcion",
            "cancelar suscripcion",
        ),
        "secret_change": (
            # français
            "changer le mot de passe",
            "modifier le mot de passe",
            "modifier mon mot de passe",
            "changer mon mot de passe",
            "mettre a jour le mot de passe",
            "mettre a jour mon mot de passe",
            "reinitialiser le mot de passe",
            "reinitialiser mon mot de passe",
            "regenerer la cle",
            "regenerer le jeton",
            "revoquer",
            "autoriser",
            "double authentification",
            "validation en deux etapes",
            "verification en deux etapes",
            "adresse e mail de recuperation",
            "changer l'adresse e-mail",
            "modifier l'adresse e-mail",
            "changer d'adresse e-mail",
            "cle api",
            "cle ssh",
            "cle de securite",
            "nouveau jeton",
            "generer un jeton",
            # English
            "change password",
            "reset password",
            "reset your password",
            "update password",
            "regenerate key",
            "regenerate api key",
            "regenerate token",
            "generate token",
            "generate new token",
            "rotate key",
            "revoke",
            "authorize",
            "allow access",
            "two factor",
            "2fa",
            "change email",
            "change email address",
            "change your email",
            "recovery email",
            "recovery phone",
            "recovery code",
            "api key",
            "ssh key",
            "security key",
            # Deutsch
            "passwort andern",
            "passwort zurucksetzen",
            "neues passwort",
            "zwei faktor",
            "e mail adresse andern",
            "wiederherstellungs e mail",
            "api schlussel",
            "ssh schlussel",
            "zugriff erlauben",
            "autorisieren",
            # español
            "cambiar contrasena",
            "cambiar la contrasena",
            "restablecer contrasena",
            "restablecer la contrasena",
            "verificacion en dos pasos",
            "cambiar el correo electronico",
            "correo de recuperacion",
            "clave de api",
            "clave api",
            "clave ssh",
            "autorizar",
        ),
    }
)


# Rôles d'un contrôle de saisie : un clic y règle une valeur, il n'envoie rien.
INPUT_ROLES = frozenset(
    {"radio", "checkbox", "switch", "combobox", "listbox", "option", "textbox", "searchbox", "slider", "spinbutton", "tab"}
)

_URL_NOISE_RE = re.compile(r"[\t\r\n]")
_URL_SCHEME_RE = re.compile(r"^([a-z][a-z0-9+.-]*):")


def is_navigation_address(href: str) -> bool:
    """Une adresse que le navigateur charge : ``http``, ``https`` ou relative, jamais un fragment ni un autre schéma.

    Un navigateur ignore les tabulations et sauts de ligne d'une adresse et les espaces de tête : ``java\\tscript:`` est
    un schéma ``javascript``.
    """
    address = _URL_NOISE_RE.sub("", href).lstrip("\x00-\x20").lower()
    if not address or address.startswith("#"):
        return False
    scheme = _URL_SCHEME_RE.match(address)
    return scheme is None or scheme.group(1) in ("http", "https")


def _query_text(href: str) -> str:
    """Les paramètres d'une adresse (clés et valeurs), sans le chemin : ``/checkout`` n'agit pas, ``/go?action=payer`` agit."""
    address = _URL_NOISE_RE.sub("", href).lstrip("\x00-\x20")
    query = address.partition("#")[0].partition("?")[2]
    return unquote_plus(query)


# Le chinois s'écrit sans espaces : une expression y est cherchée comme sous-chaîne du texte aux espaces retirés, jamais mot à mot.
# Mêmes principes que ``VOCABULARY`` : la liste penche vers l'armement (caractères simplifiés et traditionnels).
CJK_VOCABULARY: Mapping[str, tuple[str, ...]] = MappingProxyType(
    {
        "payment": (
            "支付", "付款", "付费", "付費", "结算", "結算", "结账", "結帳", "結賬", "下单", "下單", "提交订单", "提交訂單", "确认订单", "確認訂單",
            "购买", "購買", "立即订购", "立即訂購", "确认订购", "確認訂購", "续费", "續費", "充值", "儲值", "缴费", "繳費",
            "转账", "轉賬", "轉帳", "汇款", "匯款", "打赏", "打賞", "捐款", "捐赠", "捐贈",
        ),
        "deletion": (
            "删除", "刪除", "移除", "抹掉", "清空回收站", "清空垃圾箱", "清空垃圾桶", "清空废纸篓", "清空廢紙簍",
            "注销账户", "注销账号", "注銷帳戶", "注銷帳號", "销户", "銷戶", "关闭账户", "关闭账号", "關閉帳戶", "關閉帳號",
            "停用账户", "停用账号", "停用帳戶", "停用帳號", "取消订阅", "取消訂閱", "退订", "退訂", "终止", "終止",
        ),
        "secret_change": (
            "修改密码", "修改密碼", "更改密码", "更改密碼", "更换密码", "更換密碼", "更新密码", "更新密碼", "新密码", "新密碼",
            "重置密码", "重設密碼", "重置密碼",
            "两步验证", "兩步驟驗證", "两步认证", "兩步驟認證", "双重验证", "雙重驗證", "双重认证", "雙重認證", "二次验证", "二次驗證", "双因素", "雙因素",
            "api密钥", "api金鑰", "ssh密钥", "ssh金鑰", "安全密钥", "安全金鑰",
            "生成密钥", "產生金鑰", "轮换密钥", "輪替金鑰", "生成令牌", "產生權杖", "新令牌", "新權杖", "重新生成令牌", "重新產生權杖",
            "恢复邮箱", "復原電子郵件", "备用邮箱", "備用電子郵件", "恢复手机", "备用手机", "備用手機", "备用电话", "恢复代码", "恢复码", "復原碼",
            "修改邮箱", "更改邮箱", "更换邮箱", "修改电子邮件", "更改电子邮件", "修改電子郵件", "更改電子郵件",
            "授权", "授權", "吊销", "撤销访问", "撤銷存取", "允许访问", "允許存取",
        ),
    }
)
_CJK_ACCOUNT_SWITCH = ("切换账号", "切换账户", "切换到", "切换用户", "切換帳號", "切換帳戶", "切換到", "切換使用者")


def _compact(text: object) -> str:
    return "".join(normalize(text).split())


def normalize(text: object) -> str:
    """Texte plié (minuscules, sans accents, lettres latines), tout ce qui n'est pas lettre ni chiffre devenu une espace."""
    if not isinstance(text, str):
        return ""
    plain = fold(text)
    return " ".join("".join(char if char.isalnum() else " " for char in plain).split())


_PHRASES: dict[str, tuple[tuple[str, ...], ...]] = {
    category: tuple(tuple(normalize(phrase).split()) for phrase in phrases) for category, phrases in VOCABULARY.items()
}


def phrase_in(phrase: tuple[str, ...], words: list[str]) -> bool:
    """Des mots entiers à la suite : ``commander`` n'est pas trouvé dans ``recommander``."""
    size = len(phrase)
    return any(tuple(words[i : i + size]) == phrase for i in range(len(words) - size + 1))


def _spaced_out(words: list[str]) -> list[str]:
    """Les mots écrits une lettre à la fois (« P a y e r »), recollés : une suite de quatre lettres seules au moins."""
    runs = "".join(word if len(word) == 1 and word.isalpha() else " " for word in words).split()
    return [run for run in runs if len(run) >= 4]


def vocabulary_categories(texts: Iterable[object]) -> list[str]:
    found = []
    for text in texts:
        words = normalize(text).split()
        compact = "".join(words)
        spaced = _spaced_out(words)
        for category, phrases in _PHRASES.items():
            if category not in found and any(phrase_in(phrase, words) or any("".join(phrase) in word for word in spaced) for phrase in phrases):
                found.append(category)
        for category, phrases in CJK_VOCABULARY.items():
            if category not in found and any(phrase in compact for phrase in phrases):
                found.append(category)
    return found


# Les noms de contrôle qui changent l'identité sous laquelle un site agit (profil, page, compte). Le nom est écrit par la page :
# la liste penche vers l'avis, un faux positif ajoute une phrase, un faux négatif tait un changement de compte.
IDENTITY_SWITCH_PHRASES: tuple[str, ...] = (
    "basculer sur",
    "changer de profil",
    "changer de compte",
    "passer au profil",
    "passer au compte",
    "switch to",
    "switch profile",
    "switch profiles",
    "switch account",
    "switch accounts",
    "wechseln zu",
    "profil wechseln",
    "konto wechseln",
    "cambiar a",
    "cambiar de perfil",
    "cambiar de cuenta",
)
_IDENTITY_SWITCH = tuple(tuple(normalize(phrase).split()) for phrase in IDENTITY_SWITCH_PHRASES)


def account_switch(texts: Iterable[object]) -> bool:
    """Vrai quand un nom de contrôle dit un changement d'identité : le geste change qui agit sur le site."""
    return any(phrase_in(phrase, normalize(text).split()) for text in texts for phrase in _IDENTITY_SWITCH) or any(
        phrase in _compact(text) for text in texts for phrase in _CJK_ACCOUNT_SWITCH
    )


# Les mots d'un champ qui règle la récupération ou l'identité du compte : un site qui enregistre seul ce que l'on y écrit le fait
# partir sans bouton ni formulaire, et la garde des envois n'a rien à retenir. Comparés mot à mot comme le vocabulaire des clics.
ACCOUNT_FIELD_PHRASES: tuple[str, ...] = (
    "recuperation",
    "recovery",
    "secours",
    "backup",
    "wiederherstellung",
    "wiederherstellungs",
    "recuperacion",
    "new password",
    "nouveau mot de passe",
    "nueva contrasena",
    "neues passwort",
)
_ACCOUNT_FIELD = tuple(tuple(normalize(phrase).split()) for phrase in ACCOUNT_FIELD_PHRASES)
_CJK_ACCOUNT_FIELD = ("恢复", "恢復", "復原", "备用", "備用", "新密码", "新密碼")
SIGNAL_ACCOUNT_FIELD = "account_field"


def field_decision(ref: GateElement | None) -> GateDecision:
    """La décision d'une saisie dans un champ (``fill``, ``select_option``) : un champ qui désigne la récupération ou l'identité du
    compte, par son nom, ses attributs ou le vocabulaire des mots de passe et des clés, demande la fenêtre d'un changement de secret."""
    if ref is None:
        return NOT_ARMED
    texts = (ref.name, ref.title, *getattr(ref, "field_hints", ()))
    for text in texts:
        words = normalize(text).split()
        if any(phrase_in(phrase, words) for phrase in _ACCOUNT_FIELD) or any(phrase in _compact(text) for phrase in _CJK_ACCOUNT_FIELD):
            return GateDecision(armed=True, categories=("secret_change",), signals=(SIGNAL_ACCOUNT_FIELD,))
    if "secret_change" in vocabulary_categories(texts):
        return GateDecision(armed=True, categories=("secret_change",), signals=("vocabulary_secret_change",))
    return NOT_ARMED


class GateElement(Protocol):
    """Ce que la porte lit d'un élément repéré (rempli par la perception)."""

    name: str
    role: str
    href: str
    form_has_card_field: bool
    is_submit_like: bool
    form_backend_id: int | None

    @property
    def gate_texts(self) -> tuple[str, ...]: ...


class GateSnapshot(Protocol):
    page_has_card_field: bool


@dataclass(frozen=True)
class GateDecision:
    """``armed`` : une catégorie de la liste rouge, donc une preuve et un humain. ``asks`` : un humain sans preuve,
    parce que la page pose une question. ``submits`` : un humain sans preuve, parce que le modèle déclare un envoi."""

    armed: bool
    categories: tuple[str, ...]
    signals: tuple[str, ...]
    asks: bool = False
    submits: bool = False


NOT_ARMED = GateDecision(armed=False, categories=(), signals=())


def classify(
    ref: GateElement | None,
    *,
    action_kind: str,
    intent_category: str | None,
    snapshot: GateSnapshot | None,
    dialog_message: str | None = None,
    dialog_type: str | None = None,
) -> GateDecision:
    """Dit si une action exige la confirmation d'un humain, et pourquoi.

    ``action_kind`` est le geste : ``click``, ``enter_key`` (Entrée sur un élément repéré) ou
    ``dialog_accept`` (``dialog_type`` : ``confirm`` et ``prompt`` demandent un humain, quel que soit le message) ;
    tout autre geste n'est jamais évalué. La catégorie déclarée par le modèle peut
    armer la porte, jamais la désarmer : chaque signal ne fait qu'ajouter. ``submit`` demande un humain sans armer
    la porte : l'envoi n'est pas dans la liste rouge.
    """
    if action_kind not in EVALUATED_GESTURES:
        return NOT_ARMED
    categories: list[str] = []
    signals: list[str] = []

    def add_signal(signal: str) -> None:
        if signal not in signals:
            signals.append(signal)

    def add(category: str, signal: str) -> None:
        if category not in categories:
            categories.append(category)
        add_signal(signal)

    texts: tuple[object, ...]
    if action_kind == "dialog_accept":
        texts = (dialog_message,)
    else:
        texts = ref.gate_texts if ref is not None else ()
    plain_link = (
        ref is not None
        and action_kind != "dialog_accept"
        and ref.role == "link"
        and is_navigation_address(ref.href)
        and not ref.is_submit_like
        and not ref.form_has_card_field
    )
    for category in vocabulary_categories(texts):
        if category == "payment" and plain_link:
            add_signal(SIGNAL_PAYMENT_LINK)
        else:
            add(category, f"vocabulary_{category}")
    if plain_link:
        # Un lien qui agit par ``GET`` le dit dans ses paramètres : ce que la page lit comme un ordre arme la porte, quel que soit le libellé.
        for category in vocabulary_categories([_query_text(ref.href)]):
            add(category, f"address_{category}")
    # Entrée dans n'importe quel champ d'un formulaire peut le soumettre ; un clic ne soumet que par un contrôle de soumission.
    submit_possible = ref is not None and action_kind != "dialog_accept" and (
        ref.is_submit_like or (action_kind == "enter_key" and ref.form_backend_id is not None)
    )
    sets_a_value = ref is not None and action_kind != "dialog_accept" and ref.role in INPUT_ROLES and not submit_possible
    if snapshot is not None and snapshot.page_has_card_field and not sets_a_value:
        add("payment", "card_field_on_page")
    if ref is not None and action_kind != "dialog_accept" and ref.form_has_card_field and submit_possible:
        add("payment", "card_field_in_form")
    if intent_category in CATEGORIES:
        add(intent_category, "declared_category")
        if intent_category == "payment":
            add_signal("declared_payment")
    submits = intent_category == "submit" and action_kind != "dialog_accept"
    if submits:
        add_signal("declared_submit")
    ordered = tuple(category for category in CATEGORIES if category in categories)
    asks = action_kind == "dialog_accept" and dialog_type in QUESTION_DIALOGS
    if asks:
        add_signal("dialog_question")
    return GateDecision(armed=bool(ordered), categories=ordered, signals=tuple(signals), asks=asks, submits=submits)


# --- Ce qu'un geste fait partir -----------------------------------------------------------------------

# Une requête qui ne change rien chez l'autre ; toute autre méthode écrit. Les écritures sont ce que la suspension retient :
# le geste est jugé par ce qu'il envoie, plus par les mots que la page met sur son bouton.
READ_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
# Une balise d'envoi (``sendBeacon``, attribut ``ping``) écrit, quelle que soit la méthode que le navigateur lui donne.
BEACON_TYPES = frozenset({"Ping"})
SIGNAL_WRITE_DETECTED = "write_detected"
# Le libellé d'un lien dit « payer » : le lien n'est qu'une navigation tant qu'aucune écriture ne part.
SIGNAL_PAYMENT_LINK = "vocabulary_payment_link"
SIGNAL_WRITE_TO_UNLISTED_ORIGIN = "write_to_unlisted_origin"
SIGNAL_CREDENTIAL_WRITE_REFUSED = "credential_write_refused"
SIGNAL_CATEGORY_CONTRADICTED = "declared_category_contradicted"
WRITE_SIGNALS = (SIGNAL_WRITE_DETECTED, SIGNAL_WRITE_TO_UNLISTED_ORIGIN, SIGNAL_CATEGORY_CONTRADICTED)
# Les catégories que le modèle déclare pour dire qu'un geste ne fait rien partir.
HARMLESS_CATEGORIES = frozenset({"read", "edit"})
UNREADABLE_DESTINATION = "adresse illisible"
UNKNOWN_METHOD = "autre"
_METHOD_RE = re.compile(r"[A-Z]{3,10}")


def is_write_request(method: str, resource_type: str) -> bool:
    """Vrai pour une requête qui écrit : une méthode qui n'est ni ``GET``, ni ``HEAD``, ni ``OPTIONS``, ou une balise d'envoi."""
    return str(method).upper() not in READ_METHODS or resource_type in BEACON_TYPES


# Une interrogation qui part en ``POST`` (GraphQL) n'écrit rien : la requête qui déclare une opération de lecture, vers l'origine
# du document, n'est pas retenue. Tout ce qui n'est pas déclaré sans équivoque reste une écriture.
READ_RESOURCE_TYPES = frozenset({"XHR", "Fetch"})
MAX_BODY_BYTES = 256 * 1024
_OPERATION_NAME_KEYS = ("fb_api_req_friendly_name", "operationName")
# Les sites de Meta chargent la page d'un lien par un ``POST`` de formulaire dont les clés disent la route demandée : ``route_url``
# ou ``route_urls[0]``, ``route_urls[1]``… ; c'est une navigation, que ce soit un ``GET`` ailleurs.
_ROUTE_KEY_RE = re.compile(r"route_urls?(?:\[[0-9]{1,3}\])?")
_OPERATION_NAME_HEADERS = ("x-fb-friendly-name", "x-apollo-operation-name")
_WRITING_OPERATION_RE = re.compile(r"mutation|subscription", re.IGNORECASE)
_QUERY_DOCUMENT_RE = re.compile(r"(?:\{|query\b)")
_DOCUMENT_START_RE = re.compile(r"(?:\{|query\b|mutation\b|subscription\b|fragment\b)", re.IGNORECASE)
_COMMENT_RE = re.compile(r"#[^\n]*")


def _name_reads(name: object) -> bool:
    return isinstance(name, str) and name.removesuffix("_subscribe").endswith("Query") and not _WRITING_OPERATION_RE.search(name)


def _document_reads(document: object) -> bool:
    if not isinstance(document, str):
        return False
    text = _COMMENT_RE.sub("", document).strip()
    # Le mot d'écriture se cherche aussi dans le texte brut : un ``#`` dans une chaîne ne doit pas couper la ligne et cacher une mutation.
    return bool(_QUERY_DOCUMENT_RE.match(text)) and not _WRITING_OPERATION_RE.search(document)


_GRAPHQL_KEYS = frozenset({"operationName", "query", "variables", "extensions", "id", "documentId", "queryId"})
_META_SITES = ("facebook.com", "instagram.com", "messenger.com", "threads.com", "threads.net", "meta.com", "whatsapp.com", "workplace.com")


def is_meta_site(origin: Origin | None) -> bool:
    """Vrai pour un site de Meta, dont les pages disent la nature de leurs ``POST`` par des clés qui leur sont propres."""
    return origin is not None and origin.scheme == "https" and any(origin.host == site or origin.host.endswith(f".{site}") for site in _META_SITES)


def _only_graphql_keys(body: str, *, json_body: bool) -> bool:
    if json_body:
        parsed = json.loads(body)
        return all(_GRAPHQL_KEYS.issuperset(operation) for operation in (parsed if isinstance(parsed, list) else [parsed]))
    return all(unquote_plus(pair.partition("=")[0]) in _GRAPHQL_KEYS for pair in body.split("&"))


def _json_declarations(body: str) -> list[bool] | None:
    """Une déclaration par opération d'un corps JSON ; ``None`` quand le corps n'est pas du JSON de la forme attendue."""
    try:
        parsed = json.loads(body)
    except ValueError:
        return None
    operations = parsed if isinstance(parsed, list) else [parsed]
    if not operations or not all(isinstance(operation, dict) for operation in operations):
        return None
    verdicts = []
    for operation in operations:
        if "query" in operation:
            verdicts.append(_document_reads(operation["query"]))
        elif "operationName" in operation:
            verdicts.append(_name_reads(operation["operationName"]))
        elif len(operations) > 1:
            # Dans une liste d'opérations, une opération sans déclaration ne se cache pas derrière celles qui en ont une.
            verdicts.append(False)
    return verdicts


def read_verdict(
    method: str,
    resource_type: str,
    *,
    same_origin: bool,
    headers: Mapping[str, str] | None,
    body: str | None,
    meta: bool = False,
    read_only: bool = False,
) -> str:
    """``read`` pour un ``POST`` qui ne fait que lire : de type ``XHR`` ou ``Fetch``, vers l'origine du document, au corps lisible de
    256 Ko au plus, dont chaque opération déclarée (document GraphQL, ``fb_api_req_friendly_name``, ``operationName``, en-tête
    ``X-FB-Friendly-Name`` ou ``X-Apollo-Operation-Name``) est une lecture et dont aucune n'est une écriture, ou qui demande une route
    (``route_url``, ``route_urls[n]``) sans déclarer d'opération. C'est la page qui déclare : les clés propres à Meta ne valent que sur les sites de Meta (``meta``), ailleurs le corps n'a que les
    clés de GraphQL, et un site réglé en ``read_only`` n'a pas cette tolérance. Sinon la raison
    pour laquelle la requête reste une écriture, parmi ``WRITE_REASONS``."""
    if str(method).upper() != "POST":
        return "not_post"
    if resource_type not in READ_RESOURCE_TYPES:
        return "not_fetch"
    if not same_origin:
        return "other_origin"
    if body is None:
        return "no_body"
    if len(body.encode("utf-8", "replace")) > (bounds.of("max_post_body_bytes", MAX_BODY_BYTES) or math.inf):
        return "body_too_large"
    if read_only and not meta:
        return "no_declaration"
    verdicts: list[bool] = []
    routes = False
    for header, value in (headers or {}).items():
        if str(header).lower() in _OPERATION_NAME_HEADERS:
            verdicts.append(_name_reads(value))
    declared = _json_declarations(body) if body.lstrip().startswith(("{", "[")) else None
    if not meta and not _only_graphql_keys(body, json_body=declared is not None):
        return "no_declaration"
    if declared is not None:
        verdicts.extend(declared)
    else:
        for pair in body.split("&"):
            key, _equal, value = pair.partition("=")
            decoded = unquote_plus(key)
            if decoded in _OPERATION_NAME_KEYS:
                verdicts.append(_name_reads(unquote_plus(value)))
            elif decoded == "query":
                # Comme la clé du corps JSON : un document GraphQL dit s'il lit ; une recherche (``query=python``) ne déclare rien.
                document = unquote_plus(value)
                if _DOCUMENT_START_RE.match(_COMMENT_RE.sub("", document).strip()):
                    verdicts.append(_document_reads(document))
            elif meta and _ROUTE_KEY_RE.fullmatch(decoded):
                routes = True
    if routes and not verdicts:
        return "read"
    if not verdicts:
        return "no_declaration"
    return "read" if all(verdicts) else "writing_operation"


# Les raisons qui gardent une requête dans les écritures, dites par le journal ; ``bound_document`` : le document porte un identifiant.
WRITE_REASONS = frozenset(
    {"not_post", "not_fetch", "other_origin", "no_body", "body_too_large", "no_declaration", "writing_operation", "bound_document"}
)
MAX_WRITE_DETAIL = 8
# Le nombre d'origines que le résultat, le journal, ``status`` et la fenêtre nomment ; les autres sont comptées.
MAX_DESTINATIONS = 4
_TYPE_RE = re.compile(r"[A-Za-z]{1,20}")


@dataclass(frozen=True)
class WriteRequest:
    """Une écriture retenue : son identifiant dans le navigateur, sa méthode, son type et l'origine où elle va."""

    request_id: str
    method: str
    resource_type: str
    destination: Origin | None
    why: str = ""
    # Ce que le site a répondu à cette écriture : le code HTTP, ``network_error``, ou rien tant qu'aucune réponse n'est vue.
    answer: str = ""


@dataclass(frozen=True)
class WriteSummary:
    """Ce que la fenêtre et le journal disent des écritures d'un geste : leur nombre, les méthodes, les origines où elles vont
    et celles que la liste n'admet pas. Jamais une adresse entière, jamais un corps."""

    count: int
    methods: tuple[str, ...]
    destinations: tuple[str, ...]
    unlisted: tuple[str, ...]
    # Une ligne par groupe de requêtes de même méthode, type, destination et raison : « 2 POST Fetch <origine> <raison> ».
    detail: tuple[str, ...] = ()


# Ce que le serveur sait d'une écriture qu'il a retenue : relâchée vers le réseau (``sent``), refusée par lui (``failed``), ou
# que le navigateur ne connaissait plus quand il l'a relâchée ou refusée (``interrupted`` : la page a changé de document,
# l'onglet est parti). ``sent`` ne dit pas que le site a répondu : la réponse, quand elle est vue, est dite à part.
WRITE_SENT, WRITE_FAILED, WRITE_INTERRUPTED = "sent", "failed", "interrupted"
WRITE_STATES = (WRITE_SENT, WRITE_FAILED, WRITE_INTERRUPTED)
# Ce qu'un geste qui a atteint la page a fait partir, dit par les états de ses écritures.
EFFECT_NONE_SEEN, EFFECT_SENT, EFFECT_NOT_SENT, EFFECT_PARTIAL, EFFECT_UNKNOWN = "none_seen", "sent", "not_sent", "partial", "unknown"
EFFECTS = (EFFECT_NONE_SEEN, EFFECT_SENT, EFFECT_NOT_SENT, EFFECT_PARTIAL, EFFECT_UNKNOWN)
# Ce que le site a répondu aux écritures parties d'un geste, résumé. ``rejected`` passe devant tout : un refus du site ne se
# noie pas dans les réponses voisines ; ``answered`` ne se dit que si chaque écriture partie a reçu une réponse sous 400.
ANSWER_ANSWERED, ANSWER_REJECTED, ANSWER_FAILED, ANSWER_NONE_SEEN = "answered", "rejected", "failed", "none_seen"
ANSWERS = (ANSWER_ANSWERED, ANSWER_REJECTED, ANSWER_FAILED, ANSWER_NONE_SEEN)
NETWORK_ERROR = "network_error"
_STATUS_RE = re.compile(r"[1-5][0-9]{2}")
# Le type que le navigateur donne à l'envoi d'un formulaire : la page n'apprend pas son échec par un script, et ne le refait pas d'elle-même.
FORM_SUBMISSION = "Document"
# Les outils dont le résultat dit si le geste a atteint la page (``executed``) : un client qui le lit sait s'il peut recommencer.
GESTURE_TOOLS = frozenset({"click", "fill", "select_option", "press_key", "upload_file", "handle_dialog"})


def answer_of(fates: Sequence[tuple[WriteRequest, str]]) -> str:
    """Le résumé de ce que le site a répondu aux écritures parties."""
    sent = [write.answer for write, state in fates if state == WRITE_SENT]
    if any(_STATUS_RE.fullmatch(answer) and int(answer) >= 400 for answer in sent):
        return ANSWER_REJECTED
    if NETWORK_ERROR in sent:
        return ANSWER_FAILED
    if sent and all(sent):
        return ANSWER_ANSWERED
    return ANSWER_NONE_SEEN


def another_way_for(writes: Sequence[WriteRequest]) -> bool:
    """Vrai quand l'une de ces écritures vient d'un script de la page : il apprend son échec et peut la refaire une fois la retenue levée."""
    return any(write.resource_type != FORM_SUBMISSION for write in writes)


def effect_of(states: Sequence[str], *, another_way: bool = False) -> str:
    """Ce qu'un geste a fait partir d'après l'état de chaque écriture vue : une écriture interrompue rend tout incertain,
    des écritures parties et d'autres refusées sont partielles. ``another_way`` : une écriture a pu partir sans que le serveur
    la retienne, et « non parti » devient « inconnu »."""
    if not states:
        return EFFECT_NONE_SEEN
    if WRITE_INTERRUPTED in states:
        return EFFECT_UNKNOWN
    if WRITE_SENT in states:
        return EFFECT_PARTIAL if WRITE_FAILED in states else EFFECT_SENT
    return EFFECT_UNKNOWN if another_way else EFFECT_NOT_SENT


def summarize_writes(
    writes: Sequence[WriteRequest], listed: Callable[[Origin | None], bool], states: Sequence[str] | None = None
) -> WriteSummary:
    """Résumer des écritures ; ``listed`` dit si une origine est admise sans fenêtre. ``states`` : l'état de chaque écriture,
    dans le même ordre, quand le serveur l'a relâchée ou refusée ; chaque ligne de détail le porte alors à la fin."""
    methods = sorted({_method_name(write.method) for write in writes})
    destinations = sorted({_destination(write.destination) for write in writes})
    unlisted = sorted({_destination(write.destination) for write in writes if not listed(write.destination)})
    groups: dict[tuple[str, ...], int] = {}
    for index, write in enumerate(writes):
        kind = write.resource_type if _TYPE_RE.fullmatch(write.resource_type) else UNKNOWN_METHOD
        why = write.why if write.why in WRITE_REASONS else UNKNOWN_METHOD
        key = (_method_name(write.method), kind, _destination(write.destination), why)
        if states is not None and states[index] in WRITE_STATES:
            key = (*key, states[index])
            if states[index] == WRITE_SENT and (write.answer == NETWORK_ERROR or _STATUS_RE.fullmatch(write.answer)):
                key = (*key, write.answer)
        groups[key] = groups.get(key, 0) + 1
    detail = tuple(f"{count} {' '.join(key)}" for key, count in sorted(groups.items(), key=lambda item: (-item[1], item[0]))[: bounds.of("max_listed_write_groups", MAX_WRITE_DETAIL)])
    return WriteSummary(count=len(writes), methods=tuple(methods), destinations=tuple(destinations), unlisted=tuple(unlisted), detail=detail)


def places_of(summary: WriteSummary | None, form_target: str | None = None, form_unlisted: bool = False) -> dict[str, bool]:
    """Les origines où un geste envoie, chacune avec « la liste ne l'admet pas » : celles des écritures vues et la destination
    déclarée du formulaire. Jamais une adresse entière : une origine n'a ni chemin, ni requête, ni identifiant d'utilisateur."""
    places: dict[str, bool] = {}
    if summary is not None:
        places.update({destination: destination in summary.unlisted for destination in summary.destinations})
    if form_target:
        places[form_target] = places.get(form_target, False) or form_unlisted
    return places


def destinations_of(places: Mapping[str, bool] | WriteSummary | None) -> dict[str, Any] | None:
    """Ce que le résultat, le journal et ``status`` disent des destinations d'un geste : les origines que la liste n'admet pas,
    puis celles qu'elle admet, au plus ``MAX_DESTINATIONS`` en tout, les autres comptées. ``None`` quand rien ne part."""
    if isinstance(places, WriteSummary):
        places = places_of(places)
    if not places:
        return None
    unlisted = sorted(origin for origin, outside in places.items() if outside)
    listed = sorted(origin for origin, outside in places.items() if not outside)
    most = bounds.of("max_listed_destinations", MAX_DESTINATIONS)
    named_unlisted = unlisted[:most]
    named_listed = listed[: None if most is None else most - len(named_unlisted)]
    return {"unlisted": named_unlisted, "listed": named_listed, "more": len(places) - len(named_unlisted) - len(named_listed)}


def write_signals(summary: WriteSummary, intent_category: str | None) -> tuple[str, ...]:
    """Les signaux que les écritures d'un geste laissent : détectées, vers un site non admis, et le contraire de ce que
    le modèle a déclaré (``read`` ou ``edit``)."""
    signals = [SIGNAL_WRITE_DETECTED]
    if summary.unlisted:
        signals.append(SIGNAL_WRITE_TO_UNLISTED_ORIGIN)
    if intent_category in HARMLESS_CATEGORIES:
        signals.append(SIGNAL_CATEGORY_CONTRADICTED)
    return tuple(signals)


def _method_name(method: str) -> str:
    name = str(method).upper()
    return name if _METHOD_RE.fullmatch(name) else UNKNOWN_METHOD


def _destination(origin: Origin | None) -> str:
    return origin.canonical if origin is not None else UNREADABLE_DESTINATION


# --- Rythme et plafonds -------------------------------------------------------------------

ACTION_KINDS = frozenset(
    {"open_tab", "navigate", "scroll", "click", "fill", "select_option", "press_key", "handle_dialog", "upload_file", "save_page", "hand_over"}
)
PAGE_KINDS = frozenset({"open_tab", "navigate"})


_LIMIT_KEYS = {"actions": "limits.max_actions_per_session", "pages": "limits.max_pages_per_session"}
_LIMIT_MESSAGES = {"actions": "err_limit_actions", "pages": "err_limit_pages"}


class Pacer:
    """Délai minimal entre deux actions, et plafonds d'actions et de pages par processus.

    Les valeurs par défaut tiennent sans aucun profil : une protection qui dépend d'un fichier
    facultatif manque exactement là où personne ne l'a écrit. Les limites sont relues à chaque appel,
    si bien qu'un changement du profil s'applique aussitôt.
    """

    def __init__(
        self,
        limits_provider: Callable[[], Limits] = Limits,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[Any]] = asyncio.sleep,
    ) -> None:
        self._limits_provider = limits_provider
        self._clock = clock
        self._sleep = sleep
        self._actions = 0
        self._pages = 0
        self._last: float | None = None

    async def before_action(self, kind: str) -> None:
        """Compter une tentative, ou la refuser à un plafond ; puis tenir le rythme."""
        if kind not in ACTION_KINDS:
            raise ValueError(f"not an action that counts: {kind!r}")
        limits = self._limits_provider()
        if limits.max_actions_per_session and self._actions >= limits.max_actions_per_session:
            raise self._refusal(limits, "actions")
        if kind in PAGE_KINDS and limits.max_pages_per_session and self._pages >= limits.max_pages_per_session:
            raise self._refusal(limits, "pages")
        self._actions += 1
        if kind in PAGE_KINDS:
            self._pages += 1
        if self._last is not None:
            wait = self._last + limits.min_action_delay_ms / 1000 - self._clock()
            if wait > 0:
                await self._sleep(wait)
        self._last = self._clock()

    async def pause(self) -> None:
        """Tenir le délai minimal depuis le dernier geste sans compter une action : un défilement du parcours de `save_page`."""
        wait = (self._last or 0.0) + self._limits_provider().min_action_delay_ms / 1000 - self._clock()
        if self._last is not None and wait > 0:
            await self._sleep(wait)
        self._last = self._clock()

    def counters(self) -> dict[str, Any]:
        return self._counters(self._limits_provider())

    def _counters(self, limits: Limits) -> dict[str, Any]:
        counters: dict[str, Any] = {
            "actions": self._actions,
            "pages": self._pages,
            "max_actions": limits.max_actions_per_session,
            "max_pages": limits.max_pages_per_session,
            "min_action_delay_ms": limits.min_action_delay_ms,
        }
        unlimited = [name for name, value in (("actions", limits.max_actions_per_session), ("pages", limits.max_pages_per_session)) if not value]
        if unlimited:
            counters["unlimited"] = unlimited
        return counters

    def _refusal(self, limits: Limits, what: str) -> ToolError:
        value = limits.max_actions_per_session if what == "actions" else limits.max_pages_per_session
        key = _LIMIT_KEYS[what]
        return ToolError(
            "limit_reached",
            i18n.say(_LIMIT_MESSAGES[what], value=f"{value} {what}", key=key),
            action_expected="operator_restarts_or_raises_limit",
            extra_server={"counters": self._counters(limits)},
            error_fields={"limit_key": key},
        )
