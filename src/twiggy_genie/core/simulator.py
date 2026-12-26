import asyncio
import logging
import time

from sqlalchemy import select, update

from twiggy_genie.core.events import Events
from twiggy_genie.core.orders import STATUSES
from twiggy_genie.db import Database, Order

log = logging.getLogger(__name__)


class Simulator:
    # one task per live order, so an idle server never touches the database
    def __init__(self, db: Database, events: Events, step_seconds: float):
        self.db = db
        self.events = events
        self.step_seconds = step_seconds
        self._tasks: dict[str, asyncio.Task] = {}

    async def track(self, order_id: str) -> None:
        if order_id not in self._tasks:
            task = asyncio.create_task(self._run(order_id))
            self._tasks[order_id] = task
            task.add_done_callback(lambda _: self._tasks.pop(order_id, None))

    async def resume(self) -> None:
        async with self.db.session() as s:
            ids = await s.scalars(select(Order.id).where(Order.status.in_(STATUSES[:-1])))
            for order_id in ids.all():
                await self.track(order_id)

    async def stop(self) -> None:
        for task in list(self._tasks.values()):
            task.cancel()

    async def _run(self, order_id: str) -> None:
        while True:
            await asyncio.sleep(self.step_seconds)
            try:
                status = await self.advance(order_id)
            except Exception:
                log.exception("could not advance order %s", order_id)
                continue
            if status in (None, STATUSES[-1]):
                return

    async def advance(self, order_id: str) -> str | None:
        async with self.db.session() as s:
            order = await s.get(Order, order_id)
            if not order or order.status not in STATUSES[:-1]:
                return None
            following = STATUSES[STATUSES.index(order.status) + 1]
            changed = await s.execute(
                update(Order)
                .where(Order.id == order_id, Order.status == order.status)
                .values(status=following, updated_at=time.time())
            )
            await s.commit()
            if changed.rowcount != 1:
                return None
        self.events.publish(order.user_id, {"type": "order", "order_id": order_id, "status": following})
        return following
