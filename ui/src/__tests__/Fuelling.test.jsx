import { render, screen, waitFor, act } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";

vi.mock("../lib/api", () => ({
  getFuelling: vi.fn(),
  latestTrainingPlan: vi.fn(),
  onTrainingPlan: vi.fn(),
}));

import { Fuelling } from "../Fuelling.jsx";
import { getFuelling, latestTrainingPlan, onTrainingPlan } from "../lib/api";

const week = (over = {}) => ({
  week_start: "2020-01-06", long_ride_hours: 3.5, back_to_back: null, ...over,
});
const plan = (over = {}) => ({ status: "ok", weeks: [week()], ...over });

const fuel = (hours, over = {}) => ({
  duration_h: hours,
  carbs: { g_per_h: 75, total_g: Math.round(75 * hours), source: "estimate" },
  fluid: { ml_per_h: [500, 750], total_ml: [500 * hours, 750 * hours], source: "estimate" },
  sodium: { mg_per_h: [500, 800], total_mg: [500 * hours, 800 * hours], source: "estimate" },
  schedule: [{ at_min: 20, item: "Gel" }, { at_min: 80, item: "Banana" }],
  carry: [{ name: "Gel", count: 5, carbs_g: 125 }, { name: "Banana", count: 2, carbs_g: 50 }],
  carbs_planned_g: 175,
  notes: ["Drink to thirst."],
  ...over,
});

const deferred = () => {
  let resolve;
  const promise = new Promise((r) => { resolve = r; });
  return { promise, resolve };
};

const duration = () => screen.getByLabelText(/Duration/);

describe("Fuelling", () => {
  beforeEach(() => {
    latestTrainingPlan.mockReset().mockResolvedValue(plan());
    onTrainingPlan.mockReset().mockReturnValue(() => {});
    getFuelling.mockReset().mockImplementation(async (h) => fuel(h));
  });

  it("prefills from plan and forecast", async () => {
    render(<Fuelling forecastTemp={17} />);
    await waitFor(() => expect(getFuelling).toHaveBeenLastCalledWith(3.5, "steady", 17));
    expect(duration()).toHaveValue(3.5);
    expect(screen.getByLabelText(/Temperature/)).toHaveValue(17);
    expect(screen.getByLabelText(/Effort/)).toHaveValue("steady");
  });

  it("falls back to 2 h and says why", async () => {
    latestTrainingPlan.mockRejectedValue(new Error("502"));
    render(<Fuelling forecastTemp={null} />);
    await waitFor(() => expect(getFuelling).toHaveBeenLastCalledWith(2, "steady", null));
    expect(screen.getByText(/training plan.*2 h/i)).toBeInTheDocument();
  });

  it("keeps what the rider typed", async () => {
    const slow = deferred();
    latestTrainingPlan.mockReturnValue(slow.promise);
    const user = userEvent.setup();
    const { rerender } = render(<Fuelling forecastTemp={null} />);
    await user.type(duration(), "5");
    await act(async () => slow.resolve(plan()));
    rerender(<Fuelling forecastTemp={12} />);
    expect(duration()).toHaveValue(5);
    await waitFor(() => expect(getFuelling).toHaveBeenLastCalledWith(5, "steady", 12));
  });

  it("empty duration sends nothing", async () => {
    const user = userEvent.setup();
    render(<Fuelling forecastTemp={17} />);
    await screen.findByText(/75 g carbs\/h/);
    getFuelling.mockClear();
    await user.clear(duration());
    expect(getFuelling).not.toHaveBeenCalled();
    expect(screen.getByText(/enter a duration/i)).toBeInTheDocument();
    expect(screen.queryByText(/75 g carbs\/h/)).not.toBeInTheDocument();
  });

  it("ignores a stale response", async () => {
    const first = deferred();
    const second = deferred();
    getFuelling.mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise);
    const user = userEvent.setup();
    render(<Fuelling forecastTemp={17} />);
    await waitFor(() => expect(getFuelling).toHaveBeenCalledTimes(1));
    await user.selectOptions(screen.getByLabelText(/Effort/), "hard");
    await act(async () => second.resolve(fuel(3.5, { carbs: { g_per_h: 90, total_g: 315, source: "estimate" } })));
    await act(async () => first.resolve(fuel(3.5)));
    expect(screen.getByText(/90 g carbs\/h/)).toBeInTheDocument();
  });

  it("shows totals, estimate labels, carry and schedule", async () => {
    render(<Fuelling forecastTemp={17} />);
    expect(await screen.findByText(/75 g carbs\/h \(263 g total\)/)).toBeInTheDocument();
    expect(screen.getByText(/Fluid 500-750 ml\/h \(estimate\)/)).toBeInTheDocument();
    expect(screen.getByText(/Sodium 500-800 mg\/h \(estimate\)/)).toBeInTheDocument();
    expect(screen.getByText("Carry: 5 × Gel, 2 × Banana (175 g)")).toBeInTheDocument();
    expect(screen.getByText("0:20 Gel")).toBeInTheDocument();
    expect(screen.getByText("1:20 Banana")).toBeInTheDocument();
    expect(screen.getByText("Drink to thirst.")).toBeInTheDocument();
  });

  it("does not call the rider's own figure an estimate", async () => {
    getFuelling.mockImplementation(async (h) =>
      fuel(h, { fluid: { ml_per_h: [650, 650], total_ml: [2275, 2275], source: "yours" } }));
    render(<Fuelling forecastTemp={17} />);
    expect(await screen.findByText("Fluid 650 ml/h (yours)")).toBeInTheDocument();
  });

  it("shows the tour and back-to-back per-day lines", async () => {
    latestTrainingPlan.mockResolvedValue(plan({
      tour: { days: 16, daily_hours: 6 },
      weeks: [week({ back_to_back: { days: 2, hours_per_day: 3 } })],
    }));
    render(<Fuelling forecastTemp={17} />);
    expect(await screen.findByText("Tour: 16 days, about 450 g carbs and 3-4.5 L fluid per day (estimate for a mild day, more in heat)")).toBeInTheDocument();
    expect(await screen.findByText("This week's back-to-back: 2 days, about 225 g carbs and 1.5-2.3 L fluid per day (estimate)")).toBeInTheDocument();
    // the tour is months away: today's weather says nothing about it
    expect(getFuelling).toHaveBeenCalledWith(6, "easy", null);
  });

  it("follows a plan that loads later", async () => {
    let publish;
    onTrainingPlan.mockImplementation((fn) => { publish = fn; return () => {}; });
    latestTrainingPlan.mockRejectedValue(new Error("502"));
    render(<Fuelling forecastTemp={17} />);
    await screen.findByText(/training plan.*2 h/i);
    await act(async () => publish(plan()));
    expect(duration()).toHaveValue(3.5);
    expect(screen.queryByText(/training plan.*2 h/i)).not.toBeInTheDocument();
  });

  it("has no tour line for a one-day event", async () => {
    latestTrainingPlan.mockResolvedValue(plan({ tour: { days: 1, daily_hours: 6 } }));
    render(<Fuelling forecastTemp={17} />);
    await screen.findByText(/75 g carbs\/h/);
    expect(screen.queryByText(/Tour:/)).not.toBeInTheDocument();
  });
});

describe("Fuelling small print", () => {
  beforeEach(() => {
    latestTrainingPlan.mockReset().mockResolvedValue(plan());
    onTrainingPlan.mockReset().mockReturnValue(() => {});
    getFuelling.mockReset().mockImplementation(async (h) => fuel(h));
  });

  it.each([
    ["no_event", /no training plan yet/i],
    ["event_passed", /target event has passed/i],
  ])("explains a %s plan", async (status, text) => {
    latestTrainingPlan.mockResolvedValue({ status, weeks: [] });
    render(<Fuelling forecastTemp={17} />);
    expect(await screen.findByText(text)).toBeInTheDocument();
  });

  it("starts at a tour day during the tour, without the home forecast", async () => {
    latestTrainingPlan.mockResolvedValue({
      status: "event_passed", weeks: [], tour_in_progress: true, tour: { days: 14, daily_hours: 6.6 },
    });
    render(<Fuelling forecastTemp={17} />);
    await waitFor(() => expect(getFuelling).toHaveBeenLastCalledWith(6.6, "easy", null));
    expect(screen.getByLabelText(/Temperature/)).toHaveValue(null);
    expect(screen.getByLabelText(/Effort/)).toHaveValue("easy");
    expect(screen.getByText(/forecast is for home/i)).toBeInTheDocument();
  });

  it("marks the rider's own figures", async () => {
    getFuelling.mockImplementation(async (h) => fuel(h, {
      carbs: { g_per_h: 80, total_g: 280, source: "yours" },
      sodium: { mg_per_h: [900, 900], total_mg: [3150, 3150], source: "yours" },
    }));
    render(<Fuelling forecastTemp={17} />);
    expect(await screen.findByText("80 g carbs/h (280 g total) (yours)")).toBeInTheDocument();
    expect(screen.getByText("Sodium 900 mg/h (yours)")).toBeInTheDocument();
  });

  it("hides old figures while new ones load", async () => {
    const user = userEvent.setup();
    render(<Fuelling forecastTemp={17} />);
    await screen.findByText(/75 g carbs\/h/);
    getFuelling.mockReturnValue(new Promise(() => {}));
    await user.selectOptions(screen.getByLabelText(/Effort/), "hard");
    expect(screen.queryByText(/75 g carbs\/h/)).not.toBeInTheDocument();
    expect(screen.getByText(/working it out/i)).toBeInTheDocument();
  });

  it("groups repeats eaten at the same time", async () => {
    getFuelling.mockImplementation(async (h) => fuel(h, {
      schedule: [{ at_min: 20, item: "Sweet" }, { at_min: 20, item: "Sweet" }, { at_min: 20, item: "Sweet" }, { at_min: 40, item: "Sweet" }],
    }));
    render(<Fuelling forecastTemp={17} />);
    expect(await screen.findByText("0:20 3 × Sweet")).toBeInTheDocument();
    expect(screen.getByText("0:40 Sweet")).toBeInTheDocument();
  });
});
