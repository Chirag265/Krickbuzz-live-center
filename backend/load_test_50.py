import asyncio
import json
import os
import time
import httpx
import websockets
from dotenv import load_dotenv

load_dotenv()

BASE_URL = os.getenv("BASE_URL", "http://127.0.0.1:8000").rstrip("/")
WS_BASE = BASE_URL.replace("https://", "wss://").replace("http://", "ws://")
ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")
NUM_CLIENTS = 50


async def wait_for_seq(ws, target_seq: int, timeout: float = 10.0) -> float:
    deadline = time.perf_counter() + timeout
    while True:
        remaining = deadline - time.perf_counter()
        if remaining <= 0:
            raise TimeoutError(f"Timed out waiting for seq={target_seq}")
        raw = await asyncio.wait_for(ws.recv(), timeout=remaining)
        msg = json.loads(raw)
        if msg.get("type") == "ball" and msg.get("seq") == target_seq:
            return time.perf_counter()


async def main():
    async with httpx.AsyncClient(base_url=BASE_URL, timeout=15.0) as client:
        match = (await client.get("/api/matches/demo")).json()
        start_seq = match["scoreboard"]["current_seq"]

        # Log in as admin so we can time an exact triggered delivery
        login = await client.post(
            "/api/auth/login",
            json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
        )
        assert login.status_code == 200, f"Admin login failed: {login.text}"
        admin_headers = {"Authorization": f"Bearer {login.json()['token']}"}

        print(f"Connecting {NUM_CLIENTS} WebSocket clients at since={start_seq}...")
        ws_url = f"{WS_BASE}/ws?matchId=demo&since={start_seq}"
        sockets = await asyncio.gather(
            *(websockets.connect(ws_url, open_timeout=10) for _ in range(NUM_CLIENTS))
        )
        print(f"All {len(sockets)} clients connected.")

        try:
            # Trigger 1 live ball and record timestamp right before request
            t_trigger = time.perf_counter()
            sim = await client.post("/api/matches/demo/simulate", headers=admin_headers)
            assert sim.status_code == 200, f"Simulate failed: {sim.status_code} {sim.text}"
            target_seq = sim.json()["ball"]["seq"]
            t_sim_done = time.perf_counter()

            # Measure when every single client receives target_seq
            arrivals = await asyncio.gather(
                *(wait_for_seq(ws, target_seq, timeout=10.0) for ws in sockets)
            )

            e2e_ms = sorted((t - t_trigger) * 1000 for t in arrivals)
            fanout_ms = (max(arrivals) - min(arrivals)) * 1000
            after_commit_ms = max(0.0, (max(arrivals) - t_sim_done) * 1000)

            print(f"\n--- 50-Client Results for seq={target_seq} ---")
            print(f"Delivered:          {len(arrivals)}/{NUM_CLIENTS}")
            print(f"Fan-out spread:     {fanout_ms:.1f} ms (first -> 50th client)")
            print(f"Post-DB broadcast:  {after_commit_ms:.1f} ms (after API returned)")
            print(f"Total E2E latency:  min={e2e_ms[0]:.1f}ms | p95={e2e_ms[47]:.1f}ms | max={e2e_ms[-1]:.1f}ms")
            assert fanout_ms < 1000, f"Fan-out exceeded 1s: {fanout_ms:.1f}ms"
        finally:
            await asyncio.gather(*(ws.close() for ws in sockets), return_exceptions=True)

        # Quick reconnect replay check (simulate 6s drop, expect exact next seq)
        print("\n--- Testing Reconnect Replay ---")
        await asyncio.sleep(6.0)
        async with websockets.connect(f"{WS_BASE}/ws?matchId=demo&since={target_seq}") as ws:
            first_msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=5.0))
            assert first_msg["type"] == "ball"
            assert first_msg["seq"] == target_seq + 1, (
                f"Expected seq={target_seq + 1}, got {first_msg['seq']}"
            )
        print(f"PASS: Reconnect replayed from seq={target_seq + 1} with zero gap!")


if __name__ == "__main__":
    asyncio.run(main())