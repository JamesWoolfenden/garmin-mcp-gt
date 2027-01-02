import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";

vi.mock("../lib/api", () => ({ getFuelCheckins: vi.fn(), setFuelCheckin: vi.fn() }));

import { useFuelCheckins, PendingCheckins, CheckinAnswer } from "../FuelCheckins.jsx";
import { getFuelCheckins, setFuelCheckin } from "../lib/api";
import { tabFromUrl } from "../lib/deeplink";

const daysAgo = (n) => new Date(Date.now() - n * 864e5).toISOString();
const item = (over = {}) => ({
  activity_id: "14", start_utc: daysAgo(1), duration_min: 220, target_g: 275, answer: null, ...over,
});

function Harness() {
  const { checkins, answer, failed } = useFuelCheckins();
  return (
    <>
      <PendingCheckins checkins={checkins} onAnswer={answer} failed={failed} />
      {checkins.map((c) => <CheckinAnswer key={c.activity_id} checkin={c} onAnswer={answer} />)}
    </>
  );
}

describe("fuelling check-ins", () => {
  beforeEach(() => {
    getFuelCheckins.mockReset().mockResolvedValue({ checkins: [item()] });
    setFuelCheckin.mockReset().mockResolvedValue({ ok: true });
  });

  it("asks about an unanswered ride and records the tap", async () => {
    const user = userEvent.setup();
    render(<Harness />);
    expect(await screen.findByText(/3h 40 ride.*275 g carbs/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "About half" }));
    expect(setFuelCheckin).toHaveBeenCalledWith("14", "half");
    expect(screen.queryByText(/Did you eat/)).not.toBeInTheDocument();
    expect(screen.getByLabelText("Fuelling")).toHaveValue("half");
  });

  it("lets an answer be changed on the ride", async () => {
    getFuelCheckins.mockResolvedValue({ checkins: [item({ answer: "all" })] });
    const user = userEvent.setup();
    render(<Harness />);
    await user.selectOptions(await screen.findByLabelText("Fuelling"), "barely");
    expect(setFuelCheckin).toHaveBeenCalledWith("14", "barely");
    expect(screen.queryByText(/Did you eat/)).not.toBeInTheDocument();
  });

  it("stops asking on the tab after a week", async () => {
    getFuelCheckins.mockResolvedValue({ checkins: [item({ start_utc: daysAgo(8) })] });
    render(<Harness />);
    expect(await screen.findByLabelText("Fuelling")).toHaveValue("");
    expect(screen.queryByText(/Did you eat/)).not.toBeInTheDocument();
  });

  it("says when saving fails and keeps asking", async () => {
    setFuelCheckin.mockRejectedValue(new Error("offline"));
    const user = userEvent.setup();
    render(<Harness />);
    await user.click(await screen.findByRole("button", { name: "All" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/couldn't save/i);
    expect(screen.getByText(/Did you eat/)).toBeInTheDocument();
  });

  it("reads the tab from a notification url", () => {
    expect(tabFromUrl("/?tab=ride&checkin=1")).toBe("ride");
    expect(tabFromUrl("?tab=chat")).toBe("chat");
    expect(tabFromUrl("/?tab=nonsense")).toBe("food");
    expect(tabFromUrl("")).toBe("food");
  });
});
