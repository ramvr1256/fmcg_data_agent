"""Generate a second-domain sample dataset under inbox/aethergrid/.

Domain: AetherGrid Renewables (India) — solar + wind generation, outages, revenue.
Not NovaCare / FMCG. Produces CSVs, Markdown, PDF, DOCX, TXT, and domain.yaml.
"""

from __future__ import annotations

import textwrap
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "inbox" / "aethergrid"
RNG = np.random.default_rng(7)

REGIONS = {
    "North": ["Rajasthan", "Delhi", "Haryana"],
    "West": ["Gujarat", "Maharashtra"],
    "South": ["Tamil Nadu", "Karnataka", "Andhra Pradesh"],
}

SITES = [
    # site_id, name, region, state, tech, capacity_mw, cod
    ("AG-RJ-SOL-01", "Thar Solar Park", "North", "Rajasthan", "Solar", 420, "2021-03"),
    ("AG-RJ-SOL-02", "Bikaner Float PV", "North", "Rajasthan", "Solar", 180, "2023-08"),
    ("AG-GJ-HYB-01", "Kutch Hybrid Hub", "West", "Gujarat", "Hybrid", 350, "2024-11"),
    ("AG-MH-SOL-01", "Pune Rooftop Cluster", "West", "Maharashtra", "Solar", 95, "2022-05"),
    ("AG-TN-WND-01", "Kayathar Wind Ridge", "South", "Tamil Nadu", "Wind", 260, "2020-01"),
    ("AG-TN-WND-02", "Tuticorin Coastal Wind", "South", "Tamil Nadu", "Wind", 140, "2022-09"),
    ("AG-KA-SOL-01", "Pavagada Extension", "South", "Karnataka", "Solar", 210, "2023-02"),
    ("AG-AP-SOL-01", "Anantapur Tracker Farm", "South", "Andhra Pradesh", "Solar", 160, "2024-04"),
]

SEGMENTS = [
    ("DISCOM", "State distribution utility"),
    ("C_AND_I", "Commercial & industrial"),
    ("OPEN_ACCESS", "Open-access / captive"),
    ("EXPORT", "Cross-border / ISTS export"),
]

MONTHS = pd.period_range("2023-07", "2025-06", freq="M").astype(str).tolist()


def _write_simple_pdf(path: Path, title: str, sections: list[tuple[str, str]]) -> None:
    """Minimal single-page-ish PDF without extra deps."""
    lines = [title, ""]
    for heading, body in sections:
        lines.append(heading)
        lines.append("")
        for para in body.strip().split("\n"):
            wrapped = textwrap.wrap(para, width=90) or [""]
            lines.extend(wrapped)
        lines.append("")
    # Escape PDF string
    content_lines = []
    y = 800
    content_lines.append("BT /F1 14 Tf 50 820 Td (AetherGrid Renewables) Tj ET")
    for line in lines:
        safe = (
            line.replace("\\", "\\\\")
            .replace("(", "\\(")
            .replace(")", "\\)")
            .replace("₹", "INR ")
        )
        if y < 60:
            break
        size = 12 if line == title or line in {h for h, _ in sections} else 10
        content_lines.append(f"BT /F1 {size} Tf 50 {y} Td ({safe[:110]}) Tj ET")
        y -= 16 if size == 12 else 13
    stream = "\n".join(content_lines).encode("latin-1", errors="replace")
    objs = []
    objs.append(b"1 0 obj<< /Type /Catalog /Pages 2 0 R >>endobj\n")
    objs.append(b"2 0 obj<< /Type /Pages /Kids [3 0 R] /Count 1 >>endobj\n")
    objs.append(
        b"3 0 obj<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 842] "
        b"/Contents 4 0 R /Resources<< /Font<< /F1 5 0 R >> >> >>endobj\n"
    )
    objs.append(
        f"4 0 obj<< /Length {len(stream)} >>stream\n".encode()
        + stream
        + b"\nendstream\nendobj\n"
    )
    objs.append(b"5 0 obj<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>endobj\n")
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n".encode())
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode())
    out.extend(
        f"trailer<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode()
    )
    path.write_bytes(out)


def _write_docx(path: Path, title: str, sections: list[tuple[str, str]]) -> None:
    from docx import Document

    doc = Document()
    doc.add_heading(title, level=1)
    for heading, body in sections:
        doc.add_heading(heading, level=2)
        for para in body.strip().split("\n\n"):
            doc.add_paragraph(para.strip())
    doc.save(path)


def build_dims() -> tuple[pd.DataFrame, ...]:
    dim_region = pd.DataFrame(
        [
            {"region_id": r[:1], "region": r, "states": "|".join(states)}
            for r, states in REGIONS.items()
        ]
    )
    dim_site = pd.DataFrame(
        [
            {
                "site_id": s[0],
                "site_name": s[1],
                "region": s[2],
                "state": s[3],
                "technology": s[4],
                "capacity_mw": s[5],
                "cod_month": s[6],
            }
            for s in SITES
        ]
    )
    dim_segment = pd.DataFrame(
        [{"segment_id": a, "segment_name": b} for a, b in SEGMENTS]
    )
    dim_counterparty = pd.DataFrame(
        [
            {"counterparty_id": "CP-RVPN", "name": "RVPN Discom", "segment_id": "DISCOM", "state": "Rajasthan"},
            {"counterparty_id": "CP-GUVNL", "name": "GUVNL", "segment_id": "DISCOM", "state": "Gujarat"},
            {"counterparty_id": "CP-TANGEDCO", "name": "TANGEDCO", "segment_id": "DISCOM", "state": "Tamil Nadu"},
            {"counterparty_id": "CP-BESCOM", "name": "BESCOM", "segment_id": "DISCOM", "state": "Karnataka"},
            {"counterparty_id": "CP-TATAST", "name": "Tata Steel C&I", "segment_id": "C_AND_I", "state": "Maharashtra"},
            {"counterparty_id": "CP-INFOSYS", "name": "Infosys Campuses", "segment_id": "C_AND_I", "state": "Karnataka"},
            {"counterparty_id": "CP-OA-01", "name": "OA Trader West", "segment_id": "OPEN_ACCESS", "state": "Gujarat"},
            {"counterparty_id": "CP-EXPORT", "name": "ISTS Export Desk", "segment_id": "EXPORT", "state": "Delhi"},
        ]
    )
    return dim_region, dim_site, dim_segment, dim_counterparty


def _cf_base(tech: str, month: str) -> float:
    m = int(month.split("-")[1])
    if tech == "Solar":
        # higher in summer
        return {3: 0.24, 4: 0.26, 5: 0.27, 6: 0.25, 7: 0.20, 8: 0.19}.get(m, 0.21)
    if tech == "Wind":
        # monsoon wind belt
        return {6: 0.38, 7: 0.42, 8: 0.40, 9: 0.35, 5: 0.28, 10: 0.30}.get(m, 0.26)
    # Hybrid
    return 0.5 * _cf_base("Solar", month) + 0.5 * _cf_base("Wind", month)


def _event_mult(site_id: str, month: str) -> tuple[float, float]:
    """Return (generation_mult, outage_hours_extra)."""
    # E1: Thar dust storm Apr–May 2025
    if site_id == "AG-RJ-SOL-01" and month in {"2025-04", "2025-05"}:
        return 0.62, 48.0
    # E2: Kayathar gearbox failure Mar 2025
    if site_id == "AG-TN-WND-01" and month == "2025-03":
        return 0.45, 120.0
    # E3: Kutch hybrid ramp after COD
    if site_id == "AG-GJ-HYB-01":
        if month < "2024-11":
            return 0.0, 0.0
        if month in {"2024-11", "2024-12"}:
            return 0.55, 20.0
    # E4: Pavagada inverter cluster issue Oct 2024
    if site_id == "AG-KA-SOL-01" and month == "2024-10":
        return 0.78, 36.0
    return 1.0, 0.0


def build_facts(dim_site: pd.DataFrame) -> tuple[pd.DataFrame, ...]:
    gen_rows = []
    out_rows = []
    rev_rows = []
    tariff = {
        "DISCOM": 3.2,
        "C_AND_I": 4.1,
        "OPEN_ACCESS": 3.8,
        "EXPORT": 3.5,
    }
    site_segment = {
        "AG-RJ-SOL-01": "DISCOM",
        "AG-RJ-SOL-02": "DISCOM",
        "AG-GJ-HYB-01": "OPEN_ACCESS",
        "AG-MH-SOL-01": "C_AND_I",
        "AG-TN-WND-01": "DISCOM",
        "AG-TN-WND-02": "DISCOM",
        "AG-KA-SOL-01": "C_AND_I",
        "AG-AP-SOL-01": "EXPORT",
    }
    for _, site in dim_site.iterrows():
        for month in MONTHS:
            if site["cod_month"] > month:
                continue
            mult, out_extra = _event_mult(site["site_id"], month)
            if mult == 0.0 and out_extra == 0.0 and site["site_id"] == "AG-GJ-HYB-01":
                continue
            hours = 24 * 30
            cf = _cf_base(site["technology"], month) * mult
            cf *= float(RNG.uniform(0.95, 1.05))
            mwh = site["capacity_mw"] * hours * cf
            avail = max(0.0, 100.0 - out_extra / hours * 100)
            gen_rows.append(
                {
                    "month": month,
                    "site_id": site["site_id"],
                    "generation_mwh": round(float(mwh), 2),
                    "capacity_factor_pct": round(float(cf * 100), 2),
                    "availability_pct": round(float(avail), 2),
                }
            )
            out_rows.append(
                {
                    "month": month,
                    "site_id": site["site_id"],
                    "forced_outage_hours": round(float(out_extra + RNG.uniform(2, 12)), 1),
                    "planned_outage_hours": round(float(RNG.uniform(4, 24)), 1),
                    "outage_events": int(1 + (out_extra > 40) + RNG.integers(0, 2)),
                }
            )
            seg = site_segment[site["site_id"]]
            rev = mwh * tariff[seg] * 1000  # ₹ / MWh approx → INR
            # tariff uplift FY26 policy from 2025-04
            if month >= "2025-04" and seg == "DISCOM":
                rev *= 1.04
            rev_rows.append(
                {
                    "month": month,
                    "site_id": site["site_id"],
                    "segment_id": seg,
                    "energy_revenue_inr": round(float(rev), 2),
                    "incentive_inr": round(float(rev * RNG.uniform(0.01, 0.03)), 2),
                    "penalty_inr": round(
                        float(rev * 0.02) if out_extra > 40 else float(rev * 0.002), 2
                    ),
                }
            )
    fact_generation = pd.DataFrame(gen_rows)
    fact_outages = pd.DataFrame(out_rows)
    fact_revenue = pd.DataFrame(rev_rows)

    # monthly market prices (external-ish)
    market = []
    for month in MONTHS:
        market.append(
            {
                "month": month,
                "region": "West",
                "dam_price_inr_per_mwh": round(float(RNG.normal(4200, 350)), 2),
                "rtm_price_inr_per_mwh": round(float(RNG.normal(4500, 500)), 2),
            }
        )
        market.append(
            {
                "month": month,
                "region": "South",
                "dam_price_inr_per_mwh": round(float(RNG.normal(3900, 300)), 2),
                "rtm_price_inr_per_mwh": round(float(RNG.normal(4100, 420)), 2),
            }
        )
        market.append(
            {
                "month": month,
                "region": "North",
                "dam_price_inr_per_mwh": round(float(RNG.normal(4000, 280)), 2),
                "rtm_price_inr_per_mwh": round(float(RNG.normal(4300, 390)), 2),
            }
        )
    fact_market_price = pd.DataFrame(market)

    meta_kpi = pd.DataFrame(
        [
            {
                "kpi_id": "generation_mwh",
                "kpi_name": "Generation",
                "aliases": "gen|output|energy generated",
                "definition": "Net electricity generated",
                "formula_sql": "SUM(generation_mwh)",
                "unit": "MWh",
                "grain": "month x site",
                "source_table": "fact_generation",
            },
            {
                "kpi_id": "capacity_factor",
                "kpi_name": "Capacity Factor",
                "aliases": "CF|plant load factor|PLF",
                "definition": "Actual generation / theoretical max",
                "formula_sql": "AVG(capacity_factor_pct)",
                "unit": "%",
                "grain": "month x site",
                "source_table": "fact_generation",
            },
            {
                "kpi_id": "availability",
                "kpi_name": "Availability",
                "aliases": "uptime|avail%",
                "definition": "Percent time plant available",
                "formula_sql": "AVG(availability_pct)",
                "unit": "%",
                "grain": "month x site",
                "source_table": "fact_generation",
            },
            {
                "kpi_id": "forced_outage_hours",
                "kpi_name": "Forced Outage Hours",
                "aliases": "FOH|forced downtime",
                "definition": "Unplanned outage hours",
                "formula_sql": "SUM(forced_outage_hours)",
                "unit": "hours",
                "grain": "month x site",
                "source_table": "fact_outages",
            },
            {
                "kpi_id": "net_revenue",
                "kpi_name": "Net Energy Revenue",
                "aliases": "NR|revenue|earnings",
                "definition": "Energy revenue + incentive - penalty",
                "formula_sql": "SUM(energy_revenue_inr + incentive_inr - penalty_inr)",
                "unit": "INR",
                "grain": "month x site",
                "source_table": "fact_revenue",
            },
            {
                "kpi_id": "dam_price",
                "kpi_name": "Day-Ahead Market Price",
                "aliases": "DAM|exchange price",
                "definition": "Average DAM price",
                "formula_sql": "AVG(dam_price_inr_per_mwh)",
                "unit": "INR/MWh",
                "grain": "month x region",
                "source_table": "fact_market_price",
            },
        ]
    )
    meta_hierarchy = pd.DataFrame(
        [
            {"dimension": "geo", "level": "site", "parent_level": "state", "source_column": "site_id"},
            {"dimension": "geo", "level": "state", "parent_level": "region", "source_column": "state"},
            {"dimension": "geo", "level": "region", "parent_level": None, "source_column": "region"},
            {"dimension": "tech", "level": "technology", "parent_level": None, "source_column": "technology"},
            {"dimension": "commercial", "level": "segment", "parent_level": None, "source_column": "segment_id"},
        ]
    )
    return (
        fact_generation,
        fact_outages,
        fact_revenue,
        fact_market_price,
        meta_kpi,
        meta_hierarchy,
    )


MD_DOCS = [
    (
        "qbr_q1_fy26.md",
        """---
doc_id: AG-DOC-001
title: "AetherGrid QBR — Q1 FY26"
doc_type: qbr
brands: [AetherGrid]
regions: [North, West, South]
period_start: 2025-04
period_end: 2025-06
published: 2025-07-10
tags: [qbr, generation, revenue]
---

# AetherGrid QBR — Q1 FY26

## Portfolio snapshot

Portfolio generation was mixed: West hybrid ramp helped, while North solar underperformed
after the Thar dust event. South wind recovered in June after the Kayathar outage window.

## North

*Thar Solar Park* generation fell sharply in April–May 2025. Cleaning cycles and module soiling
losses were the primary drivers. Bikaner Float PV was comparatively resilient.

## West

*Kutch Hybrid Hub* contributed first full commercial quarter. Open-access offtake improved
realization versus DISCOM tariffs.

## South

Kayathar Wind Ridge completed gearbox replacement by late March; April–June CF normalized.
Pavagada Extension remained stable after the Oct-2024 inverter remediation.
""",
    ),
    (
        "thar_dust_storm_incident.md",
        """---
doc_id: AG-DOC-002
title: "Thar Solar Park Dust Storm — Incident Report"
doc_type: incident_report
brands: [AetherGrid]
regions: [North]
period_start: 2025-04
period_end: 2025-05
published: 2025-06-05
tags: [incident, solar, soiling, outage]
---

# Thar Solar Park Dust Storm — Incident Report

## Summary

A multi-day dust storm across western Rajasthan in early April 2025 deposited heavy soiling
on AG-RJ-SOL-01 trackers. Generation dropped to roughly 62% of the prior baseline for April–May.

## Impact

Forced outage / derate hours rose (~48h equivalent). Availability printed lower. Net revenue
for the North DISCOM contract declined in lockstep with MWh.

## Root cause

Inadequate pre-monsoon cleaning cadence plus delayed water-tanker logistics.

## Recovery

Daily cleaning restored through May; temporary mobile robots deployed. June generation recovered.
""",
    ),
    (
        "kayathar_gearbox_failure.md",
        """---
doc_id: AG-DOC-003
title: "Kayathar Wind Ridge Gearbox Failure"
doc_type: incident_report
brands: [AetherGrid]
regions: [South]
period_start: 2025-03
period_end: 2025-03
published: 2025-04-12
tags: [incident, wind, maintenance]
---

# Kayathar Wind Ridge Gearbox Failure

## Summary

Turbine string T7–T12 at AG-TN-WND-01 experienced cascading gearbox alarms in March 2025.
Site generation fell to ~45% of plan; ~120 forced outage hours were logged.

## Actions

OEM swap completed within the month. Insurance claim filed under machinery breakdown cover.
""",
    ),
    (
        "kutch_hybrid_commissioning.md",
        """---
doc_id: AG-DOC-004
title: "Kutch Hybrid Hub Commissioning Note"
doc_type: launch_plan
brands: [AetherGrid]
regions: [West]
period_start: 2024-11
period_end: 2025-01
published: 2025-01-20
tags: [hybrid, commissioning, open-access]
---

# Kutch Hybrid Hub Commissioning Note

## Scope

350 MW hybrid (solar + wind) site AG-GJ-HYB-01 reached COD in November 2024.
Ramp months Nov–Dec ran at ~55% of steady CF while SCADA tuning completed.

## Commercial

Primary offtake via open-access traders; better blended tariff than legacy DISCOM PPAs.
""",
    ),
    (
        "pavagada_inverter_remediation.md",
        """---
doc_id: AG-DOC-005
title: "Pavagada Inverter Cluster Remediation"
doc_type: incident_report
brands: [AetherGrid]
regions: [South]
period_start: 2024-10
period_end: 2024-10
published: 2024-11-02
tags: [solar, inverter, reliability]
---

# Pavagada Inverter Cluster Remediation

October 2024 inverter thermal trips cut AG-KA-SOL-01 output (~78% of baseline). Firmware
patch + airflow baffles restored November performance.
""",
    ),
    (
        "tariff_revision_fy26.md",
        """---
doc_id: AG-DOC-006
title: "DISCOM Tariff Revision FY26"
doc_type: policy
brands: [AetherGrid]
regions: [North, West, South]
period_start: 2025-04
period_end: 2026-03
published: 2025-03-28
tags: [policy, tariff, discom]
---

# DISCOM Tariff Revision FY26

Effective April 2025, AetherGrid DISCOM PPAs receive a **+4%** energy charge uplift on
legacy fixed tariffs. C&I and open-access contracts unchanged in this circular.
""",
    ),
    (
        "oem_maintenance_playbook.md",
        """---
doc_id: AG-DOC-007
title: "OEM Maintenance Playbook — Wind"
doc_type: policy
brands: [AetherGrid]
regions: [South]
period_start: 2024-01
period_end: 2026-12
published: 2024-06-01
tags: [maintenance, wind, oem]
---

# OEM Maintenance Playbook — Wind

## Gearbox

Vibration thresholds, oil sampling cadence (90 days), and spare pooling across Kayathar and
Tuticorin. Escalation to OEM within 12 hours of Stage-3 alarm.
""",
    ),
    (
        "market_ops_west.md",
        """---
doc_id: AG-DOC-008
title: "Market Operations Note — West"
doc_type: research
brands: [AetherGrid]
regions: [West]
period_start: 2025-01
period_end: 2025-06
published: 2025-07-01
tags: [market, dam, rtm]
---

# Market Operations Note — West

West DAM prices remained elevated versus South in H1 2025. Hybrid flexibility at Kutch was
used to capture RTM spikes during evening peaks.
""",
    ),
    (
        "hse_annual_summary.md",
        """---
doc_id: AG-DOC-009
title: "HSE Annual Summary FY25"
doc_type: annual_report
brands: [AetherGrid]
regions: [North, West, South]
period_start: 2024-04
period_end: 2025-03
published: 2025-05-15
tags: [hse, compliance]
---

# HSE Annual Summary FY25

Zero LTIs at hybrid sites. Two near-misses during Thar cleaning ops led to new tether SOP.
""",
    ),
    (
        "counterparty_credit_memo.md",
        """---
doc_id: AG-DOC-010
title: "Counterparty Credit Memo — DISCOMs"
doc_type: research
brands: [AetherGrid]
regions: [North, West, South]
period_start: 2025-01
period_end: 2025-06
published: 2025-06-20
tags: [credit, discom, receivables]
---

# Counterparty Credit Memo — DISCOMs

RVPN payment cycle elongated in Q1 FY26 after the dust-related invoice disputes. GUVNL and
TANGEDCO stayed within contracted settlement windows.
""",
    ),
]


def write_docs(docs_dir: Path) -> None:
    docs_dir.mkdir(parents=True, exist_ok=True)
    for name, body in MD_DOCS:
        (docs_dir / name).write_text(body.strip() + "\n", encoding="utf-8")

    _write_simple_pdf(
        docs_dir / "grid_code_compliance.pdf",
        "AetherGrid Grid-Code Compliance Brief",
        [
            ("Purpose", "Summarize IEGC reactive power and ramp obligations for hybrid sites."),
            (
                "Kutch Hybrid",
                "AG-GJ-HYB-01 must maintain 0.95 lead/lag PF at POI. Non-compliance penalties "
                "accrue to fact_revenue.penalty_inr.",
            ),
            (
                "Wind sites",
                "Kayathar and Tuticorin LVRT tests scheduled each monsoon season.",
            ),
        ],
    )
    _write_simple_pdf(
        docs_dir / "insurance_claim_kayathar.pdf",
        "Insurance Claim Summary — Kayathar Gearbox",
        [
            ("Claim", "Machinery breakdown claim for AG-TN-WND-01 March 2025 outage."),
            ("Loss period", "Approximately 120 forced outage hours; generation ~45% of plan."),
            ("Status", "OEM invoice attached; underwriter review ongoing as of April 2025."),
        ],
    )
    _write_simple_pdf(
        docs_dir / "board_pack_energy_transition.pdf",
        "Board Pack — Energy Transition Capex",
        [
            ("Ask", "Approve Phase-2 tracker retrofit at Thar Solar Park post dust event."),
            ("Rationale", "Soiling losses in Apr–May 2025 justify robotic cleaning capex."),
            ("Portfolio", "Eight operating sites across North, West, South India."),
        ],
    )
    _write_docx(
        docs_dir / "sla_open_access.docx",
        "Open Access Offtake SLA — West",
        [
            (
                "Parties",
                "AetherGrid Renewables and OA Trader West (CP-OA-01).",
            ),
            (
                "Service levels",
                "95% schedule adherence. Deviations settle on RTM. Kutch Hybrid Hub is the "
                "primary injecting site (AG-GJ-HYB-01).",
            ),
            (
                "Term",
                "FY26 through FY28 with annual tariff reopeners.",
            ),
        ],
    )
    _write_docx(
        docs_dir / "vendor_cleaning_contract.docx",
        "Module Cleaning Services Contract — Rajasthan",
        [
            (
                "Scope",
                "Daily dry cleaning for AG-RJ-SOL-01 and AG-RJ-SOL-02 during high-dust months "
                "(March–June).",
            ),
            (
                "KPIs",
                "Soiling ratio < 3%. Response within 24h after dust-storm alerts.",
            ),
        ],
    )
    (docs_dir / "ops_radio_log_thar.txt").write_text(
        textwrap.dedent(
            """\
            AetherGrid Ops Radio Log — Thar Solar Park
            2025-04-03 06:10 IST  Shift lead: Dust plume visible west ridge
            2025-04-03 08:40 IST  Inverters derated; cleaning crew staged
            2025-04-04 14:00 IST  Water tanker delay; soiling > 8%
            2025-04-05 09:15 IST  Emergency robot cleaners approved
            """
        ),
        encoding="utf-8",
    )


def main() -> None:
    if OUT.exists():
        # clean prior generated dataset folder only
        import shutil

        shutil.rmtree(OUT)
    csv_dir = OUT / "csv"
    docs_dir = OUT / "docs"
    csv_dir.mkdir(parents=True)
    docs_dir.mkdir(parents=True)

    (OUT / "domain.yaml").write_text(
        textwrap.dedent(
            """\
            domain_name: AetherGrid Renewables
            timezone: Asia/Kolkata
            fy_start_month: 4
            scope: renewable energy generation, outages, tariffs, and plant operations analytics for AetherGrid sites in India
            notes: Sample multi-format inbox dataset (CSV + MD + PDF + DOCX + TXT). Not NovaCare.
            """
        ),
        encoding="utf-8",
    )

    dim_region, dim_site, dim_segment, dim_counterparty = build_dims()
    (
        fact_generation,
        fact_outages,
        fact_revenue,
        fact_market_price,
        meta_kpi,
        meta_hierarchy,
    ) = build_facts(dim_site)

    frames = {
        "dim_region": dim_region,
        "dim_site": dim_site,
        "dim_segment": dim_segment,
        "dim_counterparty": dim_counterparty,
        "fact_generation": fact_generation,
        "fact_outages": fact_outages,
        "fact_revenue": fact_revenue,
        "fact_market_price": fact_market_price,
        "meta_kpi": meta_kpi,
        "meta_hierarchy": meta_hierarchy,
    }
    for name, df in frames.items():
        df.to_csv(csv_dir / f"{name}.csv", index=False)

    write_docs(docs_dir)

    n_docs = len(list(docs_dir.iterdir()))
    print(f"Wrote dataset → {OUT}")
    print(f"  CSVs: {len(frames)} in {csv_dir}")
    print(f"  Docs: {n_docs} in {docs_dir}")
    print("Ingest with:")
    print("  make ingest DIR=./inbox/aethergrid")
    print("  make ingest-accept")
    print("  make chat")


if __name__ == "__main__":
    main()
