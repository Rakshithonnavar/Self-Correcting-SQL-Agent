import { describe, expect, it } from "vitest";
import { rowsToCsv } from "../utils/csv";

describe("rowsToCsv", () => {
  it("renders a header row and one row per data row", () => {
    const csv = rowsToCsv(["name", "severity"], [{ name: "payments-api", severity: "critical" }]);
    const lines = withoutBom(csv).split("\r\n");
    expect(lines[0]).toBe("name,severity");
    expect(lines[1]).toBe("payments-api,critical");
  });

  it("quotes a cell containing a comma", () => {
    const csv = rowsToCsv(["name"], [{ name: "payments, billing" }]);
    expect(csv).toContain('"payments, billing"');
  });

  it("quotes a cell containing a double quote and doubles the inner quote", () => {
    const csv = rowsToCsv(["name"], [{ name: 'say "hi"' }]);
    expect(csv).toContain('"say ""hi"""');
  });

  it("quotes a cell containing a newline", () => {
    const csv = rowsToCsv(["notes"], [{ notes: "line one\nline two" }]);
    expect(csv).toContain('"line one\nline two"');
  });

  it("renders null and undefined as an empty cell, not the word null/undefined", () => {
    const csv = rowsToCsv(["a", "b"], [{ a: null, b: undefined }]);
    const lines = withoutBom(csv).split("\r\n");
    expect(lines[1]).toBe(",");
  });

  it("stringifies a non-string, non-nil value", () => {
    const csv = rowsToCsv(["count"], [{ count: 42 }]);
    expect(csv).toContain("42");
  });

  it("starts with a UTF-8 byte-order mark", () => {
    const csv = rowsToCsv(["a"], [{ a: "1" }]);
    expect(csv.charCodeAt(0)).toBe(0xfeff);
  });

  it("produces only the header for an empty row set", () => {
    const csv = rowsToCsv(["a", "b"], []);
    expect(withoutBom(csv)).toBe("a,b\r\n");
  });
});

/** Strips the leading byte-order mark rowsToCsv() always adds, by its
 * char code rather than a literal BOM character in source (which some
 * editors and linters render invisibly, making it easy to miscount). */
function withoutBom(csv: string): string {
  return csv.charCodeAt(0) === 0xfeff ? csv.slice(1) : csv;
}
