import asyncio
from collections import defaultdict


class Events:
    def __init__(self):
        self._queues: defaultdict[str, set[asyncio.Queue]] = defaultdict(set)

    def subscribe(self, user_id: str) -> asyncio.Queue:
        queue = asyncio.Queue()
        self._queues[user_id].add(queue)
        return queue

    def unsubscribe(self, user_id: str, queue: asyncio.Queue) -> None:
        self._queues[user_id].discard(queue)
        if not self._queues[user_id]:
            del self._queues[user_id]

    def publish(self, user_id: str, event: dict) -> None:
        for queue in self._queues.get(user_id, ()):
            queue.put_nowait(event)
