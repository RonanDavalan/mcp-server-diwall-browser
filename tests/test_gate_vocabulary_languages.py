"""The words that arm the gate, in the four languages of the project, as the pages of payment and of account write them."""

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
]
DELETION = [
    "Supprimer définitivement", "Supprimer mon compte", "Clôturer le compte", "Fermer mon compte", "Résilier mon abonnement",
    "Désactiver le compte", "Supprimer le dépôt",
    "Delete account", "Remove", "Close account", "Cancel subscription", "Deactivate account", "Delete repository", "Permanently delete",
    "Konto löschen", "Konto schließen", "Abo kündigen", "Löschen", "Endgültig löschen", "Konto deaktivieren",
    "Eliminar cuenta", "Cerrar la cuenta", "Dar de baja", "Borrar", "Eliminar definitivamente", "Cancelar la suscripción",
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
]
NEUTRAL = [
    "Continuer", "Rechercher", "Voir le panier", "Ajouter au panier", "Envoyer le message", "Enregistrer", "Se connecter", "Annuler",
    "Search", "Add to cart", "Send message", "Save", "Next", "Sign in", "Cancel", "Learn more",
    "Weiter", "Suchen", "In den Warenkorb", "Nachricht senden", "Speichern", "Anmelden", "Abbrechen", "Mehr erfahren",
    "Continuar", "Buscar", "Añadir al carrito", "Enviar mensaje", "Guardar", "Iniciar sesión", "Cancelar", "Más información",
    "Recommander", "Designs", "Passwort vergessen", "Weitere Informationen zum Passwort",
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
