"""Cached, moderate-use public OSM place lookup for the local dashboard."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock

from http.client import HTTPException
from urllib.parse import urlencode
from urllib.request import Request, urlopen

try:
    import requests
except ImportError:  # A local CSV preview also works with stock Python.
    requests = None


def _place_request(url, parameters):
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if requests is None:
        request = Request(url + "?" + urlencode(parameters, doseq=True), headers=headers)
        with urlopen(request, timeout=10) as response:
            return json.load(response)
    response = requests.get(url, params=parameters, headers=headers, timeout=(3, 7))
    response.raise_for_status()
    return response.json()


PROJECT_ROOT = Path(__file__).resolve().parents[1]
# Vercel's filesystem is read-only outside /tmp.
CACHE_DIRECTORY = (
    Path(tempfile.gettempdir()) / "urban-atlas-map-cache"
    if os.getenv("VERCEL")
    else PROJECT_ROOT / "data/cache/maps"
)
USER_AGENT = "UrbanAtlasLocal/0.4 (+https://github.com/wenruicao01/urban-atlas)"
PHOTON_URL = "https://photon.komoot.io"
VIC_BOUNDS = (140.9, -39.3, 150.1, -33.8)
DEFAULT_ORIGIN = {
    "name": "Clayton Station / Carinish Road",
    "lat": -37.9247042,
    "lon": 145.121014,
    "source_url": "https://www.openstreetmap.org/node/7619278236",
    "note": "Bus stop near Clayton Station. Search for a public place or choose a starting point on the map.",
}
GROUPS = {
    "supermarkets": ["shop:supermarket"],
    "food": [
        "shop:convenience", "shop:greengrocer", "shop:deli",
        "shop:grocery", "shop:food", "shop:health_food",
    ],
    "rail": ["railway:station", "railway:halt"],
    "bus": ["highway:bus_stop", "amenity:bus_station"],
    "tram": ["railway:tram_stop"],
    "education": [
        "amenity:school", "amenity:kindergarten", "amenity:university",
        "amenity:college", "amenity:childcare",
    ],
    "medical": [
        "amenity:hospital", "amenity:clinic", "amenity:doctors",
        "amenity:dentist", "amenity:pharmacy",
    ],
    "attractions": [
        "tourism:attraction", "tourism:museum", "tourism:gallery",
        "tourism:zoo", "tourism:aquarium", "tourism:theme_park",
        "tourism:viewpoint",
        "amenity:arts_centre", "amenity:library", "amenity:theatre",
        "historic:monument",
    ],
}
CATEGORY_LABELS = {
    "coles": "Coles",
    "woolworths": "Woolworths",
    "aldi": "ALDI",
    "grocers": "Grocery or specialty food shop",
    "food": "Convenience or fresh food shop",
    "rail": "Train station",
    "bus": "Bus stop",
    "tram": "Tram stop",
    "education": "School or education provider",
    "medical": "Hospital, clinic or pharmacy",
    "attractions": "Attraction or cultural venue",
}

GROUP_LABELS = {
    "supermarkets": "Supermarkets",
    "food": "Food shops",
    "rail": "Train stations",
    "bus": "Bus stops",
    "tram": "Tram stops",
    "education": "Education",
    "medical": "Medical care",
    "attractions": "Attractions and cultural venues",
}


class MapServiceError(RuntimeError):
    pass


def validate_point(lat, lon, radius=2000):
    try:
        lat, lon, radius = float(lat), float(lon), int(radius)
    except (ValueError, TypeError, OverflowError) as error:
        raise ValueError("Invalid map coordinates or radius") from error
    west, south, east, north = VIC_BOUNDS
    if not math.isfinite(lat) or not math.isfinite(lon):
        raise ValueError("Invalid map coordinates")
    if not south <= lat <= north or not west <= lon <= east:
        raise ValueError("Choose a location within Victoria")
    if radius not in {500, 1000, 2000, 3000, 5000}:
        raise ValueError("Unsupported search radius")
    return lat, lon, radius


def distance_metres(lat1, lon1, lat2, lon2):
    latitude_delta = math.radians(lat2 - lat1)
    longitude_delta = math.radians(lon2 - lon1)
    term = (
        math.sin(latitude_delta / 2) ** 2
        + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2))
        * math.sin(longitude_delta / 2) ** 2
    )
    return 6_371_000 * 2 * math.asin(min(1, math.sqrt(term)))


def category_for(properties):
    key, value = properties.get("osm_key"), properties.get("osm_value")
    if key == "shop" and value == "supermarket":
        name = str(properties.get("name", "")).casefold()
        if re.match(r"^coles(?:\b|$)", name):
            return "coles"
        if re.match(r"^woolworths(?:\b|$)", name):
            return "woolworths"
        if re.match(r"^aldi(?:\b|$)", name):
            return "aldi"
        return "grocers"
    if key == "shop" and value in {
        "convenience", "greengrocer", "deli", "grocery", "food", "health_food"
    }:
        return "food"
    if key == "railway" and value in {"station", "halt"}:
        return "rail"
    if key == "railway" and value == "tram_stop":
        return "tram"
    if key == "highway" and value == "bus_stop":
        return "bus"
    if key == "amenity" and value == "bus_station":
        return "bus"
    if key == "amenity" and value in {"school", "kindergarten", "university", "college", "childcare"}:
        return "education"
    if key == "amenity" and value in {"hospital", "clinic", "doctors", "dentist", "pharmacy"}:
        return "medical"
    if key == "tourism":
        return "attractions"
    if key == "amenity" and value in {"arts_centre", "library", "theatre"}:
        return "attractions"
    if key == "historic" and value == "monument":
        return "attractions"
    return None


def normalise_feature(feature, origin_lat=None, origin_lon=None):
    properties = feature.get("properties", {})
    coordinates = feature.get("geometry", {}).get("coordinates", [])
    if len(coordinates) != 2:
        return None
    try:
        lat, lon, _ = validate_point(coordinates[1], coordinates[0])
    except ValueError:
        return None
    osm_type = {"N": "node", "W": "way", "R": "relation"}.get(
        properties.get("osm_type")
    )
    osm_id = properties.get("osm_id")
    if not osm_type or not isinstance(osm_id, int):
        return None
    category = category_for(properties)
    address_parts = [
        " ".join(str(properties.get(key, "")) for key in ["housenumber", "street"]).strip(),
        properties.get("district"),
        properties.get("city"),
        properties.get("postcode"),
    ]
    address = ", ".join(dict.fromkeys(str(part) for part in address_parts if part))
    extra = properties.get("extra") or {}
    return {
        "id": f"{osm_type}/{osm_id}",
        "name": properties.get("name") or address or CATEGORY_LABELS.get(category, "Map location"),
        "lat": lat,
        "lon": lon,
        "category": category,
        "category_label": CATEGORY_LABELS.get(category, "Map location"),
        "address": address,
        "osm_key": properties.get("osm_key"),
        "osm_value": properties.get("osm_value"),
        "source_url": f"https://www.openstreetmap.org/{osm_type}/{osm_id}",
        "opening_hours": extra.get("opening_hours"),
        # Only carry explicit public tags; never infer a country from the name.
        "food_style": extra.get("cuisine") or extra.get("ethnicity"),
        "distance_m": (
            round(distance_metres(origin_lat, origin_lon, lat, lon))
            if origin_lat is not None else None
        ),
    }


class PublicPlaces:
    """Cache results and serialize outbound calls to at most one per second."""

    _request_lock = Lock()
    _last_request = 0.0

    def __init__(self, cache_directory=CACHE_DIRECTORY, base_url=None):
        self.cache_directory = Path(cache_directory)
        self.base_url = (
            base_url or os.getenv("URBAN_ATLAS_PHOTON_URL", PHOTON_URL)
        ).rstrip("/")

    def _get_json(self, endpoint, parameters, ttl):
        key = json.dumps(
            [self.base_url, endpoint, parameters],
            ensure_ascii=False, sort_keys=True,
        )
        path = self.cache_directory / (
            hashlib.sha256(key.encode("utf-8")).hexdigest() + ".json"
        )
        with self._request_lock:
            cached = None
            if path.is_file():
                try:
                    cached = json.loads(path.read_text(encoding="utf-8"))
                    if time.time() - cached["saved_at"] < ttl:
                        return cached["payload"], cached["fetched_at"], False
                except (ValueError, KeyError, OSError):
                    cached = None
            wait = 1.05 - (time.monotonic() - PublicPlaces._last_request)
            if wait > 0:
                time.sleep(wait)
            PublicPlaces._last_request = time.monotonic()
            try:
                payload = _place_request(self.base_url + endpoint, parameters)
                if not isinstance(payload, dict) or not isinstance(payload.get("features"), list):
                    raise ValueError("Unexpected map provider response")
                fetched_at = datetime.now(timezone.utc).isoformat()
                entry = {
                    "payload": payload,
                    "fetched_at": fetched_at,
                    "saved_at": time.time(),
                }
                try:
                    self.cache_directory.mkdir(parents=True, exist_ok=True)
                    # Runtime cache writes are atomic and stay outside Git.
                    descriptor, temporary_path = tempfile.mkstemp(
                        prefix="map-cache-", dir=self.cache_directory
                    )
                    try:
                        with os.fdopen(descriptor, "w", encoding="utf-8") as target:
                            json.dump(entry, target, ensure_ascii=False)
                        os.replace(temporary_path, path)
                    finally:
                        if os.path.exists(temporary_path):
                            os.unlink(temporary_path)
                except OSError:
                    # Serverless filesystems are read-only outside /tmp;
                    # the cache is an optimization, never a requirement.
                    pass
                return payload, fetched_at, False
            except (OSError, HTTPException, ValueError) as error:
                if cached and time.time() - cached.get("saved_at", 0) < 7 * 86400:
                    return cached["payload"], cached["fetched_at"], True
                raise MapServiceError(
                    "The public map service is temporarily unavailable. Please try again later."
                ) from error

    def search(self, query):
        if not isinstance(query, str) or not 2 <= len(query.strip()) <= 200:
            raise ValueError("Enter a place name between 2 and 200 characters")
        if any(ord(character) < 32 for character in query):
            raise ValueError("Invalid place name")
        cleaned = query.strip()
        # Tolerate missing spaces like "littlelonsdale" and missing city
        for prefix in ("little", "mount", "saint", "st"):
            cleaned = __import__("re").sub(
                rf"(?i)\b{prefix}(?=[a-z]{{3,}})", prefix + " ", cleaned)
        if "melbourne" not in cleaned.lower() and "victoria" not in cleaned.lower():
            cleaned += " Melbourne"
        parameters = [
            ("q", cleaned), ("limit", 6), ("lang", "en"),
            ("countrycode", "AU"),
            ("bbox", ",".join(str(number) for number in VIC_BOUNDS)),
        ]
        payload, fetched_at, stale = self._get_json("/api/", parameters, 7 * 86400)
        features = [
            normalise_feature(feature)
            for feature in payload["features"]
            if feature.get("properties", {}).get("state") in {None, "Victoria"}
        ]
        return {
            "results": [feature for feature in features if feature],
            "fetched_at": fetched_at,
            "stale": stale,
            "attribution": "© OpenStreetMap contributors / Photon",
        }

    def nearby(self, lat, lon, radius=2000):
        lat, lon, radius = validate_point(lat, lon, radius)
        results, warnings, fetched_times, limited_groups = {}, [], [], []
        successful_groups = []
        for group, tags in GROUPS.items():
            parameters = [
                ("lat", lat), ("lon", lon), ("radius", radius / 1000),
                ("limit", 50), ("lang", "en"),
                *[("osm_tag", tag) for tag in tags],
            ]
            try:
                payload, fetched_at, stale = self._get_json(
                    "/reverse", parameters, 6 * 3600
                )
                successful_groups.append(group)
                fetched_times.append(fetched_at)
                if stale:
                    warnings.append(f"{GROUP_LABELS[group]}: showing cached results that may be out of date.")
                if len(payload["features"]) >= 50:
                    limited_groups.append(group)
                for feature in payload["features"]:
                    place = normalise_feature(feature, lat, lon)
                    if place and place["category"] and place["distance_m"] <= radius:
                        results[place["id"]] = place
            except MapServiceError:
                warnings.append(f"{GROUP_LABELS[group]} could not be loaded.")
        if not successful_groups:
            raise MapServiceError(
                "The map service did not return usable results. Please try again later."
            )
        places = sorted(results.values(), key=lambda place: place["distance_m"])
        return {
            "origin": {"lat": lat, "lon": lon},
            "radius_m": radius,
            "places": places,
            "counts": {
                category: sum(place["category"] == category for place in places)
                for category in CATEGORY_LABELS
            },
            "successful_groups": successful_groups,
            "limited_groups": limited_groups,
            "warnings": warnings,
            "fetched_at": min(fetched_times),
            "attribution": "© OpenStreetMap contributors / Photon",
            "coverage_note": (
                "Public map results are limited to 50 places per category. "
                "Coverage varies by location."
            ),
        }
