# Genesis Cross-Track Stress Test (Tracks A, B, and C)

- **Generated (UTC):** `2026-12-01 16:42:39Z`
- **Trial Ledger Policy:** Zero strategy trials burned in `v3/TRIAL_LEDGER.json` (diagnostic break-test & exploratory baselines only).

---

## Track A — `v3` Break-Test (`SPY`/`SHY` vs. Static & UCITS `CSPX.L`/`IB01.L`)

- **`v3` Centre Turnover:** `315.1%/yr` | **Matched-DD Static Weight:** `26.66% SPY`

### US ETFs (`SPY` + `SHY`, `2002-08-01..2026-11-05`)

| Portfolio | Full CAGR | Full Vol | Full Ex SR | Full Max DD | `2002-09` SR | `2010-26` SR (Max DD) | `2020-26` SR (Max DD) |
|---|---:|---:|---:|---:|---:|---|---|
| `v3_8pct_rms40` | 7.16% | 8.53% | 0.60 | 14.38% | 0.35 | 0.71 (13.84%) | 0.60 (13.84%) |
| `v3_after_25pct_us_wht` | 6.51% | 8.53% | 0.53 | 15.10% | 0.28 | 0.64 (14.23%) | 0.53 (14.23%) |
| `static_matched_dd_26.7pct` | 4.54% | 4.73% | 0.52 | 14.37% | 0.13 | 0.76 (10.11%) | 0.68 (10.11%) |
| `static_matched_vol_45_55` | 6.25% | 8.10% | 0.53 | 25.98% | 0.14 | 0.76 (14.98%) | 0.68 (14.98%) |
| `static_60_40` | 7.61% | 10.94% | 0.53 | 35.22% | 0.15 | 0.76 (20.32%) | 0.68 (20.32%) |
| `spy_buy_and_hold` | 11.00% | 18.76% | 0.53 | 55.19% | 0.17 | 0.76 (33.72%) | 0.68 (33.72%) |

### UCITS Mirror (`CSPX.L` + `IB01.L`, `2019-04-18..2026-12-01`)

| UCITS Portfolio | CAGR | Ann Vol | Excess Sharpe | Max DD |
|---|---:|---:|---:|---:|
| `ucits_v3_8pct_rms40_5bps` | 7.92% | 8.84% | 0.60 | 15.01% |
| `ucits_static_45_55` | 8.30% | 7.96% | 0.70 | 16.45% |
| `ucits_static_60_40` | 10.05% | 10.58% | 0.70 | 21.56% |
| `ucits_cspx_bh` | 14.47% | 17.59% | 0.70 | 33.90% |

---

## Track B — Cross-Asset TSMOM (`SPY, EFA, TLT, GLD, DBC, UUP`, Monthly Rebalanced)

- **Evaluation Start:** `2008-03-03` | **L/S Turnover:** `670.7%/yr` | **Long/Flat Turnover:** `364.8%/yr`

| Variant | Full CAGR | Full Vol | Full Ex SR | Max DD | Corr to SPY | `2008-09` GFC | `2011-19` Chop SR | `2020` COVID | `2022` Rate Shock | `2023-26` SR |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `SPY_Buy_Hold` | 11.57% | 19.75% | 0.57 | 51.48% | +1.00 | -47.88% | 0.86 | -33.40% | -24.06% | 1.01 |
| `TSMOM_LS_3bps` | 2.82% | 5.45% | 0.28 | 8.85% | -0.14 | 9.06% | 0.24 | 9.93% | 5.71% | 0.30 |
| `TSMOM_LS_10bps` | 2.34% | 5.45% | 0.19 | 9.42% | -0.14 | 8.73% | 0.13 | 9.90% | 5.38% | 0.20 |
| `TSMOM_LS_20bps_plus_75bpsTER` | 0.89% | 5.45% | -0.08 | 13.47% | -0.14 | 7.42% | -0.18 | 9.78% | 4.30% | -0.10 |
| `TSMOM_LongFlat_3bps` | 4.08% | 4.48% | 0.60 | 6.89% | +0.35 | 2.15% | 0.52 | -0.92% | 0.91% | 0.80 |
| `TSMOM_LongFlat_10bps` | 3.81% | 4.48% | 0.54 | 6.91% | +0.35 | 1.99% | 0.46 | -0.94% | 0.74% | 0.74 |

### Live `DBMF` Overlap (`2019-05-09..2026-12-01`, Corr of `TSMOM_LS` to `DBMF` = `+0.44`)

| Portfolio | CAGR | Ann Vol | Excess Sharpe | Max DD |
|---|---:|---:|---:|---:|
| `DBMF_live` | 9.43% | 12.35% | 0.61 | 20.39% |
| `TSMOM_LS_3bps` | 3.56% | 5.33% | 0.33 | 6.69% |
| `TSMOM_LS_20bps_75bpsTER` | 1.57% | 5.34% | -0.04 | 10.05% |
| `TSMOM_LongFlat_3bps` | 5.65% | 4.79% | 0.79 | 5.07% |
| `SPY_Buy_Hold` | 14.95% | 19.59% | 0.71 | 33.72% |

---

## Track C — Cross-Sectional Stat-Arb (49 Industries & 9 US Sector ETFs)

### 49 Ken French Industries (`1964-07-01..2026-09-30`)

| Strategy | Turnover/yr | Full CAGR | Full Ex SR | Pre-2000 SR | `2000-26` SR | `2015-26` SR | Full Max DD |
|---|---:|---:|---:|---:|---:|---:|---:|
| `ind49_reversal_5d_lag1_0bps` | 15337% | 0.78% | -0.47 | -1.29 | 0.16 | 0.02 | 70.29% |
| `ind49_reversal_5d_lag1_5bps` | 15337% | -6.66% | -1.56 | -2.69 | -0.73 | -0.88 | 98.77% |
| `ind49_reversal_5d_lag1_10bps` | 15337% | -13.55% | -2.64 | -4.10 | -1.63 | -1.77 | 99.99% |
| `ind49_reversal_5d_lag2_0bps` | 15337% | 7.21% | 0.41 | 0.23 | 0.59 | 0.27 | 25.39% |
| `ind49_xs_mom_252_21_lag1_0bps` | 2061% | 8.43% | 0.53 | 0.90 | 0.35 | 0.42 | 34.02% |
| `ind49_xs_mom_252_21_lag1_5bps` | 2061% | 7.32% | 0.39 | 0.70 | 0.24 | 0.32 | 35.11% |
| `ind49_xs_mom_252_21_lag1_10bps` | 2061% | 6.22% | 0.26 | 0.50 | 0.13 | 0.22 | 37.55% |
| `ind49_xs_mom_252_21_lag2_0bps` | 2061% | 8.41% | 0.52 | 0.90 | 0.35 | 0.43 | 34.62% |

### 9 Liquid US Sector ETFs (`2007-2026`)

| Strategy | Turnover/yr | Full CAGR | Full Ex SR | `2015-26` SR | Full Max DD |
|---|---:|---:|---:|---:|---:|
| `etf9_reversal_5d_lag1_0bps` | 16185% | 4.08% | 0.28 | -0.19 | 29.36% |
| `etf9_reversal_5d_lag1_5bps` | 16185% | -4.02% | -0.59 | -1.09 | 76.59% |
| `etf9_reversal_5d_lag1_10bps` | 16185% | -11.48% | -1.45 | -1.99 | 93.97% |
| `etf9_reversal_5d_lag2_0bps` | 16183% | 3.82% | 0.25 | 0.01 | 24.28% |
| `etf9_xs_mom_252_21_lag1_0bps` | 2502% | 2.71% | 0.13 | 0.19 | 23.16% |
| `etf9_xs_mom_252_21_lag1_5bps` | 2502% | 1.43% | 0.01 | 0.07 | 28.76% |
| `etf9_xs_mom_252_21_lag1_10bps` | 2502% | 0.17% | -0.12 | -0.06 | 37.27% |
| `etf9_xs_mom_252_21_lag2_0bps` | 2502% | 2.68% | 0.13 | 0.17 | 23.40% |
