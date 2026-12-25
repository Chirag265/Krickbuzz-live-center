import time
import httpx
import asyncio

BASE = "http://127.0.0.1:8000"

async def _burst_chat(headers: dict, count: int = 6) -> tuple[float, list[int]]:
    async with httpx.AsyncClient(base_url=BASE, timeout=15.0) as ac:
        start = time.perf_counter()
        resps = await asyncio.gather(
            *(
                ac.post(
                    "/api/matches/demo/chat",
                    headers=headers,
                    json={"text": f"Great match cheer #{i+1}!"},
                )
                for i in range(count)
            )
        )
        return time.perf_counter() - start, [r.status_code for r in resps]
    
def main():
    with httpx.Client(base_url="http://127.0.0.1:8000", timeout=30.0) as client:

        # 1. Signup a unique fan user
        email = f"fan_{int(time.time())}@example.com"
        r = client.post("/api/auth/signup", json={
            "email": email, "password": "password123", "name": "Test Fan"
        })
        assert r.status_code == 201, r.text
        token = r.json()["token"]
        headers = {"Authorization": f"Bearer {token}"}
        print("[OK] Fan signup & Bearer token")

        # 2. Fetch next predictable over from demo match
        m = client.get("/api/matches/demo").json()
        sb = m["scoreboard"]
        innings = sb["innings"]
        next_over = sb["next_predictable_over"]
        assert next_over is not None, "Match nearing end, wait 10s and rerun."

        # 3. Submit valid prediction -> 201
        r = client.post("/api/matches/demo/predictions", headers=headers, json={
            "innings": innings, "over": next_over, "bucket": "6-10"
        })
        assert r.status_code == 201, r.text
        print(f"[OK] Prediction placed for innings={innings}, over={next_over} (6-10)")

        # 4. Duplicate prediction -> 409
        r = client.post("/api/matches/demo/predictions", headers=headers, json={
            "innings": innings, "over": next_over, "bucket": "11+"
        })
        assert r.status_code == 409, f"Expected 409 duplicate, got {r.status_code}: {r.text}"
        print("[OK] Duplicate prediction blocked (409)")

        # 5. Locked over (over 1 already started) -> 409 (if at least 1 ball exists)
        if sb["legal_balls"] >= 1 and next_over > 1:
            r = client.post("/api/matches/demo/predictions", headers=headers, json={
                "innings": innings, "over": 1, "bucket": "0-5"
            })
            assert r.status_code == 409, f"Expected 409 locked, got {r.status_code}"
            print("[OK] Started over blocked (409)")

        # 6. Leaderboard reachable
        r = client.get("/api/matches/demo/leaderboard")
        assert r.status_code == 200 and "leaderboard" in r.json()
        print(f"[OK] Leaderboard returned {len(r.json()['leaderboard'])} row(s)")

        # 7. Chat moderation -> 422 on abuse
        r = client.post("/api/matches/demo/chat", headers=headers, json={
            "text": "You are a total idiot and bastard"
        })
        assert r.status_code == 422, f"Expected 422 abuse block, got {r.status_code}: {r.text}"
        print("[OK] Abusive chat blocked (422)")

        # 8. Chat rate limit -> 5 msgs/10s allowed (we sent 1 above, so 4 more pass, 6th hits 429)
# 8. Chat rate limit -> fresh user fires 6 msgs simultaneously (expect 5x 201, 1x 429)
        burst_email = f"burst_{int(time.time())}@example.com"
        br = client.post("/api/auth/signup", json={
            "email": burst_email, "password": "password123", "name": "Burst Fan"
        })
        assert br.status_code == 201, br.text
        burst_headers = {"Authorization": f"Bearer {br.json()['token']}"}

        elapsed, statuses = asyncio.run(_burst_chat(burst_headers, 6))
        print(f"     Burst completed in {elapsed:.2f}s -> statuses={statuses}")
        assert statuses.count(201) == 5 and statuses.count(429) == 1, (
            f"Expected 5x 201 and 1x 429, got {statuses}"
        )
        print(f"[OK] Chat rate limit triggered cleanly ({statuses})")

        # 9. Ask the Match (grounded answer + refusal on missing data)
        ans1 = client.post("/api/matches/demo/ask", json={"question": "Who is the top scorer?"})
        assert ans1.status_code == 200 and "answer" in ans1.json()
        print(f"[OK] Ask (top scorer): {ans1.json()['answer']}")

        ans2 = client.post("/api/matches/demo/ask", json={"question": "Who won the toss and what is the weather?"})
        assert ans2.status_code == 200 and "answer" in ans2.json()
        print(f"[OK] Ask (unanswerable): {ans2.json()['answer']}")

        # 10. Check commentary attached to latest balls
        balls = client.get("/api/matches/demo/balls?since=0").json()["balls"]
        commented = [b for b in balls if b.get("commentary")]
        print(f"[OK] Balls={len(balls)}, with AI commentary={len(commented)}")
        if commented:
            print(f"     Sample commentary: {commented[-1]['commentary']}")

        print("\nALL STEP 3 CHECKS PASSED!")


if __name__ == "__main__":
    main()