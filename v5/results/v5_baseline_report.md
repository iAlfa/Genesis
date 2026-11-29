# Genesis v5 — Baseline & Gate 2 Verification Report

> **Global Gate 2 Verdict:** `FAIL — REJECT`
> **Sample (`MAIN`):** `2007-09-04..2026-11-27` (`4840` trading days) | **Cumulative Trials `M`:** `122`
> **Data Manifest SHA-256:** `839841cb69d421758e5cb4960ae2778e0315cc4770f85c132c4d8ecbf12fc237`

## 1. Binding Gate 2 Scorecard (`SPEC_v5.0.md` Section 4)

| Gate | Description | Measured | Threshold | Result |
|---|---|---|---|---|
| **C1** | Centre `(8%/40d)` Max DD | `16.66%` | `<= 15.00%` | `FAIL` |
| **C2a** | Centre CAGR gap vs DD-matched Static `50/30/20` (`α*=0.6445`) | `-0.43 pp` | `<= 0.00 pp` | `PASS` |
| **C2b** | `3×3` Plateau (`Max DD <= 18%` & `gap <= 1.00 pp`) | `7 / 9` | `>= 7 / 9` | `PASS` |
| **C3** | Centre Annualized Two-Way Turnover | `73.51%/yr` | `<= 150.00%/yr` | `PASS` |
| **C4a** | Late-Fill Stress (`fill_delay=2`, `3 bps`, fixed `α*`) | DD `17.25%`, gap `-0.34 pp` | `<= 16.00%`, `<= +0.50 pp` | `FAIL` |
| **C4b** | Doubled-Cost Stress (`fill_delay=1`, `6 bps`, fixed `α*`) | DD `16.70%`, gap `-0.41 pp` | `<= 16.00%`, `<= +0.50 pp` | `FAIL` |
| **C5** | 45-Yr Pre-ETF OOS (`1962-04-02..2007-12-31`, `62.5% EQ / 37.5% BD10Y`) | v5 DD `25.57%` vs Static `32.25%`, Excess SR `0.347` | `v5 DD < Static DD`, `SR > 0` | `PASS` |
| **Tripwire** | Episode Depth Tie Tripwire (`> 1e-9`) | Own `CLEAR`, Static `CLEAR` | `CLEAR` | `PASS` |

## 2. `3×3` Grid Performance Summary (`MAIN`, `3 bps`/side)

| Variant | `σ_tgt` | `N` | CAGR | Max DD | Excess SR | Calmar | Turnover | `α*` | Bench CAGR | CAGR Gap | Plateau |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| v7_w20 | 7% | 20d | 6.85% | 14.51% | 0.801 | 0.472 | 149.04% | 0.5693 | 6.03% | -0.82 pp | PASS |
| v7_w40 | 7% | 40d | 6.67% | 14.87% | 0.759 | 0.449 | 87.87% | 0.5815 | 6.10% | -0.57 pp | PASS |
| v7_w60 | 7% | 60d | 6.47% | 15.80% | 0.720 | 0.410 | 69.95% | 0.6133 | 6.29% | -0.19 pp | PASS |
| v8_w20 | 8% | 20d | 7.13% | 16.06% | 0.786 | 0.444 | 123.09% | 0.6226 | 6.34% | -0.78 pp | PASS |
| **v8_w40** | 8% | 40d | 6.92% | 16.66% | 0.743 | 0.416 | 73.51% | 0.6445 | 6.49% | -0.43 pp | PASS |
| v8_w60 | 8% | 60d | 6.83% | 17.54% | 0.716 | 0.389 | 60.26% | 0.6758 | 6.71% | -0.12 pp | PASS |
| v9_w20 | 9% | 20d | 7.39% | 17.47% | 0.780 | 0.423 | 100.92% | 0.6729 | 6.69% | -0.70 pp | PASS |
| v9_w40 | 9% | 40d | 7.27% | 18.11% | 0.745 | 0.401 | 61.33% | 0.6958 | 6.85% | -0.42 pp | FAIL |
| v9_w60 | 9% | 60d | 7.15% | 18.95% | 0.715 | 0.378 | 52.17% | 0.7261 | 7.06% | -0.09 pp | FAIL |

## 3. Rebalancing, Timing Luck & Stress Diagnostics (`V5-D4`, `10 bps` Crash)

- **NTZ Edge vs Center Ablation:** Edge CAGR `6.92%`, Max DD `16.66%`, Turnover `73.51%/yr`, Rebalances `1183` vs Center CAGR `7.04%`, Max DD `16.51%`, Turnover `163.28%/yr`, Rebalances `119` (Turnover saved: `89.78 pp/yr`).
- **21-Offset `periodic_21d` Timing-Luck Range:** CAGR `6.49%..7.24%` (IQR `0.33 pp`, Spread `0.75 pp`), Max DD `18.10%..21.03%`.
- **Crash Spread (`10 bps`):** CAGR `6.87%`, Max DD `16.75%`, Gap vs Base Static `-0.38 pp`.

## 4. `v3` Overlap (`2007-09-04..2026-11-05`) & Ireland UCITS Mirror (`2019-06-03..2026-11-27`)

- **`v5` vs `v3 SPY (8%/40d)` Overlap (`4825` days):** `v5` CAGR `7.05%` / DD `16.66%` / Excess SR `0.763` vs `v3` CAGR `6.80%` / DD `14.38%` / Excess SR `0.586`.
- **Ireland USD UCITS (`CSPX.L/IDTM.L/IGLN.L+IB01.L`, `1893` days):** UCITS CAGR `8.55%` / DD `14.94%` / Turnover `93.41%/yr` vs US ETF Same-Window CAGR `8.54%` / DD `14.73%`.
- **DSR Excess (`M=9, 122`):** Ann SR `0.743`, `N_hat=1.05` (`fallback_psr0=True`), Sampling-Floor DSR `(M=122)=0.7423`.

## 5. Track F Empirical Broker & PH-Resident WHT Drag (`V5-D7`)

| NAV (USD) | Events/yr | Alpaca US (QII=0%) | Alpaca US (No-QII 25%) | IBKR US (QII=0%) | IBKR LSE UCITS Comm | IBKR LSE UCITS Total |
|---:|---:|---:|---:|---:|---:|---:|
| \$200 | 61.54 | 0.154% | 0.572% | 0.835% | 116.930% | 117.043% |
| \$10,000 | 61.54 | 0.154% | 0.572% | 0.371% | 2.339% | 2.451% |
| \$25,000 | 61.54 | 0.154% | 0.572% | 0.274% | 0.936% | 1.049% |
| \$60,000 | 61.54 | 0.154% | 0.572% | 0.215% | 0.394% | 0.506% |
