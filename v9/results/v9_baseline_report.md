# Genesis v9 — Sleeve 2 Symmetric Boyd L1 Turnover-Budget Multi-Asset Trend Gate 2 Report

- **Spec:** `SPEC_v9.0.md` | **Global Verdict:** **`FAIL — REJECT`**
- **Active Window:** `2008-05-01..2026-11-27` (`4674` trading days) | **Cumulative Trials:** `M = 162`
- **Manifest SHA-256:** `c2cbecad6ccb9ae1ceb4ee04df1b14e8ca4965062e3a70be464ce82b44176d2a`

## 1. Binding 9-Gate Scorecard

| Gate | Status | Key Readings |
|---|---|---|
| `C1_max_dd` | **PASS** | `max_dd=0.07736331357105242` |
| `C2a_centre_gap` | **PASS** | `bracket_ok=True, cagr_gap_pp=-0.5076700283543456` |
| `C2b_plateau` | **PASS** | `passing_cells=9, total_cells=9` |
| `C3_turnover_and_timing` | **FAIL** | `annualized_turnover=1.5784438759141637, traded_legs_per_yr=40.436456996148905, median_max_dd=0.08338555207211629, cagr_iqr_pp=0.22226970508842925` |
| `C4a_late_fill` | **PASS** | `bracket_ok=True, max_dd=0.07968223796162877, cagr_gap_pp=-0.40411427365161234` |
| `C4b_doubled_cost` | **PASS** | `bracket_ok=True, max_dd=0.07739099350204326, cagr_gap_pp=-0.4588627165109216` |
| `C5_sleeve_complementarity` | **PASS** | `daily_corr=0.5429051292753448, v3_excess_sr=0.6585439590379325, combo_excess_sr=0.6922817087711438, v3_max_dd=0.13844331038688462, combo_max_dd=0.09328225257818734` |
| `C6_oos_v9_global` | **FAIL** | `bracket_ok=True, max_dd=0.09747411549300178, cagr_gap_pp=0.06604312356350839, excess_sr=0.3009859127662773` |
| `tie_tripwire` | **PASS** | `statuses={'primary_own': 'CLEAR', 'primary_static': 'CLEAR', 'oos_own': 'CLEAR', 'oos_static': 'CLEAR'}` |

## 2. `PRIMARY` 3x3 Grid (`monthly_boyd_l1_topk`: `tau=0.10, K=2, min=1pp`; Crash Valve `derisk>=25% -> sell-only, K=6, tau=0.40`)

| Variant | CAGR | Max DD | Excess SR | Turnover/yr | Legs/yr | Crash Valve | alpha* | Bench CAGR | Gap (pp) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `v6_fast` | 2.52% | 8.37% | 0.459 | 152.62% | 40.1 | 20 | 0.407 | 2.66% | +0.14 |
| `v6_canonical` | 2.86% | 8.58% | 0.499 | 155.34% | 40.4 | 23 | 0.416 | 2.69% | -0.17 |
| `v6_slow` | 2.84% | 8.15% | 0.487 | 152.51% | 40.1 | 22 | 0.397 | 2.63% | -0.21 |
| `v8_fast` | 2.71% | 7.59% | 0.474 | 159.53% | 40.8 | 23 | 0.372 | 2.56% | -0.15 |
| `v8_canonical` **(Centre)** | 3.08% | 7.74% | 0.539 | 157.84% | 40.4 | 23 | 0.379 | 2.58% | -0.51 |
| `v8_slow` | 3.20% | 9.54% | 0.520 | 153.06% | 40.0 | 21 | 0.459 | 2.82% | -0.38 |
| `v10_fast` | 2.82% | 9.33% | 0.452 | 163.89% | 41.2 | 25 | 0.450 | 2.79% | -0.03 |
| `v10_canonical` | 3.21% | 8.31% | 0.532 | 160.80% | 40.7 | 25 | 0.404 | 2.65% | -0.56 |
| `v10_slow` | 3.38% | 12.03% | 0.515 | 150.50% | 39.5 | 19 | 0.571 | 3.15% | -0.23 |

## 3. Sleeve Complementarity (`C5`), Sealed `OOS_V9_GLOBAL` (`C6`), UCITS Mirror (`V9-D7`), & Diagnostics

- **C5 `50/50` (`v3 + v9`):** Daily Corr `0.5429` (`< 0.60`), Combo Excess SR `0.692` vs `v3` `0.659`, Combo Max DD `9.33%` vs `v3` `13.84%`.
- **C6 Sealed `OOS_V9_GLOBAL` (`12/12` untouched, `0/62` overlap):** CAGR `2.07%`, Max DD `9.75%`, Excess SR `0.301`, Gap `+0.07 pp`, TO `149.17%/yr`, Legs `40.0/yr`, Crash Valve `21x`.
- **V9-D7 `12`-ETF `100%` USD Acc LSE UCITS Mirror (`2020-03-02..2026-11-27`, `5 bps`/side):** CAGR `3.74%`, Max DD `14.86%`, Excess SR `0.184`, TO `173.76%/yr`, Legs `42.3/yr`, Crash Valve `11x` (same-window US `PRIMARY` CAGR `3.52%`, DD `7.74%`).
- **Ablations (`PRIMARY` Centre):** Zero-Cap Exact (`periodic_21d_exact`) CAGR `3.90%` / DD `8.48%` / TO `441.63%` / `118.9` legs/yr; Plain L1 No-Valve (`tau=0.115, K=2`) CAGR `3.68%` / DD `11.97%` / TO `136.78%` / `35.4` legs/yr.
- **Huang `TSH` / `CVOL` (Zero Trend, Blended 50/50 Vol):** `TSH` (100% Static RP) CAGR `4.38%` / DD `21.07%` / SR `0.482` / TO `95.00%`; `CVOL` (`8%` Vol-Capped RP, `f===1`) CAGR `3.99%` / DD `19.37%` / SR `0.459` / TO `115.90%`.
- **DSR Excess (`M=10, 162`):** Ann SR `0.539`, Sampling-Floor DSR `(M=162)=0.3562`.

## 4. Track F Empirical Multi-Asset Cost & PH-Resident WHT Drag

| NAV (USD) | Legs/yr | Alpaca US (QII=0%) | Alpaca US (No-QII 25%) | IBKR US (QII=0%) | IBKR LSE UCITS Comm | IBKR LSE UCITS Total |
|---:|---:|---:|---:|---:|---:|---:|
| \$200 | 40.4 | 0.446% | 0.764% | 2.025% | 38.415% | 38.589% |
| \$1,000 | 40.4 | 0.446% | 0.764% | 1.862% | 7.683% | 7.857% |
| \$10,000 | 40.4 | 0.446% | 0.764% | 0.588% | 0.768% | 0.942% |
| \$25,000 | 40.4 | 0.446% | 0.764% | 0.525% | 0.307% | 0.481% |
| \$60,000 | 40.4 | 0.446% | 0.764% | 0.525% | 0.128% | 0.302% |
