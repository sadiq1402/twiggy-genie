import asyncio

import pytest

from twiggy_genie.core import cart, orders
from twiggy_genie.core.errors import CommerceError
from twiggy_genie.core.events import Events
from twiggy_genie.core.rules import Limits
from twiggy_genie.core.simulator import Simulator
from twiggy_genie.db import Confirmation, Restaurant


async def code_of(awaitable):
    with pytest.raises(CommerceError) as error:
        await awaitable
    return error.value.code


async def previewed(session, user, quantity=1):
    await cart.add(session, user, "D0001", quantity)
    return await orders.preview(session, user)


async def test_preview_then_place(session, make_user):
    user = await make_user()
    preview = await previewed(session, user)
    assert (preview.total, preview.address, preview.high_value) == (343, "Bengaluru centre", False)
    order = await orders.place(session, user, preview.confirmation_id)
    assert (order.status, order.total, order.restaurant_id) == ("PLACED", 343, "R001")
    assert (await cart.view(session, user)).items == []


async def test_empty_cart_cannot_be_previewed(session, make_user):
    assert await code_of(orders.preview(session, await make_user())) == "empty_cart"


async def test_made_up_id_is_rejected(session, make_user):
    user = await make_user()
    await cart.add(session, user, "D0001", 1)
    assert await code_of(orders.place(session, user, "cnf_made_up")) == "invalid_confirmation"


async def test_id_works_once(session, make_user):
    user = await make_user()
    preview = await previewed(session, user)
    await orders.place(session, user, preview.confirmation_id)
    assert await code_of(orders.place(session, user, preview.confirmation_id)) == "confirmation_used"


async def test_expired_id(session, make_user):
    user = await make_user()
    preview = await previewed(session, user)
    (await session.get(Confirmation, preview.confirmation_id)).expires_at = 0
    await session.commit()
    assert await code_of(orders.place(session, user, preview.confirmation_id)) == "confirmation_expired"


async def test_changed_cart_voids_the_preview(session, make_user):
    user = await make_user()
    preview = await previewed(session, user)
    await cart.add(session, user, "D0001", 1)
    assert await code_of(orders.place(session, user, preview.confirmation_id)) == "cart_changed"


async def test_another_users_id_reads_as_invalid(session, make_user):
    owner, other = await make_user(), await make_user()
    preview = await previewed(session, owner)
    await cart.add(session, other, "D0001", 1)
    assert await code_of(orders.place(session, other, preview.confirmation_id)) == "invalid_confirmation"


async def test_concurrent_place_makes_one_order(db, session, make_user):
    user = await make_user()
    preview = await previewed(session, user)

    async def attempt():
        async with db.session() as s:
            return await orders.place(s, user, preview.confirmation_id)

    results = await asyncio.gather(attempt(), attempt(), return_exceptions=True)
    assert sum(not isinstance(r, Exception) for r in results) == 1
    assert len(await orders.history(session, user)) == 1


async def test_restaurant_closing_after_preview(session, make_user):
    user = await make_user()
    preview = await previewed(session, user)
    (await session.get(Restaurant, "R001")).is_open = False
    await session.commit()
    assert await code_of(orders.place(session, user, preview.confirmation_id)) == "restaurant_closed"


async def test_high_value_needs_acknowledgement(session, make_user):
    user = await make_user()
    preview = await previewed(session, user, quantity=6)
    assert preview.high_value and preview.total > 2000
    cid = preview.confirmation_id
    assert await code_of(orders.place(session, user, cid)) == "high_value_unconfirmed"
    order = await orders.place(session, user, cid, acknowledge_high_value=True)
    assert order.total == 2058


async def test_tightened_limit_blocks_preview(session, make_user):
    user = await make_user()
    await cart.add(session, user, "D0003", 1)
    await cart.add_limits(session, user, Limits(exclude_allergens=["gluten"]))
    assert await code_of(orders.preview(session, user)) == "blocked_dish"


async def test_lifecycle(db, session, make_user):
    user = await make_user()
    preview = await previewed(session, user)
    order = await orders.place(session, user, preview.confirmation_id)
    events = Events()
    queue = events.subscribe(user.id)
    simulator = Simulator(db, events, step_seconds=0)
    await simulator.track(order.id)
    seen = [(await queue.get())["status"] for _ in range(4)]
    assert seen == ["ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
    assert (await orders.track(session, user)).status == "DELIVERED"


async def test_cancel_only_before_preparing(db, session, make_user):
    user = await make_user()
    first = await orders.place(session, user, (await previewed(session, user)).confirmation_id)
    assert (await orders.cancel(session, user, first.id)).status == "CANCELLED"
    assert await code_of(orders.cancel(session, user, first.id)) == "too_late"

    second = await orders.place(session, user, (await previewed(session, user)).confirmation_id)
    simulator = Simulator(db, Events(), step_seconds=0)
    await simulator.advance(second.id)
    await simulator.advance(second.id)
    assert await code_of(orders.cancel(session, user, second.id)) == "too_late"
    assert await simulator.advance(first.id) is None


async def test_orders_are_per_user(session, make_user):
    owner, other = await make_user(), await make_user()
    order = await orders.place(session, owner, (await previewed(session, owner)).confirmation_id)
    assert await code_of(orders.track(session, other, order.id)) == "not_found"
    assert await code_of(orders.cancel(session, other, order.id)) == "not_found"
    assert await code_of(orders.track(session, other)) == "not_found"


async def test_a_new_preview_voids_the_old_one(db, session, make_user):
    user = await make_user()
    first = await previewed(session, user)
    second = await orders.preview(session, user)

    async def attempt(cid):
        async with db.session() as s:
            return await orders.place(s, user, cid)

    results = await asyncio.gather(
        attempt(first.confirmation_id), attempt(second.confirmation_id), return_exceptions=True
    )
    assert sum(not isinstance(r, Exception) for r in results) == 1
    assert len(await orders.history(session, user)) == 1


async def test_placing_clears_stated_limits(session, make_user):
    user = await make_user()
    await cart.add(session, user, "D0001", 1, limits=Limits(max_total=900))
    preview = await orders.preview(session, user)
    await orders.place(session, user, preview.confirmation_id)
    assert (await cart.view(session, user)).limits == Limits()
