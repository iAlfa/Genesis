# Genesis v3 — Frozen Gate 2 Multi-ETF Backtest Report

> Educational analysis only, not financial advice. A backtest is evidence, not proof.

## Global Verdict (`V3-C7`): **PASS — DEPLOY TO PAPER TRADING**

- **Start Date:** `2002-08`
- **Per-ETF Outcomes:** `SPY=PASS`, `EFA=PASS`, `IWM=PASS`
- **Manifest SHA-256:** `5b4ceb69057bc983a85b2998cb8c170afa3c527687d24942cb5514849b1713aa`

### Pooled 27-Variant Cross-ETF Correlation & Variance Summary (Diagnostic V3-D1)
- **Excess-over-SHY (27 variants across SPY/EFA/IWM):** `rho_hat=0.8651`, `N_hat(27)=4.51`, `v_emp_ann=0.0144` (collapsed below `1/(T-1)` floor: `True`)
- **Active-over-Benchmark (27 variants across SPY/EFA/IWM):** `rho_hat=0.7879`, `N_hat(27)=6.52`, `v_emp_ann=0.0351` (collapsed below `1/(T-1)` floor: `True`)

---
## SPY — Outcome: **PASS** (`2002-08-01..2026-11-05`, `6106` trading days)

- **Criterion 1 (Centre Max DD <= 18%):** `14.38%` (`True`)
- **Criterion 2 (Centre Gap <= 1.00 pp & Plateau >= 7/9):** `-2.61 pp` (`True`), Plateau `9/9` (`True`)
- **Criterion 5 (Late Fill & 6 bps Stress):** Late-Fill=`True`, Doubled-Cost=`True`
- **Episode Tie Tripwire:** `CLEAR` (min adjacent diff: `0.07673586443710961`)

### Table 1: 3×3 Grid Summary (Zero-Mean RMS Vol Targeting, No Kill Switch)

| ID | Target Vol | N | CAGR | Ann Vol | Ex SR | Raw SR | Max DD | Dur | Turnover | Avg W | % Cap=1 | 21d CVaR 1% | Bench W | Bench CAGR | Gap (pp) | LF DD | LF Gap | DC DD | DC Gap |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 6% | 20 | 6.07% | 6.64% | 0.61 | 0.92 | 11.08% | 516 | 624.51% | 49.47% | 2.59% | -4.74% | 21.53% | 4.05% | -2.02 | N/A | N/A | N/A | N/A |
| 2 | 6% | 40 | 6.06% | 6.47% | 0.62 | 0.94 | 11.50% | 490 | 257.73% | 46.96% | 0.69% | -5.23% | 22.19% | 4.12% | -1.94 | N/A | N/A | N/A | N/A |
| 3 | 6% | 60 | 5.84% | 6.42% | 0.59 | 0.92 | 11.67% | 487 | 151.80% | 45.61% | 0.57% | -5.66% | 22.46% | 4.14% | -1.69 | N/A | N/A | N/A | N/A |
| 4 | 8% | 20 | 7.22% | 8.58% | 0.61 | 0.86 | 16.98% | 623 | 693.73% | 63.68% | 12.89% | -6.03% | 30.86% | 4.94% | -2.28 | N/A | N/A | N/A | N/A |
| 5 | 8% | 40 | 7.16% | 8.53% | 0.60 | 0.85 | 14.38% | 537 | 315.12% | 61.43% | 8.30% | -6.73% | 26.66% | 4.54% | -2.61 | 15.00% | -2.43 | 14.43% | -2.51 |
| 6 | 8% | 60 | 7.02% | 8.47% | 0.59 | 0.84 | 14.21% | 530 | 187.28% | 59.75% | 6.57% | -7.29% | 26.42% | 4.52% | -2.50 | N/A | N/A | N/A | N/A |
| 7 | 10% | 20 | 8.39% | 10.16% | 0.63 | 0.84 | 22.05% | 631 | 587.65% | 74.20% | 29.54% | -7.37% | 38.77% | 5.68% | -2.71 | N/A | N/A | N/A | N/A |
| 8 | 10% | 40 | 8.23% | 10.30% | 0.61 | 0.82 | 20.72% | 624 | 289.69% | 73.21% | 21.93% | -8.11% | 36.72% | 5.49% | -2.75 | N/A | N/A | N/A | N/A |
| 9 | 10% | 60 | 8.08% | 10.36% | 0.59 | 0.80 | 20.31% | 673 | 198.91% | 72.04% | 17.57% | -8.91% | 36.08% | 5.43% | -2.65 | N/A | N/A | N/A | N/A |

### Diagnostic V3-D1 (Informational): Excess-over-SHY DSR & Active DIR
- Excess SR (ann): `0.6028` | `gamma_3=-0.700`, `gamma_4=6.561` | Implied `N_hat=1.13` (`rho_hat=0.9834`) | `v_emp_ann=0.0002` (below floor: `True`)
- Active IR (ann): `0.5380` | `gamma_3=-1.016`, `gamma_4=9.346` | Implied `N_hat=1.48` (`rho_hat=0.9406`) | `v_emp_ann=0.0004` (below floor: `True`)
- **`*` Warning `[single-trial PSR(0) fallback: N_hat <= 2.0]`:** Implied independent trials `N_hat <= 2.0`; the `N_hat` column reports unadjusted single-trial `PSR(0)` rather than deflated `DSR` (Bailey & Lopez de Prado Appendix B).

| Series | Variance Tier | V_ann | N_hat | M=9 | M=27 | M=77 | M=95 |
|---|---|---|---|---|---|---|---|
| Excess DSR | `empirical_grid` | 0.0002 | 0.9983 (PSR0*) | 0.9976 | 0.9974 | 0.9972 | 0.9971 |
| Excess DSR | `sampling_floor_1_over_Tm1` | 0.0413 | 0.9983 (PSR0*) | 0.9230 | 0.8223 | 0.6992 | 0.6729 |
| Excess DSR | `prior_v_ann_0.10` | 0.1000 | 0.9983 (PSR0*) | 0.7229 | 0.4249 | 0.2075 | 0.1760 |
| Excess DSR | `prior_v_ann_0.25` | 0.2500 | 0.9983 (PSR0*) | 0.2222 | 0.0228 | 0.0014 | 0.0008 |
| Excess DSR | `prior_v_ann_0.50` | 0.5000 | 0.9983 (PSR0*) | 0.0109 | 0.0000 | 0.0000 | 0.0000 |
| Active DIR | `empirical_grid` | 0.0004 | 0.9953 (PSR0*) | 0.9931 | 0.9921 | 0.9913 | 0.9911 |
| Active DIR | `sampling_floor_1_over_Tm1` | 0.0413 | 0.9953 (PSR0*) | 0.8658 | 0.7281 | 0.5819 | 0.5529 |
| Active DIR | `prior_v_ann_0.10` | 0.1000 | 0.9953 (PSR0*) | 0.6086 | 0.3078 | 0.1303 | 0.1075 |
| Active DIR | `prior_v_ann_0.25` | 0.2500 | 0.9953 (PSR0*) | 0.1412 | 0.0106 | 0.0005 | 0.0003 |
| Active DIR | `prior_v_ann_0.50` | 0.5000 | 0.9953 (PSR0*) | 0.0047 | 0.0000 | 0.0000 | 0.0000 |

### Diagnostic V3-D2 (Informational): Direct JKM Delta-SR & DeMiguel Delta-CER
- **vs. 100% SPY Buy-and-Hold:** ΔSR=`0.0684` (`z=0.65`, `p=0.5128`) | ΔCER (pp): γ=2 `-2.02`, γ=5 `2.32`, γ=10 `9.55`
- **vs. Matched Static Benchmark:** ΔSR=`0.0787` (`z=0.79`, `p=0.4316`) | ΔCER (pp): γ=2 `2.19`, γ=5 `1.39`, γ=10 `0.05`

### Diagnostic V3-D3 (Informational): Sub-Periods, Leave-One-Crisis-Out & Top-3 Episodes

| Slice | Strat CAGR | Bench CAGR | Gap (pp) | Strat Ex SR | Bench Ex SR | Strat Max DD | Bench Max DD |
|---|---|---|---|---|---|---|---|
| `2002-08-01..2009-12-31` | 6.14% | 3.98% | -2.16 | 0.35 | 0.13 | 14.38% | 14.37% |
| `2010-01-04..2019-12-31` | 7.99% | 4.44% | -3.55 | 0.79 | 0.84 | 10.13% | 4.80% |
| `2020-01-02..2026-11-05` | 7.05% | 5.31% | -1.74 | 0.60 | 0.68 | 13.84% | 10.11% |
- **LOCO `ex_gfc_2008_2009`** (removed `377` days): Strat CAGR `7.97%` vs Bench `5.11%` (gap `-2.85 pp`), Ex SR `0.71` vs Bench `0.74` (JKM `p=0.7324`, ΔCER γ=5 `1.51 pp`) | vs B&H Ex SR `0.75` (JKM `p=0.6831`, ΔCER γ=5 `-1.17 pp`)
- **LOCO `ex_covid_2020`** (removed `82` days): Strat CAGR `7.42%` vs Bench `4.56%` (gap `-2.86 pp`), Ex SR `0.64` vs Bench `0.56` (JKM `p=0.4121`, ΔCER γ=5 `1.61 pp`) | vs B&H Ex SR `0.57` (JKM `p=0.4923`, ΔCER γ=5 `1.57 pp`)

| Rank | Start | Trough | End | Status | Truncated | Equity Depth | Centre Local DD | Centre Global DD |
|---|---|---|---|---|---|---|---|---|
| 1 | `2007-10-09` | `2009-03-09` | `2012-08-16` | RECOVERED | False | 55.19% | 14.38% | 14.38% |
| 2 | `2000-03-24` | `2002-10-09` | `2006-10-26` | RECOVERED | True | 47.52% | 6.49% | 6.49% |
| 3 | `2020-02-19` | `2020-03-23` | `2020-08-10` | RECOVERED | False | 33.72% | 11.90% | 11.90% |

### Diagnostic V3-D4 (Informational): Exposure, Cap Binding, Tail Risk & Vol Stability

| Portfolio | Avg W | P10 / P50 / P90 W | % Cap=1 | Ann Vol | Real/Tgt Vol | Vol-of-Vol | 21d CVaR 1% | 21d CVaR 5% | 21d Exc 95% | 21d Exc 99% |
|---|---|---|---|---|---|---|---|---|---|---|
| Centre (`8%/40`) | 61.43% | 31.02% / 63.27% / 95.01% | 8.30% | 8.53% | 1.07 | 2.79% | -6.73% | -4.65% | 4.34% | 5.37% |
| Matched Benchmark | 26.74% | 25.98% / 26.79% / 27.44% | 0.00% | 4.73% | N/A | 2.46% | -4.76% | -2.72% | 2.67% | 3.80% |
| 100% SPY B&H | 100.00% | 100.00% / 100.00% / 100.00% | 100.00% | 18.76% | N/A | 10.59% | -19.44% | -10.90% | 9.56% | 14.26% |

### Diagnostic V3-D5 (Informational): Ablations & Cost Realism
- **Monthly Rebalance Ablation (0 buffer, 3 bps):** CAGR `7.23%`, Max DD `18.25%`, Ex SR `0.58`, Turnover `251.38%`, % Cap=1 `8.83%`, Gap `-2.68 pp`
- **10 bps/side Crash-Spread Stress:** CAGR `6.92%`, Max DD `14.50%`, Ex SR `0.58`, Gap `-2.38 pp`
- **Raw-SHY Cash Bound:** Adj `7.16%` vs Raw `6.35%` (diff `0.8041 pp`, Raw Max DD `17.76%`)
- **SPY v2 Demeaned-std Bridge (`8%/40`):** Demeaned-std CAGR `7.08%`, Max DD `15.15%`, Raw SR `0.85`; RMS minus std CAGR = `0.0763 pp`

---
## EFA — Outcome: **PASS** (`2002-08-01..2026-11-05`, `6106` trading days)

- **Criterion 1 (Centre Max DD <= 20%):** `18.45%` (`True`)
- **Criterion 2 (Centre Gap <= 1.00 pp & Plateau >= 7/9):** `-1.18 pp` (`True`), Plateau `9/9` (`True`)
- **Criterion 5 (Late Fill & 6 bps Stress):** Late-Fill=`True`, Doubled-Cost=`True`
- **Episode Tie Tripwire:** `CLEAR` (min adjacent diff: `0.01763284627406908`)

### Table 1: 3×3 Grid Summary (Zero-Mean RMS Vol Targeting, No Kill Switch)

| ID | Target Vol | N | CAGR | Ann Vol | Ex SR | Raw SR | Max DD | Dur | Turnover | Avg W | % Cap=1 | 21d CVaR 1% | Bench W | Bench CAGR | Gap (pp) | LF DD | LF Gap | DC DD | DC Gap |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 6% | 20 | 4.03% | 6.61% | 0.33 | 0.63 | 15.79% | 824 | 495.58% | 43.07% | 1.28% | -4.92% | 24.61% | 3.57% | -0.46 | N/A | N/A | N/A | N/A |
| 2 | 6% | 40 | 4.35% | 6.46% | 0.38 | 0.69 | 15.17% | 762 | 193.93% | 41.21% | 0.46% | -5.34% | 23.75% | 3.52% | -0.83 | N/A | N/A | N/A | N/A |
| 3 | 6% | 60 | 4.38% | 6.44% | 0.39 | 0.70 | 14.50% | 804 | 114.14% | 40.44% | 0.21% | -5.70% | 22.85% | 3.46% | -0.92 | N/A | N/A | N/A | N/A |
| 4 | 8% | 20 | 4.55% | 8.68% | 0.32 | 0.56 | 19.97% | 954 | 645.41% | 56.39% | 5.36% | -6.52% | 30.40% | 3.93% | -0.62 | N/A | N/A | N/A | N/A |
| 5 | 8% | 40 | 4.98% | 8.53% | 0.38 | 0.61 | 18.45% | 824 | 255.93% | 54.35% | 3.64% | -7.14% | 28.25% | 3.80% | -1.18 | 18.31% | -1.01 | 18.53% | -1.10 |
| 6 | 8% | 60 | 4.93% | 8.48% | 0.37 | 0.61 | 18.84% | 906 | 154.31% | 53.10% | 3.21% | -7.69% | 28.78% | 3.83% | -1.09 | N/A | N/A | N/A | N/A |
| 7 | 10% | 20 | 5.18% | 10.57% | 0.34 | 0.53 | 23.67% | 971 | 677.88% | 67.92% | 14.44% | -8.04% | 35.67% | 4.25% | -0.93 | N/A | N/A | N/A | N/A |
| 8 | 10% | 40 | 5.58% | 10.50% | 0.38 | 0.57 | 22.72% | 1315 | 302.27% | 66.42% | 9.97% | -8.90% | 34.33% | 4.17% | -1.41 | N/A | N/A | N/A | N/A |
| 9 | 10% | 60 | 5.53% | 10.48% | 0.37 | 0.57 | 22.56% | 906 | 184.39% | 65.03% | 8.39% | -9.57% | 34.08% | 4.15% | -1.38 | N/A | N/A | N/A | N/A |

### Diagnostic V3-D1 (Informational): Excess-over-SHY DSR & Active DIR
- Excess SR (ann): `0.3757` | `gamma_3=-0.578`, `gamma_4=6.508` | Implied `N_hat=1.12` (`rho_hat=0.9854`) | `v_emp_ann=0.0006` (below floor: `True`)
- Active IR (ann): `0.3003` | `gamma_3=-0.707`, `gamma_4=8.907` | Implied `N_hat=1.50` (`rho_hat=0.9370`) | `v_emp_ann=0.0037` (below floor: `True`)
- **`*` Warning `[single-trial PSR(0) fallback: N_hat <= 2.0]`:** Implied independent trials `N_hat <= 2.0`; the `N_hat` column reports unadjusted single-trial `PSR(0)` rather than deflated `DSR` (Bailey & Lopez de Prado Appendix B).

| Series | Variance Tier | V_ann | N_hat | M=9 | M=27 | M=77 | M=95 |
|---|---|---|---|---|---|---|---|
| Excess DSR | `empirical_grid` | 0.0006 | 0.9668 (PSR0*) | 0.9517 | 0.9455 | 0.9401 | 0.9391 |
| Excess DSR | `sampling_floor_1_over_Tm1` | 0.0413 | 0.9668 (PSR0*) | 0.6277 | 0.4289 | 0.2796 | 0.2550 |
| Excess DSR | `prior_v_ann_0.10` | 0.1000 | 0.9668 (PSR0*) | 0.3035 | 0.0967 | 0.0268 | 0.0203 |
| Excess DSR | `prior_v_ann_0.25` | 0.2500 | 0.9668 (PSR0*) | 0.0300 | 0.0009 | 0.0000 | 0.0000 |
| Excess DSR | `prior_v_ann_0.50` | 0.5000 | 0.9668 (PSR0*) | 0.0003 | 0.0000 | 0.0000 | 0.0000 |
| Active DIR | `empirical_grid` | 0.0037 | 0.9289 (PSR0*) | 0.8451 | 0.8063 | 0.7713 | 0.7645 |
| Active DIR | `sampling_floor_1_over_Tm1` | 0.0413 | 0.9289 (PSR0*) | 0.4832 | 0.2920 | 0.1705 | 0.1522 |
| Active DIR | `prior_v_ann_0.10` | 0.1000 | 0.9289 (PSR0*) | 0.1887 | 0.0476 | 0.0108 | 0.0079 |
| Active DIR | `prior_v_ann_0.25` | 0.2500 | 0.9289 (PSR0*) | 0.0123 | 0.0002 | 0.0000 | 0.0000 |
| Active DIR | `prior_v_ann_0.50` | 0.5000 | 0.9289 (PSR0*) | 0.0001 | 0.0000 | 0.0000 | 0.0000 |

### Diagnostic V3-D2 (Informational): Direct JKM Delta-SR & DeMiguel Delta-CER
- **vs. 100% EFA Buy-and-Hold:** ΔSR=`0.0236` (`z=0.23`, `p=0.8144`) | ΔCER (pp): γ=2 `-0.47`, γ=5 `5.01`, γ=10 `14.15`
- **vs. Matched Static Benchmark:** ΔSR=`0.0404` (`z=0.42`, `p=0.6747`) | ΔCER (pp): γ=2 `0.91`, γ=5 `0.27`, γ=10 `-0.80`

### Diagnostic V3-D3 (Informational): Sub-Periods, Leave-One-Crisis-Out & Top-3 Episodes

| Slice | Strat CAGR | Bench CAGR | Gap (pp) | Strat Ex SR | Bench Ex SR | Strat Max DD | Bench Max DD |
|---|---|---|---|---|---|---|---|
| `2002-08-01..2009-12-31` | 9.00% | 5.28% | -3.72 | 0.66 | 0.30 | 17.74% | 18.45% |
| `2010-01-04..2019-12-31` | 2.95% | 2.55% | -0.40 | 0.25 | 0.31 | 16.56% | 7.19% |
| `2020-01-02..2026-11-05` | 3.72% | 4.05% | 0.33 | 0.26 | 0.45 | 18.45% | 12.57% |
- **LOCO `ex_gfc_2008_2009`** (removed `377` days): Strat CAGR `5.76%` vs Bench `4.39%` (gap `-1.38 pp`), Ex SR `0.48` vs Bench `0.52` (JKM `p=0.6639`, ΔCER γ=5 `0.32 pp`) | vs B&H Ex SR `0.53` (JKM `p=0.5529`, ΔCER γ=5 `0.93 pp`)
- **LOCO `ex_covid_2020`** (removed `82` days): Strat CAGR `5.32%` vs Bench `3.91%` (gap `-1.42 pp`), Ex SR `0.42` vs Bench `0.37` (JKM `p=0.5987`, ΔCER γ=5 `0.49 pp`) | vs B&H Ex SR `0.39` (JKM `p=0.7310`, ΔCER γ=5 `4.23 pp`)

| Rank | Start | Trough | End | Status | Truncated | Equity Depth | Centre Local DD | Centre Global DD |
|---|---|---|---|---|---|---|---|---|
| 1 | `2007-10-31` | `2009-03-09` | `2014-06-06` | RECOVERED | False | 61.04% | 17.74% | 17.74% |
| 2 | `2018-01-26` | `2020-03-23` | `2020-11-16` | RECOVERED | False | 34.19% | 16.73% | 16.73% |
| 3 | `2001-08-27` | `2003-03-12` | `2003-10-14` | RECOVERED | True | 31.30% | 6.05% | 6.05% |

### Diagnostic V3-D4 (Informational): Exposure, Cap Binding, Tail Risk & Vol Stability

| Portfolio | Avg W | P10 / P50 / P90 W | % Cap=1 | Ann Vol | Real/Tgt Vol | Vol-of-Vol | 21d CVaR 1% | 21d CVaR 5% | 21d Exc 95% | 21d Exc 99% |
|---|---|---|---|---|---|---|---|---|---|---|
| Centre (`8%/40`) | 54.35% | 28.81% / 55.03% / 80.54% | 3.64% | 8.53% | 1.07 | 2.51% | -7.14% | -4.95% | 4.55% | 5.78% |
| Matched Benchmark | 28.27% | 27.42% / 28.33% / 29.10% | 0.00% | 5.60% | N/A | 2.75% | -5.46% | -3.32% | 3.17% | 4.47% |
| 100% EFA B&H | 100.00% | 100.00% / 100.00% / 100.00% | 100.00% | 20.69% | N/A | 11.25% | -20.80% | -12.32% | 10.73% | 15.78% |

### Diagnostic V3-D5 (Informational): Ablations & Cost Realism
- **Monthly Rebalance Ablation (0 buffer, 3 bps):** CAGR `5.07%`, Max DD `22.32%`, Ex SR `0.37`, Turnover `201.85%`, % Cap=1 `3.47%`, Gap `-1.27 pp`
- **10 bps/side Crash-Spread Stress:** CAGR `4.80%`, Max DD `18.64%`, Ex SR `0.36`, Gap `-1.00 pp`
- **Raw-SHY Cash Bound:** Adj `4.98%` vs Raw `4.07%` (diff `0.9141 pp`, Raw Max DD `19.99%`)

---
## IWM — Outcome: **PASS** (`2002-08-01..2026-11-05`, `6106` trading days)

- **Criterion 1 (Centre Max DD <= 20%):** `16.91%` (`True`)
- **Criterion 2 (Centre Gap <= 1.00 pp & Plateau >= 7/9):** `-0.19 pp` (`True`), Plateau `9/9` (`True`)
- **Criterion 5 (Late Fill & 6 bps Stress):** Late-Fill=`True`, Doubled-Cost=`True`
- **Episode Tie Tripwire:** `CLEAR` (min adjacent diff: `0.024604012778204953`)

### Table 1: 3×3 Grid Summary (Zero-Mean RMS Vol Targeting, No Kill Switch)

| ID | Target Vol | N | CAGR | Ann Vol | Ex SR | Raw SR | Max DD | Dur | Turnover | Avg W | % Cap=1 | 21d CVaR 1% | Bench W | Bench CAGR | Gap (pp) | LF DD | LF Gap | DC DD | DC Gap |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 6% | 20 | 4.24% | 6.49% | 0.36 | 0.67 | 13.20% | 700 | 337.07% | 34.19% | 0.11% | -5.16% | 22.51% | 4.05% | -0.19 | N/A | N/A | N/A | N/A |
| 2 | 6% | 40 | 4.06% | 6.31% | 0.34 | 0.66 | 13.38% | 718 | 122.88% | 32.79% | 0.00% | -5.95% | 22.80% | 4.08% | 0.02 | N/A | N/A | N/A | N/A |
| 3 | 6% | 60 | 4.13% | 6.32% | 0.35 | 0.67 | 13.17% | 672 | 83.51% | 32.09% | 0.00% | -6.52% | 22.49% | 4.05% | -0.08 | N/A | N/A | N/A | N/A |
| 4 | 8% | 20 | 4.80% | 8.60% | 0.35 | 0.59 | 17.22% | 752 | 492.97% | 45.32% | 0.61% | -6.87% | 28.76% | 4.60% | -0.20 | N/A | N/A | N/A | N/A |
| 5 | 8% | 40 | 4.75% | 8.42% | 0.35 | 0.59 | 16.91% | 752 | 186.41% | 43.68% | 0.00% | -7.96% | 28.27% | 4.56% | -0.19 | 16.72% | -0.22 | 16.97% | -0.13 |
| 6 | 8% | 60 | 4.87% | 8.40% | 0.37 | 0.61 | 17.29% | 752 | 118.22% | 42.75% | 0.00% | -8.51% | 28.88% | 4.61% | -0.26 | N/A | N/A | N/A | N/A |
| 7 | 10% | 20 | 5.41% | 10.69% | 0.35 | 0.55 | 20.08% | 752 | 602.19% | 56.24% | 3.24% | -8.57% | 33.35% | 5.00% | -0.41 | N/A | N/A | N/A | N/A |
| 8 | 10% | 40 | 5.40% | 10.53% | 0.36 | 0.55 | 20.79% | 752 | 242.97% | 54.37% | 1.64% | -9.80% | 34.52% | 5.09% | -0.31 | N/A | N/A | N/A | N/A |
| 9 | 10% | 60 | 5.31% | 10.49% | 0.35 | 0.55 | 23.27% | 752 | 152.55% | 53.30% | 1.08% | -10.68% | 38.43% | 5.42% | 0.12 | N/A | N/A | N/A | N/A |

### Diagnostic V3-D1 (Informational): Excess-over-SHY DSR & Active DIR
- Excess SR (ann): `0.3511` | `gamma_3=-0.428`, `gamma_4=4.915` | Implied `N_hat=1.11` (`rho_hat=0.9867`) | `v_emp_ann=0.0000` (below floor: `True`)
- Active IR (ann): `0.0870` | `gamma_3=-0.614`, `gamma_4=8.872` | Implied `N_hat=1.58` (`rho_hat=0.9271`) | `v_emp_ann=0.0017` (below floor: `True`)
- **`*` Warning `[single-trial PSR(0) fallback: N_hat <= 2.0]`:** Implied independent trials `N_hat <= 2.0`; the `N_hat` column reports unadjusted single-trial `PSR(0)` rather than deflated `DSR` (Bailey & Lopez de Prado Appendix B).

| Series | Variance Tier | V_ann | N_hat | M=9 | M=27 | M=77 | M=95 |
|---|---|---|---|---|---|---|---|
| Excess DSR | `empirical_grid` | 0.0000 | 0.9573 (PSR0*) | 0.9525 | 0.9508 | 0.9494 | 0.9492 |
| Excess DSR | `sampling_floor_1_over_Tm1` | 0.0413 | 0.9573 (PSR0*) | 0.5818 | 0.3821 | 0.2403 | 0.2176 |
| Excess DSR | `prior_v_ann_0.10` | 0.1000 | 0.9573 (PSR0*) | 0.2625 | 0.0773 | 0.0199 | 0.0149 |
| Excess DSR | `prior_v_ann_0.25` | 0.2500 | 0.9573 (PSR0*) | 0.0225 | 0.0006 | 0.0000 | 0.0000 |
| Excess DSR | `prior_v_ann_0.50` | 0.5000 | 0.9573 (PSR0*) | 0.0002 | 0.0000 | 0.0000 | 0.0000 |
| Active DIR | `empirical_grid` | 0.0017 | 0.6655 (PSR0*) | 0.5476 | 0.5067 | 0.4738 | 0.4677 |
| Active DIR | `sampling_floor_1_over_Tm1` | 0.0413 | 0.6655 (PSR0*) | 0.1377 | 0.0549 | 0.0224 | 0.0187 |
| Active DIR | `prior_v_ann_0.10` | 0.1000 | 0.6655 (PSR0*) | 0.0265 | 0.0032 | 0.0004 | 0.0003 |
| Active DIR | `prior_v_ann_0.25` | 0.2500 | 0.6655 (PSR0*) | 0.0005 | 0.0000 | 0.0000 | 0.0000 |
| Active DIR | `prior_v_ann_0.50` | 0.5000 | 0.6655 (PSR0*) | 0.0000 | 0.0000 | 0.0000 | 0.0000 |

### Diagnostic V3-D2 (Informational): Direct JKM Delta-SR & DeMiguel Delta-CER
- **vs. 100% IWM Buy-and-Hold:** ΔSR=`-0.0717` (`z=-0.81`, `p=0.4187`) | ΔCER (pp): γ=2 `-2.10`, γ=5 `5.42`, γ=10 `17.96`
- **vs. Matched Static Benchmark:** ΔSR=`-0.0578` (`z=-0.68`, `p=0.4968`) | ΔCER (pp): γ=2 `0.02`, γ=5 `-0.45`, γ=10 `-1.22`

### Diagnostic V3-D3 (Informational): Sub-Periods, Leave-One-Crisis-Out & Top-3 Episodes

| Slice | Strat CAGR | Bench CAGR | Gap (pp) | Strat Ex SR | Bench Ex SR | Strat Max DD | Bench Max DD |
|---|---|---|---|---|---|---|---|
| `2002-08-01..2009-12-31` | 6.80% | 5.07% | -1.73 | 0.43 | 0.25 | 9.80% | 16.91% |
| `2010-01-04..2019-12-31` | 4.85% | 4.37% | -0.48 | 0.46 | 0.61 | 13.86% | 8.45% |
| `2020-01-02..2026-11-05` | 2.42% | 4.29% | 1.87 | 0.11 | 0.38 | 16.91% | 13.02% |
- **LOCO `ex_gfc_2008_2009`** (removed `377` days): Strat CAGR `5.13%` vs Bench `5.07%` (gap `-0.07 pp`), Ex SR `0.41` vs Bench `0.55` (JKM `p=0.0744`, ΔCER γ=5 `-0.69 pp`) | vs B&H Ex SR `0.55` (JKM `p=0.0641`, ΔCER γ=5 `1.48 pp`)
- **LOCO `ex_covid_2020`** (removed `82` days): Strat CAGR `5.10%` vs Bench `4.66%` (gap `-0.44 pp`), Ex SR `0.40` vs Bench `0.45` (JKM `p=0.5825`, ΔCER γ=5 `-0.23 pp`) | vs B&H Ex SR `0.46` (JKM `p=0.4689`, ΔCER γ=5 `4.19 pp`)

| Rank | Start | Trough | End | Status | Truncated | Equity Depth | Centre Local DD | Centre Global DD |
|---|---|---|---|---|---|---|---|---|
| 1 | `2007-07-13` | `2009-03-09` | `2011-02-08` | RECOVERED | False | 58.64% | 9.80% | 9.80% |
| 2 | `2018-08-31` | `2020-03-23` | `2020-11-09` | RECOVERED | False | 41.13% | 15.99% | 15.99% |
| 3 | `2000-07-17` | `2002-10-09` | `2003-10-13` | RECOVERED | True | 38.67% | 5.01% | 5.01% |

### Diagnostic V3-D4 (Informational): Exposure, Cap Binding, Tail Risk & Vol Stability

| Portfolio | Avg W | P10 / P50 / P90 W | % Cap=1 | Ann Vol | Real/Tgt Vol | Vol-of-Vol | 21d CVaR 1% | 21d CVaR 5% | 21d Exc 95% | 21d Exc 99% |
|---|---|---|---|---|---|---|---|---|---|---|
| Centre (`8%/40`) | 43.68% | 24.46% / 42.59% / 62.14% | 0.00% | 8.42% | 1.05 | 2.27% | -7.96% | -4.96% | 4.62% | 5.78% |
| Matched Benchmark | 28.31% | 27.23% / 28.38% / 29.36% | 0.00% | 6.41% | N/A | 2.81% | -6.78% | -3.72% | 3.76% | 5.07% |
| 100% IWM B&H | 100.00% | 100.00% / 100.00% / 100.00% | 100.00% | 23.66% | N/A | 11.13% | -25.34% | -13.80% | 13.01% | 18.16% |

### Diagnostic V3-D5 (Informational): Ablations & Cost Realism
- **Monthly Rebalance Ablation (0 buffer, 3 bps):** CAGR `4.80%`, Max DD `25.30%`, Ex SR `0.35`, Turnover `163.09%`, % Cap=1 `0.00%`, Gap `-0.24 pp`
- **10 bps/side Crash-Spread Stress:** CAGR `4.61%`, Max DD `17.04%`, Ex SR `0.34`, Gap `-0.05 pp`
- **Raw-SHY Cash Bound:** Adj `4.75%` vs Raw `3.62%` (diff `1.1254 pp`, Raw Max DD `18.76%`)
