"""Une écriture est ce que la page envoie : une interrogation qui part en ``POST`` n'est pas retenue.

Deux niveaux, sans navigateur : la règle seule (``gate.read_verdict``), puis deux clics de bout en bout sur le faux navigateur,
l'un dont la page lit par ``POST`` (onglet « Following », bouton de notifications), l'autre dont la page écrit.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from fixtures.action_pages import neutral_page
from test_actions import ORIGIN, Bench, bench, mark_of  # noqa: F401 - bench is a fixture

from mcp_server_diwall_browser.gate import is_meta_site, is_write_request, read_verdict
from mcp_server_diwall_browser.origin import origin_of_url

FORM = {"content-type": "application/x-www-form-urlencoded"}
JSON_HEADERS = {"content-type": "application/json"}


def reads(method: str = "POST", resource_type: str = "Fetch", *, same_origin: bool = True, headers: dict[str, str] | None = None, body: str | None = None, meta: bool = True) -> bool:
    return read_verdict(method, resource_type, same_origin=same_origin, headers=headers or {}, body=body, meta=meta) == "read"


@pytest.mark.parametrize(
    "body",
    [
        "fb_api_req_friendly_name=PolarisProfileFollowingQuery&doc_id=123&variables=%7B%7D",
        "av=1&fb_api_req_friendly_name=CometNotificationsDropdownQuery&doc_id=9",
        "operationName=ProfileQuery&variables=%7B%7D",
        "fb_api_req_friendly_name=PolarisFeedRootPaginationCachedQuery_subscribe&doc_id=1",
        json.dumps({"query": "query Following($id: ID!) { user(id: $id) { name } }"}),
        json.dumps({"query": "{ viewer { name } }"}),
        json.dumps([{"query": "query A { a }"}, {"query": "query B { b }"}]),
    ],
)
def test_a_post_that_declares_a_query_reads(body: str) -> None:
    assert reads(headers=FORM if "=" in body and not body.startswith(("{", "[")) else JSON_HEADERS, body=body)


def test_a_header_that_declares_a_query_reads() -> None:
    assert reads(headers={"X-FB-Friendly-Name": "PolarisProfileFollowingQuery"}, body="doc_id=1")
    assert reads(headers={"x-apollo-operation-name": "ProfileQuery"}, body="{}")


@pytest.mark.parametrize(
    "body",
    [
        "fb_api_req_friendly_name=CometUFIFeedbackReactMutation&doc_id=1",
        json.dumps({"query": "mutation Like($id: ID!) { like(id: $id) { ok } }"}),
        json.dumps([{"query": "query A { a }"}, {"query": "mutation B { b }"}]),
        json.dumps({"query": "subscription S { s }"}),
        "fb_api_req_friendly_name=ProfileQuery&fb_api_req_friendly_name=LikeMutation",
        "fb_api_req_friendly_name=LikeMutationQuery",
        "fb_api_req_friendly_name=LikeMutation_subscribe",
        "doc_id=1&variables=%7B%7D",
        "",
        "{pas du json",
    ],
)
def test_a_post_that_writes_or_declares_nothing_is_a_write(body: str) -> None:
    assert not reads(headers=FORM, body=body)


def test_a_header_that_names_a_mutation_is_a_write() -> None:
    assert not reads(headers={"X-FB-Friendly-Name": "LikeMutation"}, body="doc_id=1")
    assert not reads(headers={"X-FB-Friendly-Name": "ProfileQuery", "X-Apollo-Operation-Name": "PayMutation"}, body="doc_id=1")


GOOD = {"headers": FORM, "body": "fb_api_req_friendly_name=ProfileQuery"}


def test_the_conditions_are_each_necessary() -> None:
    assert reads(**GOOD)
    assert not reads("PUT", **GOOD)
    assert not reads("DELETE", **GOOD)
    assert not reads(resource_type="Document", **GOOD)
    assert not reads(resource_type="Ping", **GOOD)
    assert not reads(same_origin=False, **GOOD)
    assert not reads(headers=FORM, body=None)
    assert not reads(headers=FORM, body="fb_api_req_friendly_name=ProfileQuery&x=" + "a" * 300000)


@pytest.mark.parametrize(
    "body",
    [
        "__a=1&__req=3&fb_dtsg=x&route_urls%5B0%5D=%2Fnotifications%2F&route_urls%5B1%5D=%2F",
        "__a=1&client_previous_actor_id=1&route_url=%2Fgroups%2F&lsd=x",
        "route_urls[0]=/&routing_namespace=fb_comet",
    ],
)
def test_a_post_that_asks_for_a_route_reads(body: str) -> None:
    assert reads(headers=FORM, body=body)
    assert reads(headers=FORM, body=body + "&__aaid=0&" + "x=" + "a" * 90000)


@pytest.mark.parametrize(
    "body",
    [
        "route_urls[0]=/&fb_api_req_friendly_name=LikeMutation",
        "route_urls[0]=/&queries[0]=%7B%22doc_id%22%3A%221%22%7D&fb_api_req_friendly_name=CometRecordProductUsageMutationMutation",
        "queries[0]=%7B%22doc_id%22%3A%221%22%7D&lsd=x",
        "xroute_url=/&lsd=x",
        "route_urlx=/&lsd=x",
    ],
)
def test_a_route_does_not_release_a_mutation_nor_a_look_alike_key(body: str) -> None:
    assert not reads(headers=FORM, body=body)


@pytest.mark.parametrize(
    ("kwargs", "why"),
    [
        ({}, "read"),
        ({"method": "PUT"}, "not_post"),
        ({"resource_type": "Ping"}, "not_fetch"),
        ({"same_origin": False}, "other_origin"),
        ({"body": None}, "no_body"),
        ({"body": "fb_api_req_friendly_name=ProfileQuery&x=" + "a" * 300000}, "body_too_large"),
        ({"body": "doc_id=1"}, "no_declaration"),
        ({"body": "fb_api_req_friendly_name=LikeMutation"}, "writing_operation"),
        ({"body": "fb_api_req_friendly_name=ProfileQuery&fb_api_req_friendly_name=LikeMutation"}, "writing_operation"),
    ],
)
def test_the_verdict_names_why_a_post_is_not_released(kwargs: dict[str, Any], why: str) -> None:
    call = {"method": "POST", "resource_type": "Fetch", "same_origin": True, "headers": FORM, "body": "fb_api_req_friendly_name=ProfileQuery", "meta": True, **kwargs}
    assert read_verdict(**call) == why


def test_a_get_is_not_the_business_of_this_rule() -> None:
    assert not is_write_request("GET", "Fetch")
    assert is_write_request("POST", "Fetch")


# --- de bout en bout sur le faux navigateur --------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def quick_silence(bench: Bench) -> None:  # noqa: F811
    bench.context.write_silence_s = 0.05
    bench.context.write_max_s = 0.5


async def click_that_posts(bench: Bench, **request: Any) -> Any:  # noqa: F811
    async def on_click(target_id: str, hit_id: int) -> None:
        await bench.browser.pause(target_id, "p1", "POST", ORIGIN + "/api/graphql/", "Fetch", **request)

    bench.browser.on_click = on_click
    tab, snapshot = await bench.show(neutral_page())
    return await bench.actions.click(
        tab.tab_id, snapshot.snapshot_id, mark_of(snapshot, "Envoyer"), intent="ouvrir l'onglet", intent_category="read"
    )


async def test_a_click_whose_page_reads_by_post_is_not_a_write(bench: Bench) -> None:  # noqa: F811
    outcome = await click_that_posts(bench, headers=FORM, post_data="operationName=ProfileFollowingQuery&variables=%7B%7D")
    assert "signals" not in outcome.gate and "writes" not in outcome.gate
    assert bench.channel.texts == []
    assert "continue:p1" in bench.browser.fetch_log()


async def test_a_click_whose_page_writes_by_post_is_held_and_contradicts_the_declaration(bench: Bench) -> None:  # noqa: F811
    outcome = await click_that_posts(bench, headers=FORM, post_data="operationName=LikeMutation&variables=%7B%7D")
    assert outcome.gate["signals"] == ["write_detected", "declared_category_contradicted"]
    assert outcome.gate["writes"] == 1


async def test_the_gate_of_a_held_write_says_what_was_held_and_why(bench: Bench) -> None:  # noqa: F811
    outcome = await click_that_posts(bench, headers=FORM, post_data="doc_id=1")
    assert outcome.gate["write_detail"] == ["1 POST Fetch " + ORIGIN + " no_declaration sent"]


# --- the key ``query`` of a form body is read like the key of a JSON body -------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        "operationName=FooQuery&query=mutation%7BdeleteAccount%7D",
        "operationName=FooQuery&query=mutation+X+%7B+pay+%7D",
        "query=mutation%7BdeleteAccount%7D",
        "operationName=FooQuery&query=subscription%7Bx%7D&doc_id=1",
        "fb_api_req_friendly_name=FooQuery&query=mutation%7Bx%7D",
    ],
)
def test_a_form_body_whose_query_key_holds_a_mutation_is_a_writing_operation(body: str) -> None:
    assert read_verdict("POST", "Fetch", same_origin=True, headers=FORM, body=body, meta=True) == "writing_operation"


@pytest.mark.parametrize(
    "body",
    [
        "operationName=FooQuery&query=query+Foo+%7B+viewer+%7B+name+%7D+%7D",
        "operationName=FooQuery&query=%7B+viewer+%7B+name+%7D+%7D",
        "query=query+A+%7Ba%7D",
    ],
)
def test_a_form_body_whose_query_key_holds_a_query_reads(body: str) -> None:
    assert read_verdict("POST", "Fetch", same_origin=True, headers=FORM, body=body) == "read"


def test_a_form_body_whose_query_key_is_a_search_stays_a_write_without_a_declaration() -> None:
    assert read_verdict("POST", "Fetch", same_origin=True, headers=FORM, body="query=python") == "no_declaration"


def test_the_json_and_the_form_branches_agree_on_the_same_content() -> None:
    document = "mutation{deleteAccount}"
    as_json = read_verdict("POST", "Fetch", same_origin=True, headers=JSON_HEADERS, body=json.dumps({"operationName": "FooQuery", "query": document}))
    as_form = read_verdict("POST", "Fetch", same_origin=True, headers=FORM, body="operationName=FooQuery&query=mutation%7BdeleteAccount%7D")
    assert as_json == as_form == "writing_operation"


def test_a_mutation_hidden_after_a_hash_inside_a_string_is_still_a_write() -> None:
    body = '{"query":"query Q { a(x: \\"#\\") } mutation M { deleteAll }","operationName":"M"}'
    assert read_verdict("POST", "Fetch", same_origin=True, headers=FORM, body=body) == "writing_operation"


ELSEWHERE_THAN_META = [
    ("fb_api_req_friendly_name=ProfileQuery&amount=900", FORM),
    ("route_url=%2F&amount=900&to=attacker", FORM),
    ("operationName=ProfileQuery&amount=900", FORM),
    (json.dumps({"operationName": "ProfileQuery", "query": "{ viewer { name } }", "amount": 900}), JSON_HEADERS),
    ("amount=900", {**FORM, "x-apollo-operation-name": "ProfileQuery"}),
    ("amount=900", {**FORM, "X-FB-Friendly-Name": "ProfileQuery"}),
]


@pytest.mark.parametrize(("body", "headers"), ELSEWHERE_THAN_META)
def test_a_page_cannot_pass_a_write_off_as_a_read_by_naming_it_so(body: str, headers: dict[str, str]) -> None:
    assert not reads(headers=headers, body=body, meta=False)


@pytest.mark.parametrize("body", ["operationName=ProfileQuery&variables=%7B%7D", json.dumps({"query": "{ viewer { name } }"})])
def test_a_read_only_site_has_no_declared_reads_outside_the_sites_of_meta(body: str) -> None:
    headers = JSON_HEADERS if body.startswith("{") else FORM
    call = {"method": "POST", "resource_type": "Fetch", "same_origin": True, "headers": headers, "body": body}
    assert read_verdict(**call) == "read" and read_verdict(**call, read_only=True) == "no_declaration"
    assert read_verdict(**call, read_only=True, meta=True) == "read"


@pytest.mark.parametrize(
    ("address", "meta"),
    [
        ("https://www.instagram.com/", True),
        ("https://facebook.com/", True),
        ("http://www.facebook.com/", False),
        ("https://xfacebook.example.test/", False),
        ("https://facebook.com.example.test/", False),
    ],
)
def test_the_sites_of_meta_are_recognised_by_their_whole_host(address: str, meta: bool) -> None:
    assert is_meta_site(origin_of_url(address)) is meta
