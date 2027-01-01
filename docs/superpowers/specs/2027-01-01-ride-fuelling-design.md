# Per-ride fuelling (issue #52)

## Intent

For a given ride, say how much carbohydrate, fluid and sodium to take per hour and
in total, and turn that into food to carry and when to eat it. It must be usable on
long rides well before the tour starts on 2 May 2027, so the targets can be tried
and tuned.

## Goals

- A deterministic calculation (no LLM) exposed as an endpoint and an Ask-tab tool.
- A Ride tab card that is already filled in for this week's long ride.
- Targets and food list that the rider can override.

## Non-goals

- Logging what was eaten on the bike, and shortfall on past rides (#55 and later).
- A tool in the local MCP server (`garmin_mcp.py`).
- Learning a sweat rate from data.

## Anti-goals

- Presenting fluid or sodium estimates as measured facts.
- A card the rider must fill in from scratch before it says anything.

## Approaches

1. **Pre-filled card (chosen).** Duration from the training plan, temperature from the
   forecast, both editable. Most wiring, least effort for the rider.
2. **On each forecast window.** Quick, but a window is how long the weather holds,
   not how long the ride is.
3. **Blank calculator.** Simplest to build, and likely to be skipped.

## Calculation

A pure function in `garmin_core.py`. Inputs: duration (hours), intensity, temperature
(optional), overrides (optional), food list.

### Intensity

`easy`, `steady` or `hard`. If the caller gives average power and FTP instead:
below 65% of FTP is easy, 65% to 80% steady, above 80% hard. With neither, use
`steady` and say so in `notes`. Heart rate is not used: it cannot be compared with
FTP, and the app has no dependable maximum or threshold heart rate.

### Carbohydrate (g per hour)

| Duration            | easy | steady | hard |
|---------------------|------|--------|------|
| under 1 h           | 0    | 0      | 0    |
| 1 h to under 2.5 h  | 30   | 45     | 60   |
| 2.5 h and over      | 60   | 75     | 90   |

Above 60 g/h, note that it needs a glucose and fructose mix and gut practice.

### Fluid and sodium (ranges, per hour, labelled as estimates)

| Temperature     | fluid ml | sodium mg |
|-----------------|----------|-----------|
| 15 C or below   | 400-600  | 300-600   |
| above 15 to 25  | 500-750  | 500-800   |
| above 25 C      | 700-1000 | 700-1000  |
| unknown         | 500-750  | 500-800   |

Unknown temperature adds a note. Fluid results carry a note to drink to thirst and
not force down more than that.

### Overrides

`carbs_g_per_h`, `fluid_ml_per_h`, `sodium_mg_per_h` from the profile each replace
the figure above with a single value, and the result marks it as the rider's own.
A carbohydrate override does not apply to rides under 1 h. A fluid or sodium
override is not adjusted for heat, and the result says so.

Totals are the hourly figure times duration (ranges stay ranges).

### Food and schedule

Each food is a name and grams of carbohydrate from the packet. Defaults: gel 25 g,
energy bar 40 g, banana 25 g.

Eating slots are every 20 minutes, starting at 0:20 and stopping at least 15 minutes
before the end. The whole ride's carbohydrate is spread evenly over those slots, so
the food carried matches the total. At each slot, while the shortfall is at least half
the next food in the list, eat it and move to the following food; a food too big for
the shortfall is skipped in favour of one that fits. A note says so when the food
comes to noticeably more or less than the target. The output is the
timed schedule plus the count of each item to carry. The count is taken from the
schedule, so the two always agree.

## Interface

- `GET /fuelling?duration_h=&intensity=&temp_c=`: duration above 0 and at most 24,
  temperature -30 to 50 and optional. Uses the profile's overrides and foods. Makes
  no Garmin or weather calls.
- Ask tool `get_ride_fuelling`: same inputs, plus optional average power and FTP so
  it can be used on a past ride.
- Profile: three nullable override columns (0 clears one) and `ride_foods`, a JSON
  list of at most 10 `{name, carbs_g}` with bounded lengths and values. An empty list
  restores the defaults. Editable in Settings.

## Ride tab card

```
Fuelling
Duration [3.5] h   Effort [steady v]   Temp [17] C
75 g carbs/h (263 g total)
Fluid 500-750 ml/h (estimate)   Sodium 500-800 mg/h (estimate)
Carry: 5 gels, 2 bars, 2 bananas
0:20 gel . 0:40 bar . 1:00 banana ...
Tour: 16 days, about N g carbs and N L fluid per day
```

- Duration starts at this week's `long_ride_hours` from the training plan. With no
  plan, or if Garmin is unavailable, it starts at 2 h and says why.
- Temperature starts at `avg_temp_c` of the best forecast window; blank if there is
  no forecast.
- Share the plan and forecast data the tab already loads; do not add a second
  Garmin request.
- Multi-day line: shown when the A event lasts more than one day, using the tour's
  daily hours the plan already computes, at easy effort and for a mild day (today's
  forecast says nothing about a tour months away). When this week has
  back-to-back days, show the same per-day line for those.

- During the tour itself the card starts at a tour day at easy effort and leaves the
  temperature blank, because the forecast is for home. Without a distance on the event
  it starts at 2 h and says to add one.

## Tests

Short (under 1 h), long, hot, unknown temperature, power-derived intensity, no power,
each override, custom food list, schedule and carry counts agreeing, endpoint
validation, profile bounds, and the card's pre-fill and fallback.

## Left to the builder

Response field names, card styling and the Settings layout.
