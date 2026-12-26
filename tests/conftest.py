import pytest_asyncio

from twiggy_genie.db import Database
from twiggy_genie.seed import seed


@pytest_asyncio.fixture
async def db(tmp_path):
    database = Database(f"sqlite+aiosqlite:///{tmp_path}/test.db")
    await database.create_all()
    await seed(database)
    yield database
    await database.dispose()
