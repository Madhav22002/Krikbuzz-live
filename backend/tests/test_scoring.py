from types import SimpleNamespace

from app.scoring import calc_run_rate, current_score, format_overs, innings_complete, score_after_ball, score_balls


def ball(**kwargs):
    defaults = {
        "runs_off_bat": 0,
        "extras": 0,
        "is_legal": True,
        "wicket": False,
        "cycle": 1,
        "innings": 1,
        "seq": 1,
    }
    defaults.update(kwargs)
    return SimpleNamespace(**defaults)


def test_dot_ball_does_not_add_runs() -> None:
    score = score_balls([ball(seq=1)], cycle=1, innings=1)
    assert score.runs == 0
    assert score.wickets == 0
    assert score.legal_balls == 1
    assert score.overs == "0.1"
    assert score.run_rate == 0.0


def test_boundary_adds_runs_and_legal_ball() -> None:
    score = score_balls([ball(seq=1, runs_off_bat=4)], cycle=1, innings=1)
    assert score.runs == 4
    assert score.overs == "0.1"
    assert score.run_rate == 24.0


def test_wide_adds_run_but_not_legal_ball() -> None:
    score = score_balls(
        [ball(seq=1, extras=1, is_legal=False)],
        cycle=1,
        innings=1,
    )
    assert score.runs == 1
    assert score.legal_balls == 0
    assert score.overs == "0.0"
    assert score.run_rate == 0.0


def test_no_ball_adds_run_but_not_legal_ball() -> None:
    score = score_balls(
        [
            ball(seq=1, extras=1, is_legal=False),
            ball(seq=2, runs_off_bat=1),
        ],
        cycle=1,
        innings=1,
    )
    assert score.runs == 2
    assert score.legal_balls == 1
    assert score.overs == "0.1"
    assert score.run_rate == 12.0


def test_wicket_increments_wickets() -> None:
    score = score_balls([ball(seq=1, wicket=True)], cycle=1, innings=1)
    assert score.wickets == 1
    assert score.legal_balls == 1


def test_over_completes_after_six_legal_balls() -> None:
    balls = [ball(seq=i, runs_off_bat=1) for i in range(1, 7)]
    score = score_balls(balls, cycle=1, innings=1)
    assert score.legal_balls == 6
    assert score.overs == "1.0"
    assert score.runs == 6
    assert score.run_rate == 6.0


def test_extras_do_not_advance_overs() -> None:
    balls = [
        ball(seq=1, extras=1, is_legal=False),
        ball(seq=2, extras=1, is_legal=False),
        ball(seq=3, runs_off_bat=2),
    ]
    score = score_balls(balls, cycle=1, innings=1)
    assert score.legal_balls == 1
    assert score.overs == "0.1"
    assert score.runs == 4


def test_run_rate_zero_before_legal_ball() -> None:
    assert calc_run_rate(5, 0) == 0.0
    assert format_overs(0) == "0.0"


def test_current_score_uses_latest_innings() -> None:
    balls = [
        ball(seq=1, innings=1, runs_off_bat=6),
        ball(seq=2, innings=2, runs_off_bat=1),
    ]
    score = current_score(balls, match_cycle=1)
    assert score.innings == 2
    assert score.runs == 1


def test_score_after_ball_is_cumulative_to_that_ball() -> None:
    balls = [
        ball(seq=1, runs_off_bat=4),
        ball(seq=2, extras=1, is_legal=False),
        ball(seq=3, runs_off_bat=1),
    ]
    first = score_after_ball(balls, balls[0])
    second = score_after_ball(balls, balls[1])
    assert first.runs == 4
    assert first.overs == "0.1"
    assert second.runs == 5
    assert second.overs == "0.1"


def test_innings_complete_on_twenty_overs_or_ten_wickets() -> None:
    overs_done = score_balls([ball(seq=i) for i in range(1, 121)], cycle=1, innings=1)
    all_out = score_balls([ball(seq=i, wicket=True) for i in range(1, 11)], cycle=1, innings=1)
    assert innings_complete(overs_done)
    assert innings_complete(all_out)
