from types import SimpleNamespace
from app.scorecard import compute_scoreboard
from app.simulator import roll_toss


def _match(batting_first="IND", innings=1, status="live", max_overs=20, target=None):
    return SimpleNamespace(
        id="demo",
        team_a="IND",
        team_b="AUS",
        batting_first=batting_first,
        toss_winner=batting_first,
        toss_decision="bat",
        status=status,
        innings=innings,
        max_overs=max_overs,
        target=target,
        current_seq=0,
    )


def _ball(
    seq,
    innings=1,
    is_legal=True,
    runs_off_bat=0,
    extras=0,
    extra_type=None,
    is_wicket=False,
    wicket_type=None,
    batter="Rohit Sharma",
    bowler="Pat Cummins",
    over_no=1,
    ball_in_over=1,
    match_id="demo",
):
    return SimpleNamespace(
        id=seq,
        match_id=match_id,
        seq=seq,
        innings=innings,
        over_no=over_no,
        ball_in_over=ball_in_over,
        is_legal=is_legal,
        runs_off_bat=runs_off_bat,
        extras=extras,
        extra_type=extra_type,
        total_runs=runs_off_bat + extras,
        is_wicket=is_wicket,
        wicket_type=wicket_type,
        batter=batter,
        bowler=bowler,
        commentary=None,
        created_at=None,
    )


def test_zero_balls_no_division_by_zero():
    sb = compute_scoreboard(_match(), [])
    assert sb["runs"] == 0
    assert sb["wickets"] == 0
    assert sb["overs"] == "0.0"
    assert float(sb["run_rate"]) == 0.0


def test_legal_balls_wides_noballs_overs_and_rr():
    balls = [
        _ball(1, runs_off_bat=4, ball_in_over=1),
        _ball(2, is_legal=False, extras=1, extra_type="wide", ball_in_over=1),
        _ball(3, is_legal=False, runs_off_bat=2, extras=1, extra_type="noball", ball_in_over=1),
        _ball(4, runs_off_bat=1, ball_in_over=2),
        _ball(5, runs_off_bat=0, ball_in_over=3),
        _ball(6, runs_off_bat=1, ball_in_over=4),
        _ball(7, runs_off_bat=2, ball_in_over=5),
        _ball(8, runs_off_bat=0, ball_in_over=6),
        _ball(9, runs_off_bat=1, over_no=2, ball_in_over=1),
    ]
    sb = compute_scoreboard(_match(), balls)
    # 7 legal balls => 1.1 overs; total runs = 4+1+3+1+0+1+2+0+1 = 13
    assert sb["runs"] == 13
    assert sb["overs"] == "1.1"
    assert sb["extras"] == 2
    assert round(float(sb["run_rate"]), 2) == round(13 / (7 / 6), 2)


def test_run_out_not_credited_to_bowler():
    balls = [
        _ball(1, is_wicket=True, wicket_type="run out", batter="Yashasvi Jaiswal", bowler="Pat Cummins"),
    ]
    sb = compute_scoreboard(_match(), balls)
    assert sb["wickets"] == 1
    assert sb["top_bowler"] is None or sb["top_bowler"]["wickets"] == 0


def test_roll_toss_consistency():
    for _ in range(30):
        winner, decision, batting_first = roll_toss("IND", "AUS")
        assert winner in {"IND", "AUS"}
        assert decision in {"bat", "bowl"}
        if decision == "bat":
            assert batting_first == winner
        else:
            assert batting_first != winner