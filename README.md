# Urban Atlas

A local data engineering project that turns Victorian rental-statistics Excel
worksheets into validated PostgreSQL data and an analytical dbt model.

The current implementation covers extraction, a repeatable staging refresh,
dimensional modelling, and year-over-year rental analysis. It runs locally;
hosting, scheduling, and a dashboard are separate future stages.

## Data and metric definitions

The local input is `data/raw/rental_jun_2026.xlsx`. It has six concrete-layout
worksheets: 1/2/3 bedroom flats and 2/3/4 bedroom houses. The aggregate
`All properties` worksheet is excluded.

- Retain the most recent 20 reporting quarters found in each worksheet.
- Keep statistical-area names exactly as supplied, including combined names
  such as `Albert Park-Middle Park-West St Kilda`. These are source statistical
  areas, not necessarily individual suburbs or a standard geographic code.
- Carry the source region down within each worksheet's regional block.
- Exclude `Group Total` rows.
- Convert blank cells and `-` to missing values; PostgreSQL stores them as
  `NULL`. Unexpected text in numeric cells fails validation.
- Use one row per `rental_area, property_type, bedrooms, quarter`.

The workbook labels the measures as moving annual statistics for the year
ending in each reporting quarter. `quarter = 2026-06-01` represents the
source label `Jun 2026`, not a June 1 observation or the start of the quarter.
`lease_count` is therefore not a single-quarter transaction count.

Area median rents cannot be added together, and an average of area medians is
not a statewide median. The trend model compares the same area and layout
exactly one calendar year earlier. Percentage change remains `NULL` when a
rent is unavailable or the prior-year denominator is zero.

## Data flow

```text
Excel -> Python validation -> public.stg_rent_v2
                                  |
                                  v
                         dbt_dev.stg_rental_data
                                  |
                 +----------------+----------------+
                 v                v                v
          dim_rental_area   dim_property_type    fact_rent
                 |                |                |
                 +----------------+----------------+
                                  v
                         mart_rent_trends
```

The development dbt schema is configured in the local profile; `dbt_dev` is
the current default.

| Relation | Grain / purpose | Current rows |
| --- | --- | ---: |
| `public.stg_rent_v2` | Validated source area × layout × reporting quarter | 17,520 |
| `dbt_dev.stg_rental_data` | View of the V2 source | 17,520 |
| `dbt_dev.dim_rental_area` | One original statistical area | 146 |
| `dbt_dev.dim_property_type` | One supported property layout | 6 |
| `dbt_dev.fact_rent` | Area × layout × reporting quarter | 17,520 |
| `dbt_dev.mart_rent_trends` | Fact data with previous-year rent and change | 17,520 |

## Local setup

The checked-in requirements reproduce the currently tested Python environment.
PostgreSQL must be running with a database called `urban_atlas`, and the
workbook must be present locally; data files are excluded from Git.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

If an existing `~/.dbt/profiles.yml` already contains `urban_atlas_dbt`, keep
using it. For a new setup, copy the credential-free example into a local,
Git-ignored profile directory:

```bash
mkdir -p .local/dbt
cp -n urban_atlas_dbt/profiles.example.yml .local/dbt/profiles.yml
.venv/bin/dbt debug --project-dir urban_atlas_dbt --profiles-dir .local/dbt
```

The example profile reads `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`,
`PGPASSWORD`, and `DBT_SCHEMA` from the environment, with local defaults.
Python uses `DATABASE_URL`, defaulting to
`postgresql+psycopg:///urban_atlas`. Configure both tools to use the same
PostgreSQL server and database. Do not commit actual profiles or credentials.

## Run the full local pipeline

From the repository root, using the existing dbt profile:

```bash
.venv/bin/python src/run_pipeline.py
```

With a repository-local profile:

```bash
.venv/bin/python src/run_pipeline.py --profiles-dir .local/dbt
```

The command checks dbt connectivity, extracts and validates the six layouts,
writes `data/processed/rent_v2.csv`, refreshes PostgreSQL, and runs
`dbt build` (models plus data tests). It stops if any step fails.

A different source workbook can be supplied with `--input`. Its worksheets
must follow the documented structure. Keep the 20-quarter production contract
when loading; the standalone extractor's `--quarters` option is for
exploration only.

Individual steps are also available:

```bash
.venv/bin/python src/ingest_rent.py
.venv/bin/python src/load_rent.py
.venv/bin/dbt build --project-dir urban_atlas_dbt
```

## Refresh safety and checks

The loader first writes a uniquely named temporary table and verifies the
counts, quarter range, layouts, areas, missing values, and business-key
uniqueness. For an existing V2 target, it validates the schema and replaces the
rows with `DELETE/INSERT` in the same transaction. This keeps the table's
identity, dependent dbt views, constraints, indexes, and grants. The V1 table
`public.stg_rent_2bed_flat` is explicitly protected.

A failed staging refresh rolls back its changes and temporary table. A
per-target transaction lock serializes concurrent loader runs. The complete
Python + dbt workflow is not one database transaction: if dbt fails after the
staging refresh, correct the reported problem and rerun `dbt build`.

```bash
.venv/bin/python -m pytest -q
.venv/bin/dbt build --project-dir urban_atlas_dbt
.venv/bin/dbt docs generate --project-dir urban_atlas_dbt
```

- 8 Python checks validate the current June 2026 dataset snapshot. Update their
  snapshot expectations deliberately when changing the source release.
- 5 loader regression checks cover initial loading, protected V1 targeting,
  repeated loading with a dependent view, failed-check rollback, and schema
  mismatch rejection. Their records live only in unique `ua_test_*` schemas,
  which are removed after each test.
- 32 dbt tests validate source contracts, keys, relationships, fact-to-source
  equality including `NULL` values, and calendar-year trend calculations.

## Current verified snapshot

Validated locally on 2026-12-10:

- 146 original statistical areas in 13 source regions.
- 6 layouts × 20 consecutive reporting quarters = 17,520 records.
- Reporting labels from September 2021 through June 2026.
- 673 `NULL` lease counts and 673 `NULL` median rents retained.
- No duplicate business keys or `Group Total` rows.
- 13 Python tests and 32 dbt tests passed.
- V1 retained its 2,920 rows and original content fingerprint.

For example, the June 2026 two-bedroom-flat median rent for
`Carlton-Parkville` is 700 versus 665 a year earlier: a 5.26% increase.
See `urban_atlas_dbt/analyses/rent_trends_examples.sql` for read-only queries.

Code and tests are versioned; raw/processed data, the virtual environment, dbt
build artifacts, logs, and credentials are excluded from Git.
