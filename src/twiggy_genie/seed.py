import json
from pathlib import Path

from sqlalchemy import insert, select

from twiggy_genie.config import get_settings
from twiggy_genie.db import Database, Dish, Restaurant


async def seed(db: Database, data_dir: Path | None = None) -> None:
    data_dir = data_dir or get_settings().data_dir
    async with db.session() as s, s.begin():
        if await s.scalar(select(Restaurant.id).limit(1)):
            return
        for model, filename in ((Restaurant, "restaurants.json"), (Dish, "dishes.json")):
            rows = json.loads((data_dir / filename).read_text())
            await s.execute(insert(model), rows)
