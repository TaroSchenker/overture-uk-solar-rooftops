# overture-uk-solar-rooftops

DuckDB + Python toolkit and reproducible SQL guide for screening UK rooftop solar PV potential directly from [Overture Maps Foundation](https://overturemaps.org/) `buildings` footprints, computing roof footprint area, orientation heuristics, usable array capacity (`kWp`), regional annual yield (`kWh/yr`), and **DESNZ 2026** carbon savings (`0.131 kg CO2e/kWh`, UK OGL v3.0).

Maintained by [SolarGridCheck](https://solargridcheck.co.uk/developers) ([solargridcheck.co.uk](https://solargridcheck.co.uk/)).

## Why Overture Maps + DuckDB for UK Rooftop Solar Screening?

Overture Maps publishes global building footprints as cloud-native GeoParquet on S3 with `bbox` struct columns, `roof_shape`, `roof_orientation`, `roof_direction`, `class`, and `height` attributes. Using DuckDB's Parquet row-group pushdown, you can extract a UK town or industrial estate in seconds with **zero API keys and zero paid mapping APIs**, then estimate indicative rooftop capacity and UK regional output offline.

## Quick Start (Offline Sample — Zero Network Required)

```bash
pip install -e .
overture-uk-solar screen --sample
```

Or in Python:

```python
from overture_uk_solar_rooftops import screen_sample

result = screen_sample(only_viable=True)
print(result["totals"])
for row in result["regional_summary"]:
    print(row)
```

## Extracting Live UK Footprints from Overture Maps S3 in DuckDB

Generate a bounding-box DuckDB spatial query for any UK area:

```bash
overture-uk-solar sql --xmin -2.62 --ymin 51.43 --xmax -2.56 --ymax 51.47 --release 2026-11-18.0
```

See [`sql/overture_uk_buildings_extract.sql`](sql/overture_uk_buildings_extract.sql) for the full S3 extract query and [`sql/screen_rooftops_duckdb.sql`](sql/screen_rooftops_duckdb.sql) for a pure-SQL DuckDB screening query that runs directly on either live extracts or the bundled offline fixture (`src/overture_uk_solar_rooftops/sample_data/uk_overture_buildings_sample.parquet`).

## Screening Methodology

1. **Metric Footprint Area (`m²`):** Computes WGS84 polygon area in local tangent-plane metric coordinates (or DuckDB `spatial` `ST_Area_Spheroid` on live S3 extracts). Footprints under `25 m²` or `< 1.5 kWp` usable capacity are flagged `viable: false`.
2. **Roof Shape & Orientation Heuristics:**
   - Uses Overture's `roof_shape` (`flat`: `45%` usable at `15°` south-racked tilt; `skillion`: `55%` at `20°`; `gabled`: `35%` single best-aspect plane at `35°`; `hipped`: `30%` at `35°`).
   - Respects explicit `roof_direction` when present; otherwise applies a longest-wall ridge heuristic (adjusted by `roof_orientation = 'across'` where tagged) to select the most south-facing slope normal.
3. **Usable Array Capacity (`kWp`):** `usable_roof_area_m2 × 0.20 kWp/m²` (~440 Wp panels with row/edge setbacks).
4. **UK Regional Annual Yield & Carbon Savings:** Joins each building centroid to SolarGridCheck's 12 conservative UK regional benchmarks (`790–985 kWh/kWp/yr`), applies pitch and azimuth multipliers, classifies domestic (`< 15 kWp`) vs commercial (`>= 15 kWp`) tariff tiers, and computes annual CO2e offset at **DESNZ 2026 `0.131 kg CO2e/kWh`**.

## Data Sources, `dataAsOf` & Licences

- **Overture Maps Foundation (`buildings` theme, release `2026-11-18.0`, schema `v2.0.0`):** Incorporates data derived from OpenStreetMap (**ODbL 1.0**, © OpenStreetMap contributors) and open building sources under **CDLA-Permissive-2.0**. See [Overture Maps Attribution](https://docs.overturemaps.org/attribution/) and `NOTICE`.
- **DESNZ UK Government GHG Conversion Factors 2026 (`0.131 kg CO2e/kWh`, published June 2026):** *Contains public sector information licensed under the Open Government Licence v3.0 (UK OGL v3.0).*
- **Regional solar benchmarks & tariffs:** SolarGridCheck conservative UK regional benchmarks (compared with PVGIS 5.3 on 11 December 2026); the Ofgem price cap for the date, Great Britain Direct Debit average, 0% VAT (Oct–Dec 2026 `26.32p/kWh`, Jan–Mar 2027 `32.69p/kWh`; from 1 April 2027 this version gives no domestic money figures until a release adds the next period); Ofgem's average SEG payment (`13p/kWh`: 13.2p for solar up to 4 kW, April 2025 to March 2026, calculated from the SEG annual report and rounded down); commercial rates (`25p/kWh` import, `5p/kWh` export) are SolarGridCheck's own assumptions. Contains Ofgem information © Crown copyright, licensed under the [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/).
- **Northern Ireland:** capacity, generation and CO2e only. `estimated_annual_benefit_gbp` is `None`, because the price cap and the SEG cover Great Britain. Totals add up the buildings that have a figure, and `metadata.buildingsWithoutBenefit` counts the rest.
- **Zero scraped installer lists, zero Ordnance Survey PAF address data, and zero DNO substation datasets.**
- **Code licence:** MIT (`LICENSE`).

## Disclaimer

Indicative rooftop solar screening estimate only — not a formal quote, structural survey, live grid capacity check, connection offer, valuation, or financial, tax, or legal advice. SolarGridCheck ([solargridcheck.co.uk](https://solargridcheck.co.uk/)) provides an independent online preliminary screen and reference data — it is not a solar developer, installer, land agent, or regulated adviser.
