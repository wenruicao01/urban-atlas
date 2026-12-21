"""Regression checks for documented directions and honest PTV handoff."""

from urllib.parse import parse_qs, urlsplit

import pytest

from src.commute import PLANNER_URL, build_maps_url, build_ptv_url, get_commute_links


def journey_parameters(url):
    parsed = urlsplit(url)
    assert parsed.scheme == "https"
    assert parsed.netloc == "www.google.com"
    assert parsed.path == "/maps/dir/"
    assert not parsed.fragment
    return parse_qs(parsed.query)


@pytest.mark.parametrize(
    ("key", "destination_name"),
    [
        ("city", "Flinders Street Station"),
        ("ngv", "NGV International"),
        ("state-library", "State Library Victoria"),
    ],
)
def test_clayton_presets_use_documented_route_parameters(key, destination_name):
    payload = get_commute_links("Clayton")
    route = next(route for route in payload["routes"] if route["key"] == key)
    parameters = journey_parameters(route["url"])
    assert payload["origin"] == "Clayton Station"
    assert payload["origin_matched"] is True
    assert parameters["origin"] == ["Clayton Station"]
    assert destination_name in parameters["destination"][0]
    assert parameters["api"] == ["1"]
    assert parameters["travelmode"] == ["transit"]
    assert "_auth" not in parameters
    assert "datetime" not in parameters
    assert "duration" not in route
    assert route["ptv_url"] == PLANNER_URL
    assert journey_parameters(route["walking_url"])["travelmode"] == ["walking"]


def test_compound_area_is_not_silently_split_or_given_a_fake_station():
    area = "Albert Park-Middle Park-West St Kilda"
    payload = get_commute_links(area)
    assert payload["area"] == area
    assert payload["origin_matched"] is False
    parameters = journey_parameters(payload["routes"][0]["url"])
    assert parameters["origin"] == [area + ", Victoria"]
    assert "origin_id" not in parameters


def test_custom_places_require_confirmation_without_inventing_ids():
    payload = get_commute_links(
        "Clayton",
        origin="A test address, Clayton",
        destination="Another landmark & a place #2",
    )
    parameters = journey_parameters(payload["custom_url"])
    assert parameters["origin"] == ["A test address, Clayton"]
    assert parameters["destination"] == ["Another landmark & a place #2"]
    assert "origin_id" not in parameters
    assert "dest_id" not in parameters
    assert payload["destination_matched"] is False


def test_known_custom_destination_matches_the_verified_point():
    payload = get_commute_links("Clayton", destination="City")
    parameters = journey_parameters(payload["custom_url"])
    assert parameters["destination"] == ["Flinders Street Station"]
    assert payload["destination_matched"] is True


@pytest.mark.parametrize("value", ["", "   ", "A\nB", "x" * 241])
def test_invalid_place_inputs_are_rejected(value):
    with pytest.raises(ValueError):
        build_ptv_url(value, "City")


def test_ptv_handoff_never_claims_unsupported_signed_prefill():
    assert build_ptv_url("Clayton Station", "NGV") == PLANNER_URL
    assert not urlsplit(build_ptv_url("Clayton Station", "NGV")).fragment


def test_routing_coordinates_and_travel_mode_are_preserved():
    parameters = journey_parameters(
        build_maps_url("-37.924704,145.121014", "-37.82223,144.968658", "walking")
    )
    assert parameters["origin"] == ["-37.924704,145.121014"]
    assert parameters["destination"] == ["-37.82223,144.968658"]
    with pytest.raises(ValueError):
        build_maps_url("Clayton", "City", "unsupported")
