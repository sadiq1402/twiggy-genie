import hashlib
import json
import secrets
import time
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from twiggy_genie.core import cart as carts
from twiggy_genie.core.clock import IST, now_ist
from twiggy_genie.core.common import get_cart, limits_of, store_limits
from twiggy_genie.core.errors import CommerceError
from twiggy_genie.core.locks import per_user
from twiggy_genie.core.rules import Limits, block_reason, is_open
from twiggy_genie.core.schemas import CartView, OrderLine, OrderView, Preview
from twiggy_genie.db import Confirmation, Order, Restaurant, User

CONFIRMATION_SECONDS = 300
STATUSES = ("PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED")
CANCELLABLE = ("PLACED", "ACCEPTED")


def _hash(view: CartView, user: User) -> str:
    content = [view.restaurant_id, user.lat, user.lng]
    content += sorted((line.dish_id, line.quantity, line.unit_price) for line in view.items)
    return hashlib.sha256(json.dumps(content).encode()).hexdigest()


async def _check_cart(s: AsyncSession, user: User) -> CartView:
    view = await carts.view(s, user)
    if not view.items:
        raise CommerceError("empty_cart", "The cart is empty")
    restaurant = await s.get(Restaurant, view.restaurant_id)
    if not is_open(restaurant, now_ist()):
        raise CommerceError("restaurant_closed", f"{restaurant.name} is closed")
    limits = limits_of(await get_cart(s, user))
    for _, dish in await carts.cart_rows(s, user):
        if dish.restaurant_id != view.restaurant_id:
            raise CommerceError("other_restaurant", "The cart mixes restaurants. Remove one.")
        reason = block_reason(dish, user.diet, user.allergens, limits)
        if reason:
            raise CommerceError("blocked_dish", f"{dish.name} {reason}. Remove it first.")
    if limits.max_total is not None and view.total > limits.max_total:
        raise CommerceError("over_spend_cap", f"Total {view.total} is over the cap of {limits.max_total}")
    return view


async def _expire_confirmations(s: AsyncSession, user: User) -> None:
    await s.execute(
        update(Confirmation)
        .where(Confirmation.user_id == user.id, Confirmation.used_at.is_(None))
        .values(expires_at=0)
    )


@per_user
async def preview(s: AsyncSession, user: User) -> Preview:
    view = await _check_cart(s, user)
    # only the newest preview can place, so one cart cannot become two orders
    await _expire_confirmations(s, user)
    confirmation = Confirmation(
        id=f"cnf_{secrets.token_urlsafe(18)}",
        user_id=user.id,
        cart_hash=_hash(view, user),
        expires_at=time.time() + CONFIRMATION_SECONDS,
    )
    s.add(confirmation)
    await s.commit()
    return Preview(
        confirmation_id=confirmation.id,
        expires_in_seconds=CONFIRMATION_SECONDS,
        cart=view,
        total=view.total,
        eta_minutes=view.eta_minutes,
        address=user.address_label,
        high_value=view.high_value,
        warnings=view.warnings,
    )


@per_user
async def place(
    s: AsyncSession, user: User, confirmation_id: str, acknowledge_high_value: bool = False
) -> OrderView:
    confirmation = await s.get(Confirmation, confirmation_id, populate_existing=True)
    if not confirmation or confirmation.user_id != user.id:
        raise CommerceError("invalid_confirmation", "Call preview_order and use the id it returns")
    if confirmation.used_at is not None:
        raise CommerceError("confirmation_used", "This confirmation id has already placed an order")
    if confirmation.expires_at < time.time():
        raise CommerceError("confirmation_expired", "Preview the order again")
    view = await _check_cart(s, user)
    if _hash(view, user) != confirmation.cart_hash:
        raise CommerceError("cart_changed", "The cart changed since the preview. Preview it again.")
    if view.high_value and not acknowledge_high_value:
        raise CommerceError(
            "high_value_unconfirmed",
            f"Total {view.total} is above 2000. Ask the user to confirm the amount, "
            "then retry with acknowledge_high_value=true.",
        )
    claimed = await s.execute(
        update(Confirmation)
        .where(Confirmation.id == confirmation_id, Confirmation.used_at.is_(None))
        .values(used_at=time.time())
    )
    if claimed.rowcount != 1:
        await s.rollback()
        raise CommerceError("confirmation_used", "This confirmation id has already placed an order")
    order = Order(
        user_id=user.id,
        restaurant_id=view.restaurant_id,
        items=[OrderLine(**line.model_dump()).model_dump() for line in view.items],
        total=view.total,
        eta_minutes=view.eta_minutes,
        address_label=user.address_label,
        status=STATUSES[0],
    )
    s.add(order)
    cart = await get_cart(s, user)
    await carts.empty(s, cart)
    store_limits(cart, Limits())
    await _expire_confirmations(s, user)
    await s.commit()
    return await _view(s, order)


async def _view(s: AsyncSession, order: Order) -> OrderView:
    restaurant = await s.get(Restaurant, order.restaurant_id)
    return OrderView(
        id=order.id,
        restaurant_id=order.restaurant_id,
        restaurant_name=restaurant.name,
        items=order.items,
        total=order.total,
        status=order.status,
        eta_minutes=order.eta_minutes,
        address=order.address_label,
        placed_at=datetime.fromtimestamp(order.created_at, IST).isoformat(timespec="seconds"),
    )


async def _own_order(s: AsyncSession, user: User, order_id: str | None) -> Order:
    stmt = select(Order).where(Order.user_id == user.id).order_by(Order.created_at.desc())
    if order_id:
        stmt = stmt.where(Order.id == order_id)
    order = await s.scalar(stmt.limit(1).execution_options(populate_existing=True))
    if not order:
        raise CommerceError("not_found", "No such order")
    return order


async def track(s: AsyncSession, user: User, order_id: str | None = None) -> OrderView:
    return await _view(s, await _own_order(s, user, order_id))


async def cancel(s: AsyncSession, user: User, order_id: str) -> OrderView:
    order = await _own_order(s, user, order_id)
    changed = await s.execute(
        update(Order)
        .where(Order.id == order.id, Order.status.in_(CANCELLABLE))
        .values(status="CANCELLED", updated_at=time.time())
    )
    await s.commit()
    if changed.rowcount != 1:
        raise CommerceError("too_late", "The order can only be cancelled before it is being prepared")
    return await track(s, user, order_id)


async def history(s: AsyncSession, user: User, limit: int = 5) -> list[OrderView]:
    stmt = select(Order).where(Order.user_id == user.id).order_by(Order.created_at.desc())
    return [await _view(s, order) for order in await s.scalars(stmt.limit(max(1, min(limit, 20))))]
