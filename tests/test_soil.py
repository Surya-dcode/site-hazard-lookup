import httpx

from sitehazard import soil

from .conftest import OPEN_WATER, load, monument_point, route_fixture


def test_monument_map_unit(router, fetcher):
    route_fixture(router, "soil_monument")
    lat, lon = monument_point()
    result = soil.lookup(fetcher, lat, lon)

    assert result.status == "ok"
    assert result.survey_area.value == "DC001"
    assert result.map_unit_key.value == "128658"
    assert result.map_unit_symbol.value == "U1"
    assert result.map_unit_name.value == "Udorthents"
    assert result.component_name.value == "Udorthents"
    assert result.component_percent.value == 100
    assert result.component_percent.units == "percent"
    assert result.component_percent.source_url == soil.SDA_URL
    assert result.sda_query == load("soil_monument")["json_body"]["query"]
    # SSURGO has no rating for these on this component; nothing is guessed.
    for item in (result.hydrologic_soil_group, result.drainage_class):
        assert item.value is None
        assert "Udorthents" in item.reason
    assert result.water_table_depth_annual_min.value is None
    assert result.water_table_depth_annual_min.units == "cm"
    assert "128658" in result.water_table_depth_annual_min.reason


def test_point_over_open_water_has_no_soil_data(router, fetcher):
    route_fixture(router, "soil_open_water")
    result = soil.lookup(fetcher, *OPEN_WATER)

    assert result.status == "no_data"
    assert "open water" in result.reason
    assert result.map_unit_name.value is None
    assert result.map_unit_name.reason == result.reason


def test_query_puts_longitude_first():
    query = soil.build_query(38.5, -77.25)
    assert "point(-77.250000 38.500000)" in query
    assert "majcompflag = 'Yes'" in query


def test_parse_numeric_strings_and_main_component():
    data = {
        "Table": [
            [
                "areasymbol",
                "saverest",
                "mukey",
                "musym",
                "muname",
                "compname",
                "comppct_r",
                "hydgrp",
                "drainagecl",
                "wtdepannmin",
            ],
            ["XX001", "1/1/2026", "1", "A", "Loam 0-2%", "Loam", "85", "B", "Well drained", "152"],
        ]
    }
    result = soil.parse(data, url=soil.SDA_URL, retrieved_at=None)
    assert result.component_percent.value == 85
    assert result.hydrologic_soil_group.value == "B"
    assert result.water_table_depth_annual_min.value == 152


def test_service_unavailable(router, fetcher):
    router.post(soil.SDA_URL).mock(side_effect=httpx.ConnectError("down"))
    result = soil.lookup(fetcher, *OPEN_WATER)
    assert result.status == "not_available"
    assert result.reason.startswith("Soil Data Access not available")
