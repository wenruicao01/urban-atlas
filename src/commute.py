"""Build documented route handoffs without sessions or fixed travel estimates.

Google Maps' documented direction URLs accept names or coordinates. The PTV
website's internal signed fragment did not survive a fresh-page check, so PTV
uses its public entry page with explicit copy/paste instructions instead.
"""

from urllib.parse import quote, urlencode


PLANNER_URL = "https://transport.vic.gov.au/journey"
VERIFIED_ON = "2026-12-10"
ORIGINS = {
    "Clayton": {"name": "Clayton Station", "id": "1040"},
}
DESTINATIONS = (
    {
        "key": "city",
        "title": "City",
        "subtitle": "Flinders Street Station",
        "name": "Flinders Street Station",
        "id": "1071",
        "detail": "Arrive at Flinders Street Station in Melbourne's city centre.",
    },
    {
        "key": "ngv",
        "title": "NGV International",
        "subtitle": "St Kilda Road gallery",
        "name": (
            "NGV International, 130-200 St Kilda Rd, "
            "Southbank VIC 3006, Australia"
        ),
        "id": "-37.82223,144.968658",
        "detail": "Visit the National Gallery of Victoria's St Kilda Road venue.",
    },
    {
        "key": "state-library",
        "title": "State Library",
        "subtitle": "State Library Victoria",
        "name": (
            "State Library Victoria, State Library Victoria, "
            "328 Swanston St, Melbourne VIC 3000, Australia"
        ),
        "id": "-37.80975,144.965378",
        "detail": "Visit State Library Victoria on Swanston Street.",
    },
)


def _validate_place(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} is required")
    if len(value) > 240 or any(ord(character) < 32 for character in value):
        raise ValueError(f"Invalid {label}")
    return value.strip()


def build_ptv_url(origin, destination, origin_id=None, destination_id=None):
    """Use only the public planner entry, never an unverified signed fragment."""
    _validate_place(origin, "origin")
    _validate_place(destination, "destination")
    return PLANNER_URL


def build_maps_url(origin, destination, mode="transit"):
    origin = _validate_place(origin, "origin")
    destination = _validate_place(destination, "destination")
    if mode not in {"transit", "walking", "driving", "bicycling"}:
        raise ValueError("Unsupported travel mode")
    return "https://www.google.com/maps/dir/?" + urlencode(
        {"api": "1", "origin": origin, "destination": destination, "travelmode": mode},
        quote_via=quote,
    )


def get_commute_links(area, origin=None, destination=None):
    area = _validate_place(area, "area")
    representative = ORIGINS.get(area)
    if origin is None:
        origin = representative["name"] if representative else area + ", Victoria"
    origin = _validate_place(origin, "origin")
    matched = next(
        (
            point
            for point in ORIGINS.values()
            if point["name"].casefold() == origin.casefold()
        ),
        None,
    )
    origin_id = matched["id"] if matched else None
    routes = [
        {
            "key": point["key"],
            "title": point["title"],
            "subtitle": point["subtitle"],
            "detail": point["detail"],
            "url": build_maps_url(origin, point["name"]),
            "walking_url": build_maps_url(origin, point["name"], "walking"),
            "ptv_url": PLANNER_URL,
            "journey_text": f"From: {origin}\nTo: {point['name']}",
        }
        for point in DESTINATIONS
    ]
    result = {
        "area": area,
        "origin": origin,
        "origin_matched": matched is not None,
        "provider": "Google Maps directions / PTV official planner",
        "integration": "routing_handoff",
        "verified_on": VERIFIED_ON,
        "planner_url": PLANNER_URL,
        "routes": routes,
        "notice": (
            "The route starts from the station by default. Search for a different starting point or pick one on the map."
            if matched else
            "Directions use this starting point. Confirm the location in the route planner."
        ),
    }
    if destination is not None:
        destination = _validate_place(destination, "destination")
        known_destination = next(
            (
                point for point in DESTINATIONS
                if destination.casefold() in {
                    point["key"].casefold(),
                    point["title"].casefold(),
                    point["subtitle"].casefold(),
                    point["name"].casefold(),
                }
            ),
            None,
        )
        result["custom_url"] = build_maps_url(
            origin,
            known_destination["name"] if known_destination else destination,
        )
        result["destination_matched"] = known_destination is not None
    return result
