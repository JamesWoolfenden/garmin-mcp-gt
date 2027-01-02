"""UV on ride windows and the sun advice that goes with it."""

import json
from unittest.mock import MagicMock, patch

import pytest

import garmin_core as gc


def _hour(h, uv, rating="good", temp=12.0):
    return {
        "time": f"{h:02d}:00",
        "temp_c": temp,
        "wind_mph": 5.0,
        "precipitation_chance_pct": 0,
        "precipitation_mm": 0.0,
        "uv_index": uv,
        "ride_rating": rating,
    }


def _window(*uvs, **kw):
    (w,) = gc.ride_windows([_hour(9 + i, uv, **kw) for i, uv in enumerate(uvs)])
    return w


def test_max_uv_is_the_peak_of_the_hours_in_the_window():
    hours = [_hour(9, 2), _hour(10, 5), _hour(11, 9, rating="poor")]
    (w,) = gc.ride_windows(hours)
    assert w["max_uv"] == 5


def test_missing_uv_is_none_not_zero():
    w = _window(None, None)
    assert w["max_uv"] is None and w["sun_advice"] == []
    assert _window(None, 4)["max_uv"] == 4


def test_low_uv_gets_no_sun_advice():
    assert _window(1, 2.9, 2)["sun_advice"] == []


def test_cool_day_with_uv_5_still_gets_advice():
    (first, *rest) = _window(5, 5, temp=12.0)["sun_advice"]
    assert "SPF 50" in first and "arm covers" in first
    assert rest == []  # 2 h is not "over 2 h"


def test_long_window_says_to_reapply():
    advice = " ".join(_window(3, 3, 3)["sun_advice"])
    assert "Carry sunscreen" in advice and "every 2 hours" in advice


def test_very_high_uv_is_worded_more_strongly():
    advice = " ".join(_window(8, 8)["sun_advice"])
    assert "Very high UV" in advice
    assert "lower UV" not in advice  # no other window to point to


@pytest.mark.parametrize("early,late", [(4, 9), (9, 4)])
def test_very_high_uv_points_to_a_lower_window(early, late):
    hours = [_hour(7, early), _hour(8, early), _hour(9, 0, rating="poor")]
    hours += [_hour(12, late), _hour(13, late)]
    windows = gc.ride_windows(hours)
    (high,) = [w for w in windows if w["max_uv"] == 9]
    (low,) = [w for w in windows if w["max_uv"] == 4]
    assert f"{low['start']}-{low['end']}" in " ".join(high["sun_advice"])
    assert "lower UV" not in " ".join(low["sun_advice"])


def test_uv_does_not_change_the_rating():
    base = {"time": "12:00", "is_day": True, "feels_like_c": 14.0}
    assert gc._rate_hour({**base, "uv_index": 11}) == gc._rate_hour(base) == "good"


@pytest.mark.parametrize("with_uv", [True, False])
def test_get_weather_requests_uv_and_carries_it_to_the_window(with_uv):
    times = [f"2026-06-01T{h:02d}:00" for h in range(24)]
    hourly = {
        "time": times,
        "temperature_2m": [12.0] * 24,
        "apparent_temperature": [12.0] * 24,
        "precipitation_probability": [0] * 24,
        "precipitation": [0.0] * 24,
        "wind_speed_10m": [5.0] * 24,
        "wind_gusts_10m": [8.0] * 24,
        "weather_code": [0] * 24,
        "is_day": [1 if 6 <= h < 20 else 0 for h in range(24)],
    }
    if with_uv:
        hourly["uv_index"] = [5.0 if h == 12 else 1.0 for h in range(24)]
    daily = {
        k: [10]
        for k in (
            "temperature_2m_max",
            "temperature_2m_min",
            "apparent_temperature_max",
            "apparent_temperature_min",
            "precipitation_sum",
            "wind_speed_10m_max",
            "wind_direction_10m_dominant",
            "weather_code",
        )
    }
    daily["time"] = ["2026-06-01"]
    payload = {
        "current": {"time": "2026-06-01T05:00"},
        "daily": daily,
        "hourly": hourly,
    }
    resp = MagicMock()
    resp.__enter__.return_value.read.return_value = json.dumps(payload).encode()
    with patch("urllib.request.urlopen", return_value=resp) as urlopen:
        out = gc.get_weather(51.4, -0.9, days=1)
    assert "uv_index" in urlopen.call_args.args[0]
    (w,) = out["forecast"][0]["ride_windows"]
    assert w["max_uv"] == (5.0 if with_uv else None)
    assert bool(w["sun_advice"]) is with_uv
