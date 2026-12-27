from types import SimpleNamespace

from app.crease import crease_state, current_crease


def ball(**kwargs):
    defaults = {
        "seq": 1,
        "cycle": 1,
        "innings": 1,
        "runs_off_bat": 0,
        "is_legal": True,
        "wicket": False,
    }
    defaults.update(kwargs)
    return SimpleNamespace(**defaults)


def test_openers_start_at_the_crease() -> None:
    striker, non_striker = crease_state([], 1, 1, "Mumbai Indians")
    assert striker == "Rohit Sharma"
    assert non_striker == "Ishan Kishan"


def test_odd_runs_swap_the_strike() -> None:
    balls = [ball(seq=1, runs_off_bat=1)]
    striker, non_striker = crease_state(balls, 1, 1, "Mumbai Indians")
    assert striker == "Ishan Kishan"
    assert non_striker == "Rohit Sharma"


def test_even_runs_keep_the_strike() -> None:
    balls = [ball(seq=1, runs_off_bat=4)]
    striker, non_striker = crease_state(balls, 1, 1, "Mumbai Indians")
    assert striker == "Rohit Sharma"
    assert non_striker == "Ishan Kishan"


def test_over_end_swaps_the_batters() -> None:
    balls = [ball(seq=index) for index in range(1, 7)]
    striker, non_striker = crease_state(balls, 1, 1, "Mumbai Indians")
    assert striker == "Ishan Kishan"
    assert non_striker == "Rohit Sharma"


def test_single_on_the_last_ball_keeps_the_same_striker() -> None:
    balls = [ball(seq=index) for index in range(1, 6)]
    balls.append(ball(seq=6, runs_off_bat=1))
    striker, non_striker = crease_state(balls, 1, 1, "Mumbai Indians")
    assert striker == "Rohit Sharma"
    assert non_striker == "Ishan Kishan"


def test_wicket_brings_in_the_next_batter() -> None:
    balls = [ball(seq=1, wicket=True)]
    striker, non_striker = crease_state(balls, 1, 1, "Mumbai Indians")
    assert striker == "Suryakumar Yadav"
    assert non_striker == "Ishan Kishan"


def test_wide_does_not_change_strike_or_complete_the_over() -> None:
    balls = [ball(seq=index) for index in range(1, 6)]
    balls.append(ball(seq=6, is_legal=False, runs_off_bat=0))
    striker, non_striker, bowler = current_crease(balls, 1, 1, "Mumbai Indians", "Chennai Super Kings")
    assert striker == "Rohit Sharma"
    assert non_striker == "Ishan Kishan"
    assert bowler == "Deepak Chahar"


def test_next_over_uses_the_next_bowler() -> None:
    balls = [ball(seq=index) for index in range(1, 7)]
    _striker, _non_striker, bowler = current_crease(balls, 1, 1, "Mumbai Indians", "Chennai Super Kings")
    assert bowler == "Matheesha Pathirana"
