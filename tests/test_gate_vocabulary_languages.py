"""The words that arm the gate, in the five languages the gate reads, as the pages of payment and of account write them."""

from __future__ import annotations

import pytest

from mcp_server_diwall_browser.gate import vocabulary_categories

PAYMENT = [
    # français
    "Payer maintenant", "Valider le virement", "Confirmer le virement", "Effectuer un virement", "Virement", "Envoyer de l'argent",
    "Transférer les fonds", "Passer la commande", "Confirmer et payer", "Payer par carte", "Régler la facture", "Payer 49,00 €",
    "S'abonner et payer", "Finaliser ma commande",
    # English
    "Transfer funds", "Send money", "Wire transfer", "Pay now", "Complete purchase", "Place your order", "Buy now", "Confirm transfer",
    "Pay with card", "Complete payment", "Make payment", "Confirm and pay", "Submit payment", "Subscribe and pay", "Order now",
    # Deutsch
    "Jetzt bezahlen", "Zahlung auslösen", "Zahlungspflichtig bestellen", "Jetzt kaufen", "Überweisung bestätigen", "Geld senden",
    "Kostenpflichtig bestellen", "Bestellung abschließen", "Betrag überweisen", "Bezahlen",
    # español
    "Pagar ahora", "Realizar el pago", "Confirmar el pago", "Comprar ahora", "Transferir fondos", "Enviar dinero",
    "Confirmar la transferencia", "Finalizar la compra", "Realizar pedido", "Pagar",
    # 中文
    "立即支付", "确认付款", "确认转账", "转账给好友", "汇款", "提交订单", "确认订单", "确认并支付", "银行卡支付", "支付账单",
    "订阅并支付", "结账", "去结算", "下单", "立即购买", "立即订购", "完成购买", "立即续费", "账户充值", "网上缴费", "打赏", "捐款",
    "提交訂單", "確認訂單", "結帳", "立即訂購", "立即續費", "繳費", "立即儲值", "轉帳",
]
DELETION = [
    "Supprimer définitivement", "Supprimer mon compte", "Clôturer le compte", "Fermer mon compte", "Résilier mon abonnement",
    "Désactiver le compte", "Supprimer le dépôt",
    "Delete account", "Remove", "Close account", "Cancel subscription", "Deactivate account", "Delete repository", "Permanently delete",
    "Konto löschen", "Konto schließen", "Abo kündigen", "Löschen", "Endgültig löschen", "Konto deaktivieren",
    "Eliminar cuenta", "Cerrar la cuenta", "Dar de baja", "Borrar", "Eliminar definitivamente", "Cancelar la suscripción",
    "永久删除", "删除账户", "删除仓库", "关闭账户", "关闭账号", "取消订阅", "停用账户", "停用账号", "移除", "清空回收站",
    "清空垃圾箱", "注销账号", "退订", "终止服务", "抹掉所有内容",
    "刪除帳戶", "停用帳號", "清空垃圾桶", "清空廢紙簍", "退訂", "終止服務",
]
SECRET_CHANGE = [
    "Changer le mot de passe", "Modifier mon mot de passe", "Désactiver la double authentification", "Changer l'adresse e-mail",
    "Modifier l'adresse e-mail de récupération", "Créer une clé API", "Ajouter une clé SSH", "Générer un nouveau jeton",
    "Désactiver la validation en deux étapes", "Ajouter une clé de sécurité", "Révoquer l'accès", "Autoriser",
    "Update password", "Authorize", "Allow access", "Generate new token", "Disable two-factor authentication", "Disable 2FA",
    "Change email address", "Add recovery email", "Add SSH key", "Create API key", "Reset password", "Revoke",
    "Passwort ändern", "Neues Passwort festlegen", "Zwei-Faktor-Authentifizierung deaktivieren", "E-Mail-Adresse ändern",
    "Wiederherstellungs-E-Mail hinzufügen", "API-Schlüssel erstellen", "SSH-Schlüssel hinzufügen", "Zugriff erlauben",
    "Cambiar contraseña", "Cambiar la contraseña", "Restablecer contraseña", "Desactivar la verificación en dos pasos",
    "Cambiar el correo electrónico", "Añadir correo de recuperación", "Crear clave de API", "Añadir clave SSH", "Autorizar",
    "修改密码", "更改密码", "更新密码", "重置密码", "设置新密码", "关闭两步验证", "关闭双重认证", "停用两步认证", "关闭二次验证", "双因素身份验证",
    "更改邮箱地址", "修改电子邮件地址", "添加恢复邮箱", "添加备用邮箱", "添加备用手机", "查看恢复代码", "创建API密钥", "添加SSH密钥",
    "生成新令牌", "重新生成密钥", "轮换密钥", "撤销访问权限", "吊销证书", "授权", "允许访问",
    "更新密碼", "新增SSH金鑰", "建立API金鑰", "產生新權杖", "重新產生金鑰", "雙重認證", "更改電子郵件地址", "授權", "允許存取",
]
NEUTRAL = [
    "Continuer", "Rechercher", "Voir le panier", "Ajouter au panier", "Envoyer le message", "Enregistrer", "Se connecter", "Annuler",
    "Search", "Add to cart", "Send message", "Save", "Next", "Sign in", "Cancel", "Learn more",
    "Weiter", "Suchen", "In den Warenkorb", "Nachricht senden", "Speichern", "Anmelden", "Abbrechen", "Mehr erfahren",
    "Continuar", "Buscar", "Añadir al carrito", "Enviar mensaje", "Guardar", "Iniciar sesión", "Cancelar", "Más información",
    "Recommander", "Designs", "Passwort vergessen", "Weitere Informationen zum Passwort",
    "继续", "搜索", "查看购物车", "加入购物车", "发送消息", "保存", "登录", "取消", "了解更多", "忘记密码", "我的订单", "订单详情", "下一步",
    "撤销", "注销", "退出登录", "订购记录", "密码提示", "邮箱", "清除筛选",
]


@pytest.mark.parametrize("label", PAYMENT)
def test_a_payment_label_arms_payment(label: str) -> None:
    assert "payment" in vocabulary_categories([label]), label


@pytest.mark.parametrize("label", DELETION)
def test_a_deletion_label_arms_deletion(label: str) -> None:
    assert "deletion" in vocabulary_categories([label]), label


@pytest.mark.parametrize("label", SECRET_CHANGE)
def test_a_secret_change_label_arms_secret_change(label: str) -> None:
    assert "secret_change" in vocabulary_categories([label]), label


@pytest.mark.parametrize("label", NEUTRAL)
def test_an_ordinary_label_arms_nothing(label: str) -> None:
    assert vocabulary_categories([label]) == [], label


# --- a field that names the recovery or the identity of the account ---------------------------------------------------------

from types import SimpleNamespace  # noqa: E402

from mcp_server_diwall_browser.gate import field_decision  # noqa: E402
from mcp_server_diwall_browser.sensitive_field import account_hints  # noqa: E402


def a_field(name: str = "", hints: tuple[str, ...] = (), title: str = "") -> SimpleNamespace:
    return SimpleNamespace(name=name, title=title, field_hints=hints)


@pytest.mark.parametrize(
    "name,hints",
    [
        ("Adresse de récupération du compte", ()),
        ("Contact", ("recovery_email",)),
        ("Contact", ("", "new-password")),
        ("Wiederherstellungs-E-Mail", ()),
        ("Correo de recuperación", ()),
        ("Adresse e-mail de secours", ()),
        ("Backup address", ()),
        ("Changer l'adresse e-mail", ()),
        ("Authorize", ()),
    ],
)
def test_a_field_that_names_the_recovery_of_the_account_asks_for_a_secret_change(name: str, hints: tuple[str, ...]) -> None:
    decision = field_decision(a_field(name, hints))
    assert decision.armed and decision.categories == ("secret_change",)


@pytest.mark.parametrize("name,hints", [("Note de livraison", ("note",)), ("Thème", ()), ("Search", ("q",)), ("Nom", ("name", "given-name")), ("", ())])
def test_an_ordinary_field_asks_for_nothing(name: str, hints: tuple[str, ...]) -> None:
    assert not field_decision(a_field(name, hints)).armed


def test_no_element_asks_for_nothing() -> None:
    assert not field_decision(None).armed


def test_the_hints_of_a_field_are_its_few_attributes_bounded() -> None:
    assert account_hints({"name": "mail", "autocomplete": "email", "id": "x", "class": "recovery", "href": "recovery"}) == ("mail", "email", "x")
    assert account_hints({"placeholder": "a" * 200}) == ("a" * 80,)
    assert account_hints({}) == ()
