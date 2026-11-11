import httpx
import pytest

from sitehazard import seismic

from .conftest import BERKELEY, load, monument_point, route_fixture


def test_monument_asce722_risk_ii_site_d(router, fetcher):
    route_fixture(router, "seismic_monument_asce722_II_D")
    lat, lon = monument_point()
    result = seismic.lookup(
        fetcher, lat, lon, standard="asce7-22", risk_category="II", site_class="D"
    )

    assert result.status == "ok"
    assert (result.standard, result.risk_category, result.site_class) == ("ASCE 7-22", "II", "D")
    assert result.ss.value == 0.15 and result.ss.units == "g"
    assert result.s1.value == 0.042
    assert result.sds.value == 0.13
    assert result.sd1.value == 0.059
    assert result.sdc.value == "A" and result.sdc.units is None
    assert result.ts.units == "s"
    assert result.sds.source_url == load("seismic_monument_asce722_II_D")["url"]
    assert result.sds.dataset == "USGS Seismic Design Web Services, ASCE 7-22 (model v5.0.x)"
    # ASCE 7-22 responses do not include these, so they stay null with a reason.
    for missing in (result.pga, result.fa, result.fv):
        assert missing.value is None
        assert "does not include" in missing.reason


def test_berkeley_asce722_risk_iii_site_c(router, fetcher):
    route_fixture(router, "seismic_berkeley_asce722_III_C")
    result = seismic.lookup(fetcher, *BERKELEY, risk_category="III", site_class="C")

    assert result.status == "ok"
    assert result.ss.value == 2.57
    assert result.sms.value == 2.67
    assert result.sm1.value == 1.33
    assert result.sdc.value == "E"


def test_berkeley_asce716_keeps_service_nulls_and_notes(router, fetcher):
    route_fixture(router, "seismic_berkeley_asce716_IV_D")
    result = seismic.lookup(
        fetcher, *BERKELEY, standard="asce7-16", risk_category="IV", site_class="D"
    )

    assert result.standard == "ASCE 7-16"
    assert result.pga.value == 0.944
    assert result.fa.value == 1.0
    assert result.cv.value == 1.5
    # The service returns null here; the value is not filled in or computed.
    for name in ("sm1", "sd1", "sdc", "fv"):
        item = getattr(result, name)
        assert item.value is None
        assert "returned null" in item.reason
    assert "See Section 11.4.8" in result.fv.reason
    assert result.service_notes == {"fv": "See Section 11.4.8"}


def test_service_error_marks_section_not_available(router, fetcher):
    route = router.get(url__startswith=seismic.USGS_BASE).respond(503, text="busy")
    result = seismic.lookup(fetcher, *BERKELEY)

    assert route.call_count == 2  # first try plus one retry
    assert result.status == "not_available"
    assert "HTTP 503" in result.reason
    assert all(getattr(result, n).value is None for n, *_ in seismic.FIELDS)
    assert result.sds.reason == result.reason


def test_bad_request_is_not_retried(router, fetcher):
    route = router.get(url__startswith=seismic.USGS_BASE).respond(400, json={"error": "bad"})
    result = seismic.lookup(fetcher, *BERKELEY)
    assert route.call_count == 1
    assert result.status == "not_available"


def test_timeout_reported(router, fetcher):
    router.get(url__startswith=seismic.USGS_BASE).mock(side_effect=httpx.ReadTimeout("slow"))
    result = seismic.lookup(fetcher, *BERKELEY)
    assert "timed out" in result.reason


@pytest.mark.parametrize(
    ("standard", "risk", "site"),
    [("asce7-16", "II", "BC"), ("asce7-22", "V", "D"), ("asce7-10", "II", "D")],
)
def test_invalid_options_rejected(standard, risk, site):
    with pytest.raises(ValueError):
        seismic.validate_options(standard, risk, site)
