"""USDA NRCS Soil Data Access (SDA): the SSURGO map unit at a point.

Docs: https://sdmdataaccess.sc.egov.usda.gov/WebServiceHelp.aspx
The main component is the major component with the highest representative percent.
"""

from __future__ import annotations

from typing import Any

from .http import Fetcher, ServiceError, ServiceRequest
from .models import Origin, SoilMapUnit, Sourced

SDA_URL = "https://sdmdataaccess.sc.egov.usda.gov/Tabular/post.rest"
DATASET = "USDA NRCS Soil Data Access, SSURGO"

# (model field, SDA column, python type, units)
FIELDS: tuple[tuple[str, str, type, str | None], ...] = (
    ("survey_area", "areasymbol", str, None),
    ("survey_version_date", "saverest", str, None),
    ("map_unit_key", "mukey", str, None),
    ("map_unit_symbol", "musym", str, None),
    ("map_unit_name", "muname", str, None),
    ("component_name", "compname", str, None),
    ("component_percent", "comppct_r", int, "percent"),
    ("hydrologic_soil_group", "hydgrp", str, None),
    ("drainage_class", "drainagecl", str, None),
    ("water_table_depth_annual_min", "wtdepannmin", int, "cm"),
)

COMPONENT_COLUMNS = {"compname", "comppct_r", "hydgrp", "drainagecl"}


def build_query(lat: float, lon: float) -> str:
    # WKT takes longitude first. Values are floats, so string formatting is safe here.
    point = f"point({float(lon):.6f} {float(lat):.6f})"
    return (
        "SELECT TOP 1 l.areasymbol, sc.saverest, mu.mukey, mu.musym, mu.muname, "
        "c.compname, c.comppct_r, c.hydgrp, c.drainagecl, ma.wtdepannmin "
        "FROM mapunit AS mu "
        "INNER JOIN legend AS l ON l.lkey = mu.lkey "
        "LEFT JOIN sacatalog AS sc ON sc.areasymbol = l.areasymbol "
        "LEFT JOIN muaggatt AS ma ON ma.mukey = mu.mukey "
        "LEFT JOIN component AS c ON c.mukey = mu.mukey AND c.majcompflag = 'Yes' "
        "WHERE mu.mukey IN "
        f"(SELECT mukey FROM SDA_Get_Mukey_from_intersection_with_WktWgs84('{point}')) "
        "ORDER BY c.comppct_r DESC, mu.mukey"
    )


def request_for(lat: float, lon: float) -> ServiceRequest:
    return ServiceRequest(
        method="POST",
        url=SDA_URL,
        json_body={"query": build_query(lat, lon), "format": "JSON+COLUMNNAME"},
    )


def _empty(origin: Origin, reason: str, query: str | None, status: str) -> SoilMapUnit:
    values: dict[str, Sourced[Any]] = {
        name: origin.missing(kind, reason, units) for name, _, kind, units in FIELDS
    }
    return SoilMapUnit(status=status, reason=reason, sda_query=query, **values)  # type: ignore[arg-type]


def _rows(data: Any) -> list[dict[str, Any]]:
    table = data.get("Table") if isinstance(data, dict) else None
    if not table or len(table) < 2:
        return []
    header, *rows = table
    return [dict(zip(header, row, strict=False)) for row in rows]


def parse(data: Any, *, url: str, retrieved_at: Any, query: str | None = None) -> SoilMapUnit:
    origin = Origin(url, retrieved_at, DATASET)
    rows = _rows(data)
    if not rows:
        reason = (
            "Soil Data Access returned no SSURGO map unit at this point "
            "(the point may be over open water or outside surveyed areas)"
        )
        return _empty(origin, reason, query, "no_data")

    row = rows[0]
    values: dict[str, Sourced[Any]] = {}
    for name, column, kind, units in FIELDS:
        raw = row.get(column)
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            if column in COMPONENT_COLUMNS and row.get("compname") is None:
                reason = "this map unit has no major component in SSURGO"
            elif column in COMPONENT_COLUMNS:
                reason = f"SSURGO has no {column} value for component '{row['compname']}'"
            else:
                reason = f"SSURGO has no {column} value for map unit {row.get('mukey')}"
            values[name] = origin.missing(kind, reason, units)
        else:
            values[name] = origin.value(kind, kind(raw), units)

    return SoilMapUnit(status="ok", sda_query=query, **values)


def lookup(fetcher: Fetcher, lat: float, lon: float) -> SoilMapUnit:
    req = request_for(lat, lon)
    query = req.json_body["query"] if req.json_body else None
    try:
        res = fetcher.fetch(req)
    except ServiceError as exc:
        origin = Origin(exc.url, None, DATASET)
        return _empty(
            origin, f"Soil Data Access not available: {exc.message}", query, "not_available"
        )
    return parse(res.data, url=res.url, retrieved_at=res.retrieved_at, query=query)
