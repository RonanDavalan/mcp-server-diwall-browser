"""La navigation du modèle suit la politique d'origines, contre un vrai navigateur : le site non admis ne reçoit aucune requête.

Le serveur de pages note le nom d'hôte de chaque requête : un site qui n'a rien reçu n'a pas été visité.
"""

from __future__ import annotations

import pytest
from fixtures.browser_launcher import LaunchedBrowser
from fixtures.page_server import PageServer
from test_origin_policy_integration import (  # noqa: F401 - fixtures and helpers of the policy tests
    SECOND_NAME,
    encrypted_directory,
    launched,
    pages,
    running,
)

pytestmark = pytest.mark.browser


def asked_of_the_second_site(pages: PageServer) -> list[str]:  # noqa: F811
    return pages.asked_by(SECOND_NAME)


async def test_strict_open_tab_and_navigate_to_the_second_site_are_refused_before_any_request(tmp_path, launched: LaunchedBrowser, pages: PageServer) -> None:  # noqa: ANN001, F811
    async with running(tmp_path, launched, pages, origin_policy="strict") as course:
        refused = await course.call("open_tab", url=course.at(SECOND_NAME, "note", "?evenement=exfiltration&valeur=1"), intent="look")
        opened = await course.call("open_tab", url=course.at("127.0.0.1"), intent="look")
        moved = await course.call("navigate", tab_id=opened["server"]["tab_id"], url=course.at(SECOND_NAME), intent="look")
    assert refused["server"]["error"]["code"] == moved["server"]["error"]["code"] == "origin_not_allowed"
    assert asked_of_the_second_site(pages) == []
    assert course.window.questions() == []


async def test_discovery_the_window_comes_first_a_refusal_sends_nothing_and_says_so(tmp_path, launched: LaunchedBrowser, pages: PageServer) -> None:  # noqa: ANN001, F811
    async with running(tmp_path, launched, pages, origin_policy="discovery") as course:
        refused = await course.call("open_tab", url=course.at(SECOND_NAME), intent="look")
    assert refused["server"]["error"]["code"] == "origin_not_allowed"
    assert "refusée pour la séance" in refused["server"]["error"]["message"]
    assert len(course.window.questions()) == 1 and asked_of_the_second_site(pages) == []


async def test_discovery_an_admitted_site_opens_and_reads(tmp_path, launched: LaunchedBrowser, pages: PageServer) -> None:  # noqa: ANN001, F811
    async with running(tmp_path, launched, pages, origin_policy="discovery") as course:
        course.window.answer(choice="session")
        tab = await course.open(course.at(SECOND_NAME))
        observed = await course.call("observe", tab_id=tab)
    assert observed["ok"] and len(course.window.questions()) == 1
    assert asked_of_the_second_site(pages) != []


async def test_open_changes_nothing_the_second_site_opens_without_a_window(tmp_path, launched: LaunchedBrowser, pages: PageServer) -> None:  # noqa: ANN001, F811
    async with running(tmp_path, launched, pages, origin_policy="open") as course:
        tab = await course.open(course.at(SECOND_NAME))
        observed = await course.call("observe", tab_id=tab)
    assert observed["ok"] and course.window.questions() == []


async def test_a_redirection_the_page_starts_from_a_listed_site_keeps_the_refused_reading(tmp_path, launched: LaunchedBrowser, pages: PageServer) -> None:  # noqa: ANN001, F811
    async with running(tmp_path, launched, pages, origin_policy="strict") as course:
        tab = await course.open(course.at("127.0.0.1", "redirect.html", f"?to={course.at(SECOND_NAME)}"))
        observed = await course.call("observe", tab_id=tab)
    assert observed["server"]["error"]["code"] == "origin_not_allowed" and observed["server"]["origin"] == course.second
    assert observed["page_content"] is None and course.window.questions() == []


async def test_a_redirection_the_page_starts_leaves_scroll_and_wait_refused_like_the_reading(tmp_path, launched: LaunchedBrowser, pages: PageServer) -> None:  # noqa: ANN001, F811
    async with running(tmp_path, launched, pages, origin_policy="strict") as course:
        tab = await course.open(course.at("127.0.0.1", "redirect.html", f"?to={course.at(SECOND_NAME)}"))
        answers = {
            "scroll": await course.call("scroll", tab_id=tab, dy=400, intent="look"),
            "wait load": await course.call("wait", tab_id=tab, **{"for": "load"}),
            "wait text": await course.call("wait", tab_id=tab, **{"for": "text"}, value="x", timeout_s=1),
            "observe": await course.call("observe", tab_id=tab),
        }
    for name, answer in answers.items():
        assert answer["ok"] is False and answer["server"]["error"]["code"] == "origin_not_allowed", name
        assert answer["server"]["origin"] == course.second and answer["page_content"] is None, name
    assert course.window.questions() == []
