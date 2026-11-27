
import pandas as pd
import pytest
from sqlalchemy import create_engine

DATABASE_URL = "postgresql+psycopg:///urban_atlas"

@pytest.fixture(scope="module")
def rental_data():
    engine = create_engine(DATABASE_URL)
    try:
        return pd.read_sql(
            "SELECT * FROM public.stg_rent_v2",
            engine
        )
    finally:
        engine.dispose()


def test_total_records(rental_data):
    assert len(rental_data) == 17520


def test_six_property_categories(rental_data):
    actual = set(
        zip(
            rental_data["property_type"],
            rental_data["bedrooms"]
        )
    )

    expected = {
        ("flat", 1),
        ("flat", 2),
        ("flat", 3),
        ("house", 2),
        ("house", 3),
        ("house", 4),
    }

    assert actual == expected


def test_twenty_quarters(rental_data):
    for _, group in rental_data.groupby(
        ["property_type", "bedrooms"]
    ):
        assert group["quarter"].nunique() == 20


def test_no_duplicate_keys(rental_data):
    keys = [
        "rental_area",
        "property_type",
        "bedrooms",
        "quarter"
    ]

    assert not rental_data.duplicated(
        subset=keys
    ).any()


def test_no_group_totals(rental_data):
    areas = (
        rental_data["rental_area"]
        .astype(str)
        .str.strip()
        .str.casefold()
    )

    assert not areas.eq("group total").any()


def test_missing_rents_preserved(rental_data):
    assert rental_data["median_rent"].isna().sum() == 673


def test_valid_rent_values(rental_data):
    valid = rental_data["median_rent"].dropna()

    assert not valid.empty
    assert (valid > 0).all()


def test_quarter_range(rental_data):
    dates = pd.to_datetime(rental_data["quarter"])

    assert dates.min() == pd.Timestamp("2021-09-01")
    assert dates.max() == pd.Timestamp("2026-06-01")

