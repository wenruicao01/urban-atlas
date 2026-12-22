"""Serve the read-only Urban Atlas dashboard locally or on a cloud host."""

from __future__ import annotations

import argparse
import csv
import json
import logging
import os
import re
import socketserver
from datetime import date, datetime, timezone
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

try:
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import Engine
except ImportError:  # Serverless CSV deployments do not install SQLAlchemy.
    create_engine = None
    text = None
    Engine = object

if __package__:
    from .area_locations import load_area_locations
    from .commute import get_commute_links
    from .nearby import DEFAULT_ORIGIN, MapServiceError, PublicPlaces
else:
    from area_locations import load_area_locations
    from commute import get_commute_links
    from nearby import DEFAULT_ORIGIN, MapServiceError, PublicPlaces


ASSET_DIRECTORY = Path(__file__).resolve().parents[1] / "dashboard"
SNAPSHOT_CSV = (
    Path(__file__).resolve().parents[1] / "data" / "processed" / "rent_v2.csv"
)
DEFAULT_DATABASE_URL = "postgresql+psycopg:///urban_atlas"
SCHEMA_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")
DATA_COLUMNS = [
    "rental_area",
    "rental_region",
    "property_type",
    "bedrooms",
    "quarter",
    "lease_count",
    "median_rent",
    "previous_year_rent",
    "yoy_change_pct",
]
STATIC_ASSETS = {
    "/assets/koala-source.png": ("assets/koala-source.png", "image/png"),
    "/assets/poppins.woff": ("assets/poppins.woff", "font/woff"),
    "/assets/dm-sans.woff": ("assets/dm-sans.woff", "font/woff"),
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/nearby.js": ("nearby.js", "text/javascript; charset=utf-8"),
    "/vendor/leaflet/leaflet.js": (
        "vendor/leaflet/leaflet.js", "text/javascript; charset=utf-8"
    ),
    "/vendor/leaflet/leaflet.css": (
        "vendor/leaflet/leaflet.css", "text/css; charset=utf-8"
    ),
    "/overview-preview.css": (
        "overview-preview.css", "text/css; charset=utf-8"
    ),
    "/overview-preview.js": (
        "overview-preview.js", "text/javascript; charset=utf-8"
    ),
    "/vendor/lucide/icons.svg": (
        "vendor/lucide/icons.svg", "image/svg+xml"
    ),
}
LOGGER = logging.getLogger("urban_atlas.dashboard")


def _json_scalar(value):
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    return value


def get_dashboard_data(engine: Engine, schema: str = "dbt_dev") -> dict:
    """Read one consistent snapshot; the transaction cannot modify data."""
    if not SCHEMA_PATTERN.fullmatch(schema):
        raise ValueError("Invalid dbt schema name")
    columns = ", ".join(f'"{column}"' for column in DATA_COLUMNS)
    with engine.connect() as connection:
        connection.execute(text("SET TRANSACTION READ ONLY"))
        result = connection.execute(
            text(
                f'SELECT {columns} FROM "{schema}"."mart_rent_trends" '
                'ORDER BY rental_area, property_type, bedrooms, quarter'
            )
        )
        rows = [
            [_json_scalar(value) for value in row]
            for row in result
        ]
    if not rows:
        raise ValueError("The rental trend model is empty")
    return {
        "columns": DATA_COLUMNS,
        "rows": rows,
        "loaded_at": datetime.now(timezone.utc).isoformat(),
        "metric_basis": "moving_annual",
    }


def _optional_number(value, cast):
    value = (value or "").strip()
    return cast(float(value)) if value else None


def get_dashboard_data_from_csv(path=SNAPSHOT_CSV) -> dict:
    """Build the same payload as mart_rent_trends from the checked snapshot.

    This lets a small cloud deployment serve the published quarterly snapshot
    without a hosted database. Set DATABASE_URL (and leave
    URBAN_ATLAS_DATA_SOURCE unset) to read PostgreSQL instead.
    """
    with Path(path).open(newline="", encoding="utf-8") as handle:
        records = list(csv.DictReader(handle))
    if not records:
        raise ValueError("The rental trend snapshot is empty")

    rents = {}
    for record in records:
        key = (
            record["rental_area"],
            record["property_type"],
            int(record["bedrooms"]),
            record["quarter"],
        )
        rents[key] = _optional_number(record["median_rent"], float)

    rows = []
    for record in records:
        bedrooms = int(record["bedrooms"])
        quarter = date.fromisoformat(record["quarter"])
        try:
            previous_quarter = quarter.replace(year=quarter.year - 1)
        except ValueError:  # 29 February has no same date a year earlier.
            previous_quarter = quarter.replace(year=quarter.year - 1, day=28)
        previous_rent = rents.get(
            (
                record["rental_area"],
                record["property_type"],
                bedrooms,
                previous_quarter.isoformat(),
            )
        )
        median_rent = _optional_number(record["median_rent"], float)
        yoy_change = None
        if median_rent is not None and previous_rent:
            yoy_change = round(
                (median_rent - previous_rent) / previous_rent * 100, 2
            )
        rows.append(
            [
                record["rental_area"],
                record["rental_region"],
                record["property_type"],
                bedrooms,
                record["quarter"],
                _optional_number(record["lease_count"], int),
                median_rent,
                previous_rent,
                yoy_change,
            ]
        )
    rows.sort(key=lambda row: (row[0], row[2], row[3], row[4]))
    return {
        "columns": DATA_COLUMNS,
        "rows": rows,
        "loaded_at": datetime.now(timezone.utc).isoformat(),
        "metric_basis": "moving_annual",
    }


def normalize_database_url(url: str) -> str:
    """Accept the postgresql:// URLs hosted Postgres providers hand out."""
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


class DashboardServer(ThreadingHTTPServer):
    daemon_threads = True

    def server_bind(self):
        # This loopback-only application does not need a DNS reverse lookup.
        # Avoid HTTPServer's getfqdn(), which can stall on a Mac's local DNS.
        socketserver.TCPServer.server_bind(self)
        self.server_name = self.server_address[0]
        self.server_port = self.server_address[1]

    def __init__(self, address, engine: Engine, schema: str):
        if not SCHEMA_PATTERN.fullmatch(schema):
            raise ValueError("Invalid dbt schema name")
        self.engine = engine
        self.schema = schema
        self.places = PublicPlaces()
        self.area_locations = load_area_locations()
        super().__init__(address, DashboardHandler)


class DashboardHandler(BaseHTTPRequestHandler):
    server: DashboardServer
    server_version = "UrbanAtlas/1.0"

    def _respond(self, status, body, content_type, send_body=True):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "style-src-attr 'unsafe-inline'; "
            "img-src 'self' data: https://tile.openstreetmap.org "
            "https://tiles.stadiamaps.com; "
            "font-src 'self' https://rsms.me; connect-src 'self'; "
            "base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
        )
        self.end_headers()
        if send_body:
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                # Switching areas cancels the browser's obsolete POI request.
                pass

    def _json_response(self, status, payload, send_body=True):
        body = json.dumps(
            payload, ensure_ascii=False, allow_nan=False
        ).encode("utf-8")
        self._respond(
            status, body, "application/json; charset=utf-8", send_body
        )

    def _handle_read(self, send_body=True):
        request_url = urlsplit(self.path)
        path = request_url.path
        if path == "/api/areas":
            self._json_response(200, self.server.area_locations, send_body)
            return
        if path in {"/api/places/search", "/api/places/nearby", "/api/places/config"}:
            parameters = parse_qs(request_url.query, keep_blank_values=True)
            try:
                if path == "/api/places/config":
                    payload = {
                        "default_origin": DEFAULT_ORIGIN,
                        "tile_url": os.getenv(
                            "URBAN_ATLAS_TILE_URL",
                            "https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}",
                        ),
                        "attribution": "Esri, HERE, Garmin, © OpenStreetMap contributors",
                    }
                elif path == "/api/places/search":
                    payload = self.server.places.search(parameters.get("q", [""])[0])
                else:
                    payload = self.server.places.nearby(
                        parameters.get("lat", [None])[0],
                        parameters.get("lon", [None])[0],
                        parameters.get("radius", ["2000"])[0],
                    )
                self._json_response(200, payload, send_body)
            except ValueError:
                self._json_response(
                    400, {"error": "Enter a valid location in Victoria or choose a search radius between 500 m and 5 km."},
                    send_body,
                )
            except MapServiceError as error:
                self._json_response(503, {"error": str(error)}, send_body)
            return
        if path == "/api/commute":
            parameters = parse_qs(request_url.query, keep_blank_values=True)
            try:
                payload = get_commute_links(
                    parameters.get("area", [""])[0],
                    parameters.get("origin", [None])[0],
                    parameters.get("destination", [None])[0],
                )
                self._json_response(200, payload, send_body)
            except ValueError:
                self._json_response(
                    400,
                    {"error": "Enter a valid rental area, starting point and destination."},
                    send_body,
                )
            return
        if path == "/api/data":
            try:
                if self.server.engine is None:
                    data = get_dashboard_data_from_csv()
                else:
                    data = get_dashboard_data(
                        self.server.engine, self.server.schema
                    )
                self._json_response(200, data, send_body)
            except Exception as error:
                # Keep credentials, connection strings, and SQL out of responses.
                LOGGER.error("Rental data query failed (%s)", type(error).__name__)
                self._json_response(
                    503,
                    {
                        "error": (
                            "Rental data is temporarily unavailable. Make sure PostgreSQL is running "
                            "and the Urban Atlas data pipeline has completed."
                        )
                    },
                    send_body,
                )
            return
        asset = STATIC_ASSETS.get(path)
        if asset is None:
            self._json_response(404, {"error": "Not found"}, send_body)
            return
        filename, content_type = asset
        try:
            body = (ASSET_DIRECTORY / filename).read_bytes()
        except FileNotFoundError:
            self._json_response(404, {"error": "Not found"}, send_body)
            return
        self._respond(200, body, content_type, send_body)

    def do_GET(self):
        self._handle_read()

    def do_HEAD(self):
        self._handle_read(send_body=False)

    def _method_not_allowed(self):
        self._json_response(405, {"error": "This dashboard is read-only"})

    do_POST = _method_not_allowed
    do_PUT = _method_not_allowed
    do_PATCH = _method_not_allowed
    do_DELETE = _method_not_allowed

    def log_message(self, format_string, *args):
        # User-entered journey addresses must not be copied into access logs.
        LOGGER.info("%s %s", self.command, urlsplit(self.path).path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default=os.getenv("HOST", "127.0.0.1"))
    parser.add_argument(
        "--port", type=int, default=int(os.getenv("PORT", "8501"))
    )
    parser.add_argument("--schema", default=os.getenv("DBT_SCHEMA", "dbt_dev"))
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    if not SCHEMA_PATTERN.fullmatch(args.schema):
        parser.error("--schema must be a valid PostgreSQL identifier")
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    use_csv = os.getenv("URBAN_ATLAS_DATA_SOURCE", "").lower() == "csv"
    engine = None
    if not use_csv:
        if create_engine is None:
            parser.error(
                "SQLAlchemy is not installed; set "
                "URBAN_ATLAS_DATA_SOURCE=csv to serve the snapshot"
            )
        engine = create_engine(
            normalize_database_url(
                os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL)
            ),
            pool_pre_ping=True,
        )
    try:
        with DashboardServer((args.host, args.port), engine, args.schema) as server:
            source = "CSV snapshot" if use_csv else "PostgreSQL (read-only)"
            print(
                f"Urban Atlas dashboard: http://{args.host}:{args.port} "
                f"[{source}]",
                flush=True,
            )
            print("Press Control+C to stop.", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                print("\nDashboard stopped.", flush=True)
    finally:
        if engine is not None:
            engine.dispose()


if __name__ == "__main__":
    main()
