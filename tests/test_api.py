import httpx
import pytest
import pytest_asyncio

from twiggy_genie.config import Settings
from twiggy_genie.main import create_app

PROFILE = {
    "diet": "veg",
    "allergens": ["nuts"],
    "city": "Bengaluru",
    "locality": "Indiranagar",
    "budget": 500,
}


@pytest.fixture
def app(db):
    return create_app(Settings(sim_step_seconds=3600, cookie_secure=False), db)


@pytest_asyncio.fixture
async def client_factory(app):
    clients = []

    def make(**kwargs):
        client = httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://test", **kwargs)
        clients.append(client)
        return client

    yield make
    for client in clients:
        await client.aclose()


@pytest.fixture
def client(client_factory):
    return client_factory()


async def signup(client, email="a@example.com"):
    return await client.post(
        "/api/auth/signup", json={"email": email, "password": "correct horse", **PROFILE}
    )


async def test_signup_login_logout(client):
    response = await signup(client)
    assert response.status_code == 201
    assert response.json()["allergens"] == ["peanut", "tree_nut"]
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert (await client.get("/api/me")).json()["email"] == "a@example.com"
    await client.post("/api/auth/logout")
    assert (await client.get("/api/me")).status_code == 401
    login = {"email": "a@example.com", "password": "correct horse"}
    assert (await client.post("/api/auth/login", json=login)).status_code == 200
    assert (await client.get("/api/me")).status_code == 200


async def test_wrong_password_and_duplicate_email(client):
    await signup(client)
    bad = {"email": "a@example.com", "password": "wrong password"}
    assert (await client.post("/api/auth/login", json=bad)).status_code == 401
    assert (await signup(client)).status_code == 409


async def test_repeated_failed_logins_are_throttled(client):
    await signup(client)
    bad = {"email": "a@example.com", "password": "wrong password"}
    codes = [(await client.post("/api/auth/login", json=bad)).status_code for _ in range(11)]
    assert codes[-1] == 429


async def test_eval_token_applies_the_profile(client):
    body = {"diet": "jain", "allergens": ["gluten"], "city": "Mumbai", "budget": 300}
    token = (await client.post("/api/eval/token", json=body)).json()["token"]
    me = (await client.get("/api/me", headers={"Authorization": f"Bearer {token}"})).json()
    assert (me["diet"], me["allergens"], me["city"], me["budget"]) == ("jain", ["gluten"], "Mumbai", 300)


@pytest.mark.parametrize("override", [{"diet": "vegan"}, {"city": "Paris"}, {"budget": 0}])
async def test_eval_token_rejects_bad_profiles(client, override):
    body = {"diet": "veg", "allergens": [], "city": "Delhi", "budget": 500, **override}
    assert (await client.post("/api/eval/token", json=body)).status_code == 422


async def test_assistant_token_cannot_change_the_rules(client, client_factory):
    await signup(client)
    token = (await client.post("/api/tokens", json={"label": "Cursor"})).json()["token"]
    outside = client_factory(headers={"Authorization": f"Bearer {token}"})
    assert (await outside.get("/api/cart")).status_code == 200
    assert (await outside.put("/api/profile", json={**PROFILE, "allergens": []})).status_code == 403
    assert (await outside.delete("/api/cart/limits")).status_code == 403
    assert (await outside.post("/api/tokens", json={"label": "x"})).status_code == 403


async def test_token_can_be_revoked(client, client_factory):
    await signup(client)
    token = (await client.post("/api/tokens", json={"label": "Cursor"})).json()["token"]
    listed = (await client.get("/api/tokens")).json()
    assert [t["label"] for t in listed] == ["Cursor"] and token not in str(listed)
    await client.delete(f"/api/tokens/{listed[0]['id']}")
    outside = client_factory(headers={"Authorization": f"Bearer {token}"})
    assert (await outside.get("/api/cart")).status_code == 401


async def test_order_over_rest_and_isolation(client, client_factory):
    await signup(client)
    added = await client.post("/api/cart/items", json={"dish_id": "D0001", "quantity": 1})
    assert added.json()["total"] == 343
    preview = (await client.post("/api/orders/preview")).json()
    order = (await client.post("/api/orders", json={"confirmation_id": preview["confirmation_id"]})).json()
    assert order["status"] == "PLACED"

    other = client_factory()
    await signup(other, "b@example.com")
    assert (await other.get(f"/api/orders/{order['id']}")).status_code == 404
    assert (await other.get("/api/orders")).json() == []


async def test_commerce_errors_are_readable(client):
    await signup(client)
    response = await client.post("/api/cart/items", json={"dish_id": "D0002", "quantity": 1})
    assert response.status_code == 409
    assert response.json()["code"] == "blocked_dish"


async def test_search_and_menu(client):
    await signup(client)
    found = (await client.get("/api/restaurants", params={"cuisine": "South Indian"})).json()
    assert found["restaurants"]
    menu = (await client.get("/api/restaurants/R001/menu")).json()
    assert len(menu["dishes"]) == 25


async def test_suggestions_need_sign_in_and_name_the_meal(client):
    assert (await client.get("/api/suggestions")).status_code == 401
    await signup(client)
    found = (await client.get("/api/suggestions")).json()
    assert found["label"] == "Lunch time" and found["dishes"]
