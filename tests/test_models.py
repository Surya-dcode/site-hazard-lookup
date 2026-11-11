import httpx
import pytest
from pydantic import ValidationError

from sitehazard import Fetcher, Sourced, geocode, lookup
from sitehazard.http import USER_AGENT

from .conftest import MONUMENT_ADDRESS, load, route_fixture


def test_null_without_reason_is_rejected():
    with pytest.raises(ValidationError, match="must carry a reason"):
        Sourced[float](value=None, source_url=None, retrieved_at=None, dataset="x")
    with pytest.raises(ValidationError):
        Sourced[float](value=None, source_url=None, retrieved_at=None, dataset="x", reason=" ")


def _assert_every_missing_value_has_reason(report):
    seen = 0
    for path, item in report.iter_values():
        seen += 1
        if item.value is None:
            assert item.reason and item.reason.strip(), path
    assert seen == 34


def test_every_missing_value_has_reason_normal_lookup(monument_routes, fetcher):
    report = lookup(MONUMENT_ADDRESS, fetcher=fetcher)
    _assert_every_missing_value_has_reason(report)


def test_every_missing_value_has_reason_when_services_fail(router, fetcher):
    route_fixture(router, "geocode_washington_monument")
    router.route(host="earthquake.usgs.gov").respond(502)
    router.route(host="sdmdataaccess.sc.egov.usda.gov").mock(side_effect=httpx.ConnectError("down"))
    router.route(host="hazards.fema.gov").mock(side_effect=httpx.ReadTimeout("slow"))

    report = lookup(MONUMENT_ADDRESS, fetcher=fetcher)
    assert report.seismic.status == "not_available"
    assert report.soil.status == "not_available"
    assert report.flood.status == "not_available"
    _assert_every_missing_value_has_reason(report)


def test_user_agent_is_polite_and_has_no_email(router, fetcher):
    route = route_fixture(router, "geocode_washington_monument")
    geocode.geocode(fetcher, MONUMENT_ADDRESS)
    sent = route.calls.last.request.headers["User-Agent"]
    assert sent == USER_AGENT
    assert sent.startswith("site-hazard-lookup/")
    assert "github.com/Surya-dcode/site-hazard-lookup" in sent
    assert "@" not in sent


def test_retry_then_success(router):
    fx = load("geocode_washington_monument")
    route = router.get(fx["url"])
    route.side_effect = [httpx.Response(503), httpx.Response(200, json=fx["response"])]
    sleeps = []
    with Fetcher(cache=None, backoff=1.5, sleep=sleeps.append) as f:
        loc = geocode.geocode(f, MONUMENT_ADDRESS)
    assert loc.latitude.value is not None
    assert route.call_count == 2
    assert sleeps == [1.5]
