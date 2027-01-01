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
const estimate = (part) => (part.source === "estimate" ? " (estimate)" : "");

function planDefaults(plan) {
  const weeks = plan?.status === "ok" ? plan.weeks || [] : [];
  const week = weeks[Math.max(currentWeekIndex(weeks), 0)];
  if (week?.long_ride_hours > 0) return { hours: week.long_ride_hours, week, why: null };
  const why = plan ? "Your training plan has no long ride" : "Couldn't load your training plan";
  return { hours: DEFAULT_HOURS, week, why: `${why}, so this starts at ${DEFAULT_HOURS} h.` };
}

// One fuelling request per change of inputs; a slower, older answer is dropped.
function useFuelling(hours, intensity, temp) {
  const [state, setState] = useState({ data: null, failed: false });
  useEffect(() => {
    setState((s) => (hours ? { ...s, failed: false } : { data: null, failed: false }));
    if (!hours) return undefined;
    let cancelled = false;
    getFuelling(hours, intensity, temp).then(
      (data) => { if (!cancelled) setState({ data, failed: false }); },
      () => { if (!cancelled) setState({ data: null, failed: true }); },
    );
    return () => { cancelled = true; };
  }, [hours, intensity, temp]);
  return state;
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
  const [intensity, setIntensity] = useState("steady");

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
  const tempText = typedTemp ?? (forecastTemp != null ? String(forecastTemp) : "");
  const parsed = Number(hoursText);
  const hours = parsed > 0 && parsed <= 24 ? parsed : null;
  const temp = tempText === "" ? null : Number(tempText);
  const { data, failed } = useFuelling(hours, intensity, temp);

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
      {data && (
        <>
          <p style={{ ...line, fontWeight: 600 }}>{`${data.carbs.g_per_h} g carbs/h (${data.carbs.total_g} g total)`}</p>
          <p style={line}>{`Fluid ${span(data.fluid.ml_per_h)} ml/h${estimate(data.fluid)}`}</p>
          <p style={line}>{`Sodium ${span(data.sodium.mg_per_h)} mg/h${estimate(data.sodium)}`}</p>
          {data.carry.length > 0 && (
            <>
              <p style={line}>{`Carry: ${data.carry.map((c) => `${c.count} × ${c.name}`).join(", ")} (${data.carbs_planned_g} g)`}</p>
              <ul aria-label="Eating schedule" style={{ ...muted, display: "flex", flexWrap: "wrap", gap: "4px 14px", listStyle: "none", padding: 0, marginBottom: "6px" }}>
                {data.schedule.map((s, i) => <li key={i}>{`${clock(s.at_min)} ${s.item}`}</li>)}
              </ul>
            </>
          )}
        </>
      )}
      {tour?.days > 1 && (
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
