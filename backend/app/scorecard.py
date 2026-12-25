from collections import defaultdict

from app.models import Ball, Match
from app.squads import (
    get_batting_squad,
    get_bowler_pool,
    reconstruct_crease,
    team_for_innings,
)


def format_overs(legal_balls: int) -> str:
    return f"{legal_balls // 6}.{legal_balls % 6}"


def format_ball_label(over_no: int, ball_in_over: int) -> str:
    return f"{max(0, over_no - 1)}.{ball_in_over}"


def serialize_ball(ball: Ball) -> dict:
    return {
        "id": ball.id,
        "match_id": ball.match_id,
        "seq": ball.seq,
        "innings": ball.innings,
        "over_no": ball.over_no,
        "ball_in_over": ball.ball_in_over,
        "ball_label": format_ball_label(ball.over_no, ball.ball_in_over),
        "is_legal": ball.is_legal,
        "runs_off_bat": ball.runs_off_bat,
        "extras": ball.extras,
        "total_runs": ball.runs_off_bat + ball.extras,
        "extra_type": ball.extra_type,
        "is_wicket": ball.is_wicket,
        "wicket_type": ball.wicket_type,
        "batter": ball.batter,
        "bowler": ball.bowler,
        "commentary": ball.commentary,
        "created_at": ball.created_at.isoformat() if ball.created_at else None,
    }


def _innings_teams(match: Match, innings: int) -> tuple[str, str]:
    """Kept exported for app.ai_service compatibility."""
    return team_for_innings(match, innings)


def _format_dismissal(wicket_type: str | None, bowler: str) -> str:
    wt = (wicket_type or "").strip().lower()
    if wt == "run out":
        return "run out"
    if wt == "bowled":
        return f"b {bowler}"
    if wt == "lbw":
        return f"lbw b {bowler}"
    if wt == "stumped":
        return f"st b {bowler}"
    if wt == "caught":
        return f"caught b {bowler}"
    if wt:
        return f"{wt} b {bowler}"
    return "out"


def _empty_batter(name: str) -> dict:
    return {
        "name": name,
        "runs": 0,
        "balls": 0,
        "fours": 0,
        "sixes": 0,
        "strike_rate": 0.0,
        "is_out": False,
        "dismissal": "not out",
        "on_strike": False,
        "is_active": False,
    }


def _empty_bowler(name: str) -> dict:
    return {
        "name": name,
        "legal_balls": 0,
        "overs": "0.0",
        "maidens": 0,
        "runs": 0,
        "wickets": 0,
        "wides": 0,
        "noballs": 0,
        "economy": 0.0,
        "is_current": False,
    }


def compute_innings_stats(balls: list[Ball]) -> dict:
    """Compact per-innings stats used by app.ai_service."""
    runs = 0
    wickets = 0
    legal_balls = 0
    extras_total = 0
    extras_by_type: dict[str, int] = defaultdict(int)
    over_totals: dict[int, dict] = {}

    batters: dict[str, dict] = {}
    bowlers: dict[str, dict] = {}

    for b in balls:
        ball_total = b.runs_off_bat + b.extras
        runs += ball_total
        extras_total += b.extras
        if b.extra_type and b.extras > 0:
            extras_by_type[b.extra_type] += b.extras
        if b.is_legal:
            legal_balls += 1
        if b.is_wicket:
            wickets += 1

        ov = over_totals.setdefault(
            b.over_no,
            {"over": b.over_no, "runs": 0, "wickets": 0, "legal_balls": 0},
        )
        ov["runs"] += ball_total
        if b.is_wicket:
            ov["wickets"] += 1
        if b.is_legal:
            ov["legal_balls"] += 1

        bat = batters.setdefault(
            b.batter,
            {"name": b.batter, "runs": 0, "balls": 0, "fours": 0, "sixes": 0, "out": False},
        )
        bat["runs"] += b.runs_off_bat
        if b.extra_type != "wide":
            bat["balls"] += 1
        if b.runs_off_bat == 4:
            bat["fours"] += 1
        elif b.runs_off_bat == 6:
            bat["sixes"] += 1
        if b.is_wicket:
            bat["out"] = True

        bowl = bowlers.setdefault(
            b.bowler,
            {"name": b.bowler, "legal_balls": 0, "runs": 0, "wickets": 0},
        )
        if b.is_legal:
            bowl["legal_balls"] += 1
        bowl_runs = b.runs_off_bat + (b.extras if b.extra_type in ("wide", "noball") else 0)
        bowl["runs"] += bowl_runs
        if b.is_wicket and (b.wicket_type or "").strip().lower() != "run out":
            bowl["wickets"] += 1

    batter_list = []
    for stat in batters.values():
        sr = round((stat["runs"] * 100) / stat["balls"], 1) if stat["balls"] > 0 else 0.0
        batter_list.append({**stat, "strike_rate": sr})

    bowler_list = []
    for stat in bowlers.values():
        econ = round((stat["runs"] * 6) / stat["legal_balls"], 2) if stat["legal_balls"] > 0 else 0.0
        bowler_list.append(
            {
                "name": stat["name"],
                "overs": format_overs(stat["legal_balls"]),
                "legal_balls": stat["legal_balls"],
                "runs": stat["runs"],
                "wickets": stat["wickets"],
                "economy": econ,
            }
        )

    run_rate = round((runs * 6) / legal_balls, 2) if legal_balls > 0 else 0.0
    sorted_overs = [over_totals[k] for k in sorted(over_totals.keys())]

    return {
        "runs": runs,
        "wickets": wickets,
        "legal_balls": legal_balls,
        "overs": format_overs(legal_balls),
        "run_rate": run_rate,
        "extras": extras_total,
        "extras_breakdown": dict(extras_by_type),
        "batters": batter_list,
        "bowlers": bowler_list,
        "over_totals": sorted_overs,
    }


def _build_innings_scorecard(
    match: Match,
    innings: int,
    inn_balls: list[Ball],
    is_completed: bool,
) -> tuple[dict, dict, list[dict]]:
    bat_team, bowl_team = team_for_innings(match, innings)
    bat_squad = get_batting_squad(bat_team)
    bowl_pool = get_bowler_pool(bowl_team)

    striker, non_striker, current_bowler, _, _ = reconstruct_crease(
        inn_balls, bat_squad, bowl_pool
    )

    batters: dict[str, dict] = {}
    batting_order: list[str] = []

    def ensure_batter(name: str) -> dict:
        if name not in batters:
            batters[name] = _empty_batter(name)
            batting_order.append(name)
        return batters[name]

    ensure_batter(bat_squad[0])
    ensure_batter(bat_squad[1])

    bowlers: dict[str, dict] = {}
    bowling_order: list[str] = []

    def ensure_bowler(name: str) -> dict:
        if name not in bowlers:
            bowlers[name] = _empty_bowler(name)
            bowling_order.append(name)
        return bowlers[name]

    extras = {"total": 0, "wides": 0, "noballs": 0, "legbyes": 0, "byes": 0}
    fow: list[dict] = []
    over_map: dict[int, dict] = {}

    total_runs = 0
    total_wickets = 0
    legal_balls = 0
    next_idx = 2

    for b in inn_balls:
        ball_total = b.runs_off_bat + b.extras
        total_runs += ball_total

        if b.is_legal:
            legal_balls += 1

        if b.extras > 0:
            extras["total"] += b.extras
            if b.extra_type == "wide":
                extras["wides"] += b.extras
            elif b.extra_type == "noball":
                extras["noballs"] += b.extras
            elif b.extra_type == "legbye":
                extras["legbyes"] += b.extras
            elif b.extra_type == "bye":
                extras["byes"] += b.extras

        bat_row = ensure_batter(b.batter)
        if b.extra_type != "wide":
            bat_row["balls"] += 1
        bat_row["runs"] += b.runs_off_bat
        if b.runs_off_bat == 4:
            bat_row["fours"] += 1
        elif b.runs_off_bat == 6:
            bat_row["sixes"] += 1

        bowl_row = ensure_bowler(b.bowler)
        bowler_runs = b.runs_off_bat
        if b.extra_type == "wide":
            bowler_runs += b.extras
            bowl_row["wides"] += b.extras
        elif b.extra_type == "noball":
            bowler_runs += b.extras
            bowl_row["noballs"] += b.extras

        bowl_row["runs"] += bowler_runs
        if b.is_legal:
            bowl_row["legal_balls"] += 1

        ov = over_map.setdefault(
            b.over_no,
            {
                "over": b.over_no,
                "bowler": b.bowler,
                "runs": 0,
                "bowler_runs": 0,
                "wickets": 0,
                "legal_balls": 0,
            },
        )
        ov["runs"] += ball_total
        ov["bowler_runs"] += bowler_runs
        if b.is_legal:
            ov["legal_balls"] += 1

        if b.is_wicket:
            total_wickets += 1
            ov["wickets"] += 1
            bat_row["is_out"] = True
            bat_row["dismissal"] = _format_dismissal(b.wicket_type, b.bowler)
            if (b.wicket_type or "").strip().lower() != "run out":
                bowl_row["wickets"] += 1
            fow.append(
                {
                    "wicket_no": total_wickets,
                    "score": total_runs,
                    "batter": b.batter,
                    "overs": format_overs(legal_balls),
                }
            )
            if next_idx < len(bat_squad):
                ensure_batter(bat_squad[next_idx])
                next_idx += 1

    for ov in over_map.values():
        if ov["legal_balls"] >= 6 and ov["bowler_runs"] == 0:
            bowlers[ov["bowler"]]["maidens"] += 1

    batting_list = []
    for name in batting_order:
        row = batters[name]
        row["strike_rate"] = (
            round((row["runs"] / row["balls"]) * 100, 1) if row["balls"] > 0 else 0.0
        )
        if not is_completed and not row["is_out"] and name in (striker, non_striker):
            row["is_active"] = True
            row["on_strike"] = name == striker
        batting_list.append(row)

    seen = set(batting_order)
    yet_to_bat = [name for name in bat_squad if name not in seen]

    bowling_list = []
    for name in bowling_order:
        row = bowlers[name]
        lb = row["legal_balls"]
        row["overs"] = format_overs(lb)
        row["economy"] = round(row["runs"] / (lb / 6), 2) if lb > 0 else 0.0
        row["is_current"] = (not is_completed) and (name == current_bowler)
        bowling_list.append(row)

    run_rate = round(total_runs / (legal_balls / 6), 2) if legal_balls > 0 else 0.0

    striker_row = batters.get(striker) or _empty_batter(striker)
    non_striker_row = batters.get(non_striker) or _empty_batter(non_striker)
    bowler_row = bowlers.get(current_bowler) or _empty_bowler(current_bowler)

    crease = {
        "striker": {
            "name": striker_row["name"],
            "runs": striker_row["runs"],
            "balls": striker_row["balls"],
            "fours": striker_row["fours"],
            "sixes": striker_row["sixes"],
            "on_strike": not is_completed and not striker_row["is_out"],
        },
        "non_striker": {
            "name": non_striker_row["name"],
            "runs": non_striker_row["runs"],
            "balls": non_striker_row["balls"],
            "fours": non_striker_row["fours"],
            "sixes": non_striker_row["sixes"],
            "on_strike": False,
        },
        "bowler": {
            "name": bowler_row["name"],
            "wickets": bowler_row["wickets"],
            "runs": bowler_row["runs"],
            "overs": bowler_row["overs"],
            "economy": bowler_row["economy"],
        },
    }

    over_totals = [
        {
            "over": ov["over"],
            "runs": ov["runs"],
            "wickets": ov["wickets"],
            "legal_balls": ov["legal_balls"],
        }
        for ov in sorted(over_map.values(), key=lambda x: x["over"])
    ]

    card = {
        "innings": innings,
        "batting_team": bat_team,
        "bowling_team": bowl_team,
        "runs": total_runs,
        "wickets": total_wickets,
        "legal_balls": legal_balls,
        "overs": format_overs(legal_balls),
        "run_rate": run_rate,
        "completed": is_completed,
        "batting": batting_list,
        "yet_to_bat": yet_to_bat,
        "bowling": bowling_list,
        "extras": extras,
        "fow": fow,
    }
    return card, crease, over_totals


def compute_scoreboard(match: Match, all_balls: list[Ball]) -> dict:
    inn1_balls = [b for b in all_balls if b.innings == 1]
    inn2_balls = [b for b in all_balls if b.innings == 2]

    inn1_completed = match.innings == 2 or match.status == "completed"
    inn1_card, inn1_crease, inn1_overs = _build_innings_scorecard(
        match, 1, inn1_balls, inn1_completed
    )

    scorecards: dict[str, dict] = {"1": inn1_card}
    inn2_card = None

    if match.innings == 2 or match.status == "completed":
        inn2_completed = match.status == "completed"
        inn2_card, inn2_crease, inn2_overs = _build_innings_scorecard(
            match, 2, inn2_balls, inn2_completed
        )
        scorecards["2"] = inn2_card
        active_card = inn2_card
        active_crease = inn2_crease
        active_balls = inn2_balls
        active_overs = inn2_overs
    else:
        active_card = inn1_card
        active_crease = inn1_crease
        active_balls = inn1_balls
        active_overs = inn1_overs

    max_balls = match.max_overs * 6
    balls_remaining = max(0, max_balls - active_card["legal_balls"])
    required_runs = None
    required_rate = None
    result = None

    if match.innings == 2 and match.target is not None:
        required_runs = max(0, match.target - active_card["runs"])
        if match.status == "completed":
            if active_card["runs"] >= match.target:
                wkts_left = max(0, 10 - active_card["wickets"])
                result = f"{active_card['batting_team']} won by {wkts_left} wicket{'s' if wkts_left != 1 else ''}"
            elif active_card["runs"] == match.target - 1:
                result = "Match tied"
            else:
                margin = (match.target - 1) - active_card["runs"]
                result = f"{inn1_card['batting_team']} won by {margin} run{'s' if margin != 1 else ''}"
            required_runs = None
        elif balls_remaining > 0 and required_runs > 0:
            required_rate = round(required_runs / (balls_remaining / 6), 2)
        elif required_runs == 0:
            required_rate = 0.0

    # Upcoming over accepting predictions (matches PredictionPanel + old contract)
    if match.status == "completed":
        next_predictable_over = None
    else:
        current_over_no = (active_card["legal_balls"] // 6) + 1
        next_predictable_over = (
            current_over_no + 1
            if any(b.over_no == current_over_no for b in active_balls)
            else current_over_no
        )
        if next_predictable_over > match.max_overs:
            next_predictable_over = None

    top_batter = max(
        active_card["batting"],
        key=lambda r: (r["runs"], -r["balls"]),
        default=None,
    )
    top_bowler = max(
        active_card["bowling"],
        key=lambda r: (r["wickets"], -r["runs"]),
        default=None,
    )

    innings_1_summary = {
        "team": inn1_card["batting_team"],
        "runs": inn1_card["runs"],
        "wickets": inn1_card["wickets"],
        "overs": inn1_card["overs"],
        "run_rate": inn1_card["run_rate"],
    }
    innings_2_summary = (
        {
            "team": inn2_card["batting_team"],
            "runs": inn2_card["runs"],
            "wickets": inn2_card["wickets"],
            "overs": inn2_card["overs"],
            "run_rate": inn2_card["run_rate"],
        }
        if inn2_card is not None
        else None
    )

    return {
        "match_id": match.id,
        "status": match.status,
        "innings": match.innings,
        "max_overs": match.max_overs,
        "batting_team": active_card["batting_team"],
        "bowling_team": active_card["bowling_team"],
        "runs": active_card["runs"],
        "wickets": active_card["wickets"],
        "legal_balls": active_card["legal_balls"],
        "overs": active_card["overs"],
        "run_rate": active_card["run_rate"],
        "extras": active_card["extras"]["total"],
        "target": match.target,
        "required_runs": required_runs,
        "required_rate": required_rate,
        "balls_remaining": balls_remaining,
        "current_seq": match.current_seq,
        "next_predictable_over": next_predictable_over,
        "result": result,
        "innings_1": innings_1_summary,
        "innings_2": innings_2_summary,
        "last_6": [serialize_ball(b) for b in active_balls[-6:]],
        "over_totals": active_overs,
        "top_batter": top_batter,
        "top_bowler": top_bowler,
        "crease": active_crease,
        "scorecards": scorecards,
    }