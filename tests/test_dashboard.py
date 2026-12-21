"""Read-only dashboard integration checks against the local dbt warehouse."""

import json
import os
import socket
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest
from sqlalchemy import create_engine, text

from src import dashboard


@pytest.fixture(scope="module")
def dashboard_engine():
    engine = create_engine(
        os.getenv("DATABASE_URL", dashboard.DEFAULT_DATABASE_URL)
    )
    yield engine
    engine.dispose()


@pytest.fixture
def dashboard_url(dashboard_engine):
    schema = os.getenv("DBT_SCHEMA", "dbt_dev")
    with dashboard.DashboardServer(
        ("127.0.0.1", 0), dashboard_engine, schema
    ) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join(timeout=5)


def test_dashboard_snapshot_preserves_warehouse_values(dashboard_engine):
    schema = os.getenv("DBT_SCHEMA", "dbt_dev")
    payload = dashboard.get_dashboard_data(dashboard_engine, schema)
    assert payload["columns"] == dashboard.DATA_COLUMNS
    records = [dict(zip(payload["columns"], row)) for row in payload["rows"]]
    with dashboard_engine.connect() as connection:
        expected = connection.execute(
            text(
                f'SELECT COUNT(*) AS rows, '
                'COUNT(*) FILTER (WHERE median_rent IS NULL) AS missing_rents, '
                'COUNT(*) FILTER (WHERE lease_count IS NULL) AS missing_leases '
                f'FROM "{schema}"."mart_rent_trends"'
            )
        ).mappings().one()
    assert len(records) == expected["rows"]
    assert sum(row["median_rent"] is None for row in records) == expected["missing_rents"]
    assert sum(row["lease_count"] is None for row in records) == expected["missing_leases"]
    assert {row["quarter"] for row in records}
    assert all(len(row["quarter"]) == 10 for row in records)
    locations = dashboard.load_area_locations()["areas"]
    assert set(locations) == {row["rental_area"] for row in records}
    assert all(locations[row["rental_area"]]["rental_region"] == row["rental_region"] for row in records)
    # The response must be valid JSON, including true JSON nulls.
    assert json.loads(json.dumps(payload, allow_nan=False))["rows"] == payload["rows"]


def test_dashboard_api_and_static_page(dashboard_url):
    with urlopen(dashboard_url + "/") as response:
        page = response.read().decode("utf-8")
        assert response.status == 200
        assert "Urban Atlas" in page
        assert "Urban Atlas · Rent and Commute" in page
        assert '<html lang="en-AU">' in page
        assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]
    with urlopen(dashboard_url + "/api/data") as response:
        payload = json.load(response)
        assert payload["metric_basis"] == "moving_annual"
        assert len(payload["rows"]) > 0
        assert response.headers["Cache-Control"] == "no-store"


@pytest.mark.parametrize("path", ["/.env", "/README.md", "/../requirements.txt"])
def test_dashboard_does_not_serve_repository_files(dashboard_url, path):
    with pytest.raises(HTTPError) as error:
        urlopen(dashboard_url + path)
    assert error.value.code == 404


def test_dashboard_rejects_write_requests(dashboard_url):
    request = Request(
        dashboard_url + "/api/data",
        data=b'{"median_rent": 0}',
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with pytest.raises(HTTPError) as error:
        urlopen(request)
    assert error.value.code == 405


def test_commute_endpoint_builds_links_without_querying_the_database(
    dashboard_url,
    monkeypatch,
):
    def unexpected_rental_query(*args):
        raise AssertionError("Journey links do not need a warehouse query")

    monkeypatch.setattr(dashboard, "get_dashboard_data", unexpected_rental_query)
    with urlopen(dashboard_url + "/api/commute?area=Clayton") as response:
        payload = json.load(response)
    assert payload["origin"] == "Clayton Station"
    assert payload["integration"] == "routing_handoff"
    assert len(payload["routes"]) == 3
    with pytest.raises(HTTPError) as error:
        urlopen(dashboard_url + "/api/commute?area=")
    assert error.value.code == 400


def test_place_endpoints_validate_coordinates_before_network_access(dashboard_url):
    with urlopen(dashboard_url + "/api/places/config") as response:
        config = json.load(response)
    assert config["default_origin"]["source_url"].startswith(
        "https://www.openstreetmap.org/"
    )
    for query in [
        "/api/places/nearby?lat=NaN&lon=145&radius=2000",
        "/api/places/nearby?lat=-37.9&lon=145&radius=999999",
        "/api/places/search?q=x",
    ]:
        with pytest.raises(HTTPError) as error:
            urlopen(dashboard_url + query)
        assert error.value.code == 400


def test_complete_geography_endpoint_needs_no_database_or_geocoder(dashboard_url, monkeypatch):
    def unexpected_query(*args):
        raise AssertionError("Area positions are already in the reviewed registry")

    monkeypatch.setattr(dashboard, "get_dashboard_data", unexpected_query)
    monkeypatch.setattr(dashboard.PublicPlaces, "search", unexpected_query)
    with urlopen(dashboard_url + "/api/areas") as response:
        registry = json.load(response)
    assert registry["rental_area_count"] == 146
    assert len(registry["areas"]["Burwood-Ashburton"]["anchors"]) == 2
    assert "Unknown Area" not in registry["areas"]


def test_dashboard_does_not_disclose_connection_errors(
    dashboard_url,
    monkeypatch,
):
    def fail_query(*args):
        raise RuntimeError("postgresql://private-user:private-password@server")

    monkeypatch.setattr(dashboard, "get_dashboard_data", fail_query)
    with pytest.raises(HTTPError) as error:
        urlopen(dashboard_url + "/api/data")
    assert error.value.code == 503
    message = error.value.read().decode("utf-8")
    assert "private-password" not in message
    assert "PostgreSQL" in message


def test_dashboard_rejects_invalid_schema_identifiers():
    with pytest.raises(ValueError, match="Invalid dbt schema"):
        dashboard.get_dashboard_data(None, 'dbt_dev"; DROP TABLE example; --')


def test_local_server_startup_does_not_wait_for_reverse_dns(monkeypatch):
    def unexpected_lookup(*args):
        raise AssertionError("A loopback-only server must not need reverse DNS")

    monkeypatch.setattr(socket, "getfqdn", unexpected_lookup)
    with dashboard.DashboardServer(("127.0.0.1", 0), None, "dbt_dev") as server:
        assert server.server_name == "127.0.0.1"
        assert server.server_port > 0
