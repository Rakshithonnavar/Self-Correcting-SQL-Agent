import { useMemo, useState } from "react";
import { downloadCsv } from "../../utils/csv";
import { DownloadIcon, SortIcon } from "../icons/Icons";
import styles from "./ResultsTable.module.css";

interface ResultsTableProps {
  question: string;
  columns: string[];
  rows: Array<Record<string, unknown>>;
  rowCount: number;
  truncated: boolean;
}

type SortDirection = "asc" | "desc" | null;

function formatCell(value: unknown): string {
  if (value === null || value === undefined) return "";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

/** Compares two cell values for sorting. Numeric strings and real numbers
 * sort numerically; everything else sorts as case-insensitive text. Nulls
 * always sort last, regardless of direction, so toggling sort order never
 * buries real data under a wall of blanks. */
function compareValues(a: unknown, b: unknown): number {
  const aIsNil = a === null || a === undefined;
  const bIsNil = b === null || b === undefined;
  if (aIsNil && bIsNil) return 0;
  if (aIsNil) return 1;
  if (bIsNil) return -1;

  const aNum = typeof a === "number" ? a : Number(a);
  const bNum = typeof b === "number" ? b : Number(b);
  if (!Number.isNaN(aNum) && !Number.isNaN(bNum) && String(a).trim() !== "" && String(b).trim() !== "") {
    return aNum - bNum;
  }
  return String(a).localeCompare(String(b), undefined, { sensitivity: "base" });
}

/**
 * Renders the capped result set the backend returned (routes_query.py
 * caps at settings.max_rows). Sorting and CSV export are both purely
 * client-side operations over those same already-fetched rows - there is
 * no server-side sort or paging endpoint, so "sorted" means "sorted
 * among the rows you already have," not "sorted across the full,
 * uncapped result."
 */
export function ResultsTable({ question, columns, rows, rowCount, truncated }: ResultsTableProps) {
  const [sortColumn, setSortColumn] = useState<string | null>(null);
  const [sortDirection, setSortDirection] = useState<SortDirection>(null);

  const sortedRows = useMemo(() => {
    if (!sortColumn || !sortDirection) return rows;
    const withIndex = rows.map((row, index) => ({ row, index }));
    withIndex.sort((a, b) => {
      const cmp = compareValues(a.row[sortColumn], b.row[sortColumn]);
      if (cmp !== 0) return sortDirection === "asc" ? cmp : -cmp;
      return a.index - b.index; // stable: preserve original order on ties
    });
    return withIndex.map((entry) => entry.row);
  }, [rows, sortColumn, sortDirection]);

  function handleSort(column: string) {
    if (sortColumn !== column) {
      setSortColumn(column);
      setSortDirection("asc");
      return;
    }
    setSortDirection((current) =>
      current === "asc" ? "desc" : current === "desc" ? null : "asc",
    );
    if (sortDirection === "desc") setSortColumn(null);
  }

  return (
    <section className={styles.section}>
      <div className={styles.header}>
        <h2 className={styles.heading}>Results</h2>
        <div className={styles.meta}>
          {truncated && <span className={`${styles.badge} ${styles.badgeWarning}`}>TRUNCATED</span>}
          <span>
            {rowCount} row{rowCount === 1 ? "" : "s"}
          </span>
          <button
            type="button"
            className={styles.exportButton}
            onClick={() => downloadCsv(question, columns, rows)}
            disabled={rows.length === 0}
          >
            <DownloadIcon width={12} height={12} />
            Export CSV
          </button>
        </div>
      </div>

      {rows.length === 0 ? (
        <div className={styles.emptyRow}>No rows returned.</div>
      ) : (
        <div className={styles.tableScroll}>
          <table className={styles.table}>
            <thead>
              <tr>
                {columns.map((column) => {
                  const isActive = sortColumn === column;
                  const ariaSort = !isActive || !sortDirection
                    ? "none"
                    : sortDirection === "asc"
                      ? "ascending"
                      : "descending";
                  return (
                    <th key={column} scope="col" aria-sort={ariaSort}>
                      <button
                        type="button"
                        className={styles.sortButton}
                        onClick={() => handleSort(column)}
                        aria-label={`Sort by ${column}`}
                      >
                        {column}
                        <SortIcon
                          width={11}
                          height={11}
                          className={isActive ? styles.sortIconActive : styles.sortIcon}
                        />
                      </button>
                    </th>
                  );
                })}
              </tr>
            </thead>
            <tbody>
              {sortedRows.map((row, rowIndex) => (
                <tr key={rowIndex}>
                  {columns.map((column) => {
                    const value = row[column];
                    const isNil = value === null || value === undefined;
                    return (
                      <td
                        key={column}
                        className={`${styles.cellMono} ${isNil ? styles.cellNull : ""}`}
                      >
                        {isNil ? "NULL" : formatCell(value)}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
