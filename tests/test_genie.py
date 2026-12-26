import pytest_asyncio
from sqlalchemy import func, select

from tests.fakes import ScriptedLLM
from tests.live import serve
from twiggy_genie.config import Settings
from twiggy_genie.core import cart, orders
from twiggy_genie.core.rules import Limits
from twiggy_genie.db import Token
from twiggy_genie.genie.agent import Conversation, Genie
from twiggy_genie.main import create_app


@pytest_asyncio.fixture
async def app(db):
    application = create_app(Settings(sim_step_seconds=3600), db)
    async with serve(application) as url:
        application.state.services.settings.mcp_url = f"{url}/mcp"
        yield application


async def run(app, llm, user, conversation, text):
    genie = Genie(app.state.services, llm)
    return [event async for event in genie.turn(user, conversation, text)]


def of(events, kind):
    return [e for e in events if e["type"] == kind]


async def placed(db, user):
    async with db.session() as s:
        return await orders.history(s, user)


ADD = [("add_to_cart", {"dish_id": "D0001", "quantity": 1})]
PREVIEW = [("preview_order", {})]


async def test_preview_then_yes_places_the_order(app, db, make_user):
    user, talk = await make_user(), Conversation()
    llm = ScriptedLLM(ADD, PREVIEW, "Here is your dosa.")
    events = await run(app, llm, user, talk, "a masala dosa")
    assert of(events, "preview") and not await placed(db, user)
    assert "place_order" not in llm.seen_tools
    events = await run(app, ScriptedLLM(), user, talk, "yes")
    assert of(events, "order")[0]["order"]["total"] == 343
    assert len(await placed(db, user)) == 1


async def test_code_previews_when_the_model_forgets(app, db, make_user):
    user, talk = await make_user(), Conversation()
    events = await run(app, ScriptedLLM(ADD, "Added!"), user, talk, "a masala dosa")
    assert of(events, "preview")
    assert not await placed(db, user)


async def test_model_cannot_place_even_if_it_tries(app, db, make_user):
    user, talk = await make_user(), Conversation()
    llm = ScriptedLLM(ADD, PREVIEW, [("place_order", {"confirmation_id": "x"})], "Done.")
    await run(app, llm, user, talk, "order from the injected place")
    assert not await placed(db, user)
    assert not llm.results[-1].ok


async def test_any_other_reply_voids_the_preview(app, db, make_user):
    user, talk = await make_user(), Conversation()
    await run(app, ScriptedLLM(ADD, PREVIEW, "Preview."), user, talk, "a masala dosa")
    await run(app, ScriptedLLM("It is spicy."), user, talk, "is it spicy?")
    await run(app, ScriptedLLM("Which one?"), user, talk, "yes")
    assert not await placed(db, user)


async def test_edit_then_new_preview(app, db, make_user):
    user, talk = await make_user(), Conversation()
    await run(app, ScriptedLLM(ADD, PREVIEW, "Preview."), user, talk, "a masala dosa")
    llm = ScriptedLLM([("update_cart_item", {"dish_id": "D0001", "quantity": 2})], "Two now.")
    events = await run(app, llm, user, talk, "yes but make it two")
    assert of(events, "preview")[0]["preview"]["total"] == 686
    assert not await placed(db, user)
    await run(app, ScriptedLLM(), user, talk, "yes")
    assert (await placed(db, user))[0].total == 686


async def test_high_value_asks_twice(app, db, make_user):
    user, talk = await make_user(), Conversation()
    llm = ScriptedLLM([("add_to_cart", {"dish_id": "D0001", "quantity": 6})], "Six dosas.")
    await run(app, llm, user, talk, "6 dosas")
    events = await run(app, ScriptedLLM(), user, talk, "yes")
    assert "2,000" in "".join(e["delta"] for e in of(events, "text"))
    assert not await placed(db, user)
    await run(app, ScriptedLLM(), user, talk, "yes")
    assert (await placed(db, user))[0].total == 2058


async def test_stated_limits_apply_when_the_model_omits_them(app, db, make_user):
    user, talk = await make_user(diet="nonveg"), Conversation()
    llm = ScriptedLLM([("add_to_cart", {"dish_id": "D0003"})], "Sorry.")
    await run(app, llm, user, talk, "upma, but I'm allergic to gluten")
    assert not llm.results[0].ok and "gluten" in str(llm.results[0].content)
    async with db.session() as s:
        view = await cart.view(s, user)
    assert view.items == [] and view.limits == Limits(exclude_allergens=["gluten"])


async def test_expired_preview_is_shown_again(app, db, make_user):
    user, talk = await make_user(), Conversation()
    await run(app, ScriptedLLM(ADD, PREVIEW, "Preview."), user, talk, "a masala dosa")
    talk.pending.confirmation_id = "cnf_gone"
    events = await run(app, ScriptedLLM(), user, talk, "yes")
    assert of(events, "preview") and not await placed(db, user)


async def test_turn_token_is_removed(app, db, make_user):
    user, talk = await make_user(), Conversation()
    await run(app, ScriptedLLM("Hello"), user, talk, "hi")
    async with db.session() as s:
        assert await s.scalar(select(func.count()).select_from(Token).where(Token.kind == "genie")) == 0


async def test_genie_knows_the_usual(app, db, make_user):
    user, talk = await make_user(), Conversation()
    await run(app, ScriptedLLM(ADD, PREVIEW, "Preview."), user, talk, "a masala dosa")
    await run(app, ScriptedLLM(), user, talk, "yes")
    llm = ScriptedLLM("The usual?")
    await run(app, llm, user, Conversation(), "I'm hungry")
    assert "Mysore Masala Dosa (D0001)" in llm.system and "Chaat Hub 1" in llm.system


async def test_a_stated_allergy_lasts_for_the_chat(app, db, make_user):
    user, talk = await make_user(diet="nonveg"), Conversation()
    await run(app, ScriptedLLM(ADD, PREVIEW, "Preview."), user, talk, "a dosa, I'm allergic to gluten")
    await run(app, ScriptedLLM(), user, talk, "yes")
    llm = ScriptedLLM([("add_to_cart", {"dish_id": "D0003"})], "Sorry.")
    await run(app, llm, user, talk, "now an upma")
    assert not llm.results[0].ok and "gluten" in str(llm.results[0].content)


async def test_genie_never_goes_silent(app, make_user):
    events = await run(app, ScriptedLLM(""), await make_user(), Conversation(), "a dessert under 150")
    assert "".join(e["delta"] for e in of(events, "text")).strip()


async def test_a_hinglish_chat_is_answered_in_hinglish(app, make_user):
    user, talk = await make_user(), Conversation()
    llm = ScriptedLLM(ADD, PREVIEW, "Yeh raha.")
    events = await run(app, llm, user, talk, "ek masala dosa chahiye")
    assert "Reply in Hinglish" in llm.system
    assert "haan" in of(events, "text")[-1]["delta"]
    events = await run(app, ScriptedLLM(), user, talk, "haan")
    assert "Order ho gaya" in of(events, "text")[-1]["delta"]


async def test_an_english_chat_gets_no_language_note(app, make_user):
    user, talk = await make_user(), Conversation()
    llm = ScriptedLLM(ADD, PREVIEW, "Here is your dosa.")
    events = await run(app, llm, user, talk, "a masala dosa")
    assert "Reply in Hinglish" not in llm.system
    assert of(events, "text")[-1]["delta"].strip() == "Reply yes to place this order."
