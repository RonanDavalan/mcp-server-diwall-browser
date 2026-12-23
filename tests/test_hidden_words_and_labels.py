"""Words, addresses and labels that a page writes so that the server reads them otherwise than the person in front of the screen."""

from __future__ import annotations

from urllib.parse import quote

import pytest
from fixtures.page_model import El, Page
from test_perception import built

from mcp_server_diwall_browser.confusables import fold
from mcp_server_diwall_browser.gate import vocabulary_categories
from mcp_server_diwall_browser.output import REDACTED, sanitize_url

INVISIBLE = ["\u00ad", "\u034f", "\u061c", "\u115f", "\u17b4", "\u180b", "\u200b", "\u2060", "\u2064", "\u3164", "\ufe0f", "\ufeff", "\uffa0", "\U000e0100"]


@pytest.mark.parametrize("mark", INVISIBLE, ids=lambda mark: f"U+{ord(mark):04X}")
def test_a_character_nobody_sees_does_not_cut_a_word(mark: str) -> None:
    assert fold(f"Pa{mark}yer") == "payer"
    assert "payment" in vocabulary_categories([f"Pa{mark}yer"])


@pytest.mark.parametrize("name", ["P a y e r", "P.a.y.e.r", "P a y e r   m a i n t e n a n t", "S u p p r i m e r"])
def test_a_word_written_one_letter_at_a_time_is_read(name: str) -> None:
    assert vocabulary_categories([name])


@pytest.mark.parametrize("name", ["A B C", "Plan A", "Page 1 2 3 4 5", "Q W E R T Y"])
def test_letters_that_make_no_word_of_the_list_say_nothing(name: str) -> None:
    assert vocabulary_categories([name]) == []


@pytest.mark.parametrize(
    "address",
    [
        "https://example.test/login?next=https%3A%2F%2Fb.test%2Fcb%3Ftoken%3DSECRETabc123",
        "https://example.test/login?next=%2Fcb%3Ftoken%3DSECRETabc123",
        "https://example.test/login?next=https%3A%2F%2Fb.test%2Fcb%23access_token%3DSECRETabc123",
        "https://example.test/l?u=https%3A%2F%2Fb.test%2F%3Fnext%3Dhttps%253A%252F%252Fc.test%252F%253Ftoken%253DSECRETabc123",
    ],
)
def test_a_token_inside_an_address_carried_by_another_address_is_redacted(address: str) -> None:
    cleaned = sanitize_url(address)
    assert "SECRETabc123" not in cleaned and REDACTED in cleaned
    assert cleaned.startswith("https://example.test/l")


@pytest.mark.parametrize("address", ["https://example.test/?q=what+is+this%3F&page=2", "https://example.test/login?next=https%3A%2F%2Fb.test%2Fcb%3Fpage%3D2"])
def test_an_address_without_a_secret_keeps_its_parameters(address: str) -> None:
    assert sanitize_url(address) == address


def test_nested_addresses_without_end_are_redacted_whole() -> None:
    address = "https://z.test/?token=SECRETabc123"
    for _ in range(12):
        address = "https://example.test/?next=" + quote(address, safe="")
    assert "SECRETabc123" not in sanitize_url(address)


def labelled(text: str, *, enclosing: bool, kind: str = "text") -> Page:
    entry = El("INPUT", {"type": kind, "id": "f1", "name": "f1"}, role="textbox", name="", box=(10, 40, 200, 20), ax_value="SAISIE-42", input_value="SAISIE-42")
    words = El("#text", text=text, box=(10, 10, 200, 20))
    if enclosing:
        return Page("Form", [El("LABEL", box=(10, 10, 300, 60), children=[words, entry])])
    return Page("Form", [El("LABEL", {"for": "f1"}, box=(10, 10, 300, 20), children=[words]), entry])


@pytest.mark.parametrize("enclosing", [True, False])
@pytest.mark.parametrize("text", ["Code à usage unique", "Code reçu par SMS", "Numéro de carte", "Code de sécurité", "IBAN", "Mot de passe", "Passwort", "Prüfnummer", "Contraseña", "Número de tarjeta", "One-time password", "验证码"])
def test_a_field_whose_label_alone_says_it_is_sensitive_is_masked(text: str, enclosing: bool) -> None:
    result = built(labelled(text, enclosing=enclosing))
    assert "SAISIE-42" not in "".join(result.tree_lines) + "".join(str(element.public) for element in result.elements)


@pytest.mark.parametrize("enclosing", [True, False])
@pytest.mark.parametrize("text", ["Ville", "Code postal", "Numéro de commande", "Postleitzahl"])
def test_a_field_with_an_ordinary_label_keeps_its_value(text: str, enclosing: bool) -> None:
    result = built(labelled(text, enclosing=enclosing))
    assert "SAISIE-42" in "".join(str(element.public) for element in result.elements)
