import { describe, it, expect, vi, beforeEach } from "vitest";

vi.mock("../firebase", () => ({ getIdToken: vi.fn().mockResolvedValue("t") }));

import { getTrainingPlan, latestTrainingPlan, onTrainingPlan, getFuelling, createEvent } from "../lib/api";
import { getIdToken } from "../firebase";

describe("api", () => {
  beforeEach(() => {
    global.fetch = vi.fn(async () => ({ ok: true, status: 200, json: async () => ({}) }));
  });
  const urls = () => fetch.mock.calls.map((c) => c[0]);

  it("shares one in-flight training plan request", async () => {
    await Promise.all([getTrainingPlan(), getTrainingPlan()]);
    expect(fetch).toHaveBeenCalledTimes(1);
    await getTrainingPlan();
    expect(fetch).toHaveBeenCalledTimes(2);
  });

  it("does not reuse a plan request from before an event changed", async () => {
    const before = getTrainingPlan();
    const created = createEvent("x", "2027-05-02", "A");
    const after = getTrainingPlan();
    await Promise.all([before, created, after]);
    expect(urls().filter((u) => u.endsWith("/training-plan"))).toHaveLength(2);
  });

  it("reuses the last plan instead of asking Garmin again", async () => {
    getIdToken.mockResolvedValue("reuse");
    await getTrainingPlan();
    await latestTrainingPlan();
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it("does not reuse a plan across sign-ins or event changes", async () => {
    getIdToken.mockResolvedValue("first");
    await getTrainingPlan();
    getIdToken.mockResolvedValue("second");
    await latestTrainingPlan();
    await createEvent("x", "2027-05-02", "A");
    await latestTrainingPlan();
    expect(urls().filter((u) => u.endsWith("/training-plan"))).toHaveLength(3);
  });

  it("tells subscribers about each newly loaded plan", async () => {
    const seen = vi.fn();
    const stop = onTrainingPlan(seen);
    await getTrainingPlan();
    stop();
    await getTrainingPlan();
    expect(seen).toHaveBeenCalledTimes(1);
  });

  it("leaves temp_c out when there is no temperature", async () => {
    await getFuelling(2, "easy", null);
    await getFuelling(2.5, "hard", 0);
    expect(urls()[0]).toMatch(/\/fuelling\?duration_h=2&intensity=easy$/);
    expect(urls()[1]).toMatch(/\/fuelling\?duration_h=2\.5&intensity=hard&temp_c=0$/);
  });
});
