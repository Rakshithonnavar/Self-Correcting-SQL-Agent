import { useMemo, useState } from "react";
import type { TableSchema } from "../../api/types";
import { ChevronRightIcon, DatabaseIcon, KeyIcon, LinkIcon } from "../icons/Icons";
import styles from "./SchemaExplorer.module.css";

interface SchemaExplorerProps {
  tables: TableSchema[];
}

/**
 * A compact, real database explorer (doc section 5) driven entirely by
 * GET /schema's response — every table, column, type, and foreign key
 * shown here is what app.core.schema_introspector actually found via
 * SQLAlchemy's inspector, the same introspection /query uses to build
 * its own prompt. Search/filter is client-side (the whole schema is
 * already in memory from one cheap request), and expand/collapse is
 * local UI state, not a further network call.
 */
export function SchemaExplorer({ tables }: SchemaExplorerProps) {
  const [filter, setFilter] = useState("");
  const [expanded, setExpanded] = useState<Set<string>>(new Set());

  const filteredTables = useMemo(() => {
    const query = filter.trim().toLowerCase();
    if (!query) return tables;
    return tables.filter((table) => table.name.toLowerCase().includes(query));
  }, [tables, filter]);

  function toggle(tableName: string) {
    setExpanded((current) => {
      const next = new Set(current);
      if (next.has(tableName)) {
        next.delete(tableName);
      } else {
        next.add(tableName);
      }
      return next;
    });
  }

  return (
    <section className={styles.section}>
      <div className={styles.headerRow}>
        <DatabaseIcon width={15} height={15} className={styles.icon} />
        <h2 className={styles.heading}>Connected schema</h2>
      </div>
      <p className={styles.subtext}>
        {tables.length} table{tables.length === 1 ? "" : "s"} detected via introspection
      </p>

      {tables.length > 5 && (
        <input
          type="search"
          value={filter}
          onChange={(event) => setFilter(event.target.value)}
          placeholder="Filter tables…"
          aria-label="Filter tables"
          className={styles.searchInput}
        />
      )}

      <div className={styles.list}>
        {filteredTables.length === 0 && (
          <p className={styles.emptyMessage}>No tables match “{filter}”.</p>
        )}
        {filteredTables.map((table) => {
          const isOpen = expanded.has(table.name);
          const foreignKeyColumns = new Set(table.foreign_keys.map((fk) => fk.column));
          const foreignKeyByColumn = new Map(table.foreign_keys.map((fk) => [fk.column, fk]));

          return (
            <div className={styles.tableRow} key={table.name}>
              <button
                type="button"
                className={`${styles.tableButton} ${isOpen ? styles.tableButtonSelected : ""}`}
                onClick={() => toggle(table.name)}
                aria-expanded={isOpen}
              >
                <ChevronRightIcon
                  width={12}
                  height={12}
                  className={`${styles.chevron} ${isOpen ? styles.chevronOpen : ""}`}
                />
                <span className={styles.tableName}>{table.name}</span>
                <span className={styles.columnCount}>{table.columns.length} cols</span>
              </button>

              {isOpen && (
                <div className={styles.columnList}>
                  {table.columns.map((column) => {
                    const isForeignKey = foreignKeyColumns.has(column.name);
                    const reference = foreignKeyByColumn.get(column.name);
                    return (
                      <div className={styles.columnItem} key={column.name}>
                        {column.primary_key && (
                          <span
                            className={`${styles.keyBadge} ${styles.pkBadge}`}
                            title="Primary key"
                            aria-label="Primary key"
                            tabIndex={0}
                          >
                            <KeyIcon width={11} height={11} />
                          </span>
                        )}
                        {isForeignKey && (
                          <span
                            className={`${styles.keyBadge} ${styles.fkBadge}`}
                            title={
                              reference
                                ? `References ${reference.references_table}.${reference.references_column}`
                                : "Foreign key"
                            }
                            aria-label={
                              reference
                                ? `Foreign key, references ${reference.references_table}.${reference.references_column}`
                                : "Foreign key"
                            }
                            tabIndex={0}
                          >
                            <LinkIcon width={11} height={11} />
                          </span>
                        )}
                        <span className={styles.columnName}>{column.name}</span>
                        <span className={styles.columnType}>
                          {column.type}
                          {column.nullable ? "" : " · not null"}
                        </span>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </section>
  );
}
