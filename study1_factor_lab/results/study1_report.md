# Genesis Study No. 1: Pure Empirical Factor Lab (1963–2026)

> **Educational quantitative research only.** Zero strategy trials burned in `v3/TRIAL_LEDGER.json`. All returns come from Kenneth French's academic paper portfolios (thousands of stocks, zero transaction costs, zero short-borrow fees, zero taxes).

- **Generated (UTC):** `2026-12-01 13:38:26Z`
- **Sample Window:** `1963-07-01` to `2026-09-30` (`15,918` trading days)

---

## 1. Long/Short vs. Long-Only Factor Legs (Full Sample: 1963–2026)

Dollar-neutral L/S legs are evaluated **collateralized** (`RF + Factor`), so Total CAGR and Max DD are directly comparable to Long-Only portfolios (both rest on the same T-bill base `RF`).

| Portfolio | CAGR | Ann Vol | Excess Sharpe | Max DD | Max DD Days | Full Corr to Mkt | Stress Corr (`Mkt<-1%`) | Stress Mean (bps/d) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Mkt (Buy & Hold) | 10.86% | 16.20% | 0.45 | 54.57% | 1653 | +1.00 | +1.00 | -177.2 |
| RF (T-Bill Cash) | 4.41% | 0.20% | 0.00 | 0.00% | 0 | -0.02 | +0.13 | +1.7 |
| LS HML (Value, Collat) | 7.85% | 9.33% | 0.39 | 53.50% | 4525 | -0.17 | +0.14 | +27.2 |
| LS RMW (Profitability, Collat) | 7.40% | 6.57% | 0.46 | 37.60% | 1838 | -0.22 | -0.15 | +22.3 |
| LS CMA (Investment, Collat) | 7.38% | 6.14% | 0.49 | 22.70% | 2234 | -0.35 | -0.10 | +29.1 |
| LS Mom (Momentum, Collat) | 11.39% | 12.55% | 0.58 | 63.29% | 4490 | -0.11 | -0.13 | +10.6 |
| LS SMB (Size, Collat) | 5.58% | 8.75% | 0.17 | 34.91% | 1754 | -0.05 | -0.04 | -1.6 |
| LO Value (50/50 Small+Big) | 14.15% | 17.67% | 0.59 | 67.20% | 1433 | +0.89 | +0.83 | -169.3 |
| LO Prof (50/50 Small+Big) | 13.12% | 16.52% | 0.57 | 54.18% | 1233 | +0.97 | +0.94 | -176.5 |
| LO Inv (50/50 Small+Big) | 13.66% | 16.53% | 0.60 | 58.27% | 877 | +0.95 | +0.91 | -173.0 |
| LO Mom (50/50 Small+Big) | 15.85% | 17.74% | 0.68 | 53.68% | 864 | +0.94 | +0.87 | -187.0 |
| LO Big Value | 13.05% | 18.90% | 0.52 | 68.16% | 1497 | +0.88 | +0.83 | -176.0 |
| LO Big Prof | 12.09% | 16.47% | 0.51 | 49.86% | 1455 | +0.98 | +0.95 | -173.5 |
| LO Big Inv | 12.76% | 16.10% | 0.56 | 53.53% | 1266 | +0.95 | +0.91 | -164.2 |
| LO Big Mom | 13.33% | 17.86% | 0.55 | 49.95% | 1339 | +0.94 | +0.87 | -187.1 |

### Long-Leg vs. Short-Leg Attribution (Where Does the Academic L/S Edge Come From?)

| Factor | Long Leg CAGR | Short Leg CAGR | Long Excess SR | Short Excess SR | Long Max DD | Short Max DD |
|---|---:|---:|---:|---:|---:|---:|
| Value (HML) | 14.15% | 10.01% | 0.59 | 0.38 | 67.20% | 60.44% |
| Profitability (RMW) | 13.12% | 9.34% | 0.57 | 0.34 | 54.18% | 70.71% |
| Investment (CMA) | 13.66% | 9.93% | 0.60 | 0.37 | 58.27% | 62.25% |
| Momentum (Mom) | 15.85% | 7.20% | 0.68 | 0.23 | 53.68% | 74.19% |

---

## 2. Multi-Factor Ensembles vs. Single-Index Market Timing

### Daily Factor Excess-Return Correlation Matrix (1963–2026)

| Factor | Mkt-RF | SMB | HML | RMW | CMA | Mom |
|---|---:|---:|---:|---:|---:|---:|
| `mkt_rf` | +1.00 | -0.05 | -0.17 | -0.22 | -0.35 | -0.11 |
| `smb` | -0.05 | +1.00 | +0.15 | -0.27 | +0.03 | -0.07 |
| `hml` | -0.17 | +0.15 | +1.00 | +0.07 | +0.55 | -0.27 |
| `rmw` | -0.22 | -0.27 | +0.07 | +1.00 | +0.13 | +0.05 |
| `cma` | -0.35 | +0.03 | +0.55 | +0.13 | +1.00 | +0.02 |
| `mom` | -0.11 | -0.07 | -0.27 | +0.05 | +0.02 | +1.00 |

### Full Sample (1963–2026) vs. Pre-2000 vs. Modern ETF Era (2000–2026)

| Portfolio | Full CAGR | Full Vol | Full SR | Full Max DD | Pre-2000 SR | Modern (2000–26) CAGR | Modern SR | Modern Max DD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Mkt (Buy & Hold) | 10.86% | 16.20% | 0.45 | 54.57% | 0.50 | 8.53% | 0.42 | 54.57% |
| Timing: Mkt 8% RMS-40 Vol-Target | 8.06% | 8.35% | 0.45 | 26.79% | 0.44 | 5.69% | 0.46 | 22.24% |
| Timing: Mkt 200d SMA | 11.03% | 10.71% | 0.63 | 29.06% | 0.78 | 6.81% | 0.46 | 29.06% |
| Ensemble 3F L/S (Val+Prof+Mom, Collat) | 9.34% | 5.20% | 0.91 | 26.53% | 1.79 | 5.31% | 0.49 | 26.53% |
| Ensemble 4F L/S (Val+Prof+Inv+Mom, Collat) | 8.90% | 4.73% | 0.91 | 21.77% | 1.69 | 5.13% | 0.51 | 21.77% |
| Ensemble 3F Long-Only (Val+Prof+Mom) | 14.49% | 16.79% | 0.63 | 57.34% | 0.81 | 11.34% | 0.52 | 57.34% |
| Ensemble 4F Long-Only (Val+Prof+Inv+Mom) | 14.30% | 16.65% | 0.63 | 57.57% | 0.80 | 11.24% | 0.52 | 57.57% |
| Ensemble 4F Large-Cap Long-Only | 12.98% | 16.43% | 0.56 | 54.02% | 0.64 | 10.44% | 0.51 | 54.02% |
| Hybrid 50% Mkt + 50% 4F L/S | 10.35% | 7.47% | 0.78 | 27.07% | 0.97 | 7.35% | 0.62 | 27.07% |

---

## 3. Failure Modes, Named Crises & Cost Sensitivity

### Worst Drawdown Episodes (1963–2026)

| Portfolio | #1 Worst DD | Peak -> Trough (Recovery) | #2 Worst DD | Peak -> Trough (Recovery) |
|---|---:|---|---:|---|
| Mkt (Buy & Hold) | 54.57% | 2007-10-09 -> 2009-03-09 (2012-02-28) | 49.23% | 2000-03-24 -> 2002-10-09 (2006-10-23) |
| LS HML (Value, Collat) | 53.50% | 2008-10-02 -> 2020-11-06 (UNRECOVERED) | 34.91% | 1998-10-08 -> 2000-03-03 (2000-11-21) |
| LS RMW (Profitability, Collat) | 37.60% | 1998-10-08 -> 2000-03-07 (2000-11-28) | 26.60% | 2002-10-09 -> 2004-01-20 (2007-06-29) |
| LS CMA (Investment, Collat) | 22.70% | 2013-04-19 -> 2020-11-04 (2022-03-04) | 19.19% | 2023-01-06 -> 2025-02-04 (UNRECOVERED) |
| LS Mom (Momentum, Collat) | 63.29% | 2008-11-20 -> 2010-01-29 (UNRECOVERED) | 31.61% | 2002-10-08 -> 2004-05-17 (2007-09-25) |
| Ensemble 4F L/S (Val+Prof+Inv+Mom, Collat) | 21.77% | 2008-11-20 -> 2009-06-11 (2022-04-27) | 12.77% | 2022-05-11 -> 2022-08-10 (2022-11-07) |
| Ensemble 4F Long-Only (Val+Prof+Inv+Mom) | 57.57% | 2007-07-13 -> 2009-03-09 (2011-02-07) | 43.45% | 1972-04-12 -> 1974-10-03 (1976-01-23) |
| Ensemble 4F Large-Cap Long-Only | 54.02% | 2007-10-31 -> 2009-03-09 (2012-03-19) | 40.55% | 1973-01-11 -> 1974-10-03 (1976-01-14) |
| Timing: Mkt 8% RMS-40 Vol-Target | 26.79% | 1968-11-29 -> 1970-05-26 (1971-04-07) | 24.78% | 1973-01-11 -> 1974-10-03 (1976-02-04) |

### Cumulative Returns During Famous Factor & Market Stress Episodes

| Episode | Mkt (Buy & Hold) | LS HML (Value, Collat) | LS RMW (Profitability, Collat) | LS CMA (Investment, Collat) | LS Mom (Momentum, Collat) | Ensemble 4F L/S (Val+Prof+Inv+Mom, Collat) | Ensemble 4F Long-Only (Val+Prof+Inv+Mom) | Timing: Mkt 8% RMS-40 Vol-Target |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1998-2000 Tech Bubble (Value Pain) (`1998-07-01..2000-03-24`) | 45.12% | -28.91% | -23.48% | -0.86% | 81.66% | 1.59% | 38.94% | 18.06% |
| 2000-2002 Dot-Com Crash (`2000-03-24..2002-10-09`) | -49.16% | 124.54% | 164.71% | 91.71% | 72.68% | 115.33% | -22.21% | -21.21% |
| 2007-2009 Global Financial Crisis (`2007-10-01..2009-03-09`) | -53.26% | -20.44% | 32.94% | 2.27% | 45.95% | 13.58% | -55.40% | -16.78% |
| 2009 Momentum Crash (Rebound) (`2009-03-09..2009-12-31`) | 67.38% | 27.06% | -0.35% | 0.97% | -55.66% | -11.77% | 79.75% | 15.88% |
| 2017-2020 Value Slump (`2017-01-03..2020-10-30`) | 60.58% | -46.49% | 10.92% | -16.00% | 27.77% | -9.12% | 31.77% | 36.24% |
| 2020 COVID Shock (`2020-02-19..2020-03-23`) | -33.82% | -17.72% | -2.66% | -0.07% | 7.54% | -3.30% | -39.84% | -11.61% |
| 2022 Rate-Hike Shock (`2022-01-03..2022-10-12`) | -24.85% | 22.22% | 0.40% | 15.85% | 13.62% | 13.23% | -17.05% | -9.84% |

### Annual Cost Haircut Sensitivity (`0.0%` to `2.0%/yr` Turnover + Borrow Drag)

#### Full Sample (1963–2026)

| Portfolio | 0.0%/yr SR (CAGR) | 0.5%/yr SR (CAGR) | 1.0%/yr SR (CAGR) | 1.5%/yr SR (CAGR) | 2.0%/yr SR (CAGR) |
|---|---|---|---|---|---|
| LS HML (Value, Collat) | 0.39 (7.85%) | 0.34 (7.32%) | 0.29 (6.78%) | 0.23 (6.24%) | 0.18 (5.70%) |
| LS RMW (Profitability, Collat) | 0.46 (7.40%) | 0.39 (6.86%) | 0.31 (6.33%) | 0.23 (5.79%) | 0.15 (5.25%) |
| LS CMA (Investment, Collat) | 0.49 (7.38%) | 0.41 (6.85%) | 0.32 (6.31%) | 0.24 (5.77%) | 0.16 (5.24%) |
| LS Mom (Momentum, Collat) | 0.58 (11.39%) | 0.54 (10.83%) | 0.50 (10.27%) | 0.46 (9.71%) | 0.42 (9.16%) |
| Ensemble 4F L/S (Val+Prof+Inv+Mom, Collat) | 0.91 (8.90%) | 0.81 (8.36%) | 0.70 (7.82%) | 0.59 (7.27%) | 0.49 (6.73%) |
| Ensemble 4F Long-Only (Val+Prof+Inv+Mom) | 0.63 (14.30%) | 0.60 (13.73%) | 0.57 (13.16%) | 0.54 (12.58%) | 0.51 (12.01%) |
| Ensemble 4F Large-Cap Long-Only | 0.56 (12.98%) | 0.53 (12.42%) | 0.50 (11.85%) | 0.47 (11.29%) | 0.44 (10.72%) |

#### Modern Era (2000–2026) — Crucial Post-Publication Reality Check

| Portfolio | 0.0%/yr SR (CAGR) | 0.5%/yr SR (CAGR) | 1.0%/yr SR (CAGR) | 1.5%/yr SR (CAGR) | 2.0%/yr SR (CAGR) |
|---|---|---|---|---|---|
| LS HML (Value, Collat) | 0.22 (4.01%) | 0.18 (3.49%) | 0.14 (2.97%) | 0.10 (2.45%) | 0.06 (1.93%) |
| LS RMW (Profitability, Collat) | 0.47 (5.88%) | 0.41 (5.35%) | 0.36 (4.82%) | 0.30 (4.29%) | 0.24 (3.76%) |
| LS CMA (Investment, Collat) | 0.35 (4.31%) | 0.28 (3.79%) | 0.21 (3.27%) | 0.14 (2.75%) | 0.07 (2.23%) |
| LS Mom (Momentum, Collat) | 0.21 (4.16%) | 0.18 (3.64%) | 0.15 (3.11%) | 0.12 (2.59%) | 0.09 (2.07%) |
| Ensemble 4F L/S (Val+Prof+Inv+Mom, Collat) | 0.51 (5.13%) | 0.44 (4.60%) | 0.36 (4.08%) | 0.28 (3.55%) | 0.20 (3.02%) |
| Ensemble 4F Long-Only (Val+Prof+Inv+Mom) | 0.52 (11.24%) | 0.50 (10.68%) | 0.47 (10.12%) | 0.45 (9.57%) | 0.42 (9.01%) |
| Ensemble 4F Large-Cap Long-Only | 0.51 (10.44%) | 0.48 (9.89%) | 0.46 (9.33%) | 0.43 (8.78%) | 0.40 (8.23%) |

## 4. Source SHA-256 Provenance

- `ff5` (`F-F_Research_Data_5_Factors_2x3_daily_CSV.zip`): `e58577223032aa45071a46686f7068900c371b516c9eb04e28e974c34264f84f` (`15918` rows, `1963-07-01..2026-09-30`)
- `mom` (`F-F_Momentum_Factor_daily_CSV.zip`): `e56d5bc845544e2993e77353b12c611cfce3149ef754f9b59fc67904ddadd369` (`26237` rows, `1926-11-03..2026-09-30`)
- `bm_2x3` (`6_Portfolios_2x3_daily_CSV.zip`): `2fb5a5ceaea02ea074cddaad15ec178eff0f4f198e506058900047a5d5bfdf20` (`26338` rows, `1926-07-01..2026-09-30`)
- `op_2x3` (`6_Portfolios_ME_OP_2x3_daily_CSV.zip`): `6864803d0fabdabccf824b4878b51806fd53441a3d1a9b328f4eebef90885238` (`15918` rows, `1963-07-01..2026-09-30`)
- `inv_2x3` (`6_Portfolios_ME_INV_2x3_daily_CSV.zip`): `a285575317019e2f230e72f72cbfd173ff19c826135d6bfd5dbb1a1b35d94236` (`15918` rows, `1963-07-01..2026-09-30`)
- `prior_2x3` (`6_Portfolios_ME_Prior_12_2_daily_CSV.zip`): `4605ed486a1ddfba6d5d021a0e991298bc70bc01abde3c4f8c2bde4912ae5fcd` (`26237` rows, `1926-11-03..2026-09-30`)
