import { describe, expect, it } from "vitest";
import {
  differenceDirection, fmtChartDate, fmtCount, fmtSignedKwh, fmtDate, fmtFieldDate, fmtJod, fmtKwh, fmtLossJod, fmtLocalDate, fmtLongDate, fmtPct, fmtTime,
} from "./format.js";
import { bannerDetail } from "./texts.js";

describe("number formatting (spec §11)", () => {
  it("energy: two decimals and a thousands separator", () => {
    expect(fmtKwh(12500)).toBe("12,500.00 kWh");
    expect(fmtKwh(21)).toBe("21.00 kWh");
    expect(fmtKwh(18.456)).toBe("18.46 kWh");
    expect(fmtKwh(-0.001)).toBe("0.00 kWh");
  });
  it("money: two decimals and JOD", () => {
    expect(fmtJod(0.35)).toBe("0.35 JOD");
    expect(fmtJod(0.3449)).toBe("0.34 JOD");
    expect(fmtJod(1234.5)).toBe("1,234.50 JOD");
  });
  it("shown financial loss: two decimals, never negative, no forced minimum (C71)", () => {
    expect(fmtLossJod(0)).toBe("0.00 JOD");
    expect(fmtLossJod(0.004)).toBe("0.00 JOD");
    expect(fmtLossJod(0.0099)).toBe("0.01 JOD");
    expect(fmtLossJod(-0.001)).toBe("0.00 JOD");
    expect(fmtLossJod(-5)).toBe("0.00 JOD");
    expect(fmtLossJod(0.016)).toBe("0.02 JOD");
    expect(fmtLossJod(0.0294940)).toBe("0.03 JOD");
    expect(fmtLossJod(8.5)).toBe("8.50 JOD");
    expect(fmtLossJod(1234.5)).toBe("1,234.50 JOD");
    expect(fmtLossJod(null)).toBe("N/A");
    expect(fmtLossJod(undefined)).toBe("N/A");
  });

  it("signed production difference and its direction (Today's Production Performance)", () => {
    expect(fmtSignedKwh(2.6432)).toBe("+2.64 kWh");
    expect(fmtSignedKwh(1234.5)).toBe("+1,234.50 kWh");
    expect(fmtSignedKwh(0)).toBe("0.00 kWh");
    expect(fmtSignedKwh(-0.004)).toBe("0.00 kWh");
    expect(fmtSignedKwh(0.004)).toBe("0.00 kWh");
    expect(fmtSignedKwh(-1.2345)).toBe("-1.23 kWh");
    expect(fmtSignedKwh(null)).toBe("N/A");
    expect(differenceDirection(2)).toBe("up");
    expect(differenceDirection(0)).toBe("up");
    expect(differenceDirection(-0.004)).toBe("up");
    expect(differenceDirection(-0.005)).toBe("down");
    expect(differenceDirection(-3)).toBe("down");
  });
  it("percentages: one decimal", () => {
    expect(fmtPct(14.29)).toBe("14.3%");
    expect(fmtPct(34.24657)).toBe("34.2%");
    expect(fmtPct(0)).toBe("0.0%");
  });
  it("counts: whole numbers", () => {
    expect(fmtCount(73)).toBe("73");
    expect(fmtCount(1234)).toBe("1,234");
  });
  it("missing values: N/A", () => {
    for (const f of [fmtKwh, fmtJod, fmtPct, fmtCount, fmtDate, fmtTime, fmtChartDate, fmtLocalDate]) {
      expect(f(null)).toBe("N/A");
      expect(f(undefined)).toBe("N/A");
    }
    expect(fmtKwh(Number.NaN)).toBe("N/A");
  });
});

describe("dates and times in Asia/Amman (spec §11)", () => {
  it("formats a UTC timestamp in Amman time", () => {
    // 11:30 UTC = 14:30 in Amman (UTC+3)
    expect(fmtDate("2026-11-16T11:30:00Z")).toBe("Nov 16, 2026");
    expect(fmtTime("2026-11-16T11:30:00Z")).toBe("02:30 PM");
  });
  it("uses the Amman date across midnight UTC", () => {
    // 22:30 UTC on Nov 15 = 01:30 on Nov 16 in Amman
    expect(fmtDate("2026-11-15T22:30:00Z")).toBe("Nov 16, 2026");
    expect(fmtTime("2026-11-15T22:30:00Z")).toBe("01:30 AM");
  });
  it("chart and local dates", () => {
    expect(fmtChartDate("2026-11-10")).toBe("Nov 10");
    expect(fmtLocalDate("2026-12-06")).toBe("Dec 6, 2026");
  });
  it("report dates: long form and the From/To field form", () => {
    expect(fmtLongDate("2026-11-08")).toBe("November 8, 2026");
    expect(fmtLongDate("bad")).toBe("N/A");
    expect(fmtFieldDate("2026-11-08")).toBe("08/11/2026");
    expect(fmtFieldDate(undefined)).toBe("");
  });
});

describe("banner second line (spec §9.3)", () => {
  it("lower, higher and in line", () => {
    expect(bannerDetail("lower", "11.9%")).toBe("Actual production is 11.9% lower than expected.");
    expect(bannerDetail("higher", "2.0%")).toBe("Actual production is 2.0% higher than expected.");
    expect(bannerDetail("in_line", "0.0%")).toBe("Actual production is in line with expected.");
  });
});
