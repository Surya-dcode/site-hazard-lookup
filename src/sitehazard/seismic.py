"""USGS Seismic Design Web Services (ASCE 7-22 and ASCE 7-16).

Docs: https://www.usgs.gov/programs/earthquake-hazards/seismic-design-web-services
Values are returned exactly as the service reports them. Nothing is computed here.

The older documented path ``/ws/designmaps/asce7-22.json`` now answers with a 301
redirect to ``/ws/building-codes/asce7-22/calculate``, so the current path is used
directly.
"""

from __future__ import annotations

from typing import Any

from .http import Fetcher, ServiceError, ServiceRequest
from .models import Origin, SeismicDesignValues, Sourced

USGS_BASE = "https://earthquake.usgs.gov/ws/building-codes"

STANDARDS: dict[str, str] = {
    "asce7-22": "ASCE 7-22",
    "asce7-16": "ASCE 7-16",
}

RISK_CATEGORIES = ("I", "II", "III", "IV")

SITE_CLASSES: dict[str, tuple[str, ...]] = {
    "asce7-22": ("A", "B", "BC", "C", "CD", "D", "DE", "E", "Default"),
    "asce7-16": ("A", "B", "C", "D", "E"),
}

# (model field, key in response.data, python type, units)
FIELDS: tuple[tuple[str, str, type, str | None], ...] = (
    ("ss", "ss", float, "g"),
    ("s1", "s1", float, "g"),
    ("sms", "sms", float, "g"),
    ("sm1", "sm1", float, "g"),
    ("sds", "sds", float, "g"),
    ("sd1", "sd1", float, "g"),
    ("pga", "pga", float, "g"),
    ("pgam", "pgam", float, "g"),
    ("fa", "fa", float, None),
    ("fv", "fv", float, None),
    ("fpga", "fpga", float, None),
    ("sdc", "sdc", str, None),
    ("ts", "ts", float, "s"),
    ("t0", "t0", float, "s"),
    ("tl", "tl", float, "s"),
    ("cv", "cv", float, None),
)


def validate_options(standard: str, risk_category: str, site_class: str) -> None:
    if standard not in STANDARDS:
        raise ValueError(f"unknown standard {standard!r}; choose from {', '.join(STANDARDS)}")
    if risk_category not in RISK_CATEGORIES:
        raise ValueError(f"risk category must be one of {', '.join(RISK_CATEGORIES)}")
    if site_class not in SITE_CLASSES[standard]:
        allowed = ", ".join(SITE_CLASSES[standard])
        raise ValueError(f"site class for {STANDARDS[standard]} must be one of {allowed}")


def request_for(
    lat: float, lon: float, standard: str, risk_category: str, site_class: str
) -> ServiceRequest:
    return ServiceRequest(
        method="GET",
        url=f"{USGS_BASE}/{standard}/calculate",
        params={
            "latitude": lat,
            "longitude": lon,
            "riskCategory": risk_category,
            "siteClass": site_class,
            "title": "site-hazard-lookup",
        },
    )


def _empty(
    origin: Origin, reason: str, standard: str, risk_category: str, site_class: str, status: str
) -> SeismicDesignValues:
    values: dict[str, Sourced[Any]] = {
        name: origin.missing(kind, reason, units) for name, _, kind, units in FIELDS
    }
    return SeismicDesignValues(
        status=status,  # type: ignore[arg-type]
        reason=reason,
        standard=STANDARDS[standard],
        risk_category=risk_category,
        site_class=site_class,
        **values,
    )


def parse(
    data: Any,
    *,
    url: str,
    retrieved_at: Any,
    standard: str,
    risk_category: str,
    site_class: str,
) -> SeismicDesignValues:
    response = data.get("response") if isinstance(data, dict) else None
    payload = response.get("data") if isinstance(response, dict) else None
    metadata = response.get("metadata") if isinstance(response, dict) else None
    model = metadata.get("modelVersion") if isinstance(metadata, dict) else None
    dataset = f"USGS Seismic Design Web Services, {STANDARDS[standard]}"
    origin = Origin(url, retrieved_at, f"{dataset} (model {model})" if model else dataset)
    if not isinstance(payload, dict):
        detail = response if isinstance(response, str) else "no response.data object"
        reason = f"USGS service returned no design values: {detail}"
        return _empty(origin, reason, standard, risk_category, site_class, "no_data")

    # Notes the service attaches to a value, for example fv_note: "See Section 11.4.8".
    notes = {
        key.removesuffix("_note"): str(note)
        for key, note in payload.items()
        if key.endswith("_note") and note
    }

    values: dict[str, Sourced[Any]] = {}
    for name, key, kind, units in FIELDS:
        if key not in payload:
            reason = f"the {STANDARDS[standard]} service response does not include '{key}'"
            values[name] = origin.missing(kind, reason, units)
        elif payload[key] is None:
            reason = f"the service returned null for '{key}' at this site and site class"
            if key in notes:
                reason += f" (service note: {notes[key]})"
            values[name] = origin.missing(kind, reason, units)
        else:
            values[name] = origin.value(kind, payload[key], units)

    return SeismicDesignValues(
        status="ok",
        service_notes=notes,
        standard=STANDARDS[standard],
        risk_category=risk_category,
        site_class=site_class,
        **values,
    )


def lookup(
    fetcher: Fetcher,
    lat: float,
    lon: float,
    *,
    standard: str = "asce7-22",
    risk_category: str = "II",
    site_class: str = "D",
) -> SeismicDesignValues:
    validate_options(standard, risk_category, site_class)
    req = request_for(lat, lon, standard, risk_category, site_class)
    try:
        res = fetcher.fetch(req)
    except ServiceError as exc:
        origin = Origin(exc.url, None, f"USGS Seismic Design Web Services, {STANDARDS[standard]}")
        reason = f"USGS service not available: {exc.message}"
        return _empty(origin, reason, standard, risk_category, site_class, "not_available")
    return parse(
        res.data,
        url=res.url,
        retrieved_at=res.retrieved_at,
        standard=standard,
        risk_category=risk_category,
        site_class=site_class,
    )
