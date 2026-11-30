# Genesis v10 — Sleeve 2 Pure Symmetric Boyd L1 Turnover-Budget Multi-Asset Trend Gate 2 Report

- **Spec:** `SPEC_v10.0.md` | **Global Verdict:** **`FAIL — REJECT`**
- **Active Window:** `2008-05-01..2026-11-27` (`4674` trading days) | **Cumulative Trials:** `M = 172`
- **Manifest SHA-256:** `6a271e9b2534aa990d258a4b6402c502a3030a4aa620ef6235f751eff60c695f`

## 1. Binding 9-Gate Scorecard

| Gate | Status | Key Readings |
|---|---|---|
| `C1_max_dd` | **PASS** | `max_dd=0.11966033673393994` |
| `C2a_centre_gap` | **PASS** | `bracket_ok=True, cagr_gap_pp=-0.5362864993633476` |
| `C2b_plateau` | **PASS** | `passing_cells=9, total_cells=9` |
| `C3_turnover_and_timing` | **PASS** | `annualized_turnover=1.3678472369929622, traded_legs_per_yr=35.368421052631575, median_max_dd=0.11951837650449881, cagr_iqr_pp=0.1691969983332431` |
| `C4a_late_fill` | **PASS** | `bracket_ok=True, max_dd=0.120865046992228, cagr_gap_pp=-0.5826421497118872` |
| `C4b_doubled_cost` | **PASS** | `bracket_ok=True, max_dd=0.11969070950018268, cagr_gap_pp=-0.4937458975755371` |
| `C5_sleeve_complementarity` | **FAIL** | `daily_corr=0.6141872727788492, v3_excess_sr=0.6585439590379325, combo_excess_sr=0.6879786445756566, v3_max_dd=0.13844331038688462, combo_max_dd=0.11586789196807157` |
| `C6_oos_v10_global` | **FAIL** | `bracket_ok=True, max_dd=0.18363331271318728, cagr_gap_pp=0.08746641299293145, excess_sr=0.3699234665950832` |
| `tie_tripwire` | **PASS** | `statuses={'primary_own': 'CLEAR', 'primary_static': 'CLEAR', 'oos_own': 'CLEAR', 'oos_static': 'CLEAR'}` |

## 2. `PRIMARY` 3x3 Grid (`monthly_boyd_l1_topk`: `tau=0.115, K=2, min=1pp`, zero crash valve)

| Variant | CAGR | Max DD | Excess SR | Turnover/yr | Legs/yr | alpha* | Bench CAGR | Gap (pp) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `v6_fast` | 3.09% | 9.60% | 0.514 | 138.12% | 35.9 | 0.462 | 2.83% | -0.26 |
| `v6_canonical` | 3.24% | 11.18% | 0.504 | 137.19% | 35.7 | 0.533 | 3.04% | -0.20 |
| `v6_slow` | 3.25% | 11.68% | 0.483 | 135.63% | 35.9 | 0.556 | 3.11% | -0.14 |
| `v8_fast` | 3.44% | 12.75% | 0.509 | 140.61% | 35.6 | 0.604 | 3.25% | -0.19 |
| `v8_canonical` **(Centre)** | 3.68% | 11.97% | 0.548 | 136.78% | 35.4 | 0.569 | 3.15% | -0.54 |
| `v8_slow` | 3.75% | 11.39% | 0.572 | 133.01% | 35.4 | 0.543 | 3.07% | -0.68 |
| `v10_fast` | 3.80% | 11.52% | 0.586 | 138.63% | 35.7 | 0.549 | 3.09% | -0.71 |
| `v10_canonical` | 3.68% | 11.97% | 0.528 | 134.49% | 34.5 | 0.569 | 3.15% | -0.54 |
| `v10_slow` | 3.93% | 11.34% | 0.568 | 132.89% | 34.5 | 0.540 | 3.06% | -0.87 |

## 3. Sleeve Complementarity (`C5`), Sealed `OOS_V10_GLOBAL` (`C6`), UCITS Mirror (`V10-D7`), & Diagnostics

- **C5 `50/50` (`v3 + v10`):** Daily Corr `0.6142` (`< 0.60`), Combo Excess SR `0.688` vs `v3` `0.659`, Combo Max DD `11.59%` vs `v3` `13.84%`.
- **C6 Sealed `OOS_V10_GLOBAL` (`12/12` untouched, `0/74` overlap):** CAGR `3.16%`, Max DD `18.36%`, Excess SR `0.370`, Gap `+0.09 pp`, TO `137.69%/yr`, Legs `35.7/yr`.
- **V10-D7 `12`-ETF `100%` USD Acc LSE UCITS Mirror (`2020-03-02..2026-11-27`, `5 bps`/side):** CAGR `3.61%`, Max DD `14.86%`, Excess SR `0.150`, TO `149.15%/yr`, Legs `36.0/yr` (same-window US `PRIMARY` CAGR `4.35%`, DD `11.52%`).
- **Ablations (`PRIMARY` Centre):** Zero-Cap Exact (`periodic_21d_exact`) CAGR `3.90%` / DD `8.48%` / TO `441.63%` / `118.9` legs/yr; Tighter L1 (`tau=0.090, K=2`) CAGR `3.54%` / DD `13.16%` / TO `111.18%` / `35.5` legs/yr.
- **Huang `TSH` / `CVOL` (Zero Trend, Blended 50/50 Vol):** `TSH` (100% Static RP) CAGR `4.38%` / DD `21.07%` / SR `0.482` / TO `95.00%`; `CVOL` (`8%` Vol-Capped RP, `f===1`) CAGR `3.99%` / DD `19.37%` / SR `0.459` / TO `115.90%`.
- **DSR Excess (`M=10, 172`):** Ann SR `0.548`, Sampling-Floor DSR `(M=172)=0.3641`.

## 4. Track F Empirical Multi-Asset Cost & PH-Resident WHT Drag

| NAV (USD) | Legs/yr | Alpaca US (QII=0%) | Alpaca US (No-QII 25%) | IBKR US (QII=0%) | IBKR LSE UCITS Comm | IBKR LSE UCITS Total |
|---:|---:|---:|---:|---:|---:|---:|
| \$200 | 35.4 | 0.440% | 0.758% | 1.808% | 33.600% | 33.763% |
| \$1,000 | 35.4 | 0.440% | 0.758% | 1.678% | 6.720% | 6.883% |
| \$10,000 | 35.4 | 0.440% | 0.758% | 0.564% | 0.672% | 0.835% |
| \$25,000 | 35.4 | 0.440% | 0.758% | 0.508% | 0.269% | 0.432% |
| \$60,000 | 35.4 | 0.440% | 0.758% | 0.508% | 0.112% | 0.275% |
