"""Post-ride fuelling check-in (#55)."""

import hashlib
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient

import backend.main as m
import db

NOW = datetime(2027, 3, 6, 15, 0, tzinfo=timezone.utc)
SECRET = {"X-Internal-Secret": "correct-secret"}


def _ride(aid, hours_ago, minutes, type_key="road_biking", **extra):
    start = NOW - timedelta(hours=hours_ago)
    stamp = start.strftime("%Y-%m-%d %H:%M:%S")
    return {
        "activityId": aid,
        "startTimeGMT": stamp,
        "startTimeLocal": stamp,
        "duration": minutes * 60,
        "activityType": {"typeKey": type_key},
        **extra,
    }


@pytest.fixture
def env(monkeypatch, request):
    uid = f"fc-{request.node.name}"[:60]
    rides: list = []
    garmin = MagicMock()
    garmin.get_activities.side_effect = lambda *a: list(rides)
    session = MagicMock()
    session.return_value.__enter__.return_value = garmin
    sent: list = []
    monkeypatch.setattr(m, "GarminSession", session)
    monkeypatch.setattr(m, "_utcnow", lambda: NOW)
    monkeypatch.setattr(m, "get_all_subscribed_users", lambda: [uid])
    monkeypatch.setattr(m, "get_profile", lambda u: {"nudge_times": ["13:00"]})
    monkeypatch.setattr(m, "_current_hour_label", lambda tz: "13:00")
    monkeypatch.setattr(m, "_is_weekly_digest_time", lambda *a: False)
    monkeypatch.setattr(
        m,
        "_compute_balance",
        AsyncMock(
            return_value={"kcal_in": 1, "kcal_burned": 2, "recommendation": "eat"}
        ),
    )
    monkeypatch.setattr(
        m, "get_push_subscriptions", lambda u: [{"endpoint": "e", "keys": {}}]
    )
    monkeypatch.setattr(
        m,
        "send_push",
        lambda sub, title, body, **kw: sent.append((title, body, kw)) or True,
    )
    m.app.dependency_overrides[m.current_user] = lambda: uid
    api = TestClient(m.app, raise_server_exceptions=False)
    # the feature has been on for a week
    db.get_or_start_checkin_since(uid, (NOW - timedelta(days=7)).isoformat())

    def nudge():
        sent.clear()
        assert api.post("/internal/nudge", headers=SECRET).status_code == 200
        return [s for s in sent if "token" in s[2]]

    yield MagicMock(
        uid=uid, rides=rides, nudge=nudge, api=api, sent=sent, session=session
    )
    m.app.dependency_overrides.clear()


def test_long_ride_is_asked_once_with_its_carb_target(env):
    env.rides.append(_ride(1, 5, 220))
    ((title, body, extra),) = env.nudge()
    # 3h40 steady: 75 g/h
    assert "3h 40 ride done. Target was about 275 g carbs." in body
    assert "All / About half / Barely" in body
    assert [a["action"] for a in extra["actions"]] == ["all", "half", "barely"]
    assert extra["url"] == "/?tab=ride&checkin=1" and extra["tag"] == "fuel-checkin-1"
    (row,) = db.list_fuel_checkins(env.uid)
    assert row["answer"] is None  # unanswered is unknown, not "barely"
    assert env.nudge() == []  # no follow-up


@pytest.mark.parametrize(
    "ride",
    [
        _ride(2, 5, 89),
        _ride(3, 5, 200, type_key="running"),
        _ride(4, 49, 200),  # too old to ask about
        _ride(5, 24 * 8, 200),  # before the feature was on
    ],
)
def test_rides_that_are_not_asked_about(env, ride):
    env.rides.append(ride)
    assert env.nudge() == []


def test_nothing_from_before_the_first_run(env, monkeypatch):
    uid = env.uid + "-new"
    monkeypatch.setattr(m, "get_all_subscribed_users", lambda: [uid])
    env.rides.append(_ride(6, 5, 200))
    assert env.nudge() == [] and db.list_fuel_checkins(uid) == []


def test_ride_after_the_last_nudge_is_asked_next_morning(env):
    env.rides.append(_ride(7, 18, 120))
    assert len(env.nudge()) == 1


def test_two_recordings_of_one_ride_give_one_question(env):
    env.rides.extend([_ride(8, 5, 200), _ride(9, 5, 205)])
    assert len(env.nudge()) == 1
    # a second device that syncs later must not ask again
    env.rides[:] = [_ride(10, 5, 210)]
    assert env.nudge() == []


def test_garmin_down_is_quiet_and_retried(env):
    env.rides.append(_ride(11, 5, 200))
    env.session.side_effect = RuntimeError("garmin down")
    assert env.nudge() == []
    assert env.sent  # the ordinary nudge still went
    env.session.side_effect = None
    assert len(env.nudge()) == 1


def test_main_message_failure_does_not_lose_the_question(env, monkeypatch):
    monkeypatch.setattr(m, "_compute_balance", AsyncMock(side_effect=RuntimeError()))
    env.rides.append(_ride(12, 5, 200))
    assert len(env.nudge()) == 1


def _asked(env, aid=13):
    env.rides.append(_ride(aid, 5, 200))
    return env.nudge()[0][2]["token"]


def _reply(env, token, answer="half"):
    m.app.dependency_overrides.clear()  # the service worker has no sign-in
    return env.api.post("/fuel-checkin/reply", json={"token": token, "answer": answer})


def test_token_records_the_answer_once(env):
    token = _asked(env)
    assert _reply(env, token).status_code == 200
    assert db.list_fuel_checkins(env.uid)[0]["answer"] == "half"
    assert _reply(env, token, "all").status_code == 404
    assert db.list_fuel_checkins(env.uid)[0]["answer"] == "half"


def test_token_expires_and_is_not_stored_in_the_clear(env, monkeypatch):
    token = _asked(env)
    (row,) = db.list_fuel_checkins(env.uid)
    assert row["token_hash"] == hashlib.sha256(token.encode()).hexdigest()
    monkeypatch.setattr(m, "_utcnow", lambda: NOW + timedelta(hours=49))
    assert _reply(env, token).status_code == 404


@pytest.mark.parametrize(
    "body,status",
    [
        ({"token": "nope", "answer": "all"}, 404),
        ({"token": "x" * 101, "answer": "all"}, 422),
        ({"token": "", "answer": "all"}, 422),
        ({"token": "t", "answer": "loads"}, 422),
    ],
)
def test_bad_replies(env, body, status):
    assert env.api.post("/fuel-checkin/reply", json=body).status_code == status


def test_app_lists_and_changes_answers(env):
    _asked(env, 14)
    (item,) = env.api.get("/fuel-checkins").json()["checkins"]
    assert item["activity_id"] == "14" and item["answer"] is None
    assert "token_hash" not in item and item["duration_min"] == 200
    assert (
        env.api.put("/fuel-checkins/14", json={"answer": "barely"}).status_code == 200
    )
    assert env.api.put("/fuel-checkins/14", json={"answer": "all"}).status_code == 200
    assert env.api.get("/fuel-checkins").json()["checkins"][0]["answer"] == "all"
    assert env.api.put("/fuel-checkins/999", json={"answer": "all"}).status_code == 404


def test_one_user_cannot_change_anothers_answer(env):
    _asked(env, 15)
    m.app.dependency_overrides[m.current_user] = lambda: "someone-else"
    assert env.api.put("/fuel-checkins/15", json={"answer": "all"}).status_code == 404
    assert env.api.get("/fuel-checkins").json()["checkins"] == []


def test_a_send_error_does_not_stop_the_loop(env, monkeypatch):
    monkeypatch.setattr(m, "send_push", MagicMock(side_effect=ConnectionError()))
    env.rides.append(_ride(16, 5, 200))
    assert env.nudge() == []  # asserts the endpoint still answers 200
