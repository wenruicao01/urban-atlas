"""Validate and transactionally refresh the Urban Atlas V2 staging table."""

from __future__ import annotations

import argparse
import os
import re
from pathlib import Path
from typing import Final
from uuid import uuid4

import pandas as pd
from sqlalchemy import (
    BigInteger,
    Date,
    Integer,
    Numeric,
    Text,
    create_engine,
    inspect,
    text,
)
from sqlalchemy.engine import Connection, Engine

if __package__:
    from .ingest_rent import (
        DEFAULT_OUTPUT_FILE,
        DEFAULT_RECENT_QUARTERS,
        validate_rent_data,
    )
else:
    from ingest_rent import (
        DEFAULT_OUTPUT_FILE,
        DEFAULT_RECENT_QUARTERS,
        validate_rent_data,
    )


DEFAULT_DATABASE_URL: Final = "postgresql+psycopg:///urban_atlas"
DEFAULT_SCHEMA: Final = "public"
DEFAULT_TABLE: Final = "stg_rent_v2"
V1_TABLE: Final = "stg_rent_2bed_flat"
IDENTIFIER_PATTERN: Final = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,39}$")

SQL_TYPES: Final = {
    "rental_region": Text(),
    "rental_area": Text(),
    "property_type": Text(),
    "bedrooms": Integer(),
    "quarter": Date(),
    "lease_count": BigInteger(),
    "median_rent": Numeric(10, 2),
}


def _validate_identifier(value: str, label: str) -> str:
    if not IDENTIFIER_PATTERN.fullmatch(value):
        raise ValueError(f"Invalid PostgreSQL {label}: {value!r}")
    return value


def _qualified_table(schema: str, table: str) -> str:
    return f'"{schema}"."{table}"'


def read_processed_data(csv_file: Path) -> pd.DataFrame:
    if not csv_file.is_file():
        raise FileNotFoundError(
            f"Processed V2 file not found: {csv_file}. "
            "Run ingest_rent.py first."
        )
    data = pd.read_csv(csv_file)
    return validate_rent_data(
        data,
        expected_quarters=DEFAULT_RECENT_QUARTERS,
    )


def _verify_table(
    connection: Connection,
    qualified_table: str,
    expected_data: pd.DataFrame,
) -> dict[str, object]:
    stats = connection.execute(
        text(
            f"""
            SELECT
                COUNT(*) AS row_count,
                COUNT(DISTINCT quarter) AS quarter_count,
                COUNT(DISTINCT rental_area) AS area_count,
                COUNT(DISTINCT rental_region) AS region_count,
                COUNT(DISTINCT (property_type, bedrooms)) AS layout_count,
                MIN(quarter) AS min_quarter,
                MAX(quarter) AS max_quarter,
                COUNT(*) FILTER (
                    WHERE lease_count IS NULL
                ) AS null_lease_count,
                COUNT(*) FILTER (
                    WHERE median_rent IS NULL
                ) AS null_median_rent,
                COUNT(*) FILTER (
                    WHERE LOWER(BTRIM(rental_area)) = 'group total'
                ) AS group_total_count,
                COUNT(*) - COUNT(DISTINCT (
                    rental_area,
                    property_type,
                    bedrooms,
                    quarter
                )) AS duplicate_count
            FROM {qualified_table}
            """
        )
    ).mappings().one()

    result = dict(stats)
    expected_stats = {
        "row_count": len(expected_data),
        "quarter_count": DEFAULT_RECENT_QUARTERS,
        "area_count": expected_data["rental_area"].nunique(),
        "region_count": expected_data["rental_region"].nunique(),
        "layout_count": len(
            expected_data[["property_type", "bedrooms"]].drop_duplicates()
        ),
        "min_quarter": expected_data["quarter"].min(),
        "max_quarter": expected_data["quarter"].max(),
        "null_lease_count": int(expected_data["lease_count"].isna().sum()),
        "null_median_rent": int(expected_data["median_rent"].isna().sum()),
    }
    for name, expected in expected_stats.items():
        if result[name] != expected:
            raise ValueError(
                f"PostgreSQL {name} mismatch: expected {expected}, "
                f"found {result[name]}"
            )
    if result["group_total_count"] != 0:
        raise ValueError("PostgreSQL table contains Group Total rows")
    if result["duplicate_count"] != 0:
        raise ValueError(
            "PostgreSQL table contains duplicate business keys"
        )
    return result


def _validate_existing_table(
    connection: Connection,
    schema: str,
    table: str,
) -> None:
    """Reject schema drift before updating any existing rows."""
    columns = inspect(connection).get_columns(table, schema=schema)
    actual_types = {
        column["name"]: column["type"].compile(dialect=connection.dialect)
        for column in columns
    }
    expected_types = {
        name: data_type.compile(dialect=connection.dialect)
        for name, data_type in SQL_TYPES.items()
    }
    if actual_types != expected_types:
        raise ValueError(
            f"Existing table {schema}.{table} has an incompatible schema; "
            "refresh cancelled before modifying data"
        )


def load_rent_data(
    data: pd.DataFrame,
    engine: Engine,
    schema: str = DEFAULT_SCHEMA,
    table: str = DEFAULT_TABLE,
) -> dict[str, object]:
    """Refresh atomically while preserving the identity of an existing table.

    dbt views depend on that table identity. DELETE/INSERT keeps those views,
    grants, indexes, and constraints intact; a failure rolls back the refresh.
    """
    schema = _validate_identifier(schema, "schema")
    table = _validate_identifier(table, "table")
    if table == V1_TABLE:
        raise ValueError(
            f"Refusing to replace protected V1 table {V1_TABLE!r}"
        )

    clean = validate_rent_data(
        data,
        expected_quarters=DEFAULT_RECENT_QUARTERS,
    )
    clean = clean.copy()
    clean["quarter"] = clean["quarter"].dt.date

    temporary_table = _validate_identifier(
        f"_load_{table}_{uuid4().hex[:8]}",
        "temporary table",
    )
    temporary_qualified = _qualified_table(schema, temporary_table)
    target_qualified = _qualified_table(schema, table)
    primary_key_name = _validate_identifier(
        f"pk_{table}",
        "constraint",
    )
    index_name = _validate_identifier(
        f"idx_{table}_quarter_layout",
        "index",
    )
    value_check_name = _validate_identifier(
        f"ck_{table}_nonnegative",
        "constraint",
    )
    layout_check_name = _validate_identifier(
        f"ck_{table}_layout",
        "constraint",
    )
    area_check_name = _validate_identifier(
        f"ck_{table}_area",
        "constraint",
    )

    # All writes and post-load checks share one transaction. A per-target lock
    # also prevents overlapping runs from creating or refreshing the same table.
    with engine.begin() as connection:
        connection.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:target, 0))"),
            {"target": f"{schema}.{table}"},
        )
        clean.to_sql(
            temporary_table,
            con=connection,
            schema=schema,
            if_exists="fail",
            index=False,
            dtype=SQL_TYPES,
            method="multi",
            chunksize=1_000,
        )
        _verify_table(
            connection,
            temporary_qualified,
            expected_data=clean,
        )

        relation_kind = connection.execute(
            text(
                "SELECT c.relkind FROM pg_class c "
                "JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname = :schema AND c.relname = :table"
            ),
            {"schema": schema, "table": table},
        ).scalar()
        if relation_kind is not None:
            if relation_kind != "r":
                raise ValueError(f"Target {schema}.{table} is not a regular table")
            connection.execute(
                text(f"LOCK TABLE {target_qualified} IN SHARE ROW EXCLUSIVE MODE")
            )
            _validate_existing_table(connection, schema, table)
            column_list = ", ".join(f'"{name}"' for name in SQL_TYPES)
            connection.execute(text(f"DELETE FROM {target_qualified}"))
            connection.execute(
                text(
                    f"INSERT INTO {target_qualified} ({column_list}) "
                    f"SELECT {column_list} FROM {temporary_qualified}"
                )
            )
            stats = _verify_table(
                connection,
                target_qualified,
                expected_data=clean,
            )
            connection.execute(text(f"DROP TABLE {temporary_qualified}"))
            return stats

        connection.execute(
            text(
                f'ALTER TABLE {temporary_qualified} '
                f'RENAME TO "{table}"'
            )
        )
        connection.execute(
            text(
                f'ALTER TABLE {target_qualified} '
                f'ADD CONSTRAINT "{primary_key_name}" '
                'PRIMARY KEY ('
                '"rental_area", '
                '"property_type", '
                '"bedrooms", '
                '"quarter"'
                ')'
            )
        )
        connection.execute(
            text(
                f"ALTER TABLE {target_qualified} "
                'ALTER COLUMN "rental_region" SET NOT NULL'
            )
        )
        connection.execute(
            text(
                f'ALTER TABLE {target_qualified} '
                f'ADD CONSTRAINT "{value_check_name}" '
                "CHECK ("
                "(lease_count IS NULL OR lease_count >= 0) AND "
                "(median_rent IS NULL OR median_rent >= 0)"
                ")"
            )
        )
        connection.execute(
            text(
                f'ALTER TABLE {target_qualified} '
                f'ADD CONSTRAINT "{layout_check_name}" '
                "CHECK ("
                "(property_type = 'flat' AND bedrooms IN (1, 2, 3)) OR "
                "(property_type = 'house' AND bedrooms IN (2, 3, 4))"
                ")"
            )
        )
        connection.execute(
            text(
                f'ALTER TABLE {target_qualified} '
                f'ADD CONSTRAINT "{area_check_name}" '
                "CHECK (LOWER(BTRIM(rental_area)) <> 'group total')"
            )
        )
        connection.execute(
            text(
                f'CREATE INDEX "{index_name}" '
                f"ON {target_qualified} "
                '("quarter", "property_type", "bedrooms")'
            )
        )
        return _verify_table(
            connection,
            target_qualified,
            expected_data=clean,
        )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input",
        type=Path,
        default=DEFAULT_OUTPUT_FILE,
    )
    parser.add_argument(
        "--database-url",
        default=os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL),
        help="SQLAlchemy PostgreSQL URL (or set DATABASE_URL)",
    )
    parser.add_argument("--schema", default=DEFAULT_SCHEMA)
    parser.add_argument("--table", default=DEFAULT_TABLE)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    data = read_processed_data(args.input)
    engine = create_engine(args.database_url)
    try:
        stats = load_rent_data(
            data,
            engine,
            schema=args.schema,
            table=args.table,
        )
    finally:
        engine.dispose()

    print("PostgreSQL quality checks: PASS")
    print(f"Loaded table: {args.schema}.{args.table}")
    print(f"Rows: {stats['row_count']:,}")
    print(
        f"Quarter range: {stats['min_quarter']} to "
        f"{stats['max_quarter']} "
        f"({stats['quarter_count']} quarters)"
    )
    print(f"NULL lease_count: {stats['null_lease_count']:,}")
    print(f"NULL median_rent: {stats['null_median_rent']:,}")


if __name__ == "__main__":
    main()
