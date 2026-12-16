"""overture-uk-solar-rooftops: DuckDB + Python UK rooftop solar screening over Overture Maps."""

from .model import (
    CO2_KG_PER_KWH,
    DATA_AS_OF,
    DEFAULT_OVERTURE_RELEASE,
    ESTIMATE_DISCLAIMER,
    OGL_V3_ATTRIBUTION,
    OVERTURE_ATTRIBUTION,
    UK_REGION_BENCHMARKS,
    azimuth_factor,
    estimate_rooftop_solar,
    nearest_uk_region,
    pitch_factor,
    polygon_ring_metrics_wgs84,
)
from .screening import (
    SAMPLE_GEOJSON_PATH,
    SAMPLE_PARQUET_PATH,
    build_overture_s3_extract_sql,
    screen_geojson,
    screen_parquet,
    screen_sample,
)

__version__ = "1.0.0"

__all__ = [
    "__version__",
    "CO2_KG_PER_KWH",
    "DATA_AS_OF",
    "DEFAULT_OVERTURE_RELEASE",
    "ESTIMATE_DISCLAIMER",
    "OGL_V3_ATTRIBUTION",
    "OVERTURE_ATTRIBUTION",
    "SAMPLE_GEOJSON_PATH",
    "SAMPLE_PARQUET_PATH",
    "UK_REGION_BENCHMARKS",
    "azimuth_factor",
    "build_overture_s3_extract_sql",
    "estimate_rooftop_solar",
    "nearest_uk_region",
    "pitch_factor",
    "polygon_ring_metrics_wgs84",
    "screen_geojson",
    "screen_parquet",
    "screen_sample",
]
