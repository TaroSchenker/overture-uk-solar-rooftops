-- Pure DuckDB SQL rooftop solar PV screening over an Overture Maps buildings Parquet extract
-- Works offline against `uk_overture_buildings_sample.parquet` or any extract from `overture_uk_buildings_extract.sql`.
-- Yields: SolarGridCheck conservative UK regional benchmarks (https://solargridcheck.co.uk/developers)
-- Carbon factor: DESNZ 2026 UK grid electricity factor 0.131 kg CO2e/kWh (UK OGL v3.0)

WITH raw_buildings AS (
  SELECT
    id,
    COALESCE(class, 'unknown') AS building_class,
    LOWER(COALESCE(roof_shape, 'gabled')) AS roof_shape,
    roof_direction,
    bbox.xmin AS xmin,
    bbox.xmax AS xmax,
    bbox.ymin AS ymin,
    bbox.ymax AS ymax,
    (bbox.xmin + bbox.xmax) / 2.0 AS centroid_lon,
    (bbox.ymin + bbox.ymax) / 2.0 AS centroid_lat,
    -- Metric bounding-box proxy area when spheroid_area_m2 is not precomputed
    COALESCE(
      footprint_area_m2,
      ABS((bbox.xmax - bbox.xmin) * 111412.84 * COS(RADIANS((bbox.ymin + bbox.ymax) / 2.0)))
      * ABS((bbox.ymax - bbox.ymin) * 111132.92)
    ) AS area_m2
  FROM read_parquet('src/overture_uk_solar_rooftops/sample_data/uk_overture_buildings_sample.parquet')
),
sized AS (
  SELECT
    *,
    CASE roof_shape
      WHEN 'flat' THEN 0.45
      WHEN 'skillion' THEN 0.55
      WHEN 'hipped' THEN 0.30
      ELSE 0.35
    END AS usable_fraction,
    CASE
      WHEN centroid_lon BETWEEN -0.52 AND 0.34 AND centroid_lat BETWEEN 51.28 AND 51.70 THEN 950.0  -- London
      WHEN centroid_lat < 51.6 AND centroid_lon < -1.7 THEN 985.0                                   -- South West
      WHEN centroid_lat < 52.1 AND centroid_lon >= -1.7 THEN 965.0                                  -- South East
      WHEN centroid_lat >= 55.0 THEN 790.0                                                          -- Scotland
      ELSE 850.0                                                                                    -- Northern / Midlands baseline
    END AS base_yield_kwh_per_kwp
  FROM raw_buildings
)
SELECT
  id,
  building_class,
  roof_shape,
  ROUND(area_m2, 1) AS footprint_area_m2,
  ROUND(area_m2 * usable_fraction * 0.20, 2) AS usable_kwp,
  ROUND(area_m2 * usable_fraction * 0.20 * base_yield_kwh_per_kwp, 1) AS indicative_annual_kwh,
  ROUND(area_m2 * usable_fraction * 0.20 * base_yield_kwh_per_kwp * 0.131, 1) AS desnz_2026_co2_saved_kg
FROM sized
WHERE area_m2 >= 25.0
ORDER BY indicative_annual_kwh DESC;
