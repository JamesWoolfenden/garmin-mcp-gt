"""The plan and load maths need a resting HR for HR-only rides. Today's reading is
often missing (a watch just put on) or unrepresentative, and a None silently scores
every HR-only ride zero, so the baseline is the smoothed 7-day average, walking back
a few days when today has nothing."""

from datetime import date, timedelta

import garmin_core as gc

TODAY = date(2026, 12, 14)


def _stats(days: dict):
    """A get_stats stand-in: iso date -> stats dict; missing dates raise."""
    calls: list[str] = []

    def get_stats(d: str):
        calls.append(d)
        if d not in days:
            raise RuntimeError("no stats")
        return days[d]

    get_stats.calls = calls
    return get_stats


def _iso(back: int) -> str:
    return (TODAY - timedelta(days=back)).isoformat()


def test_prefers_the_seven_day_average_over_a_single_day_reading():
    gs = _stats({_iso(0): {"restingHeartRate": 68, "lastSevenDaysAvgRestingHeartRate": 55}})
    assert gc.resting_hr_baseline(gs, TODAY) == 55
    assert gs.calls == [_iso(0)]  # one call when today has a value


def test_falls_back_to_the_days_own_reading_without_an_average():
    gs = _stats({_iso(0): {"restingHeartRate": 57, "lastSevenDaysAvgRestingHeartRate": None}})
    assert gc.resting_hr_baseline(gs, TODAY) == 57


def test_walks_back_when_today_has_nothing_yet():
    gs = _stats({
        _iso(0): {"restingHeartRate": None, "lastSevenDaysAvgRestingHeartRate": None},
        _iso(1): {"restingHeartRate": 54, "lastSevenDaysAvgRestingHeartRate": 55},
    })
    assert gc.resting_hr_baseline(gs, TODAY) == 55


def test_walk_back_skips_failed_days_and_gives_up_after_a_week():
    empty = {"restingHeartRate": None, "lastSevenDaysAvgRestingHeartRate": None}
    gs = _stats({_iso(i): empty for i in range(0, 12) if i != 2})  # day 2 raises
    assert gc.resting_hr_baseline(gs, TODAY) is None
    assert len(gs.calls) == 7  # today plus six days back, no more


def test_ignores_junk_values():
    junk = {
        "restingHeartRate": 0, "lastSevenDaysAvgRestingHeartRate": True,
    }
    gs = _stats({
        _iso(0): junk,
        _iso(1): {"restingHeartRate": "55", "lastSevenDaysAvgRestingHeartRate": 500},
        _iso(2): {"restingHeartRate": float("nan"), "lastSevenDaysAvgRestingHeartRate": 12},
        _iso(3): {"restingHeartRate": 56.4},
    })
    assert gc.resting_hr_baseline(gs, TODAY) == 56


def test_non_dict_stats_are_skipped():
    gs = _stats({_iso(0): None, _iso(1): "oops", _iso(2): {"restingHeartRate": 53}})
    assert gc.resting_hr_baseline(gs, TODAY) == 53


def test_missing_resting_hr_no_longer_zeroes_hr_only_load():
    """The regression: with resting_hr=None an HR-only ride scored 0 load."""
    ride = {
        "activityType": {"typeKey": "virtual_ride"},
        "startTimeLocal": f"{_iso(1)}T07:00:00", "duration": 3600,
        "avgPower": None, "averageHR": 120,
    }
    none = gc._training_load_series([ride], TODAY, 14, 250, None)
    some = gc._training_load_series([ride], TODAY, 14, 250, 55)
    assert all(d["load"] == 0 for d in none)
    assert any(d["load"] > 0 for d in some)
