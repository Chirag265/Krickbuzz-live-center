import asyncio
import json
import websockets

WS_URL = "ws://127.0.0.1:8000/ws?matchId=demo"


async def main():
    seen = []
    # 1. Connect live and grab 3 balls
    async with websockets.connect(f"{WS_URL}&since=0") as ws:
        for _ in range(3):
            msg = json.loads(await ws.recv())
            assert msg["type"] == "ball", f"Unexpected type: {msg}"
            seen.append(msg["seq"])
            print(f"[LIVE] seq={msg['seq']} over={msg['ball_label']} runs={msg['total_runs']} wicket={msg['is_wicket']}")

    last_seq = seen[-1]
    print(f"\n--- Simulating network drop after seq={last_seq} for 7 seconds ---")
    await asyncio.sleep(7)

    # 2. Reconnect with since=last_seq and verify zero gaps & zero duplicates
    async with websockets.connect(f"{WS_URL}&since={last_seq}") as ws:
        replayed = []
        for _ in range(3):
            msg = json.loads(await ws.recv())
            replayed.append(msg["seq"])
            print(f"[REPLAY/LIVE] seq={msg['seq']} over={msg['ball_label']} runs={msg['total_runs']}")

    assert replayed[0] == last_seq + 1, f"GAP DETECTED! Expected {last_seq + 1}, got {replayed[0]}"
    assert replayed == sorted(set(replayed)), f"DUPLICATE OR OUT-OF-ORDER: {replayed}"
    print("\nPASS: Reconnect replay had zero gaps, zero duplicates, strictly increasing seq!")


asyncio.run(main())