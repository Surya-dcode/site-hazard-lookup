"""Run every lookup for one site and assemble the report."""

from __future__ import annotations

from datetime import UTC, datetime

from . import flood, geocode, seismic, soil
from .http import Fetcher
from .models import SiteReport


def lookup(
    address: str | None = None,
    *,
    lat: float | None = None,
    lon: float | None = None,
    standard: str = "asce7-22",
    risk_category: str = "II",
    site_class: str = "D",
    include_flood: bool = True,
    fetcher: Fetcher | None = None,
) -> SiteReport:
    """Look up seismic, soil and flood data for an address or a coordinate pair.

    Raises ``geocode.GeocodeError`` when an address cannot be matched and ``ValueError``
    for bad options. A service that fails does not raise: its section is returned with
    status ``not_available`` and a reason on every value.
    """
    if (address is None) == (lat is None or lon is None):
        raise ValueError("give either an address or both lat and lon")
    seismic.validate_options(standard, risk_category, site_class)

    own_fetcher = fetcher is None
    fetcher = fetcher or Fetcher()
    try:
        if address is not None:
            location = geocode.geocode(fetcher, address)
        else:
            assert lat is not None and lon is not None
            location = geocode.from_coordinates(lat, lon)

        site_lat = location.latitude.value
        site_lon = location.longitude.value
        assert site_lat is not None and site_lon is not None

        return SiteReport(
            generated_at=datetime.now(UTC),
            location=location,
            seismic=seismic.lookup(
                fetcher,
                site_lat,
                site_lon,
                standard=standard,
                risk_category=risk_category,
                site_class=site_class,
            ),
            soil=soil.lookup(fetcher, site_lat, site_lon),
            flood=flood.lookup(fetcher, site_lat, site_lon) if include_flood else flood.skipped(),
        )
    finally:
        if own_fetcher:
            fetcher.close()
