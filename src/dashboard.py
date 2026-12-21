"""Serve a read-only Urban Atlas dashboard on this Mac."""

from __future__ import annotations

import argparse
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

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

if __package__:
    from .area_locations import load_area_locations
    from .commute import get_commute_links
    from .nearby import DEFAULT_ORIGIN, MapServiceError, PublicPlaces
else:
    from area_locations import load_area_locations
    from commute import get_commute_links
    from nearby import DEFAULT_ORIGIN, MapServiceError, PublicPlaces


ASSET_DIRECTORY = Path(__file__).resolve().parents[1] / "dashboard"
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
            "img-src 'self' data: https://tile.openstreetmap.org; connect-src 'self'; "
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
                            "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
                        ),
                        "attribution": "© OpenStreetMap contributors",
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
                data = get_dashboard_data(self.server.engine, self.server.schema)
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
    parser.add_argument("--port", type=int, default=8501)
    parser.add_argument("--schema", default=os.getenv("DBT_SCHEMA", "dbt_dev"))
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    if not SCHEMA_PATTERN.fullmatch(args.schema):
        parser.error("--schema must be a valid PostgreSQL identifier")
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    engine = create_engine(
        os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL),
        pool_pre_ping=True,
    )
    try:
        with DashboardServer(("127.0.0.1", args.port), engine, args.schema) as server:
            print(f"Urban Atlas dashboard: http://127.0.0.1:{args.port}", flush=True)
            print("Press Control+C to stop. Database access is read-only.", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                print("\nDashboard stopped.", flush=True)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
