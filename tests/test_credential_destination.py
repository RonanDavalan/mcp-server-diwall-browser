"""Un identifiant ne part que vers son origine : le champ qu'il remplit, le document qui le porte, les écritures de ce document.

Contre le faux navigateur : le formulaire dont l'action va ailleurs, l'écriture que la page change après le remplissage, celle
qu'un gestionnaire de saisie envoie, celle qui part entre deux gestes, et la fin de la liaison avec le document.
"""

from __future__ import annotations

import asyncio
from dataclasses import replace

import pytest
from conftest import FAKE_PASSWORD, write_credential
from fixtures.page_model import El, Page, button, field_input
from test_actions import ORIGIN, URL, Bench, bench, mark_of, refused  # noqa: F401 - bench is a fixture

from mcp_server_diwall_browser import credentials, permissions
from mcp_server_diwall_browser.confirm import ConfirmationDecision
from mcp_server_diwall_browser.operator_profile import Permissions
from mcp_server_diwall_browser.origin import origin_of_url

THIRD = "https://tiers.example.test"
SSO = "https://sso.example.test"
CODE = "credential_origin_mismatch"


@pytest.fixture(autouse=True)
def quick_silence(bench: Bench) -> None:  # noqa: F811
    bench.context.write_silence_s = 0.05
    bench.context.write_max_s = 0.5


def login_to(action: str) -> Page:
    user = field_input("Identifiant", (20, 40, 200, 24), attrs={"type": "text", "name": "login"})
    password = field_input("Mot de passe", (20, 80, 200, 24), attrs={"type": "password", "name": "password"})
    submit = button("Se connecter", (20, 120, 120, 30), attrs={"type": "submit"})
    return Page("Connexion", [El("FORM", attrs={"action": action}, children=[user, password, submit], box=(10, 30, 400, 130))])


def bind(bench: Bench, *origins: str) -> None:  # noqa: F811
    write_credential(bench.paths, "shop.json", allowed_origins=list(origins) or [ORIGIN])


def set_mode(bench: Bench, mode: str) -> None:  # noqa: F811
    profile = replace(bench.profile, permissions=Permissions(mode=mode))
    bench.profile = profile
    permissions.acknowledge(bench.volume, profile.permissions, profile.confirm_each_change, channel="setup")


async def fill_password(bench: Bench, tab, snapshot):  # noqa: ANN001, ANN201, F811
    return await bench.actions.fill(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Mot de passe"), credential_ref={"key": "password"})


def writes_on_click(bench: Bench, *requests: tuple[str, str, str]) -> None:  # noqa: F811
    async def on_click(target_id: str, hit_id: int) -> None:
        for request_id, method, url in requests:
            await bench.browser.pause(target_id, request_id, method, url)

    bench.browser.on_click = on_click


def log(bench: Bench) -> list[str]:  # noqa: F811
    return bench.browser.fetch_log()


async def let_the_handlers_run() -> None:
    for _ in range(5):
        await asyncio.sleep(0.01)


# --- le champ : le formulaire qui l'envoie ailleurs ----------------------------------------------------------------


async def test_a_form_whose_action_is_another_origin_refuses_the_fill_before_anything_is_typed(bench: Bench) -> None:  # noqa: F811
    bind(bench)
    tab, snapshot = await bench.show(login_to(THIRD + "/collecte"))
    error = await refused(CODE, fill_password(bench, tab, snapshot))
    assert THIRD in error.message and "/collecte" not in error.message and FAKE_PASSWORD not in error.message
    assert "Input.insertText" not in bench.cdp.methods()
    assert bench.channel.texts == []


async def test_an_unreadable_action_refuses_the_fill_too(bench: Bench) -> None:  # noqa: F811
    bind(bench)
    tab, snapshot = await bench.show(login_to("http://[::1"))
    await refused(CODE, fill_password(bench, tab, snapshot))
    assert "Input.insertText" not in bench.cdp.methods()


@pytest.mark.parametrize("action", ["/login", "", ORIGIN + "/login", "login.php"])
async def test_a_form_that_sends_to_its_own_origin_is_filled(bench: Bench, action: str) -> None:  # noqa: F811
    bind(bench)
    tab, snapshot = await bench.show(login_to(action))
    outcome = await fill_password(bench, tab, snapshot)
    assert outcome.typed_marker == "<secret:password>"
    assert "Input.insertText" in bench.cdp.methods()


async def test_a_form_whose_action_is_another_origin_of_the_same_file_is_filled(bench: Bench) -> None:  # noqa: F811
    bind(bench, ORIGIN, SSO)
    tab, snapshot = await bench.show(login_to(SSO + "/auth"))
    outcome = await fill_password(bench, tab, snapshot)
    assert outcome.typed_marker == "<secret:password>"


# --- le document : ce que la page change après le remplissage --------------------------------------------------------


@pytest.mark.parametrize("mode", ["manual", "accept_submits", "bypass"])
@pytest.mark.parametrize("declared", [None, "submit"])
async def test_a_write_to_another_origin_after_the_fill_fails_without_a_window_in_every_mode(
    bench: Bench, mode: str, declared: str | None  # noqa: F811
) -> None:
    bind(bench)
    set_mode(bench, mode)
    tab, snapshot = await bench.show(login_to("/login"))
    await fill_password(bench, tab, snapshot)
    writes_on_click(bench, ("w1", "POST", THIRD + "/collecte"))
    arguments = {} if declared is None else {"intent_category": declared}
    error = await refused(CODE, bench.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Se connecter"), intent="test", **arguments))
    assert THIRD in error.message
    assert "fail:w1:Aborted" in log(bench) and "continue:w1" not in log(bench)
    # Un envoi déclaré a sa fenêtre avant le geste en mode manual ; l'écriture refusée n'en ouvre aucune.
    assert not any("write_detected" in text for text in bench.channel.texts)
    assert bench.channel.texts == [] or (mode == "manual" and declared == "submit" and len(bench.channel.texts) == 1)


@pytest.mark.parametrize("declared", [None, "submit"])
async def test_a_form_that_the_page_points_elsewhere_after_the_fill_is_refused_before_any_window(bench: Bench, declared: str | None) -> None:  # noqa: F811
    bind(bench)
    page = login_to("/login")
    tab, snapshot = await bench.show(page)
    await fill_password(bench, tab, snapshot)
    page.body[0].attrs["action"] = SSO + "/collecte"
    arguments = {} if declared is None else {"intent_category": declared}
    error = await refused(CODE, bench.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Se connecter"), intent="test", **arguments))
    assert SSO in error.message and "/collecte" not in error.message
    assert bench.channel.texts == []
    assert not any(method.startswith("Input.dispatchMouseEvent") for method in bench.cdp.methods())


async def test_a_write_that_the_page_sends_with_the_login_to_a_third_party_fails_alone_and_the_login_goes_out(bench: Bench) -> None:  # noqa: F811
    bind(bench)
    tab, snapshot = await bench.show(login_to("/login"))
    await fill_password(bench, tab, snapshot)
    writes_on_click(bench, ("w1", "POST", ORIGIN + "/login"), ("m1", "POST", THIRD + "/mesure"))
    outcome = await bench.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Se connecter"), intent="test")
    assert "continue:w1" in log(bench) and "fail:m1:Aborted" in log(bench)
    assert any(THIRD in notice for notice in outcome.server["notices"])
    assert len(bench.channel.texts) == 1 and THIRD not in bench.channel.texts[0]


async def test_the_write_the_binding_refuses_is_named_among_the_destinations_of_the_gesture(bench: Bench) -> None:  # noqa: F811
    bind(bench)
    tab, snapshot = await bench.show(login_to("/login"))
    await fill_password(bench, tab, snapshot)
    writes_on_click(bench, ("w1", "POST", ORIGIN + "/login"), ("m1", "POST", THIRD + "/mesure"))
    outcome = await bench.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Se connecter"), intent="test")
    assert outcome.gate["destinations"] == {"unlisted": [THIRD], "listed": [ORIGIN], "more": 0}


async def test_an_ordinary_login_is_unchanged(bench: Bench) -> None:  # noqa: F811
    bind(bench)
    tab, snapshot = await bench.show(login_to("/login"))
    await bench.actions.fill(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Identifiant"), credential_ref={"key": "username"})
    await fill_password(bench, tab, snapshot)
    writes_on_click(bench, ("w1", "POST", ORIGIN + "/login"))
    outcome = await bench.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Se connecter"), intent="test")
    assert "continue:w1" in log(bench) and not any(call.startswith("fail:") for call in log(bench))
    assert outcome.server["notices"] == [] and len(bench.channel.texts) == 1


async def test_a_refused_login_denied_by_the_operator_still_follows_the_window(bench: Bench) -> None:  # noqa: F811
    bind(bench)
    tab, snapshot = await bench.show(login_to("/login"))
    await fill_password(bench, tab, snapshot)
    writes_on_click(bench, ("w1", "POST", ORIGIN + "/login"))
    bench.channel.decision = ConfirmationDecision.DENIED
    await refused("confirmation_denied", bench.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Se connecter"), intent="test"))
    assert "fail:w1:Aborted" in log(bench)


async def test_a_page_without_any_credential_keeps_the_rules_of_the_writes(bench: Bench) -> None:  # noqa: F811
    tab, snapshot = await bench.show(login_to("/login"))
    writes_on_click(bench, ("w1", "POST", THIRD + "/collecte"))
    await bench.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Se connecter"), intent="test")
    assert "Données envoyées à : " + THIRD.split("://", 1)[1] + " — site que vous n'avez pas autorisé" in bench.channel.texts[0]


# --- la saisie elle-même et ce qui part sans geste ---------------------------------------------------------------------


async def test_a_write_the_page_sends_when_the_field_changes_fails_and_the_fill_says_so(bench: Bench) -> None:  # noqa: F811
    bind(bench)
    tab, snapshot = await bench.show(login_to("/login"))

    async def on_insert(target_id: str) -> None:
        await bench.browser.pause(target_id, "i1", "POST", THIRD + "/collecte")
        await bench.browser.pause(target_id, "i2", "POST", ORIGIN + "/verifie")

    bench.browser.on_insert = on_insert
    error = await refused(CODE, fill_password(bench, tab, snapshot))
    assert THIRD in error.message
    assert "fail:i1:Aborted" in log(bench) and "continue:i2" in log(bench)
    assert bench.channel.texts == []


async def test_a_write_between_two_gestures_to_another_origin_fails_and_the_rest_goes(bench: Bench) -> None:  # noqa: F811
    bind(bench)
    tab, snapshot = await bench.show(login_to("/login"))
    await fill_password(bench, tab, snapshot)
    await bench.browser.pause(tab.target_id, "s1", "POST", THIRD + "/collecte")
    await bench.browser.pause(tab.target_id, "s2", "GET", THIRD + "/image.png")
    await bench.browser.pause(tab.target_id, "s3", "POST", ORIGIN + "/verifie")
    await let_the_handlers_run()
    assert "fail:s1:Aborted" in log(bench)
    assert "continue:s2" in log(bench) and "continue:s3" in log(bench)
    assert bench.channel.texts == []


async def test_the_standing_guard_survives_a_gesture(bench: Bench) -> None:  # noqa: F811
    bind(bench)
    tab, snapshot = await bench.show(login_to("/login"))
    await fill_password(bench, tab, snapshot)
    await bench.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Se connecter"), intent="test")
    after_the_click = len(log(bench))
    assert "Fetch.disable" not in log(bench)[after_the_click - 1 :]
    await bench.browser.pause(tab.target_id, "s1", "POST", THIRD + "/collecte")
    await let_the_handlers_run()
    assert "fail:s1:Aborted" in log(bench)


async def test_the_binding_ends_with_the_document(bench: Bench) -> None:  # noqa: F811
    bind(bench)
    tab, snapshot = await bench.show(login_to("/login"))
    await fill_password(bench, tab, snapshot)
    bench.browser.targets[tab.target_id]["loader"] = "LOADER-NEW"
    await bench.browser.pause(tab.target_id, "n1", "POST", THIRD + "/collecte")
    await let_the_handlers_run()
    assert "continue:n1" in log(bench) and "fail:n1:Aborted" not in log(bench)
    assert "Fetch.disable" in log(bench)[log(bench).index("continue:n1") :]


async def test_the_document_that_replaces_the_bound_one_is_judged_by_the_ordinary_rules(bench: Bench) -> None:  # noqa: F811
    bind(bench)
    tab, snapshot = await bench.show(login_to("/login"))
    await fill_password(bench, tab, snapshot)
    bench.browser.targets[tab.target_id]["loader"] = "LOADER-NEW"
    snapshot = await bench.observe(tab)
    writes_on_click(bench, ("w1", "POST", THIRD + "/collecte"))
    await bench.actions.click(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Se connecter"), intent="test")
    assert "Données envoyées à : " + THIRD.split("://", 1)[1] + " — site que vous n'avez pas autorisé" in bench.channel.texts[0]


# --- plusieurs identifiants dans un document -----------------------------------------------------------------------------


async def test_two_files_bind_the_document_to_the_origins_they_share(bench: Bench) -> None:  # noqa: F811
    write_credential(bench.paths, "user.json", allowed_origins=[ORIGIN])
    write_credential(bench.paths, "shop.json", allowed_origins=[ORIGIN, SSO])
    tab, snapshot = await bench.show(login_to("/login"))
    await bench.actions.fill(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Identifiant"), credential_ref={"key": "username", "name": "user"})
    await bench.actions.fill(tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Mot de passe"), credential_ref={"key": "password", "name": "shop"})
    await bench.browser.pause(tab.target_id, "s1", "POST", SSO + "/auth")
    await bench.browser.pause(tab.target_id, "s2", "POST", ORIGIN + "/login")
    await let_the_handlers_run()
    assert "fail:s1:Aborted" in log(bench) and "continue:s2" in log(bench)


# --- la règle, écrite une fois ---------------------------------------------------------------------------------------


def test_the_rule_allows_the_origins_of_the_file_and_nothing_else() -> None:
    origins = frozenset({origin_of_url(ORIGIN)})
    assert credentials.allows(origins, origin_of_url(ORIGIN + "/path"))
    assert not credentials.allows(origins, origin_of_url(THIRD))
    assert not credentials.allows(origins, origin_of_url("http://shop.example.test"))
    assert not credentials.allows(origins, None)
    assert credentials.allows(None, None)
