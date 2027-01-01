"""DuckDB + Python rooftop solar screening pipeline for Overture Maps buildings."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import duckdb

from .model import (
    CO2_KG_PER_KWH,
    DEFAULT_OVERTURE_RELEASE,
    ESTIMATE_DISCLAIMER,
    OGL_V3_ATTRIBUTION,
    OVERTURE_ATTRIBUTION,
    estimate_rooftop_solar,
    polygon_ring_metrics_wgs84,
    sum_benefit_gbp,
    tariff_metadata,
)

SAMPLE_DATA_DIR = Path(__file__).resolve().parent / "sample_data"
SAMPLE_PARQUET_PATH = SAMPLE_DATA_DIR / "uk_overture_buildings_sample.parquet"
SAMPLE_GEOJSON_PATH = SAMPLE_DATA_DIR / "uk_overture_buildings_sample.geojson"


def build_overture_s3_extract_sql(
    xmin: float,
    ymin: float,
    xmax: float,
    ymax: float,
    release: str = DEFAULT_OVERTURE_RELEASE,
    output_parquet: str = "uk_overture_buildings.parquet",
) -> str:
    """Generate a DuckDB spatial SQL query to extract Overture Maps UK buildings from S3.

    Uses Overture's bbox struct columns for Parquet row-group pushdown before reading
    polygon geometries, minimising S3 byte transfer with zero API keys or paid services.
    """
    if not (xmin < xmax and ymin < ymax):
        raise ValueError("Invalid bbox: expected xmin < xmax and ymin < ymax")
    s3_uri = f"s3://overturemaps-us-west-2/release/{release}/theme=buildings/type=building/*"
    return f"""-- Extract Overture Maps buildings footprints for a UK bounding box via DuckDB spatial
-- Overture Maps data attribution: ODbL 1.0 (© OpenStreetMap contributors) & CDLA-Permissive-2.0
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
  FROM read_parquet('{s3_uri}', filename=true, hive_partitioning=1)
  WHERE bbox.xmin >= {xmin:.6f}
    AND bbox.xmax <= {xmax:.6f}
    AND bbox.ymin >= {ymin:.6f}
    AND bbox.ymax <= {ymax:.6f}
) TO '{output_parquet}' (FORMAT PARQUET, COMPRESSION ZSTD);
"""


def _extract_exterior_ring(geometry: Dict[str, Any]) -> Sequence[Sequence[float]]:
    gtype = geometry.get("type")
    coords = geometry.get("coordinates")
    if gtype == "Polygon" and coords:
        return coords[0]
    if gtype == "MultiPolygon" and coords and coords[0]:
        # Choose largest exterior ring by vertex bounding-box area
        return max(
            (poly[0] for poly in coords if poly and poly[0]),
            key=lambda ring: len(ring),
        )
    raise ValueError(f"Unsupported geometry type for rooftop screening: {gtype!r}")


def screen_parquet(
    parquet_path: str | Path,
    min_area_m2: Optional[float] = None,
    only_viable: bool = False,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Screen an Overture-schema Parquet file using DuckDB (100% offline compatible).

    Reads Overture building columns (`id`, `class`, `roof_shape`, `roof_orientation`,
    `roof_direction`, `geometry_geojson` or WKB `geometry`, and optional `region_hint`)
    through DuckDB SQL, computes metric roof area & orientation heuristics, and aggregates
    regional totals via DuckDB SQL.
    """
    path = Path(parquet_path).resolve()
    if not path.exists():
        raise FileNotFoundError(f"Parquet file not found: {path}")

    con = duckdb.connect(database=":memory:")
    try:
        cols_info = con.execute(
            "DESCRIBE SELECT * FROM read_parquet(?)", [str(path)]
        ).fetchall()
        col_names = {row[0] for row in cols_info}

        if "geometry_geojson" in col_names:
            geom_expr = "geometry_geojson"
        elif "geometry" in col_names:
            # Try spatial extension if raw WKB geometry is present
            con.execute("LOAD spatial;")
            geom_expr = "ST_AsGeoJSON(geometry)"
        else:
            raise ValueError("Parquet file must contain a 'geometry_geojson' or 'geometry' column")

        def _opt(col: str) -> str:
            return col if col in col_names else f"NULL AS {col}"

        rows = con.execute(
            f"""
            SELECT
              id,
              {_opt('class')},
              {_opt('roof_shape')},
              {_opt('roof_orientation')},
              {_opt('roof_direction')},
              {geom_expr} AS geometry_geojson
            FROM read_parquet(?)
            ORDER BY id
            """,
            [str(path)],
        ).fetchall()

        screened: List[Dict[str, Any]] = []
        for bid, bclass, rshape, rorient, rdir, geom_str in rows:
            geom = json.loads(geom_str) if isinstance(geom_str, str) else geom_str
            ring = _extract_exterior_ring(geom)
            area_m2, lon, lat, inferred_az = polygon_ring_metrics_wgs84(ring)
            if min_area_m2 is not None and area_m2 < min_area_m2:
                continue
            item = estimate_rooftop_solar(
                building_id=str(bid),
                area_m2=area_m2,
                centroid_lon=lon,
                centroid_lat=lat,
                inferred_azimuth_deg=inferred_az,
                roof_shape=rshape,
                roof_direction=float(rdir) if rdir is not None else None,
                roof_orientation=rorient,
                building_class=bclass,
                now=now,
            )
            if only_viable and not item["viable"]:
                continue
            screened.append(item)

        # Aggregate regional rollup cleanly in DuckDB SQL
        con.execute(
            """
            CREATE TABLE screened_buildings (
              id VARCHAR,
              region VARCHAR,
              segment VARCHAR,
              viable BOOLEAN,
              footprint_area_m2 DOUBLE,
              usable_kwp DOUBLE,
              annual_yield_kwh DOUBLE,
              co2_saved_kg DOUBLE,
              estimated_annual_benefit_gbp DOUBLE
            )
            """
        )
        con.executemany(
            "INSERT INTO screened_buildings VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    s["id"],
                    s["region"],
                    s["segment"],
                    s["viable"],
                    s["footprint_area_m2"],
                    s["usable_kwp"],
                    s["annual_yield_kwh"],
                    s["co2_saved_kg"],
                    s["estimated_annual_benefit_gbp"],
                )
                for s in screened
            ],
        )
        regional_rows = con.execute(
            """
            SELECT
              region,
              COUNT(*) AS total_buildings,
              SUM(CASE WHEN viable THEN 1 ELSE 0 END) AS viable_buildings,
              ROUND(SUM(footprint_area_m2), 2) AS total_footprint_m2,
              ROUND(SUM(CASE WHEN viable THEN usable_kwp ELSE 0 END), 2) AS total_usable_kwp,
              ROUND(SUM(annual_yield_kwh), 1) AS total_annual_yield_kwh,
              ROUND(SUM(co2_saved_kg), 1) AS total_co2_saved_kg,
              ROUND(SUM(estimated_annual_benefit_gbp), 2) AS total_annual_benefit_gbp
            FROM screened_buildings
            GROUP BY region
            ORDER BY total_annual_yield_kwh DESC, region ASC
            """
        ).fetchall()

        regional_summary = [
            {
                "region": r[0],
                "total_buildings": int(r[1]),
                "viable_buildings": int(r[2]),
                "total_footprint_m2": float(r[3]),
                "total_usable_kwp": float(r[4]),
                "total_annual_yield_kwh": float(r[5]),
                "total_co2_saved_kg": float(r[6]),
                "total_annual_benefit_gbp": None if r[7] is None else float(r[7]),
            }
            for r in regional_rows
        ]

        totals_row = con.execute(
            """
            SELECT
              COUNT(*),
              COALESCE(SUM(CASE WHEN viable THEN 1 ELSE 0 END), 0),
              COALESCE(ROUND(SUM(CASE WHEN viable THEN usable_kwp ELSE 0 END), 2), 0.0),
              COALESCE(ROUND(SUM(annual_yield_kwh), 1), 0.0),
              COALESCE(ROUND(SUM(co2_saved_kg), 1), 0.0)
            FROM screened_buildings
            """
        ).fetchone()
    finally:
        con.close()

    return {
        "source": str(path),
        "totals": {
            "buildings_screened": int(totals_row[0]),
            "viable_rooftops": int(totals_row[1]),
            "total_usable_kwp": float(totals_row[2]),
            "total_annual_yield_kwh": float(totals_row[3]),
            "total_co2_saved_kg": float(totals_row[4]),
            "total_annual_benefit_gbp": sum_benefit_gbp(screened),
        },
        "regional_summary": regional_summary,
        "buildings": screened,
        "metadata": {
            "co2_kg_per_kwh": CO2_KG_PER_KWH,
            **tariff_metadata(screened, now),
            "overtureAttribution": OVERTURE_ATTRIBUTION,
            "oglAttribution": OGL_V3_ATTRIBUTION,
            "disclaimer": ESTIMATE_DISCLAIMER,
            "referenceUrl": "https://solargridcheck.co.uk/developers",
        },
    }


def screen_geojson(
    geojson_path: str | Path,
    min_area_m2: Optional[float] = None,
    only_viable: bool = False,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Screen a GeoJSON FeatureCollection of Overture-schema UK building footprints."""
    path = Path(geojson_path).resolve()
    if not path.exists():
        raise FileNotFoundError(f"GeoJSON file not found: {path}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    features = payload.get("features", [])
    screened: List[Dict[str, Any]] = []
    for idx, feat in enumerate(features):
        props = feat.get("properties") or {}
        geom = feat.get("geometry") or {}
        ring = _extract_exterior_ring(geom)
        area_m2, lon, lat, inferred_az = polygon_ring_metrics_wgs84(ring)
        if min_area_m2 is not None and area_m2 < min_area_m2:
            continue
        item = estimate_rooftop_solar(
            building_id=str(props.get("id", f"feature-{idx}")),
            area_m2=area_m2,
            centroid_lon=lon,
            centroid_lat=lat,
            inferred_azimuth_deg=inferred_az,
            roof_shape=props.get("roof_shape"),
            roof_direction=props.get("roof_direction"),
            roof_orientation=props.get("roof_orientation"),
            building_class=props.get("class"),
            now=now,
        )
        if only_viable and not item["viable"]:
            continue
        screened.append(item)

    viable_items = [b for b in screened if b["viable"]]
    return {
        "source": str(path),
        "totals": {
            "buildings_screened": len(screened),
            "viable_rooftops": len(viable_items),
            "total_usable_kwp": round(sum(b["usable_kwp"] for b in viable_items), 2),
            "total_annual_yield_kwh": round(sum(b["annual_yield_kwh"] for b in screened), 1),
            "total_co2_saved_kg": round(sum(b["co2_saved_kg"] for b in screened), 1),
            "total_annual_benefit_gbp": sum_benefit_gbp(screened),
        },
        "buildings": screened,
        "metadata": {
            "co2_kg_per_kwh": CO2_KG_PER_KWH,
            **tariff_metadata(screened, now),
            "overtureAttribution": OVERTURE_ATTRIBUTION,
            "oglAttribution": OGL_V3_ATTRIBUTION,
            "disclaimer": ESTIMATE_DISCLAIMER,
            "referenceUrl": "https://solargridcheck.co.uk/developers",
        },
    }


def screen_sample(only_viable: bool = False, now: Optional[datetime] = None) -> Dict[str, Any]:
    """Run the DuckDB screening pipeline against the bundled offline UK Overture fixture."""
    return screen_parquet(SAMPLE_PARQUET_PATH, only_viable=only_viable, now=now)
