"""FEMA National Flood Hazard Layer (NFHL): flood zone at a point.

Service: https://hazards.fema.gov/arcgis/rest/services/public/NFHL/MapServer
Layer 28 is "Flood Hazard Zones" (S_FLD_HAZ_AR). The service is often slow, so any
failure is reported as "not available" with the reason instead of failing the lookup.
"""

from __future__ import annotations

from typing import Any

from .http import Fetcher, ServiceError, ServiceRequest
from .models import FloodZone, Origin, Sourced

NFHL_LAYER_URL = "https://hazards.fema.gov/arcgis/rest/services/public/NFHL/MapServer/28/query"
DATASET = "FEMA National Flood Hazard Layer, Flood Hazard Zones (layer 28)"
FLOOD_TIMEOUT = 30.0
NO_BFE = -9999.0  # NFHL sentinel for "no static base flood elevation"

# (model field, NFHL attribute, python type, units)
FIELDS: tuple[tuple[str, str, type, str | None], ...] = (
    ("flood_zone", "FLD_ZONE", str, None),
    ("zone_subtype", "ZONE_SUBTY", str, None),
    ("special_flood_hazard_area", "SFHA_TF", bool, None),
    ("static_base_flood_elevation", "STATIC_BFE", float, "ft"),
    ("firm_id", "DFIRM_ID", str, None),
)


def _arcgis_error(data: Any) -> str | None:
    if isinstance(data, dict) and "error" in data:
        err = data["error"] or {}
        msg = err.get("message") if isinstance(err, dict) else str(err)
        return f"service error: {msg}"
    return None


def request_for(lat: float, lon: float) -> ServiceRequest:
    return ServiceRequest(
        method="GET",
        url=NFHL_LAYER_URL,
        params={
            "geometry": f"{lon},{lat}",
            "geometryType": "esriGeometryPoint",
            "inSR": "4326",
            "spatialRel": "esriSpatialRelIntersects",
            "outFields": ",".join(attr for _, attr, _, _ in FIELDS),
            "returnGeometry": "false",
            "f": "json",
        },
        timeout=FLOOD_TIMEOUT,
        check=_arcgis_error,
    )


def _empty(origin: Origin, reason: str, status: str) -> FloodZone:
    values: dict[str, Sourced[Any]] = {
        name: origin.missing(kind, reason, units) for name, _, kind, units in FIELDS
    }
    return FloodZone(status=status, reason=reason, **values)  # type: ignore[arg-type]


def skipped() -> FloodZone:
    return _empty(
        Origin(None, None, DATASET), "flood lookup was turned off (--no-flood)", "skipped"
    )


def parse(data: Any, *, url: str, retrieved_at: Any) -> FloodZone:
    origin = Origin(url, retrieved_at, DATASET)
    if not isinstance(data, dict):
        return _empty(origin, "FEMA NFHL not available: unexpected response", "not_available")
    problem = _arcgis_error(data)
    if problem:
        return _empty(origin, f"FEMA NFHL not available: {problem}", "not_available")

    features = data.get("features") or []
    if not features:
        reason = (
            "no NFHL flood hazard area at this point "
            "(FEMA may not have published digital flood maps here)"
        )
        return _empty(origin, reason, "no_data")

    attrs = features[0].get("attributes") or {}
    values: dict[str, Sourced[Any]] = {}
    for name, attr, kind, units in FIELDS:
        raw = attrs.get(attr)
        if attr not in attrs:
            values[name] = origin.missing(kind, f"NFHL response does not include {attr}", units)
        elif raw is None or (isinstance(raw, str) and not raw.strip()):
            values[name] = origin.missing(kind, f"NFHL has no {attr} value at this point", units)
        elif attr == "SFHA_TF":
            if raw in ("T", "F"):
                values[name] = origin.value(bool, raw == "T")
            else:
                values[name] = origin.missing(kind, f"unrecognized SFHA_TF value {raw!r}")
        elif attr == "STATIC_BFE" and float(raw) == NO_BFE:
            reason = "NFHL reports no static base flood elevation (-9999) for this zone"
            values[name] = origin.missing(kind, reason, units)
        else:
            values[name] = origin.value(kind, raw, units)

    return FloodZone(status="ok", **values)


def lookup(fetcher: Fetcher, lat: float, lon: float) -> FloodZone:
    try:
        res = fetcher.fetch(request_for(lat, lon))
    except ServiceError as exc:
        origin = Origin(exc.url, None, DATASET)
        return _empty(origin, f"FEMA NFHL not available: {exc.message}", "not_available")
    return parse(res.data, url=res.url, retrieved_at=res.retrieved_at)
