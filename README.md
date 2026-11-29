# Genesis

> Educational quantitative strategy research and backtesting repository. Not financial advice. A backtest is historical evidence, not proof of future performance.

Genesis tracks an iterative, pre-registered quantitative strategy research pipeline across three generations (`v1` -> `v2` -> `v3`), with frozen specifications, SHA-256 dataset manifests, append-only trial accounting (`v3/TRIAL_LEDGER.json`), automated synthetic test suites, and a zero-order GitHub Actions Stage 0 shadow runner for `v3`.

---

## Current Status Summary

| Generation | Directory | Strategy | Validation Verdict | Deployment State |
| :--- | :--- | :--- | :--- | :--- |
| **v3 (Active)** | `v3/` | Daily long-only unlevered zero-mean RMS volatility targeting (`SPY`/`EFA`/`IWM` + `SHY` cash sleeve, no kill switch, centre `8%` target vol / `40`-day window) | **PASS** across `SPY`, `EFA`, `IWM` (`2002-08-01` to `2026-11-05`, `6,106` trading days) | **Stage 0 Shadow Run (Zero Orders) IN PROGRESS** via GitHub Actions (`6/20` clean days as of `2026-11-27`) |
| **v2 (Frozen Archive)** | `v2/` | Daily `SPY` + `SHY` volatility targeting with a 21-day resetting drawdown kill switch (`27`-variant grid) | **FAIL / REJECT** (`0/27` passed `Max DD <= 10%`; centre `10%/40/8%` hit `20.39%` DD due to stacked resets) | Closed (frozen negative baseline; never deployed) |
| **v1 (Archived)** | `spy_mean_reversion_bot/` | Hourly long-only `SPY` mean-reversion bot (RSI, Z-score, IBS, 200-bar SMA regime filter) + Alpaca paper client (`paper=True` lock) | **FAIL** (`2016-02-24` to `2024-11-01`, `bar_close_market`: `-4.61%` return, PF `0.94`, Sharpe `-0.12`, Max DD `17.40%` at `3 bps`) | Archived (failed walk-forward validation; `spy_mean_reversion_bot_backup/` preserves pre-fix snapshot) |

---

## Repository Layout

```text
Genesis/
├── README.md                          # Repository overview (this file)
├── ROADMAP.md                         # Append-only track ledger, audit log, and revision history (r2–r16)
├── SPEC_v3.0.md                       # Frozen Genesis v3.0 specification (locked prior to v3 code & EFA/IWM data)
├── SPEC_v2.1_DECISIONS.md             # Append-only decision record for frozen v2 (DEC-1 through DEC-19)
├── phase2_design_plan_argon.txt       # Pre-code v2 design plan copy
├── handover_Nov20_session4_v3.md      # v2 -> v3 transition handover
├── .github/workflows/
│   └── v3_stage0_shadow.yml           # Daily Mon–Fri 22:30 UTC zero-order Stage 0 shadow workflow
├── v3/                                # Active isolated v3 package
│   ├── data/                          # Frozen SPY/SHY/EFA/IWM daily CSVs + SHA-256 MANIFEST.json
│   ├── results/                       # Single frozen Gate 2 report & metrics JSON
│   ├── shadow/                        # Stage 0 zero-order shadow runner, synthetic injections & shadow_journal.json
│   ├── tests/                         # 28 synthetic unit & Stage 0 tests
│   ├── TRIAL_LEDGER.json              # Append-only cumulative trial ledger (v1/v2/v3)
│   └── *.py                           # Loader, RMS vol signal, engine, benchmark, metrics, episodes, scorer, diagnostics, runner
├── v2/                                # Frozen v2 archive (untouched after Track B close-out)
│   ├── data/                          # Frozen SPY/SHY daily CSVs + MANIFEST.json
│   ├── results/                       # Frozen 27-variant FAIL report & metrics JSON
│   ├── tests/                         # 100 unit, data integrity & parity tests
│   └── *.py                           # Engine, kill switch, parity check, benchmark, scorer, diagnostics, runner
├── spy_mean_reversion_bot/            # Archived v1 hourly SPY bot + walk-forward validator (39 tests)
└── spy_mean_reversion_bot_backup/     # Archived pre-fix v1 snapshot
```

---

## Genesis v3: Scope, Results & Honest Caveats

Full pre-registered rules are locked in `SPEC_v3.0.md`.

### Core Mechanics
- **Thesis (`V3-DEC-17`):** Risk-budgeting and drawdown-control sleeve (not a claim of guaranteed standalone Sharpe superiority over 100% buy-and-hold).
- **Signal (`v3/vol_signal.py`):** Trailing $N$-day zero-mean RMS realized volatility (`sqrt(mean(r^2)) * sqrt(252)`), unlevered long-only weight `w_t = min(1.0, target_vol / rms_vol_t)`, remainder in `SHY`.
- **Execution Accounting (`v3/portfolio_engine.py`):** Signal at close $t$, trade at open $t+1$ (`t+2` in late-fill stress), two-step overnight/intraday accounting, `5 pp` rebalance buffer (`> 0.05 + 1e-12`), `3 bps`/side transaction costs on both ETFs (`6 bps`/side in doubled-cost stress; `10 bps`/side informational crash-spread diagnostic).
- **Pre-Designated Shippable Variant (`V3-DEC-6` Reading A):** Centre `target_vol = 8%`, `N = 40` (evaluated alongside a `3x3` plateau grid of `{6%, 8%, 10%} x {20, 40, 60}`).

### Frozen Gate 2 Results (`2002-08-01` to `2026-11-05`, `6,106` Trading Days)

Archived in `v3/results/v3_baseline_report.md` and `v3/results/v3_grid_metrics.json`:

| ETF | Role | Centre CAGR | Matched Bench CAGR | CAGR Gap | Centre Max DD (Limit) | Plateau (`<= 1.00 pp`) | Late-Fill (`t+2`) Max DD | `6 bps` Max DD | Verdict |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **SPY** | Seen in-sample | `7.16%` | `4.54%` | `-2.61 pp` | `14.38%` (`<= 18%`) | `9/9` | `15.00%` | `14.43%` | **PASS** |
| **EFA** | Unseen OOS (now burned) | `4.98%` | `3.80%` | `-1.18 pp` | `18.45%` (`<= 20%`) | `9/9` | `18.31%` | `18.53%` | **PASS** |
| **IWM** | Unseen OOS (now burned) | `4.75%` | `4.56%` | `-0.19 pp` | `16.91%` (`<= 20%`) | `9/9` | `16.72%` | `16.97%` | **PASS** |

### Disclosed Limitations & Diagnostics (`V3-D1`–`V3-D5`)
- **No statistically significant Sharpe lift:** Jobson–Korkie–Memmel two-sided `ΔSR` tests are insignificant on all three ETFs (`p = 0.42–0.81`); on `IWM`, strategy Excess Sharpe trailed both Buy-and-Hold (`-0.0717`) and the matched benchmark (`-0.0578`).
- **Crisis concentration:** `2002–2009` (GFC) was the only sub-period where strategy Excess Sharpe beat the matched benchmark; removing the GFC turns `ΔSR` negative on all three ETFs.
- **Cash-sleeve duration risk (`SHY`):** Worst 24-year drawdowns on both unseen ETFs occurred in `2021–2023` (`EFA 18.45%`, `IWM 16.91%`) when `SHY` lost `-5.71%` during a rate-hike cycle.
- **Cumulative multiple testing (`v3/TRIAL_LEDGER.json`):** `v2` (`68` trials) + `v3` (`27` base trials across 3 ETFs) = `95` logged trials. Under the `1/(T-1)` variance floor (`M = 95`), Excess DSR is `0.673` (`SPY`), `0.255` (`EFA`), `0.218` (`IWM`). `EFA` and `IWM` are permanently burned as OOS data.
- **Unmodeled real-world factors:** Dividend withholding taxes, PHP/USD FX conversion, share-lot rounding, and variable crisis bid-ask spreads are not modeled in the historical simulator.

### Promotion Pipeline (`V3-DEC-15` / `DEC-19`)
1. **Stage 0 — Shadow Run (`>= 20` trading days, zero orders) [ACTIVE]:** Runs daily via `.github/workflows/v3_stage0_shadow.yml`, checking live decision weights against an independent `v3/portfolio_engine.py` recompute (`<= 1e-6` parity gate) plus synthetic vol-spike and 5 pp buffer injections. Any mismatch resets the 20-day counter.
2. **Stage 1 — Paper Orders (`3 months` / `63` trading days) [NOT BUILT YET]:** Blocked until Stage 0 completes `20/20` clean days. Gates: zero missed sessions, zero unhandled errors, mean fill cost `<= 3 bps`/side, stop if 20-fill rolling mean `> 6 bps`/side.
3. **Live Capital [NOT BUILT / BLOCKED]:** Blocked until Stage 0 `PASS`, Stage 1 `PASS`, broker/UCITS/tax structuring check, and explicit owner sign-off.

---

## Running Automated Tests

All tests use `pytest` and run offline against synthetic fixtures (plus frozen manifest checks in `v2/tests/`).

### v3 Suite (`28` tests — synthetic engine, metrics, scorer, diagnostics, and Stage 0 shadow harness)
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r v3/requirements.txt
python -B -m pytest -q -p no:cacheprovider v3/tests
```

### v2 Suite (`100` tests — frozen data integrity, adjusted-open check, parity mocks, engine, kill switch, scorer, diagnostics)
```bash
pip install -r v2/requirements.txt
python -B -m pytest -q v2/tests
```

### v1 Suite (`39` tests — indicators, risk engine, walk-forward backtest engine)
```bash
pip install -r spy_mean_reversion_bot/requirements.txt
PYTHONPATH=spy_mean_reversion_bot python -B -m pytest -q spy_mean_reversion_bot/tests
```
*(Note: v1's Alpaca execution client in `spy_mean_reversion_bot/core/execution.py` and `main.py` are not covered by automated unit tests.)*

---

## Governance & Reference Documents

- `ROADMAP.md` — Track status, SHA-256 provenance records, audit findings, and revision log (`r2`–`r16`).
- `SPEC_v3.0.md` — Frozen v3 specification (`V3-DEC-1`–`V3-DEC-17`, Gate 2 criteria, diagnostics, and paper-trading stages).
- `SPEC_v2.1_DECISIONS.md` — Frozen v2 decision record (`DEC-1`–`DEC-19`).
- `v3/TRIAL_LEDGER.json` — Append-only cumulative trial counter across `v1`, `v2`, and `v3`.
- `v3/shadow/shadow_journal.json` — Live Stage 0 shadow-run state and daily parity records.
