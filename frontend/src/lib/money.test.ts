import { describe, expect, it } from "vitest";
import { formatPaise, parseHundredths } from "./money";

describe("parseHundredths", () => {
  it.each([
    ["100", 10000],
    ["1.1", 110],
    ["1,25,000.05", 12500005],
    [" 0.5 ", 50],
    ["19.99", 1999],
  ])("reads %s", (text, paise) => expect(parseHundredths(text)).toBe(paise));

  it.each(["", "abc", "-5", "1.234", "1e5", "1.", ".5", "₹5"])("refuses %j", (text) =>
    expect(parseHundredths(text)).toBeNull(),
  );
});

describe("formatPaise", () => {
  it("groups digits the Indian way and hides empty paise", () => {
    expect(formatPaise(12500000)).toBe("₹1,25,000");
    expect(formatPaise(3334)).toBe("₹33.34");
  });
});
