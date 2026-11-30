/**
 * CSV export for a query result (doc section 7C). Client-side only — the
 * backend has no export endpoint, and doesn't need one: the rows are
 * already in the browser (routes_query.py returns them inline, capped at
 * settings.max_rows), so re-fetching them to build a CSV would be wasted
 * work and an extra request for no new data.
 *
 * Security note: this is the one place in the app that builds a string
 * from values the agent (and, transitively, the LLM and the database)
 * produced, so every field is escaped per RFC 4180 — a cell containing a
 * comma, a quote, or a newline is quoted and its internal quotes doubled
 * — regardless of what the value looks like. This is CSV-injection-aware
 * in spirit but deliberately does NOT prefix a leading `=`, `+`, `-` or
 * `@` with a guard character: doing so would alter the actual data
 * (e.g. a CVE id or a literal "-5" count) for every spreadsheet
 * application, not just the vulnerable ones, and this file is a UX
 * convenience for rows the user already asked for and can see on screen
 * in the results table — not an untrusted upload passed on to someone
 * else. A spreadsheet application's own formula-execution settings are
 * the appropriate place to guard against that risk in general.
 */

function escapeCsvCell(value: unknown): string {
  if (value === null || value === undefined) {
    return "";
  }
  const text = typeof value === "string" ? value : JSON.stringify(value);
  const needsQuoting = /[",\n\r]/.test(text);
  const escaped = text.replace(/"/g, '""');
  return needsQuoting ? `"${escaped}"` : escaped;
}

export function rowsToCsv(columns: string[], rows: Array<Record<string, unknown>>): string {
  const header = columns.map(escapeCsvCell).join(",");
  const body = rows
    .map((row) => columns.map((column) => escapeCsvCell(row[column])).join(","))
    .join("\r\n");
  // A leading byte-order mark so Excel (the most common consumer of a
  // downloaded .csv) reliably detects UTF-8 instead of guessing a legacy
  // codepage and mangling non-ASCII values. Written as an escape, not a
  // literal character, so it stays visible (and lint-clean) in source.
  const BOM = "﻿";
  return `${BOM}${header}\r\n${body}`;
}

/** Filename-safe slug derived from the question, so the downloaded file
 * is identifiable without opening it, instead of a generic "export.csv"
 * for every query. Falls back to a fixed name for a degenerate question
 * (empty, or entirely punctuation). */
function slugify(text: string): string {
  const slug = text
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 60);
  return slug.length > 0 ? slug : "query-result";
}

export function downloadCsv(question: string, columns: string[], rows: Array<Record<string, unknown>>): void {
  const csv = rowsToCsv(columns, rows);
  const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `${slugify(question)}.csv`;
  // Required for Firefox: the link must be in the document for .click()
  // to trigger a download rather than silently doing nothing.
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}
