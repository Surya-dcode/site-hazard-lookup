"""Command line interface: ``sitehazard lookup``."""

from __future__ import annotations

import argparse
import sys
import textwrap
from datetime import timedelta
from pathlib import Path
from typing import Any

from ._version import __version__
from .geocode import GeocodeError
from .http import DEFAULT_TIMEOUT, DiskCache, Fetcher, default_cache_dir
from .models import SiteReport, Sourced
from .report import lookup
from .seismic import RISK_CATEGORIES, SITE_CLASSES, STANDARDS

LABELS: dict[str, dict[str, str]] = {
    "location": {
        "matched_address": "Matched address",
        "latitude": "Latitude",
        "longitude": "Longitude",
    },
    "seismic": {
        "ss": "SS (0.2 s spectral accel.)",
        "s1": "S1 (1.0 s spectral accel.)",
        "sms": "SMS",
        "sm1": "SM1",
        "sds": "SDS",
        "sd1": "SD1",
        "pga": "PGA",
        "pgam": "PGAM",
        "fa": "Fa",
        "fv": "Fv",
        "fpga": "FPGA",
        "sdc": "Seismic design category",
        "ts": "Ts",
        "t0": "T0",
        "tl": "TL",
        "cv": "Cv (vertical coefficient)",
    },
    "soil": {
        "survey_area": "Survey area",
        "survey_version_date": "Survey version date",
        "map_unit_key": "Map unit key",
        "map_unit_symbol": "Map unit symbol",
        "map_unit_name": "Map unit name",
        "component_name": "Main component",
        "component_percent": "Component percent",
        "hydrologic_soil_group": "Hydrologic soil group",
        "drainage_class": "Drainage class",
        "water_table_depth_annual_min": "Water table depth (annual min)",
    },
    "flood": {
        "flood_zone": "Flood zone",
        "zone_subtype": "Zone subtype",
        "special_flood_hazard_area": "Special flood hazard area",
        "static_base_flood_elevation": "Static base flood elevation",
        "firm_id": "FIRM database ID",
    },
}

LABEL_WIDTH = 32


def _format_value(item: Sourced[Any], section_reason: str | None) -> str:
    if item.value is None:
        if section_reason and item.reason == section_reason:
            return "not available (see section note)"
        return f"not available: {item.reason}"
    if isinstance(item.value, bool):
        text = "yes" if item.value else "no"
    elif isinstance(item.value, float) and item.units == "degrees":
        text = f"{item.value:.6f}"
    elif isinstance(item.value, float):
        text = f"{item.value:g}"
    else:
        text = str(item.value)
    return f"{text} {item.units}" if item.units else text


def render_table(report: SiteReport) -> str:
    sources: dict[tuple[str, str], int] = {}
    lines: list[str] = [f"site-hazard-lookup {report.version}", ""]
    lines += textwrap.wrap(report.disclaimer, width=88)

    headers = {
        "location": "LOCATION",
        "seismic": (
            f"SEISMIC  {report.seismic.standard}, risk category {report.seismic.risk_category}, "
            f"site class {report.seismic.site_class}"
        ),
        "soil": "SOIL",
        "flood": "FLOOD ZONE",
    }

    for name, title in headers.items():
        section = getattr(report, name)
        status = getattr(section, "status", None)
        reason = getattr(section, "reason", None)
        lines.append("")
        lines.append(f"{title}  [{status}]" if status else title)
        if name == "location" and section.query:
            lines.append(f"  {'Input address':<{LABEL_WIDTH}}{section.query}")
        if reason:
            for i, chunk in enumerate(textwrap.wrap(reason, width=84)):
                lines.append(("  Note: " if i == 0 else "        ") + chunk)
        for field, label in LABELS[name].items():
            item: Sourced[Any] = getattr(section, field)
            ref = ""
            if item.source_url or item.dataset:
                key = (item.dataset, item.source_url or "")
                ref = f"  [{sources.setdefault(key, len(sources) + 1)}]"
            lines.append(f"  {label:<{LABEL_WIDTH}}{_format_value(item, reason)}{ref}")

    if sources:
        lines += ["", "SOURCES"]
        retrieved = {
            (v.dataset, v.source_url or ""): v.retrieved_at for _, v in report.iter_values()
        }
        for (dataset, url), num in sources.items():
            lines.append(f"  [{num}] {dataset}")
            if url:
                lines.append(f"      {url}")
            when = retrieved.get((dataset, url))
            if when:
                lines.append(f"      retrieved {when.isoformat(timespec='seconds')}")
    return "\n".join(lines)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sitehazard",
        description="Public seismic, soil and flood data for a US site, with sources.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("lookup", help="look up one site by address or coordinates")
    p.add_argument("address", nargs="?", help='one-line US address, for example "..., DC 20024"')
    p.add_argument("--lat", type=float, help="latitude in decimal degrees (WGS84)")
    p.add_argument("--lon", type=float, help="longitude in decimal degrees (WGS84)")
    p.add_argument(
        "--standard", choices=list(STANDARDS), default="asce7-22", help="default: asce7-22"
    )
    p.add_argument("--risk-category", choices=RISK_CATEGORIES, default="II", help="default: II")
    all_classes = sorted({c for classes in SITE_CLASSES.values() for c in classes})
    p.add_argument(
        "--site-class",
        default="D",
        help=f"default: D. One of {', '.join(all_classes)} (BC, CD, DE and Default are 7-22 only)",
    )
    p.add_argument("--json", action="store_true", help="print the full report as JSON")
    p.add_argument("--no-flood", action="store_true", help="skip the FEMA flood zone lookup")
    p.add_argument("--no-cache", action="store_true", help="do not read or write the cache")
    p.add_argument("--refresh", action="store_true", help="ignore cached responses, then update")
    p.add_argument("--cache-dir", type=Path, help=f"default: {default_cache_dir()}")
    p.add_argument(
        "--timeout", type=float, default=DEFAULT_TIMEOUT, help="seconds per request (default 20)"
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    has_coords = args.lat is not None or args.lon is not None
    if args.address and has_coords:
        parser.error("give an address or --lat/--lon, not both")
    if not args.address and (args.lat is None or args.lon is None):
        parser.error("give an address, or both --lat and --lon")

    cache = None
    if not args.no_cache:
        cache = DiskCache(directory=args.cache_dir or default_cache_dir())
        if args.refresh:
            cache.max_age = timedelta(0)

    try:
        with Fetcher(cache=cache, timeout=args.timeout) as fetcher:
            report = lookup(
                args.address,
                lat=args.lat,
                lon=args.lon,
                standard=args.standard,
                risk_category=args.risk_category,
                site_class=args.site_class,
                include_flood=not args.no_flood,
                fetcher=fetcher,
            )
    except GeocodeError as exc:
        print(f"sitehazard: geocoding failed: {exc.message}", file=sys.stderr)
        if exc.url:
            print(f"sitehazard: request: {exc.url}", file=sys.stderr)
        return 2 if exc.no_match else 1
    except ValueError as exc:
        print(f"sitehazard: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(report.model_dump_json(indent=2))
    else:
        print(render_table(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
