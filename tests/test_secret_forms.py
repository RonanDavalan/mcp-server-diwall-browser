"""A page that copies a typed secret in a form of its own choosing does not get it through the redaction: the forms are compared on what the page does not control."""

from __future__ import annotations

import base64
import codecs

import pytest

from mcp_server_diwall_browser.output import needs_redaction, redact_text, register_secret

SECRET = "Zx9-audit-secret-42"
MARKER = "<redacted>"


def copies() -> dict[str, str]:
    return {
        "spaced": " ".join(SECRET),
        "reversed": SECRET[::-1],
        "zero_width": "​".join(SECRET),
        "soft_hyphen": "­".join(SECRET),
        "upper_case": SECRET.upper(),
        "lower_case": SECRET.lower(),
        "one_per_line": "\n".join(SECRET),
        "no_break_space": " ".join(SECRET),
        "reversed_spaced": " ".join(SECRET[::-1]),
        "tabs": "\t".join(SECRET),
        "base64": base64.b64encode(SECRET.encode()).decode(),
        "base64_unpadded": base64.b64encode(SECRET.encode()).decode().rstrip("="),
        "base64_url": base64.urlsafe_b64encode(SECRET.encode()).decode(),
        "hex": SECRET.encode().hex(),
        "hex_upper": SECRET.encode().hex().upper(),
        "rot13": codecs.encode(SECRET, "rot13"),
    }


@pytest.mark.parametrize("name", sorted(copies()))
def test_a_transformed_copy_of_the_secret_is_redacted(name: str) -> None:
    register_secret(SECRET)
    text = f"Aperçu : {copies()[name]} (fin)"
    assert needs_redaction(text), name
    redacted = redact_text(text)
    assert MARKER in redacted and redacted.startswith("Aperçu : ") and redacted.endswith(" (fin)"), redacted
    for letter in ("Z", "9", "42"):
        assert letter not in redacted.replace("Aperçu", "").replace("fin", ""), redacted


def test_a_copy_inside_a_longer_text_leaves_the_rest_readable() -> None:
    register_secret(SECRET)
    text = "Bonjour, votre mot de passe est " + " ".join(SECRET) + ". Merci de votre confiance."
    assert redact_text(text) == "Bonjour, votre mot de passe est " + MARKER + ". Merci de votre confiance."


def test_a_short_secret_is_only_redacted_in_its_exact_forms() -> None:
    """A user name like ``user`` would otherwise be found across the words of ordinary text (« reuse r… »)."""
    register_secret("user")
    assert redact_text("reuse research") == "reuse research"
    assert redact_text("name: user") == "name: " + MARKER


@pytest.mark.parametrize(
    "text",
    [
        "Votre commande est confirmée.",
        "Zx9 est un code de produit, audit secret : non.",
        "Design assign signature 42",
        "A secret audit of 42 items",
    ],
)
def test_ordinary_text_is_not_redacted(text: str) -> None:
    register_secret(SECRET)
    assert redact_text(text) == text


def test_the_forms_of_each_secret_are_kept_separately() -> None:
    register_secret(SECRET)
    register_secret("Another-passw0rd")
    assert redact_text(" ".join("Another-passw0rd")) == MARKER
    assert redact_text(SECRET[::-1] + " et " + "Another-passw0rd"[::-1]) == MARKER + " et " + MARKER
