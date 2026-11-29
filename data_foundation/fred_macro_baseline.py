"""FRED + Kenneth French 64-year (1962-2026) macro regime & pre-ETF baseline.

Zero API keys required. Strictly an asset-class & macro-regime characterization
tool (burns ZERO strategy trials in TRIAL_LEDGER.json).

Synthetic 10-Year US Treasury daily total return follows Harvey et al. (2018)
Exhibit 1 par-bond semiannual-coupon daily repricing from FRED `DGS10`.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from curl_cffi import requests as cffi_requests

FRED_CSV_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}"
KEN_FRENCH_DAILY_URL = (
    "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/"
    "F-F_Research_Data_Factors_daily_CSV.zip"
)

CANONICAL_REGIMES: tuple[tuple[str, str, str], ...] = (
    ("Full 64-Year Span (1962-2026)", "1962-01-03", "2026-09-30"),
    ("Pre-ETF Out-of-Sample Era (1962-2007)", "1962-01-03", "2007-12-31"),
    ("Modern ETF Era (2008-2026)", "2008-01-02", "2026-09-30"),
    ("1. Stagflation & Rising-Rate Bond Bear (1962-1981)", "1962-01-03", "1981-09-30"),
    ("2. Great Disinflation Bull (1981-1999)", "1981-10-01", "1999-12-31"),
    ("3. Dot-Com Crash (2000-2002)", "2000-01-03", "2002-12-31"),
    ("4. Global Financial Crisis (2007-2009)", "2007-10-01", "2009-06-30"),
    ("5. Post-GFC ZIRP Sideways Whipsaw (2011-2017)", "2011-09-01", "2017-10-31"),
    ("6. COVID Shock & V-Recovery (2020)", "2020-01-02", "2020-12-31"),
    ("7. Post-COVID Inflation & Rate Shock (2022-2026)", "2022-01-03", "2026-09-30"),
)


def parse_fred_csv(csv_text: str, series_id: str) -> pd.Series:
    """Parse a FRED `fredgraph.csv` payload, dropping `.` missing entries."""
    df = pd.read_csv(io.StringIO(csv_text))
    if df.shape[1] < 2:
        raise ValueError(f"Unexpected FRED CSV shape for {series_id}")
    date_col, val_col = df.columns[0], df.columns[1]
    dates = pd.to_datetime(df[date_col], errors="coerce")
    vals = pd.to_numeric(df[val_col], errors="coerce")
    clean = pd.DataFrame({"date": dates, "val": vals}).dropna()
    clean["date_str"] = clean["date"].dt.strftime("%Y-%m-%d")
    clean = clean.drop_duplicates(subset=["date_str"]).sort_values("date_str")
    return pd.Series(clean["val"].to_numpy(dtype=float), index=clean["date_str"].tolist(), name=series_id)


def parse_ken_french_daily_csv(csv_text: str) -> pd.DataFrame:
    """Parse Kenneth French daily factors CSV into decimal returns indexed by YYYY-MM-DD."""
    rows: list[tuple[str, float, float, float, float]] = []
    for raw_line in csv_text.splitlines():
        line = raw_line.strip()
        if len(line) < 10 or not line[:8].isdigit():
            continue
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 5:
            continue
        d_raw = parts[0]
        date_iso = f"{d_raw[:4]}-{d_raw[4:6]}-{d_raw[6:8]}"
        mkt_rf = float(parts[1]) / 100.0
        smb = float(parts[2]) / 100.0
        hml = float(parts[3]) / 100.0
        rf = float(parts[4]) / 100.0
        rows.append((date_iso, mkt_rf, smb, hml, rf))
    if not rows:
        raise ValueError("No valid daily factor rows parsed from Kenneth French CSV")
    df = pd.DataFrame(rows, columns=["date", "mkt_rf", "smb", "hml", "rf"])
    df["mkt_total"] = df["mkt_rf"] + df["rf"]
    df = df.drop_duplicates(subset=["date"]).sort_values("date").set_index("date")
    return df


def compute_synthetic_10y_treasury_returns(dgs10_pct: pd.Series) -> pd.Series:
    """Compute daily total returns of a rolling 10Y par semiannual-coupon Treasury bond.

    On transition t-1 -> t (calendar delta dt_yr = days / 365.0):
    - Bond bought at par (1.0) at t-1 with annual coupon c = y_{t-1}.
    - Repriced at t with remaining maturity (10 - dt_yr) years at yield y_t,
      plus accrued coupon c * dt_yr.
    """
    s = dgs10_pct.dropna().sort_index()
    if len(s) < 2:
        raise ValueError("Need at least 2 observations to compute synthetic 10Y returns")

    dates = pd.to_datetime(s.index)
    yields = s.to_numpy(dtype=float) / 100.0
    rets = np.empty(len(s) - 1, dtype=float)

    for i in range(1, len(s)):
        dt_days = (dates[i] - dates[i - 1]).days
        if dt_days <= 0:
            raise ValueError(f"Non-increasing dates at index {i}: {s.index[i - 1]} -> {s.index[i]}")
        dt_yr = dt_days / 365.0
        c = yields[i - 1]
        y = yields[i]
        n_rem = 2.0 * (10.0 - dt_yr)
        if abs(y) < 1e-10:
            price = 1.0 + c * (n_rem / 2.0)
        else:
            disc = (1.0 + y / 2.0) ** (-n_rem)
            price = (c / y) * (1.0 - disc) + disc
        rets[i - 1] = (price + c * dt_yr) - 1.0

    return pd.Series(rets, index=s.index[1:].tolist(), name="syn_ust10y_ret")


def _series_metrics(
    rets: pd.Series,
    rf_daily: pd.Series,
) -> dict[str, float]:
    arr = rets.to_numpy(dtype=float)
    rf = rf_daily.to_numpy(dtype=float)
    n = len(arr)
    nav = np.cumprod(1.0 + arr)
    cagr = float(nav[-1] ** (252.0 / n) - 1.0)
    vol = float(np.std(arr, ddof=1) * math.sqrt(252.0))
    peaks = np.maximum.accumulate(np.concatenate(([1.0], nav)))[1:]
    max_dd = float(np.max((peaks - nav) / peaks))
    ex = arr - rf
    ex_std = float(np.std(ex, ddof=1))
    ex_sr = float((np.mean(ex) / ex_std) * math.sqrt(252.0)) if ex_std > 1e-12 else 0.0
    return {"cagr": cagr, "ann_vol": vol, "max_dd": max_dd, "excess_sr": ex_sr}


def _monthly_60_40_returns(eq_ret: pd.Series, bond_ret: pd.Series) -> pd.Series:
    """Simulate unlevered 60/40 equity/10Y-bond portfolio rebalanced at month boundaries."""
    dates = eq_ret.index.tolist()
    eq_arr = eq_ret.to_numpy(dtype=float)
    bd_arr = bond_ret.to_numpy(dtype=float)
    w_eq = 0.60
    w_bd = 0.40
    port = np.empty(len(dates), dtype=float)
    for i, d in enumerate(dates):
        if i > 0 and d[:7] != dates[i - 1][:7]:
            w_eq, w_bd = 0.60, 0.40
        r_p = w_eq * eq_arr[i] + w_bd * bd_arr[i]
        port[i] = r_p
        denom = 1.0 + r_p
        w_eq = (w_eq * (1.0 + eq_arr[i])) / denom
        w_bd = (w_bd * (1.0 + bd_arr[i])) / denom
    return pd.Series(port, index=dates, name="port_60_40")


def compute_regime_summary(
    name: str,
    start_date: str,
    end_date: str,
    eq_ret: pd.Series,
    bond_ret: pd.Series,
    tbill_annual_pct: pd.Series,
    cpi_monthly: pd.Series | None = None,
) -> dict[str, Any]:
    """Compute comprehensive asset-class & correlation diagnostics over a date slice."""
    common = sorted(set(eq_ret.index) & set(bond_ret.index))
    sliced = [d for d in common if start_date <= d <= end_date]
    if len(sliced) < 20:
        raise ValueError(f"Insufficient aligned days ({len(sliced)}) for regime {name}")

    eq_s = eq_ret.loc[sliced]
    bd_s = bond_ret.loc[sliced]
    tb_aligned = tbill_annual_pct.reindex(sliced).ffill().bfill()
    rf_daily = (tb_aligned / 100.0) / 252.0
    p6040_s = _monthly_60_40_returns(eq_s, bd_s)

    eq_m = _series_metrics(eq_s, rf_daily)
    bd_m = _series_metrics(bd_s, rf_daily)
    p_m = _series_metrics(p6040_s, rf_daily)

    stock_bond_corr = float(eq_s.corr(bd_s))
    avg_tbill = float(tb_aligned.mean())

    cpi_cagr: float | None = None
    eq_real_cagr: float | None = None
    bd_real_cagr: float | None = None
    if cpi_monthly is not None and not cpi_monthly.empty:
        cpi_dates = sorted(cpi_monthly.index)
        first_cpi = next((d for d in cpi_dates if d >= sliced[0][:7] + "-01"), cpi_dates[0])
        last_candidates = [d for d in cpi_dates if d <= sliced[-1][:7] + "-01"]
        last_cpi = last_candidates[-1] if last_candidates else cpi_dates[-1]
        if last_cpi > first_cpi:
            dt_yrs = (pd.Timestamp(last_cpi) - pd.Timestamp(first_cpi)).days / 365.25
            if dt_yrs > 0.25:
                cpi_cagr = float((cpi_monthly.loc[last_cpi] / cpi_monthly.loc[first_cpi]) ** (1.0 / dt_yrs) - 1.0)
                eq_real_cagr = float((1.0 + eq_m["cagr"]) / (1.0 + cpi_cagr) - 1.0)
                bd_real_cagr = float((1.0 + bd_m["cagr"]) / (1.0 + cpi_cagr) - 1.0)

    return {
        "regime": name,
        "first_date": sliced[0],
        "last_date": sliced[-1],
        "trading_days": len(sliced),
        "eq_cagr": round(eq_m["cagr"], 6),
        "eq_ann_vol": round(eq_m["ann_vol"], 6),
        "eq_max_dd": round(eq_m["max_dd"], 6),
        "eq_excess_sr": round(eq_m["excess_sr"], 4),
        "bond_cagr": round(bd_m["cagr"], 6),
        "bond_ann_vol": round(bd_m["ann_vol"], 6),
        "bond_max_dd": round(bd_m["max_dd"], 6),
        "bond_excess_sr": round(bd_m["excess_sr"], 4),
        "p6040_cagr": round(p_m["cagr"], 6),
        "p6040_ann_vol": round(p_m["ann_vol"], 6),
        "p6040_max_dd": round(p_m["max_dd"], 6),
        "p6040_excess_sr": round(p_m["excess_sr"], 4),
        "stock_bond_corr": round(stock_bond_corr, 4),
        "avg_tbill_yield_pct": round(avg_tbill, 4),
        "cpi_cagr": round(cpi_cagr, 6) if cpi_cagr is not None else None,
        "eq_real_cagr": round(eq_real_cagr, 6) if eq_real_cagr is not None else None,
        "bond_real_cagr": round(bd_real_cagr, 6) if bd_real_cagr is not None else None,
    }


def fetch_fred_series(series_id: str, session: Any | None = None) -> tuple[pd.Series, bytes]:
    client = session if session is not None else cffi_requests.Session(impersonate="chrome")
    resp = client.get(FRED_CSV_URL.format(series_id=series_id), timeout=30)
    resp.raise_for_status()
    raw = resp.content
    return parse_fred_csv(raw.decode("utf-8"), series_id), raw


def fetch_ken_french_daily(session: Any | None = None) -> tuple[pd.DataFrame, bytes]:
    client = session if session is not None else cffi_requests.Session(impersonate="chrome")
    resp = client.get(KEN_FRENCH_DAILY_URL, timeout=30)
    resp.raise_for_status()
    raw = resp.content
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        csv_name = zf.namelist()[0]
        csv_text = zf.read(csv_name).decode("utf-8", errors="replace")
    return parse_ken_french_daily_csv(csv_text), raw


def render_macro_markdown(regimes: list[dict[str, Any]], manifest: dict[str, Any]) -> str:
    ts = manifest["generated_utc"]
    lines = [
        "# Genesis Data Foundation — 64-Year FRED + Ken French Macro Regime Atlas (1962–2026)",
        "",
        "> **Zero strategy trials burned.** Pure historical asset-class & macro-regime baseline built from open-access FRED (`DGS10`, `DTB3`, `CPIAUCSL`) and Kenneth French Daily US Market (`Mkt-RF + RF`) data to expose pre-ETF stress regimes before designing Genesis v5.",
        "",
        f"- **Generated (UTC):** `{ts}`",
        f"- **Synthetic 10Y Bond Method:** Harvey et al. (2018) Exhibit 1 semiannual par-bond daily repricing from FRED `DGS10`.",
        "",
        "## Regime Comparison Table (Nominal & Real Returns, Drawdowns, Stock–Bond Correlation)",
        "",
        "| Regime | Days | Eq CAGR | Eq Vol | Eq MaxDD | Eq SR | 10Y Bd CAGR | 10Y Bd MaxDD | 10Y Bd SR | 60/40 CAGR | 60/40 MaxDD | 60/40 SR | Stock–Bond Corr | Avg 3M T-Bill | CPI CAGR | Real 10Y Bd |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in regimes:
        cpi_s = f"{r['cpi_cagr']*100:.2f}%" if r["cpi_cagr"] is not None else "N/A"
        rb_s = f"{r['bond_real_cagr']*100:.2f}%" if r["bond_real_cagr"] is not None else "N/A"
        lines.append(
            f"| {r['regime']} | {r['trading_days']} | "
            f"{r['eq_cagr']*100:.2f}% | {r['eq_ann_vol']*100:.2f}% | {r['eq_max_dd']*100:.2f}% | {r['eq_excess_sr']:.2f} | "
            f"{r['bond_cagr']*100:.2f}% | {r['bond_max_dd']*100:.2f}% | {r['bond_excess_sr']:.2f} | "
            f"{r['p6040_cagr']*100:.2f}% | {r['p6040_max_dd']*100:.2f}% | {r['p6040_excess_sr']:.2f} | "
            f"**{r['stock_bond_corr']:+.2f}** | {r['avg_tbill_yield_pct']:.2f}% | {cpi_s} | {rb_s} |"
        )

    lines.extend(
        [
            "",
            "## Key Structural Takeaways for Genesis v5 Design",
            "",
            "1. **Stock–Bond Correlation Is Regime-Dependent (Not Permanently Negative):** Positive during inflationary/rate-shock eras (`1962–1981`, `2022–2026`), negative during disinflation/deflation crashes (`2000–2002`, `2007–2009`). Any multi-asset `v5` design MUST include a **Stage-2 portfolio-level volatility/covariance control** (Harvey Exhibit 16 / Boyd 2026) that automatically rotates into T-bills when stocks and bonds fall together.",
            "2. **Post-2002 ETF History Hides the 1962–1981 Bond Bear:** Modern ETFs (`AGG`, `IEF`, `TLT`) launched into the tail end of a 40-year falling-rate tailwind (`1981–2020`). In `1962–1981`, nominal 10Y Treasuries lagged T-bills with negative real returns (`CPI > bond CAGR`) and negative Excess Sharpe.",
            "3. **True T-Bill Cash Floor Is Non-Negotiable:** During rising-rate shocks (`1962–1981` and `2022–2026`), short T-bills (`DTB3` / `SGOV`) earn rising carry with near-zero duration risk while intermediate/long bonds suffer deep real drawdowns.",
            "",
            "## Source SHA-256 Provenance",
            "",
        ]
    )
    for src, info in manifest["sources"].items():
        lines.append(f"- `{src}`: `{info['sha256']}` (`{info['rows']}` rows, `{info['first_date']}..{info['last_date']}`)")
    return "\n".join(lines) + "\n"


def run_macro_baseline(out_dir: Path) -> list[dict[str, Any]]:
    out_dir.mkdir(parents=True, exist_ok=True)
    session = cffi_requests.Session(impersonate="chrome")
    dgs10, raw_dgs10 = fetch_fred_series("DGS10", session=session)
    dtb3, raw_dtb3 = fetch_fred_series("DTB3", session=session)
    cpi, raw_cpi = fetch_fred_series("CPIAUCSL", session=session)
    kf_df, raw_kf = fetch_ken_french_daily(session=session)

    bond_ret = compute_synthetic_10y_treasury_returns(dgs10)
    eq_ret = kf_df["mkt_total"]

    regimes = [
        compute_regime_summary(name, start, end, eq_ret, bond_ret, dtb3, cpi_monthly=cpi)
        for name, start, end in CANONICAL_REGIMES
    ]

    manifest = {
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%SZ"),
        "sources": {
            "FRED_DGS10": {
                "sha256": hashlib.sha256(raw_dgs10).hexdigest(),
                "rows": len(dgs10),
                "first_date": dgs10.index[0],
                "last_date": dgs10.index[-1],
            },
            "FRED_DTB3": {
                "sha256": hashlib.sha256(raw_dtb3).hexdigest(),
                "rows": len(dtb3),
                "first_date": dtb3.index[0],
                "last_date": dtb3.index[-1],
            },
            "FRED_CPIAUCSL": {
                "sha256": hashlib.sha256(raw_cpi).hexdigest(),
                "rows": len(cpi),
                "first_date": cpi.index[0],
                "last_date": cpi.index[-1],
            },
            "KEN_FRENCH_DAILY": {
                "sha256": hashlib.sha256(raw_kf).hexdigest(),
                "rows": len(kf_df),
                "first_date": kf_df.index[0],
                "last_date": kf_df.index[-1],
            },
        },
    }

    (out_dir / "fred_macro_regime_report.json").write_text(
        json.dumps({"manifest": manifest, "regimes": regimes}, indent=2) + "\n",
        encoding="utf-8",
    )
    (out_dir / "fred_macro_regime_report.md").write_text(
        render_macro_markdown(regimes, manifest),
        encoding="utf-8",
    )
    return regimes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build 64-year FRED + Ken French macro regime atlas.")
    parser.add_argument(
        "--out-dir",
        default="data_foundation/results",
        help="Output directory for macro regime report",
    )
    args = parser.parse_args(argv)
    regimes = run_macro_baseline(Path(args.out_dir))
    print(f"FRED + Ken French macro atlas complete: {len(regimes)} regimes -> {args.out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
