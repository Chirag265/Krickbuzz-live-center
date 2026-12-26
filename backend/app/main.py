import asyncio
from collections import deque
from contextlib import asynccontextmanager, suppress
import json
import logging
import time
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai_service import (
    answer_match_question,
    close_groq_client,
    generate_ball_commentary,
    generate_innings_highlights,
    is_chat_abusive,
)
from app.auth import (
    create_access_token,
    get_current_user,
    hash_password,
    require_admin,
    verify_password,
)
from app.config import settings
from app.database import Base, SessionLocal, engine, get_db
from app.models import Ball, ChatMessage, InningsSummary, Match, Prediction, User
from app.predictions import get_leaderboard, is_over_locked, score_completed_over
from app.scorecard import compute_scoreboard, serialize_ball
from app.simulator import (
    get_missed_ball_messages,
    register_ball_hook,
    roll_toss,
    run_demo_simulator,
    simulate_one_ball,
    update_cached_commentary,
)
from app.ws_hub import ws_hub

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("krikbuzz")

# In-memory sliding-window rate limiter: max 5 messages per 10s per user
# (Walkthrough note: move to Redis sorted sets/counters when scaling horizontally)
CHAT_MAX_MSGS = 5
CHAT_WINDOW_SECONDS = 10.0
_chat_windows: dict[int, deque[float]] = {}


def _check_chat_rate_limit(user_id: int) -> None:
    now = time.monotonic()
    q = _chat_windows.setdefault(user_id, deque())
    while q and (now - q[0]) >= CHAT_WINDOW_SECONDS:
        q.popleft()
    if len(q) >= CHAT_MAX_MSGS:
        retry_after = max(1, int(CHAT_WINDOW_SECONDS - (now - q[0])) + 1)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded: max 5 messages per 10 seconds.",
            headers={"Retry-After": str(retry_after)},
        )
    q.append(now)


def seed_initial_data() -> None:
    db = SessionLocal()
    try:
        demo = db.query(Match).filter(Match.id == "demo").first()
        if not demo:
            toss_winner, toss_decision, batting_first = roll_toss("IND", "AUS")
            db.add(
                Match(
                    id="demo",
                    team_a="IND",
                    team_b="AUS",
                    batting_first=batting_first,
                    toss_winner=toss_winner,
                    toss_decision=toss_decision,
                    status="live",
                    innings=1,
                    max_overs=20,
                    current_seq=0,
                )
            )
            logger.info(
                "Seeded match 'demo' (%s won toss and chose to %s).",
                toss_winner,
                toss_decision,
            )
        elif not demo.toss_winner or not demo.toss_decision:
            # Keeps an already-running match consistent until the next random loop
            demo.toss_winner = demo.batting_first
            demo.toss_decision = "bat"

        if settings.ADMIN_EMAIL and settings.ADMIN_PASSWORD:
            admin_email = settings.ADMIN_EMAIL.strip().lower()
            if not db.query(User).filter(User.email == admin_email).first():
                db.add(
                    User(
                        email=admin_email,
                        password_hash=hash_password(settings.ADMIN_PASSWORD),
                        name="Admin",
                        role="admin",
                    )
                )
                logger.info("Seeded admin account: %s", admin_email)
        else:
            logger.warning("ADMIN_EMAIL/ADMIN_PASSWORD not set; skipping admin seed.")

        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


# --- Database Helpers for Async Routes & Background Ball Hooks ---

def _match_exists(match_id: str) -> bool:
    db = SessionLocal()
    try:
        return db.query(Match.id).filter(Match.id == match_id).first() is not None
    finally:
        db.close()


def _save_ball_commentary(match_id: str, seq: int, text: str) -> bool:
    db = SessionLocal()
    try:
        ball = (
            db.query(Ball)
            .filter(Ball.match_id == match_id, Ball.seq == seq)
            .first()
        )
        if not ball:
            return False
        ball.commentary = text
        db.commit()
        return True
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _save_chat_message(match_id: str, user_id: int, user_name: str, text: str) -> dict:
    db = SessionLocal()
    try:
        msg = ChatMessage(
            match_id=match_id,
            user_id=user_id,
            user_name=user_name,
            text=text,
        )
        db.add(msg)
        db.commit()
        db.refresh(msg)
        return {
            "type": "chat",
            "id": msg.id,
            "match_id": msg.match_id,
            "user_id": msg.user_id,
            "user_name": msg.user_name,
            "text": msg.text,
            "created_at": msg.created_at.isoformat() if msg.created_at else None,
        }
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _score_over_and_fetch_leaderboard(
    match_id: str, innings: int, over_no: int, actual_runs: int
) -> tuple[int, list[dict]]:
    db = SessionLocal()
    try:
        scored = score_completed_over(db, match_id, innings, over_no, actual_runs)
        board = get_leaderboard(db, match_id) if scored > 0 else []
        return scored, board
    finally:
        db.close()


def _load_match_snapshot(match_id: str) -> tuple[Match | None, list[Ball]]:
    db = SessionLocal()
    try:
        match = db.query(Match).filter(Match.id == match_id).first()
        if not match:
            return None, []
        balls = (
            db.query(Ball)
            .filter(Ball.match_id == match_id)
            .order_by(Ball.seq.asc())
            .all()
        )
        db.expunge(match)
        for b in balls:
            db.expunge(b)
        return match, balls
    finally:
        db.close()


def _save_innings_summary(match_id: str, innings: int, highlights: list[str]) -> bool:
    db = SessionLocal()
    try:
        db.add(
            InningsSummary(
                match_id=match_id,
                innings=innings,
                highlights_json=json.dumps(highlights),
            )
        )
        db.commit()
        return True
    except IntegrityError:
        db.rollback()
        return False
    finally:
        db.close()


async def handle_ball_events(ball_dict: dict, scoreboard: dict, events: dict) -> None:
    match_id = ball_dict["match_id"]
    seq = ball_dict["seq"]

    # 1. Non-blocking 1-line AI commentary (M6a) — strip large scorecards table
    try:
        commentary_sb = {k: v for k, v in scoreboard.items() if k != "scorecards"}
        commentary = await generate_ball_commentary(ball_dict, commentary_sb)
        saved = await asyncio.to_thread(_save_ball_commentary, match_id, seq, commentary)
        if saved:
            update_cached_commentary(match_id, seq, commentary)
            await ws_hub.broadcast(
                match_id,
                {
                    "type": "commentary",
                    "match_id": match_id,
                    "seq": seq,
                    "commentary": commentary,
                    "text": commentary,
                },
            )
    except Exception as exc:
        logger.warning("Commentary task failed for %s seq=%s: %s", match_id, seq, exc)

    # 2. Prediction scoring + live leaderboard update (M4)
    over_done = events.get("over_completed")
    if over_done:
        try:
            scored, leaderboard = await asyncio.to_thread(
                _score_over_and_fetch_leaderboard,
                match_id,
                over_done["innings"],
                over_done["over"],
                over_done["runs"],
            )
            if scored > 0:
                await ws_hub.broadcast(
                    match_id,
                    {
                        "type": "leaderboard_update",
                        "match_id": match_id,
                        "innings": over_done["innings"],
                        "over": over_done["over"],
                        "actual_runs": over_done["runs"],
                        "leaderboard": leaderboard,
                    },
                )
        except Exception as exc:
            logger.warning("Prediction scoring failed: %s", exc)

    # 3. AI innings summary with 3 highlights (G2)
    completed_innings = events.get("innings_completed")
    if completed_innings:
        try:
            match, balls = await asyncio.to_thread(_load_match_snapshot, match_id)
            if match:
                highlights = await generate_innings_highlights(match, balls, completed_innings)
                saved = await asyncio.to_thread(
                    _save_innings_summary, match_id, completed_innings, highlights
                )
                if saved:
                    await ws_hub.broadcast(
                        match_id,
                        {
                            "type": "innings_summary",
                            "match_id": match_id,
                            "innings": completed_innings,
                            "highlights": highlights,
                        },
                    )
        except Exception as exc:
            logger.warning("Innings summary failed: %s", exc)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    seed_initial_data()
    register_ball_hook(handle_ball_events)
    sim_task = asyncio.create_task(run_demo_simulator())
    try:
        yield
    finally:
        sim_task.cancel()
        try:
            await sim_task
        except asyncio.CancelledError:
            pass
        await close_groq_client()


app = FastAPI(title="Krikbuzz Live API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


# --- Pydantic Schemas ---

class SignupRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=6, max_length=72)
    name: str = Field(min_length=1, max_length=120)

    @field_validator("name")
    @classmethod
    def strip_name(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Name cannot be empty")
        return cleaned


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=72)


class SimulateBallRequest(BaseModel):
    runs_off_bat: int = Field(default=0, ge=0, le=6)
    extras: int = Field(default=0, ge=0, le=7)
    extra_type: str | None = Field(default=None)
    is_wicket: bool = Field(default=False)
    wicket_type: str | None = Field(default=None)


class PredictionRequest(BaseModel):
    innings: int = Field(ge=1, le=2)
    over: int = Field(ge=1)
    bucket: Literal["0-5", "6-10", "11+"]


class ChatRequest(BaseModel):
    text: str = Field(min_length=1, max_length=500)

    @field_validator("text")
    @classmethod
    def strip_text(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Message cannot be empty")
        return cleaned


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=300)

    @field_validator("question")
    @classmethod
    def strip_question(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Question cannot be empty")
        return cleaned


def serialize_user(user: User) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "role": user.role,
    }


# --- Root, Health & Auth Routes ---

@app.api_route("/", methods=["GET", "HEAD"])
def root():
    return {
        "status": "ok",
        "service": "Krikbuzz Live API",
        "health": "/api/health",
        "docs": "/docs",
    }


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.post("/api/auth/signup", status_code=status.HTTP_201_CREATED)
def signup(body: SignupRequest, db: Session = Depends(get_db)):
    email = body.email.strip().lower()

    if db.query(User).filter(User.email == email).first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email is already registered.",
        )

    user = User(
        email=email,
        password_hash=hash_password(body.password),
        name=body.name,
        role="fan",
    )
    db.add(user)
    try:
        db.commit()
        db.refresh(user)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email is already registered.",
        )

    return {"token": create_access_token(user), "user": serialize_user(user)}


@app.post("/api/auth/login")
def login(body: LoginRequest, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    user = db.query(User).filter(User.email == email).first()

    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    return {"token": create_access_token(user), "user": serialize_user(user)}


@app.get("/api/auth/me")
def me(current_user: User = Depends(get_current_user)):
    return {"user": serialize_user(current_user)}


@app.get("/api/auth/admin-check")
def admin_check(admin_user: User = Depends(require_admin)):
    return {"status": "ok", "admin": admin_user.email}


# --- Match & Ball Routes ---

@app.get("/api/matches")
def list_matches(db: Session = Depends(get_db)):
    matches = db.query(Match).order_by(Match.created_at.asc()).all()
    payload = []
    for m in matches:
        balls = (
            db.query(Ball)
            .filter(Ball.match_id == m.id)
            .order_by(Ball.seq.asc())
            .all()
        )
        payload.append(
            {
                "id": m.id,
                "team_a": m.team_a,
                "team_b": m.team_b,
                "batting_first": m.batting_first,
                "status": m.status,
                "innings": m.innings,
                "max_overs": m.max_overs,
                "target": m.target,
                "current_seq": m.current_seq,
                "scoreboard": compute_scoreboard(m, balls),
            }
        )
    return {"matches": payload}


@app.get("/api/matches/{match_id}")
def get_match(match_id: str, db: Session = Depends(get_db)):
    match = db.query(Match).filter(Match.id == match_id).first()
    if not match:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found.")

    balls = (
        db.query(Ball)
        .filter(Ball.match_id == match_id)
        .order_by(Ball.seq.asc())
        .all()
    )
    return {
        "id": match.id,
        "team_a": match.team_a,
        "team_b": match.team_b,
        "batting_first": match.batting_first,
        "status": match.status,
        "innings": match.innings,
        "max_overs": match.max_overs,
        "target": match.target,
        "current_seq": match.current_seq,
        "scoreboard": compute_scoreboard(match, balls),
    }


@app.get("/api/matches/{match_id}/balls")
def get_match_balls(
    match_id: str,
    since: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    match = db.query(Match).filter(Match.id == match_id).first()
    if not match:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found.")

    balls = (
        db.query(Ball)
        .filter(Ball.match_id == match_id, Ball.seq > since)
        .order_by(Ball.seq.asc())
        .all()
    )
    return {"balls": [serialize_ball(b) for b in balls]}


@app.post("/api/matches/{match_id}/simulate")
async def simulate_ball_endpoint(
    match_id: str,
    body: SimulateBallRequest | None = None,
    _admin: User = Depends(require_admin),
):
    override = body.model_dump() if body is not None else None
    result = await simulate_one_ball(match_id, override=override)
    if result is None:
        if not await asyncio.to_thread(_match_exists, match_id):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found.")
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Match is currently completed and awaiting reset.",
        )

    ball_dict, scoreboard, events = result
    return {"ball": ball_dict, "scoreboard": scoreboard, "events": events}


# --- Predictions & Leaderboard (M4) ---

@app.post("/api/matches/{match_id}/predictions", status_code=status.HTTP_201_CREATED)
def submit_prediction(
    match_id: str,
    body: PredictionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # Row lock on Match serializes prediction checks against incoming ball inserts
    match = db.query(Match).filter(Match.id == match_id).with_for_update().first()
    if not match:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found.")

    locked, reason = is_over_locked(db, match, body.innings, body.over)
    if locked:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=reason)

    pred = Prediction(
        match_id=match_id,
        user_id=current_user.id,
        innings=body.innings,
        over_no=body.over,
        bucket=body.bucket,
        points=None,
    )
    db.add(pred)
    try:
        db.commit()
        db.refresh(pred)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"You already submitted a prediction for innings {body.innings}, over {body.over}.",
        )

    return {
        "prediction": {
            "id": pred.id,
            "match_id": pred.match_id,
            "innings": pred.innings,
            "over": pred.over_no,
            "bucket": pred.bucket,
            "points": pred.points,
        }
    }


@app.get("/api/matches/{match_id}/predictions/me")
def get_my_predictions(
    match_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    preds = (
        db.query(Prediction)
        .filter(Prediction.match_id == match_id, Prediction.user_id == current_user.id)
        .order_by(Prediction.innings.asc(), Prediction.over_no.asc())
        .all()
    )
    return {
        "predictions": [
            {
                "id": p.id,
                "innings": p.innings,
                "over": p.over_no,
                "bucket": p.bucket,
                "points": p.points,
            }
            for p in preds
        ]
    }


@app.get("/api/matches/{match_id}/leaderboard")
def leaderboard_endpoint(match_id: str, db: Session = Depends(get_db)):
    if not db.query(Match.id).filter(Match.id == match_id).first():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found.")
    return {"leaderboard": get_leaderboard(db, match_id)}


# --- Fan Chat with Rate Limit & AI Moderation (M5) ---

@app.get("/api/matches/{match_id}/chat")
def get_chat_history(
    match_id: str,
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    if not db.query(Match.id).filter(Match.id == match_id).first():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found.")

    rows = (
        db.query(ChatMessage)
        .filter(ChatMessage.match_id == match_id)
        .order_by(ChatMessage.id.desc())
        .limit(limit)
        .all()
    )
    rows.reverse()
    return {
        "messages": [
            {
                "id": r.id,
                "match_id": r.match_id,
                "user_id": r.user_id,
                "user_name": r.user_name,
                "text": r.text,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ]
    }


@app.post("/api/matches/{match_id}/chat", status_code=status.HTTP_201_CREATED)
async def post_chat_message(
    match_id: str,
    body: ChatRequest,
    current_user: User = Depends(get_current_user),
):
    if not await asyncio.to_thread(_match_exists, match_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found.")

    # Check rate limit FIRST so spammers can't burn Groq tokens
    _check_chat_rate_limit(current_user.id)

    abusive, reason = await is_chat_abusive(body.text)
    if abusive:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=reason or "Message blocked by moderation.",
        )

    payload = await asyncio.to_thread(
        _save_chat_message, match_id, current_user.id, current_user.name, body.text
    )
    await ws_hub.broadcast(match_id, payload)
    return {"message": payload}


# --- AI "Ask the Match" (M6b) & Innings Summaries (G2) ---

@app.post("/api/matches/{match_id}/ask")
async def ask_match_endpoint(match_id: str, body: AskRequest):
    match, balls = await asyncio.to_thread(_load_match_snapshot, match_id)
    if not match:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found.")

    answer = await answer_match_question(match, balls, body.question)
    return {"answer": answer}


@app.get("/api/matches/{match_id}/summaries")
def get_innings_summaries(match_id: str, db: Session = Depends(get_db)):
    if not db.query(Match.id).filter(Match.id == match_id).first():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found.")

    rows = (
        db.query(InningsSummary)
        .filter(InningsSummary.match_id == match_id)
        .order_by(InningsSummary.innings.asc())
        .all()
    )
    return {
        "summaries": [
            {"innings": r.innings, "highlights": json.loads(r.highlights_json)}
            for r in rows
        ]
    }


# --- Realtime WebSocket Endpoint ---

@app.websocket("/ws")
async def match_websocket(
    ws: WebSocket,
    matchId: str = Query(...),
    since: int = Query(default=0, ge=0),
):
    await ws.accept()
    client = ws_hub.register(matchId, ws, initial_since=since)

    try:
        exists, missed_messages = await get_missed_ball_messages(matchId, since)
        if not exists:
            await ws.close(code=1008, reason="Match not found")
            return

        await ws_hub.finish_replay(matchId, client, missed_messages)

        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        logger.exception("WS error for match '%s' (since=%s): %s", matchId, since, exc)
        with suppress(Exception):
            await ws.close(code=1011, reason="Internal server error")
    finally:
        ws_hub.unregister(matchId, client)