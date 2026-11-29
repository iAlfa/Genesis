# Genesis v4.0 Gate 2 Frozen Baseline Report

> Educational analysis and research code only — not financial advice. A backtest is evidence, not proof.

- **Run Timestamp (UTC):** `2026-11-29T08:47:17.279792+00:00`
- **Data Manifest SHA-256:** `5b0c572f0cd07bf730b51cc485064754df491ef920650c67509ea5a1865a08c5`
- **Main Window:** `2008-06-02..2026-11-05` (`T = 4638` trading days)
- **v3 Reference Parity (`SPY 8%/40`):** `CAGR = 7.16%`, `Max DD = 14.38%`, `parity_verified = True`
- **Global Gate 2 Verdict (`V4-C7`):** **`FAIL — REJECT`**

### Binding Failures
- PRIMARY: C1 Max DD 0.2195 > 0.1800
- PRIMARY: C5a Late-Fill DD=0.2124, gap=-0.79 pp
- PRIMARY: C5b 2x-Cost DD=0.2300, gap=-0.56 pp

## 1. Binding Gate 2 Summary (`SPEC_v4.0.md` Section 4)

| Basket | Limit | Centre DD | <=20% Info | Centre CAGR | Bench CAGR (α*) | Gap (pp) | Plateau | Late-Fill DD / Gap | 2× Cost (10 bps) DD / Gap | Tripwire | Verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|
| **PRIMARY** (TLT/GLD/DBC) | `<=18%` | `21.95%` | `False` | `4.16%` | `3.38%` (`α=0.641`) | `-0.79` | `9/9` | `21.24%` / `-0.79` | `23.00%` / `-0.56` | `CLEAR` | **FAIL** |
| **OOS** (LQD/VNQ/EEM) | `<=25%` | `24.02%` | `False` | `3.13%` | `3.10%` (`α=0.552`) | `-0.04` | `9/9` | `24.02%` / `-0.00` | `24.04%` / `+0.19` | `CLEAR` | **PASS** |

- **Criterion 3 (Diversification vs. `v3 SPY 8%/40`):** `corr = -0.0351` (limit `<= 0.30`) → **PASS**

## 2. Portfolio Diversification & Combined `50% v3 + 50% v4` (`V4-D7`)

- Full-sample correlation (`2008-06-02..2026-11-05`): `v4 Primary vs v3 SPY` = **`-0.0351`**, `v4 Primary vs 100% SPY` = **`-0.1095`**

| Sleeve (Over v4 Window) | CAGR | Max DD | Ann. Vol | Excess SR (over BIL) | Calmar |
|---|---|---|---|---|---|
| Standalone `v3 SPY (8%/40)` | `7.02%` | `13.84%` | `8.69%` | `0.673` | `0.507` |
| Standalone `v4 Primary (189d/40d)` | `4.16%` | `21.95%` | `8.08%` | `0.386` | `0.190` |
| Combined `50% v3 + 50% v4` (Monthly) | `5.73%` | `10.81%` | `5.83%` | `0.761` | `0.530` |

## 3.1 PRIMARY Diagnostics (`TLT/GLD/DBC + BIL`)

- **Excess Sharpe (over `BIL`):** `0.386` | **JKM ΔSR vs Matched InvVol:** `+0.0496` (`p = 0.7565`)
- **DSR at `1/(T-1)` floor:** `M=9`: `0.553`, `M=18`: `0.422`, `M=113`: `0.180` (implied `N_hat = 1.98`)
- **DIR at `1/(T-1)` floor:** `M=9`: `0.208`, `M=18`: `0.126`, `M=113`: `0.031`
- **Huang et al. (2020) Expanding-Mean Ablation (`V4-D6`):** CAGR `3.76%`, Max DD `23.92%`, Excess SR `0.292`
- **4-Offset Timing-Luck Spread (`V4-D5`):** CAGR spread `0.32 pp`, Max DD spread `5.71 pp`
- **Raw-`BIL` Zero-Dividend Cash Bound (`V4-D5`):** Adj CAGR `4.16%`, Raw-`BIL` CAGR `3.37%` (dividend contribution `+0.79 pp`, Raw-`BIL` Max DD `22.59%`)
- **20 bps Crash Spread (`V4-D5`):** CAGR `3.50%`, Max DD `25.05%`, Gap `-0.12 pp`

### 3×3 Grid Variants
| Lookback (L) | Vol Window (N) | CAGR | Max DD | Excess SR | Matched α* | Bench CAGR | Gap (pp) | Status |
|---|---|---|---|---|---|---|---|---|
| `126` | `20` | `4.63%` | `15.92%` | `0.443` | `0.437` | `2.63%` | `-2.00` | `OK` |
| `126` | `40` | `4.77%` | `16.46%` | `0.459` | `0.465` | `2.85%` | `-1.93` | `OK` |
| `126` | `60` | `4.93%` | `15.83%` | `0.478` | `0.445` | `2.89%` | `-2.04` | `OK` |
| `189` | `20` | `3.91%` | `21.81%` | `0.356` | `0.619` | `3.14%` | `-0.78` | `OK` |
| `189` *(centre)* | `40` | `4.16%` | `21.95%` | `0.386` | `0.641` | `3.38%` | `-0.79` | `OK` |
| `189` | `60` | `4.36%` | `20.57%` | `0.410` | `0.594` | `3.38%` | `-0.98` | `OK` |
| `252` | `20` | `3.64%` | `18.41%` | `0.324` | `0.512` | `2.85%` | `-0.79` | `OK` |
| `252` | `40` | `3.81%` | `17.60%` | `0.343` | `0.501` | `2.96%` | `-0.85` | `OK` |
| `252` | `60` | `3.98%` | `17.53%` | `0.365` | `0.498` | `3.07%` | `-0.91` | `OK` |

## 3.2 OOS Diagnostics (`LQD/VNQ/EEM + BIL`)

- **Excess Sharpe (over `BIL`):** `0.284` | **JKM ΔSR vs Matched InvVol:** `-0.0166` (`p = 0.9278`)
- **DSR at `1/(T-1)` floor:** `M=9`: `0.382`, `M=18`: `0.265`, `M=113`: `0.090` (implied `N_hat = 1.98`)
- **DIR at `1/(T-1)` floor:** `M=9`: `0.073`, `M=18`: `0.037`, `M=113`: `0.006`
- **Huang et al. (2020) Expanding-Mean Ablation (`V4-D6`):** CAGR `4.68%`, Max DD `27.26%`, Excess SR `0.401`
- **4-Offset Timing-Luck Spread (`V4-D5`):** CAGR spread `1.46 pp`, Max DD spread `3.68 pp`
- **Raw-`BIL` Zero-Dividend Cash Bound (`V4-D5`):** Adj CAGR `3.13%`, Raw-`BIL` CAGR `2.48%` (dividend contribution `+0.65 pp`, Raw-`BIL` Max DD `24.04%`)
- **20 bps Crash Spread (`V4-D5`):** CAGR `2.45%`, Max DD `24.07%`, Gap `+0.65 pp`

### 3×3 Grid Variants
| Lookback (L) | Vol Window (N) | CAGR | Max DD | Excess SR | Matched α* | Bench CAGR | Gap (pp) | Status |
|---|---|---|---|---|---|---|---|---|
| `126` | `20` | `3.95%` | `20.68%` | `0.430` | `0.506` | `2.89%` | `-1.06` | `OK` |
| `126` | `40` | `4.21%` | `20.28%` | `0.473` | `0.461` | `2.83%` | `-1.38` | `OK` |
| `126` | `60` | `4.22%` | `20.33%` | `0.476` | `0.484` | `2.95%` | `-1.27` | `OK` |
| `189` | `20` | `2.97%` | `24.01%` | `0.260` | `0.593` | `3.13%` | `+0.16` | `OK` |
| `189` *(centre)* | `40` | `3.13%` | `24.02%` | `0.284` | `0.552` | `3.10%` | `-0.04` | `OK` |
| `189` | `60` | `3.26%` | `24.28%` | `0.302` | `0.583` | `3.25%` | `-0.01` | `OK` |
| `252` | `20` | `4.03%` | `20.35%` | `0.431` | `0.498` | `2.86%` | `-1.17` | `OK` |
| `252` | `40` | `4.13%` | `20.69%` | `0.446` | `0.471` | `2.86%` | `-1.27` | `OK` |
| `252` | `60` | `4.18%` | `20.61%` | `0.455` | `0.491` | `2.97%` | `-1.20` | `OK` |

## 4. Pre-Lehman `SHY`-Sleeve Diagnostic (`V4-D5(2)`, `TLT/GLD/DBC + SHY`)
- Window: `2007-03-01..2026-11-05` (`T = 4954` trading days) — CAGR `4.65%`, Max DD `21.39%`, Excess SR (over `SHY`) `0.387`
