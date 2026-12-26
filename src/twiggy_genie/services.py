from dataclasses import dataclass

from twiggy_genie.config import Settings
from twiggy_genie.core import orders
from twiggy_genie.core.events import Events
from twiggy_genie.core.schemas import OrderView
from twiggy_genie.core.simulator import Simulator
from twiggy_genie.db import Database, User


@dataclass
class Services:
    settings: Settings
    db: Database
    events: Events
    simulator: Simulator

    async def place_order(self, user: User, confirmation_id: str, acknowledge_high_value: bool) -> OrderView:
        async with self.db.session() as s:
            order = await orders.place(s, user, confirmation_id, acknowledge_high_value)
        await self.simulator.track(order.id)
        return order
