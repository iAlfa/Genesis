# Genesis v7 — Sleeve 2 Broad Multi-Asset Continuous Trend Gate 2 Report

> **Global Gate 2 Verdict:** `FAIL — REJECT`
> **Sample (`PRIMARY` & `OOS_BROAD`):** `2008-05-01..2026-11-27` (`4674` trading days) | **Cumulative Trials `M`:** `142`
> **Data Manifest SHA-256:** `514036b9a3b4873b4816461c54ba5d37094d5887d9c937fcc8343cf5c5b20e24`

## 1. Binding Gate 2 Scorecard (`SPEC_v7.0.md` Section 3)

| Gate | Description | Measured | Threshold | Result |
|---|---|---|---|---|
| **C1** | `PRIMARY` Centre `(8% / Canonical)` Max DD | `9.20%` | `<= 15.00%` | `PASS` |
| **C2a** | Centre CAGR gap vs DD-matched Static RP (`α*=0.4531`) | `-1.23 pp` (`bracket=True`) | `<= 0.00 pp` & bracketed | `PASS` |
| **C2b** | `3×3` Plateau (`Max DD <= 18%` & `gap <= 1.00 pp`) | `9 / 9` | `>= 7 / 9` | `PASS` |
| **C3** | Turnover & 21-Offset Anti-Timing-Luck | TO `443.47%/yr`, med DD `8.61%`, IQR `0.34 pp` | `<= 150%`, `<= 16%`, `<= 1.00 pp` | `FAIL` |
| **C4a** | Late-Fill Stress (`fill_delay=2`, `3 bps`, fixed `α*`) | DD `9.34%`, gap `-1.16 pp` | `<= 16.00%`, `<= +0.50 pp` | `PASS` |
| **C4b** | Doubled-Cost Stress (`fill_delay=1`, `6 bps`, fixed `α*`) | DD `9.22%`, gap `-1.09 pp` | `<= 16.00%`, `<= +0.50 pp` | `PASS` |
| **C5** | Sleeve Complementarity vs `v3` (`50/50` combo) | corr `0.558`, combo SR `0.740` vs v3 `0.662`, combo DD `10.07%` vs v3 `13.84%` | `corr < 0.60`, SR up, DD down | `PASS` |
| **C6** | Sealed `12/12` Untouched `OOS_BROAD` (Centre only) | DD `7.31%`, gap `-0.56 pp`, SR `0.367` | `<= 18.00%`, `<= 0.00 pp`, `SR > 0` | `PASS` |
| **Tripwire** | Top-3 (+#4) Episode Depth Ties (`> 1e-9`) | `CLEAR/CLEAR/CLEAR/CLEAR` | All `CLEAR` | `PASS` |

## 2. `3×3` Grid (`PRIMARY` 12-ETF Multi-Asset, `monthly_inertia`, `3 bps`/side)

| Variant | `σ_tgt` | Speed | CAGR | Max DD | Excess SR | Calmar | Turnover | Legs/yr | `α*` | Bench CAGR | Gap | Plateau |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| v6_fast | 6% | fast | 3.12% | 8.54% | 0.548 | 0.366 | 517.20% | 72.5 | 0.4229 | 2.68% | -0.44 pp | PASS |
| v6_canonical | 6% | canonical | 3.66% | 9.20% | 0.672 | 0.398 | 397.90% | 63.0 | 0.4531 | 2.77% | -0.89 pp | PASS |
| v6_slow | 6% | slow | 3.71% | 9.69% | 0.666 | 0.383 | 359.36% | 63.8 | 0.4756 | 2.84% | -0.87 pp | PASS |
| v8_fast | 8% | fast | 3.65% | 8.54% | 0.618 | 0.427 | 569.49% | 80.6 | 0.4229 | 2.68% | -0.96 pp | PASS |
| **v8_canonical** | 8% | canonical | 4.00% | 9.20% | 0.684 | 0.434 | 443.47% | 72.1 | 0.4531 | 2.77% | -1.23 pp | PASS |
| v8_slow | 8% | slow | 3.95% | 9.69% | 0.660 | 0.408 | 389.30% | 69.9 | 0.4756 | 2.84% | -1.11 pp | PASS |
| v10_fast | 10% | fast | 3.82% | 8.54% | 0.604 | 0.447 | 611.20% | 85.0 | 0.4229 | 2.68% | -1.14 pp | PASS |
| v10_canonical | 10% | canonical | 4.18% | 9.20% | 0.674 | 0.454 | 469.64% | 76.4 | 0.4531 | 2.77% | -1.41 pp | PASS |
| v10_slow | 10% | slow | 4.14% | 9.69% | 0.661 | 0.427 | 401.65% | 75.7 | 0.4756 | 2.84% | -1.30 pp | PASS |

## 3. Sealed `OOS_BROAD`, `v3 + v7` Hedge-Fund Combo & Diagnostics

- **Sealed `12/12` Untouched `OOS_BROAD` Centre:** CAGR `2.72%` vs Matched RP Bench `2.15%` (`-0.56 pp`, `α*=0.3486`), Max DD `7.31%` vs 100% Static RP `21.94%`, Excess SR `0.367`, Turnover `390.85%/yr`.
- **50/50 Hedge-Fund Combo (`v3` + `v7`, `4659` days):** Daily corr `0.558`; Standalone `v3` CAGR `7.00%` / DD `13.84%` / SR `0.662` -> **50/50 Combo** CAGR `5.56%` / DD `10.07%` / SR `0.740`.
- **21-Offset Anti-Timing-Luck Sweep:** CAGR `3.44%..4.15%` (IQR `0.34 pp`), Max DD `7.03%..10.66%` (median `8.61%`).
- **Huang `TSH` / `CVOL` Benchmarks (Zero Trend):** `TSH` (100% Static RP) CAGR `4.33%` / DD `20.63%` / SR `0.481`; `CVOL` (`8%` Vol-Capped RP, `f===1`) CAGR `4.01%` / DD `18.61%` / SR `0.474`.
- **DSR Excess (`M=10, 142`):** Ann SR `0.684`, `N_hat=1.42`, Sampling-Floor DSR `(M=142)=0.6134`.

## 4. Track F Empirical Multi-Asset Cost & PH-Resident WHT Drag

| NAV (USD) | Legs/yr | Alpaca US (QII=0%) | Alpaca US (No-QII 25%) | IBKR US (QII=0%) | IBKR LSE UCITS Comm | IBKR LSE UCITS Total |
|---:|---:|---:|---:|---:|---:|---:|
| \$200 | 72.1 | 0.532% | 0.850% | 4.718% | 68.480% | 68.709% |
| \$1,000 | 72.1 | 0.532% | 0.850% | 2.800% | 13.696% | 13.925% |
| \$10,000 | 72.1 | 0.532% | 0.850% | 0.785% | 1.370% | 1.599% |
| \$25,000 | 72.1 | 0.532% | 0.850% | 0.634% | 0.561% | 0.790% |
| \$60,000 | 72.1 | 0.532% | 0.850% | 0.577% | 0.289% | 0.518% |
