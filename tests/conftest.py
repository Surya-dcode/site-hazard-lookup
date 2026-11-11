from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import respx

from sitehazard.http import Fetcher

FIXTURES = Path(__file__).parent / "fixtures"

MONUMENT_ADDRESS = "2 15th St NW, Washington, DC 20024"
NO_MATCH_ADDRESS = "1 Nowhere Lane, Nonexistent Town, ZZ 00000"
BERKELEY = (37.87207, -122.25779)
OPEN_WATER = (38.0, -72.0)


def load(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def monument_point() -> tuple[float, float]:
    coords = load("geocode_washington_monument")["response"]["result"]["addressMatches"][0][
        "coordinates"
    ]
    return coords["y"], coords["x"]


def route_fixture(router: respx.Router, name: str) -> respx.Route:
    """Answer the exact recorded request (URL with query, and body for POST)."""
    fx = load(name)
    if fx["method"] == "POST":
        route = router.post(fx["url"], json=fx["json_body"])
    else:
        route = router.get(fx["url"])
    route.respond(200, json=fx["response"])
    return route


@pytest.fixture
def router():
    with respx.mock(assert_all_called=False, assert_all_mocked=True) as mock:
        yield mock


@pytest.fixture
def fetcher():
    f = Fetcher(cache=None, backoff=0, sleep=lambda _: None)
    yield f
    f.close()


@pytest.fixture
def monument_routes(router):
    names = [
        "geocode_washington_monument",
        "seismic_monument_asce722_II_D",
        "soil_monument",
        "flood_monument",
    ]
    return {name: route_fixture(router, name) for name in names}
