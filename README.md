# Krikbuzz Live — Real-Time Cricket Match Centre

A mobile-first, full-stack live cricket match centre with **42.0 ms** WebSocket fan-out across 50 concurrent clients, gap-free reconnect replay, ball-by-ball commentary, full innings scorecards, over-by-over predictions with a live leaderboard, rate-limited fan chat with AI moderation, grounded **Ask the Match** Q&A (with Voice input), AI innings highlights, and an installable offline-capable PWA.

## Live Demo

- **Frontend (Netlify):** `https://krickbuzz-live-center.netlify.app`
- **Backend API (Render):** `https://krickbuzz-live-center.onrender.com`
- **WebSocket Stream:** `wss://krickbuzz-live-center.onrender.com/ws?matchId=demo&since=0`
- **Health Check:** `https://krickbuzz-live-center.onrender.com/api/health`
- **Interactive API Docs:** `https://krickbuzz-live-center.onrender.com/docs`
- **GitHub Repository:** `https://github.com/Chirag265/Krickbuzz-live-center`
- **Architecture & Trade-Offs:** [`ARCHITECTURE.md`](./ARCHITECTURE.md)

> **Bonus Features**
> - **Offline Scorecard PWA:** Open DevTools → **Application → Service Workers** (`sw.js`), tick **Network → Offline**, and reload to view the last cached scoreboard; or install the app straight from the browser address bar.
> - **Voice "Ask the Match":** Tap the mic button in **Ask AI** to speak your question using the browser's built-in `SpeechRecognition` API (supported on Chrome/Edge desktop & Android; automatically hidden on unsupported browsers; requires internet access).
> - **AI Innings Summaries (G2):** Generates and persists 3 highlight bullets at the end of each innings (`GET /api/matches/demo/summaries`).

> **Cold Start Note:** Render's Free instance sleeps after ~15 minutes idle and may take up to ~1 minute to wake on the first request. Hit `/api/health` once before testing if it has been idle.

## Architecture Overview

See [`ARCHITECTURE.md`](./ARCHITECTURE.md) for the complete data model, concurrency guarantees, design trade-offs, and multi-instance Redis scaling plan.

```mermaid
flowchart LR
    Sim["Always-Live Simulator<br/>(2.5s cadence, ≤3s gap)"]
    DB[("Supabase PostgreSQL<br/>(Matches, Balls, Users,<br/>Predictions, Chat, Summaries)")]
    API["FastAPI Backend (Render)<br/>WEB_CONCURRENCY=1"]
    Hub["MatchWSHub<br/>(In-Memory Rooms +<br/>Write-Through Replay Cache)"]
    Groq["Groq API (qwen/qwen3.8-27b)<br/>+ Deterministic Fallbacks"]
    Client["React PWA Clients (Netlify)<br/>useMatchSocket + sw.js"]

    Sim -->|"SELECT ... FOR UPDATE<br/>monotonic seq"| DB
    Sim -->|"Step A: compute scoreboard<br/>& broadcast ball immediately"| Hub
    Sim -.->|"Step B: non-blocking<br/>asyncio.create_task"| Groq
    Groq -.->|"commentary / moderation /<br/>fact-sheet /ask / summary"| API
    API <--> DB
    API --> Hub
    Hub <-->|"WSS /ws?matchId=demo&since=seq<br/>(buffered gap-free replay)"| Client
    Client <-->|"REST API + JWT Bearer"| API
```

## Features

- **Always-Live Match Simulator (`demo`):** Endless IND vs AUS T20 match (`max_overs=20`) with a randomized coin toss (`toss_winner` / `toss_decision`) on seed and match loop, ~2.5s delivery cadence (≤ 3s max, zero over breaks), `SELECT ... FOR UPDATE` monotonic `seq`, and specialist 5-bowler rotations.
- **Gap-Free WebSocket Hub (`/ws`):** Attaches new sockets in replay-buffer mode *before* reading `seq > since` so no ball delivered mid-reconnect is missed. Drains buffered events strictly with `seq > last_sent_seq` and broadcasts in parallel via `asyncio.gather` (1.0s per-client timeout so slow devices never stall others).
- **Live Scoreboard, Crease Strip & Full Scorecard:** Strict cricket maths — wides don't count as balls faced, no-balls do, byes/leg-byes aren't charged to bowlers, run outs aren't credited as bowler wickets, division-by-zero run-rate guards, chase equation, extras breakdown, fall of wickets, and innings toggles.
- **Ball-by-Ball Feed:** Innings filter pills and sort toggle with full delivery history.
- **Over Predictions & Live Leaderboard:** Authenticated fans predict upcoming 1-indexed overs (`0-5`, `6-10`, `11+`). Row-locking on `Match` + DB unique constraint prevent predicting started overs or duplicates (`409 Conflict`). Completed overs score automatically and push `leaderboard_update` over WebSocket:
  - **Exact bucket:** `10 pts`
  - **Adjacent bucket** (`0-5 ↔ 6-10`, `6-10 ↔ 11+`): `3 pts`
  - **Opposite bucket** (`0-5 ↔ 11+`): `0 pts`
- **Moderated, Rate-Limited Fan Chat:** Sliding-window limiter of **5 messages / 10 seconds / user** (`429 Too Many Requests` with `Retry-After`) runs *before* AI moderation to protect LLM quota. Abusive English/Hinglish messages are blocked with `422 Unprocessable Content`.
- **Grounded "Ask the Match" (with Voice Input):** Computes a deterministic Python JSON fact sheet (toss, batting, bowling, overs, extras, last 6 deliveries) instead of passing raw ball logs to the LLM. Refuses out-of-scope questions (e.g., umpire, weather, pitch report, career records) with `"I cannot answer that from the available match data."` Includes quick-question chips and a working **Mic button** for voice queries.
- **1-Line AI Ball Commentary:** Runs asynchronously via `asyncio.create_task` after ball broadcast with cooldown throttling (`12s` normal / `4s` on wickets) so commentary never delays live deliveries.
- **Auth & Admin Controls:** Bcrypt-hashed passwords + JWT Bearer tokens with server-enforced `fan` signup and `admin`-only manual ball simulation (`POST /api/matches/{id}/simulate`).
- **Offline PWA Support:** Production Service Worker (`public/sw.js`) caches shell assets while `localStorage` caches the latest scoreboard for offline reloads.

## Feature Status

| Requirement | Status | Notes |
| --- | --- | --- |
| **M1** Auth & roles (`fan` / `admin`) | Done | Bcrypt + JWT Bearer; signup forces `role="fan"` server-side; `/simulate` returns `401`/`403` for guests/fans. |
| **M2** Live feed & cricket maths | Done | Monotonic `seq`, legal-ball overs, wides/no-balls/byes/leg-byes, run outs not credited to bowlers, full innings scorecards + crease strip. |
| **M3** Realtime WS (< 1s) + replay | Done | Live Render 50-client test: `50/50` delivered, **42.0 ms** fan-out spread, zero-gap `since=seq` reconnect replay. |
| **M4** Over predictions & leaderboard | Done | `FOR UPDATE` locking + DB unique constraint (`409`), `10/3/0` scoring on over completion, live WS leaderboard updates. |
| **M5** Fan chat, rate limit & moderation | Done | `5 msgs / 10s / user` (`429`) checked *before* Groq moderation (`422` on abuse). |
| **M6** Grounded AI commentary & Q&A | Done | Non-blocking background commentary with cooldown throttling; deterministic Python fact-sheet `/ask` with clean refusal. |
| **M7** Responsive UI & accessibility | Done | Mobile-first tabs, desktop 2-column layout, loading/empty/error states, keyboard & screen-reader basics, ARIA labels. |
| **G1** Multi-instance Redis Pub/Sub | Design documented | Current deploy runs single-worker (`WEB_CONCURRENCY=1`); full Redis scaling architecture documented in `ARCHITECTURE.md`. |
| **G2** AI innings summaries (3 bullets) | Done | Persisted in `innings_summaries` and pushed over WS at innings end. |
| **Bonus:** Offline Scorecard PWA | Done | `public/sw.js` + `manifest.webmanifest` + `localStorage` cache; verify via DevTools → Network → Offline + reload. |
| **Bonus:** Voice "Ask the Match" | Done | Mic button via browser `SpeechRecognition` API (Chrome/Edge desktop & Android, requires internet). |
| **Bonus:** Push notifications (wickets) | Not built | Planned next step (Web Push / VAPID). |

## Tech Stack

| Layer | Technology |
| --- | --- |
| Backend | FastAPI, Python 3.12, Uvicorn (single worker), SQLAlchemy 2.x, Pydantic v2 |
| Database | PostgreSQL (Supabase Session pooler) |
| Realtime | Native FastAPI WebSockets (`MatchWSHub` in-memory room hub + write-through replay cache) |
| Auth & Security | `bcrypt`, `PyJWT` Bearer auth, CORS allow-list, role-based access control |
| AI / Moderation | Groq API (`qwen/qwen3.8-27b`, `reasoning_effort: "none"`) over pooled `httpx.AsyncClient` + deterministic fallbacks |
| Frontend | React, Vite, plain CSS variables (mobile-first dark theme), Web Speech API, Service Worker PWA |
| Hosting | Render (backend), Netlify (frontend SPA with `_redirects`), Supabase (PostgreSQL) |
| Testing | `pytest`, `httpx`, `websockets` |

## Project Structure

```text
krikbuzz-live/
├── ARCHITECTURE.md                # System diagram, 6-table data model, trade-offs & scaling path
├── README.md
├── backend/
│   ├── .env.example               # Backend environment variable template
│   ├── requirements.txt
│   ├── test_unit.py               # Offline scoring & toss unit tests (4 tests)
│   ├── test_contract.py           # Live/local API contract tests (6 tests)
│   ├── load_test_50.py            # 50-client WS fan-out & reconnect replay benchmark
│   └── app/
│       ├── main.py                # Routes, WS endpoint, rate limiter, lifespan & hooks
│       ├── config.py              # Environment variable loader
│       ├── database.py            # SQLAlchemy engine & session dependency
│       ├── models.py              # Match, Ball, User, Prediction, ChatMessage, InningsSummary
│       ├── auth.py                # bcrypt, JWT helpers, get_current_user, require_admin
│       ├── squads.py              # Team squads, specialist bowlers, crease reconstruction
│       ├── scorecard.py           # Cricket scoring engine & ball serializer
│       ├── simulator.py           # Always-live demo simulator & write-through replay cache
│       ├── ws_hub.py              # Parallel WS broadcast & buffered reconnect replay
│       ├── predictions.py         # Over locking, scoring, leaderboard aggregation
│       └── ai_service.py          # Groq client, fact sheet, commentary, moderation, summaries
└── frontend/
    ├── .env.example               # Frontend environment variable template
    ├── index.html
    ├── package.json
    ├── vite.config.js
    ├── public/
    │   ├── _redirects             # Netlify SPA rewrite (/* /index.html 200)
    │   ├── icon.svg               # PWA app icon
    │   ├── manifest.webmanifest   # PWA manifest
    │   └── sw.js                  # Production Service Worker (PWA)
    └── src/
        ├── main.jsx               # Registers sw.js in production builds
        ├── api.js                 # Fetch wrapper, Bearer auth, auto ws/wss conversion
        ├── index.css              # Mobile-first dark cricket theme
        ├── App.jsx                # Root layout, tabs, auth, WS coordination
        ├── hooks/
        │   └── useMatchSocket.js  # WebSocket hook with since=seq replay & offline cache
        ├── utils/
        │   └── format.js          # Shared ball badge & timestamp helpers
        └── components/
            ├── AuthModal.jsx      # Login / signup modal
            ├── Scoreboard.jsx     # Live score, chase equation, highlights, admin bar
            ├── CreaseStrip.jsx    # Live striker, non-striker & current bowler strip
            ├── Scorecard.jsx      # Full innings batting/bowling cards, extras, FOW
            ├── BallFeed.jsx       # Filterable, sortable ball-by-ball feed
            ├── PredictionPanel.jsx# Over run-bucket picker & history
            ├── Leaderboard.jsx    # Live prediction standings
            ├── FanChat.jsx        # Real-time fan chat with moderation feedback
            └── AskMatch.jsx       # Grounded Ask AI panel, quick chips & mic voice input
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
| `POST` | `/api/matches/{match_id}/simulate` | Admin | Trigger or override next delivery (`401`/`403` for non-admins) |
| `POST` | `/api/matches/{match_id}/predictions` | Bearer | Submit over bucket (`0-5`, `6-10`, `11+`); `409` if locked/duplicate |
| `GET` | `/api/matches/{match_id}/predictions/me` | Bearer | Logged-in user's predictions & points |
| `GET` | `/api/matches/{match_id}/leaderboard` | Public | Aggregated prediction standings |
| `GET` | `/api/matches/{match_id}/chat?limit=50` | Public | Recent fan chat history |
| `POST` | `/api/matches/{match_id}/chat` | Bearer | Send message (`429` rate limit, `422` abusive) |
| `POST` | `/api/matches/{match_id}/ask` | Public | Grounded Q&A over live match fact sheet |
| `GET` | `/api/matches/{match_id}/summaries` | Public | Saved AI innings highlight summaries |
| `WS` | `/ws?matchId={id}&since={seq}` | Public | Live ball, commentary, chat, leaderboard & summary stream |

## Environment Variables

Copy the templates in [`backend/.env.example`](./backend/.env.example) and [`frontend/.env.example`](./frontend/.env.example) to `.env` for local development (never commit real `.env` files).

### Backend (`backend/.env` / Render)

| Variable | Description | Example / Default |
| --- | --- | --- |
| `DATABASE_URL` | Supabase PostgreSQL **Session pooler** URI | `postgresql://user:password@host:5432/postgres` |
| `JWT_SECRET` | Random secret key for signing JWTs | 64-char random hex string |
| `GROQ_API_KEY` | Groq API key (optional; falls back cleanly if unset) | `gsk_...` |
| `GROQ_MODEL` | Groq model identifier | `qwen/qwen3.8-27b` |
| `ADMIN_EMAIL` | Seeded admin login email | `demo-admin@example.com` |
| `ADMIN_PASSWORD` | Strong dedicated admin password | Set in host env |
| `SIM_ENABLED` | Enable always-live `demo` simulator | `true` |
| `SIM_INTERVAL_SECONDS` | Average interval between simulated balls | `2.5` |
| `SIM_OVER_BREAK_SECONDS` | Pause between overs (`0` keeps gap ≤ 3s) | `0` |
| `RESET_PAUSE_SECONDS` | Pause before looping after match ends | `8` |
| `CORS_ORIGINS` | Allowed frontend origins (no trailing slash) | `http://localhost:5173,https://krickbuzz-live-center.netlify.app` |
| `WEB_CONCURRENCY` | Keep single-worker for in-memory hub & simulator | `1` |

### Frontend (`frontend/.env` / Netlify)

| Variable | Description | Value |
| --- | --- | --- |
| `VITE_API_BASE` | Backend base URL (no trailing slash; auto-converts `https://` → `wss://`) | `https://krickbuzz-live-center.onrender.com` |

## Test Logins

- **Fan account:** Self-register freely in the live UI (**Log in → Create an account** / `POST /api/auth/signup`), which enforces `role="fan"` server-side and immediately unlocks predictions and fan chat.
- **Admin account (`POST /api/matches/demo/simulate` & Admin bar):** Seeded exclusively from `ADMIN_EMAIL` and `ADMIN_PASSWORD` environment variables (never hardcoded in source or committed to Git). Share a dedicated demo-only admin login privately via evaluator notes when requested.

## Local Setup

### 1. Backend

```bash
git clone [https://github.com/Chirag265/Krickbuzz-live-center.git](https://github.com/Chirag265/Krickbuzz-live-center.git)
cd Krickbuzz-live-center/backend
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env   # Fill in DATABASE_URL, JWT_SECRET, GROQ_API_KEY, ADMIN_EMAIL, ADMIN_PASSWORD
uvicorn app.main:app --port 8000
```

### 2. Frontend

```bash
cd ../frontend
npm install
cp .env.example .env   # Set VITE_API_BASE=[http://127.0.0.1:8000](http://127.0.0.1:8000) for local backend
npm run dev
```

To verify the production PWA build and offline scorecard locally:

```bash
npm run build
npm run preview
```

## Verification & Load Test Benchmarks

```powershell
# 1. Offline unit tests (4 tests)
pytest -v test_unit.py

# 2. Live API contract tests (6 tests)
$env:BASE_URL="[https://krickbuzz-live-center.onrender.com](https://krickbuzz-live-center.onrender.com)"
pytest -v test_contract.py

# 3. 50-client concurrent WebSocket fan-out + reconnect replay test
python load_test_50.py
```

All **4/4 unit tests** and **6/6 contract tests** pass (covering zero-ball division guards, wide/no-ball run-rate maths, run-out bowler attribution, toss consistency, monotonic `seq`, auth/RBAC, prediction locking, chat moderation/rate limit, grounded toss answer, and unanswerable refusal).

### 50-Client WebSocket Load Test (Live Render)

| Seq Tested | Delivered | Fan-Out Spread (1st → 50th) | Post-DB Broadcast | Total E2E Latency (min / p95 / max) | Reconnect Replay |
| --- | --- | --- | --- | --- | --- |
| `7977` (since `7974`) | **50/50** | **42.0 ms** | **44.5 ms** | `1436.5 / 1477.3 / 1478.5 ms` | **PASS** (`seq=7978`, zero gap) |

*Fan-out spread measures pure WebSocket delivery from the 1st to the 50th connected client (**well under the 1,000 ms target**). Total E2E latency includes the external HTTP round-trip to Render, simulator lock wait, and PostgreSQL commit to Supabase.*

### Post-Test Cleanup

Remove synthetic test users created by `test_contract.py` while keeping admin accounts intact:

```powershell
python -c "from sqlalchemy import or_; from app.database import SessionLocal; from app.models import User, ChatMessage, Prediction; db=SessionLocal(); users=db.query(User).filter(User.role!='admin', or_(User.email.like('%@test.local'), User.email.like('%@krikbuzz-test.com'))).all(); ids=[u.id for u in users]; c=db.query(ChatMessage).filter(ChatMessage.user_id.in_(ids)).delete(synchronize_session=False) if ids else 0; p=db.query(Prediction).filter(Prediction.user_id.in_(ids)).delete(synchronize_session=False) if ids else 0; n=db.query(User).filter(User.id.in_(ids)).delete(synchronize_session=False) if ids else 0; db.commit(); print(f'Cleaned -> users={n}, predictions={p}, chat_msgs={c}'); db.close()"
```

## Architecture & Scaling Notes

- **Gap-Free Reconnect Replay:** Each `/ws` connection registers inside `MatchWSHub` with `replaying=True` *before* reading missed balls (`seq > since`). Live events arriving during catch-up are buffered, drained strictly for `seq > last_sent_seq`, and deduplicated once `replaying` flips to `False`.
- **Avoiding Post-Commit N+1 & Blocking I/O:** `simulator.py` computes the scoreboard *before* `db.commit()` (after `db.flush()` on the new ball), serves reconnect catch-ups from a write-through in-memory cache, and async routes offload synchronous SQLAlchemy work with `asyncio.to_thread(...)`.
- **Non-Blocking AI & Quota Guardrails:** Ball commentary runs via `asyncio.create_task` after broadcast so Groq never delays deliveries; `/ask` reads a deterministic Python JSON fact sheet; chat enforces the `5 msgs / 10s` limit *before* calling Groq. Under Groq's free plan (`qwen/qwen3.8-27b`), cooldown throttling and deterministic fallbacks keep every feature responsive even when quotas are exhausted.
- **Single-Worker & Scaling Path:** Deploy with `WEB_CONCURRENCY=1` (no `--workers 2`) because the simulator loop, `MatchWSHub`, replay cache, and chat rate limiter are in-process. Scaling horizontally swaps `MatchWSHub` to Redis Pub/Sub, rate limiting to Redis sorted sets/counters, and moves the simulator into a dedicated worker (detailed in [`ARCHITECTURE.md`](./ARCHITECTURE.md)).

## Deployment Settings

- **Render (Backend Web Service):**
  - Root Directory: `backend`
  - Build Command: `pip install -r requirements.txt`
  - Start Command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT` (`WEB_CONCURRENCY=1`)
- **Netlify (Frontend Site):**
  - Base Directory: `frontend`
  - Build Command: `npm run build`
  - Publish Directory: `dist`
  - SPA fallback configured via `frontend/public/_redirects`

## AI Usage Log

- **Development assistance:** Used Gemini as a coding and architecture collaborator to design the FastAPI + WebSocket hub (`MatchWSHub` replay buffer), SQLAlchemy models, React components, cricket scoring engine, unit/contract tests, and deployment/debugging checklists.
- **Manual verification & fixes:** Caught and fixed real bugs locally and on deployed Render/Netlify builds — including `config.py` env-var lookup & key rotation, `simulator.py` N+1 post-commit queries and duplicate paste issues, `AuthModal.jsx` focus handling across live WS ticks, `BallFeed.jsx` full innings rendering (removing the 30-ball cap), run-out bowler attribution, team-aware/summary AI fallbacks, `useMatchSocket.js` offline caching, `test_unit.py` `SimpleNamespace` attributes, and `test_contract.py` `.local` email & toss assertions.
- **Runtime AI model:** Groq API (`qwen/qwen3.8-27b`) powers live ball commentary, chat abuse moderation, grounded `/ask` phrasing over a Python fact sheet, and innings highlight summaries, with deterministic local fallbacks.