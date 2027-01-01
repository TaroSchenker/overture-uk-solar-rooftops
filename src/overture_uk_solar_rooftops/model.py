"""UK rooftop solar capacity, regional yield, and DESNZ 2026 carbon constants.

Uses SolarGridCheck's conservative UK regional benchmark yields
(https://solargridcheck.co.uk/developers) and DESNZ 2026 UK grid electricity
carbon intensity (0.131 kg CO2e/kWh, UK Open Government Licence v3.0).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .tariffs import (
    NI_FINANCIALS_UNAVAILABLE,
    SEG_AVERAGE_EXPORT_RATE,
    SEG_EXPORT_LABEL,
    TARIFF_PERIOD_UNAVAILABLE,
    import_cap_at,
    import_tariff_label,
    source_attribution,
)

DEFAULT_OVERTURE_RELEASE: str = "2026-11-18.0"

OVERTURE_ATTRIBUTION: str = (
    "Powered by Overture Maps Foundation buildings theme "
    "(ODbL 1.0 / © OpenStreetMap contributors and CDLA-Permissive-2.0; "
    "see https://docs.overturemaps.org/attribution/)."
)

OGL_V3_ATTRIBUTION: str = (
    "Contains public sector information licensed under the Open Government Licence v3.0. "
    "Source: Department for Energy Security and Net Zero (DESNZ), UK Government GHG "
    "Conversion Factors for Company Reporting 2026 (0.131 kg CO2e/kWh, published June 2026)."
)

ESTIMATE_DISCLAIMER: str = (
    "Indicative rooftop solar screening estimate only — not a formal quote, structural "
    "survey, live grid capacity check, connection offer, valuation, or financial, tax, "
    "or legal advice. SolarGridCheck is not a solar developer, installer, or adviser."
)

DATA_AS_OF: Dict[str, str] = {
    "overtureRelease": f"Overture Maps {DEFAULT_OVERTURE_RELEASE} (schema v2.0.0)",
    "regionalYields": "SolarGridCheck conservative UK regional benchmark yields (compared with PVGIS 5.3 on 11 December 2026)",
    "carbonFactor": "DESNZ GHG conversion factors 2026: 0.131 kg CO2e/kWh (published June 2026, UK OGL v3.0)",
    "exportTariff": f"Domestic: {SEG_EXPORT_LABEL}",
    "commercialTariff": "25p/kWh import and 5p/kWh export: SolarGridCheck's own assumptions",
}

# DESNZ 2026 UK grid electricity carbon factor (kg CO2e/kWh, UK OGL v3.0)
CO2_KG_PER_KWH: float = 0.131

# Rooftop PV array sizing defaults (~440 Wp panel over ~2.2 m^2 gross incl. spacing = 0.20 kWp/m^2)
PANEL_POWER_DENSITY_KWP_PER_M2: float = 0.20
MIN_FOOTPRINT_AREA_M2: float = 25.0
MIN_USABLE_KWP: float = 1.5

# Usable roof fraction and default tilt by Overture Maps `roof_shape` value
ROOF_SHAPE_ASSUMPTIONS: Dict[str, Tuple[float, float]] = {
    "flat": (0.45, 15.0),
    "skillion": (0.55, 20.0),
    "gabled": (0.35, 35.0),
    "hipped": (0.30, 35.0),
    "half-hipped": (0.32, 35.0),
    "gambrel": (0.30, 35.0),
    "mansard": (0.28, 30.0),
    "pyramidal": (0.22, 35.0),
    "sawtooth": (0.45, 25.0),
    "default": (0.35, 35.0),
}

# Self-consumption shares and commercial rates matching SolarGridCheck /api/mcp
DOMESTIC_SELF_USE_SHARE: float = 0.35
COMMERCIAL_THRESHOLD_KWP: float = 15.0
COMMERCIAL_IMPORT_RATE_GBP: float = 0.25
COMMERCIAL_EXPORT_RATE_GBP: float = 0.05
COMMERCIAL_SELF_USE_SHARE: float = 0.75

PITCH_CURVE: Tuple[Tuple[float, float], ...] = (
    (0.0, 0.86),
    (10.0, 0.92),
    (20.0, 0.97),
    (30.0, 1.00),
    (35.0, 1.00),
    (40.0, 1.00),
    (45.0, 0.99),
    (50.0, 0.97),
    (60.0, 0.93),
    (75.0, 0.82),
    (90.0, 0.68),
)

AZIMUTH_CURVE: Tuple[Tuple[float, float], ...] = (
    (0.0, 0.55),
    (45.0, 0.66),
    (90.0, 0.81),
    (135.0, 0.95),
    (180.0, 1.00),
    (225.0, 0.95),
    (270.0, 0.81),
    (315.0, 0.66),
    (360.0, 0.55),
)


@dataclass(frozen=True)
class UkRegionBenchmark:
    slug: str
    name: str
    base_yield_kwh_per_kwp: float
    centroid_lon: float
    centroid_lat: float


UK_REGION_BENCHMARKS: Tuple[UkRegionBenchmark, ...] = (
    UkRegionBenchmark("south-west", "South West", 985.0, -3.53, 50.72),
    UkRegionBenchmark("south-east", "South East", 965.0, -0.78, 51.24),
    UkRegionBenchmark("london", "London", 950.0, -0.13, 51.51),
    UkRegionBenchmark("east-of-england", "East of England", 940.0, 0.47, 52.24),
    UkRegionBenchmark("wales", "Wales", 905.0, -3.77, 52.13),
    UkRegionBenchmark("west-midlands", "West Midlands", 900.0, -2.04, 52.48),
    UkRegionBenchmark("east-midlands", "East Midlands", 900.0, -1.15, 52.83),
    UkRegionBenchmark("yorkshire", "Yorkshire", 865.0, -1.35, 53.80),
    UkRegionBenchmark("north-west", "North West", 850.0, -2.60, 53.76),
    UkRegionBenchmark("north-east", "North East", 845.0, -1.61, 54.97),
    UkRegionBenchmark("northern-ireland", "Northern Ireland", 830.0, -6.49, 54.60),
    UkRegionBenchmark("scotland", "Scotland", 790.0, -4.20, 56.49),
)

REGION_BY_NAME: Dict[str, UkRegionBenchmark] = {r.name: r for r in UK_REGION_BENCHMARKS}


def _interp(x: float, curve: Sequence[Tuple[float, float]]) -> float:
    if x <= curve[0][0]:
        return curve[0][1]
    if x >= curve[-1][0]:
        return curve[-1][1]
    for (x0, y0), (x1, y1) in zip(curve[:-1], curve[1:]):
        if x0 <= x <= x1:
            t = (x - x0) / (x1 - x0)
            return y0 + t * (y1 - y0)
    return curve[-1][1]


def pitch_factor(tilt_deg: float) -> float:
    """Piecewise-linear UK roof tilt multiplier matching SolarGridCheck's curve."""
    if not math.isfinite(tilt_deg) or tilt_deg < 0.0 or tilt_deg > 90.0:
        raise ValueError("tilt_deg must be within [0, 90]")
    return _interp(tilt_deg, PITCH_CURVE)


def azimuth_factor(azimuth_deg: float) -> float:
    """Piecewise-linear UK roof azimuth multiplier (180 deg = due South = 1.00)."""
    if not math.isfinite(azimuth_deg):
        raise ValueError("azimuth_deg must be finite")
    return _interp(azimuth_deg % 360.0, AZIMUTH_CURVE)


def nearest_uk_region(lon: float, lat: float) -> UkRegionBenchmark:
    """Assign a WGS84 (lon, lat) point to the nearest UK region benchmark centroid."""
    # Dedicated Greater London bounding check so London rooftops resolve to London (950)
    if -0.52 <= lon <= 0.34 and 51.28 <= lat <= 51.70:
        return REGION_BY_NAME["London"]
    # Northern Ireland: a box whose north-east corner is cut off, which keeps Kintyre and Galloway in Scotland
    if -8.2 <= lon <= min(-5.4, -5.4 - (lat - 54.75) * 1.2) and 54.0 <= lat <= 55.35:
        return REGION_BY_NAME["Northern Ireland"]

    cos_lat = math.cos(math.radians(lat))
    best = UK_REGION_BENCHMARKS[0]
    best_dist = float("inf")
    for reg in UK_REGION_BENCHMARKS:
        if reg.slug == "northern-ireland":
            continue
        dx = (lon - reg.centroid_lon) * cos_lat
        dy = lat - reg.centroid_lat
        d2 = dx * dx + dy * dy
        if d2 < best_dist:
            best_dist = d2
            best = reg
    return best


def polygon_ring_metrics_wgs84(ring: Sequence[Sequence[float]]) -> Tuple[float, float, float, float]:
    """Compute (area_m2, centroid_lon, centroid_lat, best_solar_azimuth_deg) for a WGS84 polygon ring.

    Uses a local tangent-plane metric projection centred on the polygon mean latitude
    (accurate to <0.1% for building-scale footprints) and principal-axis ridge estimation
    to pick the most equator-facing (closest to 180 deg South) perpendicular roof plane.
    """
    if len(ring) < 3:
        raise ValueError("Polygon exterior ring must have at least 3 coordinates")
    pts = [(float(p[0]), float(p[1])) for p in ring]
    if pts[0] == pts[-1] and len(pts) > 3:
        pts = pts[:-1]
    n = len(pts)
    mean_lon = sum(p[0] for p in pts) / n
    mean_lat = sum(p[1] for p in pts) / n

    m_per_deg_lat = 111_132.92 - 559.82 * math.cos(2.0 * math.radians(mean_lat))
    m_per_deg_lon = 111_412.84 * math.cos(math.radians(mean_lat))

    local = [((lon - mean_lon) * m_per_deg_lon, (lat - mean_lat) * m_per_deg_lat) for lon, lat in pts]

    # Shoelace formula for polygon area (m^2)
    area2 = 0.0
    for i in range(n):
        x1, y1 = local[i]
        x2, y2 = local[(i + 1) % n]
        area2 += x1 * y2 - x2 * y1
    area_m2 = abs(area2) * 0.5

    # Longest-edge ridge heuristic: a pitched gable ridge typically parallels the longest wall,
    # so roof slope normals point +/- 90 deg from that edge.
    longest_len = -1.0
    ridge_dx, ridge_dy = 1.0, 0.0
    for i in range(n):
        x1, y1 = local[i]
        x2, y2 = local[(i + 1) % n]
        dx, dy = x2 - x1, y2 - y1
        length = math.hypot(dx, dy)
        if length > longest_len:
            longest_len = length
            ridge_dx, ridge_dy = dx, dy

    # Bearing of ridge clockwise from North (0=N, 90=E, 180=S, 270=W)
    ridge_bearing = (math.degrees(math.atan2(ridge_dx, ridge_dy)) + 360.0) % 360.0
    cand1 = (ridge_bearing + 90.0) % 360.0
    cand2 = (ridge_bearing + 270.0) % 360.0

    def _dist_from_south(az: float) -> float:
        diff = abs(((az - 180.0 + 180.0) % 360.0) - 180.0)
        return diff

    best_azimuth = cand1 if _dist_from_south(cand1) <= _dist_from_south(cand2) else cand2
    return area_m2, mean_lon, mean_lat, best_azimuth


def resolve_roof_solar_parameters(
    roof_shape: Optional[str],
    roof_direction: Optional[float],
    roof_orientation: Optional[str],
    inferred_azimuth_deg: float,
) -> Tuple[float, float, float]:
    """Return (usable_fraction, tilt_deg, effective_azimuth_deg) for an Overture building."""
    shape_key = (roof_shape or "").strip().lower()
    usable_fraction, tilt_deg = ROOF_SHAPE_ASSUMPTIONS.get(
        shape_key, ROOF_SHAPE_ASSUMPTIONS["default"]
    )
    if shape_key == "flat":
        # Flat commercial/residential roofs use ballasted south-facing frames at ~15 deg
        return usable_fraction, tilt_deg, 180.0

    if roof_direction is not None and math.isfinite(float(roof_direction)):
        return usable_fraction, tilt_deg, float(roof_direction) % 360.0

    if (roof_orientation or "").strip().lower() == "across":
        # Ridge runs across the shorter axis -> slope normals rotate by 90 deg
        cand1 = (inferred_azimuth_deg + 90.0) % 360.0
        cand2 = (inferred_azimuth_deg + 270.0) % 360.0
        d1 = abs(((cand1 - 180.0 + 180.0) % 360.0) - 180.0)
        d2 = abs(((cand2 - 180.0 + 180.0) % 360.0) - 180.0)
        return usable_fraction, tilt_deg, (cand1 if d1 <= d2 else cand2)

    return usable_fraction, tilt_deg, inferred_azimuth_deg


def estimate_rooftop_solar(
    building_id: str,
    area_m2: float,
    centroid_lon: float,
    centroid_lat: float,
    inferred_azimuth_deg: float,
    roof_shape: Optional[str] = None,
    roof_direction: Optional[float] = None,
    roof_orientation: Optional[str] = None,
    building_class: Optional[str] = None,
    region_override: Optional[str] = None,
    now: Optional[datetime] = None,
) -> Dict[str, object]:
    """Compute indicative rooftop PV capacity, annual yield, benefit (GBP), and CO2e offset.

    Domestic benefit uses the Ofgem price cap for `now` (default: today). The benefit is None for
    Northern Ireland and, for domestic roofs, on a date with no bundled cap rate.
    """
    usable_fraction, tilt_deg, eff_azimuth = resolve_roof_solar_parameters(
        roof_shape=roof_shape,
        roof_direction=roof_direction,
        roof_orientation=roof_orientation,
        inferred_azimuth_deg=inferred_azimuth_deg,
    )
    usable_area_m2 = round(area_m2 * usable_fraction, 2)
    usable_kwp = round(usable_area_m2 * PANEL_POWER_DENSITY_KWP_PER_M2, 2)
    viable = area_m2 >= MIN_FOOTPRINT_AREA_M2 and usable_kwp >= MIN_USABLE_KWP

    region = (
        REGION_BY_NAME[region_override]
        if region_override and region_override in REGION_BY_NAME
        else nearest_uk_region(centroid_lon, centroid_lat)
    )
    pf = pitch_factor(tilt_deg)
    af = azimuth_factor(eff_azimuth)
    specific_yield = round(region.base_yield_kwh_per_kwp * pf * af, 1)
    annual_kwh = round(usable_kwp * specific_yield, 1) if viable else 0.0
    co2_saved_kg = round(annual_kwh * CO2_KG_PER_KWH, 1)

    is_commercial = usable_kwp >= COMMERCIAL_THRESHOLD_KWP
    cap = import_cap_at(now)
    has_money = region.slug != "northern-ireland" and (is_commercial or cap is not None)
    import_rate = COMMERCIAL_IMPORT_RATE_GBP if is_commercial else cap.gbp_per_kwh if cap else 0.0
    export_rate = COMMERCIAL_EXPORT_RATE_GBP if is_commercial else SEG_AVERAGE_EXPORT_RATE
    self_use = COMMERCIAL_SELF_USE_SHARE if is_commercial else DOMESTIC_SELF_USE_SHARE

    bill_savings = annual_kwh * self_use * import_rate
    export_income = annual_kwh * (1.0 - self_use) * export_rate
    total_benefit_gbp = round(bill_savings + export_income, 2)

    return {
        "id": building_id,
        "class": building_class or "unknown",
        "roof_shape": (roof_shape or "unknown").lower(),
        "region": region.name,
        "region_slug": region.slug,
        "centroid_lon": round(centroid_lon, 6),
        "centroid_lat": round(centroid_lat, 6),
        "footprint_area_m2": round(area_m2, 2),
        "usable_roof_area_m2": usable_area_m2,
        "usable_kwp": usable_kwp,
        "assumed_tilt_deg": tilt_deg,
        "effective_azimuth_deg": round(eff_azimuth, 1),
        "specific_yield_kwh_per_kwp": specific_yield,
        "annual_yield_kwh": annual_kwh,
        "co2_saved_kg": co2_saved_kg,
        "segment": "commercial" if is_commercial else "domestic",
        "estimated_annual_benefit_gbp": total_benefit_gbp if has_money else None,
        "viable": viable,
    }


def tariff_metadata(buildings: Sequence[Dict[str, Any]], now: Optional[datetime] = None) -> Dict[str, Any]:
    """dataAsOf, credits and the reasons for missing money figures, for a screened set of buildings."""
    cap = import_cap_at(now)
    reasons: List[str] = []
    if any(b["region_slug"] == "northern-ireland" for b in buildings):
        reasons.append(NI_FINANCIALS_UNAVAILABLE["message"])
    if cap is None and any(b["segment"] == "domestic" and b["region_slug"] != "northern-ireland" for b in buildings):
        reasons.append(TARIFF_PERIOD_UNAVAILABLE["message"])
    return {
        "dataAsOf": {**DATA_AS_OF, **({"importTariff": import_tariff_label(cap)} if cap else {})},
        "attribution": source_attribution(cap=cap is not None, seg=cap is not None),
        "buildingsWithoutBenefit": sum(b["estimated_annual_benefit_gbp"] is None for b in buildings),
        "benefitUnavailableReasons": reasons,
    }


def sum_benefit_gbp(buildings: Sequence[Dict[str, Any]]) -> Optional[float]:
    """Total of the buildings that have a benefit, or None when there are buildings and none has one."""
    priced = [b["estimated_annual_benefit_gbp"] for b in buildings if b["estimated_annual_benefit_gbp"] is not None]
    return round(sum(priced), 2) if priced or not buildings else None
