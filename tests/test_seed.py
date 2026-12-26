from sqlalchemy import func, select

from twiggy_genie.db import Dish, Restaurant, normalize_url
from twiggy_genie.seed import seed


async def test_seed_loads_dataset_once(db):
    await seed(db)
    async with db.session() as s:
        assert await s.scalar(select(func.count()).select_from(Restaurant)) == 120
        assert await s.scalar(select(func.count()).select_from(Dish)) == 3000


async def test_seed_keeps_dataset_ids(db):
    async with db.session() as s:
        dish = await s.get(Dish, "D0001")
        assert dish.restaurant_id == "R001"
        assert dish.name == "Mysore Masala Dosa"


def test_neon_connection_string_is_accepted():
    url = normalize_url("postgresql://u:p@host/db?sslmode=require&channel_binding=require")
    assert url == "postgresql+asyncpg://u:p@host/db?ssl=require"
