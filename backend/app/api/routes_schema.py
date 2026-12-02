"""
GET /schema — a read-only view of the connected database's structure.

Step 9 (Phase 1) adds this so the frontend's schema explorer can show real,
introspected tables, columns and relationships instead of placeholder data
- this project's own design principle (see the UI/UX reference the agent
was built against) is that nothing in the interface may show fabricated
status, metrics or structure as if it came from a live run. Every value
this endpoint returns comes straight from app.core.schema_introspector,
the exact same introspection /query already uses to build its prompt, so
what the explorer shows is guaranteed to match what the agent itself sees.

Scope and cost, stated plainly:
  - This does NOT call populate_sample_values(). Sample-value hints are
    computed per-table, scoped to whatever /query's schema selector
    narrowed the request down to; computing them for every table in the
    whole database on every schema-explorer load would run one "SELECT
    DISTINCT ... LIMIT" query per low-cardinality text column, with no
    narrowing at all. That cost is fine for /query's narrowed table list
    but not for an endpoint meant to be cheap to poll. Column types,
    nullability, primary/foreign keys - everything the explorer actually
    needs for "expand a table and see its columns" - comes from a single
    inspector pass, with no per-column queries at all.
  - No request body, no user input of any kind reaches this endpoint, so
    there is nothing here for app.core.sql_safety to validate - this
    route never builds or executes a SQL string against application data,
    only SQLAlchemy's own catalog-introspection calls (get_schema_snapshot
    uses sqlalchemy.inspect(), not a hand-built query).
  - Read-only in the same sense /query's guardrails are: nothing this
    route does can modify the connected database.

Step 9 Phase 2 (performance tuning): this route now reads schema structure
through get_schema_snapshot_cached() instead of always re-introspecting the
live database - the same cache /query's schema_introspection stage uses
(app/core/schema_cache.py), so a hit in one route is a hit in the other.
Pass `?refresh=true` to force a live re-read and overwrite the cached
entry - useful right after running a migration, without waiting out the
TTL (app.config.Settings.schema_structure_cache_ttl_seconds).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.engine import Engine

from app.core.schema_cache import SchemaStructureCache
from app.core.schema_introspector import get_schema_snapshot_cached
from app.db.connection import get_engine
from app.dependencies import get_schema_structure_cache

router = APIRouter()


class ColumnSchema(BaseModel):
    name: str
    type: str
    nullable: bool
    primary_key: bool


class ForeignKeySchema(BaseModel):
    column: str
    references_table: str
    references_column: str


class TableSchema(BaseModel):
    name: str
    columns: list[ColumnSchema]
    foreign_keys: list[ForeignKeySchema]
    primary_key_columns: list[str]


class SchemaResponse(BaseModel):
    dialect: str
    tables: list[TableSchema]


@router.get("/schema", response_model=SchemaResponse)
def get_schema(
    refresh: bool = False,
    engine: Engine = Depends(get_engine),
    cache: SchemaStructureCache = Depends(get_schema_structure_cache),
) -> SchemaResponse:
    if refresh:
        cache.invalidate(engine)
    snapshot, _was_cache_hit = get_schema_snapshot_cached(engine, cache)
    tables = [
        TableSchema(
            name=table.name,
            columns=[
                ColumnSchema(
                    name=column.name,
                    type=column.type,
                    nullable=column.nullable,
                    primary_key=column.primary_key,
                )
                for column in table.columns
            ],
            foreign_keys=[
                ForeignKeySchema(
                    column=fk.column,
                    references_table=fk.references_table,
                    references_column=fk.references_column,
                )
                for fk in table.foreign_keys
            ],
            primary_key_columns=table.primary_key_columns,
        )
        # Sorted for a stable, predictable order in the UI - SQLAlchemy's
        # inspector does not guarantee the database's own table order.
        for table in sorted(snapshot.tables.values(), key=lambda t: t.name)
    ]
    return SchemaResponse(dialect=snapshot.dialect, tables=tables)
