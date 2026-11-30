import { describe, expect, it } from "vitest";
import { tokenizeSql } from "../utils/sqlTokenizer";

function textOnly(sql: string) {
  return tokenizeSql(sql)
    .map((t) => t.text)
    .join("");
}

describe("tokenizeSql", () => {
  it("never loses or alters any character of the input", () => {
    const sql = "SELECT a.name, a.environment FROM assets a WHERE a.id = 1;";
    expect(textOnly(sql)).toBe(sql);
  });

  it("classifies SQL keywords case-insensitively", () => {
    const tokens = tokenizeSql("select Name from Assets");
    const keywordTexts = tokens.filter((t) => t.type === "keyword").map((t) => t.text);
    expect(keywordTexts).toEqual(["select", "from"]);
  });

  it("does not classify a column name containing a keyword substring as a keyword", () => {
    const tokens = tokenizeSql("SELECT order_date FROM orders");
    const identifiers = tokens.filter((t) => t.text === "order_date" || t.text === "orders");
    expect(identifiers.every((t) => t.type === "plain")).toBe(true);
  });

  it("classifies a single-quoted string literal", () => {
    const tokens = tokenizeSql("WHERE severity = 'critical'");
    const stringToken = tokens.find((t) => t.type === "string");
    expect(stringToken?.text).toBe("'critical'");
  });

  it("classifies a numeric literal", () => {
    const tokens = tokenizeSql("LIMIT 100");
    const numberToken = tokens.find((t) => t.type === "number");
    expect(numberToken?.text).toBe("100");
  });

  it("classifies a line comment", () => {
    const tokens = tokenizeSql("SELECT 1 -- a trailing comment");
    const commentToken = tokens.find((t) => t.type === "comment");
    expect(commentToken?.text).toBe("-- a trailing comment");
  });

  it("handles an empty string without throwing", () => {
    expect(tokenizeSql("")).toEqual([]);
  });

  it("falls back to a plain token for an unrecognized character, without dropping it", () => {
    const sql = "SELECT x @ y";
    expect(textOnly(sql)).toBe(sql);
  });
});
