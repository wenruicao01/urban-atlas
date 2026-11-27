"""Transform the rental workbook into the reusable Urban Atlas V2 dataset.

The source workbook contains one wide worksheet per concrete property layout.
This module keeps the six concrete layouts, selects the latest quarters, and
emits one row per statistical area, layout, and quarter.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import pandas as pd


PROJECT_ROOT: Final = Path(__file__).resolve().parents[1]
DEFAULT_RAW_FILE: Final = PROJECT_ROOT / "data/raw/rental_jun_2026.xlsx"
DEFAULT_OUTPUT_FILE: Final = PROJECT_ROOT / "data/processed/rent_v2.csv"
DEFAULT_RECENT_QUARTERS: Final = 20

REGION_COLUMN: Final = 0
AREA_COLUMN: Final = 1
TITLE_ROW: Final = 1
QUARTER_ROW: Final = 1
METRIC_ROW: Final = 2
DATA_START_ROW: Final = 3

OUTPUT_COLUMNS: Final = [
    "rental_region",
    "rental_area",
    "property_type",
    "bedrooms",
    "quarter",
    "lease_count",
    "median_rent",
]
KEY_COLUMNS: Final = [
    "rental_area",
    "property_type",
    "bedrooms",
    "quarter",
]


@dataclass(frozen=True)
class PropertyLayout:
    sheet_name: str
    property_type: str
    bedrooms: int


PROPERTY_LAYOUTS: Final = (
    PropertyLayout("1 bedroom flat", "flat", 1),
    PropertyLayout("2 bedroom flat", "flat", 2),
    PropertyLayout("3 bedroom flat", "flat", 3),
    PropertyLayout("2 bedroom house", "house", 2),
    PropertyLayout("3 bedroom house", "house", 3),
    PropertyLayout("4 bedroom house", "house", 4),
)


def _is_missing(value: object) -> bool:
    """Return True for an empty Excel cell without coercing source labels."""
    return bool(pd.isna(value))


def _numeric_with_nulls(
    values: pd.Series,
    column_name: str,
) -> pd.Series:
    """Convert numbers while treating only documented placeholders as NULL."""
    placeholder_mask = values.map(
        lambda value: (
            _is_missing(value)
            or (
                isinstance(value, str)
                and value.strip() in {"", "-"}
            )
        )
    )
    numeric = pd.to_numeric(
        values.mask(placeholder_mask),
        errors="coerce",
    )
    invalid_mask = numeric.isna() & ~placeholder_mask
    if invalid_mask.any():
        examples = values.loc[invalid_mask].drop_duplicates().head(5).tolist()
        raise ValueError(
            f"{column_name} contains unexpected non-numeric values: "
            f"{examples}"
        )
    return numeric


def _quarter_columns(
    raw: pd.DataFrame,
    recent_quarters: int,
) -> list[tuple[pd.Timestamp, int]]:
    """Find adjacent Count/Median column pairs and select the latest quarters."""
    if recent_quarters <= 0:
        raise ValueError("recent_quarters must be greater than zero")

    discovered: list[tuple[pd.Timestamp, int]] = []
    for column in range(2, raw.shape[1] - 1):
        count_label = str(raw.iloc[METRIC_ROW, column]).strip()
        median_label = str(raw.iloc[METRIC_ROW, column + 1]).strip()
        if count_label != "Count" or median_label != "Median":
            continue

        quarter = pd.to_datetime(
            raw.iloc[QUARTER_ROW, column],
            format="%b %Y",
            errors="coerce",
        )
        if pd.notna(quarter):
            discovered.append((quarter, column))

    discovered.sort(key=lambda item: item[0])
    selected = discovered[-recent_quarters:]
    if len(selected) != recent_quarters:
        raise ValueError(
            f"Expected at least {recent_quarters} valid quarters; "
            f"found {len(discovered)}"
        )
    if len({quarter for quarter, _ in selected}) != recent_quarters:
        raise ValueError("Quarter headers are not unique")
    return selected


def transform_property_sheet(
    raw: pd.DataFrame,
    layout: PropertyLayout,
    recent_quarters: int = DEFAULT_RECENT_QUARTERS,
) -> pd.DataFrame:
    """Convert one concrete-layout worksheet from wide to long format."""
    source_title = str(raw.iloc[TITLE_ROW, 0]).strip()
    if source_title != layout.sheet_name:
        raise ValueError(
            f"Worksheet title mismatch for {layout.sheet_name!r}: "
            f"found {source_title!r}"
        )

    quarters = _quarter_columns(raw, recent_quarters)
    records: list[dict[str, object]] = []
    current_region: object | None = None

    for row_number in range(DATA_START_ROW, len(raw)):
        source_region = raw.iloc[row_number, REGION_COLUMN]
        if not _is_missing(source_region):
            current_region = source_region

        source_area = raw.iloc[row_number, AREA_COLUMN]
        if _is_missing(source_area):
            continue
        if not isinstance(source_area, str):
            raise ValueError(
                f"Non-text rental area in {layout.sheet_name!r}, "
                f"Excel row {row_number + 1}"
            )
        if not source_area.strip():
            continue
        if source_area.strip().casefold() == "group total":
            continue
        if current_region is None or _is_missing(current_region):
            raise ValueError(
                f"Missing rental region in {layout.sheet_name!r}, "
                f"Excel row {row_number + 1}"
            )

        # Keep both source labels exactly as supplied by the workbook. Stripping
        # is used only for blank/Group Total detection, never for stored values.
        for quarter, count_column in quarters:
            records.append(
                {
                    "rental_region": current_region,
                    "rental_area": source_area,
                    "property_type": layout.property_type,
                    "bedrooms": layout.bedrooms,
                    "quarter": quarter,
                    "lease_count": raw.iloc[row_number, count_column],
                    "median_rent": raw.iloc[row_number, count_column + 1],
                }
            )

    return pd.DataFrame.from_records(records, columns=OUTPUT_COLUMNS)


def validate_rent_data(
    data: pd.DataFrame,
    expected_quarters: int = DEFAULT_RECENT_QUARTERS,
) -> pd.DataFrame:
    """Normalise data types and run the reusable V2 quality checks."""
    missing_columns = set(OUTPUT_COLUMNS).difference(data.columns)
    if missing_columns:
        raise ValueError(f"Missing required columns: {sorted(missing_columns)}")

    clean = data.loc[:, OUTPUT_COLUMNS].copy()
    if clean.empty:
        raise ValueError("Rental dataset is empty")

    clean["rental_region"] = clean["rental_region"].astype("string")
    clean["rental_area"] = clean["rental_area"].astype("string")
    clean["property_type"] = clean["property_type"].astype("string")
    clean["bedrooms"] = pd.to_numeric(
        clean["bedrooms"], errors="raise"
    ).astype("Int64")
    clean["quarter"] = pd.to_datetime(
        clean["quarter"], errors="raise"
    ).dt.normalize()

    lease_count = _numeric_with_nulls(
        clean["lease_count"],
        "lease_count",
    )
    fractional_counts = lease_count.dropna().mod(1).ne(0)
    if fractional_counts.any():
        raise ValueError("lease_count contains a non-integer value")
    clean["lease_count"] = lease_count.astype("Int64")
    clean["median_rent"] = _numeric_with_nulls(
        clean["median_rent"],
        "median_rent",
    ).astype("Float64")

    text_columns = ["rental_region", "rental_area", "property_type"]
    if clean[text_columns].isna().any().any():
        raise ValueError("Required text fields contain NULL values")
    if clean[text_columns].apply(
        lambda column: column.str.strip().eq("")
    ).any().any():
        raise ValueError("Required text fields contain blank values")
    if clean["rental_area"].str.strip().str.casefold().eq("group total").any():
        raise ValueError("Group Total rows were not filtered")
    if clean[KEY_COLUMNS].isna().any().any():
        raise ValueError("Business key contains NULL values")

    duplicate_count = int(clean.duplicated(subset=KEY_COLUMNS).sum())
    if duplicate_count:
        raise ValueError(f"Found {duplicate_count} duplicate business keys")

    expected_layouts = {
        (layout.property_type, layout.bedrooms) for layout in PROPERTY_LAYOUTS
    }
    actual_layouts = set(
        clean[["property_type", "bedrooms"]].itertuples(index=False, name=None)
    )
    if actual_layouts != expected_layouts:
        raise ValueError(
            f"Property layouts do not match source contract: "
            f"{sorted(actual_layouts)}"
        )

    quarters = pd.Index(clean["quarter"].drop_duplicates().sort_values())
    if len(quarters) != expected_quarters:
        raise ValueError(
            f"Expected {expected_quarters} quarters; found {len(quarters)}"
        )
    quarter_numbers = quarters.year * 4 + quarters.quarter
    if len(quarter_numbers) > 1 and not (
        quarter_numbers[1:] - quarter_numbers[:-1] == 1
    ).all():
        raise ValueError("Selected quarters are not consecutive")

    layout_groups = clean.groupby(
        ["property_type", "bedrooms"], observed=True, sort=False
    )
    quarter_counts = layout_groups["quarter"].nunique()
    if not quarter_counts.eq(expected_quarters).all():
        raise ValueError(
            "Every property layout must contain every selected quarter"
        )

    reference_areas: set[str] | None = None
    for layout_key, layout_data in layout_groups:
        areas = set(layout_data["rental_area"].tolist())
        if reference_areas is None:
            reference_areas = areas
        elif areas != reference_areas:
            raise ValueError(
                f"Rental area coverage differs for layout {layout_key}"
            )

        rows_per_quarter = layout_data.groupby("quarter").size()
        if rows_per_quarter.nunique() != 1:
            raise ValueError(
                f"Area coverage changes by quarter for layout {layout_key}"
            )

    region_per_area = clean.groupby(
        "rental_area", observed=True
    )["rental_region"].nunique()
    if region_per_area.gt(1).any():
        raise ValueError("A rental area maps to more than one source region")
    if clean["lease_count"].dropna().lt(0).any():
        raise ValueError("lease_count contains a negative value")
    if clean["median_rent"].dropna().lt(0).any():
        raise ValueError("median_rent contains a negative value")

    return clean


def extract_rent_data(
    raw_file: Path,
    recent_quarters: int = DEFAULT_RECENT_QUARTERS,
) -> pd.DataFrame:
    """Extract, combine, and validate all six concrete property layouts."""
    if not raw_file.is_file():
        raise FileNotFoundError(f"Rental workbook not found: {raw_file}")

    with pd.ExcelFile(raw_file) as workbook:
        missing_sheets = {
            layout.sheet_name for layout in PROPERTY_LAYOUTS
        }.difference(workbook.sheet_names)
        if missing_sheets:
            raise ValueError(
                f"Workbook is missing sheets: {sorted(missing_sheets)}"
            )

        frames = []
        for layout in PROPERTY_LAYOUTS:
            raw = pd.read_excel(
                workbook,
                sheet_name=layout.sheet_name,
                header=None,
            )
            frames.append(
                transform_property_sheet(raw, layout, recent_quarters)
            )

    combined = pd.concat(frames, ignore_index=True)
    return validate_rent_data(
        combined,
        expected_quarters=recent_quarters,
    )


def print_quality_summary(data: pd.DataFrame) -> None:
    """Print a compact, operator-friendly report after checks pass."""
    print("Quality checks: PASS")
    print(f"Rows: {len(data):,}")
    print(f"Rental regions: {data['rental_region'].nunique()}")
    print(f"Rental areas: {data['rental_area'].nunique()}")
    print(
        "Property layouts: "
        f"{data.groupby(['property_type', 'bedrooms']).ngroups}"
    )
    print(
        "Quarter range: "
        f"{data['quarter'].min():%Y-%m-%d} to "
        f"{data['quarter'].max():%Y-%m-%d} "
        f"({data['quarter'].nunique()} quarters)"
    )
    print(f"NULL lease_count: {data['lease_count'].isna().sum():,}")
    print(f"NULL median_rent: {data['median_rent'].isna().sum():,}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_RAW_FILE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_FILE)
    parser.add_argument(
        "--quarters",
        type=int,
        default=DEFAULT_RECENT_QUARTERS,
        help="Number of most-recent quarters to retain (default: 20)",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    result = extract_rent_data(
        args.input,
        recent_quarters=args.quarters,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(
        args.output,
        index=False,
        date_format="%Y-%m-%d",
    )
    print_quality_summary(result)
    print(f"Saved: {args.output}")


if __name__ == "__main__":
    main()
