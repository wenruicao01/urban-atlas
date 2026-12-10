"""Run the local rental extraction, PostgreSQL refresh, and dbt build."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

from sqlalchemy import create_engine

if __package__:
    from .ingest_rent import (
        DEFAULT_OUTPUT_FILE,
        DEFAULT_RAW_FILE,
        PROJECT_ROOT,
        extract_rent_data,
        print_quality_summary,
    )
    from .load_rent import DEFAULT_DATABASE_URL, load_rent_data
else:
    from ingest_rent import (
        DEFAULT_OUTPUT_FILE,
        DEFAULT_RAW_FILE,
        PROJECT_ROOT,
        extract_rent_data,
        print_quality_summary,
    )
    from load_rent import DEFAULT_DATABASE_URL, load_rent_data


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_RAW_FILE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_FILE)
    parser.add_argument("--profiles-dir", type=Path)
    parser.add_argument("--target", default="dev")
    args = parser.parse_args()

    dbt_binary = Path(sys.executable).with_name("dbt")
    if not dbt_binary.is_file():
        raise SystemExit(
            "dbt was not found in this Python environment. "
            "Install requirements.txt, then rerun."
        )
    dbt_options = [
        "--project-dir", str(PROJECT_ROOT / "urban_atlas_dbt"),
        "--target", args.target,
        "--no-send-anonymous-usage-stats",
        "--no-use-colors",
    ]
    if args.profiles_dir:
        dbt_options.extend(["--profiles-dir", str(args.profiles_dir.resolve())])

    # Check the configured dbt connection before changing staging data.
    print("Checking dbt and PostgreSQL connection...", flush=True)
    subprocess.run(
        [str(dbt_binary), "debug", *dbt_options],
        cwd=PROJECT_ROOT,
        check=True,
    )
    print("Extracting and validating the six rental layouts...", flush=True)
    data = extract_rent_data(args.input)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    data.to_csv(args.output, index=False, date_format="%Y-%m-%d")
    print_quality_summary(data)

    print("Refreshing public.stg_rent_v2...", flush=True)
    engine = create_engine(os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL))
    try:
        stats = load_rent_data(data, engine)
    finally:
        engine.dispose()
    print(f"PostgreSQL refresh verified: {stats['row_count']:,} rows", flush=True)

    print("Building and testing the dbt models...", flush=True)
    subprocess.run(
        [str(dbt_binary), "build", *dbt_options],
        cwd=PROJECT_ROOT,
        check=True,
    )
    print("Urban Atlas local pipeline completed successfully.", flush=True)


if __name__ == "__main__":
    main()
