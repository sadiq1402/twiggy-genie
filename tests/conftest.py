import os

os.environ["CLOCK_OVERRIDE"] = "13:00"

import pytest
import pytest_asyncio

from twiggy_genie.core.geo import CENTRES
from twiggy_genie.db import Database, User
from twiggy_genie.seed import seed


@pytest_asyncio.fixture
async def db(tmp_path):
    database = Database(f"sqlite+aiosqlite:///{tmp_path}/test.db")
    await database.create_all()
    await seed(database)
    yield database
    await database.dispose()


@pytest.fixture
def make_user(db):
    async def make(diet="veg", allergens=(), city="Bengaluru", budget=500):
        lat, lng = CENTRES[city]
        user = User(
            diet=diet,
            allergens=list(allergens),
            city=city,
            budget=budget,
            address_label=f"{city} centre",
            lat=lat,
            lng=lng,
        )
        async with db.session() as s, s.begin():
            s.add(user)
        return user

    return make


@pytest_asyncio.fixture
async def session(db):
    async with db.session() as s:
        yield s
