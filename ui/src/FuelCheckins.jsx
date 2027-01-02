import React, { useState, useEffect, useCallback } from "react";
import { getFuelCheckins, setFuelCheckin } from "./lib/api";
import { shortDate } from "./lib/chart";

const ANSWERS = [["all", "All"], ["half", "About half"], ["barely", "Barely"]];
const ASK_FOR_DAYS = 7;
const muted = { fontSize: "12px", color: "var(--muted)" };

const length = (min) => `${Math.floor(min / 60)}h ${String(min % 60).padStart(2, "0")}`;
const recent = (c) => Date.now() - new Date(c.start_utc).getTime() < ASK_FOR_DAYS * 864e5;

export function useFuelCheckins() {
  const [checkins, setCheckins] = useState([]);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    // Reload on focus: tapping a notification brings an open app back.
    const load = () => Promise.resolve(getFuelCheckins()).then(
      (r) => { if (!cancelled) setCheckins(r?.checkins || []); },
      () => {},
    );
    load();
    window.addEventListener("focus", load);
    return () => { cancelled = true; window.removeEventListener("focus", load); };
  }, []);

  const answer = useCallback(async (activityId, value) => {
    setFailed(false);
    try {
      await setFuelCheckin(activityId, value);
      setCheckins((list) => list.map((c) => (c.activity_id === activityId ? { ...c, answer: value } : c)));
    } catch {
      setFailed(true);
    }
  }, []);

  return { checkins, answer, failed };
}

export function PendingCheckins({ checkins, onAnswer, failed }) {
  const pending = checkins.filter((c) => !c.answer && recent(c));
  return (
    <>
      {pending.map((c) => (
        <div key={c.activity_id} className="plan-card">
          <p style={{ fontSize: "13px", marginBottom: "6px" }}>
            {`${length(c.duration_min)} ride on ${shortDate(c.start_utc.slice(0, 10))}, target about ${c.target_g} g carbs. Did you eat:`}
          </p>
          <div style={{ display: "flex", gap: "6px", flexWrap: "wrap" }}>
            {ANSWERS.map(([value, label]) => (
              <button key={value} type="button" className="push-btn" onClick={() => onAnswer(c.activity_id, value)}>{label}</button>
            ))}
          </div>
        </div>
      ))}
      {failed && <p role="alert" style={{ fontSize: "13px", color: "var(--over)" }}>Couldn't save your answer. Try again.</p>}
    </>
  );
}

export function CheckinAnswer({ checkin, onAnswer }) {
  return (
    <label style={{ ...muted, display: "flex", gap: "6px", alignItems: "center", justifyContent: "flex-end", padding: "4px 0" }}>
      Fuelling
      <select value={checkin.answer || ""} onChange={(e) => e.target.value && onAnswer(checkin.activity_id, e.target.value)}>
        <option value="" disabled>Not answered</option>
        {ANSWERS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
      </select>
    </label>
  );
}
