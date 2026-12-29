import os
from pathlib import Path
from typing import Any

from sqlalchemy import Integer, and_, create_engine, func, inspect, select, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.schema import Table

from backend.app import models as _models
from backend.app.config import BASE_DIR
from backend.app.database import Base, normalize_database_url


DEFAULT_SOURCE_DATABASE_PATH = next(
    (
        candidate
        for candidate in (BASE_DIR / "qmedai.db", BASE_DIR.parent / "qmedai.db")
        if candidate.exists()
    ),
    BASE_DIR / "qmedai.db",
)
SOURCE_DATABASE_URL = os.getenv(
    "SOURCE_DATABASE_URL",
    f"sqlite:///{DEFAULT_SOURCE_DATABASE_PATH.as_posix()}",
)


def _unique_keys(table: Table) -> list[tuple[Any, ...]]:
    keys = [tuple(table.primary_key.columns)]
    keys.extend(
        tuple(constraint.columns)
        for constraint in table.constraints
        if constraint.__class__.__name__ == "UniqueConstraint"
    )
    keys.extend(
        tuple(index.columns)
        for index in table.indexes
        if index.unique and not index.dialect_options.get("postgresql", {}).get("where")
    )
    return list(dict.fromkeys(keys))


def _unreferenced_integer_primary_key(table: Table) -> str | None:
    primary_key = list(table.primary_key.columns)
    if len(primary_key) != 1 or not isinstance(primary_key[0].type, Integer):
        return None

    column = primary_key[0]
    for candidate in Base.metadata.tables.values():
        if any(foreign_key.column is column for foreign_key in candidate.foreign_keys):
            return None
    return column.name


def _find_matching_row(
    connection: Connection,
    table: Table,
    row: dict[str, Any],
    unique_key: tuple[Any, ...],
) -> dict[str, Any] | None:
    if any(row[column.name] is None for column in unique_key):
        return None
    conditions = [column == row[column.name] for column in unique_key]
    result = connection.execute(select(table).where(and_(*conditions))).mappings().first()
    return dict(result) if result is not None else None


def _rows_are_equivalent(
    table: Table,
    source_row: dict[str, Any],
    target_row: dict[str, Any],
    matched_key: tuple[Any, ...],
) -> bool:
    ignored_columns = set()
    generated_key = _unreferenced_integer_primary_key(table)
    if generated_key and generated_key not in {column.name for column in matched_key}:
        ignored_columns.add(generated_key)

    return all(
        source_row[column.name] == target_row[column.name]
        for column in table.columns
        if column.name not in ignored_columns
    )


def _set_integer_sequences(connection: Connection, engine: Engine) -> None:
    if engine.dialect.name != "postgresql":
        return

    for table in Base.metadata.sorted_tables:
        generated_key = _unreferenced_integer_primary_key(table)
        if not generated_key:
            continue
        column = table.c[generated_key]
        sequence_name = connection.execute(
            text("SELECT pg_get_serial_sequence(:table_name, :column_name)"),
            {"table_name": table.name, "column_name": generated_key},
        ).scalar_one_or_none()
        maximum = connection.execute(select(func.max(column))).scalar_one_or_none()
        if sequence_name and maximum is not None:
            connection.execute(
                select(func.setval(sequence_name, maximum, True))
            )


def migrate(source_url: str, target_url: str) -> dict[str, tuple[int, int]]:
    source_engine = create_engine(
        source_url,
        connect_args={"check_same_thread": False} if source_url.startswith("sqlite") else {},
    )
    target_engine = create_engine(target_url)
    try:
        source_tables = set(inspect(source_engine).get_table_names())
        if not source_tables:
            raise RuntimeError("The source database has no tables.")

        Base.metadata.create_all(bind=target_engine)
        summary: dict[str, tuple[int, int]] = {}
        with source_engine.connect() as source, target_engine.begin() as target:
            for table in Base.metadata.sorted_tables:
                if table.name not in source_tables:
                    continue

                inserted = 0
                skipped = 0
                for source_record in source.execute(select(table)).mappings():
                    row = dict(source_record)
                    matches = []
                    for unique_key in _unique_keys(table):
                        existing = _find_matching_row(target, table, row, unique_key)
                        if existing is not None:
                            matches.append((unique_key, existing))

                    if matches:
                        first_key, first_row = matches[0]
                        if any(existing != first_row for _, existing in matches[1:]):
                            raise RuntimeError(
                                f"Conflicting destination records found in table '{table.name}'. "
                                "No migration data was committed."
                            )
                        if not _rows_are_equivalent(table, row, first_row, first_key):
                            raise RuntimeError(
                                f"Different records share a key in table '{table.name}'. "
                                "No migration data was committed."
                            )
                        skipped += 1
                        continue

                    target.execute(table.insert().values(**row))
                    inserted += 1

                summary[table.name] = (inserted, skipped)

            _set_integer_sequences(target, target_engine)
        return summary
    finally:
        source_engine.dispose()
        target_engine.dispose()


def main() -> None:
    target_url = os.getenv("SUPABASE_DATABASE_URL") or os.getenv("DATABASE_URL")
    if not target_url:
        raise RuntimeError(
            "Set SUPABASE_DATABASE_URL or DATABASE_URL to your Supabase PostgreSQL connection string "
            "before running this migration."
        )
    target_url = normalize_database_url(target_url)
    if not target_url.startswith("postgresql+psycopg2://"):
        raise RuntimeError("The migration target must be a PostgreSQL database.")

    if not DEFAULT_SOURCE_DATABASE_PATH.exists() and not os.getenv("SOURCE_DATABASE_URL"):
        raise FileNotFoundError(
            f"SQLite source database not found: {DEFAULT_SOURCE_DATABASE_PATH}"
        )

    summary = migrate(SOURCE_DATABASE_URL, target_url)
    total_inserted = sum(inserted for inserted, _ in summary.values())
    total_skipped = sum(skipped for _, skipped in summary.values())
    print(f"Migration completed: {total_inserted} rows added, {total_skipped} exact duplicates skipped.")
    for table_name, (inserted, skipped) in summary.items():
        if inserted or skipped:
            print(f"{table_name}: {inserted} added, {skipped} skipped")


if __name__ == "__main__":
    main()
