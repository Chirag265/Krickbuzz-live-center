import asyncio
import logging
import os
import random
import time
from typing import Awaitable, Callable

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import Ball, InningsSummary, Match, Prediction
from app.scorecard import compute_scoreboard, serialize_ball
from app.squads import (
    get_batting_squad,
    get_bowler_pool,
    reconstruct_crease,
    team_for_innings,
)
from app.ws_hub import ws_hub

logger = logging.getLogger("krikbuzz.sim")


def _env_float(name: str, default: float, min_value: float = 0.0) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return max(min_value, float(raw))
    except ValueError:
        return default


SIM_ENABLED = os.getenv("SIM_ENABLED", "true").strip().lower() in ("true", "1", "yes", "on")
# Default 2.7s keeps cadence smooth and strictly <= 3.0s even if env var is unset
SIM_INTERVAL_SECONDS = _env_float("SIM_INTERVAL_SECONDS", 2.7, min_value=0.5)
# Default 0.0s avoids pushing over transitions past the 3s delivery rule
SIM_OVER_BREAK_SECONDS = _env_float("SIM_OVER_BREAK_SECONDS", 0.0, min_value=0.0)
RESET_PAUSE_SECONDS = _env_float("SIM_RESET_PAUSE_SECONDS", 8.0, min_value=1.0)
# Tight jitter prevents rapid 2.0s bursts while never exceeding SIM_INTERVAL_SECONDS
SIM_JITTER_RATIO = min(0.5, _env_float("SIM_JITTER_RATIO", 0.05, min_value=0.0))

# Realistic T20 delivery outcome weights (sum = 100.0)
OUTCOMES = [
    {"runs": 0, "extras": 0, "extra_type": None, "legal": True, "wicket": False, "weight": 30.0},
    {"runs": 1, "extras": 0, "extra_type": None, "legal": True, "wicket": False, "weight": 29.0},
    {"runs": 2, "extras": 0, "extra_type": None, "legal": True, "wicket": False, "weight": 11.0},
    {"runs": 3, "extras": 0, "extra_type": None, "legal": True, "wicket": False, "weight": 1.5},
    {"runs": 4, "extras": 0, "extra_type": None, "legal": True, "wicket": False, "weight": 12.0},
    {"runs": 6, "extras": 0, "extra_type": None, "legal": True, "wicket": False, "weight": 6.5},
    {"runs": 0, "extras": 1, "extra_type": "wide", "legal": False, "wicket": False, "weight": 3.0},
    {"runs": 0, "extras": 1, "extra_type": "noball", "legal": False, "wicket": False, "weight": 1.5},
    {"runs": 0, "extras": 1, "extra_type": "legbye", "legal": True, "wicket": False, "weight": 1.5},
    {"runs": 0, "extras": 0, "extra_type": None, "legal": True, "wicket": True, "weight": 4.0},
]
_OUTCOME_WEIGHTS = [o["weight"] for o in OUTCOMES]
WICKET_TYPES = ["caught", "bowled", "lbw", "run out", "stumped"]

_match_locks: dict[str, asyncio.Lock] = {}
_cache_locks: dict[str, asyncio.Lock] = {}
_ball_hooks: list[Callable[[dict, dict, dict], Awaitable[None]]] = []
_background_tasks: set[asyncio.Task] = set()

_cached_match_state: dict[str, dict] = {}
_last_committed_seq: dict[str, int] = {}
_reset_epoch: dict[str, int] = {}


def _get_lock(match_id: str) -> asyncio.Lock:
    lock = _match_locks.get(match_id)
    if lock is None:
        lock = asyncio.Lock()
        _match_locks[match_id] = lock
    return lock


def _get_cache_lock(match_id: str) -> asyncio.Lock:
    lock = _cache_locks.get(match_id)
    if lock is None:
        lock = asyncio.Lock()
        _cache_locks[match_id] = lock
    return lock


def _on_hook_done(task: asyncio.Task) -> None:
    _background_tasks.discard(task)
    if task.cancelled():
        return
    exc = task.exception()
    if exc is not None:
        logger.exception("Ball hook task failed: %s", exc, exc_info=exc)


def _spawn_hook(coro: Awaitable[None]) -> None:
    task = asyncio.create_task(coro)
    _background_tasks.add(task)
    task.add_done_callback(_on_hook_done)


def register_ball_hook(hook: Callable[[dict, dict, dict], Awaitable[None]]) -> None:
    if hook not in _ball_hooks:
        _ball_hooks.append(hook)


def _load_cache_from_db(match_id: str) -> dict | None:
    db: Session = SessionLocal()
    try:
        match = db.execute(
            select(Match).where(Match.id == match_id)
        ).scalar_one_or_none()
        if not match:
            return None

        all_balls = list(
            db.execute(
                select(Ball)
                .where(Ball.match_id == match_id)
                .order_by(Ball.seq.asc())
            ).scalars().all()
        )
        return {
            "current_seq": match.current_seq,
            "balls": [serialize_ball(b) for b in all_balls],
            "scoreboard": compute_scoreboard(match, all_balls),
        }
    finally:
        db.close()


async def get_missed_ball_messages(match_id: str, since: int) -> tuple[bool, list[dict]]:
    cache = _cached_match_state.get(match_id)
    if cache is None:
        async with _get_cache_lock(match_id):
            cache = _cached_match_state.get(match_id)
            if cache is None:
                loaded: dict | None = None
                for _ in range(3):
                    epoch_before = _reset_epoch.get(match_id, 0)
                    loaded = await asyncio.to_thread(_load_cache_from_db, match_id)
                    if loaded is None:
                        return False, []
                    stale_commit = loaded["current_seq"] < _last_committed_seq.get(match_id, 0)
                    stale_reset = _reset_epoch.get(match_id, 0) != epoch_before
                    if not stale_commit and not stale_reset:
                        _cached_match_state[match_id] = loaded
                        cache = loaded
                        break
                else:
                    cache = _cached_match_state.get(match_id) or loaded
                    if cache is None:
                        return False, []

    missed = [b for b in cache["balls"] if b["seq"] > since]
    if not missed:
        return True, []

    scoreboard = cache["scoreboard"]
    last_idx = len(missed) - 1
    messages = []
    for idx, b in enumerate(missed):
        msg = {"type": "ball", **b}
        if idx == last_idx:
            msg["scoreboard"] = scoreboard
        messages.append(msg)
    return True, messages


def update_cached_commentary(match_id: str, seq: int, commentary: str) -> None:
    cache = _cached_match_state.get(match_id)
    if not cache:
        return
    for b in reversed(cache["balls"]):
        if b["seq"] == seq:
            b["commentary"] = commentary
            return


def _pick_outcome(override: dict | None) -> dict:
    if override:
        extra_type = override.get("extra_type")
        is_legal = extra_type not in ("wide", "noball")
        raw_extras = override.get("extras")
        extras = int(raw_extras) if raw_extras is not None else (1 if extra_type else 0)
        raw_runs = override.get("runs_off_bat")
        runs = int(raw_runs) if raw_runs is not None else 0
        is_wicket = bool(override.get("is_wicket", False))
        return {
            "runs": runs,
            "extras": extras,
            "extra_type": extra_type,
            "legal": is_legal,
            "wicket": is_wicket,
            "wicket_type": override.get("wicket_type")
            or (random.choice(WICKET_TYPES) if is_wicket else None),
        }

    choice = random.choices(OUTCOMES, weights=_OUTCOME_WEIGHTS, k=1)[0]
    wicket_type = random.choice(WICKET_TYPES) if choice["wicket"] else None
    return {
        "runs": choice["runs"],
        "extras": choice["extras"],
        "extra_type": choice["extra_type"],
        "legal": choice["legal"],
        "wicket": choice["wicket"],
        "wicket_type": wicket_type,
    }


def _persist_next_ball(match_id: str, override: dict | None) -> tuple[dict, dict, dict] | None:
    db: Session = SessionLocal()
    try:
        match = db.execute(
            select(Match).where(Match.id == match_id).with_for_update()
        ).scalar_one_or_none()
        if not match or match.status == "completed":
            return None

        all_balls = list(
            db.execute(
                select(Ball)
                .where(Ball.match_id == match_id)
                .order_by(Ball.seq.asc())
            ).scalars().all()
        )
        innings_balls = [b for b in all_balls if b.innings == match.innings]

        bat_team, bowl_team = team_for_innings(match, match.innings)
        bat_squad = get_batting_squad(bat_team)
        bowl_pool = get_bowler_pool(bowl_team)

        striker, _non_striker, bowler, legal_before, over_no = reconstruct_crease(
            innings_balls, bat_squad, bowl_pool
        )

        outcome = _pick_outcome(override)
        if outcome["extra_type"] in ("wide", "noball") and not override:
            outcome["wicket"] = False
            outcome["wicket_type"] = None

        next_seq = match.current_seq + 1
        match.current_seq = next_seq

        if outcome["legal"]:
            ball_in_over = (legal_before % 6) + 1
            legal_after = legal_before + 1
        else:
            ball_in_over = legal_before % 6
            legal_after = legal_before

        ball = Ball(
            match_id=match_id,
            seq=next_seq,
            innings=match.innings,
            over_no=over_no,
            ball_in_over=ball_in_over,
            is_legal=outcome["legal"],
            runs_off_bat=outcome["runs"],
            extras=outcome["extras"],
            extra_type=outcome["extra_type"],
            is_wicket=outcome["wicket"],
            wicket_type=outcome["wicket_type"],
            batter=striker,
            bowler=bowler,
            commentary=None,
        )
        db.add(ball)
        all_balls.append(ball)

        innings_balls_after = innings_balls + [ball]
        inn_runs = sum(b.runs_off_bat + b.extras for b in innings_balls_after)
        inn_wickets = sum(1 for b in innings_balls_after if b.is_wicket)
        max_balls = match.max_overs * 6

        events: dict = {}
        over_finished = outcome["legal"] and ball_in_over == 6
        if over_finished:
            over_runs = sum(
                b.runs_off_bat + b.extras for b in innings_balls_after if b.over_no == over_no
            )
            events["over_completed"] = {
                "innings": match.innings,
                "over": over_no,
                "runs": over_runs,
            }

        innings_over = inn_wickets >= 10 or legal_after >= max_balls
        target_chased = match.innings == 2 and match.target is not None and inn_runs >= match.target

        if innings_over or target_chased:
            events["innings_completed"] = match.innings
            if over_no and "over_completed" not in events:
                over_runs = sum(
                    b.runs_off_bat + b.extras for b in innings_balls_after if b.over_no == over_no
                )
                events["over_completed"] = {
                    "innings": match.innings,
                    "over": over_no,
                    "runs": over_runs,
                }
            if match.innings == 1:
                match.innings = 2
                match.target = inn_runs + 1
            else:
                match.status = "completed"
                events["match_completed"] = True

        db.flush()
        db.refresh(ball)

        ball_dict = serialize_ball(ball)
        scoreboard = compute_scoreboard(match, all_balls)
        if events.get("match_completed"):
            events["result"] = scoreboard.get("result")

        db.commit()
        return ball_dict, scoreboard, events
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def roll_toss(team_a: str, team_b: str) -> tuple[str, str, str]:
    """Returns (toss_winner, toss_decision, batting_first)."""
    toss_winner = random.choice([team_a, team_b])
    toss_decision = random.choice(["bat", "bowl"])
    other = team_b if toss_winner == team_a else team_a
    batting_first = toss_winner if toss_decision == "bat" else other
    return toss_winner, toss_decision, batting_first


def _reset_demo_match(match_id: str) -> None:
    db: Session = SessionLocal()
    try:
        match = db.execute(
            select(Match).where(Match.id == match_id).with_for_update()
        ).scalar_one_or_none()
        if not match:
            return

        db.execute(delete(Ball).where(Ball.match_id == match_id))
        db.execute(delete(InningsSummary).where(InningsSummary.match_id == match_id))
        db.execute(delete(Prediction).where(Prediction.match_id == match_id))
        toss_winner, toss_decision, batting_first = roll_toss(match.team_a, match.team_b)
        match.toss_winner = toss_winner
        match.toss_decision = toss_decision
        match.batting_first = batting_first
        match.innings = 1
        match.target = None
        match.status = "live"
        continuing_seq = match.current_seq

        db.commit()
        logger.info("Reset match '%s' for next loop (continuing from seq %d).", match_id, continuing_seq)
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


async def _reset_demo_match_safe(match_id: str) -> None:
    async with _get_lock(match_id):
        await asyncio.to_thread(_reset_demo_match, match_id)
        _reset_epoch[match_id] = _reset_epoch.get(match_id, 0) + 1
        _cached_match_state.pop(match_id, None)


async def simulate_one_ball(
    match_id: str,
    override: dict | None = None,
) -> tuple[dict, dict, dict] | None:
    t0 = time.perf_counter()
    async with _get_lock(match_id):
        t_lock = time.perf_counter()
        result = await asyncio.to_thread(_persist_next_ball, match_id, override)
        t_db = time.perf_counter()
        if result is None:
            return None

        ball_dict, scoreboard, events = result

        if ball_dict["seq"] > _last_committed_seq.get(match_id, 0):
            _last_committed_seq[match_id] = ball_dict["seq"]

        cache = _cached_match_state.get(match_id)
        if cache is not None:
            if ball_dict["seq"] > cache["current_seq"]:
                cache["balls"].append(dict(ball_dict))
                cache["current_seq"] = ball_dict["seq"]
            cache["scoreboard"] = scoreboard

        ws_payload = {
            "type": "ball",
            **ball_dict,
            "scoreboard": scoreboard,
        }
        await ws_hub.broadcast(match_id, ws_payload)
        t_done = time.perf_counter()

        logger.info(
            "ball match=%s seq=%d lock_wait=%dms db=%dms broadcast=%dms",
            match_id,
            ball_dict["seq"],
            round((t_lock - t0) * 1000),
            round((t_db - t_lock) * 1000),
            round((t_done - t_db) * 1000),
        )

        for hook in _ball_hooks:
            _spawn_hook(hook(dict(ball_dict), scoreboard, events))

        return ball_dict, scoreboard, events


async def run_demo_simulator() -> None:
    if not SIM_ENABLED:
        logger.info("SIM_ENABLED=false; background demo simulator disabled.")
        return

    logger.info(
        "Starting always-live 'demo' simulator (interval=%.2fs, jitter=-%d%%, over_break=%.1fs, reset_pause=%.1fs).",
        SIM_INTERVAL_SECONDS,
        int(SIM_JITTER_RATIO * 100),
        SIM_OVER_BREAK_SECONDS,
        RESET_PAUSE_SECONDS,
    )
    while True:
        try:
            tick_start = time.monotonic()
            result = await simulate_one_ball("demo")
            tick_elapsed = time.monotonic() - tick_start
            if result is None:
                await asyncio.sleep(RESET_PAUSE_SECONDS)
                await _reset_demo_match_safe("demo")
                continue

            _ball, _scoreboard, events = result
            if events.get("match_completed"):
                logger.info(
                    "Demo match finished (%s). Looping in %.1fs.",
                    events.get("result"),
                    RESET_PAUSE_SECONDS,
                )
                await asyncio.sleep(RESET_PAUSE_SECONDS)
                await _reset_demo_match_safe("demo")
                continue

            # Only pause for over breaks when explicitly configured > 0;
            # otherwise keep normal ball cadence so over transitions never fire instantly (0s gap).
            if events.get("over_completed") and SIM_OVER_BREAK_SECONDS > 0:
                sleep_for = SIM_OVER_BREAK_SECONDS
            else:
                target_gap = SIM_INTERVAL_SECONDS * random.uniform(
                    1.0 - SIM_JITTER_RATIO, 1.0
                )
                sleep_for = max(0.25, target_gap - tick_elapsed)
        except asyncio.CancelledError:
            logger.info("Demo simulator stopped.")
            raise
        except Exception as exc:
            logger.exception("Simulator tick error: %s", exc)
            sleep_for = SIM_INTERVAL_SECONDS

        await asyncio.sleep(sleep_for)