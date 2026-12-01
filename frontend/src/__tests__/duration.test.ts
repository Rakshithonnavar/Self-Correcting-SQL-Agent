import { describe, expect, it } from "vitest";
import { formatDuration } from "../utils/duration";

describe("formatDuration", () => {
  it("renders a sub-second duration in whole milliseconds", () => {
    expect(formatDuration(42)).toBe("42 ms");
  });

  it("rounds a fractional millisecond value", () => {
    expect(formatDuration(42.6)).toBe("43 ms");
  });

  it("renders a duration of exactly 1000ms or more in seconds, to 2 decimals", () => {
    expect(formatDuration(1000)).toBe("1.00 s");
    expect(formatDuration(1534)).toBe("1.53 s");
  });

  it("renders a zero duration as 0 ms", () => {
    expect(formatDuration(0)).toBe("0 ms");
  });
});
