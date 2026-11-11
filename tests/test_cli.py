import json

import pytest

from sitehazard.cli import main

from .conftest import MONUMENT_ADDRESS, NO_MATCH_ADDRESS, load, monument_point, route_fixture

SECTIONS = {"location", "seismic", "soil", "flood"}
VALUE_KEYS = {"value", "units", "source_url", "retrieved_at", "dataset", "reason"}


def _run_json(capsys, *args):
    code = main(["lookup", *args, "--json", "--no-cache"])
    out = capsys.readouterr().out
    assert code == 0
    return json.loads(out)


def _values(report):
    for section in SECTIONS:
        for name, item in report[section].items():
            if isinstance(item, dict) and "dataset" in item:
                yield f"{section}.{name}", item


def test_cli_json_shape_end_to_end(monument_routes, capsys):
    report = _run_json(capsys, MONUMENT_ADDRESS)

    assert {"tool", "version", "generated_at", "disclaimer", *SECTIONS} <= set(report)
    assert report["tool"] == "site-hazard-lookup"
    assert "not a substitute for a licensed engineer" in report["disclaimer"]
    assert report["location"]["matched_address"]["value"].startswith("2 15TH ST NW")
    assert report["seismic"]["sds"] == {
        "value": 0.13,
        "units": "g",
        "source_url": load("seismic_monument_asce722_II_D")["url"],
        "retrieved_at": report["seismic"]["sds"]["retrieved_at"],
        "dataset": "USGS Seismic Design Web Services, ASCE 7-22 (model v5.0.x)",
        "reason": None,
    }
    assert report["soil"]["map_unit_name"]["value"] == "Udorthents"
    assert report["flood"]["flood_zone"]["value"] == "X"

    values = dict(_values(report))
    assert len(values) == 3 + 16 + 10 + 5
    for path, item in values.items():
        assert set(item) == VALUE_KEYS, path
        if item["value"] is None:
            assert item["reason"], f"{path} is null without a reason"
    for route in monument_routes.values():
        assert route.call_count == 1


def test_cli_table_output(monument_routes, capsys):
    assert main(["lookup", MONUMENT_ADDRESS, "--no-cache"]) == 0
    out = capsys.readouterr().out
    assert "For early screening only." in out
    assert "SEISMIC  ASCE 7-22, risk category II, site class D  [ok]" in out
    assert "SDS" in out and "0.13 g" in out
    assert "Udorthents" in out
    assert "Hydrologic soil group" in out and "not available: SSURGO has no hydgrp" in out
    assert "SOURCES" in out and "https://geocoding.geo.census.gov/" in out


def test_cli_coordinates_and_no_flood(router, capsys):
    for name in ("seismic_monument_asce722_II_D", "soil_monument"):
        route_fixture(router, name)
    lat, lon = monument_point()
    report = _run_json(capsys, "--lat", str(lat), "--lon", str(lon), "--no-flood")

    assert report["location"]["query"] is None
    assert report["location"]["matched_address"]["value"] is None
    assert report["location"]["latitude"]["value"] == lat
    assert report["flood"]["status"] == "skipped"
    assert report["flood"]["flood_zone"]["reason"] == "flood lookup was turned off (--no-flood)"


def test_cli_no_match_exit_code(router, capsys):
    route_fixture(router, "geocode_no_match")
    code = main(["lookup", NO_MATCH_ADDRESS, "--no-cache"])
    err = capsys.readouterr().err
    assert code == 2
    assert "no address match" in err


@pytest.mark.parametrize(
    "args",
    [
        ["lookup"],
        ["lookup", "--lat", "38.9"],
        ["lookup", "somewhere", "--lat", "38.9", "--lon", "-77"],
    ],
)
def test_cli_usage_errors(args):
    with pytest.raises(SystemExit) as info:
        main(args)
    assert info.value.code == 2


def test_cli_rejects_site_class_for_standard(capsys):
    code = main(
        [
            "lookup",
            "--lat",
            "38.9",
            "--lon",
            "-77",
            "--standard",
            "asce7-16",
            "--site-class",
            "BC",
            "--no-cache",
        ]
    )
    assert code == 2
    assert "site class" in capsys.readouterr().err
