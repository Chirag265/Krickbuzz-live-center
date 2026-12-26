import asyncio
import os
import time
import httpx
from dotenv import load_dotenv

load_dotenv()

BASE_URL = os.getenv("BASE_URL", "http://127.0.0.1:8000").rstrip("/")
ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")


def _new_fan(client: httpx.Client, prefix: str = "contract") -> tuple[str, dict]:
    email = f"{prefix}_{int(time.time() * 1000)}@krikbuzz-test.com"
    r = client.post(
        "/api/auth/signup",
        json={"email": email, "password": "password123", "name": "Contract Fan", "role": "admin"},
    )
    assert r.status_code == 201, r.text
    data = r.json()
    # Role escalation attempt must be ignored server-side
    assert data["user"]["role"] == "fan"
    return data["token"], {"Authorization": f"Bearer {data['token']}"}


def test_health_and_matches():
    with httpx.Client(base_url=BASE_URL, timeout=15.0) as c:
        h = c.get("/api/health")
        assert h.status_code == 200 and h.json() == {"status": "ok"}

        m = c.get("/api/matches")
        assert m.status_code == 200
        ids = [item["id"] for item in m.json()["matches"]]
        assert "demo" in ids


def test_balls_strictly_increasing_seq():
    with httpx.Client(base_url=BASE_URL, timeout=15.0) as c:
        r = c.get("/api/matches/demo/balls?since=0")
        assert r.status_code == 200
        seqs = [b["seq"] for b in r.json()["balls"]]
        assert seqs == sorted(set(seqs)), "Balls must be strictly increasing with no duplicates"


def test_auth_and_admin_roles():
    with httpx.Client(base_url=BASE_URL, timeout=15.0) as c:
        # Unauthenticated simulate -> 401
        assert c.post("/api/matches/demo/simulate").status_code == 401

        # Wrong login -> 401
        bad = c.post("/api/auth/login", json={"email": "nobody@krikbuzz-test.com", "password": "wrong"})
        assert bad.status_code == 401

        # Fan simulate -> 403
        _, fan_headers = _new_fan(c, "role")
        assert c.post("/api/matches/demo/simulate", headers=fan_headers).status_code == 403

        # Admin simulate -> 200 (or 409 during brief demo reset pause)
        if ADMIN_EMAIL and ADMIN_PASSWORD:
            login = c.post(
                "/api/auth/login",
                json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
            )
            assert login.status_code == 200, login.text
            admin_headers = {"Authorization": f"Bearer {login.json()['token']}"}
            sim = c.post("/api/matches/demo/simulate", headers=admin_headers)
            assert sim.status_code in (200, 409), sim.text


def test_predictions_lock_and_no_duplicates():
    with httpx.Client(base_url=BASE_URL, timeout=15.0) as c:
        assert c.post(
            "/api/matches/demo/predictions", json={"innings": 1, "over": 5, "bucket": "0-5"}
        ).status_code == 401

        _, headers = _new_fan(c, "pred")

        # Wait briefly if demo is mid-reset or on final over
        sb = None
        for _ in range(8):
            sb = c.get("/api/matches/demo").json()["scoreboard"]
            if sb["next_predictable_over"] is not None:
                break
            time.sleep(2.5)
        assert sb and sb["next_predictable_over"] is not None

        inn = sb["innings"]
        target_over = sb["next_predictable_over"]
        body = {"innings": inn, "over": target_over, "bucket": "6-10"}

        first = c.post("/api/matches/demo/predictions", headers=headers, json=body)
        assert first.status_code == 201, first.text

        dup = c.post("/api/matches/demo/predictions", headers=headers, json={**body, "bucket": "11+"})
        assert dup.status_code == 409

        if target_over > 1:
            locked = c.post(
                "/api/matches/demo/predictions",
                headers=headers,
                json={"innings": inn, "over": 1, "bucket": "0-5"},
            )
            assert locked.status_code == 409

        lb = c.get("/api/matches/demo/leaderboard")
        assert lb.status_code == 200 and isinstance(lb.json()["leaderboard"], list)


def test_chat_moderation_and_rate_limit():
    with httpx.Client(base_url=BASE_URL, timeout=20.0) as c:
        assert c.post("/api/matches/demo/chat", json={"text": "hi"}).status_code == 401

        _, mod_headers = _new_fan(c, "mod")
        abuse = c.post(
            "/api/matches/demo/chat",
            headers=mod_headers,
            json={"text": "You are a total idiot and bastard"},
        )
        assert abuse.status_code == 422, abuse.text

        _, burst_headers = _new_fan(c, "burst")

        async def fire_burst():
            async with httpx.AsyncClient(base_url=BASE_URL, timeout=20.0) as ac:
                resps = await asyncio.gather(
                    *(
                        ac.post(
                            "/api/matches/demo/chat",
                            headers=burst_headers,
                            json={"text": f"Cheer #{i+1}!"},
                        )
                        for i in range(6)
                    )
                )
                return [r.status_code for r in resps]

        statuses = asyncio.run(fire_burst())
        assert statuses.count(201) == 5 and statuses.count(429) == 1, statuses


def test_ask_grounded_and_refusal():
    with httpx.Client(base_url=BASE_URL, timeout=20.0) as c:
        r1 = c.post("/api/matches/demo/ask", json={"question": "Who is the top scorer?"})
        assert r1.status_code == 200 and isinstance(r1.json().get("answer"), str)

        r_toss = c.post("/api/matches/demo/ask", json={"question": "Who won the toss?"})
        assert r_toss.status_code == 200
        toss_ans = r_toss.json().get("answer", "").lower()
        assert toss_ans and not any(
            p in toss_ans for p in ("cannot answer", "not available", "don't have", "no data")
        )

        r2 = c.post("/api/matches/demo/ask", json={"question": "Who is the umpire?"})
        assert r2.status_code == 200
        ans = r2.json()["answer"].lower()
        assert any(p in ans for p in ("cannot answer", "not available", "don't have", "no data"))