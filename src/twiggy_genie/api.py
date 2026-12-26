import asyncio
import json
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from twiggy_genie import auth
from twiggy_genie.core import cart, catalog, orders, suggest
from twiggy_genie.core.clock import now_ist
from twiggy_genie.core.geo import CENTRES, LOCALITIES
from twiggy_genie.core.rules import ALLERGENS, DIETS, Limits, normalize_allergens
from twiggy_genie.core.schemas import (
    CartView,
    Menu,
    OrderView,
    Preview,
    SearchQuery,
    SearchResult,
    Suggestions,
)
from twiggy_genie.db import Token, User
from twiggy_genie.services import Services

router = APIRouter()

SESSION_COOKIE = "session"
SESSION_TTL = 7 * 24 * 3600
EVAL_TTL = 30 * 24 * 3600
CITY_ALIASES = {
    "bangalore": "bengaluru",
    "bombay": "mumbai",
    "new delhi": "delhi",
    "madras": "chennai",
    "poona": "pune",
}


class ProfileFields(BaseModel):
    diet: Literal["veg", "jain", "eggetarian", "nonveg"]
    allergens: list[str] = Field(default_factory=list, max_length=20)
    city: str
    budget: int = Field(default=500, ge=1, le=100_000)

    @field_validator("city")
    @classmethod
    def known_city(cls, value: str) -> str:
        wanted = value.strip().lower()
        wanted = CITY_ALIASES.get(wanted, wanted)
        for city in CENTRES:
            if city.lower() == wanted:
                return city
        raise ValueError(f"city must be one of {', '.join(CENTRES)}")

    def clean_allergens(self) -> list[str]:
        known, unknown = normalize_allergens(self.allergens)
        return sorted(known | unknown)


class Profile(ProfileFields):
    name: str = ""
    locality: str | None = None

    def location(self) -> tuple[str, float, float]:
        if self.locality is None:
            return f"{self.city} centre", *CENTRES[self.city]
        if self.locality not in LOCALITIES[self.city]:
            raise HTTPException(422, f"Unknown locality for {self.city}")
        return f"{self.locality}, {self.city}", *LOCALITIES[self.city][self.locality]

    def apply(self, user: User) -> None:
        user.name, user.diet, user.city, user.budget = self.name, self.diet, self.city, self.budget
        user.allergens = self.clean_allergens()
        user.address_label, user.lat, user.lng = self.location()


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=200, pattern=r"^[^@\s]+@[^@\s]+$")
    password: str = Field(min_length=8, max_length=200)


class Signup(Profile, Credentials):
    pass


class Me(BaseModel):
    email: str | None
    name: str
    diet: str
    allergens: list[str]
    city: str
    budget: int
    address: str

    @classmethod
    def of(cls, user: User) -> "Me":
        return cls(
            email=user.email,
            name=user.name,
            diet=user.diet,
            allergens=user.allergens,
            city=user.city,
            budget=user.budget,
            address=user.address_label,
        )


class TokenLabel(BaseModel):
    label: str = Field(min_length=1, max_length=60)


class SearchFilters(BaseModel):
    query: str | None = None
    cuisine: str | None = None
    veg_only: bool = False
    max_price: int | None = None
    min_rating: float | None = None
    min_spice: int | None = None
    max_spice: int | None = None
    max_eta_minutes: int | None = None
    limit: int = Field(default=5, ge=1, le=50)


class NewItem(BaseModel):
    dish_id: str
    quantity: int = 1
    replace_cart: bool = False


class Quantity(BaseModel):
    quantity: int


class Placement(BaseModel):
    confirmation_id: str
    acknowledge_high_value: bool = False


def services(request: Request) -> Services:
    return request.app.state.services


Deps = Annotated[Services, Depends(services)]


async def db_session(deps: Deps):
    async with deps.db.session() as s:
        yield s


Db = Annotated[AsyncSession, Depends(db_session)]


async def _authenticate(request: Request, s: AsyncSession) -> tuple[Token, User]:
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        found = await auth.read_token(s, header[7:].strip())
        if found and found[0].kind == "session":
            found = None
    else:
        found = await auth.read_token(s, request.cookies.get(SESSION_COOKIE, ""))
        if found and found[0].kind != "session":
            found = None
    if not found:
        raise HTTPException(401, "Not signed in")
    return found


async def current_user(request: Request, s: Db) -> User:
    return (await _authenticate(request, s))[1]


async def web_user(request: Request, s: Db) -> User:
    # assistant tokens must not reach anything that could loosen the user's rules
    token, user = await _authenticate(request, s)
    if token.kind != "session":
        raise HTTPException(403, "Sign in on the website to do this")
    return user


async def streaming_user(request: Request, deps: Deps) -> User:
    # a yield dependency would hold its database connection until the stream closes
    async with deps.db.session() as s:
        return await web_user(request, s)


CurrentUser = Annotated[User, Depends(current_user)]
WebUser = Annotated[User, Depends(web_user)]
StreamingUser = Annotated[User, Depends(streaming_user)]


async def _start_session(s: AsyncSession, deps: Services, response: Response, user: User) -> None:
    token = await auth.issue_token(s, user.id, "session", ttl=SESSION_TTL)
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=SESSION_TTL,
        httponly=True,
        samesite="lax",
        secure=deps.settings.cookie_secure,
    )


@router.get("/health")
async def health() -> dict:
    return {"ok": True}


@router.get("/api/meta")
async def meta() -> dict:
    localities = {city: list(places) for city, places in LOCALITIES.items()}
    return {"diets": DIETS, "allergens": ALLERGENS, "localities": localities}


@router.post("/api/auth/signup", status_code=201)
async def signup(body: Signup, response: Response, s: Db, deps: Deps) -> Me:
    user = User(email=body.email.lower(), password_hash=auth.hash_password(body.password))
    body.apply(user)
    s.add(user)
    try:
        await s.commit()
    except IntegrityError:
        raise HTTPException(409, "That email is already registered") from None
    await _start_session(s, deps, response, user)
    return Me.of(user)


@router.post("/api/auth/login")
async def login(body: Credentials, request: Request, response: Response, s: Db, deps: Deps) -> Me:
    email = body.email.lower()
    limit: auth.RateLimit = request.app.state.login_limit
    # keyed on the caller too, so strangers cannot lock someone else out
    caller = f"{request.client.host if request.client else ''} {email}"
    if not limit.allowed(caller):
        raise HTTPException(429, "Too many failed attempts. Try again in a few minutes.")
    user = await s.scalar(select(User).where(User.email == email))
    stored = user.password_hash if user else auth.DUMMY_HASH
    if not auth.verify_password(stored, body.password) or not user:
        limit.record(caller)
        raise HTTPException(401, "Wrong email or password")
    await _start_session(s, deps, response, user)
    return Me.of(user)


@router.post("/api/auth/logout", status_code=204)
async def logout(request: Request, response: Response, s: Db) -> None:
    raw = request.cookies.get(SESSION_COOKIE, "")
    await s.execute(delete(Token).where(Token.hash == auth.token_hash(raw)))
    await s.commit()
    response.delete_cookie(SESSION_COOKIE)


@router.post("/api/eval/token")
async def eval_token(body: ProfileFields, request: Request, s: Db) -> dict:
    limit: auth.RateLimit = request.app.state.eval_limit
    if not limit.allowed("all"):
        raise HTTPException(429, "Too many test users. Try again in a minute.")
    limit.record("all")
    user = User()
    Profile(**body.model_dump()).apply(user)
    s.add(user)
    await s.commit()
    return {"token": await auth.issue_token(s, user.id, "eval", ttl=EVAL_TTL)}


@router.get("/api/me")
async def me(user: CurrentUser) -> Me:
    return Me.of(user)


@router.put("/api/profile")
async def update_profile(body: Profile, user: WebUser, s: Db) -> Me:
    if body.city != user.city:
        await cart.discard(s, user)
    body.apply(user)
    s.add(user)
    await s.commit()
    return Me.of(user)


@router.get("/api/tokens")
async def list_tokens(user: WebUser, s: Db) -> list[dict]:
    stmt = select(Token).where(Token.user_id == user.id, Token.kind == "mcp").order_by(Token.created_at)
    return [{"id": t.hash[:16], "label": t.label, "created_at": t.created_at} for t in await s.scalars(stmt)]


@router.post("/api/tokens", status_code=201)
async def create_token(body: TokenLabel, user: WebUser, s: Db) -> dict:
    return {"token": await auth.issue_token(s, user.id, "mcp", label=body.label)}


@router.delete("/api/tokens/{token_id}", status_code=204)
async def revoke_token(token_id: str, user: WebUser, s: Db) -> None:
    await s.execute(
        delete(Token).where(
            Token.user_id == user.id, Token.kind == "mcp", Token.hash.startswith(token_id, autoescape=True)
        )
    )
    await s.commit()


@router.get("/api/restaurants")
async def search_restaurants(q: Annotated[SearchFilters, Query()], user: CurrentUser, s: Db) -> SearchResult:
    return await catalog.search(s, user, SearchQuery(**q.model_dump()))


@router.get("/api/restaurants/{restaurant_id}/menu")
async def get_menu(restaurant_id: str, user: CurrentUser, s: Db) -> Menu:
    return await catalog.menu(s, user, restaurant_id)


@router.get("/api/suggestions")
async def suggestions(user: CurrentUser, s: Db) -> Suggestions:
    return await suggest.suggestions(s, user, now_ist())


@router.get("/api/cart")
async def view_cart(user: CurrentUser, s: Db) -> CartView:
    return await cart.view(s, user)


@router.post("/api/cart/items")
async def add_item(body: NewItem, user: CurrentUser, s: Db) -> CartView:
    return await cart.add(s, user, body.dish_id, body.quantity, body.replace_cart)


@router.put("/api/cart/items/{dish_id}")
async def set_item(dish_id: str, body: Quantity, user: CurrentUser, s: Db) -> CartView:
    return await cart.set_quantity(s, user, dish_id, body.quantity)


@router.delete("/api/cart/limits")
async def clear_limits(request: Request, user: WebUser, s: Db) -> CartView:
    talk = request.app.state.conversations.get(user.id)
    if talk:
        talk.limits = Limits()
    return await cart.clear_limits(s, user)


@router.post("/api/orders/preview")
async def preview_order(user: CurrentUser, s: Db) -> Preview:
    return await orders.preview(s, user)


@router.post("/api/orders", status_code=201)
async def place_order(body: Placement, user: CurrentUser, deps: Deps) -> OrderView:
    return await deps.place_order(user, body.confirmation_id, body.acknowledge_high_value)


@router.get("/api/orders")
async def list_orders(user: CurrentUser, s: Db) -> list[OrderView]:
    return await orders.history(s, user, limit=20)


@router.get("/api/orders/{order_id}")
async def track_order(order_id: str, user: CurrentUser, s: Db) -> OrderView:
    return await orders.track(s, user, order_id)


@router.post("/api/orders/{order_id}/cancel")
async def cancel_order(order_id: str, user: CurrentUser, s: Db) -> OrderView:
    return await orders.cancel(s, user, order_id)


@router.get("/api/events")
async def events(user: StreamingUser, deps: Deps) -> StreamingResponse:
    async def stream():
        queue = deps.events.subscribe(user.id)
        try:
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=15)
                    yield f"data: {json.dumps(event)}\n\n"
                except TimeoutError:
                    yield ": keep-alive\n\n"
        finally:
            deps.events.unsubscribe(user.id, queue)

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})
