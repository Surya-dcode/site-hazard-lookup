"""US Census Geocoder: one-line address to coordinates.

Docs: https://geocoding.geo.census.gov/geocoder/Geocoding_Services_API.html
"""

from __future__ import annotations

from typing import Any

from .http import Fetcher, ServiceError, ServiceRequest
from .models import Location, Origin

CENSUS_ONELINE_URL = "https://geocoding.geo.census.gov/geocoder/locations/onelineaddress"
DEFAULT_BENCHMARK = "Public_AR_Current"


class GeocodeError(Exception):
    """The address could not be turned into coordinates."""

    def __init__(self, message: str, url: str | None = None, *, no_match: bool = False) -> None:
        super().__init__(message)
        self.message = message
        self.url = url
        self.no_match = no_match


def request_for(address: str, benchmark: str = DEFAULT_BENCHMARK) -> ServiceRequest:
    return ServiceRequest(
        method="GET",
        url=CENSUS_ONELINE_URL,
        params={"address": address, "benchmark": benchmark, "format": "json"},
    )


def parse(
    address: str, data: Any, *, url: str, retrieved_at: Any, benchmark: str = DEFAULT_BENCHMARK
) -> Location:
    result = data.get("result") if isinstance(data, dict) else None
    if not isinstance(result, dict):
        raise GeocodeError("Census Geocoder response did not contain a 'result' object", url)

    bench = (result.get("input") or {}).get("benchmark") or {}
    bench_name = bench.get("benchmarkName") or benchmark
    origin = Origin(url, retrieved_at, f"US Census Geocoder, benchmark {bench_name}")

    matches = result.get("addressMatches") or []
    if not matches:
        raise GeocodeError(f"no address match for {address!r}", url, no_match=True)

    best = matches[0]
    coords = best.get("coordinates") or {}
    lon, lat = coords.get("x"), coords.get("y")
    if lat is None or lon is None:
        raise GeocodeError("Census Geocoder match had no coordinates", url)

    matched = best.get("matchedAddress")
    return Location(
        query=address,
        matched_address=(
            origin.value(str, matched)
            if matched
            else origin.missing(str, "the geocoder match did not include matchedAddress")
        ),
        latitude=origin.value(float, lat, "degrees"),
        longitude=origin.value(float, lon, "degrees"),
        match_count=len(matches),
    )


def geocode(fetcher: Fetcher, address: str, benchmark: str = DEFAULT_BENCHMARK) -> Location:
    address = address.strip()
    if not address:
        raise GeocodeError("address is empty", no_match=True)
    try:
        res = fetcher.fetch(request_for(address, benchmark))
    except ServiceError as exc:
        raise GeocodeError(f"Census Geocoder not available: {exc.message}", exc.url) from exc
    return parse(address, res.data, url=res.url, retrieved_at=res.retrieved_at, benchmark=benchmark)


def from_coordinates(lat: float, lon: float) -> Location:
    if not -90.0 <= lat <= 90.0:
        raise ValueError(f"latitude {lat} is outside -90..90")
    if not -180.0 <= lon <= 180.0:
        raise ValueError(f"longitude {lon} is outside -180..180")
    origin = Origin(None, None, "user input")
    return Location(
        query=None,
        matched_address=origin.missing(str, "coordinates were given directly; no geocoding"),
        latitude=origin.value(float, lat, "degrees"),
        longitude=origin.value(float, lon, "degrees"),
    )
