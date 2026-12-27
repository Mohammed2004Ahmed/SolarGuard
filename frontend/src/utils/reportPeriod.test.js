import { describe, expect, it } from "vitest";
import { parseFieldDate, selectionBody, todayIso } from "./reportPeriod.js";

describe("report period selection (spec §9.6)", () => {
  it("today is the Asia/Amman date", () => {
    expect(todayIso(new Date("2026-12-09T21:30:00Z"))).toBe("2026-12-10"); // 00:30 in Amman
    expect(todayIso(new Date("2026-12-10T20:59:00Z"))).toBe("2026-12-10");
  });

  it("parses dd/mm/yyyy field dates and rejects impossible dates", () => {
    expect(parseFieldDate("27/10/2026")).toBe("2026-10-27");
    expect(parseFieldDate("1/3/2026")).toBe("2026-03-01");
    expect(parseFieldDate("29/02/2028")).toBe("2028-02-29");
    expect(parseFieldDate("29/02/2026")).toBeNull();
    expect(parseFieldDate("31/04/2026")).toBeNull();
    expect(parseFieldDate("2026-10-27")).toBeNull();
    expect(parseFieldDate("")).toBeNull();
  });

  it("Last N days send only the period", () => {
    expect(selectionBody("30")).toEqual({ body: { period: 30 } });
    expect(selectionBody("60")).toEqual({ body: { period: 60 } });
    expect(selectionBody("90")).toEqual({ body: { period: 90 } });
  });

  it("custom range rules and messages", () => {
    const t = "2026-12-10";
    expect(selectionBody("custom", "", "10/12/2026", t)).toEqual({ error: "Please select both From Date and To Date." });
    expect(selectionBody("custom", "01/12/2026", " ", t)).toEqual({ error: "Please select both From Date and To Date." });
    expect(selectionBody("custom", "31/11/2026", "05/12/2026", t)).toEqual({ error: "Please enter valid dates." });
    expect(selectionBody("custom", "01/12/2026", "11/12/2026", t)).toEqual({ error: "Future dates are not allowed. Please select a valid date range." });
    expect(selectionBody("custom", "05/12/2026", "01/12/2026", t)).toEqual({ error: "From Date must be earlier than To Date." });
    expect(selectionBody("custom", "05/12/2026", "05/12/2026", t)).toEqual({ error: "From Date must be earlier than To Date." });
    expect(selectionBody("custom", "01/03/2026", "30/04/2026", t)).toEqual({ body: { from: "2026-03-01", to: "2026-04-30" } });
    expect(selectionBody("custom", "01/12/2026", "10/12/2026", t)).toEqual({ body: { from: "2026-12-01", to: "2026-12-10" } });
  });
});
