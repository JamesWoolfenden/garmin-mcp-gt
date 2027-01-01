"""ride_fuelling: carbs, fluid, sodium and the food schedule for one ride."""

import pytest

from garmin_core import ride_fuelling


def test_under_an_hour_needs_no_carbs():
    r = ride_fuelling(0.9, "hard", 20, overrides={"carbs_g_per_h": 80})
    assert r["carbs"] == {"g_per_h": 0, "total_g": 0, "source": "estimate"}
    assert r["schedule"] == [] and r["carry"] == []


@pytest.mark.parametrize(
    "hours,intensity,rate",
    [
        (1, "easy", 30),
        (1, "steady", 45),
        (2.4, "hard", 60),
        (2.5, "easy", 60),
        (6, "steady", 75),
        (6, "hard", 90),
    ],
)
def test_carb_rates(hours, intensity, rate):
    assert ride_fuelling(hours, intensity)["carbs"]["g_per_h"] == rate


@pytest.mark.parametrize(
    "temp,fluid,sodium",
    [
        (15, [400, 600], [300, 600]),
        (25, [500, 750], [500, 800]),
        (25.1, [700, 1000], [700, 1000]),
        (None, [500, 750], [500, 800]),
    ],
)
def test_temperature_bands(temp, fluid, sodium):
    r = ride_fuelling(3, "steady", temp)
    assert r["fluid"]["ml_per_h"] == fluid
    assert r["sodium"]["mg_per_h"] == sodium
    assert r["fluid"]["total_ml"] == [fluid[0] * 3, fluid[1] * 3]
    assert any("temperature" in n.lower() for n in r["notes"]) is (temp is None)
    assert any("thirst" in n for n in r["notes"])


@pytest.mark.parametrize(
    "power,expected",
    [(129, "easy"), (130, "steady"), (160, "steady"), (161, "hard")],
)
def test_intensity_from_power(power, expected):
    assert ride_fuelling(2, avg_power=power, ftp=200)["intensity"] == expected


def test_no_intensity_or_power_says_steady():
    r = ride_fuelling(2, avg_power=150)  # no FTP
    assert r["intensity"] == "steady"
    assert any("steady" in n for n in r["notes"])


def test_overrides_replace_and_are_marked():
    r = ride_fuelling(
        3,
        "easy",
        30,
        overrides={
            "carbs_g_per_h": 80,
            "fluid_ml_per_h": 650,
            "sodium_mg_per_h": 900,
        },
    )
    assert r["carbs"] == {"g_per_h": 80, "total_g": 240, "source": "yours"}
    assert r["fluid"]["ml_per_h"] == [650, 650]
    assert r["fluid"]["source"] == "yours"
    assert r["sodium"]["total_mg"] == [2700, 2700]
    assert any("heat" in n for n in r["notes"])


@pytest.mark.parametrize(
    "hours,intensity", [(1, "easy"), (1.5, "steady"), (3.5, "steady"), (6, "hard")]
)
def test_food_carried_matches_total_and_schedule(hours, intensity):
    r = ride_fuelling(hours, intensity)
    assert abs(r["carbs_planned_g"] - r["carbs"]["total_g"]) <= 20
    assert sum(c["count"] for c in r["carry"]) == len(r["schedule"])
    assert sum(c["carbs_g"] for c in r["carry"]) == r["carbs_planned_g"]
    assert all(s["at_min"] <= hours * 60 - 15 for s in r["schedule"])


def test_custom_food_list():
    r = ride_fuelling(3, "easy", foods=[{"name": "Fig roll", "carbs_g": 15}])
    assert [c["name"] for c in r["carry"]] == ["Fig roll"]
    assert abs(r["carbs_planned_g"] - 180) <= 8


def test_above_60_notes_glucose_fructose():
    high = ride_fuelling(3, "easy", overrides={"carbs_g_per_h": 70})
    assert any("fructose" in n for n in high["notes"])
    assert not any("fructose" in n for n in ride_fuelling(2, "hard")["notes"])


@pytest.mark.parametrize("bad", [0, -1, 24.1, float("nan"), float("inf")])
def test_bad_duration(bad):
    with pytest.raises(ValueError):
        ride_fuelling(bad)


def test_unknown_intensity():
    with pytest.raises(ValueError):
        ride_fuelling(2, "flat")
