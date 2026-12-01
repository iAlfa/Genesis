# Genesis Engineering & Research Roadmap

> **Educational quantitative engineering and empirical validation log. Not financial advice.**

## Executive Status Summary (`2026-12-01`)

- **Current Phase:** Clean `main` repository state following wind-down of active strategy hunting (`172` logged trials across `v1`–`v10`) and completion of cross-track empirical stress studies (`study1_factor_lab/`, `track_stress_lab/`).
- **Active Automation (`v3` Stage 0):** [`.github/workflows/v3_stage0_shadow.yml`](.github/workflows/v3_stage0_shadow.yml) remains active through **Day `20/20`** (`7/20` clean days logged) as an automated CI/CD and engine-parity verification milestone, after which the daily schedule will be disabled and `v3/` frozen (no Stage 1 order bot, no live capital).
- **Active & Completed Modules (`main`):**
  - `v3/` (`28` tests): Daily `SPY`/`SHY` zero-mean RMS volatility-targeting engine (`SPEC_v3.0.md`) + automated Stage 0 shadow-run harness.
  - `data_foundation/` (`17` tests): 64-year (`1962–2026`) FRED + Kenneth French macro regime atlas & Tiingo-vs-Yahoo parity auditor.
  - `study1_factor_lab/` (`12` tests, zero trials burned): 63-year (`1963–2026`, `15,918` days) Kenneth French 5-factor + Momentum + 2×3 long/short vs. long-only empirical study.
  - `track_stress_lab/` (`4` tests, zero trials burned): Cross-track empirical stress suite covering `v3` + UCITS (`CSPX.L`/`IB01.L`), cross-asset TSMOM vs. `DBMF`, and cross-sectional statistical arbitrage (`49` Industries / `9` Sector ETFs).
  - `REFERENCES.md`: APA 7th edition academic bibliography and public market-data citations (educational non-distribution only).
- **Archived Prototypes:** Legacy versions (`spy_mean_reversion_bot/`, `v2/`, `v7/`, `docs/archive/`, `SPEC_v2.1_DECISIONS.md`, `SPEC_v7.0.md`) were removed from `main` and remain preserved on Git tags (`v1-mean-reversion-failed`, `archive/v2-design` through `archive/v10-design`). The verbatim historical engineering/audit diary (`r2`–`r25`) is preserved in Git history at `git show archive/v2-design:ROADMAP.md`.

---

## Pre-Registered Governance Rules

1. **Specification-Before-Code Freeze:** Every strategy cycle locks its parameters, universe, cost assumptions, and pass/fail gates in a written specification (`SPEC_*.md`) before implementation or out-of-sample evaluation.
2. **All-Fail Gate Discipline:** A strategy passes only if every pre-registered criterion passes; partial passes are logged as `FAIL — REJECT` with zero post-hoc retuning.
3. **Cumulative Trial Accounting:** All backtested variants are logged append-only (`v3/TRIAL_LEDGER.json` records `M = 95` trials through `v3` on `main`; `M = 172` cumulative across `v1`–`v10` including archived tags `archive/v4-design`–`archive/v10-design`) and evaluated with excess-return Deflated Sharpe / Jobson–Korkie–Memmel diagnostics.
4. **Zero Secrets Policy:** No API keys, tokens, proprietary PDFs, or paywalled articles are stored in the repository.

---

## Strategy & Research Lifecycle (`v1`–`v10` + Empirical Labs)

| Cycle / Module | Scope & Hypothesis | Key Empirical Outcome | Verdict / Archive |
| :--- | :--- | :--- | :--- |
| **`v1` (`spy_mean_reversion_bot`)** | Hourly `SPY` RSI / Z-score / IBS mean-reversion (`2016–2024`) | Combined 70/30 test (`-3.10%` total return, `-0.43` SR; `-4.61%` / `-0.12` SR walk-forward at `3 bps`) fell inside the 30-seed random null (`-5.22%` to `+5.72%`). | **FAIL — Archived** (`v1-mean-reversion-failed`) |
| **`v2`** | `SPY` + `SHY` with `21d` resetting drawdown kill switch (`27`-variant grid, `2002–2026`) | `0/27` passed Criterion 1 (`Max DD <= 10.00%`): best `13.68%`, centre `20.39%` (stacked pause resets); stress runs failed (`19.38%`–`20.06%` DD). | **FAIL — Archived** (`archive/v2-design`) |
| **`v3` (`main`)** | Long-only unlevered zero-mean RMS vol-targeting (`8%/40d`, `±5 pp` buffer, no kill switch; `SPY`/`EFA`/`IWM` + `SHY`, `2002–2026`) | Passed Gate 2 (`SPY` `14.38%`, `EFA` `18.45%`, `IWM` `16.91%` DD; `9/9` plateaus), **but** zero significant Sharpe lift (`JKM p = 0.42–0.81`), `SHY` lost `-5.71%` in `2021–2023`, and `v3` trailed static `45/55` post-2009 (`0.71` vs. `0.76` SR) and on UCITS `CSPX.L`/`IB01.L` (`0.60` vs. `0.70` SR). | **Stage 0 CI (`7/20` -> freeze at `20/20`)** |
| **`v4`** (`M = 113`) | Binary 3-asset trend (`TLT/GLD/DBC + BIL`) | Hit `21.95%` Max DD (`> 18%`) during `2011–2017` ZIRP whipsaw; `DBC` PTP structure unsuitable. | **FAIL — Archived** (`archive/v4-design`) |
| **`v5`** (`M = 122`) | `50% SPY / 30% IEF / 20% GLD` + `BIL` (`8%/40d`, `±5 pp` NTZ edge; `1962–2007` pre-ETF OOS) | Cut 1962–2007 pre-ETF DD (`25.57%` vs. `32.25%` static) and beat static on `7/9` cells (`73.5%/yr` turnover), **failed `C1`/`C4`** on `16.66%` GFC DD (`> 15%`). Edge-hugging produced `61.5` rebalances/yr (`IBKR` min-commission drag). | **FAIL — Archived** (`archive/v5-design`) |
| **`v6`** (`M = 132`) | Dual-horizon RMS `max(15d, 45d)` + center-buffer rebalancing + `OOS_INTL` (`VEA/TIP/IAU`) + accumulating UCITS mirror | Accumulating UCITS (`CSPX.L/CBU0.L/IGLN.L/IB01.L`) matched US returns (`8.49%` vs. `8.44%`), **failed** GFC DD (`15.54%`), turnover (`308.69%/yr > 200%`), discrete benchmark jumps, and `OOS_INTL` (`18.93%` DD, `+0.33 pp` lag). | **FAIL — Archived** (`archive/v6-design`) |
| **`v7`** (`M = 142`) | `12`-ETF 4-pillar Risk Parity + slow `EWMAC` (`16/64..64/256`) + sealed `12`-ETF `OOS_BROAD` + `v3` combo | Passed **`8/9` gates**: `9.20%` DD (`9/9` plateau), `-1.23 pp` vs. matched RP, `7.31%` sealed `OOS_BROAD` DD, `50/50` `(v3+v7)` improved SR (`0.662 -> 0.740`) & DD (`13.84% -> 10.07%`). **Failed only `C3` turnover (`443.47%/yr > 150%`).** | **FAIL — Archived** (`archive/v7-design`) |
| **`v8`–`v10`** (`M = 172`) | Follow-up multi-asset turnover and architecture explorations | Final design explorations archived on Git tags before concluding strategy search. | **Archived** (`archive/v8-design`–`archive/v10-design`) |
| **`data_foundation/`** | 64-year (`1962–2026`) FRED + Ken French atlas & Tiingo-vs-Yahoo parity auditor | Documented positive stock–bond correlation in inflation regimes (`1962–1981`, `2022–2026`) and historical Yahoo missing dividend records (`SHY`/`AGG`/`TLT`). | **Complete (`main`, `17` tests)** |
| **`study1_factor_lab/`** | 63-year (`1963–2026`, `15,918` days) Ken French 5-factor + Momentum + `2×3` benchmark | Confirmed post-2000 `4F L/S` Sharpe decay (`1.69 -> 0.51`, `0.20` after `2%/yr` drag) and `0.83–0.95` stress correlation in long-only tilts. | **Complete (`main`, `12` tests)** |
| **`track_stress_lab/`** | Cross-track stress tests: Track A (`v3`/UCITS), Track B (TSMOM vs. `DBMF`), Track C (`49` Ind / `9` Sector ETF stat-arb) | Daily stat-arb (`15,337%–16,185%/yr` turnover) collapses to `-4%` to `-14%/yr` at `5–10 bps`; unlevered TSMOM loses to costs (`-0.08` SR vs. futures-levered `DBMF` `0.61` SR). | **Complete (`main`, `4` tests)** |

---

## Recent Repository Changelog

### `r25` (`2026-12-01`) — Data Foundation, Empirical Studies & Lifecycle Freeze Decision

- Merged `data_foundation/` (`eec9b07`), `study1_factor_lab/` (PR #4 -> `fdf1f90`), and `track_stress_lab/` (PR #5 -> `92672bf`) into `main`.
- Locked lifecycle plan: allow `.github/workflows/v3_stage0_shadow.yml` to complete Day `20/20` as a CI/CD engineering milestone, then disable the schedule and freeze `v3` (zero live capital).

### `r26` (`2026-12-01`) — Main-Branch Archive Cleanup & APA Bibliography

- Tagged `archive/v2-design` at `fc0c5f9` and removed legacy directories/specs (`spy_mean_reversion_bot/`, `v2/`, `v7/`, `docs/archive/`, `SPEC_v2.1_DECISIONS.md`, `SPEC_v7.0.md`) from `main`.
- Created `REFERENCES.md` with verified APA 7th edition citations and an explicit educational non-distribution notice.
- Synced `README.md`, `LICENSE`, and `ROADMAP.md`, and verified all `61` active offline tests (`v3/tests`, `data_foundation/tests`, `study1_factor_lab/tests`, `track_stress_lab/tests`).

### Planned Next Milestone (`r27`, Day `20/20`)

- Upon `v3` Stage 0 reaching `20/20` clean trading days in `v3/shadow/shadow_journal.json`, disable the cron trigger in `.github/workflows/v3_stage0_shadow.yml` (retaining `workflow_dispatch` for manual inspection) and mark the repository archived/complete.
