"""Offline checks of the complete sourced area-to-map registry."""

import json

import pytest

from src.area_locations import REGISTRY_PATH, load_area_locations


def test_all_areas_have_distinct_sourced_references():
    registry = load_area_locations()
    assert len(registry["areas"]) == 146
    assert sum(len(area["anchors"]) for area in registry["areas"].values()) == 219
    assert registry["source"]["licence"] == "CC BY 4.0"
    assert len(registry["source"]["source_sha256"]) == 64
    for name, area in registry["areas"].items():
        assert area["kind"] in {"named_localities", "regional_references"}
        for anchor in area["anchors"]:
            assert anchor["feature_id"]
            assert anchor["source_label"]
            # A missing area must never silently borrow Clayton's position.
            if name != "Clayton":
                assert (anchor["lat"], anchor["lon"]) != (
                    registry["areas"]["Clayton"]["anchors"][0]["lat"],
                    registry["areas"]["Clayton"]["anchors"][0]["lon"],
                )


def test_combined_areas_retain_every_named_component():
    areas = load_area_locations()["areas"]
    assert [point["name"] for point in areas["Burwood-Ashburton"]["anchors"]] == ["Burwood", "Ashburton"]
    assert [point["name"] for point in areas["Dromana-Portsea"]["anchors"]] == ["Dromana", "Portsea"]
    assert len(areas["Bundoora-Greensborough-Hurstbridge"]["anchors"]) == 3
    assert areas["Yarra Ranges"]["kind"] == "regional_references"
    assert len(areas["Yarra Ranges"]["anchors"]) == 4
    assert areas["CBD-St Kilda Rd"]["kind"] == "regional_references"
    assert len(areas["CBD-St Kilda Rd"]["anchors"]) == 3


@pytest.mark.parametrize(("area", "canonical"), [
    ("Newtown", "Newtown (Geelong)"),
    ("Wanagaratta", "Wangaratta"),
    ("East Brunswick", "Brunswick East"),
    ("Geelong-Newcombe", "Newcomb"),
    ("Flora Hill-Bendigo East", "East Bendigo"),
])
def test_source_labels_preserved_and_aliases_explicit(area, canonical):
    mapping = load_area_locations()["areas"][area]
    anchor = next(point for point in mapping["anchors"] if point["canonical_name"].casefold() == canonical.casefold())
    assert anchor["mapping_note"]
    if area == "Newtown":
        assert -38.2 < anchor["lat"] < -38.1
        assert 144.3 < anchor["lon"] < 144.4


@pytest.mark.parametrize("fault", ["missing_area", "invalid_coordinate", "duplicate_point"])
def test_invalid_registry_fails_without_fallback(tmp_path, fault):
    registry = json.loads(REGISTRY_PATH.read_text())
    if fault == "missing_area":
        del registry["areas"]["Clayton"]
    elif fault == "invalid_coordinate":
        registry["areas"]["Clayton"]["anchors"][0]["lat"] = float("nan")
    else:
        point = registry["areas"]["Clayton"]["anchors"][0]
        registry["areas"]["Clayton"]["anchors"].append(point)
    path = tmp_path / "invalid.json"
    path.write_text(json.dumps(registry))
    with pytest.raises(ValueError):
        load_area_locations(path)
