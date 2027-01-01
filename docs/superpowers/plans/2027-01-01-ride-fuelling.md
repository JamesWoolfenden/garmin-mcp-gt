# Per-ride Fuelling Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Show carbs, fluid and sodium for a ride, with food to carry and when to eat it (issue #52).

**Architecture:** One pure function in `garmin_core.py`; a `GET /fuelling` endpoint and an Ask tool call it; a Ride tab card fills itself from the plan and forecast.

**Tech Stack:** Python 3.12, FastAPI, SQLite; React, Vitest.

**Spec:** `docs/superpowers/specs/2027-01-01-ride-fuelling-design.md`

## Global Constraints

- No LLM in the calculation; `/fuelling` makes no Garmin or weather calls.
- Fluid and sodium are always ranges labelled as estimates, unless the rider set the value.
- Default foods: gel 25 g, energy bar 40 g, banana 25 g.
- The carb, fluid, sodium and intensity tables are in the spec's "Calculation" section; copy them exactly.
- Commit straight to `main`, no attribution trailers. Do not push without asking: a push deploys.
- Before each commit of Python: `ruff check . && ruff format --check .`

## Review Focus

1. The model sends the Ask tool junk (`"3.5"`, missing, negative, NaN duration): an error result, not a crash (Task 3).
2. Saving some other profile field must not wipe foods or overrides (Task 2).
3. A forecast or plan arriving late must not overwrite what the rider typed (Task 4).
4. An empty duration box sends no request and shows a prompt (Task 4).
5. A slow earlier response must not replace a newer one (Task 4).

---

### Task 1: Calculation

**Files:** Modify `garmin_core.py` (new section before the training plan constants). Test `tests/test_fuelling.py`.

**Interfaces — Produces:**
```python
FUEL_DEFAULT_FOODS: list[dict]  # [{"name": "Gel", "carbs_g": 25}, {"name": "Energy bar", "carbs_g": 40}, {"name": "Banana", "carbs_g": 25}]
def ride_fuelling(duration_h: float, intensity: str | None = None, temp_c: float | None = None,
                  overrides: dict | None = None, foods: list[dict] | None = None,
                  avg_power: float | None = None, ftp: float | None = None) -> dict
```
`overrides` keys: `carbs_g_per_h`, `fluid_ml_per_h`, `sodium_mg_per_h`. Returns:
```
{duration_h, intensity, temp_c,
 carbs:  {g_per_h: int, total_g: int, source: "estimate"|"yours"},
 fluid:  {ml_per_h: [lo, hi], total_ml: [lo, hi], source},
 sodium: {mg_per_h: [lo, hi], total_mg: [lo, hi], source},
 schedule: [{at_min: int, item: str}], carry: [{name, count: int, carbs_g: int}],
 carbs_planned_g: int, notes: [str]}
```
An override gives `[v, v]`. Raises `ValueError` unless `0 < duration_h <= 24`. An unknown intensity string also raises it.

**Schedule (changes the spec; update its wording in this task):** slots are every 20 minutes from 20, up to `duration_min - 15`. The whole ride's carbs are spread over those slots, so that the food carried matches the total despite the last stretch having no slot:
```python
per_slot = total_g / len(slots)
for i, at in enumerate(slots):
    while per_slot * (i + 1) - eaten >= foods[nxt]["carbs_g"] / 2:
        eat foods[nxt] at `at`; nxt = (nxt + 1) % len(foods)
```
Foods with `carbs_g <= 0` are ignored; an empty list means the defaults.

- [ ] **Step 1: Write the failing tests**

```python
import pytest
from garmin_core import ride_fuelling

def test_under_an_hour_needs_no_carbs():
    r = ride_fuelling(0.9, "hard", 20, overrides={"carbs_g_per_h": 80})
    assert r["carbs"] == {"g_per_h": 0, "total_g": 0, "source": "estimate"}
    assert r["schedule"] == [] and r["carry"] == []

@pytest.mark.parametrize("hours,intensity,rate", [
    (1, "easy", 30), (1, "steady", 45), (2.4, "hard", 60),
    (2.5, "easy", 60), (6, "steady", 75), (6, "hard", 90)])
def test_carb_rates(hours, intensity, rate):
    assert ride_fuelling(hours, intensity)["carbs"]["g_per_h"] == rate

@pytest.mark.parametrize("temp,fluid,sodium", [
    (15, [400, 600], [300, 600]), (25, [500, 750], [500, 800]),
    (25.1, [700, 1000], [700, 1000]), (None, [500, 750], [500, 800])])
def test_temperature_bands(temp, fluid, sodium):
    r = ride_fuelling(3, "steady", temp)
    assert r["fluid"]["ml_per_h"] == fluid and r["sodium"]["mg_per_h"] == sodium
    assert r["fluid"]["total_ml"] == [fluid[0] * 3, fluid[1] * 3]
    assert any("temperature" in n.lower() for n in r["notes"]) is (temp is None)

@pytest.mark.parametrize("power,expected", [(129, "easy"), (130, "steady"), (160, "steady"), (161, "hard")])
def test_intensity_from_power(power, expected):
    assert ride_fuelling(2, avg_power=power, ftp=200)["intensity"] == expected

def test_no_intensity_or_power_says_steady():
    r = ride_fuelling(2, avg_power=150)  # no FTP
    assert r["intensity"] == "steady" and any("steady" in n for n in r["notes"])

def test_overrides_replace_and_are_marked():
    r = ride_fuelling(3, "easy", 30, overrides={"carbs_g_per_h": 80, "fluid_ml_per_h": 650, "sodium_mg_per_h": 900})
    assert r["carbs"] == {"g_per_h": 80, "total_g": 240, "source": "yours"}
    assert r["fluid"]["ml_per_h"] == [650, 650] and r["fluid"]["source"] == "yours"
    assert r["sodium"]["total_mg"] == [2700, 2700]
    assert any("heat" in n for n in r["notes"])

@pytest.mark.parametrize("hours,intensity", [(1, "easy"), (1.5, "steady"), (3.5, "steady"), (6, "hard")])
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
    assert any("fructose" in n for n in ride_fuelling(3, "easy", foods=None, overrides={"carbs_g_per_h": 70})["notes"])
    assert not any("fructose" in n for n in ride_fuelling(2, "hard")["notes"])

@pytest.mark.parametrize("bad", [0, -1, 24.1, float("nan"), float("inf")])
def test_bad_duration(bad):
    with pytest.raises(ValueError):
        ride_fuelling(bad)
```
Also assert every fluid result has a note containing "thirst".

- [ ] **Step 2:** `python -m pytest tests/test_fuelling.py` → fails on import.
- [ ] **Step 3:** Implement `ride_fuelling`; totals are rounded ints.
- [ ] **Step 4:** Same command → all pass.
- [ ] **Step 5:** Commit `fuelling: carbs, fluid, sodium and food schedule for a ride (#52)`.

---

### Task 2: Profile storage and endpoint

**Files:** Modify `backend/db.py` (migrations, `DEFAULT_PROFILE`, `get_profile`, `upsert_profile`), `backend/main.py` (`ProfileUpdate`, `update_profile`, new route). Test `tests/test_fuelling_api.py`.

**Interfaces — Consumes:** `ride_fuelling`. **Produces:**
- Columns and profile keys `fuel_carbs_g_per_h INTEGER`, `fuel_fluid_ml_per_h INTEGER`, `fuel_sodium_mg_per_h INTEGER`, `ride_foods TEXT` (JSON; `get_profile` returns a list or `None`).
- `ProfileUpdate`: overrides `ge=0`, max 150 / 2000 / 3000, `0` stored as `NULL`; `ride_foods: list[RideFood] | None` max 10, `RideFood(name: 1-40 chars stripped, carbs_g: int 5-150)`, `[]` stored as `NULL`.
- `_fuelling_for(uid, duration_h, intensity, temp_c, avg_power=None, ftp=None) -> dict` maps profile keys to `overrides` and `foods`.
- `GET /fuelling?duration_h=&intensity=&temp_c=`: `duration_h` `gt=0, le=24, allow_inf_nan=False`; `temp_c` optional `ge=-30, le=50, allow_inf_nan=False`; `intensity: Literal["easy","steady","hard"] | None`.

- [ ] **Step 1: Write the failing tests** (client fixture as in `tests/test_coach_notes.py`: override `m.current_user`, then clear the four fields)
  - `test_defaults`: `GET /fuelling?duration_h=3.5&intensity=steady&temp_c=17` → 200, `carbs == {"g_per_h": 75, "total_g": 262, "source": "estimate"}` (Python `round(262.5)` is 262).
  - `test_uses_profile`: PUT `{"fuel_carbs_g_per_h": 80, "ride_foods": [{"name": "Fig roll", "carbs_g": 15}]}` → response shows both; `/fuelling` gives 80, `"yours"`, carry only `Fig roll`.
  - `test_unrelated_save_keeps_them`: after the above, PUT `{"kcal_target": 2100}` → both unchanged.
  - `test_zero_and_empty_clear`: PUT `{"fuel_carbs_g_per_h": 0, "ride_foods": []}` → both `None`.
  - `test_rejects` parametrized → 422: override `151` and `-1`; 11 foods; food name `"   "`; `carbs_g` 4; queries `duration_h=0`, `=25`, `=nan`, missing; `temp_c=60`; `intensity=flat`.
  - `test_no_garmin`: monkeypatch `m.GarminSession` to raise; `/fuelling` still 200.
- [ ] **Step 2:** `python -m pytest tests/test_fuelling_api.py` → fails.
- [ ] **Step 3:** Implement. Add the four columns to the migration list and to both column lists in `upsert_profile`; `json.dumps` / `loads` `ride_foods` when not `None`.
- [ ] **Step 4:** `python -m pytest` → all pass.
- [ ] **Step 5:** Commit `fuelling: profile overrides, food list and GET /fuelling (#52)`.

---

### Task 3: Ask tool

**Files:** Modify `backend/main.py` (`TOOLS` list, `_execute_garmin_tool`, the `get_food_log` check near line 3460, system prompt). Test `tests/test_fuelling_api.py`.

**Interfaces — Consumes:** `_fuelling_for`. **Produces:** tool `get_ride_fuelling`, inputs `duration_h` (required), `intensity`, `temp_c`, `avg_power_w`, `ftp_w`.

- [ ] **Step 1: Write the failing tests**
  - `test_tool_runs_without_garmin`: `m._execute_garmin_tool("get_ride_fuelling", {"duration_h": 3}, UID, None)["carbs"]["g_per_h"] == 75`.
  - `test_tool_accepts_numeric_strings`: `{"duration_h": "3.5"}` works.
  - `test_tool_bad_input` parametrized (`{}`, `{"duration_h": -2}`, `{"duration_h": "nan"}`, `{"duration_h": "all day"}`, `{"duration_h": 3, "intensity": "flat"}`) → result has key `"error"`.
  - `test_chat_does_not_open_garmin`: drive `/chat` with a mocked `tool_use` block for `get_ride_fuelling` (pattern in `tests/test_chat_tool_error_and_reply.py`); `GarminSession` is never called.
- [ ] **Step 2:** Run → fails.
- [ ] **Step 3:** Implement. Put the dispatch beside `get_food_log` in the DB-only part and change the session check to a `("get_food_log", "get_ride_fuelling")` tuple. Non-finite `temp_c`, power or FTP are treated as absent. The tool description says when to use it (what to eat or drink on a ride; for a past ride, pass duration, temperature and power from `get_activity_detail`) and that fluid and sodium are estimates. Add one sentence to the system prompt saying to call it rather than guess.
- [ ] **Step 4:** `python -m pytest` → all pass.
- [ ] **Step 5:** Commit `ask: get_ride_fuelling tool (#52)`.

---

### Task 4: Ride tab card

**Files:** Create `ui/src/Fuelling.jsx`, `ui/src/__tests__/Fuelling.test.jsx`, `ui/src/__tests__/api.test.js`. Modify `ui/src/lib/api.js`, `ui/src/App.jsx` (a `CollapsibleSection id="fuel" title="Fuelling"` directly after "Best times to ride").

**Interfaces — Consumes:** `GET /fuelling`, `GET /training-plan` (`status`, `weeks[i].long_ride_hours`, `weeks[i].back_to_back.{days,hours_per_day}`, `tour.{days,daily_hours}`), forecast `best_windows[0].avg_temp_c`, `currentWeekIndex` from `lib/plan` (use 0 when it returns -1). **Produces:**
- `getFuelling(durationH: number, intensity: string, tempC: number | null)`; omits `temp_c` when null.
- `getTrainingPlan()` shares one in-flight request, so the card and `TrainingPlan` make one call. `createEvent` and `deleteEvent` drop the shared request.
- `export function Fuelling({ forecastTemp })`, rendered as `<Fuelling forecastTemp={forecast?.best_windows?.[0]?.avg_temp_c ?? null} />`.

Behaviour: fields "Duration (hours)" (step 0.1), "Effort" (default steady), "Temperature °C". Duration and temperature follow the plan and forecast until the rider edits that field. No plan, a non-`ok` status or a failed request → 2 h and a line saying why. Per-day lines come from a second `getFuelling(hours, "easy", temp)`: "Tour: N days, about X g carbs and A-B L fluid per day" when `tour.days > 1`, and "This week's back-to-back: ..." when the current week has one. Show `notes`, and label fluid and sodium "(estimate)" when `source` is `estimate`. "Carry: 5 × Gel, ... (N g)" uses `carbs_planned_g`; schedule times read `h:mm`.

- [ ] **Step 1: Write the failing tests** (mocks as in `TrainingPlan.test.jsx`)
  - `prefills from plan and forecast`: `getFuelling` last called with `(3.5, "steady", 17)`.
  - `falls back to 2 h and says why` when `getTrainingPlan` rejects: called with `(2, "steady", null)`, text `/training plan.*2 h/i`.
  - `keeps what the rider typed`: type `5` before the plan resolves, then rerender with a new `forecastTemp` → duration stays `5`, temperature updates.
  - `empty duration sends nothing`: clear the box → no further call, text `/enter a duration/i`.
  - `stale response is ignored`: resolve the second call before the first → shows the second.
  - `shows totals, estimate labels, carry and schedule`, including `0:20`.
  - `shows the tour per-day line` with `tour: {days: 16, daily_hours: 6}` → a call `(6, "easy", 17)` and `/Tour: 16 days/`; absent when `days` is 1.
  - `api.test.js`: two immediate `getTrainingPlan()` calls → one `fetch`; a third after they settle → a second; `getFuelling(2, "easy", null)` URL has no `temp_c`.
- [ ] **Step 2:** `cd ui && npx vitest run Fuelling api` → fails.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** `npm test && npm run build` → all pass (add `getFuelling` to other tests' api mocks if they render `CyclingProgress`).
- [ ] **Step 5:** Commit `ui: Fuelling card on the Ride tab (#52)`.

---

### Task 5: Settings and README

**Files:** Modify `ui/src/App.jsx` (`Settings`), `README.md`. Test `ui/src/__tests__/FuelSettings.test.jsx`.

**Interfaces — Consumes:** the Task 2 profile keys.

Behaviour: three number inputs ("Carbs g per hour", "Fluid ml per hour", "Sodium mg per hour"), blank meaning use the estimate, and a "Ride food" list of name and carbs rows with add and remove (at most 10; placeholder says the defaults apply when empty).

- [ ] **Step 1: Write the failing tests** (pattern in `CoachNotes.test.jsx`)
  - saved values and foods are shown;
  - saving with a blank override sends `0` for it;
  - adding a row sends `ride_foods: [{name: "Fig roll", carbs_g: 15}]`; removing all sends `[]`;
  - a row with a blank name or carbs is not sent.
- [ ] **Step 2:** `npx vitest run FuelSettings` → fails.
- [ ] **Step 3:** Implement; give the inputs the Task 2 min and max. Add `/fuelling` and the Ask tool to `README.md`, with the carb table and that fluid and sodium are estimates.
- [ ] **Step 4:** `cd ui && npm test && npm run build`, then `python -m pytest` → all pass.
- [ ] **Step 5:** Commit `ui: fuelling overrides and food list in Settings; README (#52)`.
