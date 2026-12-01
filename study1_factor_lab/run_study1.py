"""Study No. 1 Runner: Pure Empirical Factor Lab on Ken French Data (1963-2026).

Strictly empirical research (burns ZERO strategy trials in v3/TRIAL_LEDGER.json).
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from study1_factor_lab.data_loader import (
    assemble_factor_lab_dataset,
    load_or_fetch_ken_french_tables,
)
from study1_factor_lab.metrics import (
    apply_annual_cost_haircut,
    build_monthly_rebalanced_portfolio,
    build_sma_timing_baseline,
    build_vol_target_baseline,
    compute_crash_metrics,
    compute_series_metrics,
    find_top_drawdowns,
)

COST_GRID: tuple[float, ...] = (0.0, 0.005, 0.010, 0.015, 0.020)

NAMED_EPISODES: tuple[tuple[str, str, str], ...] = (
    ("1998-2000 Tech Bubble (Value Pain)", "1998-07-01", "2000-03-24"),
    ("2000-2002 Dot-Com Crash", "2000-03-24", "2002-10-09"),
    ("2007-2009 Global Financial Crisis", "2007-10-01", "2009-03-09"),
    ("2009 Momentum Crash (Rebound)", "2009-03-09", "2009-12-31"),
    ("2017-2020 Value Slump", "2017-01-03", "2020-10-30"),
    ("2020 COVID Shock", "2020-02-19", "2020-03-23"),
    ("2022 Rate-Hike Shock", "2022-01-03", "2022-10-12"),
)

SUBPERIODS: tuple[tuple[str, str, str], ...] = (
    ("Full Sample (1963-2026)", "1963-07-01", "2026-12-31"),
    ("Pre-2000 Era (1963-1999)", "1963-07-01", "1999-12-31"),
    ("Modern Era (2000-2026)", "2000-01-03", "2026-12-31"),
)


def _cum_return(s: pd.Series) -> float:
    return float(np.prod(1.0 + s.to_numpy(dtype=float)) - 1.0)


def _build_portfolios(ds: pd.DataFrame) -> dict[str, pd.Series]:
    """Construct zero-tuning empirical factor legs, ensembles, and timing baselines."""
    rf = ds["rf"]
    mkt_tot = ds["mkt_total"]

    # Collateralized dollar-neutral L/S legs: RF + L/S factor
    ls_collat_df = pd.DataFrame(
        {
            "HML": rf + ds["hml"],
            "RMW": rf + ds["rmw"],
            "CMA": rf + ds["cma"],
            "Mom": rf + ds["mom"],
            "SMB": rf + ds["smb"],
        },
        index=ds.index,
    )

    ew_3f_ls = build_monthly_rebalanced_portfolio(
        ls_collat_df[["HML", "RMW", "Mom"]],
        {"HML": 1.0 / 3.0, "RMW": 1.0 / 3.0, "Mom": 1.0 / 3.0},
    )
    ew_4f_ls = build_monthly_rebalanced_portfolio(
        ls_collat_df[["HML", "RMW", "CMA", "Mom"]],
        {"HML": 0.25, "RMW": 0.25, "CMA": 0.25, "Mom": 0.25},
    )

    ew_3f_lo = build_monthly_rebalanced_portfolio(
        ds[["lo_val", "lo_prof", "lo_mom"]],
        {"lo_val": 1.0 / 3.0, "lo_prof": 1.0 / 3.0, "lo_mom": 1.0 / 3.0},
    )
    ew_4f_lo = build_monthly_rebalanced_portfolio(
        ds[["lo_val", "lo_prof", "lo_inv", "lo_mom"]],
        {"lo_val": 0.25, "lo_prof": 0.25, "lo_inv": 0.25, "lo_mom": 0.25},
    )
    ew_4f_big_lo = build_monthly_rebalanced_portfolio(
        ds[["big_val", "big_prof", "big_inv", "big_mom"]],
        {"big_val": 0.25, "big_prof": 0.25, "big_inv": 0.25, "big_mom": 0.25},
    )

    hybrid_50_50 = build_monthly_rebalanced_portfolio(
        pd.DataFrame({"Mkt": mkt_tot, "4F_LS": ew_4f_ls}, index=ds.index),
        {"Mkt": 0.50, "4F_LS": 0.50},
    )

    vt_8pct, _ = build_vol_target_baseline(mkt_tot, rf, target_vol=0.08, window=40)
    sma_200, _ = build_sma_timing_baseline(mkt_tot, rf, sma_window=200)

    return {
        "Mkt (Buy & Hold)": mkt_tot,
        "RF (T-Bill Cash)": rf,
        "LS HML (Value, Collat)": ls_collat_df["HML"],
        "LS RMW (Profitability, Collat)": ls_collat_df["RMW"],
        "LS CMA (Investment, Collat)": ls_collat_df["CMA"],
        "LS Mom (Momentum, Collat)": ls_collat_df["Mom"],
        "LS SMB (Size, Collat)": ls_collat_df["SMB"],
        "LO Value (50/50 Small+Big)": ds["lo_val"],
        "LO Prof (50/50 Small+Big)": ds["lo_prof"],
        "LO Inv (50/50 Small+Big)": ds["lo_inv"],
        "LO Mom (50/50 Small+Big)": ds["lo_mom"],
        "LO Big Value": ds["big_val"],
        "LO Big Prof": ds["big_prof"],
        "LO Big Inv": ds["big_inv"],
        "LO Big Mom": ds["big_mom"],
        "Short Value Leg": ds["short_val"],
        "Short Prof Leg": ds["short_prof"],
        "Short Inv Leg": ds["short_inv"],
        "Short Mom Leg": ds["short_mom"],
        "Ensemble 3F L/S (Val+Prof+Mom, Collat)": ew_3f_ls,
        "Ensemble 4F L/S (Val+Prof+Inv+Mom, Collat)": ew_4f_ls,
        "Ensemble 3F Long-Only (Val+Prof+Mom)": ew_3f_lo,
        "Ensemble 4F Long-Only (Val+Prof+Inv+Mom)": ew_4f_lo,
        "Ensemble 4F Large-Cap Long-Only": ew_4f_big_lo,
        "Hybrid 50% Mkt + 50% 4F L/S": hybrid_50_50,
        "Timing: Mkt 8% RMS-40 Vol-Target": vt_8pct,
        "Timing: Mkt 200d SMA": sma_200,
    }


def _evaluate_portfolios_over_slice(
    portfolios: dict[str, pd.Series],
    ds: pd.DataFrame,
    start_date: str,
    end_date: str,
) -> dict[str, dict[str, Any]]:
    mask = (ds.index >= start_date) & (ds.index <= end_date)
    ds_s = ds.loc[mask]
    rf_s = ds_s["rf"]
    mkt_rf_s = ds_s["mkt_rf"]
    out: dict[str, dict[str, Any]] = {}
    for name, series in portfolios.items():
        s_slice = series.loc[ds_s.index]
        m = compute_series_metrics(s_slice, rf_s)
        cm = compute_crash_metrics(s_slice, mkt_rf_s)
        out[name] = {**m, **cm}
    return out


def _compute_cost_sensitivity(
    portfolios: dict[str, pd.Series],
    ds: pd.DataFrame,
    targets: list[str],
    start_date: str,
    end_date: str,
) -> list[dict[str, Any]]:
    mask = (ds.index >= start_date) & (ds.index <= end_date)
    idx = ds.index[mask]
    rf_s = ds.loc[idx, "rf"]
    rows: list[dict[str, Any]] = []
    for name in targets:
        s_slice = portfolios[name].loc[idx]
        for cost in COST_GRID:
            net = apply_annual_cost_haircut(s_slice, cost)
            m = compute_series_metrics(net, rf_s)
            rows.append(
                {
                    "portfolio": name,
                    "annual_cost_pct": round(cost * 100.0, 2),
                    "cagr": m["cagr"],
                    "excess_sharpe": m["excess_sharpe"],
                    "max_dd": m["max_dd"],
                }
            )
    return rows


def _compute_episode_matrix(
    portfolios: dict[str, pd.Series],
    targets: list[str],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for ep_name, start_d, end_d in NAMED_EPISODES:
        ep_row: dict[str, Any] = {"episode": ep_name, "start": start_d, "end": end_d}
        rets: dict[str, float] = {}
        for t in targets:
            s = portfolios[t]
            sl = s.loc[(s.index >= start_d) & (s.index <= end_d)]
            rets[t] = _cum_return(sl) if len(sl) > 0 else float("nan")
        ep_row["returns"] = rets
        rows.append(ep_row)
    return rows


def _render_markdown_report(report: dict[str, Any]) -> str:
    meta = report["metadata"]
    full = report["subperiods"]["Full Sample (1963-2026)"]
    modern = report["subperiods"]["Modern Era (2000-2026)"]
    pre2k = report["subperiods"]["Pre-2000 Era (1963-1999)"]

    def fmt_pct(x: float | None) -> str:
        return f"{x * 100.0:.2f}%" if x is not None else "N/A"

    def fmt_num(x: float | None) -> str:
        return f"{x:.2f}" if x is not None else "N/A"

    lines: list[str] = [
        "# Genesis Study No. 1: Pure Empirical Factor Lab (1963–2026)",
        "",
        "> **Educational quantitative research only.** Zero strategy trials burned in `v3/TRIAL_LEDGER.json`. "
        "All returns come from Kenneth French's academic paper portfolios (thousands of stocks, zero transaction costs, zero short-borrow fees, zero taxes).",
        "",
        f"- **Generated (UTC):** `{meta['generated_utc']}`",
        f"- **Sample Window:** `{meta['first_date']}` to `{meta['last_date']}` (`{meta['trading_days']:,}` trading days)",
        "",
        "---",
        "",
        "## 1. Long/Short vs. Long-Only Factor Legs (Full Sample: 1963–2026)",
        "",
        "Dollar-neutral L/S legs are evaluated **collateralized** (`RF + Factor`), so Total CAGR and Max DD are directly comparable to Long-Only portfolios (both rest on the same T-bill base `RF`).",
        "",
        "| Portfolio | CAGR | Ann Vol | Excess Sharpe | Max DD | Max DD Days | Full Corr to Mkt | Stress Corr (`Mkt<-1%`) | Stress Mean (bps/d) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]

    rq1_keys = [
        "Mkt (Buy & Hold)",
        "RF (T-Bill Cash)",
        "LS HML (Value, Collat)",
        "LS RMW (Profitability, Collat)",
        "LS CMA (Investment, Collat)",
        "LS Mom (Momentum, Collat)",
        "LS SMB (Size, Collat)",
        "LO Value (50/50 Small+Big)",
        "LO Prof (50/50 Small+Big)",
        "LO Inv (50/50 Small+Big)",
        "LO Mom (50/50 Small+Big)",
        "LO Big Value",
        "LO Big Prof",
        "LO Big Inv",
        "LO Big Mom",
    ]
    for k in rq1_keys:
        r = full[k]
        crash_s = f"{r['crash_corr_mkt']:+.2f}" if r["crash_corr_mkt"] is not None else "N/A"
        stress_bps = f"{r['stress_mean_daily'] * 10000.0:+.1f}"
        lines.append(
            f"| {k} | {fmt_pct(r['cagr'])} | {fmt_pct(r['ann_vol'])} | {fmt_num(r['excess_sharpe'])} | "
            f"{fmt_pct(r['max_dd'])} | {r['max_dd_duration']} | {r['corr_to_mkt']:+.2f} | "
            f"{crash_s} | {stress_bps} |"
        )

    lines.extend(
        [
            "",
            "### Long-Leg vs. Short-Leg Attribution (Where Does the Academic L/S Edge Come From?)",
            "",
            "| Factor | Long Leg CAGR | Short Leg CAGR | Long Excess SR | Short Excess SR | Long Max DD | Short Max DD |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for label, lo_k, sh_k in (
        ("Value (HML)", "LO Value (50/50 Small+Big)", "Short Value Leg"),
        ("Profitability (RMW)", "LO Prof (50/50 Small+Big)", "Short Prof Leg"),
        ("Investment (CMA)", "LO Inv (50/50 Small+Big)", "Short Inv Leg"),
        ("Momentum (Mom)", "LO Mom (50/50 Small+Big)", "Short Mom Leg"),
    ):
        lo_r, sh_r = full[lo_k], full[sh_k]
        lines.append(
            f"| {label} | {fmt_pct(lo_r['cagr'])} | {fmt_pct(sh_r['cagr'])} | "
            f"{fmt_num(lo_r['excess_sharpe'])} | {fmt_num(sh_r['excess_sharpe'])} | "
            f"{fmt_pct(lo_r['max_dd'])} | {fmt_pct(sh_r['max_dd'])} |"
        )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 2. Multi-Factor Ensembles vs. Single-Index Market Timing",
            "",
            "### Daily Factor Excess-Return Correlation Matrix (1963–2026)",
            "",
            "| Factor | Mkt-RF | SMB | HML | RMW | CMA | Mom |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    corr_mat = report["factor_correlation_matrix"]
    for row_name in ("mkt_rf", "smb", "hml", "rmw", "cma", "mom"):
        vals = " | ".join(f"{corr_mat[row_name][c]:+.2f}" for c in ("mkt_rf", "smb", "hml", "rmw", "cma", "mom"))
        lines.append(f"| `{row_name}` | {vals} |")

    lines.extend(
        [
            "",
            "### Full Sample (1963–2026) vs. Pre-2000 vs. Modern ETF Era (2000–2026)",
            "",
            "| Portfolio | Full CAGR | Full Vol | Full SR | Full Max DD | Pre-2000 SR | Modern (2000–26) CAGR | Modern SR | Modern Max DD |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    rq2_keys = [
        "Mkt (Buy & Hold)",
        "Timing: Mkt 8% RMS-40 Vol-Target",
        "Timing: Mkt 200d SMA",
        "Ensemble 3F L/S (Val+Prof+Mom, Collat)",
        "Ensemble 4F L/S (Val+Prof+Inv+Mom, Collat)",
        "Ensemble 3F Long-Only (Val+Prof+Mom)",
        "Ensemble 4F Long-Only (Val+Prof+Inv+Mom)",
        "Ensemble 4F Large-Cap Long-Only",
        "Hybrid 50% Mkt + 50% 4F L/S",
    ]
    for k in rq2_keys:
        f_r, p_r, m_r = full[k], pre2k[k], modern[k]
        lines.append(
            f"| {k} | {fmt_pct(f_r['cagr'])} | {fmt_pct(f_r['ann_vol'])} | {fmt_num(f_r['excess_sharpe'])} | {fmt_pct(f_r['max_dd'])} | "
            f"{fmt_num(p_r['excess_sharpe'])} | {fmt_pct(m_r['cagr'])} | {fmt_num(m_r['excess_sharpe'])} | {fmt_pct(m_r['max_dd'])} |"
        )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 3. Failure Modes, Named Crises & Cost Sensitivity",
            "",
            "### Worst Drawdown Episodes (1963–2026)",
            "",
            "| Portfolio | #1 Worst DD | Peak -> Trough (Recovery) | #2 Worst DD | Peak -> Trough (Recovery) |",
            "|---|---:|---|---:|---|",
        ]
    )
    for k, dds in report["top_drawdowns"].items():
        d1 = dds[0]
        d2 = dds[1] if len(dds) > 1 else None
        s1 = f"{d1['peak_date']} -> {d1['trough_date']} ({d1['recovery_date'] or 'UNRECOVERED'})"
        s2 = (
            f"{d2['peak_date']} -> {d2['trough_date']} ({d2['recovery_date'] or 'UNRECOVERED'})"
            if d2
            else "N/A"
        )
        lines.append(
            f"| {k} | {fmt_pct(d1['depth'])} | {s1} | {(fmt_pct(d2['depth']) if d2 else 'N/A')} | {s2} |"
        )

    ep_targets = report["episode_targets"]
    lines.extend(
        [
            "",
            "### Cumulative Returns During Famous Factor & Market Stress Episodes",
            "",
            "| Episode | " + " | ".join(ep_targets) + " |",
            "|---|" + "|".join("---:" for _ in ep_targets) + "|",
        ]
    )
    for ep in report["named_episodes"]:
        vals = " | ".join(fmt_pct(ep["returns"][t]) for t in ep_targets)
        lines.append(f"| {ep['episode']} (`{ep['start']}..{ep['end']}`) | {vals} |")

    lines.extend(
        [
            "",
            "### Annual Cost Haircut Sensitivity (`0.0%` to `2.0%/yr` Turnover + Borrow Drag)",
            "",
            "#### Full Sample (1963–2026)",
            "",
            "| Portfolio | 0.0%/yr SR (CAGR) | 0.5%/yr SR (CAGR) | 1.0%/yr SR (CAGR) | 1.5%/yr SR (CAGR) | 2.0%/yr SR (CAGR) |",
            "|---|---|---|---|---|---|",
        ]
    )

    def append_cost_rows(cost_rows: list[dict[str, Any]]) -> None:
        by_port: dict[str, dict[float, dict[str, Any]]] = {}
        for row in cost_rows:
            by_port.setdefault(row["portfolio"], {})[row["annual_cost_pct"]] = row
        for p_name, grid in by_port.items():
            cells = []
            for c_pct in (0.0, 0.5, 1.0, 1.5, 2.0):
                cell = grid[c_pct]
                cells.append(f"{cell['excess_sharpe']:.2f} ({cell['cagr']*100:.2f}%)")
            lines.append(f"| {p_name} | " + " | ".join(cells) + " |")

    append_cost_rows(report["cost_sensitivity_full"])
    lines.extend(
        [
            "",
            "#### Modern Era (2000–2026) — Crucial Post-Publication Reality Check",
            "",
            "| Portfolio | 0.0%/yr SR (CAGR) | 0.5%/yr SR (CAGR) | 1.0%/yr SR (CAGR) | 1.5%/yr SR (CAGR) | 2.0%/yr SR (CAGR) |",
            "|---|---|---|---|---|---|",
        ]
    )
    append_cost_rows(report["cost_sensitivity_modern"])

    lines.extend(["", "## 4. Source SHA-256 Provenance", ""])
    for key, info in meta["sources"].items():
        lines.append(
            f"- `{key}` (`{info['filename']}`): `{info['sha256']}` (`{info['rows']}` rows, `{info['first_date']}..{info['last_date']}`)"
        )
    return "\n".join(lines) + "\n"


def run_study1(
    data_dir: Path,
    out_dir: Path,
    force_refresh: bool = False,
) -> dict[str, Any]:
    tables, provenance = load_or_fetch_ken_french_tables(data_dir, force_refresh=force_refresh)
    ds = assemble_factor_lab_dataset(
        ff5=tables["ff5"],
        mom=tables["mom"],
        bm=tables["bm_2x3"],
        op=tables["op_2x3"],
        inv=tables["inv_2x3"],
        prior=tables["prior_2x3"],
    )
    portfolios = _build_portfolios(ds)

    subperiods: dict[str, dict[str, dict[str, Any]]] = {}
    for sp_name, start_d, end_d in SUBPERIODS:
        subperiods[sp_name] = _evaluate_portfolios_over_slice(portfolios, ds, start_d, end_d)

    corr_cols = ["mkt_rf", "smb", "hml", "rmw", "cma", "mom"]
    corr_df = ds[corr_cols].corr()
    corr_dict = {
        r: {c: round(float(corr_df.loc[r, c]), 4) for c in corr_cols}
        for r in corr_cols
    }

    dd_targets = [
        "Mkt (Buy & Hold)",
        "LS HML (Value, Collat)",
        "LS RMW (Profitability, Collat)",
        "LS CMA (Investment, Collat)",
        "LS Mom (Momentum, Collat)",
        "Ensemble 4F L/S (Val+Prof+Inv+Mom, Collat)",
        "Ensemble 4F Long-Only (Val+Prof+Inv+Mom)",
        "Ensemble 4F Large-Cap Long-Only",
        "Timing: Mkt 8% RMS-40 Vol-Target",
    ]
    top_drawdowns = {k: find_top_drawdowns(portfolios[k], top_n=3) for k in dd_targets}

    ep_targets = [
        "Mkt (Buy & Hold)",
        "LS HML (Value, Collat)",
        "LS RMW (Profitability, Collat)",
        "LS CMA (Investment, Collat)",
        "LS Mom (Momentum, Collat)",
        "Ensemble 4F L/S (Val+Prof+Inv+Mom, Collat)",
        "Ensemble 4F Long-Only (Val+Prof+Inv+Mom)",
        "Timing: Mkt 8% RMS-40 Vol-Target",
    ]
    named_episodes = _compute_episode_matrix(portfolios, ep_targets)

    cost_targets = [
        "LS HML (Value, Collat)",
        "LS RMW (Profitability, Collat)",
        "LS CMA (Investment, Collat)",
        "LS Mom (Momentum, Collat)",
        "Ensemble 4F L/S (Val+Prof+Inv+Mom, Collat)",
        "Ensemble 4F Long-Only (Val+Prof+Inv+Mom)",
        "Ensemble 4F Large-Cap Long-Only",
    ]
    cost_full = _compute_cost_sensitivity(portfolios, ds, cost_targets, "1963-07-01", "2026-12-31")
    cost_modern = _compute_cost_sensitivity(portfolios, ds, cost_targets, "2000-01-03", "2026-12-31")

    report: dict[str, Any] = {
        "metadata": {
            "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%SZ"),
            "first_date": str(ds.index[0]),
            "last_date": str(ds.index[-1]),
            "trading_days": int(len(ds)),
            "sources": provenance,
        },
        "factor_correlation_matrix": corr_dict,
        "subperiods": subperiods,
        "top_drawdowns": top_drawdowns,
        "episode_targets": ep_targets,
        "named_episodes": named_episodes,
        "cost_sensitivity_full": cost_full,
        "cost_sensitivity_modern": cost_modern,
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "study1_report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (out_dir / "study1_report.md").write_text(_render_markdown_report(report), encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Genesis Study No. 1 Empirical Factor Lab.")
    parser.add_argument("--data-dir", default="study1_factor_lab/data", help="Ken French ZIP cache dir")
    parser.add_argument("--out-dir", default="study1_factor_lab/results", help="Report output dir")
    parser.add_argument("--force-refresh", action="store_true", help="Re-download Ken French ZIPs")
    args = parser.parse_args(argv)
    report = run_study1(Path(args.data_dir), Path(args.out_dir), force_refresh=args.force_refresh)
    print(
        f"Study 1 complete ({report['metadata']['first_date']}..{report['metadata']['last_date']}, "
        f"{report['metadata']['trading_days']} days) -> {args.out_dir}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
