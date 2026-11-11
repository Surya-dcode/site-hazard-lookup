import httpx

from sitehazard import flood

from .conftest import load, monument_point, route_fixture


def test_monument_flood_zone(router, fetcher):
    route_fixture(router, "flood_monument")
    lat, lon = monument_point()
    result = flood.lookup(fetcher, lat, lon)

    assert result.status == "ok"
    assert result.flood_zone.value == "X"
    assert result.zone_subtype.value == "AREA OF MINIMAL FLOOD HAZARD"
    assert result.special_flood_hazard_area.value is False
    assert result.firm_id.value == "110001"
    assert result.flood_zone.source_url == load("flood_monument")["url"]
    # -9999 is the NFHL "no value" marker; it becomes null with a reason.
    assert result.static_base_flood_elevation.value is None
    assert "-9999" in result.static_base_flood_elevation.reason
    assert result.static_base_flood_elevation.units == "ft"


def test_flood_timeout_is_not_available(router, fetcher):
    route = router.get(url__startswith=flood.NFHL_LAYER_URL).mock(
        side_effect=httpx.ReadTimeout("slow")
    )
    result = flood.lookup(fetcher, *monument_point())

    assert route.call_count == 2
    assert result.status == "not_available"
    assert "timed out after 30 s" in result.reason
    assert result.flood_zone.value is None
    assert result.flood_zone.reason == result.reason


def test_arcgis_error_inside_200_is_not_available(router, fetcher):
    body = {"error": {"code": 500, "message": "Error performing query operation"}}
    router.get(url__startswith=flood.NFHL_LAYER_URL).respond(200, json=body)
    result = flood.lookup(fetcher, *monument_point())
    assert result.status == "not_available"
    assert "Error performing query operation" in result.reason


def test_no_polygon_is_no_data():
    result = flood.parse({"features": []}, url=flood.NFHL_LAYER_URL, retrieved_at=None)
    assert result.status == "no_data"
    assert result.flood_zone.value is None


def test_special_flood_hazard_area_true():
    data = {
        "features": [
            {
                "attributes": {
                    "FLD_ZONE": "AE",
                    "ZONE_SUBTY": None,
                    "SFHA_TF": "T",
                    "STATIC_BFE": 12.0,
                    "DFIRM_ID": "000000",
                }
            }
        ]
    }
    result = flood.parse(data, url=flood.NFHL_LAYER_URL, retrieved_at=None)
    assert result.special_flood_hazard_area.value is True
    assert result.static_base_flood_elevation.value == 12.0
    assert result.zone_subtype.value is None and result.zone_subtype.reason


def test_skipped():
    result = flood.skipped()
    assert result.status == "skipped"
    assert "--no-flood" in result.flood_zone.reason
