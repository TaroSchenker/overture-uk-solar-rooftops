"""Offline deterministic tests for overture-uk-solar-rooftops (DuckDB + Python)."""

from __future__ import annotations

import json
from pathlib import Path

import duckdb
import pytest

from overture_uk_solar_rooftops import (
    CO2_KG_PER_KWH,
    SAMPLE_GEOJSON_PATH,
    SAMPLE_PARQUET_PATH,
    azimuth_factor,
    build_overture_s3_extract_sql,
    pitch_factor,
    screen_geojson,
    screen_parquet,
    screen_sample,
)
from overture_uk_solar_rooftops.cli import main as cli_main

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_screen_sample_parquet_offline() -> None:
    res = screen_sample()
    totals = res["totals"]
    assert totals["buildings_screened"] == 8
    assert totals["viable_rooftops"] == 7  # 12 m^2 Exeter shed excluded as non-viable
    assert totals["total_usable_kwp"] > 100.0
    assert totals["total_annual_yield_kwh"] > 90_000.0
    assert totals["total_co2_saved_kg"] == pytest.approx(
        totals["total_annual_yield_kwh"] * CO2_KG_PER_KWH, abs=1.0
    )

    by_id = {b["id"]: b for b in res["buildings"]}

    # Bristol industrial flat warehouse (40m x 25m = 1000 m^2 -> 450 m^2 usable -> 90 kWp commercial)
    wh = by_id["uk-sw-bristol-warehouse-01"]
    assert wh["region"] == "South West"
    assert wh["segment"] == "commercial"
    assert wh["viable"] is True
    assert wh["footprint_area_m2"] == pytest.approx(1000.0, rel=0.01)
    assert wh["usable_kwp"] == pytest.approx(90.0, rel=0.01)
    assert wh["assumed_tilt_deg"] == 15.0
    assert wh["effective_azimuth_deg"] == 180.0

    # Exeter shed (4m x 3m = 12 m^2) must be flagged non-viable
    shed = by_id["uk-sw-exeter-shed-08"]
    assert shed["viable"] is False
    assert shed["annual_yield_kwh"] == 0.0

    # Manchester N-S elongated semi (width 7m, depth 11.5m) -> E/W facing gable (azimuth 90 or 270 -> factor 0.81)
    mcr = by_id["uk-nw-manchester-semi-05"]
    assert mcr["region"] == "North West"
    assert mcr["effective_azimuth_deg"] in (90.0, 270.0)
    assert mcr["specific_yield_kwh_per_kwp"] == pytest.approx(850.0 * 0.81, abs=0.2)

    # London Wandsworth terrace with explicit roof_direction=180
    lon_home = by_id["uk-lon-wandsworth-terrace-03"]
    assert lon_home["region"] == "London"
    assert lon_home["effective_azimuth_deg"] == 180.0
    assert lon_home["specific_yield_kwh_per_kwp"] == pytest.approx(950.0, abs=0.2)

    # Attribution & disclaimer metadata required
    meta = res["metadata"]
    assert "ODbL" in meta["overtureAttribution"]
    assert "CDLA-Permissive-2.0" in meta["overtureAttribution"]
    assert "Open Government Licence v3.0" in meta["oglAttribution"]
    assert "Indicative" in meta["disclaimer"]


def test_parquet_and_geojson_exact_parity() -> None:
    p_res = screen_parquet(SAMPLE_PARQUET_PATH, only_viable=True)
    g_res = screen_geojson(SAMPLE_GEOJSON_PATH, only_viable=True)
    assert p_res["totals"] == g_res["totals"]
    assert len(p_res["buildings"]) == len(g_res["buildings"]) == 7


def test_pure_duckdb_sql_file_runs_offline() -> None:
    sql_path = REPO_ROOT / "sql" / "screen_rooftops_duckdb.sql"
    sql = sql_path.read_text(encoding="utf-8").replace(
        "src/overture_uk_solar_rooftops/sample_data/uk_overture_buildings_sample.parquet",
        SAMPLE_PARQUET_PATH.as_posix(),
    )
    con = duckdb.connect(database=":memory:")
    try:
        rows = con.execute(sql).fetchall()
    finally:
        con.close()
    assert len(rows) == 7  # excludes the 12 m^2 shed (< 25 m^2)
    # Top row should be the Bristol warehouse
    assert rows[0][0] == "uk-sw-bristol-warehouse-01"
    assert rows[0][4] == pytest.approx(90.0, abs=0.1)


def test_s3_extract_sql_builder_and_cli(capsys: pytest.CaptureFixture[str]) -> None:
    sql = build_overture_s3_extract_sql(-2.62, 51.43, -2.56, 51.47, release="2026-11-18.0")
    assert "s3://overturemaps-us-west-2/release/2026-11-18.0/theme=buildings/type=building/*" in sql
    assert "INSTALL spatial;" in sql
    assert "bbox.xmin >= -2.620000" in sql

    with pytest.raises(ValueError):
        build_overture_s3_extract_sql(0.0, 51.0, -1.0, 52.0)

    rc = cli_main(["screen", "--sample", "--only-viable", "--format", "json"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["totals"]["viable_rooftops"] == 7

    rc_sql = cli_main(["sql", "--release", "2026-11-18.0"])
    assert rc_sql == 0
    assert "overturemaps-us-west-2" in capsys.readouterr().out


def test_physics_bounds() -> None:
    assert pitch_factor(35.0) == pytest.approx(1.0)
    assert azimuth_factor(180.0) == pytest.approx(1.0)
    with pytest.raises(ValueError):
        pitch_factor(120.0)
