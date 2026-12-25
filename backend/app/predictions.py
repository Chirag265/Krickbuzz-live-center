from sqlalchemy import case, desc, func
from sqlalchemy.orm import Session

from app.models import Ball, Match, Prediction, User

BUCKETS = ("0-5", "6-10", "11+")
BUCKET_INDEX = {b: idx for idx, b in enumerate(BUCKETS)}


def runs_to_bucket(runs: int) -> str:
    if runs <= 5:
        return "0-5"
    if runs <= 10:
        return "6-10"
    return "11+"


def score_bucket_prediction(predicted: str, actual_runs: int) -> int:
    actual = runs_to_bucket(actual_runs)
    diff = abs(BUCKET_INDEX[predicted] - BUCKET_INDEX[actual])
    if diff == 0:
        return 10  # Exact bucket
    if diff == 1:
        return 3   # Adjacent bucket (0-5 <-> 6-10 or 6-10 <-> 11+)
    return 0       # Opposite bucket (0-5 <-> 11+)


def score_completed_over(
    db: Session, match_id: str, innings: int, over_no: int, actual_runs: int
) -> int:
    """Scores all unscored predictions for a finished over. Returns count scored."""
    preds = (
        db.query(Prediction)
        .filter(
            Prediction.match_id == match_id,
            Prediction.innings == innings,
            Prediction.over_no == over_no,
            Prediction.points.is_(None),
        )
        .all()
    )
    for pred in preds:
        pred.points = score_bucket_prediction(pred.bucket, actual_runs)

    if preds:
        db.commit()
    return len(preds)


def get_leaderboard(db: Session, match_id: str, limit: int = 50) -> list[dict]:
    """Aggregates total points per fan across scored predictions for a match."""
    rows = (
        db.query(
            User.id.label("user_id"),
            User.name.label("name"),
            func.coalesce(func.sum(Prediction.points), 0).label("total_points"),
            func.count(Prediction.id).label("total_predictions"),
            func.count(Prediction.points).label("scored_predictions"),
            func.sum(case((Prediction.points == 10, 1), else_=0)).label("exact_hits"),
        )
        .join(Prediction, Prediction.user_id == User.id)
        .filter(Prediction.match_id == match_id)
        .group_by(User.id, User.name)
        .order_by(
            desc("total_points"),
            desc("exact_hits"),
            User.name.asc(),
        )
        .limit(limit)
        .all()
    )

    return [
        {
            "rank": idx + 1,
            "user_id": r.user_id,
            "name": r.name,
            "total_points": int(r.total_points or 0),
            "total_predictions": int(r.total_predictions or 0),
            "scored_predictions": int(r.scored_predictions or 0),
            "exact_hits": int(r.exact_hits or 0),
        }
        for idx, r in enumerate(rows)
    ]


def is_over_locked(db: Session, match: Match, innings: int, over_no: int) -> tuple[bool, str | None]:
    """Checks if an over can still accept predictions. Caller holds FOR UPDATE on Match."""
    if match.status == "completed":
        return True, "Match is completed."
    if innings < match.innings:
        return True, f"Innings {innings} is already finished."
    if innings > 2:
        return True, "Invalid innings number."
    if over_no < 1 or over_no > match.max_overs:
        return True, f"Over must be between 1 and {match.max_overs}."

    started = (
        db.query(Ball.id)
        .filter(
            Ball.match_id == match.id,
            Ball.innings == innings,
            Ball.over_no == over_no,
        )
        .first()
    )
    if started is not None:
        return True, f"Over {over_no} of innings {innings} has already started and is locked."
    return False, None