# Genesis Data Foundation — 64-Year FRED + Ken French Macro Regime Atlas (1962–2026)

> **Zero strategy trials burned.** Pure historical asset-class & macro-regime baseline built from open-access FRED (`DGS10`, `DTB3`, `CPIAUCSL`) and Kenneth French Daily US Market (`Mkt-RF + RF`) data to expose pre-ETF stress regimes before designing Genesis v5.

- **Generated (UTC):** `2026-11-29 12:10:58Z`
- **Synthetic 10Y Bond Method:** Harvey et al. (2018) Exhibit 1 semiannual par-bond daily repricing from FRED `DGS10`.

## Regime Comparison Table (Nominal & Real Returns, Drawdowns, Stock–Bond Correlation)

| Regime | Days | Eq CAGR | Eq Vol | Eq MaxDD | Eq SR | 10Y Bd CAGR | 10Y Bd MaxDD | 10Y Bd SR | 60/40 CAGR | 60/40 MaxDD | 60/40 SR | Stock–Bond Corr | Avg 3M T-Bill | CPI CAGR | Real 10Y Bd |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Full 64-Year Span (1962-2026) | 16129 | 9.87% | 16.11% | 57.81% | 0.39 | 5.76% | 26.32% | 0.20 | 8.58% | 34.92% | 0.44 | **-0.04** | 4.41% | 3.81% | 1.88% |
| Pre-ETF Out-of-Sample Era (1962-2007) | 11447 | 9.61% | 14.25% | 48.61% | 0.32 | 7.27% | 20.15% | 0.23 | 8.99% | 31.41% | 0.37 | **+0.13** | 5.64% | 4.34% | 2.81% |
| Modern ETF Era (2008-2026) | 4682 | 10.52% | 19.94% | 55.70% | 0.53 | 2.15% | 26.32% | 0.13 | 7.57% | 34.05% | 0.58 | **-0.29** | 1.41% | 2.50% | -0.34% |
| 1. Stagflation & Rising-Rate Bond Bear (1962-1981) | 4893 | 6.00% | 12.26% | 47.79% | 0.04 | 3.07% | 20.15% | -0.48 | 5.11% | 31.41% | -0.09 | **+0.21** | 6.08% | 5.92% | -2.69% |
| 2. Great Disinflation Bull (1981-1999) | 4558 | 17.06% | 14.31% | 33.32% | 0.74 | 12.09% | 14.18% | 0.70 | 15.36% | 20.25% | 0.86 | **+0.29** | 6.25% | 3.31% | 8.50% |
| 3. Dot-Com Crash (2000-2002) | 747 | -13.99% | 24.13% | 48.61% | -0.65 | 11.94% | 7.42% | 1.01 | -3.70% | 24.24% | -0.48 | **-0.35** | 3.61% | 2.47% | 9.24% |
| 4. Global Financial Crisis (2007-2009) | 437 | -25.48% | 35.29% | 57.81% | -0.69 | 8.65% | 14.02% | 0.64 | -12.22% | 34.92% | -0.66 | **-0.40** | 1.32% | 1.60% | 6.94% |
| 5. Post-GFC ZIRP Sideways Whipsaw (2011-2017) | 1539 | 14.63% | 13.78% | 15.21% | 1.05 | 1.53% | 11.42% | 0.23 | 9.48% | 7.18% | 1.23 | **-0.45** | 0.21% | 1.40% | 0.12% |
| 6. COVID Shock & V-Recovery (2020) | 251 | 21.36% | 34.59% | 34.22% | 0.72 | 10.49% | 5.96% | 1.20 | 18.21% | 18.74% | 0.97 | **-0.47** | 0.35% | 1.23% | 9.15% |
| 7. Post-COVID Inflation & Rate Shock (2022-2026) | 1183 | 10.79% | 17.87% | 25.44% | 0.44 | -2.64% | 20.53% | -0.77 | 5.45% | 21.59% | 0.17 | **+0.10** | 3.98% | 3.80% | -6.21% |

## Key Structural Takeaways for Genesis v5 Design

1. **Stock–Bond Correlation Is Regime-Dependent (Not Permanently Negative):** Positive during inflationary/rate-shock eras (`1962–1981`, `2022–2026`), negative during disinflation/deflation crashes (`2000–2002`, `2007–2009`). Any multi-asset `v5` design MUST include a **Stage-2 portfolio-level volatility/covariance control** (Harvey Exhibit 16 / Boyd 2026) that automatically rotates into T-bills when stocks and bonds fall together.
2. **Post-2002 ETF History Hides the 1962–1981 Bond Bear:** Modern ETFs (`AGG`, `IEF`, `TLT`) launched into the tail end of a 40-year falling-rate tailwind (`1981–2020`). In `1962–1981`, nominal 10Y Treasuries lagged T-bills with negative real returns (`CPI > bond CAGR`) and negative Excess Sharpe.
3. **True T-Bill Cash Floor Is Non-Negotiable:** During rising-rate shocks (`1962–1981` and `2022–2026`), short T-bills (`DTB3` / `SGOV`) earn rising carry with near-zero duration risk while intermediate/long bonds suffer deep real drawdowns.

## Source SHA-256 Provenance

- `FRED_DGS10`: `81f894afc4496b080130206fb53b3071f53cebae54169d39a9d6c432593621ac` (`16210` rows, `1962-01-02..2026-11-25`)
- `FRED_DTB3`: `f0e3e7f0a737f0383e38a749d9ea40a8824e9a5d54fdca373b3990e4562abe6b` (`18216` rows, `1954-01-04..2026-11-25`)
- `FRED_CPIAUCSL`: `c9be2d4909ffd28d91f07df5d113151b0fe7ba602144ee6fd453d3bc8426efde` (`957` rows, `1947-01-01..2026-10-01`)
- `KEN_FRENCH_DAILY`: `96c23b88e651cbfff3740a53f8225e59ee39893371e96385a1d8125ec2cd9c89` (`26338` rows, `1926-07-01..2026-09-30`)
