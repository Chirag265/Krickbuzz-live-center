# Krikbuzz Live — Architecture

## 1. High-Level System Diagram

```mermaid
flowchart LR
    Sim["Always-Live Simulator<br/>(demo match, ≤3s cadence)"]
    DB[("Supabase PostgreSQL<br/>(users, matches, balls, predictions,<br/>chat_messages, innings_summaries)")]
    API["FastAPI Backend (Render)<br/>WEB_CONCURRENCY=1"]
    Hub["MatchWSHub<br/>(In-Memory Rooms +<br/>Write-Through Replay Cache)"]
    Groq["Groq LLM API (qwen/qwen3.8-27b)<br/>+ Deterministic Fallbacks"]
    Client["React/Vite PWA (Netlify)<br/>useMatchSocket + sw.js"]

    Sim -->|"SELECT ... FOR UPDATE<br/>monotonic seq"| DB
    Sim -->|"Step A: compute scoreboard pre-commit<br/>& broadcast ball immediately"| Hub
    Sim -.->|"Step B: non-blocking<br/>asyncio.create_task"| Groq
    Groq -.->|"commentary / moderation /<br/>fact-sheet /ask / summary"| API
    API <-->|"offloaded via asyncio.to_thread"| DB
    API --> Hub
    Hub <-->|"WSS /ws?matchId=demo&since=seq<br/>(buffered gap-free replay)"| Client
    Client <-->|"REST + JWT Bearer"| API
```

### Core Runtime Flows

1. **Gap-Free Reconnect Replay (`/ws`):**
   - Attach socket to the match room with `replaying = True` **before** reading missed deliveries.
   - Read `seq > since` ordered ascending (served from the write-through in-memory replay cache, backed by Postgres).
   - Send missed rows and track `last_sent_seq`.
   - Flush any live events buffered during catch-up strictly where `seq > last_sent_seq`.
   - Flip `replaying = False` and stream live events straight out, deduplicating `seq <= last_sent_seq`.
2. **Non-Blocking AI Commentary:**
   - **Step A:** Persist ball with `FOR UPDATE` on `Match` → compute scoreboard after `db.flush()` (before `db.commit()`) → broadcast `{"type": "ball", "seq": ..., "scoreboard": ...}` immediately.
   - **Step B:** Launch `asyncio.create_task(...)` with cooldown throttling (`12s` normal / `4s` on wickets) → call Groq → update `balls.commentary` → broadcast `{"type": "commentary", "seq": ..., "text": ...}`.
3. **Zero-Hallucination "Ask the Match":**
   - Python computes a deterministic JSON fact sheet (toss, batting, bowling, overs, extras, target, last 6 deliveries).
   - Groq only phrases the answer from that JSON (`temperature=0.0`) and refuses anything outside it (`"I cannot answer that from the available match data."`), with team-aware/summary/run-out deterministic fallbacks if quota is exhausted.
4. **Over Predictions & Chat Moderation:**
   - Predictions lock `Match` with `FOR UPDATE` (same lock as the simulator) so no pick lands after ball 1 of an over starts; DB `UNIQUE` constraint blocks duplicates (`409`). Completed overs score `10` (exact), `3` (adjacent), or `0` (opposite) and push `leaderboard_update`.
   - Fan chat checks the per-user sliding window (**5 msgs / 10s**, `429` with `Retry-After`) *before* calling Groq moderation (`422` on abuse), protecting LLM quota during spam bursts.

---

## 2. Data Model (PostgreSQL via SQLAlchemy)

Six core tables store all application state:

| Table | Key Columns | Constraints / Notes |
| --- | --- | --- |
| `users` | `id`, `email`, `password_hash`, `name`, `role` | `email` unique; `role` (`'fan'` or `'admin'`) always forced to `'fan'` on `/api/auth/signup`; bcrypt hashes. |
| `matches` | `id`, `team_a`, `team_b`, `batting_first`, `toss_winner`, `toss_decision`, `status`, `innings`, `max_overs`, `target`, `current_seq` | String PK including `'demo'`; locked via `SELECT ... FOR UPDATE` for monotonic `seq` assignment and race-free prediction locking. |
| `balls` | `id`, `match_id`, `seq`, `innings`, `over_no`, `ball_in_over`, `is_legal`, `runs_off_bat`, `extras`, `extra_type`, `is_wicket`, `wicket_type`, `batter`, `bowler`, `commentary`, `created_at` | `UNIQUE (match_id, seq)`; `commentary` is nullable and backfilled asynchronously; FK to `matches.id`. |
| `predictions` | `id`, `match_id`, `user_id`, `innings`, `over_no`, `bucket`, `points`, `created_at` | `UNIQUE (match_id, user_id, innings, over_no)`; `bucket` in `('0-5', '6-10', '11+')`; `points` nullable until over ends. API request uses `over`, mapped to `over_no`. |
| `chat_messages` | `id`, `match_id`, `user_id`, `user_name`, `text`, `created_at` | Indexed/filtered by `match_id`; only persisted after passing both rate limit and moderation. |
| `innings_summaries` | `id`, `match_id`, `innings`, `highlights_json` | Stores 3 generated highlight bullets when each innings ends (G2). |

*Derived State (No Extra Tables):* Full batting/bowling scorecards, fall of wickets, extras breakdowns, maidens, crease strip, and run rates are computed purely in `app/scorecard.py` from `balls` + `app/squads.py` — keeping REST and WebSocket payloads in sync with zero schema drift.

---

## 3. Key Trade-Offs & Decisions

| Decision | Why Chosen | Trade-Off / Downside |
| --- | --- | --- |
| **In-memory `MatchWSHub` + write-through replay cache (`WEB_CONCURRENCY=1`)** | Zero extra infra cost, fast fan-out (`42.0 ms` spread across 50 clients on live Render), eliminates reconnect DB thundering herd. | Single-process bound: cannot run `--workers 2+` without splitting rooms, simulator, and rate-limit state. |
| **Scoreboard computed after `db.flush()`, before `db.commit()`** | Prevents SQLAlchemy post-commit expiration from firing N+1 re-queries across remote Supabase Postgres. | Slightly widens the transaction window by a few ms of pure CPU work. |
| **Deterministic JSON fact sheet for `/ask` instead of raw-ball prompts/RAG** | Eliminates arithmetic hallucinations and keeps Groq token usage tiny. | Only answers questions covered by precomputed stats (deliberately refuses umpires, weather, pitch reports, career trivia). |
| **Groq Free Tier (`qwen/qwen3.8-27b`) + cooldown throttling + deterministic fallbacks** | App stays fast and never breaks even when hitting free-tier caps (`10 RPM / 100 RPD`) or timeouts. | Not every delivery receives a freshly generated LLM line when throttled. |
| **Browser `SpeechRecognition` for Voice Ask AI** | Zero backend audio cost, zero extra npm packages, hides cleanly on unsupported browsers. | Works reliably on Chrome/Edge (desktop & Android) with internet access; unavailable on some browsers. |
| **Service Worker (`sw.js`) + `localStorage` scorecard cache (PWA)** | Instant offline reload of the last known scoreboard without needing IndexedDB boilerplate. | Only caches the latest scoreboard snapshot (not offline chat/predictions submission); requires cache-version bumps when updating bundles. |
| **Render Free + Supabase Session Pooler + Netlify SPA** | Free, fast deployment with HTTPS/WSS out of the box. | Render Free sleeps after ~15 min idle (~1 min cold start on first request). |

---

## 4. What Breaks First at Scale (10k–1M Concurrent Fans) & Next Steps

1. **Single-process memory & file descriptors (`MatchWSHub` + simulator):** Split the ball simulator into a standalone worker service and scale WebSocket gateways horizontally behind a load balancer synced via **Redis Pub/Sub** (G1).
2. **In-memory rate limiting & replay cache:** Move sliding-window chat rate limits (`5 msgs / 10s`) to **Redis sorted sets/counters** and replace the process-local replay buffer with a shared **Redis stream/ring buffer**.
3. **Database write/read pressure:** Batch or queue chat writes and commentary updates asynchronously, add read replicas for leaderboard/history queries, and keep WebSocket broadcasts pushing pre-computed snapshots rather than fanning out reads to Postgres.
4. **Bonus roadmap:** Add Web Push notifications (VAPID) for wickets, plus dedicated PNG PWA icons (`192×192`, `512×512`) alongside `icon.svg`.