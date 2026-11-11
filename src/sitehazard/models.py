"""Typed output models.

Every value in a report is wrapped in ``Sourced``, which records where the value came
from. A value the service did not return is ``None`` and must carry a ``reason``. The
models enforce that rule, so a report with an unexplained gap cannot be built.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ._version import __version__

T = TypeVar("T")

DISCLAIMER = (
    "For early screening only. These values come from public national datasets and are "
    "not a substitute for a licensed engineer, a geotechnical investigation, or a "
    "site-specific study. Confirm every value with the source and the governing code "
    "before using it in design."
)

SectionStatus = Literal["ok", "no_data", "not_available", "skipped"]


class Sourced(BaseModel, Generic[T]):
    """One value plus the record of where it came from."""

    model_config = ConfigDict(frozen=True)

    value: T | None
    units: str | None = None
    source_url: str | None = Field(
        description="The exact request URL that produced this value, or null for user input."
    )
    retrieved_at: datetime | None = Field(
        description="When the response was fetched from the service (UTC)."
    )
    dataset: str
    reason: str | None = Field(
        default=None, description="Why the value is null. Always set when value is null."
    )

    @model_validator(mode="after")
    def _missing_value_needs_reason(self) -> Sourced[T]:
        if self.value is None and not (self.reason and self.reason.strip()):
            raise ValueError("a null value must carry a reason")
        return self


@dataclass(frozen=True)
class Origin:
    """Shared provenance for every value parsed from one response."""

    source_url: str | None
    retrieved_at: datetime | None
    dataset: str

    def value(self, kind: type[T], value: Any, units: str | None = None) -> Sourced[T]:
        return Sourced[kind](  # type: ignore[valid-type]
            value=value,
            units=units,
            source_url=self.source_url,
            retrieved_at=self.retrieved_at,
            dataset=self.dataset,
        )

    def missing(self, kind: type[T], reason: str, units: str | None = None) -> Sourced[T]:
        return Sourced[kind](  # type: ignore[valid-type]
            value=None,
            units=units,
            source_url=self.source_url,
            retrieved_at=self.retrieved_at,
            dataset=self.dataset,
            reason=reason,
        )


class Location(BaseModel):
    query: str | None = Field(description="The address as given, or null for coordinates.")
    matched_address: Sourced[str]
    latitude: Sourced[float]
    longitude: Sourced[float]
    match_count: int | None = Field(
        default=None, description="How many candidates the geocoder returned."
    )


class SeismicDesignValues(BaseModel):
    status: SectionStatus
    reason: str | None = None
    standard: str = Field(description='Reference document, for example "ASCE 7-22".')
    risk_category: str
    site_class: str
    ss: Sourced[float]
    s1: Sourced[float]
    sms: Sourced[float]
    sm1: Sourced[float]
    sds: Sourced[float]
    sd1: Sourced[float]
    pga: Sourced[float]
    pgam: Sourced[float]
    fa: Sourced[float]
    fv: Sourced[float]
    fpga: Sourced[float]
    sdc: Sourced[str]
    ts: Sourced[float]
    t0: Sourced[float]
    tl: Sourced[float]
    cv: Sourced[float]
    service_notes: dict[str, str] = Field(
        default_factory=dict, description="Notes the service attached to values, by key."
    )


class SoilMapUnit(BaseModel):
    status: SectionStatus
    reason: str | None = None
    sda_query: str | None = Field(
        default=None, description="The SQL sent to Soil Data Access for this point."
    )
    survey_area: Sourced[str]
    survey_version_date: Sourced[str]
    map_unit_key: Sourced[str]
    map_unit_symbol: Sourced[str]
    map_unit_name: Sourced[str]
    component_name: Sourced[str]
    component_percent: Sourced[int]
    hydrologic_soil_group: Sourced[str]
    drainage_class: Sourced[str]
    water_table_depth_annual_min: Sourced[int]


class FloodZone(BaseModel):
    status: SectionStatus
    reason: str | None = None
    flood_zone: Sourced[str]
    zone_subtype: Sourced[str]
    special_flood_hazard_area: Sourced[bool]
    static_base_flood_elevation: Sourced[float]
    firm_id: Sourced[str]


class SiteReport(BaseModel):
    tool: str = "site-hazard-lookup"
    version: str = __version__
    generated_at: datetime
    disclaimer: str = DISCLAIMER
    location: Location
    seismic: SeismicDesignValues
    soil: SoilMapUnit
    flood: FloodZone

    def iter_values(self) -> Iterator[tuple[str, Sourced[Any]]]:
        """Yield ``(dotted.path, Sourced)`` for every value in the report."""
        for section_name in ("location", "seismic", "soil", "flood"):
            section = getattr(self, section_name)
            for field_name in type(section).model_fields:
                item = getattr(section, field_name)
                if isinstance(item, Sourced):
                    yield f"{section_name}.{field_name}", item
