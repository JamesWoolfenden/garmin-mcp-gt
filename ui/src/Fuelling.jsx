import React, { useState, useEffect } from "react";
import { getFuelling, latestTrainingPlan, onTrainingPlan } from "./lib/api";
import { currentWeekIndex } from "./lib/plan";

const DEFAULT_HOURS = 2;
const muted = { fontSize: "12px", color: "var(--muted)" };
const line = { fontSize: "13px", marginBottom: "4px" };
const field = { fontSize: "13px", padding: "6px 8px", borderRadius: "var(--radius)", border: "1px solid var(--border)", background: "transparent", color: "var(--text)" };
const labelStyle = { ...muted, display: "flex", flexDirection: "column", gap: "2px" };

const clock = (min) => `${Math.floor(min / 60)}:${String(min % 60).padStart(2, "0")}`;
const span = ([lo, hi]) => (lo === hi ? `${lo}` : `${lo}-${hi}`);
const litres = (ml) => span(ml.map((v) => Math.round(v / 100) / 10));
const origin = (part) => (part.source === "estimate" ? " (estimate)" : " (yours)");
const yours = (part) => (part.source === "yours" ? " (yours)" : "");

// "0:20 3 × Sweet": small items come several at a time.
function grouped(schedule) {
  const out = [];
  for (const s of schedule) {
    const last = out.find((o) => o.at_min === s.at_min && o.item === s.item);
    if (last) last.count += 1;
    else out.push({ ...s, count: 1 });
  }
  return out;
}

function planDefaults(plan) {
  if (plan?.tour_in_progress) {
    // The forecast is for home, not for wherever the tour is today.
    const why = "You're on your tour. The forecast is for home, so type today's temperature.";
    return plan.tour?.daily_hours > 0
      ? { hours: plan.tour.daily_hours, why, touring: true }
      : { hours: DEFAULT_HOURS, why: `${why} Add the distance to your event to size tour days.`, touring: true };
  }
  const weeks = plan?.status === "ok" ? plan.weeks || [] : [];
  const week = weeks[Math.max(currentWeekIndex(weeks), 0)];
  if (week?.long_ride_hours > 0) return { hours: week.long_ride_hours, week, why: null };
  const why = !plan ? "Couldn't load your training plan"
    : plan.status === "no_event" ? "You have no training plan yet"
    : plan.status === "event_passed" ? "Your target event has passed"
    : "Your training plan has no long ride";
  return { hours: DEFAULT_HOURS, week, why: `${why}, so this starts at ${DEFAULT_HOURS} h.` };
}

// One fuelling request per change of inputs; a slower, older answer is dropped.
function useFuelling(hours, intensity, temp) {
  const key = `${hours}|${intensity}|${temp}`;
  const [state, setState] = useState({ key: null, data: null, failed: false });
  useEffect(() => {
    if (!hours) return undefined;
    let cancelled = false;
    getFuelling(hours, intensity, temp).then(
      (data) => { if (!cancelled) setState({ key, data, failed: false }); },
      () => { if (!cancelled) setState({ key, data: null, failed: true }); },
    );
    return () => { cancelled = true; };
  }, [hours, intensity, temp]);
  // Never show figures worked out for different inputs.
  if (!hours) return { data: null, failed: false, busy: false };
  if (state.key !== key) return { data: null, failed: false, busy: true };
  return { data: state.data, failed: state.failed, busy: false };
}

function PerDay({ title, days, hours, temp, assumes = "" }) {
  const { data } = useFuelling(hours, "easy", temp);
  if (!data) return null;
  return (
    <p style={line}>
      {`${title}: ${days} days, about ${data.carbs.total_g} g carbs and ${litres(data.fluid.total_ml)} L fluid per day` +
        (data.fluid.source === "estimate" ? ` (estimate${assumes})` : "")}
    </p>
  );
}

export function Fuelling({ forecastTemp }) {
  const [loaded, setLoaded] = useState(null); // null until the plan request settles
  const [typedHours, setTypedHours] = useState(null);
  const [typedTemp, setTypedTemp] = useState(null);
  const [typedIntensity, setIntensity] = useState(null);

  useEffect(() => {
    let cancelled = false;
    // The plan section's Retry or a changed event loads a newer plan.
    const stop = onTrainingPlan((plan) => { if (!cancelled) setLoaded({ plan }); });
    latestTrainingPlan().then(
      (plan) => { if (!cancelled) setLoaded({ plan }); },
      () => { if (!cancelled) setLoaded({ plan: null }); },
    );
    return () => { cancelled = true; stop(); };
  }, []);

  const defaults = loaded ? planDefaults(loaded.plan) : null;
  const hoursText = typedHours ?? (defaults ? String(defaults.hours) : "");
  const homeTemp = defaults?.touring ? null : forecastTemp;
  const intensity = typedIntensity ?? (defaults?.touring ? "easy" : "steady");
  const tempText = typedTemp ?? (homeTemp != null ? String(homeTemp) : "");
  const parsed = Number(hoursText);
  const hours = parsed > 0 && parsed <= 24 ? parsed : null;
  const temp = tempText === "" ? null : Number(tempText);
  const { data, failed, busy } = useFuelling(hours, intensity, temp);

  const tour = loaded?.plan?.tour;
  const b2b = defaults?.week?.back_to_back;

  return (
    <div>
      <div style={{ display: "flex", gap: "8px", flexWrap: "wrap", marginBottom: "8px" }}>
        <label style={{ ...labelStyle, width: "110px" }}>
          Duration (hours)
          <input type="number" min={0.1} max={24} step={0.1} value={hoursText}
            onChange={(e) => setTypedHours(e.target.value)} style={field} />
        </label>
        <label style={labelStyle}>
          Effort
          <select value={intensity} onChange={(e) => setIntensity(e.target.value)} style={field}>
            <option value="easy">Easy</option>
            <option value="steady">Steady</option>
            <option value="hard">Hard</option>
          </select>
        </label>
        <label style={{ ...labelStyle, width: "110px" }}>
          Temperature °C
          <input type="number" min={-30} max={50} step="any" value={tempText}
            onChange={(e) => setTypedTemp(e.target.value)} style={field} />
        </label>
      </div>
      {typedHours === null && defaults?.why && <p style={{ ...muted, marginBottom: "6px" }}>{defaults.why}</p>}
      {!loaded && typedHours === null && <p style={muted}>Loading your plan…</p>}
      {(loaded || typedHours !== null) && !hours && <p style={muted}>Enter a duration up to 24 hours.</p>}
      {failed && <p role="alert" style={{ fontSize: "13px", color: "var(--over)" }}>Couldn't work out your fuelling. Check the values.</p>}
      {busy && loaded && <p style={muted}>Working it out…</p>}
      {data && (
        <>
          <p style={{ ...line, fontWeight: 600 }}>{`${data.carbs.g_per_h} g carbs/h (${data.carbs.total_g} g total)${yours(data.carbs)}`}</p>
          <p style={line}>{`Fluid ${span(data.fluid.ml_per_h)} ml/h${origin(data.fluid)}`}</p>
          <p style={line}>{`Sodium ${span(data.sodium.mg_per_h)} mg/h${origin(data.sodium)}`}</p>
          {data.carry.length > 0 && (
            <>
              <p style={line}>{`Carry: ${data.carry.map((c) => `${c.count} × ${c.name}`).join(", ")} (${data.carbs_planned_g} g)`}</p>
              <ul aria-label="Eating schedule" style={{ ...muted, display: "flex", flexWrap: "wrap", gap: "4px 14px", listStyle: "none", padding: 0, marginBottom: "6px" }}>
                {grouped(data.schedule).map((s, i) => (
                  <li key={i}>{`${clock(s.at_min)} ${s.count > 1 ? `${s.count} × ` : ""}${s.item}`}</li>
                ))}
              </ul>
            </>
          )}
        </>
      )}
      {!defaults?.touring && tour?.days > 1 && (
        <PerDay title="Tour" days={tour.days} hours={tour.daily_hours} temp={null} assumes=" for a mild day, more in heat" />
      )}
      {b2b && <PerDay title="This week's back-to-back" days={b2b.days} hours={b2b.hours_per_day} temp={temp} />}
      {data?.notes?.length > 0 && (
        <ul style={{ ...muted, margin: "6px 0 0 18px" }}>
          {data.notes.map((n) => <li key={n}>{n}</li>)}
        </ul>
      )}
    </div>
  );
}
