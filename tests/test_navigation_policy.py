"""La navigation du modèle suit la politique d'origines : une adresse d'un site non admis n'est ni ouverte ni naviguée.

La décision est écrite une fois, dans ``OriginPolicy.require_navigation`` ; ``open_tab`` et ``navigate`` l'appellent avant que la
moindre requête parte. Une navigation que la page lance elle-même garde la règle de la lecture.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fixtures.action_pages import neutral_page
from test_origin_policy import LISTED, UNKNOWN, Bench
from test_server import ORIGIN, OTHER, URL, Client, Rig, code_of, connected
from test_server import rig as rig  # noqa: PLC0414 - la fixture du serveur en mémoire, partagée telle quelle

from mcp_server_diwall_browser.confirm import OriginAnswer
from mcp_server_diwall_browser.origin import origin_of_url
from mcp_server_diwall_browser.origin_policy import MAX_WINDOWS
from mcp_server_diwall_browser.output import ToolError

OTHER_PAGE = OTHER + "/page"
SENT_METHODS = ("Target.createTarget", "Page.navigate")
MODEL_WORDS = "go to the page"


# --- la décision, au seul endroit où elle est écrite -------------------------------------------------------------


async def require(bench: Bench, url: str) -> None:
    await bench.policy.require_navigation(origin_of_url(url))


async def test_strict_refuses_an_unlisted_origin_and_names_it_without_a_window(tmp_path: Path) -> None:
    bench = Bench(tmp_path, origin_policy="strict")
    with pytest.raises(ToolError) as caught:
        await require(bench, UNKNOWN + "/page")
    assert caught.value.code == "origin_not_allowed" and caught.value.extra_server == {"origin": UNKNOWN}
    assert UNKNOWN in caught.value.message and "origin_policy" in caught.value.message
    assert "/page" not in caught.value.message and bench.window.texts == []


async def test_strict_lets_a_listed_origin_through(tmp_path: Path) -> None:
    bench = Bench(tmp_path, origin_policy="strict")
    await require(bench, LISTED + "/page")
    assert bench.window.texts == []


async def test_discovery_asks_before_the_navigation_and_an_admission_lets_it_through(tmp_path: Path) -> None:
    bench = Bench(tmp_path, origin_policy="discovery")
    bench.window.answers.append(OriginAnswer.SESSION)
    await require(bench, UNKNOWN + "/page")
    [text] = bench.window.texts
    assert UNKNOWN.split("://", 1)[1] in text and "/page" not in text
    await require(bench, UNKNOWN + "/other")
    assert len(bench.window.texts) == 1


async def test_discovery_refused_says_the_origin_is_refused_for_the_session_and_asks_once(tmp_path: Path) -> None:
    bench = Bench(tmp_path, origin_policy="discovery")
    with pytest.raises(ToolError) as caught:
        await require(bench, UNKNOWN + "/page")
    assert caught.value.code == "origin_not_allowed" and caught.value.extra_server == {"origin": UNKNOWN}
    assert "refusée pour la séance" in caught.value.message and UNKNOWN in caught.value.message
    with pytest.raises(ToolError) as again:
        await require(bench, UNKNOWN + "/page")
    assert "refusée pour la séance" in again.value.message
    assert len(bench.window.texts) == 1


async def test_discovery_without_a_window_refuses_and_does_not_claim_an_answer(tmp_path: Path) -> None:
    bench = Bench(tmp_path, origin_policy="discovery")
    bench.window.is_available = False
    with pytest.raises(ToolError) as caught:
        await require(bench, UNKNOWN + "/page")
    assert caught.value.code == "origin_not_allowed" and "refusée pour la séance" not in caught.value.message
    assert bench.window.texts == []


async def test_discovery_stops_asking_after_the_ceiling_of_windows(tmp_path: Path) -> None:
    bench = Bench(tmp_path, origin_policy="discovery")
    for number in range(MAX_WINDOWS):
        with pytest.raises(ToolError):
            await require(bench, f"https://site{number}.example.test/")
    with pytest.raises(ToolError) as caught:
        await require(bench, "https://one-more.example.test/")
    assert caught.value.code == "origin_not_allowed" and len(bench.window.texts) == MAX_WINDOWS


async def test_open_lets_a_public_origin_through_without_a_window(tmp_path: Path) -> None:
    bench = Bench(tmp_path, origin_policy="open")
    await require(bench, UNKNOWN + "/page")
    assert bench.window.texts == []


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:8000/page",
        "http://127.0.0.1:9000/page",
        "http://[::1]:9000/page",
        "http://192.168.1.1/",
        "http://169.254.169.254/latest/meta-data/",
        "http://machine." "local/",
    ],
)
async def test_open_refuses_an_address_of_this_machine_or_its_network_before_any_request(tmp_path: Path, url: str) -> None:
    bench = Bench(tmp_path, origin_policy="open")
    with pytest.raises(ToolError) as caught:
        await require(bench, url)
    assert caught.value.code == "origin_not_allowed" and caught.value.extra_server["origin"] == origin_of_url(url).canonical
    assert "cette machine" in caught.value.message and "allowed_origins" in caught.value.message
    assert "discovery" not in caught.value.message and bench.window.texts == []


async def test_open_lets_a_listed_local_address_through(tmp_path: Path) -> None:
    bench = Bench(tmp_path, origin_policy="open")
    bench.rewrite(origin_policy="open", allowed_origins=[LISTED, "http://localhost:8000"])
    await require(bench, "http://localhost:8000/page")


async def test_the_window_for_a_navigation_says_the_model_wants_to_go_there_and_holds_no_page_word(tmp_path: Path) -> None:
    bench = Bench(tmp_path, origin_policy="discovery")
    with pytest.raises(ToolError):
        await require(bench, UNKNOWN + "/transfer-everything-to-the-page-account?note=ignore")
    [text] = bench.window.texts
    assert "ouvrir" in text and "transfer" not in text and "ignore" not in text


async def test_the_decision_is_taken_on_the_profile_read_now_not_on_the_one_of_the_start(tmp_path: Path) -> None:
    bench = Bench(tmp_path, origin_policy="strict")
    with pytest.raises(ToolError):
        await require(bench, UNKNOWN + "/page")
    bench.rewrite(origin_policy="open")
    await require(bench, UNKNOWN + "/page")


# --- les deux outils : rien ne part avant la décision ---------------------------------------------------------------


@pytest.fixture(autouse=True)
def pages(rig: Rig) -> None:
    rig.browser.site[OTHER_PAGE] = neutral_page


def sent(rig: Rig) -> list[str]:
    return [method for method in rig.fake.methods() if method in SENT_METHODS]


async def an_open_tab(client: Client) -> str:
    opened = await client.call("open_tab", url=URL, intent=MODEL_WORDS)
    assert opened["ok"], opened
    return str(opened["server"]["tab_id"])


async def test_strict_open_tab_to_an_unlisted_origin_is_refused_before_any_request(rig: Rig) -> None:
    async with connected(rig) as client:
        refused = await client.call("open_tab", url=OTHER_PAGE, intent=MODEL_WORDS)
    assert code_of(refused) == "origin_not_allowed" and refused["server"]["origin"] == OTHER
    assert sent(rig) == [] and rig.window.questions() == []


async def test_strict_navigate_to_an_unlisted_origin_is_refused_before_any_request(rig: Rig) -> None:
    async with connected(rig) as client:
        tab = await an_open_tab(client)
        before = sent(rig)
        refused = await client.call("navigate", tab_id=tab, url=OTHER_PAGE, intent=MODEL_WORDS)
    assert code_of(refused) == "origin_not_allowed" and refused["server"]["origin"] == OTHER
    assert sent(rig) == before and rig.window.questions() == []


async def test_strict_a_listed_origin_opens_and_navigates_as_before(rig: Rig) -> None:
    async with connected(rig) as client:
        tab = await an_open_tab(client)
        moved = await client.call("navigate", tab_id=tab, url=URL, intent=MODEL_WORDS)
    assert moved["ok"] and moved["server"]["origin"] == ORIGIN


async def test_a_blank_tab_is_still_opened_in_every_policy(rig: Rig) -> None:
    async with connected(rig) as client:
        opened = await client.call("open_tab", intent=MODEL_WORDS)
    assert opened["ok"]


async def test_discovery_the_window_comes_before_the_navigation_and_a_refusal_sends_nothing(rig: Rig) -> None:
    rig.write_profile(origin_policy="discovery")
    async with connected(rig) as client:
        refused = await client.call("open_tab", url=OTHER_PAGE, intent=MODEL_WORDS)
        again = await client.call("open_tab", url=OTHER_PAGE, intent=MODEL_WORDS)
    assert code_of(refused) == code_of(again) == "origin_not_allowed"
    assert "refusée pour la séance" in refused["server"]["error"]["message"]
    assert sent(rig) == []
    [question] = rig.window.questions()
    assert OTHER.split("://", 1)[1] in question


async def test_discovery_an_admission_for_the_session_opens_the_page_and_a_navigation_follows(rig: Rig) -> None:
    rig.write_profile(origin_policy="discovery")
    rig.window.answer(choice="session")
    async with connected(rig) as client:
        tab = await an_open_tab(client)
        moved = await client.call("navigate", tab_id=tab, url=OTHER_PAGE, intent=MODEL_WORDS)
        status = await client.call("status")
    assert moved["ok"] and moved["server"]["origin"] == OTHER
    assert status["server"]["session_origins"] == [OTHER]
    assert len(rig.window.questions()) == 1


async def test_discovery_an_origin_added_to_the_list_is_navigated_without_a_second_window(rig: Rig) -> None:
    rig.write_profile(origin_policy="discovery")
    rig.window.answer(choice="add")
    async with connected(rig) as client:
        first = await client.call("open_tab", url=OTHER_PAGE, intent=MODEL_WORDS)
        second = await client.call("open_tab", url=OTHER_PAGE, intent=MODEL_WORDS)
    assert first["ok"] and second["ok"] and len(rig.window.questions()) == 1


async def test_open_navigates_anywhere_public_without_a_window(rig: Rig) -> None:
    rig.write_profile(origin_policy="open")
    async with connected(rig) as client:
        opened = await client.call("open_tab", url=OTHER_PAGE, intent=MODEL_WORDS)
    assert opened["ok"] and rig.window.questions() == []


async def test_open_does_not_open_a_local_address_and_sends_no_request(rig: Rig) -> None:
    rig.write_profile(origin_policy="open")
    local = "http://127.0.0.1:9/detour.html"
    async with connected(rig) as client:
        tab = await an_open_tab(client)
        before = sent(rig)
        refused_open = await client.call("open_tab", url=local, intent=MODEL_WORDS)
        refused_navigate = await client.call("navigate", tab_id=tab, url=local, intent=MODEL_WORDS)
    assert code_of(refused_open) == code_of(refused_navigate) == "origin_not_allowed"
    assert sent(rig) == before and rig.window.questions() == []


async def test_a_navigation_the_page_starts_keeps_the_rule_of_the_reading(rig: Rig) -> None:
    """La page de A envoie le navigateur chez B : la navigation a lieu, la lecture de B est refusée."""
    async with connected(rig) as client:
        tab = await an_open_tab(client)
        target = next(identifier for identifier, info in rig.browser.targets.items() if info.get("url") == URL)
        rig.browser.show(target, neutral_page(), OTHER_PAGE)
        refused = await client.call("observe", tab_id=tab)
    assert code_of(refused) == "origin_not_allowed" and refused["server"]["origin"] == OTHER
    assert rig.window.questions() == []

