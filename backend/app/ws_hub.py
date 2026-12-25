import asyncio
from collections import deque
from dataclasses import dataclass, field
import logging

from fastapi import WebSocket

logger = logging.getLogger("krikbuzz.ws")


@dataclass(eq=False)
class ClientConn:
    ws: WebSocket
    replaying: bool = True
    last_sent_seq: int = 0
    buffer: deque[dict] = field(default_factory=deque)


class MatchWSHub:
    """In-memory WebSocket hub keyed by match_id (swappable with Redis Pub/Sub for G1)."""

    def __init__(self) -> None:
        self._rooms: dict[str, set[ClientConn]] = {}

    def register(self, match_id: str, ws: WebSocket, initial_since: int) -> ClientConn:
        client = ClientConn(ws=ws, replaying=True, last_sent_seq=initial_since)
        self._rooms.setdefault(match_id, set()).add(client)
        return client

    def unregister(self, match_id: str, client: ClientConn) -> None:
        room = self._rooms.get(match_id)
        if not room:
            return
        room.discard(client)
        if not room:
            self._rooms.pop(match_id, None)

    async def finish_replay(
        self, match_id: str, client: ClientConn, missed_balls: list[dict]
    ) -> None:
        """
        1. Sends DB balls strictly after `since` in ascending seq order.
        2. Drains any live events buffered during the DB query, deduplicating seq <= last_sent_seq.
        3. Flips replaying=False with zero await points in between (no gaps, no duplicates).
        """
        try:
            for ball in missed_balls:
                seq = ball["seq"]
                if seq <= client.last_sent_seq:
                    continue
                await asyncio.wait_for(client.ws.send_json(ball), timeout=2.0)
                client.last_sent_seq = seq

            while client.buffer:
                msg = client.buffer.popleft()
                if msg.get("type") == "ball":
                    seq = msg.get("seq", 0)
                    if seq <= client.last_sent_seq:
                        continue
                    await asyncio.wait_for(client.ws.send_json(msg), timeout=2.0)
                    client.last_sent_seq = seq
                else:
                    await asyncio.wait_for(client.ws.send_json(msg), timeout=2.0)

            # No await between empty-buffer check and switching to live mode
            client.replaying = False
        except Exception:
            self.unregister(match_id, client)
            raise

    async def broadcast(self, match_id: str, message: dict) -> None:
        room = self._rooms.get(match_id)
        if not room:
            return

        is_ball = message.get("type") == "ball"
        msg_seq = message.get("seq", 0)

        live_targets: list[ClientConn] = []
        for client in list(room):
            if client.replaying:
                client.buffer.append(message)
            else:
                if is_ball and msg_seq <= client.last_sent_seq:
                    continue
                live_targets.append(client)

        if not live_targets:
            return

        results = await asyncio.gather(
            *(self._safe_send(c, message, is_ball, msg_seq) for c in live_targets),
            return_exceptions=False,
        )
        for client, ok in zip(live_targets, results):
            if not ok:
                self.unregister(match_id, client)

    async def _safe_send(
        self, client: ClientConn, message: dict, is_ball: bool, msg_seq: int
    ) -> bool:
        try:
            await asyncio.wait_for(client.ws.send_json(message), timeout=1.0)
            if is_ball and msg_seq > client.last_sent_seq:
                client.last_sent_seq = msg_seq
            return True
        except Exception:
            return False

    def client_count(self, match_id: str) -> int:
        return len(self._rooms.get(match_id, set()))


ws_hub = MatchWSHub()