import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, it, expect, vi } from "vitest";

const source = readFileSync(resolve(process.cwd(), "public/sw.js"), "utf8");

function worker({ maxActions = 3, open = [], fetchOk = true } = {}) {
  const handlers = {};
  const showNotification = vi.fn().mockResolvedValue();
  const self = {
    addEventListener: (type, fn) => { handlers[type] = fn; },
    registration: { showNotification },
    location: { origin: "https://fuel.test" },
    Notification: { maxActions },
    skipWaiting: () => {},
  };
  const clients = { matchAll: vi.fn().mockResolvedValue(open), openWindow: vi.fn(), claim: () => {} };
  const fetch = vi.fn().mockResolvedValue({ ok: fetchOk });
  new Function("self", "clients", "caches", "fetch", source)(self, clients, {}, fetch);
  const run = async (type, event) => {
    let done;
    handlers[type]({ ...event, waitUntil: (p) => { done = p; } });
    await done;
  };
  const push = (data) => run("push", { data: { json: () => data } });
  const click = (data, action = "") =>
    run("notificationclick", { action, notification: { close: () => {}, data } });
  return { push, click, showNotification, clients, fetch };
}

const CHECKIN = {
  title: "t", body: "b", url: "/?tab=ride&checkin=1", tag: "fuel-checkin-1", token: "tok",
  actions: [{ action: "all", title: "All" }, { action: "half", title: "About half" }, { action: "barely", title: "Barely" }],
};
const openApp = () => ({ url: "https://fuel.test/", focus: vi.fn(), postMessage: vi.fn() });

describe("service worker", () => {
  it("shows all three buttons under its own tag where they fit", async () => {
    const w = worker();
    await w.push(CHECKIN);
    const options = w.showNotification.mock.calls[0][1];
    expect(options.actions).toHaveLength(3);
    expect(options.tag).toBe("fuel-checkin-1");
  });

  it("shows no buttons rather than only two of the three", async () => {
    const w = worker({ maxActions: 2 });
    await w.push(CHECKIN);
    expect(w.showNotification.mock.calls[0][1].actions).toBeUndefined();
  });

  it("keeps the ordinary nudge tag", async () => {
    const w = worker();
    await w.push({ title: "t", body: "b" });
    expect(w.showNotification.mock.calls[0][1].tag).toBe("fuel-nudge");
  });

  it("records a button press without opening the app", async () => {
    const w = worker();
    await w.click({ url: CHECKIN.url, token: "tok" }, "half");
    expect(w.fetch).toHaveBeenCalledWith("/api/fuel-checkin/reply", expect.objectContaining({
      method: "POST", body: JSON.stringify({ token: "tok", answer: "half" }),
    }));
    expect(w.clients.openWindow).not.toHaveBeenCalled();
  });

  it("opens the question when recording fails", async () => {
    const w = worker({ fetchOk: false });
    await w.click({ url: CHECKIN.url, token: "tok" }, "half");
    expect(w.clients.openWindow).toHaveBeenCalledWith(CHECKIN.url);
  });

  it("opens the url, or tells the already-open app where to go", async () => {
    const closed = worker();
    await closed.click({ url: "/?tab=ride" });
    expect(closed.clients.openWindow).toHaveBeenCalledWith("/?tab=ride");
    const app = openApp();
    await worker({ open: [app] }).click({ url: "/?tab=ride" });
    expect(app.focus).toHaveBeenCalled();
    expect(app.postMessage).toHaveBeenCalledWith({ type: "open", url: "/?tab=ride" });
  });
});
