"""Ofgem price cap periods, the average SEG payment and the credits they need.

Copied from SolarGridCheck's own code (https://solargridcheck.co.uk/developers).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, NamedTuple, Optional, Tuple


class ImportCapPeriod(NamedTuple):
    """One Ofgem price cap period: `start` inclusive, `end` exclusive, both midnight in London."""

    label: str
    last_day: str
    start: datetime
    end: datetime
    gbp_per_kwh: float  # paid by Direct Debit
    standard_credit_gbp_per_kwh: float  # paid on receipt of the bill


def _utc(year: int, month: int, day: int, hour: int = 0) -> datetime:
    return datetime(year, month, day, hour, tzinfo=timezone.utc)


# Electricity single-rate unit rates, average for England, Scotland and Wales, no VAT.
# Source: OFGEM_CAP_SOURCE. After the last period ends, domestic estimates carry no money
# figures until a release adds the next one.
OFGEM_CAP_PERIODS: Tuple[ImportCapPeriod, ...] = (
    ImportCapPeriod("Oct-Dec 2026", "31 Dec 2026", _utc(2026, 9, 30, 23), _utc(2027, 1, 1), 0.2632, 0.278),
    ImportCapPeriod("Jan-Mar 2027", "31 Mar 2027", _utc(2027, 1, 1), _utc(2027, 3, 31, 23), 0.3269, 0.3452),
)

# Export income per kWh: Ofgem's SEG annual report for April 2025 to March 2026, dataset Fig. 4.3,
# solar PV up to 4 kW: 13.19p/kWh paid on average, rounded down. An average of what suppliers paid,
# not an offer: most SEG payments were on tariffs that carry conditions.
SEG_AVERAGE_EXPORT_RATE = 0.13
SEG_EXPORT_LABEL = (
    "SEG export 13p/kWh: average payment to solar up to 4 kW, Apr 2025-Mar 2026 (13.2p), "
    "calculated from Figure 4.3 of Ofgem's SEG annual report and rounded down"
)

_OGL = {
    "licence": "UK Open Government Licence v3.0",
    "licenceUrl": "https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/",
}
CARBON_ATTRIBUTION: Dict[str, str] = {
    "source": "DESNZ 2026 GHG Conversion Factors",
    "sourceUrl": "https://www.gov.uk/government/publications/greenhouse-gas-reporting-conversion-factors-2026",
    **_OGL,
    "statement": "Contains public sector information licensed under the Open Government Licence v3.0.",
}
OFGEM_CAP_SOURCE: Dict[str, str] = {
    "source": "Ofgem, Energy price cap unit rates and standing charges",
    "sourceUrl": (
        "https://www.ofgem.gov.uk/your-energy-supply/your-energy-bill/"
        "energy-price-cap-unit-rates-and-standing-charges"
    ),
    **_OGL,
    "statement": (
        "Contains Ofgem information \u00a9 Crown copyright, licensed under the Open Government Licence v3.0."
    ),
}
SEG_REPORT_SOURCE: Dict[str, str] = {
    "source": "Ofgem, Smart Export Guarantee (SEG) Annual Report - April 2025 to March 2026",
    "sourceUrl": (
        "https://www.ofgem.gov.uk/transparency-document/"
        "smart-export-guarantee-seg-annual-report-april-2025-march-2026"
    ),
    **_OGL,
    "statement": (
        "Contains Ofgem information \u00a9 Crown copyright 2026, licensed under the Open Government Licence v3.0."
    ),
}

NI_FINANCIALS_UNAVAILABLE: Dict[str, str] = {
    "code": "financials_unavailable_for_region",
    "message": (
        "Savings and payback are not available for Northern Ireland: the Ofgem price cap and the "
        "Smart Export Guarantee cover Great Britain only."
    ),
}
TARIFF_PERIOD_UNAVAILABLE: Dict[str, str] = {
    "code": "tariff_period_unavailable",
    "message": (
        "Savings and payback are not available today: we hold no Ofgem price cap rate for the current quarter."
    ),
}


def import_cap_at(now: Optional[datetime] = None) -> Optional[ImportCapPeriod]:
    """The Ofgem cap period that covers `now` (default: the current time), or None when none is bundled.

    A datetime without a timezone is read as UTC.
    """
    at = now or datetime.now(timezone.utc)
    if at.tzinfo is None:
        at = at.replace(tzinfo=timezone.utc)
    return next((p for p in OFGEM_CAP_PERIODS if p.start <= at < p.end), None)


def import_tariff_label(cap: ImportCapPeriod, *, standard_credit: bool = False) -> str:
    rate = cap.standard_credit_gbp_per_kwh if standard_credit else cap.gbp_per_kwh
    payment = "standard credit" if standard_credit else "Direct Debit"
    return (
        f"Ofgem price cap {cap.label}, Great Britain {payment} average: "
        f"{rate * 100:.2f}p/kWh, 0% VAT (valid to {cap.last_day})"
    )


def source_attribution(*, cap: bool = False, seg: bool = False) -> Dict[str, Any]:
    """The DESNZ credit, plus a credit for each Ofgem document a result used."""
    credit: Dict[str, Any] = dict(CARBON_ATTRIBUTION)
    sources = ([dict(OFGEM_CAP_SOURCE)] if cap else []) + ([dict(SEG_REPORT_SOURCE)] if seg else [])
    if sources:
        credit["tariffSources"] = sources
    return credit


OGL_CREDIT = (
    "Contains Ofgem and DESNZ information \u00a9 Crown copyright, licensed under the Open Government Licence v3.0 "
    "(https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/)."
)
