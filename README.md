# Krikbuzz Live — Real-Time Cricket Match Centre

A mobile-first, full-stack live cricket match centre featuring sub-50 ms WebSocket fan-out across 50 concurrent clients, gap-free reconnect replay, ball-by-ball commentary, full innings scorecards, over-by-over predictions with a live leaderboard, rate-limited fan chat with AI moderation, grounded **Ask the Match** Q&A, innings highlights, and an installable offline-capable PWA.

## Live Demo

"Bonus: Offline Scorecard PWA — open DevTools → Application → Service Workers (sw.js), tick Network → Offline, and reload; or click Install in the address bar."


- **Frontend (Netlify):** `https://krickbuzz-live-center.netlify.app`
- **Backend API (Render):** `https://krickbuzz-live-center.onrender.com`
- **Health Check:** `https://krickbuzz-live-center.onrender.com/api/health`
- **Interactive API Docs:** `https://krickbuzz-live-center.onrender.com/docs`

> **Note:** On Render's Free instance tier, an idle backend may take up to ~1 minute to wake on the first request.

## Features

- **Always-Live Match Simulator (`demo`):** Runs an endless IND vs AUS T20 match (`max_overs=20`) with a randomized coin toss (`toss_winner` / `toss_decision`) on seed and match loop, ~2.5s delivery cadence (≤ 3s with jitter, zero over breaks), `SELECT ... FOR UPDATE` monotonic `seq` numbers, and specialist 5-bowler rotations.
- **Realtime WebSocket Hub (`/ws`):** Room-based parallel broadcast via `asyncio.gather` (1.0s per-client send timeout so one slow device never stalls others) with gap-free `since={seq}` replay that buffers live events during catch-up and deduplicates without gaps.
- **Live Scoreboard, Crease Strip & Full Scorecard:** Enforces cricket scoring rules—wides don't count as balls faced, no-balls do, byes/leg-byes aren't charged to bowlers, run outs aren't credited as bowler wickets, maidens check 6-legal-ball overs with 0 bowler runs, plus chase equation, extras breakdown, fall of wickets, and innings toggles.
- **Ball-by-Ball Feed:** Innings filter pills (`1st Inns`, `2nd Inns`, `All`) and sort toggle (`Newest first` / `Ball 0.1 first`).
- **Over Predictions & Live Leaderboard:** Authenticated fans predict run buckets (`0-5`, `6-10`, `11+`) for upcoming overs. Row-locking on `Match` prevents predicting started overs or duplicates (`409 Conflict`). Completed overs are scored automatically in the background and pushed via WebSocket (`leaderboard_update`).
- **Moderated, Rate-Limited Fan Chat:** Sliding-window limiter of **5 messages / 10 seconds / user** (`429 Too Many Requests` with `Retry-After`) runs *before* AI moderation to protect LLM quota. Abusive English/Hinglish messages are blocked with `422 Unprocessable Content`.
- **Grounded AI Features (Groq + Deterministic Fallbacks):**
  - **1-Line Ball Commentary:** Non-blocking background task with cooldown throttling (~12s normal / 4s on wickets) so commentary never stalls ball delivery or exhausts API quota.
  - **Ask the Match (with Voice Input):** Builds a deterministic JSON fact sheet from DB balls (including toss, batting, bowling, overs, extras, and last 6 deliveries). Refuses out-of-scope questions (e.g., umpire, weather, pitch report, career records) with `"I cannot answer that from the available match data."`
  - **Innings Summaries:** Generates 3 highlight bullets at the end of each innings and persists them in `innings_summaries`.
- **Admin Controls & Auth:** Bcrypt-hashed passwords + JWT Bearer tokens with `fan` and `admin` roles. Admins can manually trigger or override deliveries (`POST /api/matches/{id}/simulate`).
- **Offline PWA Support:** Production Service Worker (`public/sw.js`) caches app shell and scorecard assets so reopening while offline renders the last known state.

## Tech Stack

| Layer | Technology |
| --- | --- |
| Backend | FastAPI, Python 3.12, Uvicorn (single worker), SQLAlchemy 2.x, Pydantic v2 |
| Database | PostgreSQL (Supabase Session pooler, `pool_size=10`, `max_overflow=20`, `pool_recycle=300`) |
| Realtime | Native FastAPI WebSockets (`MatchWSHub` in-memory room hub + write-through replay cache) |
| Auth & Security | `bcrypt`, `PyJWT` Bearer auth, CORS allow-list, role-based access control |
| AI / Moderation | Groq API (`qwen/qwen3.8-27b`) over pooled `httpx.AsyncClient` + deterministic local fallbacks |
| Frontend | React, Vite, plain CSS variables (mobile-first dark theme), Service Worker PWA |
| Hosting | Render (backend), Netlify (frontend SPA with `_redirects`), Supabase (PostgreSQL) |
| Testing | `pytest`, `httpx`, `websockets` |

## Project Structure

```text
krikbuzz-live/
├── backend/
│   ├── requirements.txt
│   ├── test_unit.py               # Offline scoring & toss unit tests (4 tests)
│   ├── test_contract.py           # Live/local API contract tests (6 tests)
│   ├── load_test_50.py            # 50-client WS fan-out & reconnect replay benchmark
│   └── app/
│       ├── main.py                # Routes, WS endpoint, rate limiter, lifespan & hooks
│       ├── config.py              # Environment config loader
│       ├── database.py            # SQLAlchemy engine & session dependency
│       ├── models.py              # Match, Ball, User, Prediction, ChatMessage, InningsSummary
│       ├── auth.py                # bcrypt, JWT helpers, get_current_user, require_admin
│       ├── squads.py              # Squads, specialist bowlers, restart-safe crease builder
│       ├── scorecard.py           # Cricket scoring engine & ball serializer
│       ├── simulator.py           # Always-live demo simulator & write-through replay cache
│       ├── ws_hub.py              # Parallel WS broadcast & buffered reconnect replay
│       ├── predictions.py         # Over locking, scoring, leaderboard aggregation
│       └── ai_service.py          # Groq client, fact sheet, commentary, moderation, summaries
└── frontend/
    ├── index.html
    ├── public/
    │   ├── _redirects             # Netlify SPA rewrite (/* /index.html 200)
    │   └── sw.js                  # Production Service Worker (PWA)
    └── src/
        ├── main.jsx               # Registers sw.js in production builds
        ├── api.js                 # Fetch wrapper, Bearer auth, auto ws/wss conversion
        ├── index.css              # Mobile-first dark cricket theme
        ├── App.jsx                # Root layout, tabs, auth, WS coordination
        ├── hooks/
        │   └── useMatchSocket.js  # WebSocket hook with since=seq replay & auto-reconnect
        └── components/
            ├── Scoreboard.jsx     # Live score, chase equation, highlights, admin bar
            ├── CreaseStrip.jsx    # Live striker, non-striker & current bowler strip
            ├── Scorecard.jsx      # Full innings batting/bowling cards, extras, FOW
            ├── BallFeed.jsx       # Filterable, sortable ball-by-ball feed
            ├── PredictionPanel.jsx# Over run-bucket picker & history
            ├── FanChat.jsx        # Real-time fan chat with moderation feedback
            └── AskMatch.jsx       # Grounded Ask AI panel, quick chips & mic input
```

## API Overview

| Method | Endpoint | Auth | Purpose |
| --- | --- | --- | --- |
| `GET` | `/api/health` | Public | Liveness check (`{"status": "ok"}`) |
| `POST` | `/api/auth/signup` | Public | Register fan account (`201` / `409` duplicate) |
| `POST` | `/api/auth/login` | Public | Issue JWT Bearer token (`200` / `401`) |
| `GET` | `/api/auth/me` | Bearer | Current user profile |
| `GET` | `/api/auth/admin-check` | Admin | Verify admin authorization |
| `GET` | `/api/matches` | Public | List matches with computed scoreboard |
| `GET` | `/api/matches/{match_id}` | Public | Full match state, crease & scorecards |
| `GET` | `/api/matches/{match_id}/balls?since=0` | Public | Deliveries strictly after `seq` |
| `POST` | `/api/matches/{match_id}/simulate` | Admin | Trigger (or override) next delivery |
| `POST` | `/api/matches/{match_id}/predictions` | Bearer | Submit over bucket (`0-5`, `6-10`, `11+`); `409` if locked/duplicate |
| `GET` | `/api/matches/{match_id}/predictions/me` | Bearer | Logged-in user's predictions & points |
| `GET` | `/api/matches/{match_id}/leaderboard` | Public | Aggregated prediction standings |
| `GET` | `/api/matches/{match_id}/chat?limit=50` | Public | Recent fan chat history |
| `POST` | `/api/matches/{match_id}/chat` | Bearer | Send message (`429` rate limit, `422` abusive) |
| `POST` | `/api/matches/{match_id}/ask` | Public | Grounded Q&A over live match fact sheet |
| `GET` | `/api/matches/{match_id}/summaries` | Public | Saved AI innings highlight summaries |
| `WS` | `/ws?matchId={id}&since={seq}` | Public | Live ball, commentary, chat, leaderboard & summary stream |

## Environment Variables

### Backend (`backend/.env` / Render)

| Variable | Description | Example / Default |
| --- | --- | --- |
| `DATABASE_URL` | Supabase PostgreSQL **Session pooler** URI | `postgresql://...` |
| `JWT_SECRET` | Random secret key for signing JWTs | 64-char hex string |
| `GROQ_API_KEY` | Groq API key (optional; falls back cleanly if unset) | `gsk_...` |
| `GROQ_MODEL` | Groq model identifier | `qwen/qwen3.8-27b` |
| `ADMIN_EMAIL` | Seeded admin login email | `admin@example.com` |
| `ADMIN_PASSWORD` | Seeded admin password | strong secret |
| `SIM_ENABLED` | Enable always-live `demo` simulator | `true` |
| `SIM_INTERVAL_SECONDS` | Average interval between simulated balls | `2.5` |
| `SIM_OVER_BREAK_SECONDS` | Pause between overs (0 keeps gap ≤ 3s) | `0` |
| `RESET_PAUSE_SECONDS` | Pause before looping after match ends | `8` |
| `CORS_ORIGINS` | Allowed frontend origins | `http://localhost:5173,https://<your-netlify-site>.netlify.app` |

### Frontend (`frontend/.env` / Netlify)

| Variable | Description | Example |
| --- | --- | --- |
| `VITE_API_BASE` | Backend base URL (**no trailing slash**; auto-converts `https://` → `wss://`) | `https://krickbuzz-live-center.onrender.com` |

## Local Setup

### 1. Backend

```bash
cd backend
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate

pip install -r requirements.txt
# Create backend/.env using the variables above, then start (single worker):
uvicorn app.main:app --port 8000
```

### 2. Frontend

```bash
cd frontend
npm install
# Create frontend/.env with VITE_API_BASE=[http://127.0.0.1:8000](http://127.0.0.1:8000)
npm run dev
```

To test the production PWA build and offline scorecard locally:

```bash
npm run build
npm run preview
```

## Verification & Load Test Benchmarks

### Run the Test Suite

```powershell
# 1. Offline unit tests (4 tests)
pytest -v test_unit.py

# 2. Contract tests against deployed backend (6 tests)
$env:BASE_URL="[https://krickbuzz-live-center.onrender.com](https://krickbuzz-live-center.onrender.com)"
pytest -v test_contract.py

# 3. 50-client concurrent WebSocket fan-out + reconnect replay test
python load_test_50.py
```

All **4/4 unit tests** and **6/6 contract tests** pass (including zero-ball division guards, wide/no-ball run rate maths, run-out bowler attribution, toss consistency, monotonic `seq`, auth/RBAC, prediction locking, chat moderation/rate limit, grounded toss answer, and unanswerable refusal).

### 50-Client WebSocket Load Test Results (`load_test_50.py`)

| Environment | Seq Tested | Delivered | Fan-Out Spread (1st → 50th) | Post-DB Broadcast | Total E2E Latency (min / p95 / max) | Reconnect Replay |
| --- | --- | --- | --- | --- | --- | --- |
| **Live Render** | `7977` (since `7974`) | **50/50** | **42.0 ms** | **44.5 ms** | 1436.5 / 1477.3 / 1478.5 ms | **PASS** (`seq=7978`, 0 gap) |
| **Local → Supabase** | `576` (since `574`) | **50/50** | **13.4 ms** | **14.8 ms** | 3180.4 / 3193.3 / 3193.8 ms | **PASS** (`seq=577`, 0 gap) |

*Fan-out spread measures pure WebSocket delivery from the 1st to the 50th connected client (**well under the 1,000 ms target**). Total E2E latency includes the external HTTP round-trip, simulator lock wait, and PostgreSQL commit to Supabase.*

### Post-Test Cleanup

Remove synthetic test accounts created by `test_contract.py` (while keeping admin accounts intact):

```powershell
python -c "from sqlalchemy import or_; from app.database import SessionLocal; from app.models import User, ChatMessage, Prediction; db=SessionLocal(); users=db.query(User).filter(User.role!='admin', or_(User.email.like('%@test.local'), User.email.like('%@krikbuzz-test.com'))).all(); ids=[u.id for u in users]; c=db.query(ChatMessage).filter(ChatMessage.user_id.in_(ids)).delete(synchronize_session=False) if ids else 0; p=db.query(Prediction).filter(Prediction.user_id.in_(ids)).delete(synchronize_session=False) if ids else 0; n=db.query(User).filter(User.id.in_(ids)).delete(synchronize_session=False) if ids else 0; db.commit(); print(f'Cleaned -> users={n}, predictions={p}, chat_msgs={c}'); db.close()"
```

## Architecture & Scaling Notes

- **Single-Worker Process:** Run Uvicorn **without** `--workers 2` in the current setup—the simulator loop, `MatchWSHub` room registry, write-through replay cache, and sliding-window chat rate limiter are all in-process.
- **Avoiding Post-Commit N+1 Queries:** `simulator.py` computes the scoreboard *before* `db.commit()` (after `db.flush()` on the new delivery) so SQLAlchemy doesn't re-query hundreds of expired ball rows on remote Postgres.
- **Blocking DB Offloading:** Async routes (`POST /chat`, `POST /ask`, `POST /simulate`, `/ws` catch-up) offload synchronous SQLAlchemy work with `asyncio.to_thread(...)` so the event loop stays responsive.
- **Horizontal Scaling Path:** Replace `MatchWSHub` with Redis Pub/Sub, move `_chat_windows` rate limiting to Redis sorted sets/counters, and isolate the simulator into a dedicated worker service.

## Deployment Settings

- **Render (Backend Web Service):**
  - Root Directory: `backend`
  - Build Command: `pip install -r requirements.txt`
  - Start Command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
  - Region: Match closest to your Supabase region
- **Netlify (Frontend Site):**
  - Base Directory: `frontend`
  - Build Command: `npm run build`
  - Publish Directory: `dist`
  - SPA fallback configured via `frontend/public/_redirects`

## Feature Status

| Requirement | Status | Notes |
| --- | --- | --- |
| **M1** Auth & roles (`fan` / `admin`) | Done | Bcrypt + JWT Bearer; signup forces `role="fan"` server-side; `/simulate` returns `401`/`403` for guests/fans. |
| **M2** Live feed & cricket maths | Done | Monotonic `seq`, legal-ball overs, wides/no-balls/byes/leg-byes, run outs not credited to bowlers, full innings scorecards + crease strip. |
| **M3** Realtime WS (<1s) + replay | Done | Live Render 50-client test: `50/50` delivered, **42.0 ms** fan-out spread, zero-gap `since=seq` reconnect replay. |
| **M4** Over predictions & leaderboard | Done | `FOR UPDATE` locking + DB unique constraint (`409`), `10/3/0` scoring on over completion, live WS leaderboard updates. |
| **M5** Fan chat, rate limit & moderation | Done | `5 msgs / 10s / user` (`429`) checked *before* Groq moderation (`422` on abuse). |
| **M6** Grounded AI commentary & Q&A | Done | Non-blocking background commentary with cooldown throttling; deterministic Python fact-sheet `/ask` with clean refusal. |
| **M7** Responsive UI & accessibility | Done | Mobile-first tabs, desktop 2-column layout, loading/empty/error states, roving-tabindex keyboard nav, ARIA labels. |
| **G1** Multi-instance Redis Pub/Sub | Design documented | Current deploy runs single-worker (`WEB_CONCURRENCY=1`); full Redis scaling architecture documented in `ARCHITECTURE.md`. |
| **G2** AI innings summaries (3 bullets) | Done | Persisted in `innings_summaries` and pushed over WS at innings end. |
| **Bonus:** Offline Scorecard PWA | Done | `public/sw.js` + `localStorage` cache; verify via DevTools → Network → Offline + reload. |
| **Bonus:** Voice "Ask the Match" | Done | Mic button via browser `SpeechRecognition` API (Chrome/Edge desktop & Android, requires internet). |
| **Bonus:** Push notifications (wickets) | Not built | Planned next step (Web Push / VAPID). |

## Test Logins

- **Fan account:** Sign up freely in the UI (`Log in` → `Sign up`) with any email and password — creates a `role="fan"` account immediately.
- **Admin account (for `POST /api/matches/demo/simulate` & Admin controls):**
  - Seeded exclusively from `ADMIN_EMAIL` / `ADMIN_PASSWORD` environment variables (never hardcoded in source).
  - *If evaluating admin controls:* replace these two lines with a **dedicated demo-only** admin email/password before pushing — OR keep them private and share via evaluator notes (never commit a personal password).

## AI Usage Log

- **Development assistance:** Used Gemini as a coding and architecture collaborator to design the FastAPI + WebSocket hub (`MatchWSHub` replay buffer), SQLAlchemy models, React components, cricket scoring engine, unit/contract tests, and deployment/debugging checklists.
- **Manual verification & fixes:** Caught and fixed real bugs locally and on deployed Render/Netlify builds — including `config.py` env-var lookup & key rotation, `simulator.py` N+1 post-commit queries and duplicate paste issues, `AuthModal.jsx` focus stealing during live WS ticks, `BallFeed.jsx` 30-ball cap removal, run-out bowler attribution, team-aware/summary AI fallbacks, `useMatchSocket.js` offline caching, `test_unit.py` `SimpleNamespace` attributes, and `test_contract.py` `.local` email & toss assertions.
- **Runtime AI model:** Groq API (`qwen/qwen3.8-27b`) powers live ball commentary, chat abuse moderation, grounded `/ask` phrasing over a Python fact sheet, and innings highlight summaries, with deterministic local fallbacks.