"""Reviewed reference points for the original rental statistical-area labels."""

from __future__ import annotations

import json
from pathlib import Path

if __package__:
    from .nearby import validate_point
else:
    from nearby import validate_point


REGISTRY_PATH = Path(__file__).resolve().parents[1] / "data/reference/area_locations.json"


def load_area_locations(path=REGISTRY_PATH):
    """Fail visibly on incomplete geography; never substitute a default suburb."""
    registry = json.loads(Path(path).read_text(encoding="utf-8"))
    areas = registry.get("areas", {})
    if (
        registry.get("schema_version") != 1
        or registry.get("rental_area_count") != len(areas)
        or len(areas) != 146
    ):
        raise ValueError("The area location registry must contain all 146 rental areas")
    for name, area in areas.items():
        anchors = area.get("anchors", [])
        if not name or not area.get("rental_region") or not 1 <= len(anchors) <= 4:
            raise ValueError(f"Invalid area location: {name}")
        positions = set()
        for anchor in anchors:
            lat, lon, _ = validate_point(anchor["lat"], anchor["lon"])
            if not anchor.get("name") or not anchor.get("source_url", "").startswith("https://"):
                raise ValueError(f"Unsourced area location: {name}")
            if (lat, lon) in positions:
                raise ValueError(f"Duplicate area reference: {name}")
            positions.add((lat, lon))
    return registry
