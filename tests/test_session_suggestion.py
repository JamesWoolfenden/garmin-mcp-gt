"""suggest_session and the 08:00 nudge that sends it (#53)."""

from datetime import date
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

import backend.main as m
import db
import garmin_core as gc

WINDOW = {"start": "11:00", "end": "15:00", "hours": 4}


def _suggest(**kw):
    args = {
        "target_hours": 8.0,
        "target_load": 320.0,  # 40 load an hour
        "load_remaining": 180.0,
        "days_left": 3,  # after today: a Thursday
        "weekday": 3,
        "long_ride_hours": 3.5,
        "longest_ride_h": 1.0,
        "readiness": 70,
        "tsb": 0.0,
        "adjust": False,
        "window": WINDOW,
    }
    return gc.suggest_session(**{**args, **kw})


def test_ordinary_day_is_a_short_ride_in_the_window():
    s = _suggest()
    assert (s["action"], s["kind"], s["indoor"]) == ("ride", "easy", False)
    assert s["minutes"] == 60 and (s["start"], s["end"]) == ("11:00", "15:00")
    assert s["long_ride_pending"] is True and s["load_left"] == 180


def test_indoor_without_a_window_or_with_one_too_short():
    assert _suggest(window=None)["indoor"] is True
    short = {"start": "11:00", "end": "12:00", "hours": 1}
    assert _suggest(weekday=5, days_left=1, window=short)["indoor"] is True


@pytest.mark.parametrize("weekday,days_left", [(5, 1), (6, 0)])
def test_long_ride_at_the_weekend(weekday, days_left):
    s = _suggest(weekday=weekday, days_left=days_left)
    assert s["kind"] == "long" and s["minutes"] == 210


def test_long_ride_already_done():
    s = _suggest(weekday=5, days_left=1, longest_ride_h=3.0)  # 3.0 >= 80% of 3.5
    assert s["kind"] != "long" and s["long_ride_pending"] is False


@pytest.mark.parametrize("kw", [{"readiness": 50}, {"adjust": True}, {"tsb": -30.0}])
def test_tired_or_adjusting_shortens_and_drops_the_long_ride(kw):
    s = _suggest(weekday=5, days_left=1, **kw)
    assert s["kind"] == "easy" and s["minutes"] < 60


def test_fatigued_means_rest():
    assert _suggest(readiness=30)["action"] == "rest"


def test_week_already_done_means_rest():
    assert _suggest(load_remaining=0)["action"] == "rest"


def test_never_crams_the_whole_week_into_the_last_day():
    s = _suggest(load_remaining=320.0, days_left=0, weekday=6, longest_ride_h=4.0)
    assert s["minutes"] <= 120


def test_fresh_rider_gets_a_steady_session_and_no_readiness_is_fine():
    assert _suggest(readiness=85)["kind"] == "steady"
    assert _suggest(readiness=None)["kind"] == "easy"


def test_deterministic():
    assert _suggest() == _suggest()


def test_message():
    title, body = gc.session_message(_suggest())
    assert title == "Fuel · today"
    assert body == (
        "Today: 60 min easy, outdoors 11:00-15:00. "
        "180 load left this week, long ride still to do."
    )
    assert gc.session_message(_suggest(readiness=30))[1].startswith("Today: rest")


# -- the nudge ----------------------------------------------------------------

SECRET = {"X-Internal-Secret": "correct-secret"}


@pytest.fixture
def nudge(monkeypatch):
    sent = []
    monkeypatch.setattr(m, "get_all_subscribed_users", lambda: ["u-53a", "u-53b"])
    monkeypatch.setattr(
        m, "get_profile", lambda uid: {"nudge_times": ["08:00", "13:00"]}
    )
    monkeypatch.setattr(m, "_current_hour_label", lambda tz: "08:00")
    monkeypatch.setattr(m, "_is_weekly_digest_time", lambda *a: False)
    monkeypatch.setattr(
        m,
        "_compute_balance",
        AsyncMock(
            return_value={"kcal_in": 1, "kcal_burned": 2, "recommendation": "eat"}
        ),
    )
    monkeypatch.setattr(
        m, "get_push_subscriptions", lambda uid: [{"endpoint": uid, "keys": {}}]
    )
    monkeypatch.setattr(
        m,
        "send_push",
        lambda sub, title, body, **kw: (
            sent.append((sub["endpoint"], title, body, kw)) or True
        ),
    )
    api = TestClient(m.app, raise_server_exceptions=False)

    def run():
        assert api.post("/internal/nudge", headers=SECRET).status_code == 200
        return sent

    return run


def test_morning_nudge_sends_the_session_and_links_to_the_ride_tab(nudge, monkeypatch):
    monkeypatch.setattr(m, "_todays_session", AsyncMock(return_value=_suggest()))
    first = nudge()[0]
    assert first[1] == "Fuel · today" and first[3]["url"] == "/?tab=ride"


def test_one_users_failure_falls_back_and_does_not_stop_the_loop(nudge, monkeypatch):
    async def session(uid, profile):
        if uid == "u-53a":
            raise RuntimeError("garmin down")
        return None

    monkeypatch.setattr(m, "_todays_session", session)
    sent = nudge()
    assert [s[0] for s in sent] == ["u-53a", "u-53b"]
    assert all("burned" in s[1] for s in sent)


def test_later_nudges_are_unchanged(nudge, monkeypatch):
    monkeypatch.setattr(m, "_current_hour_label", lambda tz: "13:00")
    session = AsyncMock()
    monkeypatch.setattr(m, "_todays_session", session)
    assert "burned" in nudge()[0][1]
    session.assert_not_called()


def test_session_needs_an_event_and_a_location(monkeypatch):
    import asyncio

    monkeypatch.setattr(m, "user_today", lambda uid: date(2027, 1, 2))
    monkeypatch.setattr(m, "_effective_events", lambda uid: [])
    assert asyncio.run(m._todays_session("u", {"latitude": 1, "longitude": 1})) is None
    assert asyncio.run(m._todays_session("u", {})) is None


def test_what_was_suggested_is_recorded():
    db.save_session_suggestion("u-53", "2027-01-02", {"action": "rest"})
    db.save_session_suggestion("u-53", "2027-01-02", {"action": "ride"})
    assert db.get_session_suggestion("u-53", "2027-01-02") == {"action": "ride"}
