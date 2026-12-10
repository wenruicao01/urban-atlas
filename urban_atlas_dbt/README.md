# Urban Atlas dbt models

The source is `public.stg_rent_v2`, loaded and validated by the Python rental
pipeline. Development models are built in the schema selected by the
`urban_atlas_dbt` profile (currently `dbt_dev`).

- `stg_rental_data`: a view preserving the seven source fields.
- `dim_rental_area`: original area and region labels, with a stable hashed key.
- `dim_property_type`: the six concrete property layouts and their hashed keys.
- `fact_rent`: moving annual rental measures at area × layout × reporting
  quarter, linked to both dimensions.
- `mart_rent_trends`: source measures, previous-year median rent, and percentage
  change. The comparison matches exactly one calendar year earlier.

Run from the repository root:

```bash
.venv/bin/dbt debug --project-dir urban_atlas_dbt
.venv/bin/dbt build --project-dir urban_atlas_dbt
.venv/bin/dbt docs generate --project-dir urban_atlas_dbt
```

Append `--profiles-dir .local/dbt` when using a repository-local profile.
The full Excel-to-model workflow is `.venv/bin/python src/run_pipeline.py`.

The 32 data tests cover identifiers and relationships, the six-layout and
20-quarter source contract, fact grain, preservation of source values and
missing values, and year-over-year calculations.

The labelled quarters describe the year ending in each reporting quarter.
Do not sum area median rents or interpret `lease_count` as a single-quarter
count. Missing rents and unavailable annual comparisons remain `NULL`.

Read-only examples are in `analyses/rent_trends_examples.sql`. Setup,
refresh behaviour, and the current verified snapshot are documented in the
repository's main `README.md`. Actual `profiles.yml` files and credentials
must stay outside version control; `profiles.example.yml` is safe to share.
