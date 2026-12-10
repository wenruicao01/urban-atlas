"""PostgreSQL regression checks for repeatable, atomic staging refreshes."""

import os
from uuid import uuid4

import pandas as pd
import pytest
from sqlalchemy import create_engine, inspect, text

from src import load_rent
from src.ingest_rent import PROPERTY_LAYOUTS


@pytest.fixture
def sample_data():
    records = []
    quarters = pd.date_range("2021-09-01", periods=20, freq="QS-SEP")
    for area in ["Area A-West", "Area B"]:
        for layout in PROPERTY_LAYOUTS:
            for quarter in quarters:
                records.append(
                    {
                        "rental_region": "Sample Region",
                        "rental_area": area,
                        "property_type": layout.property_type,
                        "bedrooms": layout.bedrooms,
                        "quarter": quarter,
                        "lease_count": 10,
                        "median_rent": 500.0,
                    }
                )
    records[0]["lease_count"] = None
    records[0]["median_rent"] = None
    return pd.DataFrame(records)


@pytest.fixture
def isolated_database():
    engine = create_engine(
        os.getenv("DATABASE_URL", load_rent.DEFAULT_DATABASE_URL)
    )
    schema = f"ua_test_{uuid4().hex[:12]}"
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    try:
        yield engine, schema
    finally:
        # This unique schema contains only records created by this test.
        with engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        engine.dispose()


def test_v1_target_is_protected(sample_data):
    # The guard must run before any database connection or mutation.
    with pytest.raises(ValueError, match="protected V1 table"):
        load_rent.load_rent_data(
            sample_data,
            engine=None,
            table=load_rent.V1_TABLE,
        )


def test_first_load_preserves_nulls_and_creates_constraints(
    sample_data,
    isolated_database,
):
    engine, schema = isolated_database
    stats = load_rent.load_rent_data(sample_data, engine, schema=schema)
    assert stats["row_count"] == 240
    assert stats["null_lease_count"] == stats["null_median_rent"] == 1
    with engine.connect() as connection:
        inspector = inspect(connection)
        assert inspector.get_pk_constraint(
            "stg_rent_v2", schema=schema
        )["constrained_columns"] == [
            "rental_area", "property_type", "bedrooms", "quarter"
        ]
        assert len(inspector.get_check_constraints(
            "stg_rent_v2", schema=schema
        )) == 3
        assert inspector.get_table_names(schema=schema) == ["stg_rent_v2"]


def test_reload_preserves_table_identity_and_dependent_view(
    sample_data,
    isolated_database,
):
    engine, schema = isolated_database
    target = f'"{schema}"."stg_rent_v2"'
    view = f'"{schema}"."dependent_view"'
    load_rent.load_rent_data(sample_data, engine, schema=schema)
    with engine.begin() as connection:
        connection.execute(text(f"CREATE VIEW {view} AS SELECT * FROM {target}"))
        before_oid = connection.execute(
            text("SELECT to_regclass(:target)::oid"), {"target": target}
        ).scalar_one()

    changed = sample_data.copy()
    changed["median_rent"] = changed["median_rent"] + 25
    load_rent.load_rent_data(changed, engine, schema=schema)
    # A second repeat also exercises the same-data idempotent path.
    load_rent.load_rent_data(changed, engine, schema=schema)
    with engine.connect() as connection:
        assert connection.execute(
            text("SELECT to_regclass(:target)::oid"), {"target": target}
        ).scalar_one() == before_oid
        assert connection.execute(
            text(f"SELECT COUNT(*) FROM {view}")
        ).scalar_one() == len(changed)
        assert connection.execute(
            text(f"SELECT MIN(median_rent) FROM {view}")
        ).scalar_one() == 525
        assert inspect(connection).get_table_names(schema=schema) == ["stg_rent_v2"]


def test_failed_post_load_check_rolls_back_refresh(
    sample_data,
    isolated_database,
    monkeypatch,
):
    engine, schema = isolated_database
    target = f'"{schema}"."stg_rent_v2"'
    load_rent.load_rent_data(sample_data, engine, schema=schema)
    original_verify = load_rent._verify_table

    def fail_after_insert(connection, qualified_table, expected_data):
        result = original_verify(connection, qualified_table, expected_data)
        if qualified_table == target:
            raise ValueError("Forced post-load verification failure")
        return result

    monkeypatch.setattr(load_rent, "_verify_table", fail_after_insert)
    changed = sample_data.copy()
    changed["median_rent"] = changed["median_rent"] + 25
    with pytest.raises(ValueError, match="Forced post-load"):
        load_rent.load_rent_data(changed, engine, schema=schema)
    with engine.connect() as connection:
        assert connection.execute(
            text(f"SELECT MIN(median_rent) FROM {target}")
        ).scalar_one() == 500
        assert connection.execute(
            text(f"SELECT COUNT(*) FROM {target}")
        ).scalar_one() == len(sample_data)
        assert inspect(connection).get_table_names(schema=schema) == ["stg_rent_v2"]


def test_incompatible_target_is_not_modified(sample_data, isolated_database):
    engine, schema = isolated_database
    target = f'"{schema}"."stg_rent_v2"'
    with engine.begin() as connection:
        connection.execute(text(f"CREATE TABLE {target} (original_value integer)"))
        connection.execute(text(f"INSERT INTO {target} VALUES (42)"))
    with pytest.raises(ValueError, match="incompatible schema"):
        load_rent.load_rent_data(sample_data, engine, schema=schema)
    with engine.connect() as connection:
        assert connection.execute(
            text(f"SELECT original_value FROM {target}")
        ).scalar_one() == 42
        assert inspect(connection).get_table_names(schema=schema) == ["stg_rent_v2"]
