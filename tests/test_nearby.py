"""Offline checks for public map parsing, distance, caching, and failures."""

import math

import pytest
import requests

from src import nearby


def feature(name="Hong Kong Supermarket", lat=-37.9262584, lon=145.1190942):
    return {
        "geometry": {"type": "Point", "coordinates": [lon, lat]},
        "properties": {
            "osm_type": "N", "osm_id": 123,
            "osm_key": "shop", "osm_value": "supermarket",
            "name": name, "street": "Clayton Road", "district": "Clayton",
        },
    }


@pytest.mark.parametrize(
    ("name", "expected"),
    [("Coles", "coles"), ("Woolworths Metro", "woolworths"),
     ("ALDI", "aldi"), ("Hong Kong Supermarket", "grocers"),
     ("India At Home", "grocers")],
)
def test_supermarket_categories_preserve_actual_business_names(name, expected):
    point = nearby.normalise_feature(feature(name), -37.924704, 145.121014)
    assert point["category"] == expected
    assert point["name"] == name
    assert point["food_style"] is None
    assert point["distance_m"] > 0
    assert point["source_url"] == "https://www.openstreetmap.org/node/123"


@pytest.mark.parametrize(
    ("key", "value", "expected"),
    [("railway", "station", "rail"), ("railway", "tram_stop", "tram"),
     ("highway", "bus_stop", "bus"), ("tourism", "museum", "attractions"),
     ("amenity", "arts_centre", "attractions"), ("amenity", "library", "attractions"),
     ("amenity", "theatre", "attractions"), ("historic", "monument", "attractions")],
)
def test_transport_and_cultural_place_categories(key, value, expected):
    assert nearby.category_for({"osm_key": key, "osm_value": value}) == expected


@pytest.mark.parametrize(
    ("lat", "lon", "radius"),
    [(float("nan"), 145, 2000), (-37.9, float("inf"), 2000),
     (51, 145, 2000), (-37.9, 145, 999999), (None, None, 2000)],
)
def test_invalid_or_unbounded_searches_are_rejected(lat, lon, radius):
    with pytest.raises(ValueError):
        nearby.validate_point(lat, lon, radius)


def test_distances_are_geographic_not_claimed_walking_times():
    assert nearby.distance_metres(-37.9, 145, -37.9, 145) == 0
    assert math.isclose(nearby.distance_metres(0, 0, 1, 0), 111_195, abs_tol=2)


def test_public_results_are_cached_and_not_requeried(tmp_path, monkeypatch):
    calls = []

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"features": [feature()]}

    def fake_get(*args, **kwargs):
        calls.append(kwargs)
        return Response()

    monkeypatch.setattr(nearby.requests, "get", fake_get)
    monkeypatch.setattr(nearby.PublicPlaces, "_last_request", 0)
    client = nearby.PublicPlaces(tmp_path)
    first = client.search("Hong Kong Supermarket Clayton")
    second = client.search("Hong Kong Supermarket Clayton")
    assert first == second
    assert len(calls) == 1
    assert dict(calls[0]["params"])["countrycode"] == "AU"
    assert "UrbanAtlas" in calls[0]["headers"]["User-Agent"]


def test_partial_failure_does_not_mean_zero_places(tmp_path, monkeypatch):
    client = nearby.PublicPlaces(tmp_path)

    def fake_lookup(endpoint, parameters, ttl):
        if ("osm_tag", "shop:supermarket") in parameters:
            return {"features": [feature()]}, "2026-12-10T00:00:00+00:00", False
        raise nearby.MapServiceError("Provider unavailable")

    monkeypatch.setattr(client, "_get_json", fake_lookup)
    payload = client.nearby(-37.924704, 145.121014, 2000)
    assert payload["counts"]["grocers"] == 1
    assert payload["successful_groups"] == ["supermarkets"]
    assert len(payload["warnings"]) == len(nearby.GROUPS) - 1


def test_all_groups_failing_raises_instead_of_empty_success(tmp_path, monkeypatch):
    client = nearby.PublicPlaces(tmp_path)

    def fail_lookup(*args):
        raise nearby.MapServiceError("Provider unavailable")

    monkeypatch.setattr(client, "_get_json", fail_lookup)
    with pytest.raises(nearby.MapServiceError):
        client.nearby(-37.924704, 145.121014, 2000)


def test_invalid_upstream_response_is_not_accepted(tmp_path, monkeypatch):
    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"error": "bad response"}

    monkeypatch.setattr(nearby.requests, "get", lambda *a, **kw: Response())
    monkeypatch.setattr(nearby.PublicPlaces, "_last_request", 0)
    with pytest.raises(nearby.MapServiceError):
        nearby.PublicPlaces(tmp_path).search("Clayton")
