import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";

vi.mock("../firebase", () => ({
  auth: {},
  signInWithGoogle: vi.fn(),
  signInWithEmail: vi.fn(),
  registerWithEmail: vi.fn(),
  signOutUser: vi.fn(),
  getIdToken: vi.fn().mockResolvedValue("test-token"),
}));

vi.mock("../lib/api", () => ({
  getProfile: vi.fn(),
  updateProfile: vi.fn(),
  createMcpKey: vi.fn(),
  createGarminUploadToken: vi.fn(),
}));

import { Settings } from "../App.jsx";
import { getProfile, updateProfile } from "../lib/api";

const PROFILE = {
  kcal_target: 2000,
  nudge_times: ["08:00"],
  fuel_carbs_g_per_h: 80,
  fuel_fluid_ml_per_h: null,
  fuel_sodium_mg_per_h: null,
  ride_foods: [{ name: "Fig roll", carbs_g: 15 }],
};

async function openSettings(user) {
  render(<Settings />);
  await user.click(screen.getByRole("button", { name: "Edit" }));
  await waitFor(() => expect(screen.getByLabelText("Carbs g per hour")).toHaveValue(80));
}

const save = async (user) => {
  await user.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(updateProfile).toHaveBeenCalled());
  return updateProfile.mock.calls[0][0];
};

describe("fuelling settings", () => {
  beforeEach(() => {
    getProfile.mockReset().mockResolvedValue(PROFILE);
    updateProfile.mockReset().mockImplementation(async (d) => ({ ...PROFILE, ...d }));
  });

  it("shows saved values and foods", async () => {
    await openSettings(userEvent.setup());
    expect(screen.getByLabelText("Fluid ml per hour")).toHaveValue(null);
    expect(screen.getByLabelText("Food 1 name")).toHaveValue("Fig roll");
    expect(screen.getByLabelText("Food 1 carbs g")).toHaveValue(15);
  });

  it("sends 0 for a blank override", async () => {
    const user = userEvent.setup();
    await openSettings(user);
    await user.clear(screen.getByLabelText("Carbs g per hour"));
    await user.type(screen.getByLabelText("Fluid ml per hour"), "650");
    const sent = await save(user);
    expect(sent.fuel_carbs_g_per_h).toBe(0);
    expect(sent.fuel_fluid_ml_per_h).toBe(650);
    expect(sent.fuel_sodium_mg_per_h).toBe(0);
  });

  it("adds a food and ignores a blank row", async () => {
    const user = userEvent.setup();
    await openSettings(user);
    await user.click(screen.getByRole("button", { name: "Add food" }));
    await user.type(screen.getByLabelText("Food 2 name"), "Dates");
    await user.type(screen.getByLabelText("Food 2 carbs g"), "18");
    await user.click(screen.getByRole("button", { name: "Add food" }));
    const sent = await save(user);
    expect(sent.ride_foods).toEqual([{ name: "Fig roll", carbs_g: 15 }, { name: "Dates", carbs_g: 18 }]);
  });

  it("will not save a half-filled food row, which would delete it", async () => {
    const user = userEvent.setup();
    await openSettings(user);
    await user.clear(screen.getByLabelText("Food 1 carbs g"));
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/both a name and carbs/i);
    expect(updateProfile).not.toHaveBeenCalled();
  });

  it("sends an empty list when every food is removed", async () => {
    const user = userEvent.setup();
    await openSettings(user);
    await user.click(screen.getByRole("button", { name: "Remove food 1" }));
    expect((await save(user)).ride_foods).toEqual([]);
  });

  it("stops at 10 foods", async () => {
    const user = userEvent.setup();
    await openSettings(user);
    for (let i = 1; i < 10; i++) await user.click(screen.getByRole("button", { name: "Add food" }));
    expect(screen.queryByRole("button", { name: "Add food" })).not.toBeInTheDocument();
  });

  it("does not let you type values that would be thrown away", async () => {
    getProfile.mockRejectedValue(new Error("offline"));
    const user = userEvent.setup();
    render(<Settings />);
    await user.click(screen.getByRole("button", { name: "Edit" }));
    expect(screen.getByLabelText("Carbs g per hour")).toBeDisabled();
    expect(screen.getByText(/couldn't load your fuelling settings/i)).toBeInTheDocument();
  });

  it("does not clear fuelling settings when the profile never loaded", async () => {
    getProfile.mockRejectedValue(new Error("offline"));
    const user = userEvent.setup();
    render(<Settings />);
    await user.click(screen.getByRole("button", { name: "Edit" }));
    const sent = await save(user);
    expect(sent).not.toHaveProperty("ride_foods");
    expect(sent).not.toHaveProperty("fuel_carbs_g_per_h");
  });
});
