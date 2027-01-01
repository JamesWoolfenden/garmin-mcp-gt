"""Fuelling profile settings, GET /fuelling and the Ask tool."""

from unittest.mock import MagicMock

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
    assert r.json()["carbs"] == {"g_per_h": 75, "total_g": 263, "source": "estimate"}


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


# -- Ask tool -----------------------------------------------------------------


def _tool(tool_input, client=None):
    return m._execute_garmin_tool("get_ride_fuelling", tool_input, UID, client)


def test_tool_runs_without_garmin(api):
    assert _tool({"duration_h": 3})["carbs"]["g_per_h"] == 75


def test_tool_accepts_numeric_strings(api):
    out = _tool({"duration_h": "3.5", "avg_power_w": "170", "ftp_w": 200})
    assert out["duration_h"] == 3.5 and out["intensity"] == "hard"


def test_tool_ignores_non_finite_extras(api):
    out = _tool({"duration_h": 3, "temp_c": "nan", "avg_power_w": "inf", "ftp_w": 200})
    assert out["temp_c"] is None and out["intensity"] == "steady"


@pytest.mark.parametrize(
    "tool_input",
    [
        {},
        {"duration_h": -2},
        {"duration_h": "nan"},
        {"duration_h": "all day"},
        {"duration_h": None},
        {"duration_h": 3, "intensity": "flat"},
        {"duration_h": 3, "intensity": ["easy"]},
    ],
)
def test_tool_bad_input(api, tool_input):
    error = _tool(tool_input)["error"]
    assert "duration_h" in error or "intensity" in error


def test_chat_does_not_open_garmin(api, monkeypatch):
    def block(**kw):
        b = MagicMock()
        for k, v in kw.items():
            setattr(b, k, v)
        return b

    def boom(*a, **k):
        raise AssertionError("GarminSession must not be used")

    use = block(
        type="tool_use", name="get_ride_fuelling", id="t1", input={"duration_h": 3}
    )
    text = MagicMock(spec=["text", "type"])
    text.text, text.type = "eat", "text"
    client = MagicMock()
    client.messages.create.side_effect = [
        block(stop_reason="tool_use", content=[use]),
        block(stop_reason="end_turn", content=[text]),
    ]
    monkeypatch.setattr(m, "ANTHROPIC_CLIENT", client)
    monkeypatch.setattr(m, "GarminSession", boom)
    monkeypatch.setattr(m, "save_chat_message", lambda *a, **k: None)
    monkeypatch.setattr(m, "latest_model", lambda family: "model-x")
    assert api.post("/chat", json={"message": "what do I eat"}).json() == {
        "response": "eat"
    }
    sent = client.messages.create.call_args_list[1].kwargs["messages"]
    assert '"g_per_h": 75' in sent[-1]["content"][0]["content"]
    assert "get_ride_fuelling" in [
        t["name"] for t in client.messages.create.call_args_list[0].kwargs["tools"]
    ]


def test_tool_rejects_fahrenheit_temperature(api):
    assert "temp_c" in _tool({"duration_h": 3, "temp_c": 77})["error"]


def test_tool_description_points_at_tools_that_have_the_data():
    (tool,) = [t for t in m._GARMIN_TOOLS if t["name"] == "get_ride_fuelling"]
    for name in ("get_recent_activities", "get_activity_weather"):
        assert name in tool["description"]
