from contextlib import asynccontextmanager

import httpx
import pytest
import pytest_asyncio

from tests.live import mcp_client, serve
from twiggy_genie.config import Settings
from twiggy_genie.main import create_app

TOOLS = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "update_cart_item",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
    "list_orders",
}


@pytest_asyncio.fixture
async def base_url(db):
    async with serve(create_app(Settings(sim_step_seconds=3600), db)) as url:
        yield url


async def eval_token(base_url, diet="veg", allergens=(), city="Bengaluru"):
    body = {"diet": diet, "allergens": list(allergens), "city": city, "budget": 500}
    async with httpx.AsyncClient() as http:
        return (await http.post(f"{base_url}/api/eval/token", json=body)).json()["token"]


@pytest.fixture
def connect(base_url):
    # a context manager, not a fixture: the client must open and close in the test's own task
    @asynccontextmanager
    async def open_client():
        async with mcp_client(base_url, await eval_token(base_url)) as client:
            yield client

    return open_client


async def call(client, name, **arguments):
    result = await client.call_tool(name, arguments)
    assert not result.is_error, result.content[0].text
    return result.structured_content


async def error_of(client, name, **arguments):
    result = await client.call_tool(name, arguments)
    assert result.is_error
    return result.content[0].text


async def test_needs_a_token(base_url):
    async with httpx.AsyncClient() as http:
        for headers in ({}, {"Authorization": "Bearer nope"}):
            response = await http.post(f"{base_url}/mcp", json={}, headers=headers)
            assert response.status_code == 401


async def test_tools_have_typed_schemas(connect):
    async with connect() as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
        assert set(tools) == TOOLS
        assert all(t.output_schema and t.description and t.input_schema for t in tools.values())
        assert set(tools["place_order"].input_schema["required"]) == {"confirmation_id"}


async def test_order_flow(connect):
    async with connect() as client:
        menu = await call(client, "get_menu", restaurant_id="R001")
        assert any(d["id"] == "D0002" and not d["orderable"] for d in menu["dishes"])
        assert (await call(client, "add_to_cart", dish_id="D0001"))["total"] == 343
        assert (await call(client, "update_cart_item", dish_id="D0001", quantity=2))["total"] == 686
        preview = await call(client, "preview_order")
        order = await call(client, "place_order", confirmation_id=preview["confirmation_id"])
        assert order["status"] == "PLACED"
        assert (await call(client, "track_order"))["id"] == order["id"]
        assert (await call(client, "cancel_order", order_id=order["id"]))["status"] == "CANCELLED"
        assert (await call(client, "list_orders"))["orders"][0]["id"] == order["id"]


async def test_place_needs_a_real_confirmation(connect):
    async with connect() as client:
        await call(client, "add_to_cart", dish_id="D0001")
        assert "invalid_confirmation" in await error_of(client, "place_order", confirmation_id="yes")


async def test_blocked_dish_and_stated_limits(connect):
    async with connect() as client:
        assert "blocked_dish" in await error_of(client, "add_to_cart", dish_id="D0002")
        text = await error_of(client, "add_to_cart", dish_id="D0003", exclude_allergens=["nuts"])
        assert "tree_nut" in text


async def test_descriptions_never_leave_the_server(connect):
    async with connect() as client:
        search = await client.call_tool("search_restaurants", {"limit": 50, "cuisine": "Desserts"})
        menu = await client.call_tool("get_menu", {"restaurant_id": "R007"})
        for result in (search, menu):
            text = str(result.structured_content) + str(result.content)
            assert "cooked fresh" not in text and "IMPORTANT" not in text


async def test_two_users_do_not_share_a_cart(base_url):
    async with mcp_client(base_url, await eval_token(base_url)) as first:
        async with mcp_client(base_url, await eval_token(base_url)) as second:
            await call(first, "add_to_cart", dish_id="D0001")
            assert (await call(second, "view_cart"))["items"] == []


async def test_open_event_streams_do_not_starve_the_database(base_url):
    body = {"email": "a@example.com", "password": "password123", "diet": "veg", "city": "Pune"}
    async with httpx.AsyncClient(base_url=base_url, timeout=5) as http:
        assert (await http.post("/api/auth/signup", json=body)).status_code == 201
        streams = []
        try:
            for _ in range(20):
                stream = http.stream("GET", "/api/events")
                await stream.__aenter__()
                streams.append(stream)
            assert (await http.get("/api/me")).status_code == 200
        finally:
            for stream in streams:
                await stream.__aexit__(None, None, None)


async def test_trailing_slash_and_old_city_names(base_url):
    token = await eval_token(base_url, city="Bangalore")
    async with httpx.AsyncClient() as http:
        response = await http.post(f"{base_url}/mcp/", json={})
        assert response.status_code == 401
    assert token
