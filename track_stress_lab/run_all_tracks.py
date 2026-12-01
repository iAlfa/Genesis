"""Run empirical stress tests across Tracks A, B, and C and render a markdown report."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from track_stress_lab.track_a_v3_breaktest import run_track_a_breaktest
from track_stress_lab.track_b_tsmom import run_track_b_stress
from track_stress_lab.track_c_statarb import run_track_c_stress


def _pct(x: float | None) -> str:
    return f"{x * 100.0:.2f}%" if x is not None else "N/A"


def _num(x: float | None) -> str:
    return f"{x:.2f}" if x is not None else "N/A"


def render_markdown(res: dict[str, Any]) -> str:
    ta = res["track_a"]
    tb = res["track_b"]
    tc = res["track_c"]

    lines: list[str] = [
        "# Genesis Cross-Track Stress Test (Tracks A, B, and C)",
        "",
        f"- **Generated (UTC):** `{res['generated_utc']}`",
        "- **Trial Ledger Policy:** Zero strategy trials burned in `v3/TRIAL_LEDGER.json` (diagnostic break-test & exploratory baselines only).",
        "",
        "---",
        "",
        "## Track A — `v3` Break-Test (`SPY`/`SHY` vs. Static & UCITS `CSPX.L`/`IB01.L`)",
        "",
        f"- **`v3` Centre Turnover:** `{ta['v3_turnover_ann']*100:.1f}%/yr` | **Matched-DD Static Weight:** `{ta['matched_dd_weight']*100:.2f}% SPY`",
        "",
        "### US ETFs (`SPY` + `SHY`, `2002-08-01..2026-11-05`)",
        "",
        "| Portfolio | Full CAGR | Full Vol | Full Ex SR | Full Max DD | `2002-09` SR | `2010-26` SR (Max DD) | `2020-26` SR (Max DD) |",
        "|---|---:|---:|---:|---:|---:|---|---|",
    ]
    for name, d in ta["us_spy_shy"].items():
        f = d["full_2002_2026"]
        g = d["gfc_era_2002_2009"]
        p = d["post_gfc_2010_2026"]
        m = d["modern_2020_2026"]
        lines.append(
            f"| `{name}` | {_pct(f['cagr'])} | {_pct(f['ann_vol'])} | {_num(f['excess_sharpe'])} | {_pct(f['max_dd'])} | "
            f"{_num(g['excess_sharpe'])} | {_num(p['excess_sharpe'])} ({_pct(p['max_dd'])}) | {_num(m['excess_sharpe'])} ({_pct(m['max_dd'])}) |"
        )

    uc = ta["ucits_cspx_ib01"]
    lines.extend(
        [
            "",
            f"### UCITS Mirror (`CSPX.L` + `IB01.L`, `{uc['window']}`)",
            "",
            "| UCITS Portfolio | CAGR | Ann Vol | Excess Sharpe | Max DD |",
            "|---|---:|---:|---:|---:|",
        ]
    )
    for k in ("ucits_v3_8pct_rms40_5bps", "ucits_static_45_55", "ucits_static_60_40", "ucits_cspx_bh"):
        r = uc[k]
        lines.append(f"| `{k}` | {_pct(r['cagr'])} | {_pct(r['ann_vol'])} | {_num(r['excess_sharpe'])} | {_pct(r['max_dd'])} |")

    lines.extend(
        [
            "",
            "---",
            "",
            "## Track B — Cross-Asset TSMOM (`SPY, EFA, TLT, GLD, DBC, UUP`, Monthly Rebalanced)",
            "",
            f"- **Evaluation Start:** `{tb['eval_start']}` | **L/S Turnover:** `{tb['turnover_ls_ann']*100:.1f}%/yr` | **Long/Flat Turnover:** `{tb['turnover_lf_ann']*100:.1f}%/yr`",
            "",
            "| Variant | Full CAGR | Full Vol | Full Ex SR | Max DD | Corr to SPY | `2008-09` GFC | `2011-19` Chop SR | `2020` COVID | `2022` Rate Shock | `2023-26` SR |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for name, d in tb["summary"].items():
        f = d["full_2008_2026"]
        ch = d["chop_2011_2019"]
        rec = d["recent_2023_2026"]
        lines.append(
            f"| `{name}` | {_pct(f['cagr'])} | {_pct(f['ann_vol'])} | {_num(f['excess_sharpe'])} | {_pct(f['max_dd'])} | "
            f"{d['corr_to_spy']:+.2f} | {_pct(d['gfc_cum'])} | {_num(ch['excess_sharpe'])} | {_pct(d['covid_cum'])} | {_pct(d['rate22_cum'])} | {_num(rec['excess_sharpe'])} |"
        )

    db = tb["dbmf_overlap"]
    lines.extend(
        [
            "",
            f"### Live `DBMF` Overlap (`{db['window']}`, Corr of `TSMOM_LS` to `DBMF` = `{db['corr_tsmom_ls_to_dbmf']:+.2f}`)",
            "",
            "| Portfolio | CAGR | Ann Vol | Excess Sharpe | Max DD |",
            "|---|---:|---:|---:|---:|",
        ]
    )
    for k in ("DBMF_live", "TSMOM_LS_3bps", "TSMOM_LS_20bps_75bpsTER", "TSMOM_LongFlat_3bps", "SPY_Buy_Hold"):
        r = db[k]
        lines.append(f"| `{k}` | {_pct(r['cagr'])} | {_pct(r['ann_vol'])} | {_num(r['excess_sharpe'])} | {_pct(r['max_dd'])} |")

    lines.extend(
        [
            "",
            "---",
            "",
            "## Track C — Cross-Sectional Stat-Arb (49 Industries & 9 US Sector ETFs)",
            "",
            "### 49 Ken French Industries (`1964-07-01..2026-09-30`)",
            "",
            "| Strategy | Turnover/yr | Full CAGR | Full Ex SR | Pre-2000 SR | `2000-26` SR | `2015-26` SR | Full Max DD |",
            "|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for name, d in tc["ind49"].items():
        f = d["full_1964_2026"]
        p = d["pre2000_1964_1999"]
        m = d["modern_2000_2026"]
        c = d["crowded_2015_2026"]
        lines.append(
            f"| `{name}` | {d['turnover_ann']*100:.0f}% | {_pct(f['cagr'])} | {_num(f['excess_sharpe'])} | "
            f"{_num(p['excess_sharpe'])} | {_num(m['excess_sharpe'])} | {_num(c['excess_sharpe'])} | {_pct(f['max_dd'])} |"
        )

    lines.extend(
        [
            "",
            "### 9 Liquid US Sector ETFs (`2007-2026`)",
            "",
            "| Strategy | Turnover/yr | Full CAGR | Full Ex SR | `2015-26` SR | Full Max DD |",
            "|---|---:|---:|---:|---:|---:|",
        ]
    )
    for name, d in tc["sector_etfs_9"].items():
        f = d["full_2007_2026"]
        c = d["recent_2015_2026"]
        lines.append(
            f"| `{name}` | {d['turnover_ann']*100:.0f}% | {_pct(f['cagr'])} | {_num(f['excess_sharpe'])} | "
            f"{_num(c['excess_sharpe'])} | {_pct(f['max_dd'])} |"
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    root = Path.cwd()
    out_dir = root / "track_stress_lab/results"
    out_dir.mkdir(parents=True, exist_ok=True)
    res = {
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%SZ"),
        "track_a": run_track_a_breaktest(root),
        "track_b": run_track_b_stress(),
        "track_c": run_track_c_stress(root),
    }
    (out_dir / "all_tracks_stress.json").write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    md = render_markdown(res)
    (out_dir / "all_tracks_stress.md").write_text(md, encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
