# site-hazard-lookup

[![CI](https://github.com/Surya-dcode/site-hazard-lookup/actions/workflows/ci.yml/badge.svg)](https://github.com/Surya-dcode/site-hazard-lookup/actions/workflows/ci.yml)

Screening a building site means pulling seismic design values, soil data and the flood
zone from three separate government services, then keeping track of where each number
came from. site-hazard-lookup does that in one step. Give it a US address or a latitude
and longitude, and it returns the public seismic design values, soil map unit and FEMA
flood zone for that point as typed JSON, with every value carrying the exact request URL
it came from.

> **For early screening only.** The output comes from public national datasets. It is
> not a substitute for a licensed engineer, a geotechnical investigation, a flood zone
> determination or any other site-specific study. Confirm every value with the source
> and the governing code before you use it in design.

## Why

Early site screening usually means visiting several government websites, each with its
own input form, units and response format: the USGS seismic design tool, the NRCS Web
Soil Survey, and the FEMA flood map viewer. Copying values between them is slow, and it
is easy to lose track of where a number came from or when it was pulled.

This tool makes those requests in one step and returns one consistent record. Each value
has the same shape:

```json
{
  "value": 0.13,
  "units": "g",
  "source_url": "https://earthquake.usgs.gov/ws/building-codes/asce7-22/calculate?latitude=38.889809412571&longitude=-77.032986205113&riskCategory=II&siteClass=D&title=site-hazard-lookup",
  "retrieved_at": "2026-11-11T05:56:48Z",
  "dataset": "USGS Seismic Design Web Services, ASCE 7-22 (model v5.0.x)",
  "reason": null
}
```

## The rule: never invent a value

If a service does not return a value, the field is `null` and `reason` says why. The
tool does not fill gaps with defaults, look up a "typical" value, or compute a value the
service did not report. Some examples from real responses:

- ASCE 7-22 responses do not include `pga`, `fa` or `fv`, so those fields are `null` with
  the reason "the ASCE 7-22 service response does not include 'pga'".
- For some ASCE 7-16 sites the service returns `null` for `sm1`, `sd1` and the seismic
  design category, and attaches a note such as "See Section 11.4.8". The tool keeps the
  `null` and copies the note into the reason.
- Urban fill map units often have no hydrologic soil group in SSURGO. The tool says so
  instead of guessing one.
- FEMA uses `-9999` to mean "no static base flood elevation". The tool reports that as
  `null` with a reason instead of passing the number through.
- If a service times out or errors, its whole section has status `not_available` and
  every field in it carries the error as the reason. The other sections still return.

The pydantic model enforces this: a `null` value without a reason fails validation, so a
report with an unexplained gap cannot be built. A test also walks every value in a report
and checks the rule a second time.

## Quick start

You need Python 3.11 or newer.

```bash
git clone https://github.com/Surya-dcode/site-hazard-lookup.git
cd site-hazard-lookup
python -m venv .venv
source .venv/bin/activate
pip install -e .

# Address, default ASCE 7-22, risk category II, site class D
sitehazard lookup "2 15th St NW, Washington, DC 20024"

# Coordinates, full JSON
sitehazard lookup --lat 37.87207 --lon -122.25779 --risk-category III --site-class C --json

# ASCE 7-16 and no flood lookup
sitehazard lookup "2 15th St NW, Washington, DC 20024" --standard asce7-16 --no-flood
```

Options:

| Option | Default | Notes |
|---|---|---|
| `--standard` | `asce7-22` | `asce7-22` or `asce7-16` |
| `--risk-category` | `II` | `I`, `II`, `III` or `IV` |
| `--site-class` | `D` | 7-22: `A B BC C CD D DE E Default`. 7-16: `A B C D E` |
| `--json` | off | Full report as JSON. The default is a readable table |
| `--no-flood` | off | Skip FEMA. The flood section is marked `skipped` |
| `--no-cache` | off | Do not read or write the cache |
| `--refresh` | off | Ignore cached responses and store fresh ones |
| `--cache-dir` | see below | Where cached responses are stored |
| `--timeout` | `20` | Seconds per request (FEMA uses 30) |

Exit codes: `0` success, `2` bad input or no address match, `1` geocoder unavailable.

From Python:

```python
from sitehazard import lookup

report = lookup("2 15th St NW, Washington, DC 20024", risk_category="II", site_class="D")
print(report.seismic.sds.value, report.seismic.sds.units)  # 0.13 g
print(report.soil.hydrologic_soil_group.reason)
print(report.model_dump_json(indent=2))
```

## Example output

The output below is for the Washington Monument's street address. It was produced by
replaying the fixtures in `tests/fixtures/`, which were recorded from the live services
on 2026-11-11. The retrieved times shown are the recording times. Values change when the
agencies update their data, so a live run may differ.

```text
$ sitehazard lookup "2 15th St NW, Washington, DC 20024"
site-hazard-lookup 0.1.0

For early screening only. These values come from public national datasets and are not a
substitute for a licensed engineer, a geotechnical investigation, or a site-specific
study. Confirm every value with the source and the governing code before using it in
design.

LOCATION
  Input address                   2 15th St NW, Washington, DC 20024
  Matched address                 2 15TH ST NW, WASHINGTON, DC, 20005  [1]
  Latitude                        38.889809 degrees  [1]
  Longitude                       -77.032986 degrees  [1]

SEISMIC  ASCE 7-22, risk category II, site class D  [ok]
  SS (0.2 s spectral accel.)      0.15 g  [2]
  S1 (1.0 s spectral accel.)      0.042 g  [2]
  SMS                             0.19 g  [2]
  SM1                             0.088 g  [2]
  SDS                             0.13 g  [2]
  SD1                             0.059 g  [2]
  PGA                             not available: the ASCE 7-22 service response does not include 'pga'  [2]
  PGAM                            0.085 g  [2]
  Fa                              not available: the ASCE 7-22 service response does not include 'fa'  [2]
  Fv                              not available: the ASCE 7-22 service response does not include 'fv'  [2]
  FPGA                            not available: the ASCE 7-22 service response does not include 'fpga'  [2]
  Seismic design category         A  [2]
  Ts                              0.459 s  [2]
  T0                              0.0917 s  [2]
  TL                              8 s  [2]
  Cv (vertical coefficient)       not available: the service returned null for 'cv' at this site and site class  [2]

SOIL  [ok]
  Survey area                     DC001  [3]
  Survey version date             9/11/2026 6:22:34 PM  [3]
  Map unit key                    128658  [3]
  Map unit symbol                 U1  [3]
  Map unit name                   Udorthents  [3]
  Main component                  Udorthents  [3]
  Component percent               100 percent  [3]
  Hydrologic soil group           not available: SSURGO has no hydgrp value for component 'Udorthents'  [3]
  Drainage class                  not available: SSURGO has no drainagecl value for component 'Udorthents'  [3]
  Water table depth (annual min)  not available: SSURGO has no wtdepannmin value for map unit 128658  [3]

FLOOD ZONE  [ok]
  Flood zone                      X  [4]
  Zone subtype                    AREA OF MINIMAL FLOOD HAZARD  [4]
  Special flood hazard area       no  [4]
  Static base flood elevation     not available: NFHL reports no static base flood elevation (-9999) for this zone  [4]
  FIRM database ID                110001  [4]

SOURCES
  [1] US Census Geocoder, benchmark Public_AR_Current
      https://geocoding.geo.census.gov/geocoder/locations/onelineaddress?address=2+15th+St+NW%2C+Washington%2C+DC+20024&benchmark=Public_AR_Current&format=json
      retrieved 2026-11-11T05:55:49+00:00
  [2] USGS Seismic Design Web Services, ASCE 7-22 (model v5.0.x)
      https://earthquake.usgs.gov/ws/building-codes/asce7-22/calculate?latitude=38.889809412571&longitude=-77.032986205113&riskCategory=II&siteClass=D&title=site-hazard-lookup
      retrieved 2026-11-11T05:56:48+00:00
  [3] USDA NRCS Soil Data Access, SSURGO
      https://sdmdataaccess.sc.egov.usda.gov/Tabular/post.rest
      retrieved 2026-11-11T05:56:03+00:00
  [4] FEMA National Flood Hazard Layer, Flood Hazard Zones (layer 28)
      https://hazards.fema.gov/arcgis/rest/services/public/NFHL/MapServer/28/query?geometry=-77.032986205113%2C38.889809412571&geometryType=esriGeometryPoint&inSR=4326&spatialRel=esriSpatialRelIntersects&outFields=FLD_ZONE%2CZONE_SUBTY%2CSFHA_TF%2CSTATIC_BFE%2CDFIRM_ID&returnGeometry=false&f=json
      retrieved 2026-11-11T05:56:03+00:00
```

Two things in this example are worth a closer look. First, the geocoder changed the ZIP
code from 20024 to 20005 and placed the point on 15th Street, a short distance from the
monument itself. That is why the matched address and coordinates are always part of the
output. Second, the soil at this point is mapped as Udorthents (graded and filled ground), which has no
hydrologic group or drainage class in SSURGO, so those fields are `null` with a reason.

## Data sources

All four services are free, public and need no API key.

| Section | Service | Request | Update notes |
|---|---|---|---|
| Location | [US Census Geocoder](https://geocoding.geo.census.gov/geocoder/) ([API docs](https://geocoding.geo.census.gov/geocoder/Geocoding_Services_API.html)) | `GET /geocoder/locations/onelineaddress`, benchmark `Public_AR_Current` | Address ranges come from Census TIGER data and are refreshed periodically. The benchmark name is recorded in `dataset`. Coordinates are interpolated along a street segment. |
| Seismic | [USGS Seismic Design Web Services](https://www.usgs.gov/programs/earthquake-hazards/seismic-design-web-services) | `GET /ws/building-codes/{asce7-22,asce7-16}/calculate` with `riskCategory` and `siteClass` | Each standard uses the hazard model it adopted. The model version reported by the service (for example `v5.0.x` for 7-22) is recorded in `dataset`. The older `/ws/designmaps/asce7-22.json` path now redirects to this one. |
| Soil | [USDA NRCS Soil Data Access](https://sdmdataaccess.sc.egov.usda.gov/) ([help](https://sdmdataaccess.sc.egov.usda.gov/WebServiceHelp.aspx)) | `POST /Tabular/post.rest` with a SQL query using `SDA_Get_Mukey_from_intersection_with_WktWgs84` | SSURGO is refreshed each year (around October 1) with survey area updates in between. The survey area and its version date are in the output, and the SQL is in `soil.sda_query`. |
| Flood | [FEMA National Flood Hazard Layer](https://www.fema.gov/flood-maps/national-flood-hazard-layer) ([REST service](https://hazards.fema.gov/arcgis/rest/services/public/NFHL/MapServer)) | `GET .../NFHL/MapServer/28/query`, point intersect on layer 28 (Flood Hazard Zones) | Updated as new flood maps and map revisions take effect. The FIRM database ID is in the output. The service is often slow; a failure gives `not_available` with the reason. |

The fields returned:

- **Seismic**: `ss`, `s1`, `sms`, `sm1`, `sds`, `sd1`, `pga`, `pgam`, `fa`, `fv`, `fpga`,
  `sdc`, `ts`, `t0`, `tl`, `cv`, plus any `*_note` text the service attached
  (`service_notes`). Accelerations are in `g`, periods in `s`. Values are copied
  unchanged. The design spectra arrays in the response are not included.
- **Soil**: survey area and version date, map unit key, symbol and name, and for the main
  component (the major component with the highest representative percent): name,
  percent, hydrologic soil group and drainage class. It also includes the map unit's
  minimum annual depth to the water table, in cm.
- **Flood**: flood zone, zone subtype, whether the point is in a special flood hazard
  area, static base flood elevation in ft, and FIRM database ID.

## How requests are made

- Each request times out after 20 s (30 s for FEMA). Timeouts, connection errors, HTTP
  429 and HTTP 5xx get one retry with backoff. Other HTTP errors are not retried.
- Every request sends a User-Agent of the form
  `site-hazard-lookup/0.1.0 (+https://github.com/Surya-dcode/site-hazard-lookup)`.
- Responses go into an on-disk cache keyed by method, exact URL and request body, so a
  repeated lookup does not call the services again. Entries expire after 30 days. A cached value keeps its
  original `retrieved_at`. Only successful responses are cached. The cache lives in
  `$SITEHAZARD_CACHE_DIR`, or `$XDG_CACHE_HOME/sitehazard`, or `~/.cache/sitehazard`.

## Limitations

- It works for US locations only. The services cover the United States and, for some datasets, its territories.
- Values are for a single point rather than a parcel or a footprint, and a soil or flood
  boundary may lie close to that point.
- Geocoded coordinates are interpolated along the street and can be tens of meters from
  the building. Use `--lat` and `--lon` when you know the exact point.
- The tool does not determine the site class; you choose it. A soil map unit is not a
  site class: SSURGO describes roughly the top 2 m of soil at survey scale and says
  nothing about the deeper profile that site class depends on.
- A missing NFHL polygon can mean FEMA has not published digital flood maps for the area.
  Preliminary and pending maps are not included. The output is not an official flood
  zone determination.
- The main soil component is chosen by representative percent, so a map unit with
  several components of similar size is summarized by just one of them.

## Disclaimer

This project is for early screening and education only. The data comes from public
government services that can be incomplete, out of date or wrong for a given site, and
this tool may have bugs. It is not a substitute for a licensed engineer, a geotechnical
investigation, a flood zone determination, or any other site-specific study, and it must
not be used as the basis for design or permitting decisions. The software is provided
"as is" under the MIT License, without warranty of any kind.

## Running tests

```bash
pip install -e ".[dev]"
ruff check .
ruff format --check .
pytest
```

Tests make no network calls. They replay the JSON responses in `tests/fixtures/` through
[respx](https://lundberg.github.io/respx/). Each fixture stores the exact request URL,
the request body (for Soil Data Access) and the time it was recorded.

To re-record the fixtures from the live services (8 requests):

```bash
python scripts/record_fixtures.py
python scripts/record_fixtures.py --only soil_open_water
```

Re-recording can change values that the tests assert, for example after an annual SSURGO
refresh. Review the diff and update the tests to match.

The fixture sites are public landmarks: the Washington Monument, Sather Tower on the UC
Berkeley campus, and a point in the open Atlantic Ocean that has no soil survey coverage.

## License

MIT. See [LICENSE](LICENSE).
