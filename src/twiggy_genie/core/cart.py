from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from twiggy_genie.core.clock import now_ist
from twiggy_genie.core.common import (
    HIGH_VALUE,
    allergy_warnings,
    distance_km,
    get_cart,
    limits_of,
    store_limits,
    tighten_cart,
)
from twiggy_genie.core.errors import CommerceError
from twiggy_genie.core.geo import eta_minutes
from twiggy_genie.core.locks import per_user
from twiggy_genie.core.rules import Limits, block_reason, is_open
from twiggy_genie.core.schemas import CartLine, CartView
from twiggy_genie.db import Cart, CartItem, Dish, Restaurant, User

MAX_QUANTITY = 50


async def cart_rows(s: AsyncSession, user: User) -> list[tuple[CartItem, Dish]]:
    stmt = (
        select(CartItem, Dish)
        .join(Dish, CartItem.dish_id == Dish.id)
        .where(CartItem.user_id == user.id)
        .order_by(CartItem.added_at, CartItem.dish_id)
        .execution_options(populate_existing=True)
    )
    return [(item, dish) for item, dish in (await s.execute(stmt)).all()]


async def empty(s: AsyncSession, cart: Cart) -> None:
    # stated limits stay, so emptying and refilling a cart can never loosen them
    await s.execute(delete(CartItem).where(CartItem.user_id == cart.user_id))
    cart.restaurant_id = None


@per_user
async def view(s: AsyncSession, user: User) -> CartView:
    cart = await get_cart(s, user)
    limits = limits_of(cart)
    rows = await cart_rows(s, user)
    lines = [
        CartLine(
            dish_id=dish.id,
            name=dish.name,
            quantity=item.quantity,
            unit_price=dish.price,
            line_total=dish.price * item.quantity,
            veg_type=dish.veg_type,
            blocked_reason=block_reason(dish, user.diet, user.allergens, limits),
        )
        for item, dish in rows
    ]
    total = sum(line.line_total for line in lines)
    restaurant = await s.get(Restaurant, cart.restaurant_id) if cart.restaurant_id else None
    eta = None
    warnings = allergy_warnings(user, limits)
    if rows:
        eta = eta_minutes(max(d.prep_minutes for _, d in rows), distance_km(user, restaurant))
        if not is_open(restaurant, now_ist()):
            warnings.append(f"{restaurant.name} is closed now.")
        warnings += [
            f"{line.name} {line.blocked_reason}. Remove it." for line in lines if line.blocked_reason
        ]
    if limits.max_total is not None and total > limits.max_total:
        warnings.append(f"Total {total} is over the spend cap of {limits.max_total}.")
    elif total > user.budget:
        warnings.append(f"Total {total} is over the usual budget of {user.budget}.")
    return CartView(
        restaurant_id=cart.restaurant_id,
        restaurant_name=restaurant.name if restaurant else None,
        items=lines,
        total=total,
        eta_minutes=eta,
        limits=limits,
        budget=user.budget,
        over_budget=total > user.budget,
        high_value=total > HIGH_VALUE,
        warnings=warnings,
    )


def _check_orderable(dish: Dish, restaurant: Restaurant, user: User, limits: Limits) -> None:
    if restaurant.city != user.city:
        raise CommerceError("out_of_area", f"{restaurant.name} does not deliver to {user.city}")
    if not is_open(restaurant, now_ist()):
        raise CommerceError("restaurant_closed", f"{restaurant.name} is closed")
    reason = block_reason(dish, user.diet, user.allergens, limits)
    if reason:
        raise CommerceError("blocked_dish", f"{dish.name} {reason}")


def _check_cap(total: int, limits: Limits) -> None:
    if limits.max_total is not None and total > limits.max_total:
        raise CommerceError("over_spend_cap", f"Total would be {total}, over the cap of {limits.max_total}")


@per_user
async def add(
    s: AsyncSession,
    user: User,
    dish_id: str,
    quantity: int = 1,
    replace_cart: bool = False,
    limits: Limits | None = None,
) -> CartView:
    cart = await tighten_cart(s, user, limits or Limits())
    active = limits_of(cart)
    if not 1 <= quantity <= MAX_QUANTITY:
        raise CommerceError("bad_quantity", f"Quantity must be 1 to {MAX_QUANTITY}")
    dish = await s.get(Dish, dish_id)
    if not dish:
        raise CommerceError("not_found", f"No dish {dish_id}")
    restaurant = await s.get(Restaurant, dish.restaurant_id)
    _check_orderable(dish, restaurant, user, active)

    rows = await cart_rows(s, user)
    switching = bool(rows) and cart.restaurant_id != dish.restaurant_id
    if switching and not replace_cart:
        raise CommerceError(
            "other_restaurant",
            "The cart has dishes from another restaurant. Ask the user, then retry with replace_cart=true.",
        )
    if switching:
        rows = []
    existing = next((item for item, d in rows if d.id == dish_id), None)
    new_quantity = quantity + (existing.quantity if existing else 0)
    if new_quantity > MAX_QUANTITY:
        raise CommerceError("bad_quantity", f"Quantity must be 1 to {MAX_QUANTITY}")
    _check_cap(sum(d.price * i.quantity for i, d in rows) + dish.price * quantity, active)

    if switching:
        await s.execute(delete(CartItem).where(CartItem.user_id == user.id))
    cart.restaurant_id = dish.restaurant_id
    if existing:
        existing.quantity = new_quantity
    else:
        s.add(CartItem(user_id=user.id, dish_id=dish_id, quantity=new_quantity))
    await s.commit()
    return await view(s, user)


@per_user
async def discard(s: AsyncSession, user: User) -> None:
    await empty(s, await get_cart(s, user))
    await s.commit()


@per_user
async def set_quantity(s: AsyncSession, user: User, dish_id: str, quantity: int) -> CartView:
    cart = await get_cart(s, user)
    limits = limits_of(cart)
    if not 0 <= quantity <= MAX_QUANTITY:
        raise CommerceError("bad_quantity", f"Quantity must be 0 to {MAX_QUANTITY}")
    rows = await cart_rows(s, user)
    match = next(((item, dish) for item, dish in rows if dish.id == dish_id), None)
    if not match:
        raise CommerceError("not_in_cart", f"Dish {dish_id} is not in the cart")
    item, dish = match
    if quantity > item.quantity:
        _check_orderable(dish, await s.get(Restaurant, dish.restaurant_id), user, limits)
        _check_cap(
            sum(d.price * i.quantity for i, d in rows) + dish.price * (quantity - item.quantity), limits
        )
    if quantity:
        item.quantity = quantity
    elif len(rows) == 1:
        await empty(s, cart)
    else:
        await s.delete(item)
    await s.commit()
    return await view(s, user)


@per_user
async def add_limits(s: AsyncSession, user: User, limits: Limits) -> CartView:
    await tighten_cart(s, user, limits)
    return await view(s, user)


@per_user
async def clear_limits(s: AsyncSession, user: User) -> CartView:
    cart = await get_cart(s, user)
    store_limits(cart, Limits())
    await s.commit()
    return await view(s, user)
