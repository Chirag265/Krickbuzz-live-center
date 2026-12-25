from app.models import Ball, Match

SQUADS = {
    "IND": [
        "Rohit Sharma", "Yashasvi Jaiswal", "Virat Kohli", "Suryakumar Yadav",
        "Rishabh Pant", "Hardik Pandya", "Ravindra Jadeja", "Axar Patel",
        "Kuldeep Yadav", "Jasprit Bumrah", "Arshdeep Singh",
    ],
    "AUS": [
        "Travis Head", "David Warner", "Mitchell Marsh", "Glenn Maxwell",
        "Marcus Stoinis", "Tim David", "Matthew Wade", "Pat Cummins",
        "Mitchell Starc", "Adam Zampa", "Josh Hazlewood",
    ],
}

# 5 specialist bowlers per side (4 overs each in a 20-over innings, no back-to-back overs)
BOWLERS = {
    "IND": ["Ravindra Jadeja", "Axar Patel", "Kuldeep Yadav", "Jasprit Bumrah", "Arshdeep Singh"],
    "AUS": ["Marcus Stoinis", "Pat Cummins", "Mitchell Starc", "Adam Zampa", "Josh Hazlewood"],
}


def team_for_innings(match: Match, innings: int) -> tuple[str, str]:
    other = match.team_b if match.batting_first == match.team_a else match.team_a
    if innings == 1:
        return match.batting_first, other
    return other, match.batting_first


def get_batting_squad(team: str) -> list[str]:
    return SQUADS.get(team, SQUADS["IND"])


def get_bowler_pool(team: str) -> list[str]:
    if team in BOWLERS:
        return BOWLERS[team]
    return get_batting_squad(team)[-5:]


def reconstruct_crease(
    innings_balls: list[Ball],
    batting_squad: list[str],
    bowler_pool: list[str],
) -> tuple[str, str, str, int, int]:
    """Rebuilds striker, non-striker, bowler & legal count purely from DB balls (restart-safe)."""
    striker = batting_squad[0]
    non_striker = batting_squad[1]
    next_idx = 2
    legal_balls = 0

    for b in innings_balls:
        if b.is_legal:
            legal_balls += 1

        if b.extra_type in ("bye", "legbye"):
            if b.extras % 2 == 1:
                striker, non_striker = non_striker, striker
        elif b.extra_type == "wide":
            if max(0, b.extras - 1) % 2 == 1:
                striker, non_striker = non_striker, striker
        else:
            if b.runs_off_bat % 2 == 1:
                striker, non_striker = non_striker, striker

        if b.is_wicket and next_idx < len(batting_squad):
            striker = batting_squad[next_idx]
            next_idx += 1

        if b.is_legal and b.ball_in_over == 6:
            striker, non_striker = non_striker, striker

    over_no = (legal_balls // 6) + 1
    bowler = bowler_pool[(over_no - 1) % len(bowler_pool)]
    return striker, non_striker, bowler, legal_balls, over_no