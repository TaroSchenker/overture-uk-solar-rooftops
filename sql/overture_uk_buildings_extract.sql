-- Extract Overture Maps Foundation `buildings` footprints for a UK bounding box (example: Central Bristol)
-- Uses Parquet row-group pushdown on the Overture `bbox` struct column to minimise S3 egress.
-- Attribution: Overture Maps Foundation buildings theme (ODbL 1.0 / © OpenStreetMap contributors & CDLA-Permissive-2.0).

INSTALL spatial;
LOAD spatial;
SET s3_region='us-west-2';

COPY (
  SELECT
    id,
    class,
    subtype,
    height,
    num_floors,
    roof_shape,
    roof_orientation,
    roof_direction,
    bbox,
    ST_AsGeoJSON(geometry) AS geometry_geojson,
    ST_Area_Spheroid(ST_FlipCoordinates(geometry)) AS spheroid_area_m2
  FROM read_parquet(
    's3://overturemaps-us-west-2/release/2026-11-18.0/theme=buildings/type=building/*',
    filename=true,
    hive_partitioning=1
  )
  WHERE bbox.xmin >= -2.620000
    AND bbox.xmax <= -2.560000
    AND bbox.ymin >= 51.430000
    AND bbox.ymax <= 51.470000
) TO 'bristol_overture_buildings.parquet' (FORMAT PARQUET, COMPRESSION ZSTD);
