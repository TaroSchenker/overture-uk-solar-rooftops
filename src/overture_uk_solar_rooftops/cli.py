"""Command-line interface for overture-uk-solar-rooftops."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional

from .model import DEFAULT_OVERTURE_RELEASE
from .screening import (
    build_overture_s3_extract_sql,
    screen_geojson,
    screen_parquet,
    screen_sample,
)


def _format_table(result: dict) -> str:
    totals = result["totals"]
    meta = result["metadata"]
    benefit = totals["total_annual_benefit_gbp"]
    benefit_text = "n/a" if benefit is None else f"£{benefit:,.2f}"
    if benefit is not None and meta["buildingsWithoutBenefit"]:
        benefit_text += f" ({meta['buildingsWithoutBenefit']} buildings have no money figure)"
    lines = [
        f"Source: {result['source']}",
        f"Screened: {totals['buildings_screened']} buildings | Viable rooftops: {totals['viable_rooftops']}",
        f"Usable capacity: {totals['total_usable_kwp']:.2f} kWp | Annual yield: {totals['total_annual_yield_kwh']:,.1f} kWh/yr",
        f"DESNZ 2026 CO2e offset: {totals['total_co2_saved_kg']:,.1f} kg/yr | Est. annual benefit: {benefit_text}",
        "",
        f"{'ID':<30} {'Region':<16} {'Shape':<9} {'Area m2':>8} {'kWp':>6} {'kWh/yr':>9} {'CO2 kg':>8} {'Seg':<10}",
        "-" * 102,
    ]
    for b in result["buildings"]:
        lines.append(
            f"{b['id']:<30} {b['region']:<16} {b['roof_shape']:<9} "
            f"{b['footprint_area_m2']:>8.1f} {b['usable_kwp']:>6.2f} "
            f"{b['annual_yield_kwh']:>9.1f} {b['co2_saved_kg']:>8.1f} {b['segment']:<10}"
        )
    lines.append("")
    lines.extend(meta["benefitUnavailableReasons"])
    if "importTariff" in meta["dataAsOf"]:
        lines.append(f"{meta['dataAsOf']['importTariff']}; {meta['dataAsOf']['exportTariff']}.")
    credits = [meta["oglAttribution"]] + [s["statement"] for s in meta["attribution"].get("tariffSources", [])]
    lines.append(" ".join(credits))
    lines.append(meta["disclaimer"])
    return "\n".join(lines)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="overture-uk-solar",
        description="Screen UK rooftop solar PV potential from Overture Maps buildings using DuckDB.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_screen = sub.add_parser("screen", help="Screen a Parquet/GeoJSON file or the bundled offline fixture")
    p_screen.add_argument("--input", type=Path, default=None, help="Path to .parquet or .geojson input")
    p_screen.add_argument("--sample", action="store_true", help="Use the bundled offline UK sample fixture")
    p_screen.add_argument("--only-viable", action="store_true", help="Exclude non-viable small sheds/footprints")
    p_screen.add_argument("--format", choices=["table", "json"], default="table")

    p_sql = sub.add_parser("sql", help="Print a ready-to-run DuckDB S3 extract query for a UK bbox")
    p_sql.add_argument("--xmin", type=float, default=-2.62, help="West longitude (default: Bristol)")
    p_sql.add_argument("--ymin", type=float, default=51.43, help="South latitude (default: Bristol)")
    p_sql.add_argument("--xmax", type=float, default=-2.56, help="East longitude (default: Bristol)")
    p_sql.add_argument("--ymax", type=float, default=51.47, help="North latitude (default: Bristol)")
    p_sql.add_argument("--release", type=str, default=DEFAULT_OVERTURE_RELEASE)
    p_sql.add_argument("--output", type=str, default="uk_overture_buildings.parquet")

    args = parser.parse_args(argv)

    if args.command == "sql":
        print(
            build_overture_s3_extract_sql(
                xmin=args.xmin,
                ymin=args.ymin,
                xmax=args.xmax,
                ymax=args.ymax,
                release=args.release,
                output_parquet=args.output,
            )
        )
        return 0

    if args.command == "screen":
        if args.sample or args.input is None:
            result = screen_sample(only_viable=args.only_viable)
        elif args.input.suffix.lower() in {".geojson", ".json"}:
            result = screen_geojson(args.input, only_viable=args.only_viable)
        else:
            result = screen_parquet(args.input, only_viable=args.only_viable)

        if args.format == "json":
            print(json.dumps(result, indent=2))
        else:
            print(_format_table(result))
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
