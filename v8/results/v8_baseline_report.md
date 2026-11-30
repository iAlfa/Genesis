# Genesis v8 — Sleeve 2 Low-Turnover Broad Multi-Asset Continuous Trend Gate 2 Report

> **Global Gate 2 Verdict:** `FAIL — REJECT`
> **Sample (`PRIMARY` & `OOS_V8_GLOBAL`):** `2008-05-01..2026-11-27` (`4674` trading days) | **Cumulative Trials `M`:** `152`
> **Data Manifest SHA-256:** `0294e2443160652098af28c0ecb3034e5eb35a90f11c9556a6a0e9b83cdbc2a3`

## 1. Binding Gate 2 Scorecard (`SPEC_v8.0.md` Section 1, `V8-DEC-6`)

| Gate | Description | Measured | Threshold | Result |
|---|---|---|---|---|
| **C1** | `PRIMARY` Centre `(8% / Slow)` Max DD | `7.12%` | `<= 15.00%` | `PASS` |
| **C2a** | Centre CAGR gap vs DD-matched Static RP (`α*=0.3584`) | `+0.27 pp` (`bracket=True`) | `<= 0.00 pp` & bracketed | `FAIL` |
| **C2b** | `3×3` Plateau (`Max DD <= 18%` & `gap <= 1.00 pp`) | `9 / 9` | `>= 7 / 9` | `PASS` |
| **C3** | Turnover, Legs & 21-Offset Anti-Timing-Luck | TO `120.10%/yr`, `24.3` legs/yr, med DD `7.27%`, IQR `0.16 pp` | `<= 150%`, `<= 45 legs`, `<= 16%`, `<= 1.00 pp` | `PASS` |
| **C4a** | Late-Fill Stress (`fill_delay=2`, `3 bps`, fixed `α*`) | DD `7.28%`, gap `+0.24 pp` | `<= 16.00%`, `<= +0.50 pp` | `PASS` |
| **C4b** | Doubled-Cost Stress (`fill_delay=1`, `6 bps`, fixed `α*`) | DD `7.13%`, gap `+0.30 pp` | `<= 16.00%`, `<= +0.50 pp` | `PASS` |
| **C5** | Sleeve Complementarity vs `v3` (`50/50` combo) | corr `0.482`, combo SR `0.662` vs v3 `0.659`, combo DD `9.01%` vs v3 `13.84%` | `corr < 0.60`, SR up, DD down | `PASS` |
| **C6** | Sealed `12/12` Untouched `OOS_V8_GLOBAL` (Centre only) | DD `10.20%`, gap `+0.99 pp`, SR `0.210` | `<= 18.00%`, `<= 0.00 pp`, `SR > 0` | `FAIL` |
| **Tripwire** | Top-3 (+#4) Episode Depth Ties (`> 1e-9`) | `CLEAR/CLEAR/CLEAR/CLEAR` | All `CLEAR` | `PASS` |

## 2. `3×3` Grid (`PRIMARY` 12-ETF Multi-Asset, `monthly_carver_prop_edge`, `3 bps`/side)

| Variant | `σ_tgt` | Speed | CAGR | Max DD | Excess SR | Calmar | Turnover | Legs/yr | `α*` | Bench CAGR | Gap | Plateau |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| v6_medium | 6% | medium | 2.19% | 5.85% | 0.451 | 0.375 | 131.99% | 26.9 | 0.3018 | 2.37% | +0.18 pp | PASS |
| v6_slow | 6% | slow | 2.18% | 7.08% | 0.396 | 0.307 | 112.00% | 23.3 | 0.3564 | 2.55% | +0.37 pp | PASS |
| v6_very_slow | 6% | very_slow | 2.19% | 6.91% | 0.390 | 0.318 | 95.56% | 20.3 | 0.3486 | 2.52% | +0.33 pp | PASS |
| v8_medium | 8% | medium | 2.67% | 5.89% | 0.604 | 0.453 | 150.28% | 29.0 | 0.3032 | 2.38% | -0.29 pp | PASS |
| **v8_slow** | 8% | slow | 2.28% | 7.12% | 0.395 | 0.321 | 120.10% | 24.3 | 0.3584 | 2.55% | +0.27 pp | PASS |
| v8_very_slow | 8% | very_slow | 2.43% | 7.10% | 0.428 | 0.343 | 104.29% | 21.8 | 0.3574 | 2.55% | +0.11 pp | PASS |
| v10_medium | 10% | medium | 2.86% | 5.91% | 0.617 | 0.483 | 160.61% | 29.6 | 0.3037 | 2.38% | -0.48 pp | PASS |
| v10_slow | 10% | slow | 2.62% | 7.55% | 0.472 | 0.347 | 129.87% | 25.2 | 0.3779 | 2.61% | -0.01 pp | PASS |
| v10_very_slow | 10% | very_slow | 2.66% | 7.10% | 0.482 | 0.375 | 109.58% | 22.1 | 0.3574 | 2.55% | -0.11 pp | PASS |

## 3. Sealed `OOS_V8_GLOBAL`, `v3 + v8` Combo, UCITS Mirror & Diagnostics

- **Sealed `12/12` Untouched `OOS_V8_GLOBAL` Centre:** CAGR `1.95%` vs Matched RP Bench `2.93%` (`+0.99 pp`, `α*=0.4326`), Max DD `10.20%` vs 100% Static RP `23.71%`, Excess SR `0.210`, Turnover `122.62%/yr`, Legs/yr `25.3`.
- **50/50 Hedge-Fund Combo (`v3` + `v8`, `4659` days):** Daily corr `0.482`; Standalone `v3` CAGR `6.97%` / DD `13.84%` / SR `0.659` -> **50/50 Combo** CAGR `4.68%` / DD `9.01%` / SR `0.662`.
- **100% USD Accumulating LSE UCITS Multi-Asset Mirror (`V8-D7`, `2020-03-02..2026-11-27`, `12` ETFs, `0` dividends):** CAGR `3.22%`, Max DD `14.80%`, Excess SR `0.095`, Turnover `155.95%/yr`, Legs/yr `25.6` (vs `PRIMARY` same window: CAGR `2.67%`, DD `7.12%`).
- **Ablations (`PRIMARY` Centre):** Zero-Buffer Exact (`b=0, min=0`) CAGR `3.95%` / DD `9.00%` / TO `361.58%` / `119.2` legs/yr; `40d`-Vol Only (with Carver buffer) CAGR `2.62%` / DD `6.93%` / TO `144.05%` / `27.1` legs/yr.
- **Huang `TSH` / `CVOL` (Zero Trend, Asymmetric Vol):** `TSH` (100% Static RP) CAGR `4.49%` / DD `20.67%` / SR `0.501` / TO `98.90%`; `CVOL` (`8%` Vol-Capped RP, `f===1`) CAGR `3.95%` / DD `18.25%` / SR `0.464` / TO `122.70%`.
- **DSR Excess (`M=10, 152`):** Ann SR `0.395`, Sampling-Floor DSR `(M=152)=0.1690`.

## 4. Track F Empirical Multi-Asset Cost & PH-Resident WHT Drag

| NAV (USD) | Legs/yr | Alpaca US (QII=0%) | Alpaca US (No-QII 25%) | IBKR US (QII=0%) | IBKR LSE UCITS Comm | IBKR LSE UCITS Total |
|---:|---:|---:|---:|---:|---:|---:|
| \$200 | 24.3 | 0.435% | 0.753% | 1.636% | 23.049% | 23.204% |
| \$1,000 | 24.3 | 0.435% | 0.753% | 1.284% | 4.610% | 4.765% |
| \$10,000 | 24.3 | 0.435% | 0.753% | 0.520% | 0.461% | 0.616% |
| \$25,000 | 24.3 | 0.435% | 0.753% | 0.495% | 0.184% | 0.339% |
| \$60,000 | 24.3 | 0.435% | 0.753% | 0.495% | 0.077% | 0.232% |
