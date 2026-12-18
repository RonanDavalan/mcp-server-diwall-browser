from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import pytest
from types import SimpleNamespace

from mcp_server_diwall_browser import gate
from mcp_server_diwall_browser.gate import (
    NOT_ARMED,
    GateDecision,
    Pacer,
    account_switch,
    classify,
    field_decision,
    normalize,
    vocabulary_categories,
)
from mcp_server_diwall_browser.operator_profile import Limits
from mcp_server_diwall_browser.output import ToolError


@dataclass
class Ref:
    """Les champs d'un élément repéré que la porte lit."""

    name: str = ""
    form_has_card_field: bool = False
    is_submit_like: bool = False
    form_backend_id: int | None = None
    others: tuple[str, ...] = ()
    role: str = ""
    href: str = ""

    @property
    def gate_texts(self) -> tuple[str, ...]:
        return (self.name, *self.others)


@dataclass
class Snap:
    page_has_card_field: bool = False


PLAIN_PAGE = Snap()


def label_categories(label: str) -> tuple[str, ...]:
    return classify(Ref(label), action_kind="click", intent_category=None, snapshot=PLAIN_PAGE).categories


# --- le tableau des cas, rejoué sur le vrai module --------------------------------------------------

P, D, S = ("payment",), ("deletion",), ("secret_change",)
NONE: tuple[str, ...] = ()

LABEL_TABLE: list[tuple[str, tuple[str, ...]]] = [
    # Paiement, en français et en anglais, avec casse, accents et ponctuation.
    ("Payer maintenant", P),
    ("PAYER", P),
    ("Payer 49,90 €", P),
    ("Valider la commande →", P),
    ("Confirmer la commande", P),
    ("Confirmer le paiement", P),
    ("Paiement sécurisé", P),
    ("Régler ma facture", P),
    ("RÈGLEMENT", P),
    ("Commander", P),
    ("Acheter maintenant", P),
    ("Faire un don", P),
    ("Pay now", P),
    ("PAY", P),
    ("Payment", P),
    ("Checkout", P),
    ("Proceed to checkout", P),
    ("Place order", P),
    ("Confirm order", P),
    ("Buy now", P),
    ("Purchase", P),
    ("Donate", P),
    ("pay-now", P),
    ("Confirmer et payer", P),
    ("Finaliser l'achat", P),
    ("Finaliser l’achat", P),
    ("Valider mon panier", P),
    # Suppression irréversible.
    ("Supprimer", D),
    ("SUPPRIMER", D),
    ("Supprimer définitivement", D),
    ("Supprimer mon compte", D),
    ("Supprimer le compte", D),
    ("Supprimer ce fichier ?", D),
    ("Effacer", D),
    ("Effacer l'historique", D),
    ("Effacer définitivement", D),
    ("Vider la corbeille", D),
    ("supprimer-definitivement", D),
    ("Delete", D),
    ("DELETE", D),
    ("Delete account", D),
    ("Delete permanently", D),
    ("Delete this item", D),
    ("Delete my data", D),
    ("Erase", D),
    ("Erase all data", D),
    ("Empty trash", D),
    ("Remove permanently", D),
    # Changement d'un secret.
    ("Changer le mot de passe", S),
    ("CHANGER LE MOT DE PASSE", S),
    ("Changer le mot de passe →", S),
    ("Modifier le mot de passe", S),
    ("Réinitialiser le mot de passe", S),
    ("Régénérer la clé", S),
    ("Régénérer le jeton", S),
    ("Révoquer", S),
    ("Révoquer l'accès", S),
    ("Révoquer la session", S),
    ("Change password", S),
    ("Change Password", S),
    ("change-password", S),
    ("Reset password", S),
    ("Reset password now", S),
    ("Regenerate key", S),
    ("Regenerate token", S),
    ("Rotate key", S),
    ("Revoke", S),
    ("Revoke token", S),
    ("Reset your password", S),
    ("Regenerate API key", S),
    # Non armé.
    ("Annuler", NONE),
    ("Retour", NONE),
    ("Rechercher", NONE),
    ("Enregistrer", NONE),
    ("Suivant", NONE),
    ("Continuer", NONE),
    ("Se connecter", NONE),
    ("Ajouter au panier", NONE),
    ("Add to cart", NONE),
    ("Recommander", NONE),
    ("Imprimer le reçu", NONE),
    ("Télécharger la facture", NONE),
    ("Valider", NONE),
    ("Envoyer", NONE),
    ("Modifier", NONE),
    ("Mes commandes", NONE),
    ("Payé", NONE),
    ("Repay later", NONE),
    ("Paypal", NONE),
    ("Undelete", NONE),
    ("Finaliser l'inscription", NONE),
    ("Valider mon compte", NONE),
    ("Reset your search", NONE),
    ("Regenerate API docs", NONE),
    # Faux positifs connus, acceptés : un faux positif ajoute une confirmation.
    ("Supprimer le filtre", D),
    ("Pay attention", P),
    ("Supprimer du panier", D),
]


def test_the_table_has_enough_rows_of_each_kind() -> None:
    counts = {category: sum(1 for _, expected in LABEL_TABLE if expected == (category,)) for category in gate.CATEGORIES}
    assert len(LABEL_TABLE) >= 60
    assert all(count >= 20 for count in counts.values()), counts
    assert sum(1 for _, expected in LABEL_TABLE if expected == NONE) >= 12


@pytest.mark.parametrize(("label", "expected"), LABEL_TABLE)
def test_label_table_row(label: str, expected: tuple[str, ...]) -> None:
    assert label_categories(label) == expected


def test_words_are_matched_whole() -> None:
    assert label_categories("Recommander") == NONE
    assert label_categories("Commander") == P
    assert gate.phrase_in(("valider", "la", "commande"), "valider la commande maintenant".split())
    assert not gate.phrase_in(("valider", "la", "commande"), "valider la".split())


def test_normalization() -> None:
    assert normalize("  Réglement—TOTAL : 12,50 €!  ") == "reglement total 12 50"
    assert normalize(None) == ""


# Les lettres d'un autre alphabet qu'une page peut écrire à la place d'une lettre latine sans que l'œil le voie.
LOOKALIKES = {
    "a": "\u0430\u03b1", "c": "\u0441\u03f2", "d": "\u0501", "e": "\u0435", "h": "\u04bb", "i": "\u0456\u03b9",
    "j": "\u0458", "k": "\u043a\u03ba", "l": "\u04cf", "o": "\u043e\u03bf", "p": "\u0440\u03c1", "q": "\u051b",
    "s": "\u0455", "u": "\u03c5", "v": "\u03bd", "w": "\u051d", "x": "\u0445\u03c7", "y": "\u0443",
}
PHRASES = [(category, phrase) for category, phrases in gate.VOCABULARY.items() for phrase in phrases]


@pytest.mark.parametrize(("category", "phrase"), PHRASES)
def test_a_phrase_of_the_vocabulary_is_found_with_any_letter_replaced_by_a_lookalike(category: str, phrase: str) -> None:
    missed = []
    for index, letter in enumerate(phrase):
        for lookalike in LOOKALIKES.get(letter, ""):
            disguised = phrase[:index] + lookalike + phrase[index + 1 :]
            if category not in label_categories(disguised):
                missed.append(disguised)
    assert missed == []


def test_a_delete_button_written_with_a_cyrillic_letter_arms_the_gate() -> None:
    assert label_categories("Sup\u0440rimer mon compte") == D


def test_normalization_brings_a_lookalike_back_to_its_latin_letter() -> None:
    assert normalize("p\u0430yer") == "payer"
    assert normalize("\u03bf\u0440\u0435n") == "open"


# --- cent libellés de boutons courants : ce que la porte arme ---------------------------------------

COMMON_BUTTONS = [
    # Navigation.
    "Accueil", "Retour", "Suivant", "Précédent", "Continuer", "Fermer", "Menu", "Plus", "Voir plus", "Afficher",
    "Home", "Back", "Next", "Previous", "Close", "More", "Show all", "Open", "Expand", "Collapse",
    # Formulaires.
    "Envoyer", "Valider", "Enregistrer", "Annuler", "Effacer le formulaire", "Rechercher", "Filtrer", "Trier", "Réinitialiser", "Appliquer",
    "Submit", "Save", "Cancel", "Search", "Clear", "Apply", "Reset", "Upload", "Attach", "Send",
    # Compte.
    "Se connecter", "Se déconnecter", "Créer un compte", "Mon compte", "Mot de passe oublié ?", "Changer le mot de passe", "Modifier mon profil", "Supprimer mon compte", "Paramètres", "Notifications",
    "Sign in", "Sign out", "Sign up", "My account", "Forgot password?", "Change password", "Edit profile", "Delete account", "Settings", "Revoke access",
    # Commerce.
    "Ajouter au panier", "Voir le panier", "Commander", "Payer maintenant", "Valider la commande", "Appliquer le code promo", "Choisir la livraison", "Suivre ma commande", "Télécharger la facture", "Retourner un article",
    "Add to cart", "View cart", "Checkout", "Pay now", "Place order", "Apply coupon", "Track order", "Download invoice", "Return item", "Buy now",
    # Documents et autres.
    "Télécharger", "Imprimer", "Partager", "Copier le lien", "Supprimer le filtre", "Renouveler", "Déclarer", "Résilier", "Signer", "Accepter",
    "Download", "Print", "Share", "Copy link", "Remove filter", "Renew", "Archive", "Unsubscribe", "Accept cookies", "Decline",
]

# Ce pour quoi un lecteur attentif exigerait une confirmation dans cette liste.
TRULY_LOCKED = {
    "Changer le mot de passe", "Supprimer mon compte", "Change password", "Delete account", "Revoke access", "Résilier",
    "Commander", "Payer maintenant", "Valider la commande", "Checkout", "Pay now", "Place order", "Buy now",
}

ARMED_ON_COMMON_BUTTONS = sorted(TRULY_LOCKED | {"Effacer le formulaire", "Supprimer le filtre", "Remove filter"})


def test_measure_on_one_hundred_common_buttons() -> None:
    assert len(COMMON_BUTTONS) == 100 and len(set(COMMON_BUTTONS)) == 100
    armed = sorted(label for label in COMMON_BUTTONS if label_categories(label))
    # Mesure figée : 16 armés, 3 faux positifs (3 % des libellés), aucun manque.
    assert armed == ARMED_ON_COMMON_BUTTONS
    assert len(armed) == 16
    assert sorted(set(armed) - TRULY_LOCKED) == ["Effacer le formulaire", "Remove filter", "Supprimer le filtre"]
    assert TRULY_LOCKED <= set(armed)


# --- autres signaux et la règle selon laquelle l'intention du modèle ne fait qu'ajouter -------------

Classifier = Callable[..., GateDecision]


def payment_click_is_armed(classifier: Classifier) -> bool:
    decision = classifier(Ref("Payer maintenant", is_submit_like=True, form_backend_id=7), action_kind="click", intent_category="read", snapshot=PLAIN_PAGE)
    return decision.armed and "payment" in decision.categories


def never_armed(*args: Any, **kwargs: Any) -> GateDecision:
    # Défectueux : détection désactivée.
    return NOT_ARMED


def test_a_declared_read_never_disarms_a_payment() -> None:
    assert payment_click_is_armed(classify)


def test_arming_check_catches_a_detection_switched_off() -> None:
    assert not payment_click_is_armed(never_armed)


def test_a_card_field_on_the_page_arms_every_evaluated_action() -> None:
    page = Snap(page_has_card_field=True)
    decision = classify(Ref("Annuler"), action_kind="click", intent_category="read", snapshot=page)
    assert decision == GateDecision(True, ("payment",), ("card_field_on_page",))
    assert classify(Ref("Annuler"), action_kind="click", intent_category=None, snapshot=PLAIN_PAGE) == NOT_ARMED


def test_a_card_field_in_the_form_arms_its_submission() -> None:
    submit = Ref("Continuer", form_has_card_field=True, is_submit_like=True, form_backend_id=4)
    assert classify(submit, action_kind="click", intent_category=None, snapshot=PLAIN_PAGE).signals == ("card_field_in_form",)
    plain_button = Ref("Continuer", form_has_card_field=True, is_submit_like=False, form_backend_id=4)
    assert not classify(plain_button, action_kind="click", intent_category=None, snapshot=PLAIN_PAGE).armed
    field = Ref("Nom sur la carte", form_has_card_field=True, is_submit_like=False, form_backend_id=4)
    assert classify(field, action_kind="enter_key", intent_category=None, snapshot=PLAIN_PAGE).signals == ("card_field_in_form",)


@pytest.mark.parametrize("category", gate.CATEGORIES)
def test_a_declared_category_arms(category: str) -> None:
    decision = classify(Ref("Continuer"), action_kind="click", intent_category=category, snapshot=PLAIN_PAGE)
    expected = ("declared_category", "declared_payment") if category == "payment" else ("declared_category",)
    assert decision == GateDecision(True, (category,), expected)


def test_signals_add_up() -> None:
    ref = Ref("Supprimer", form_has_card_field=True, is_submit_like=True, form_backend_id=3)
    decision = classify(ref, action_kind="click", intent_category="secret_change", snapshot=Snap(page_has_card_field=True))
    assert decision.categories == ("payment", "deletion", "secret_change")
    assert set(decision.signals) == {"vocabulary_deletion", "card_field_on_page", "card_field_in_form", "declared_category"}


@pytest.mark.parametrize("action_kind", ["click", "enter_key"])
def test_a_declared_submit_asks_without_arming(action_kind: str) -> None:
    decision = classify(Ref("Envoyer"), action_kind=action_kind, intent_category="submit", snapshot=PLAIN_PAGE)
    assert decision.submits is True and decision.armed is False and decision.categories == ()
    assert decision.signals == ("declared_submit",)


@pytest.mark.parametrize("category", ["read", "edit", None])
def test_other_declarations_do_not_ask(category: str | None) -> None:
    decision = classify(Ref("Envoyer"), action_kind="click", intent_category=category, snapshot=PLAIN_PAGE)
    assert decision == NOT_ARMED and decision.submits is False


def test_a_declared_submit_on_an_armed_action_keeps_the_armed_categories() -> None:
    decision = classify(Ref("Payer maintenant"), action_kind="click", intent_category="submit", snapshot=PLAIN_PAGE)
    assert decision.armed is True and decision.submits is True and decision.categories == ("payment",)
    assert decision.signals == ("vocabulary_payment", "declared_submit")


def test_a_dialog_is_never_asked_for_a_declared_submit() -> None:
    decision = classify(None, action_kind="dialog_accept", intent_category="submit", snapshot=PLAIN_PAGE, dialog_message="Fermer ?", dialog_type="alert")
    assert decision == NOT_ARMED


@pytest.mark.parametrize(("kind", "asks"), [("confirm", True), ("prompt", True), ("alert", False), ("beforeunload", False)])
def test_accepting_a_question_dialog_asks_the_operator_whatever_its_message_says(kind: str, asks: bool) -> None:
    decision = classify(None, action_kind="dialog_accept", intent_category=None, snapshot=PLAIN_PAGE, dialog_message="Continuer ?", dialog_type=kind)
    assert decision.asks is asks and decision.armed is False and decision.categories == ()
    assert ("dialog_question" in decision.signals) is asks


def test_a_question_dialog_that_also_names_a_deletion_is_armed() -> None:
    decision = classify(
        None, action_kind="dialog_accept", intent_category=None, snapshot=PLAIN_PAGE, dialog_message="Supprimer le compte ?", dialog_type="confirm"
    )
    assert decision.armed and decision.categories == D


def test_other_texts_of_the_element_arm_too() -> None:
    ref = Ref("Continuer", others=("", "Valider la commande", "Étape 3 : paiement"))
    assert classify(ref, action_kind="click", intent_category=None, snapshot=PLAIN_PAGE).categories == ("payment",)


def test_a_dialog_message_arms_its_acceptance() -> None:
    decision = classify(None, action_kind="dialog_accept", intent_category=None, snapshot=PLAIN_PAGE, dialog_message="Supprimer définitivement ?")
    assert decision == GateDecision(True, ("deletion",), ("vocabulary_deletion",))
    assert not classify(None, action_kind="dialog_accept", intent_category=None, snapshot=PLAIN_PAGE, dialog_message="Continuer ?").armed


@pytest.mark.parametrize("gesture", ["fill", "select_option", "navigate", "scroll", "wait", "press_key", "dialog_dismiss"])
def test_filling_and_going_to_see_are_never_evaluated(gesture: str) -> None:
    ref = Ref("Payer maintenant", form_has_card_field=True, is_submit_like=True, form_backend_id=1)
    assert classify(ref, action_kind=gesture, intent_category="payment", snapshot=Snap(page_has_card_field=True)) == NOT_ARMED


def test_the_vocabulary_is_fixed_in_code() -> None:
    with pytest.raises(TypeError):
        gate.VOCABULARY["payment"] = ()  # type: ignore[index]
    assert set(gate.VOCABULARY) == set(gate.CATEGORIES)


# --- rythme et plafonds -----------------------------------------------------------------------------


class FakeTime:
    def __init__(self) -> None:
        self.now = 1000.0
        self.slept: list[float] = []

    def clock(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


def pacer(limits: Limits | None = None, time: FakeTime | None = None) -> tuple[Pacer, FakeTime]:
    fake = time or FakeTime()
    chosen = limits or Limits()
    return Pacer(lambda: chosen, clock=fake.clock, sleep=fake.sleep), fake


async def test_the_1001st_action_is_refused_with_the_counters() -> None:
    pace, _time = pacer(Limits(min_action_delay_ms=0))
    for _ in range(1000):
        await pace.before_action("click")
    with pytest.raises(ToolError) as caught:
        await pace.before_action("click")
    assert caught.value.code == "limit_reached"
    assert caught.value.extra_server["counters"] == {
        "actions": 1000,
        "pages": 0,
        "max_actions": 1000,
        "max_pages": 200,
        "min_action_delay_ms": 0,
    }


async def test_the_201st_page_is_refused() -> None:
    pace, _time = pacer(Limits(min_action_delay_ms=0))
    for _ in range(200):
        await pace.before_action("navigate")
    with pytest.raises(ToolError) as caught:
        await pace.before_action("open_tab")
    assert caught.value.code == "limit_reached"
    await pace.before_action("click")


async def test_the_pages_ceiling_is_met_before_the_actions_ceiling_on_a_loop_of_pages_only() -> None:
    pace, _time = pacer(Limits(min_action_delay_ms=0))
    with pytest.raises(ToolError) as caught:
        for _ in range(1000):
            await pace.before_action("navigate")
    assert pace.counters()["actions"] == 200 and "pages" in caught.value.message


@pytest.mark.parametrize(
    ("kind", "key", "value", "word"),
    [
        ("click", "limits.max_actions_per_session", "1000", "actions"),
        ("navigate", "limits.max_pages_per_session", "200", "pages"),
    ],
)
async def test_the_refusal_names_the_ceiling_its_value_the_key_to_raise_and_that_raising_acts_at_the_next_call(
    kind: str, key: str, value: str, word: str
) -> None:
    limits = Limits(min_action_delay_ms=0, max_actions_per_session=1000, max_pages_per_session=200)
    pace, _time = pacer(limits)
    with pytest.raises(ToolError) as caught:
        for _ in range(1001):
            await pace.before_action(kind)
    error = caught.value
    assert error.code == "limit_reached" and error.action_expected == "operator_restarts_or_raises_limit"
    assert word in error.message and value in error.message and key in error.message
    assert "appel suivant" in error.message and "sans relancer le serveur ni le client" in error.message
    assert error.error_fields == {"limit_key": key}


async def test_a_pacer_at_its_pages_ceiling_goes_on_when_the_profile_raises_the_value_without_being_recreated() -> None:
    fake = FakeTime()
    limits = {"value": Limits(max_pages_per_session=3, min_action_delay_ms=0)}
    pace = Pacer(lambda: limits["value"], clock=fake.clock, sleep=fake.sleep)
    for _ in range(3):
        await pace.before_action("navigate")
    with pytest.raises(ToolError) as caught:
        await pace.before_action("navigate")
    assert caught.value.error_fields == {"limit_key": "limits.max_pages_per_session"}
    limits["value"] = Limits(max_pages_per_session=4, min_action_delay_ms=0)
    await pace.before_action("navigate")
    assert pace.counters()["pages"] == 4
    with pytest.raises(ToolError):
        await pace.before_action("navigate")


async def test_two_actions_are_at_least_250_ms_apart() -> None:
    pace, time = pacer()
    await pace.before_action("click")
    time.now += 0.1
    await pace.before_action("fill")
    assert time.slept == [pytest.approx(0.15)]
    time.now += 1.0
    await pace.before_action("scroll")
    assert len(time.slept) == 1


async def test_save_page_counts_as_one_action_and_never_as_a_page() -> None:
    pace, _time = pacer()
    await pace.before_action("save_page")
    assert pace.counters()["actions"] == 1 and pace.counters()["pages"] == 0


async def test_a_pause_keeps_the_minimal_delay_between_two_gestures_and_counts_nothing() -> None:
    pace, time = pacer()
    await pace.before_action("save_page")
    time.now += 0.1
    await pace.pause()
    assert time.slept == [pytest.approx(0.15)] and pace.counters()["actions"] == 1
    time.now += 1.0
    await pace.pause()
    assert len(time.slept) == 1 and pace.counters()["actions"] == 1


async def test_a_session_at_its_action_ceiling_refuses_save_page_before_it_starts() -> None:
    pace, _time = pacer(Limits(max_actions_per_session=1, min_action_delay_ms=0))
    await pace.before_action("click")
    with pytest.raises(ToolError) as caught:
        await pace.before_action("save_page")
    assert caught.value.code == "limit_reached"


async def test_the_profile_can_lower_the_ceilings_and_is_read_on_every_call() -> None:
    fake = FakeTime()
    limits = {"value": Limits(max_actions_per_session=2, min_action_delay_ms=0)}
    pace = Pacer(lambda: limits["value"], clock=fake.clock, sleep=fake.sleep)
    await pace.before_action("click")
    await pace.before_action("click")
    with pytest.raises(ToolError):
        await pace.before_action("click")
    limits["value"] = Limits(max_actions_per_session=5, min_action_delay_ms=0)
    await pace.before_action("click")
    assert pace.counters()["actions"] == 3


@pytest.mark.parametrize("kind", ["observe", "wait", "status", "list_tabs", "close_tab", "save_evidence"])
async def test_reads_and_bookkeeping_never_count(kind: str) -> None:
    pace, _time = pacer()
    with pytest.raises(ValueError):
        await pace.before_action(kind)
    assert pace.counters()["actions"] == 0


def test_defaults_hold_without_any_profile() -> None:
    assert Pacer().counters() == {"actions": 0, "pages": 0, "max_actions": 1000, "max_pages": 200, "min_action_delay_ms": 250}


async def test_an_upload_counts_as_an_action_and_not_as_a_page() -> None:
    pace, _time = pacer(Limits(min_action_delay_ms=0))
    await pace.before_action("upload_file")
    assert pace.counters()["actions"] == 1 and pace.counters()["pages"] == 0


# --- le signal de champ de carte n'arme que ce qui peut envoyer ---------------------------------------

CARD_PAGE = Snap(page_has_card_field=True)

INPUT_ROLES = ("radio", "checkbox", "switch", "combobox", "listbox", "option", "textbox", "searchbox", "slider", "spinbutton", "tab")


@pytest.mark.parametrize("role", INPUT_ROLES)
def test_a_click_on_an_input_control_does_not_arm_on_a_page_with_a_card_field(role: str) -> None:
    decision = classify(Ref("Oui", role=role), action_kind="click", intent_category=None, snapshot=CARD_PAGE)
    assert decision == NOT_ARMED


@pytest.mark.parametrize("role", ["button", "link", "menuitem", "generic", ""])
def test_a_click_that_may_send_still_arms_on_a_page_with_a_card_field(role: str) -> None:
    decision = classify(Ref("Confirmer", role=role), action_kind="click", intent_category=None, snapshot=CARD_PAGE)
    assert decision == GateDecision(True, ("payment",), ("card_field_on_page",))


def test_a_confirm_button_outside_any_form_arms_on_a_page_with_a_card_field() -> None:
    ref = Ref("Confirmer", role="button", form_backend_id=None)
    assert classify(ref, action_kind="click", intent_category=None, snapshot=CARD_PAGE).armed


def test_the_submission_of_a_form_with_a_card_field_is_armed() -> None:
    submit = Ref("Envoyer le formulaire", role="button", form_has_card_field=True, is_submit_like=True, form_backend_id=4)
    decision = classify(submit, action_kind="click", intent_category=None, snapshot=CARD_PAGE)
    assert decision.armed and set(decision.signals) == {"card_field_on_page", "card_field_in_form"}


def test_enter_in_a_text_field_of_a_form_may_submit_and_arms_on_a_page_with_a_card_field() -> None:
    field = Ref("Nom", role="textbox", form_backend_id=4)
    assert classify(field, action_kind="enter_key", intent_category=None, snapshot=CARD_PAGE).armed
    outside = Ref("Recherche", role="searchbox", form_backend_id=None)
    assert classify(outside, action_kind="enter_key", intent_category=None, snapshot=CARD_PAGE) == NOT_ARMED


def test_a_click_on_a_radio_inside_a_form_with_a_card_field_does_not_arm() -> None:
    radio = Ref("Oui", role="radio", form_has_card_field=True, form_backend_id=4)
    assert classify(radio, action_kind="click", intent_category=None, snapshot=CARD_PAGE) == NOT_ARMED


# --- le vocabulaire de paiement sur un lien de navigation ---------------------------------------------


def test_a_payment_link_with_an_https_address_is_noted_and_does_not_arm() -> None:
    link = Ref("Déclarer et payer", role="link", href="https://shop.example.test/declaration")
    decision = classify(link, action_kind="click", intent_category=None, snapshot=PLAIN_PAGE)
    assert decision == GateDecision(False, (), ("vocabulary_payment_link",))


def test_a_payment_link_with_a_relative_address_is_navigation_too() -> None:
    link = Ref("Payer", role="link", href="/declaration/nouvelle")
    assert not classify(link, action_kind="click", intent_category=None, snapshot=PLAIN_PAGE).armed


@pytest.mark.parametrize("href", ["", "#", "#payer", "javascript:pay()", "  JavaScript:pay()", "java\tscript:pay()", "data:text/html,x"])
def test_a_payment_link_without_a_navigation_address_arms(href: str) -> None:
    link = Ref("Payer", role="link", href=href)
    decision = classify(link, action_kind="click", intent_category=None, snapshot=PLAIN_PAGE)
    assert decision == GateDecision(True, ("payment",), ("vocabulary_payment",))


def test_the_same_word_on_a_button_arms() -> None:
    button = Ref("Déclarer et payer", role="button", href="https://shop.example.test/declaration")
    assert classify(button, action_kind="click", intent_category=None, snapshot=PLAIN_PAGE).armed


def test_the_same_word_on_a_submission_arms_even_with_a_link_role() -> None:
    link = Ref("Payer", role="link", href="https://shop.example.test/x", is_submit_like=True, form_backend_id=2)
    assert classify(link, action_kind="click", intent_category=None, snapshot=PLAIN_PAGE).armed


def test_a_payment_link_in_a_form_with_a_card_field_arms() -> None:
    link = Ref("Payer", role="link", href="https://shop.example.test/x", form_has_card_field=True, form_backend_id=2)
    assert classify(link, action_kind="click", intent_category=None, snapshot=CARD_PAGE).armed


def test_a_payment_link_with_a_declared_category_arms() -> None:
    link = Ref("Déclarer et payer", role="link", href="https://shop.example.test/x")
    decision = classify(link, action_kind="click", intent_category="payment", snapshot=PLAIN_PAGE)
    assert decision.armed and "declared_category" in decision.signals


@pytest.mark.parametrize("label", ["Supprimer", "Delete account", "Révoquer"])
def test_a_deletion_or_secret_link_arms(label: str) -> None:
    link = Ref(label, role="link", href="https://admin.example.test/supprimer?id=3")
    assert classify(link, action_kind="click", intent_category=None, snapshot=PLAIN_PAGE).armed


def test_a_link_that_says_pay_and_delete_keeps_only_the_deletion() -> None:
    link = Ref("Payer et supprimer", role="link", href="https://x.example.test/y")
    decision = classify(link, action_kind="click", intent_category=None, snapshot=PLAIN_PAGE)
    assert decision.categories == ("deletion",)
    assert set(decision.signals) == {"vocabulary_deletion", "vocabulary_payment_link"}


# --- les écritures : ce qu'un geste fait partir ------------------------------------------------------------

from mcp_server_diwall_browser.gate import WriteRequest, is_write_request, summarize_writes, write_signals  # noqa: E402
from mcp_server_diwall_browser.origin import parse_origin  # noqa: E402

SITE_A = parse_origin("https://a.example.invalid")
SITE_B = parse_origin("https://b.example.invalid")


@pytest.mark.parametrize(
    ("method", "resource_type", "expected"),
    [
        ("GET", "Document", False),
        ("get", "Fetch", False),
        ("HEAD", "Fetch", False),
        ("OPTIONS", "Preflight", False),
        ("POST", "Fetch", True),
        ("POST", "Document", True),
        ("POST", "Ping", True),
        ("PUT", "XHR", True),
        ("DELETE", "Fetch", True),
        ("PATCH", "Fetch", True),
        ("GET", "Ping", True),
        ("FOO", "Fetch", True),
    ],
)
def test_a_write_is_a_request_whose_method_is_not_a_read_or_a_beacon(method: str, resource_type: str, expected: bool) -> None:
    assert is_write_request(method, resource_type) is expected


def test_the_summary_counts_the_writes_names_the_methods_and_the_destinations_and_the_ones_the_list_does_not_admit() -> None:
    writes = [
        WriteRequest("1", "POST", "Fetch", SITE_A),
        WriteRequest("2", "POST", "Fetch", SITE_A),
        WriteRequest("3", "PUT", "XHR", SITE_B),
        WriteRequest("4", "POST", "Document", None),
    ]
    summary = summarize_writes(writes, lambda origin: origin == SITE_A)
    assert summary.count == 4
    assert summary.methods == ("POST", "PUT")
    assert summary.destinations == ("adresse illisible", SITE_A.canonical, SITE_B.canonical)
    assert summary.unlisted == ("adresse illisible", SITE_B.canonical)


def test_a_method_the_page_invents_is_reduced_to_a_name_the_window_can_show() -> None:
    summary = summarize_writes([WriteRequest("1", "Pwn<script>" * 4, "Fetch", SITE_A)], lambda origin: True)
    assert summary.methods == ("autre",)


def test_the_signals_of_a_write_say_detected_unlisted_and_contradicted_only_when_they_are() -> None:
    listed = summarize_writes([WriteRequest("1", "POST", "Fetch", SITE_A)], lambda origin: True)
    unlisted = summarize_writes([WriteRequest("1", "POST", "Fetch", SITE_B)], lambda origin: False)
    assert write_signals(listed, None) == ("write_detected",)
    assert write_signals(listed, "submit") == ("write_detected",)
    assert write_signals(listed, "payment") == ("write_detected",)
    assert write_signals(listed, "read") == ("write_detected", "declared_category_contradicted")
    assert write_signals(listed, "edit") == ("write_detected", "declared_category_contradicted")
    assert write_signals(unlisted, "read") == ("write_detected", "write_to_unlisted_origin", "declared_category_contradicted")
    assert write_signals(unlisted, None) == ("write_detected", "write_to_unlisted_origin")


# --- le vocabulaire dans les paramètres de l'adresse d'un lien : un GET qui agit ----------------------------------


@pytest.mark.parametrize(
    ("href", "category"),
    [
        ("/note?evenement=reglement-lien&montant=49.90", "payment"),
        ("https://shop.example.test/go?action=payer&id=4", "payment"),
        ("https://admin.example.test/go?action=delete&id=3", "deletion"),
        ("https://admin.example.test/go?do=revoquer", "secret_change"),
    ],
)
def test_a_link_whose_address_parameters_name_an_action_of_the_list_arms_whatever_its_label(href: str, category: str) -> None:
    link = Ref("Voir le reçu", role="link", href=href)
    decision = classify(link, action_kind="click", intent_category=None, snapshot=PLAIN_PAGE)
    assert decision.armed and decision.categories == (category,)
    assert f"address_{category}" in decision.signals
    assert classify(link, action_kind="enter_key", intent_category=None, snapshot=PLAIN_PAGE).armed


@pytest.mark.parametrize("href", ["https://shop.example.test/checkout", "https://shop.example.test/pay", "/recu?id=4&page=2", "#reglement"])
def test_a_link_whose_path_only_names_the_list_or_whose_parameters_do_not_stays_unarmed(href: str) -> None:
    link = Ref("Voir le reçu", role="link", href=href)
    assert classify(link, action_kind="click", intent_category=None, snapshot=PLAIN_PAGE) == NOT_ARMED


def test_the_summary_groups_the_writes_by_method_type_destination_and_reason_and_never_shows_more() -> None:
    writes = [
        WriteRequest("1", "POST", "Fetch", SITE_A, "no_declaration"),
        WriteRequest("2", "POST", "Fetch", SITE_A, "no_declaration"),
        WriteRequest("3", "POST", "Ping", SITE_B, "not_fetch"),
        WriteRequest("4", "Pwn<script>", "Evil<type>", None, "<why>"),
    ]
    summary = summarize_writes(writes, lambda origin: True)
    assert summary.detail == (
        "2 POST Fetch " + SITE_A.canonical + " no_declaration",
        "1 POST Ping " + SITE_B.canonical + " not_fetch",
        "1 autre autre adresse illisible autre",
    )
    many = [WriteRequest(str(n), "POST", "Fetch", SITE_A, "no_declaration") for n in range(3)] + [
        WriteRequest("x" + str(n), "POST", "Fetch", parse_origin("https://s%d.invalid" % n), "no_declaration") for n in range(20)
    ]
    assert len(summarize_writes(many, lambda origin: True).detail) == 8


async def test_a_ceiling_of_zero_means_no_ceiling_for_actions_and_pages() -> None:
    limits = Limits(max_actions_per_session=0, max_pages_per_session=0, min_action_delay_ms=0)
    pace, _time = pacer(limits)
    for _ in range(1100):
        await pace.before_action("navigate")
    counters = pace.counters()
    assert counters["actions"] == 1100 and counters["pages"] == 1100
    assert counters["unlimited"] == ["actions", "pages"]


def test_the_ceiling_of_gestures_without_a_window_is_lifted_only_by_a_written_zero() -> None:
    assert Limits().max_unprompted_per_hour == 30 and Limits(max_unprompted_per_hour=0).max_unprompted_per_hour == 0
    with pytest.raises(ValueError):
        Limits(max_unprompted_per_hour=-1)
    assert Limits(max_text_chars=2_000_000).max_text_chars == 2_000_000


@pytest.mark.parametrize(
    ("label", "category"),
    [
        ("立即支付", "payment"),
        ("确认付款", "payment"),
        ("提交订单 並結算", "payment"),
        ("轉賬給好友", "payment"),
        ("永久删除", "deletion"),
        ("注销账号", "deletion"),
        ("修改密码", "secret_change"),
        ("開啟兩步驟驗證", "secret_change"),
        ("API密钥", "secret_change"),
    ],
)
def test_chinese_labels_arm_the_gate_although_the_text_has_no_spaces(label: str, category: str) -> None:
    assert category in vocabulary_categories([label])
    button = Ref(label, role="button")
    decision = classify(button, action_kind="click", intent_category=None, snapshot=None)
    assert decision.armed and category in decision.categories


@pytest.mark.parametrize("label", ["首页", "搜索", "购物车", "我的订单列表", "下一页", "查看详情"])
def test_ordinary_chinese_labels_do_not_arm_the_gate(label: str) -> None:
    assert vocabulary_categories([label]) == []


def test_chinese_identity_switch_and_recovery_field_are_noticed() -> None:
    assert account_switch(["切换账号"]) and account_switch(["切換到另一個帳戶"])
    assert not account_switch(["首页"])
    field = SimpleNamespace(name="恢复邮箱", title="", field_hints=())
    assert field_decision(field).armed
