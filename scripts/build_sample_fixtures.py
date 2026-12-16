"""Generate deterministic synthetic Overture-schema UK building fixtures (GeoJSON + Parquet).

Zero real address records, zero OS PAF data, zero third-party scraped datasets.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import duckdb

REPO_ROOT = Path(__file__).resolve().parents[1]
SAMPLE_DIR = REPO_ROOT / "src" / "overture_uk_solar_rooftops" / "sample_data"


def _rect_polygon_wgs84(
    center_lon: float,
    center_lat: float,
    width_m: float,
    depth_m: float,
    rotation_deg: float = 0.0,
) -> Tuple[List[List[float]], Dict[str, float]]:
    """Build a rotated WGS84 rectangle polygon (width along East-West at rotation=0)."""
    m_per_deg_lat = 111_132.92 - 559.82 * math.cos(2.0 * math.radians(center_lat))
    m_per_deg_lon = 111_412.84 * math.cos(math.radians(center_lat))
    hw = width_m / 2.0
    hd = depth_m / 2.0
    rad = math.radians(rotation_deg)
    cos_r, sin_r = math.cos(rad), math.sin(rad)

    corners_local = [(-hw, -hd), (hw, -hd), (hw, hd), (-hw, hd), (-hw, -hd)]
    ring: List[List[float]] = []
    for x, y in corners_local:
        rx = x * cos_r - y * sin_r
        ry = x * sin_r + y * cos_r
        lon = round(center_lon + rx / m_per_deg_lon, 7)
        lat = round(center_lat + ry / m_per_deg_lat, 7)
        ring.append([lon, lat])

    xs = [p[0] for p in ring]
    ys = [p[1] for p in ring]
    bbox = {"xmin": min(xs), "xmax": max(xs), "ymin": min(ys), "ymax": max(ys)}
    return ring, bbox


def build_fixtures() -> None:
    SAMPLE_DIR.mkdir(parents=True, exist_ok=True)
    specs = [
        # (id, class, subtype, height, num_floors, roof_shape, roof_orientation, roof_direction, lon, lat, width_m, depth_m, rot_deg)
        ("uk-sw-bristol-warehouse-01", "industrial", "industrial", 9.5, 1, "flat", None, None, -2.5879, 51.4545, 40.0, 25.0, 0.0),
        ("uk-sw-exeter-house-02", "residential", "residential", 7.8, 2, "gabled", "along", None, -3.5339, 50.7184, 12.0, 8.0, 0.0),
        ("uk-lon-wandsworth-terrace-03", "residential", "residential", 8.5, 2, "gabled", "along", 180.0, -0.1910, 51.4567, 10.0, 6.5, 0.0),
        ("uk-lon-southwark-school-04", "educational", "education", 10.2, 2, "skillion", None, 175.0, -0.0950, 51.5010, 28.0, 14.0, 5.0),
        ("uk-nw-manchester-semi-05", "residential", "residential", 7.5, 2, "gabled", "along", None, -2.2426, 53.4808, 7.0, 11.5, 0.0),
        ("uk-scot-edinburgh-hipped-06", "residential", "residential", 8.0, 2, "hipped", "across", None, -3.1883, 55.9533, 14.0, 9.0, 0.0),
        ("uk-se-brighton-office-07", "commercial", "commercial", 12.0, 3, "flat", None, None, -0.1372, 50.8225, 24.0, 18.0, 15.0),
        ("uk-sw-exeter-shed-08", "outbuilding", "outbuilding", 2.4, 1, "flat", None, None, -3.5320, 50.7190, 4.0, 3.0, 0.0),
    ]

    features = []
    rows = []
    for (
        bid, bclass, subtype, height, floors, rshape, rorient, rdir,
        lon, lat, w_m, d_m, rot_deg
    ) in specs:
        ring, bbox = _rect_polygon_wgs84(lon, lat, w_m, d_m, rot_deg)
        area_m2 = round(w_m * d_m, 2)
        geom = {"type": "Polygon", "coordinates": [ring]}
        features.append(
            {
                "type": "Feature",
                "id": bid,
                "properties": {
                    "id": bid,
                    "class": bclass,
                    "subtype": subtype,
                    "height": height,
                    "num_floors": floors,
                    "roof_shape": rshape,
                    "roof_orientation": rorient,
                    "roof_direction": rdir,
                    "footprint_area_m2": area_m2,
                },
                "geometry": geom,
            }
        )
        rows.append(
            (
                bid,
                bclass,
                subtype,
                height,
                floors,
                rshape,
                rorient,
                rdir,
                bbox,
                json.dumps(geom),
                area_m2,
            )
        )

    geojson_path = SAMPLE_DIR / "uk_overture_buildings_sample.geojson"
    geojson_path.write_text(
        json.dumps({"type": "FeatureCollection", "features": features}, indent=2) + "\n",
        encoding="utf-8",
    )

    parquet_path = SAMPLE_DIR / "uk_overture_buildings_sample.parquet"
    con = duckdb.connect(database=":memory:")
    try:
        con.execute(
            """
            CREATE TABLE buildings (
              id VARCHAR,
              class VARCHAR,
              subtype VARCHAR,
              height DOUBLE,
              num_floors INTEGER,
              roof_shape VARCHAR,
              roof_orientation VARCHAR,
              roof_direction DOUBLE,
              bbox STRUCT(xmin DOUBLE, xmax DOUBLE, ymin DOUBLE, ymax DOUBLE),
              geometry_geojson VARCHAR,
              footprint_area_m2 DOUBLE
            )
            """
        )
        con.executemany(
            "INSERT INTO buildings VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            rows,
        )
        con.execute(
            f"COPY buildings TO '{parquet_path.as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD)"
        )
    finally:
        con.close()

    print(f"Wrote {len(rows)} buildings to {geojson_path} and {parquet_path}")


if __name__ == "__main__":
    build_fixtures()
