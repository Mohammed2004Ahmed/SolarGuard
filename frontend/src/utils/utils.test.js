import { describe, expect, it } from "vitest";
import { isValidEmail, validateLoginForm } from "./validation.js";
import { clearSession, loadSession, saveSession } from "./session.js";

describe("validateLoginForm (spec §9.1)", () => {
  it("requires both fields, each with its own message", () => {
    expect(validateLoginForm("", "")).toEqual({ email: "Email is required.", password: "Password is required." });
    expect(validateLoginForm("   ", "x")).toEqual({ email: "Email is required." });
    expect(validateLoginForm("admin@solarguard.com", "")).toEqual({ password: "Password is required." });
  });
  it("rejects a malformed email", () => {
    expect(validateLoginForm("admin", "123456")).toEqual({ email: "Please enter a valid email address." });
    expect(validateLoginForm("a@b", "123456").email).toBe("Please enter a valid email address.");
  });
  it("accepts a valid form (case does not matter)", () => {
    expect(validateLoginForm("Admin@SolarGuard.com", "123456")).toEqual({});
    expect(isValidEmail("admin@solarguard.com")).toBe(true);
  });
});

describe("session storage (D6)", () => {
  const future = new Date(Date.now() + 3600_000).toISOString();
  it("round-trips a valid session", () => {
    saveSession({ token: "t", expiresAt: future, user: { name: "N" } });
    expect(loadSession()).toMatchObject({ token: "t", user: { name: "N" } });
  });
  it("drops an expired session", () => {
    saveSession({ token: "t", expiresAt: new Date(Date.now() - 1000).toISOString(), user: null });
    expect(loadSession()).toBeNull();
    expect(sessionStorage.length).toBe(0);
  });
  it("uses sessionStorage, not localStorage", () => {
    saveSession({ token: "t", expiresAt: future, user: null });
    expect(localStorage.length).toBe(0);
    clearSession();
    expect(loadSession()).toBeNull();
  });
});
