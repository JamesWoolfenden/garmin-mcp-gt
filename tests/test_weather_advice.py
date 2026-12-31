"""Tests for garmin_mcp._clothing_advice, _sun_advice and get_weather's advice fields."""

import json
from unittest.mock import MagicMock, patch

import garmin_mcp as gm


# ── _clothing_advice ────────────────────────────────────────────────────────


def test_freezing_gets_winter_kit_advice():
    advice = gm._clothing_advice(feels_like_c=-2, wind_mph=5, precipitation_mm=0)
    assert any("winter kit" in a.lower() for a in advice)


def test_cold_gets_thermal_advice():
    advice = gm._clothing_advice(feels_like_c=3, wind_mph=5, precipitation_mm=0)
    assert any("thermal" in a.lower() for a in advice)


def test_warm_gets_shorts_advice():
    advice = gm._clothing_advice(feels_like_c=22, wind_mph=5, precipitation_mm=0)
    assert any("shorts" in a.lower() for a in advice)


def test_very_windy_suggests_indoor():
    advice = gm._clothing_advice(feels_like_c=15, wind_mph=30, precipitation_mm=0)
    assert any("indoor" in a.lower() for a in advice)


def test_moderately_windy_suggests_gilet():
    advice = gm._clothing_advice(feels_like_c=15, wind_mph=18, precipitation_mm=0)
    assert any("windproof" in a.lower() for a in advice)


def test_calm_wind_gives_no_wind_advice():
    advice = gm._clothing_advice(feels_like_c=15, wind_mph=5, precipitation_mm=0)
    assert not any("windproof" in a.lower() or "indoor" in a.lower() for a in advice)


def test_wet_suggests_mudguards():
    advice = gm._clothing_advice(feels_like_c=15, wind_mph=5, precipitation_mm=3)
    assert any("mudguards" in a.lower() for a in advice)


def test_dry_gives_no_wet_advice():
    advice = gm._clothing_advice(feels_like_c=15, wind_mph=5, precipitation_mm=0)
    assert not any("mudguards" in a.lower() for a in advice)


def test_none_values_do_not_crash():
    advice = gm._clothing_advice(
        feels_like_c=None, wind_mph=None, precipitation_mm=None
    )
    assert advice == []


# ── _sun_advice ──────────────────────────────────────────────────────────────


def test_missing_uv_data_gives_no_sun_advice():
    assert gm._sun_advice(None) == []


def test_low_uv_gives_no_sun_advice():
    assert gm._sun_advice(2.4) == []


def test_uv_of_3_warns_about_spf_and_arm_covers():
    advice = gm._sun_advice(3.0)
    assert advice == ["UV is 3 or higher — use SPF 50 and arm covers."]


def test_window_over_two_hours_adds_reapplication_advice():
    advice = gm._sun_advice(5.0, hours=3)
    assert "UV is 3 or higher — use SPF 50 and arm covers." in advice
    assert "Carry sunscreen and reapply about every 2 h." in advice


def test_window_of_two_hours_skips_reapplication_advice():
    advice = gm._sun_advice(5.0, hours=2)
    assert not any("reapply" in a for a in advice)


def test_very_high_uv_names_a_lower_uv_window():
    advice = gm._sun_advice(8.5, hours=3, alternative="15:00–17:00")
    assert (
        "Very high UV — use SPF 50 and arm covers, and keep exposed skin out "
        "of direct sun." in advice
    )
    assert "Carry sunscreen and reapply about every 2 h." in advice
    assert "Consider an earlier or later window with lower UV: 15:00–17:00." in advice


def test_very_high_uv_without_alternative_has_no_shift_suggestion():
    advice = gm._sun_advice(9.0, hours=1, alternative=None)
    assert any(a.startswith("Very high UV") for a in advice)
    assert not any("Consider" in a for a in advice)


# ── get_weather wiring ──────────────────────────────────────────────────────


def _fake_openmeteo_response():
    payload = {
        "current": {
            "temperature_2m": 12.0,
            "apparent_temperature": 2.0,  # cold feels-like despite mild raw temp
            "precipitation": 0.0,
            "wind_speed_10m": 10.0,
            "wind_direction_10m": 180,
            "weather_code": 1,
            "relative_humidity_2m": 70,
        },
        "daily": {
            "time": ["2026-01-01", "2026-01-02"],
            "temperature_2m_max": [10.0, 18.0],
            "temperature_2m_min": [4.0, 10.0],
            "apparent_temperature_max": [8.0, 16.0],
            "apparent_temperature_min": [0.0, 8.0],
            "precipitation_sum": [5.0, 0.0],
            "wind_speed_10m_max": [30.0, 8.0],
            "wind_direction_10m_dominant": [270, 90],
            "weather_code": [61, 1],
        },
        "hourly": {
            "time": ["2026-01-01T00:00", "2026-01-01T12:00", "2026-01-02T00:00"],
            "temperature_2m": [3.0, 9.0, 11.0],
            "apparent_temperature": [1.0, 7.0, 9.0],
            "precipitation_probability": [80, 60, 5],
            "wind_speed_10m": [28.0, 22.0, 6.0],
            "weather_code": [61, 61, 1],
        },
    }
    resp = MagicMock()
    resp.read.return_value = json.dumps(payload).encode()
    resp.__enter__.return_value = resp
    resp.__exit__.return_value = False
    return resp


def test_get_weather_includes_current_clothing_advice():
    with patch("urllib.request.urlopen", return_value=_fake_openmeteo_response()):
        result = gm.get_weather(51.45, -0.97, days=2)

    current_advice = result["current"]["clothing_advice"]
    assert result["current"]["feels_like_c"] == 2.0
    assert any("thermal" in a.lower() for a in current_advice)


def test_get_weather_forecast_uses_average_feels_like():
    with patch("urllib.request.urlopen", return_value=_fake_openmeteo_response()):
        result = gm.get_weather(51.45, -0.97, days=2)

    day0 = result["forecast"][0]
    # feels_like_max=8.0, feels_like_min=0.0 -> average 4.0 ("cold" tier)
    assert day0["feels_like_max_c"] == 8.0
    assert day0["feels_like_min_c"] == 0.0
    assert any("thermal" in a.lower() for a in day0["clothing_advice"])
    # wet (precipitation_sum=5.0) and windy (30 mph) on day 0
    assert any("mudguards" in a.lower() for a in day0["clothing_advice"])
    assert any("indoor" in a.lower() for a in day0["clothing_advice"])
    assert day0["rideable"] is False

    day1 = result["forecast"][1]
    # feels_like_max=16.0, feels_like_min=8.0 -> average 12.0 ("cool" tier)
    assert any("cool" in a.lower() for a in day1["clothing_advice"])
    assert day1["rideable"] is True


def test_get_weather_buckets_hourly_data_by_day():
    with patch("urllib.request.urlopen", return_value=_fake_openmeteo_response()):
        result = gm.get_weather(51.45, -0.97, days=2)

    day0_hourly = result["forecast"][0]["hourly"]
    assert [h["time"] for h in day0_hourly] == ["00:00", "12:00"]
    assert day0_hourly[1]["temp_c"] == 9.0
    assert day0_hourly[1]["precipitation_chance_pct"] == 60

    day1_hourly = result["forecast"][1]["hourly"]
    assert len(day1_hourly) == 1
    assert day1_hourly[0]["wind_mph"] == 6.0


def _full_day_openmeteo_response(
    uv=None, temp_c=12.0, rain_all_day=False, rain_hours=()
):
    """One full 24-hour day, now = 06:00 local, dry calm daylight 07:00-18:59
    unless rain_hours says otherwise. UV peaks where the uv list says so."""
    rain = [1.5] * 24
    chance = [90] * 24
    for h in range(24):
        if h not in rain_hours and not rain_all_day:
            rain[h] = 0.0
            chance[h] = 5
    if uv is None:
        uv = [0.0] * 24
    payload = {
        "current": {
            "time": "2026-01-01T06:00",
            "temperature_2m": temp_c,
            "apparent_temperature": temp_c,
            "precipitation": 0.0,
            "wind_speed_10m": 8.0,
            "wind_direction_10m": 180,
            "weather_code": 3,
            "relative_humidity_2m": 70,
        },
        "daily": {
            "time": ["2026-01-01"],
            "temperature_2m_max": [temp_c],
            "temperature_2m_min": [temp_c - 4.0],
            "apparent_temperature_max": [temp_c + 1.0],
            "apparent_temperature_min": [temp_c - 1.0],
            "precipitation_sum": [sum(rain)],
            "wind_speed_10m_max": [12.0],
            "wind_direction_10m_dominant": [180],
            "weather_code": [3],
        },
        "hourly": {
            "time": [f"2026-01-01T{h:02d}:00" for h in range(24)],
            "temperature_2m": [temp_c] * 24,
            "apparent_temperature": [temp_c] * 24,
            "precipitation_probability": chance,
            "wind_speed_10m": [8.0] * 24,
            "weather_code": [3] * 24,
            "precipitation": rain,
            "wind_gusts_10m": [12.0] * 24,
            "is_day": [1 if 7 <= h < 19 else 0 for h in range(24)],
            "uv_index": uv,
        },
    }
    resp = MagicMock()
    resp.read.return_value = json.dumps(payload).encode()
    resp.__enter__.return_value = resp
    resp.__exit__.return_value = False
    return resp


def test_sun_advice_follows_uv_not_temperature():
    # A cool 12 C day still gets SPF advice: sun advice keys off UV only.
    uv = [0.0] * 24
    for h in range(7, 19):
        uv[h] = 5.0
    with patch(
        "urllib.request.urlopen",
        return_value=_full_day_openmeteo_response(uv=uv, temp_c=12.0),
    ):
        result = gm.get_weather(51.45, -0.97, days=1)

    day = result["forecast"][0]
    assert day["temp_max_c"] == 12.0
    assert any("cool" in a.lower() for a in day["clothing_advice"])
    (window,) = day["ride_windows"]
    assert window["max_uv"] == 5.0
    assert day["sun_advice"] == [
        "UV is 3 or higher — use SPF 50 and arm covers.",
        "Carry sunscreen and reapply about every 2 h.",
    ]


def test_day_with_no_ride_window_gets_no_sun_advice():
    # All-day rain: no window exists, so even a high UV index advises nothing.
    uv = [9.0] * 24
    with patch(
        "urllib.request.urlopen",
        return_value=_full_day_openmeteo_response(
            uv=uv, rain_all_day=True
        ),
    ):
        result = gm.get_weather(51.45, -0.97, days=1)

    day = result["forecast"][0]
    assert day["rideable"] is False
    assert day["ride_windows"] == []
    assert day["sun_advice"] == []


def test_very_high_uv_day_suggests_a_lower_uv_window():
    # Morning window peaks at UV 9; a split afternoon window peaks at UV 4.
    uv = [0.0] * 24
    for h in range(7, 12):
        uv[h] = 9.0
    for h in range(13, 19):
        uv[h] = 4.0
    with patch(
        "urllib.request.urlopen",
        return_value=_full_day_openmeteo_response(uv=uv, rain_hours=(12,)),
    ):
        result = gm.get_weather(51.45, -0.97, days=1)

    day = result["forecast"][0]
    windows = day["ride_windows"]
    assert [(w["start"], w["end"]) for w in windows] == [
        ("07:00", "12:00"),
        ("13:00", "19:00"),
    ]
    assert windows[0]["max_uv"] == 9.0
    assert windows[1]["max_uv"] == 4.0
    assert day["sun_advice"] == [
        "Very high UV — use SPF 50 and arm covers, and keep exposed skin out "
        "of direct sun.",
        "Carry sunscreen and reapply about every 2 h.",
        "Consider an earlier or later window with lower UV: 13:00–19:00.",
    ]
