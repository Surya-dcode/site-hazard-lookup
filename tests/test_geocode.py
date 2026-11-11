import httpx
import pytest

from sitehazard import geocode
from sitehazard.geocode import GeocodeError

from .conftest import MONUMENT_ADDRESS, NO_MATCH_ADDRESS, load, route_fixture


def test_geocode_success(router, fetcher):
    route_fixture(router, "geocode_washington_monument")
    loc = geocode.geocode(fetcher, MONUMENT_ADDRESS)

    assert loc.query == MONUMENT_ADDRESS
    assert loc.matched_address.value == "2 15TH ST NW, WASHINGTON, DC, 20005"
    assert loc.latitude.value == pytest.approx(38.889809412571)
    assert loc.longitude.value == pytest.approx(-77.032986205113)
    assert loc.latitude.units == "degrees"
    assert loc.match_count == 1
    assert loc.latitude.source_url == load("geocode_washington_monument")["url"]
    assert loc.latitude.dataset == "US Census Geocoder, benchmark Public_AR_Current"
    assert loc.latitude.retrieved_at is not None


def test_geocode_no_match_fails_clearly(router, fetcher):
    route_fixture(router, "geocode_no_match")
    with pytest.raises(GeocodeError) as info:
        geocode.geocode(fetcher, NO_MATCH_ADDRESS)
    assert info.value.no_match is True
    assert "no address match" in info.value.message
    assert info.value.url == load("geocode_no_match")["url"]


def test_geocode_service_down_is_not_a_no_match(router, fetcher):
    router.get(url__startswith=geocode.CENSUS_ONELINE_URL).mock(
        side_effect=httpx.ConnectError("refused")
    )
    with pytest.raises(GeocodeError) as info:
        geocode.geocode(fetcher, MONUMENT_ADDRESS)
    assert info.value.no_match is False
    assert "not available" in info.value.message


def test_empty_address_is_rejected(fetcher):
    with pytest.raises(GeocodeError):
        geocode.geocode(fetcher, "   ")


def test_coordinates_skip_geocoding_with_reason():
    loc = geocode.from_coordinates(38.8895, -77.0353)
    assert loc.matched_address.value is None
    assert "no geocoding" in loc.matched_address.reason
    assert loc.latitude.dataset == "user input"
    assert loc.latitude.source_url is None


@pytest.mark.parametrize(("lat", "lon"), [(91, 0), (0, 181)])
def test_coordinates_out_of_range(lat, lon):
    with pytest.raises(ValueError):
        geocode.from_coordinates(lat, lon)
