"""Re-record the test fixtures from the live public services.

Usage:
    python scripts/record_fixtures.py            # record every fixture
    python scripts/record_fixtures.py --only soil_open_water

This makes one request per fixture (under 10 in total) and writes the raw JSON
response, plus the exact request, to tests/fixtures/. The cache is not used. Tests
never call this script and never touch the network.

The sites are public landmarks: the Washington Monument on the National Mall, Sather
Tower on the UC Berkeley campus, and a point in the open Atlantic Ocean with no soil
survey coverage.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from sitehazard import flood, geocode, seismic, soil  # noqa: E402
from sitehazard.http import Fetcher, ServiceError, ServiceRequest  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures"

MONUMENT_ADDRESS = "2 15th St NW, Washington, DC 20024"
NO_MATCH_ADDRESS = "1 Nowhere Lane, Nonexistent Town, ZZ 00000"
# Sather Tower, UC Berkeley campus
BERKELEY = (37.87207, -122.25779)
# Open Atlantic Ocean, about 170 km east of the Delmarva coast
OPEN_WATER = (38.0, -72.0)


GEOCODE_NAME = "geocode_washington_monument"


def _monument_point() -> tuple[float, float]:
    """Read the recorded geocoder fixture so every monument fixture shares one point."""
    data = json.loads((FIXTURES / f"{GEOCODE_NAME}.json").read_text())["response"]
    coords = data["result"]["addressMatches"][0]["coordinates"]
    return coords["y"], coords["x"]


def record(fetcher: Fetcher, name: str, req: ServiceRequest, description: str) -> bool:
    try:
        res = fetcher.fetch(req)
    except ServiceError as exc:
        print(f"FAILED  {name}: {exc.message}\n        {exc.url}", file=sys.stderr)
        return False
    fixture = {
        "description": description,
        "recorded_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "recorded_live": True,
        "method": req.method,
        "url": res.url,
        "json_body": req.json_body,
        "response": res.data,
    }
    path = FIXTURES / f"{name}.json"
    path.write_text(json.dumps(fixture, indent=2) + "\n", encoding="utf-8")
    print(f"ok      {name} -> {path.relative_to(ROOT)}")
    return True


def jobs() -> dict[str, tuple[ServiceRequest, str]]:
    lat, lon = _monument_point()
    b_lat, b_lon = BERKELEY
    w_lat, w_lon = OPEN_WATER
    return {
        "geocode_no_match": (
            geocode.request_for(NO_MATCH_ADDRESS),
            "Census one-line geocode of an address that does not exist",
        ),
        "seismic_monument_asce722_II_D": (
            seismic.request_for(lat, lon, "asce7-22", "II", "D"),
            "USGS ASCE 7-22, risk category II, site class D, Washington Monument",
        ),
        "seismic_berkeley_asce722_III_C": (
            seismic.request_for(b_lat, b_lon, "asce7-22", "III", "C"),
            "USGS ASCE 7-22, risk category III, site class C, UC Berkeley campus",
        ),
        "seismic_berkeley_asce716_IV_D": (
            seismic.request_for(b_lat, b_lon, "asce7-16", "IV", "D"),
            "USGS ASCE 7-16, risk category IV, site class D, UC Berkeley campus",
        ),
        "soil_monument": (
            soil.request_for(lat, lon),
            "Soil Data Access map unit at the Washington Monument",
        ),
        "soil_open_water": (
            soil.request_for(w_lat, w_lon),
            "Soil Data Access at a point in the open Atlantic Ocean (no survey coverage)",
        ),
        "flood_monument": (
            flood.request_for(lat, lon),
            "FEMA NFHL flood hazard zone at the Washington Monument",
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--only", action="append", help="record only this fixture (repeatable)")
    args = parser.parse_args()

    FIXTURES.mkdir(parents=True, exist_ok=True)
    failures = 0
    with Fetcher(cache=None, retries=1, backoff=2.0) as fetcher:
        # The geocode comes first: the other monument requests use its coordinates.
        if not args.only or GEOCODE_NAME in args.only:
            description = "Census one-line geocode of the Washington Monument address"
            req = geocode.request_for(MONUMENT_ADDRESS)
            if not record(fetcher, GEOCODE_NAME, req, description):
                return 1
        for name, (req, description) in jobs().items():
            if args.only and name not in args.only:
                continue
            failures += not record(fetcher, name, req, description)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
