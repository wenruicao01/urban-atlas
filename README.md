# Urban Atlas

Urban Atlas turns Victorian government rental statistics into an interactive
dashboard for comparing rents, exploring neighbourhoods and planning commutes.
The Python pipeline validates the source workbook, loads it into PostgreSQL,
and builds the analytical models and data tests with dbt.

**146 rental areas · 6 property types · 20 reporting quarters · 17,520 records**

![Urban Atlas dashboard showing the Clayton rental profile and quarter filters](docs/images/urban-atlas-dashboard.jpg)

- **Rent analysis** compares median weekly rents, annual changes and new lease
  counts, with charts and CSV export.
- **Neighbourhood map** uses 219 sourced reference points to show nearby public
  transport, shops and attractions. Selecting a rental area updates the map.
- **Commute planning** offers public transport and walking links to Google Maps
  and a handoff to the PTV Journey Planner.

[Local setup](#local-setup) · [Dashboard](#local-rental-dashboard) ·
[dbt Docs](#dbt-documentation) · [Sharing and hosting](#sharing-and-hosting)

## Data and metric definitions

The input is the June 2026 **Moving Annual Rents by Suburb and Town** workbook
from Homes Victoria, published under CC BY 4.0. Save the workbook as
`data/raw/rental_jun_2026.xlsx`. The pipeline reads six worksheets covering
1-, 2- and 3-bedroom flats and 2-, 3- and 4-bedroom houses.
[Download the source workbook from DataVic](https://discover.data.vic.gov.au/en_AU/dataset/rental-report-quarterly-moving-annual-rents-by-suburb-and-town/resource/9f44fe4e-e1cf-4b1f-ad21-1933ef93df32).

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

The checked-in requirements were tested with Python 3.13. PostgreSQL must be
running with a database called `urban_atlas`, and the
workbook must be present locally. To set up a new database, run
`createdb urban_atlas` with a PostgreSQL user that can create databases.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

Create `data/raw/` and place the downloaded workbook there using the filename
above. If an existing `~/.dbt/profiles.yml` already contains `urban_atlas_dbt`, keep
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
- 12 dashboard checks validate warehouse-value preservation, read-only access,
  static-asset isolation, error handling, schema identifiers, local startup,
  and the database-independent commute and geography endpoints.
- 12 commute cases validate documented Google Maps parameters, current-departure
  behavior, explicit PTV handoff, compound area labels, custom places, and
  invalid input handling.
- 23 offline map cases validate categories, bounds, straight-line distances,
  cache reuse, partial failures, and invalid provider responses.
- 10 geography cases validate complete area coverage, compound-area references,
  known aliases and rejection of invalid registry data.

## dbt documentation

After running the pipeline, generate and serve the project documentation:

```bash
.venv/bin/dbt docs generate --project-dir urban_atlas_dbt
.venv/bin/dbt docs serve --project-dir urban_atlas_dbt --host 127.0.0.1 --port 8080
```

Append `--profiles-dir .local/dbt` to both commands if you use a project-local
profile. Open `http://127.0.0.1:8080` and select **View Lineage Graph** to see
how the staging model, dimensions and fact table feed `mart_rent_trends`.
The model pages include column definitions, SQL and tests.

## Local rental dashboard

After the data pipeline has completed, start the dashboard from the repository
root:

```bash
.venv/bin/python src/dashboard.py
```

Open `http://127.0.0.1:8501` in a browser. Stop the server with Control+C.
It uses the existing Python environment and local CSS/JavaScript assets;
no frontend package installation or external chart service is required.

The dashboard uses Australian English and reads `dbt_dev.mart_rent_trends`
using read-only PostgreSQL transactions. It listens on the local address and
serves the dashboard assets and read-only API endpoints.

- Filter by source region, original statistical area, layout, and quarter.
- Review median rent, calendar-year percentage change, moving annual lease
  count, and the selected area's rent rank.
- Compare 5-year or 3-year history against last year's same-period rent.
- Search, sort, and page through comparable areas. Equal rents share the same
  rent rank; missing rents are excluded from the ranking denominator.
- Export all matching table rows as CSV, including rows beyond the current
  page. Missing values remain empty fields.
- Refresh to read a new database snapshot after rerunning the pipeline.

The dashboard keeps missing values distinct from zero: unpublished rents are
labelled in the interface and charts break at missing observations. Ranking
and coverage respect the selected region, layout, and quarter. The historical
chart ends at the selected report quarter. Filter choices are retained in the
browser URL.

## Sharing and hosting

The dashboard deploys to Vercel's free Hobby plan (no credit card): import
this repository in Vercel and deploy — `vercel.json` serves `dashboard/` as
static files and runs the Python endpoints under `api/` as serverless
functions in the Sydney region. The functions reuse the local server's
routing (`src/vercel_handler.py`) and read the checked-in quarterly snapshot
`data/processed/rent_v2.csv`, so no hosted database is needed. Runtime
dependencies come from `pyproject.toml`/`uv.lock` (just `requests`); the
local pipeline keeps using `requirements.txt`. After updating the data
locally, commit the refreshed snapshot and Vercel redeploys automatically.

A Render deployment is also configured (`render.yaml`): a free Python web
service serving the same CSV snapshot (`URBAN_ATLAS_DATA_SOURCE=csv`), or
point `DATABASE_URL` at a hosted PostgreSQL with the pipeline's rent model
instead. Note Render's free service sleeps after 15 minutes without traffic.

For a short local demo, keep the dashboard running and run the following in a
second terminal on a Mac with Homebrew:

```bash
brew install cloudflared
cloudflared tunnel --url http://127.0.0.1:8501
```

Share the HTTPS `trycloudflare.com` address printed by the tunnel. Anyone with
the link can open the dashboard while the Mac, dashboard and tunnel are online.
[Cloudflare Quick Tunnels](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/) ·
[Photon demo usage](https://github.com/komoot/photon#demo-server).

## Nearby transport, groceries, and landmarks

The interactive map shows rail stations, bus stops, tram stops, Coles,
Woolworths, ALDI, other supermarkets, food shops, and cultural/tourist places.
The cultural layer also includes mapped libraries, arts centres, theatres and
monuments, so venues tagged as amenities can appear alongside museums.
Each layer can be toggled, and the list can be filtered by name (including the
`WWS` alias for Woolworths). Click a marker or list item for its public
address, source record, straight-line distance, and walking/transit route links.

Search for a Victorian public place and explicitly choose one of the returned
matches. It can become either the starting point or a destination. A map click
or the map-centre button can also set a starting point. The starting point
remains separate from the source rental-area label; choosing a point does not
silently assign a different rental statistical area.

Selecting any of the **146 original rental areas automatically relocates the
map and refreshes its nearby transport, supermarkets, food shops and landmarks**.
The reviewed registry contains 219 sourced reference points. Combined names such
as `Burwood-Ashburton` search around both named localities, merge overlapping
results by OpenStreetMap ID, and fit all search circles in the map. The reference
menu can focus on one constituent. Distances in a combined list use the nearest
active reference; route links use the explicitly labelled first reference, or
the individually selected point. Search radii range from 500 metres to 5 kilometres.

Area selection clears old markers, detail cards and name/category filters
immediately. Obsolete browser requests are cancelled and generation checks
prevent a late response from a previous area, radius or reference overwriting
the current map. Manual map/search origins can be restored to the selected
rental area using the return button. Missing geography produces a visible
error; it never silently falls back to Clayton.

Reference geography is versioned in `data/reference/area_locations.json` and
served by `/api/areas`; it does not require online geocoding on each selection.
217 points come from the official
[Vicmap Features – Locality Point dataset](https://discover.data.vic.gov.au/dataset/vicmap-features-locality-point)
(© State of Victoria, CC BY 4.0). Two labelled St Kilda Road corridor references
are sourced to specific public OpenStreetMap records. The registry preserves
source labels, coordinates, feature identifiers, alias explanations, source
timestamp and a checksum of the downloaded Vicmap response.

These are **cartographic locality references, not rental statistical boundaries**.
`CBD-St Kilda Rd` uses Melbourne and two explicit corridor references. The broad
`Yarra Ranges` label uses Yarra Glen, Healesville, Warburton and Belgrave, with
an explicit partial-coverage notice. Original rental labels stay unchanged:
for example `Wanagaratta` maps explicitly to Wangaratta, `Newcombe` to Newcomb,
`Bendigo East` to East Bendigo, and `Newtown` to the Geelong locality rather than
the Ballarat locality. A point-based search does not promise coverage of every
street or every shop within a large statistical area.

To reproduce the registry from the processed rental data and one complete
Vicmap WFS download (cached outside Git):

```bash
.venv/bin/python src/build_area_locations.py --audit-only
.venv/bin/python src/build_area_locations.py
.venv/bin/python -m pytest tests/test_area_locations.py tests/test_dashboard.py -q
```

The build fails on unresolved labels. Review aliases and regional references
before changing the source-area set, then restart the dashboard to reload the
registry. No database table is changed by this geography build.

Place data is from OpenStreetMap through Photon's public demo API, used at
moderate local-development volume. Requests are explicit (no autocomplete
traffic), serialized to at most one outbound call per second, and cached in
Git-ignored `data/cache/maps/`. Place searches cache for seven days; nearby
queries cache for six hours. Only the currently selected references are queried,
one after another; the application does not prefetch POIs for all 146 areas.
If the service fails, recent cached data may be
shown with an explicit stale-data warning. A failed category is marked as
unavailable rather than interpreted as no nearby places. Each requested group
is limited to 50 provider results; rail, bus, and tram are requested separately.

The map uses Leaflet 1.9.4, hosted in `dashboard/vendor/leaflet/` with its
licence and verified official SHA-256 hashes. Standard OpenStreetMap tiles are
loaded only for the visible interactive viewport, with attribution and normal
browser HTTP caching; no offline tile downloading or prefetching is provided.

The map is not an audited business directory. Store names and explicitly
available food-style tags are preserved; the application does not infer a
country, stock range, open-now status, or missing branch from a store's name.
Source data can be incomplete or out of date. Distances are great-circle
distances, not walking paths or promised travel times.

Provider documentation and terms:
[Photon API](https://github.com/komoot/photon/blob/master/docs/api-v1.md),
[public demo usage](https://github.com/komoot/photon#demo-server),
[OpenStreetMap attribution](https://www.openstreetmap.org/copyright),
[tile policy](https://operations.osmfoundation.org/policies/tiles/).
Use `URBAN_ATLAS_PHOTON_URL` for another compatible Photon service and
`URBAN_ATLAS_TILE_URL` for another tile template. The current tile-content
policy permits the standard OSM tile host; adapting to another host may also
require adding its exact origin to the response's image policy.

## Commute and route services

The commute panel offers three public-place presets:

- City, represented by Flinders Street Station.
- NGV International on St Kilda Road (not the Federation Square venue).
- State Library Victoria on Swanston Street.

Transit and walking buttons use
[Google's documented Maps URLs](https://developers.google.com/maps/documentation/urls/get-started).
They carry the selected names or map coordinates to a live directions page.
The PTV button copies the From/To text and opens the
[official Journey Planner](https://transport.vic.gov.au/journey), where the
user confirms matching locations and departure time.

A PTV internal fragment initially appeared to work in an existing page, but a
fresh-page check discarded the unsigned parameters. The application therefore
does not present that undocumented fragment as a supported public deep link,
generate authentication signatures, or preserve browser tokens.

This is a **routing handoff**, not an embedded live duration API. No fixed
minute estimates, credentials, or journey history are written to source code.
Custom origin/destination text is not added to the dashboard filter URL or
access logs. Public map cache files stay local and outside Git. Rental quarter
filters do not select a historical transport timetable. The official
[timetable API quality statement](https://www.vic.gov.au/public-transport-timetable-api-data-quality-statement)
explains that the public timetable API supplies raw transport data, rather than
Journey Planner results. An in-dashboard door-to-door duration service would
need a supported routing service or a separately maintained GTFS routing engine.

Set `DATABASE_URL` for another database, `DBT_SCHEMA` (or `--schema`) for
another dbt model schema, and `--port` for another local port:

```bash
.venv/bin/python src/dashboard.py --port 8502 --schema dbt_dev
.venv/bin/python -m pytest tests/test_dashboard.py -q
```

Dashboard integration tests require the dbt models to exist. They check
source-value and NULL preservation, JSON responses, read-only HTTP behavior,
asset isolation, and sanitized connection errors without modifying the
warehouse.

Browser verification covers region/area/layout/quarter filters, 3-year and
5-year chart ranges, the previous-year overlay, missing-data displays,
rank sorting, search/no-results, pagination, refresh, and CSV export. The
export check confirms all matching rows are included across pages and missing
values stay empty. Desktop and mobile layouts were checked for page overflow.

The neighbourhood map was verified in-browser on 2026-12-12: live tile loading,
2 km / 5 km searches, supermarket details, the WWS search alias, transport-layer
toggles, NGV destination selection, coordinate-based route links, and the
390-pixel mobile layout. This check also confirmed the map has an initial view
before a radius circle is measured. All 146 registry labels and regions are
checked against the warehouse, including compound names and the Newtown
disambiguation. Rapid Clayton-to-Newtown switching, reference focus/reset,
cleared filters, and the 390-pixel mobile layout were checked. The 70 Python
tests passed after adding geography and cultural-place coverage.
The live CBD–St Kilda Road check returned 569 deduplicated records across its
three references, including the National Gallery of Victoria. An initial
partial provider response was labelled with missing groups; retrying completed
all six groups. The provider's per-group result caps were still disclosed.

## Current verified snapshot

Core data first validated locally on 2026-12-10. The English dashboard and map
were checked in desktop and mobile views on 2026-12-21.

- 146 original statistical areas in 13 source regions.
- 6 layouts × 20 consecutive reporting quarters = 17,520 records.
- Reporting labels from September 2021 through June 2026.
- 673 `NULL` lease counts and 673 `NULL` median rents retained.
- No duplicate business keys or `Group Total` rows.
- 70 Python tests and 32 dbt tests passed.
- V1 retained its 2,920 rows and original content fingerprint.

For example, the June 2026 two-bedroom-flat median rent for
`Carlton-Parkville` is 700 versus 665 a year earlier: a 5.26% increase.
See `urban_atlas_dbt/analyses/rent_trends_examples.sql` for read-only queries.

Code and tests are versioned; raw/processed data, the virtual environment, dbt
build artifacts, logs, and credentials are excluded from Git.
