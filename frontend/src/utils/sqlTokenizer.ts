/**
 * A small, dependency-free SQL tokenizer for syntax highlighting the
 * generated query (doc section 7A). Deliberately not a full parser or a
 * third-party highlighting library (Prism, highlight.js, Shiki): this
 * only needs to colour a handful of token classes for read-only SELECT
 * statements, and a regex-based classifier keeps the bundle small and
 * avoids pulling in a dependency (and its own supply-chain surface) for
 * a purely cosmetic feature.
 *
 * Security note, stated because it's the kind of thing worth being
 * explicit about: this returns plain data (a token type + its text), not
 * an HTML string. The component that renders it (components/SqlPanel)
 * maps these to React elements, which JSX escapes automatically — at no
 * point does a generated SQL string (something an LLM produced) pass
 * through dangerouslySetInnerHTML or any other raw-HTML sink.
 */

export type SqlTokenType = "keyword" | "string" | "number" | "comment" | "punctuation" | "plain";

export interface SqlToken {
  type: SqlTokenType;
  text: string;
}

// Case-insensitive; matched as whole words only, so a column named
// "order_date" is never mistaken for the ORDER keyword.
const KEYWORDS = new Set([
  "select", "from", "where", "and", "or", "not", "in", "is", "null",
  "join", "inner", "left", "right", "full", "outer", "on", "as",
  "order", "by", "group", "having", "limit", "offset", "asc", "desc",
  "distinct", "count", "sum", "avg", "min", "max", "case", "when",
  "then", "else", "end", "with", "union", "all", "between", "like",
  "exists", "true", "false",
]);

// Order matters: each alternative is tried in sequence at the current
// position, so a longer/more specific pattern (a quoted string) must
// precede a more general one (a bare word) to avoid being swallowed by it.
const TOKEN_PATTERN =
  /(--[^\n]*)|('(?:[^']|'')*')|("(?:[^"]|"")*")|(\b\d+(?:\.\d+)?\b)|([A-Za-z_][A-Za-z0-9_]*)|([(),.;*=<>!+\-/%])|(\s+)/g;

/**
 * Splits `sql` into typed tokens for rendering. Never throws: any
 * character the pattern above doesn't match falls through as a single
 * "plain" token, one at a time, so a stray/unexpected character can't
 * stall the whole display.
 */
export function tokenizeSql(sql: string): SqlToken[] {
  const tokens: SqlToken[] = [];
  let lastIndex = 0;
  TOKEN_PATTERN.lastIndex = 0;

  let match: RegExpExecArray | null;
  while ((match = TOKEN_PATTERN.exec(sql)) !== null) {
    if (match.index > lastIndex) {
      tokens.push({ type: "plain", text: sql.slice(lastIndex, match.index) });
    }

    const [full, comment, singleQuoted, doubleQuoted, number, word, punctuation] = match;
    if (comment !== undefined) {
      tokens.push({ type: "comment", text: comment });
    } else if (singleQuoted !== undefined) {
      tokens.push({ type: "string", text: singleQuoted });
    } else if (doubleQuoted !== undefined) {
      tokens.push({ type: "string", text: doubleQuoted });
    } else if (number !== undefined) {
      tokens.push({ type: "number", text: number });
    } else if (word !== undefined) {
      tokens.push({
        type: KEYWORDS.has(word.toLowerCase()) ? "keyword" : "plain",
        text: word,
      });
    } else if (punctuation !== undefined) {
      tokens.push({ type: "punctuation", text: punctuation });
    } else {
      tokens.push({ type: "plain", text: full });
    }

    lastIndex = TOKEN_PATTERN.lastIndex;
  }

  if (lastIndex < sql.length) {
    tokens.push({ type: "plain", text: sql.slice(lastIndex) });
  }

  return tokens;
}
