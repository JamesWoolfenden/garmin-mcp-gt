"""Fuelling profile settings, GET /fuelling and the Ask tool."""

import pytest
from fastapi.testclient import TestClient

import backend.main as m
import db

UID = "fuel-u1"
CLEAR = {
    "fuel_carbs_g_per_h": None,
    "fuel_fluid_ml_per_h": None,
    "fuel_sodium_mg_per_h": None,
    "ride_foods": None,
}


@pytest.fixture
def api():
    m.app.dependency_overrides[m.current_user] = lambda: UID
    db.upsert_profile(UID, CLEAR)
    yield TestClient(m.app, raise_server_exceptions=False)
    m.app.dependency_overrides.clear()


def _put(api, body):
    r = api.put("/profile", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def _fuel(api, query="duration_h=3.5&intensity=steady&temp_c=17"):
    return api.get(f"/fuelling?{query}")


def test_defaults(api):
    r = _fuel(api)
    assert r.status_code == 200, r.text
    assert r.json()["carbs"] == {"g_per_h": 75, "total_g": 262, "source": "estimate"}


def test_uses_profile(api):
    saved = _put(
        api,
        {
            "fuel_carbs_g_per_h": 80,
            "ride_foods": [{"name": " Fig roll ", "carbs_g": 15}],
        },
    )
    assert saved["fuel_carbs_g_per_h"] == 80
    assert saved["ride_foods"] == [{"name": "Fig roll", "carbs_g": 15}]
    out = _fuel(api).json()
    assert out["carbs"]["g_per_h"] == 80 and out["carbs"]["source"] == "yours"
    assert [c["name"] for c in out["carry"]] == ["Fig roll"]


def test_unrelated_save_keeps_them(api):
    _put(
        api,
        {"fuel_fluid_ml_per_h": 650, "ride_foods": [{"name": "Fig", "carbs_g": 15}]},
    )
    saved = _put(api, {"kcal_target": 2100})
    assert saved["fuel_fluid_ml_per_h"] == 650
    assert saved["ride_foods"] == [{"name": "Fig", "carbs_g": 15}]


def test_zero_and_empty_clear(api):
    _put(
        api,
        {"fuel_carbs_g_per_h": 80, "ride_foods": [{"name": "Fig", "carbs_g": 15}]},
    )
    saved = _put(api, {"fuel_carbs_g_per_h": 0, "ride_foods": []})
    assert saved["fuel_carbs_g_per_h"] is None and saved["ride_foods"] is None


@pytest.mark.parametrize(
    "body",
    [
        {"fuel_carbs_g_per_h": 151},
        {"fuel_fluid_ml_per_h": 2001},
        {"fuel_sodium_mg_per_h": -1},
        {"ride_foods": [{"name": "x", "carbs_g": 20}] * 11},
        {"ride_foods": [{"name": "   ", "carbs_g": 20}]},
        {"ride_foods": [{"name": "x" * 41, "carbs_g": 20}]},
        {"ride_foods": [{"name": "x", "carbs_g": 4}]},
    ],
)
def test_rejects_profile(api, body):
    assert api.put("/profile", json=body).status_code == 422


@pytest.mark.parametrize(
    "query",
    [
        "duration_h=0",
        "duration_h=25",
        "duration_h=nan",
        "",
        "duration_h=2&temp_c=60",
        "duration_h=2&temp_c=nan",
        "duration_h=2&intensity=flat",
    ],
)
def test_rejects_query(api, query):
    assert _fuel(api, query).status_code == 422


def test_no_garmin(api, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("GarminSession must not be used")

    monkeypatch.setattr(m, "GarminSession", boom)
    assert _fuel(api).status_code == 200
