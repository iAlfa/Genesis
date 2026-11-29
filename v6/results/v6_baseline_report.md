# Genesis v6 — Baseline & Gate 2 Verification Report

> **Global Gate 2 Verdict:** `FAIL — REJECT`
> **Sample (`MAIN`):** `2007-09-04..2026-11-27` (`4840` trading days) | **Cumulative Trials `M`:** `132`
> **Data Manifest SHA-256:** `332bc92e45627558b0bd11a1919b62b3c3017b8a40cdade32bd35af1336fc178`

## 1. Binding Gate 2 Scorecard (`SPEC_v6.0.md` Section 3)

| Gate | Description | Measured | Threshold | Result |
|---|---|---|---|---|
| **C1** | Centre `(8% / max(15d,45d))` Max DD | `15.54%` | `<= 15.00%` | `FAIL` |
| **C2a** | Centre CAGR gap vs DD-matched Static `50/30/20` (`α*=0.5829`) | `-0.95 pp` | `<= 0.00 pp` | `FAIL` |
| **C2b** | `3×3` Plateau (`Max DD <= 18%` & `gap <= 1.00 pp`) | `5 / 9` | `>= 7 / 9` | `FAIL` |
| **C3** | Dual-Broker Efficiency (Events/yr & Two-Way Turnover) | `10.99/yr`, `308.69%/yr` | `<= 15.0/yr`, `<= 200.0%/yr` | `FAIL` |
| **C4a** | Late-Fill Stress (`fill_delay=2`, `3 bps`, fixed `α*`) | DD `16.13%`, gap `-0.62 pp` | `<= 16.00%`, `<= +0.50 pp` | `FAIL` |
| **C4b** | Doubled-Cost Stress (`fill_delay=1`, `6 bps`, fixed `α*`) | DD `15.61%`, gap `-0.85 pp` | `<= 16.00%`, `<= +0.50 pp` | `FAIL` |
| **C5** | 45-Yr Pre-ETF OOS (`1962-04-02..2007-12-31`) | v6 DD `23.12%` vs Static `32.54%`, SR `0.322` | `v6 DD < Static DD`, `SR > 0` | `PASS` |
| **C6** | Untouched `OOS_INTL` (`VEA/TIP/IAU+BIL`, `2007-11..2026-11`) | DD `18.93%`, gap `+0.33 pp`, SR `0.325` | `<= 18.00%`, `<= 0.00 pp`, `SR > 0` | `FAIL` |
| **Tripwire** | Top-3 (+#4) Episode Depth Ties (`> 1e-9`) | MAIN `CLEAR`/`CLEAR`, OOS `CLEAR`/`CLEAR` | All `CLEAR` | `PASS` |

## 2. `3×3` Dual-Horizon Grid (`MAIN`, `daily_center_buffer`, `3 bps`/side)

| Variant | `σ_tgt` | `(N_s, N_l)` | CAGR | Max DD | Excess SR | Calmar | Events/yr | Turnover | `α*` | Bench CAGR | CAGR Gap | Plateau |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| v7_w10_30 | 7% | (10d,30d) | 6.80% | 13.46% | 0.856 | 0.505 | 17.60 | 518.62% | 0.5076 | 5.34% | -1.46 pp | FAIL |
| v7_w15_45 | 7% | (15d,45d) | 6.30% | 13.69% | 0.774 | 0.460 | 12.44 | 355.06% | 0.5122 | 5.32% | -0.98 pp | PASS |
| v7_w20_60 | 7% | (20d,60d) | 6.37% | 12.44% | 0.785 | 0.512 | 9.22 | 253.78% | 0.4712 | 5.04% | -1.33 pp | PASS |
| v8_w10_30 | 8% | (10d,30d) | 7.02% | 15.06% | 0.819 | 0.466 | 14.32 | 433.35% | 0.5752 | 5.87% | -1.15 pp | PASS |
| **v8_w15_45** | 8% | (15d,45d) | 6.90% | 15.54% | 0.791 | 0.444 | 10.99 | 308.69% | 0.5829 | 5.96% | -0.95 pp | FAIL |
| v8_w20_60 | 8% | (20d,60d) | 6.84% | 14.13% | 0.778 | 0.484 | 8.28 | 227.48% | 0.5283 | 5.42% | -1.42 pp | PASS |
| v9_w10_30 | 9% | (10d,30d) | 7.47% | 16.74% | 0.824 | 0.446 | 13.69 | 395.68% | 0.6079 | 6.15% | -1.31 pp | PASS |
| v9_w15_45 | 9% | (15d,45d) | 7.21% | 15.67% | 0.783 | 0.460 | 9.79 | 270.41% | 0.5829 | 5.97% | -1.24 pp | FAIL |
| v9_w20_60 | 9% | (20d,60d) | 7.15% | 15.65% | 0.767 | 0.457 | 6.72 | 183.08% | 0.5829 | 5.96% | -1.19 pp | FAIL |

## 3. Untouched `OOS_INTL`, Rebalancing Ablation & Diagnostics

- **Untouched `OOS_INTL` (`50% VEA / 30% TIP / 20% IAU + BIL`, `4798` days):** CAGR `3.53%` vs Matched Bench `3.86%` (`+0.33 pp`, `α*=0.5278`), Max DD `18.93%` vs `100%` Static `35.01%`, Excess SR `0.325`, Events `11.45/yr`.
- **Center vs NTZ-Edge Ablation (`MAIN` Centre):** Center CAGR `6.90%`, DD `15.54%`, Events `10.99/yr`, Turnover `308.69%/yr` vs Edge CAGR `6.67%`, DD `14.35%`, Events `63.83/yr`, Turnover `117.80%/yr`.
- **21-Offset `periodic_21d` Sweep:** CAGR `6.30%..7.07%` (IQR `0.48 pp`), Max DD `15.00%..17.92%`.
- **`v6` vs `v3 SPY (8%/40d)` Overlap (`4825` days):** `v6` CAGR `7.02%` / DD `15.54%` / Excess SR `0.809` vs `v3` CAGR `6.80%` / DD `14.38%` / Excess SR `0.586`.
- **100% Accumulating USD UCITS (`CSPX.L/CBU0.L/IGLN.L+IB01.L`, `1893` days):** UCITS CAGR `8.49%` / DD `13.58%` / Events `13.58/yr` vs US Same-Window CAGR `8.44%` / DD `12.87%`.
- **DSR Excess (`M=10, 132`):** Ann SR `0.791`, `N_hat=1.07`, Sampling-Floor DSR `(M=132)=0.7968`.

## 4. Track F Empirical Broker & PH-Resident WHT Drag (`V6-D7`)

| NAV (USD) | Events/yr | Alpaca US (QII=0%) | Alpaca US (No-QII 25%) | IBKR US (QII=0%) | IBKR LSE UCITS Comm | IBKR LSE UCITS Total |
|---:|---:|---:|---:|---:|---:|---:|
| \$200 | 10.99 | 0.198% | 0.617% | 3.222% | 41.747% | 41.952% |
| \$10,000 | 10.99 | 0.198% | 0.617% | 0.352% | 0.835% | 1.040% |
| \$25,000 | 10.99 | 0.198% | 0.617% | 0.259% | 0.336% | 0.541% |
| \$60,000 | 10.99 | 0.198% | 0.617% | 0.224% | 0.173% | 0.378% |
