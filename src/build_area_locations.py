"""Build a reviewed rental-area reference map from official Vicmap points."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests


ROOT = Path(__file__).resolve().parents[1]
SOURCE_URL = "https://opendata.maps.vic.gov.au/geoserver/wfs"
DATASET_URL = "https://discover.data.vic.gov.au/dataset/vicmap-features-locality-point"
ALIASES = {
    "West St Kilda": "St Kilda West",
    "East St Kilda": "St Kilda East",
    "East Brunswick": "Brunswick East",
    "West Brunswick": "Brunswick West",
    "East Hawthorn": "Hawthorn East",
    "Newcombe": "Newcomb",
    "Wanagaratta": "Wangaratta",
    "Mt Eliza": "Mount Eliza",
    "Mt Martha": "Mount Martha",
    "Bendigo East": "East Bendigo",
    "Newtown": "Newtown (Geelong)",
}
# A regional label/corridor is not a gazetted suburb or a statistical boundary.
# These explicit references are disclosed in the registry and in the map UI.
SPECIAL_COMPONENTS = {
    "CBD-St Kilda Rd": ["Melbourne"],
    "Yarra Ranges": ["Yarra Glen", "Healesville", "Warburton", "Belgrave"],
}
# Public, sourced corridor references supplement Vicmap's named locality points.
# Neither the road segment nor the school represents a statistical-area boundary.
CORRIDOR_REFERENCES = [
    {
        "name": "St Kilda Road · Melbourne Grammar section",
        "source_label": "St Kilda Rd", "lat": -37.834092, "lon": 144.9765773,
        "feature_id": "relation/14632551",
        "source_url": "https://www.openstreetmap.org/relation/14632551",
        "mapping_note": "Public school address on St Kilda Road; corridor reference only.",
    },
    {
        "name": "St Kilda Road · southern section", "source_label": "St Kilda Rd",
        "lat": -37.8620326, "lon": 144.9849742,
        "feature_id": "way/985512486",
        "source_url": "https://www.openstreetmap.org/way/985512486",
        "mapping_note": "OpenStreetMap road-segment reference, not the whole corridor.",
    },
]
REGION_FOCUS = {
    "Geelong": (-38.15, 144.35),
    "Ballarat": (-37.56, 143.85),
    "Bendigo": (-36.76, 144.28),
}


def load_points(cache_file):
    if cache_file.is_file():
        return json.loads(cache_file.read_text(encoding="utf-8"))
    parameters = {
        "service": "WFS", "version": "2.0.0", "request": "GetFeature",
        "typeNames": "open-data-platform:locality_point",
        "outputFormat": "application/json", "srsName": "EPSG:4326",
        "count": 10000,
    }
    response = requests.get(
        SOURCE_URL, params=parameters,
        headers={"User-Agent": "UrbanAtlasLocal/0.5 (+https://github.com/wenruicao01/urban-atlas)"},
        timeout=(5, 25),
    )
    response.raise_for_status()
    payload = response.json()
    if payload.get("numberReturned") != payload.get("numberMatched"):
        raise ValueError("Vicmap source response is incomplete")
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return payload


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=ROOT / "data/processed/rent_v2.csv")
    parser.add_argument("--output", type=Path, default=ROOT / "data/reference/area_locations.json")
    parser.add_argument("--source-cache", type=Path, default=ROOT / "data/cache/geography/vicmap_locality_points.json")
    parser.add_argument("--audit-only", action="store_true")
    args = parser.parse_args()
    areas = pd.read_csv(
        args.input, usecols=["rental_area", "rental_region"], keep_default_na=False
    ).drop_duplicates().sort_values("rental_area")
    if areas["rental_area"].duplicated().any():
        raise ValueError("Rental areas must have an unambiguous region")
    payload = load_points(args.source_cache)
    index = {}
    for feature in payload["features"]:
        properties = feature["properties"]
        if properties["state"] == "VIC":
            index.setdefault(properties["place_name"].casefold(), []).append(feature)
    mappings, unresolved = {}, []
    for row in areas.itertuples(index=False):
        names = SPECIAL_COMPONENTS.get(row.rental_area, row.rental_area.split("-"))
        anchors = []
        for name in names:
            canonical = ALIASES.get(name, name)
            candidates = index.get(canonical.casefold(), [])
            if not candidates:
                unresolved.append((row.rental_area, name, canonical))
                continue
            if row.rental_region in REGION_FOCUS:
                lat, lon = REGION_FOCUS[row.rental_region]
                candidates = sorted(candidates, key=lambda item: (
                    (item["geometry"]["coordinates"][1] - lat) ** 2
                    + (item["geometry"]["coordinates"][0] - lon) ** 2
                ))
            else:
                candidates = sorted(candidates, key=lambda item: (
                    item["properties"]["hierarchy"],
                    item["properties"]["pfi"],
                ))
            selected = candidates[0]
            p = selected["properties"]
            lon, lat = selected["geometry"]["coordinates"]
            anchors.append({
                "name": p["place_name_label"], "canonical_name": p["place_name"], "source_label": name,
                "lat": lat, "lon": lon,
                "pfi": p["pfi"], "name_id": p["name_id"],
                "feature_id": selected["id"], "source_url": DATASET_URL,
                "mapping_note": (
                    f"Source label {name!r} mapped explicitly to {canonical!r}."
                    if name != canonical else ""
                ),
                "candidate_count": len(candidates),
                "selection_rule": (
                    "nearest named point to source region's city"
                    if len(candidates) > 1 and row.rental_region in REGION_FOCUS
                    else "lowest hierarchy, then PFI"
                ),
            })
        if row.rental_area == "CBD-St Kilda Rd":
            anchors.extend(dict(item) for item in CORRIDOR_REFERENCES)
        mappings[row.rental_area] = {
            "rental_region": row.rental_region, "anchors": anchors,
            "kind": "regional_references" if row.rental_area in SPECIAL_COMPONENTS else "named_localities",
        }
    print("Rental areas:", len(mappings))
    print("Anchors:", sum(len(item["anchors"]) for item in mappings.values()))
    print("Unresolved:", unresolved)
    if unresolved:
        raise SystemExit(1)
    for name, mapping in mappings.items():
        for anchor in mapping["anchors"]:
            if anchor.get("candidate_count", 1) > 1:
                print("Disambiguated:", name, anchor)
    if args.audit_only:
        return
    output = {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "rental_area_count": len(mappings),
        "source": {
            "title": "Vicmap Features - Locality Point",
            "url": DATASET_URL, "wfs": SOURCE_URL,
            "licence": "CC BY 4.0",
            "attribution": "© State of Victoria, Vicmap Features - Locality Point",
            "timestamp": payload.get("timeStamp"),
            "source_sha256": hashlib.sha256(args.source_cache.read_bytes()).hexdigest(),
        },
        "coverage_note": "Named locality reference points, not official rental statistical-area boundaries.",
        "supplementary_source": {
            "title": "OpenStreetMap / Photon", "licence": "ODbL 1.0",
            "url": "https://www.openstreetmap.org/copyright",
            "attribution": "© OpenStreetMap contributors",
            "verified_at": "2026-12-12",
            "scope": "Two explicitly labelled St Kilda Road corridor references",
        },
        "areas": mappings,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("Saved:", args.output)


if __name__ == "__main__":
    main()
