"""Ce que les testeurs de découverte ont remis : chaque défaut a son essai, écrit avant le code.

- `status` dit la raison d'un profil invalide et la commande qui la lève ; il nomme la commande qui accuse un réglage ;
- `observe` d'un PDF affiché dans l'onglet dit qu'il ne le lit pas là ;
- un refus de choix cite les options de la liste, sous page_content ;
- la fenêtre d'un paiement armé par un seul champ de carte le dit ;
- l'assistant d'installation donne la commande qui installe un navigateur absent et dit la langue de ses messages.
"""

from __future__ import annotations

from dataclasses import replace

import pytest
from fixtures.action_pages import neutral_page
from fixtures.page_model import Page, button
from test_actions import Bench, bench, mark_of, refused  # noqa: F401 - fixture
from test_confirm import request
from test_server_session import Wiring, wiring  # noqa: F401 - fixture
from test_setup import Poste, play, poste, report_of  # noqa: F401 - fixture

from mcp_server_diwall_browser import setup
from mcp_server_diwall_browser.confirm import build_text
from mcp_server_diwall_browser.mount import SETUP_COMMAND
from mcp_server_diwall_browser.operator_profile import Permissions
from mcp_server_diwall_browser.output import ToolError
from mcp_server_diwall_browser.server import ToolContext
from mcp_server_diwall_browser.tools import status as status_tool

# --- status : la raison d'un profil invalide et la commande qui la lève ---------------------------


@pytest.mark.parametrize("code", ["profile_invalid", "not_configured"])
async def test_status_names_the_command_that_checks_a_profile_it_cannot_use(wiring: Wiring, monkeypatch: pytest.MonkeyPatch, code: str) -> None:
    def refuse() -> None:
        raise ToolError(code, "profil refusé : browser.debug_port (value_error)", extra_server={"reason": "schema"})

    monkeypatch.setattr(wiring.state, "profile", refuse)
    structured, _image = await status_tool.run(ToolContext(wiring.state, None))
    server = structured["server"]
    assert server["configured"] is False
    assert server["profile_error"]["code"] == code and "debug_port" in server["profile_error"]["message"]
    assert server["next_command"] == f"{SETUP_COMMAND} check"


async def test_status_names_the_command_that_accepts_a_setting_not_yet_accepted(wiring: Wiring, monkeypatch: pytest.MonkeyPatch) -> None:
    profile = replace(wiring.state.profile(), permissions=Permissions(mode="accept_submits"))
    monkeypatch.setattr(wiring.state, "profile", lambda: profile)
    structured, _image = await status_tool.run(ToolContext(wiring.state, None))
    state = structured["server"]["permissions"]
    assert state["acknowledgement_needed"] is True and state["effective_mode"] == "manual"
    assert state["next_command"] == f"{SETUP_COMMAND} permissions"


async def test_status_names_no_command_when_the_setting_asks_nothing(wiring: Wiring) -> None:
    structured, _image = await status_tool.run(ToolContext(wiring.state, None))
    assert structured["server"]["permissions"]["acknowledgement_needed"] is False
    assert "next_command" not in structured["server"]["permissions"]


# --- observe : un PDF affiché dans l'onglet --------------------------------------------------------


async def test_observe_says_a_pdf_in_the_tab_cannot_be_read_there(bench: Bench) -> None:
    tab = await bench.registry.open_tab()
    bench.browser.show(tab.target_id, Page("", []), "https://shop.example.test/releve.pdf")
    bench.browser.targets[tab.target_id]["mime"] = "application/pdf"
    observation = await bench.perception.observe(tab, image=False)
    notices = observation.server["notices"]
    assert any(notice.startswith("pdf_in_tab") for notice in notices), notices
    assert not any(notice.startswith("page_not_painted") for notice in notices), notices


async def test_observe_of_an_html_page_has_no_pdf_notice(bench: Bench) -> None:
    _tab, snapshot = await bench.show(Page("Page", [button("Go", (100, 100, 120, 30))]))
    observation = await bench.perception.observe(bench.registry.get(snapshot.tab_id), image=False)
    assert not any(notice.startswith("pdf_in_tab") for notice in observation.server["notices"])


# --- select_option : le refus cite les options -----------------------------------------------------


async def test_a_choice_that_matches_no_option_lists_the_options_under_page_content(bench: Bench) -> None:
    tab, snapshot = await bench.show(neutral_page())
    error = await refused("option_not_found", bench.actions.select_option(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Pays"), "Atlantide"))
    assert error.page_content == {"options": ["France", "Belgique"]}
    assert "page_content.options" in error.message


# --- fenêtre : un paiement armé par un seul champ ---------------------------------------------------


def test_a_payment_armed_by_a_card_field_alone_says_so() -> None:
    lines = build_text(
        request(element_name="Envoyer le formulaire", amounts=(), signals=("card_field_in_form",), categories=("payment",))
    ).splitlines()
    assert lines[2] == "Cela peut vous faire payer : la page demande une carte ou un compte bancaire."


def test_a_payment_the_page_names_keeps_the_plain_consequence() -> None:
    lines = build_text(request(signals=("vocabulary_payment", "card_field_in_form"))).splitlines()
    assert lines[2] == "Cela peut vous faire payer."


def test_a_declared_submit_does_not_hide_that_a_card_field_alone_armed_the_payment() -> None:
    """Le modèle déclare ``submit`` : les signaux de l'envoi déclaré s'ajoutent à celui du champ, la phrase du champ reste."""
    signals = ("card_field_in_form", "declared_category", "declared_submit")
    lines = build_text(request(element_name="Envoyer le formulaire", amounts=(), signals=signals, categories=("payment", "submit"))).splitlines()
    assert lines[2] == "Cela peut vous faire payer : la page demande une carte ou un compte bancaire."


def test_a_payment_the_model_declares_keeps_the_plain_consequence() -> None:
    signals = ("card_field_in_form", "declared_category", "declared_payment")
    lines = build_text(request(signals=signals, categories=("payment",))).splitlines()
    assert lines[2] == "Cela peut vous faire payer."


# --- l'assistant d'installation ---------------------------------------------------------------------


def test_the_report_gives_the_command_that_installs_a_browser_when_none_is_there(poste: Poste) -> None:
    poste.programs.pop("google-chrome")
    report = report_of(poste)
    assert report["browser"]["installed"] == []
    assert report["browser"]["install_command"] == "sudo apt install chromium"
    code, out, _err = play(poste, "check")
    assert code == 0 and "sudo apt install chromium" in out


def test_the_report_has_no_install_command_when_a_browser_is_there(poste: Poste) -> None:
    assert report_of(poste)["browser"]["install_command"] is None


def test_the_usage_says_the_messages_are_in_french_and_the_codes_in_english() -> None:
    assert "Les messages suivent la clé language du profil" in setup._usage() and "sont en anglais" in setup._usage()


def test_a_refused_mount_names_the_capability_a_container_asks_for(poste: Poste) -> None:
    poste.refuse_mount = True
    code, _out, err = play(poste, "create", "--crypt-dir", str(poste.tmp / "Main.enc"), "--mount-dir", str(poste.tmp / "Main"))
    assert code == 1 and "mount_failed" in err
    assert "--device /dev/fuse" in err and "--cap-add SYS_ADMIN" in err


def test_the_line_of_the_guide_is_the_line_of_the_report_for_a_root_account_without_a_browser(poste: Poste) -> None:
    poste.programs.pop("google-chrome")
    poste.euid = 0
    _code, out, _err = play(poste, "check")
    assert (
        "- navigateurs : aucun de la famille Chromium trouvé : installez-en un avec `apt install chromium` ; "
        "sous Ubuntu, le guide donne la voie de Google Chrome (guide, section 1) ; port 9222 ne répond pas"
    ) in out


async def test_a_sensitive_list_shows_none_of_its_options_when_the_choice_misses(bench: Bench) -> None:
    page = neutral_page()
    country = next(element for element in page._elements() if element.name == "Pays")
    country.attrs["autocomplete"] = "cc-exp-month"
    tab, snapshot = await bench.show(page)
    error = await refused("option_not_found", bench.actions.select_option(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Pays"), "Atlantide"))
    assert error.page_content is None and "page_content.options" not in error.message
