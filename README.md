# Genesis

> **Systematic Strategy Governance & Empirical Validation Lab**  
> *Educational research and risk-validation project only. Not financial advice.*

---

## Executive Summary (For Non-Technical & Operations Reviewers)

Genesis tests whether systematic retail ETF and factor trading rules survive real-world friction—transaction costs, small-account fee structures, tax drag, and market data-vendor errors—before any real capital is ever risked.

- **Role & Ownership:** **Spec Owner & Technical Auditor** directing multi-agent AI engineering workflows. I defined the research questions, pre-registered specifications (`SPEC_*.md`), risk caps, cross-vendor parity gates, negative-result stop rules, and final accept/reject decisions, while holding AI-implemented code accountable to automated verification suites.
- **Problem Tested:** Standard backtests routinely look profitable on paper because they ignore execution lag, bid-ask/commission drag, dividend omissions between data feeds, and multiple-testing bias. Genesis isolates and stress-tests each failure mode systematically.
- **Governance & Outcome:** Audited **`172` pre-registered trials** across `v1`–`v10` (`24` years of daily ETF history plus `63`-year factor datasets), enforced **`61` active offline automated tests** (including **`28` daily CI/CD synthetic & injection tests**), audited cross-vendor data integrity (`FRED`, `Kenneth French`, `Yahoo Finance`, and `Tiingo EOD` at `<= 5.0 bps` return parity), and **halted live deployment**—archiving failing prototypes (`v1`, `v2`, `v4`–`v10`) on Git tags and locking `v3` in a zero-order CI/CD verification run through Day `20/20`.

### Key Governance & Validation Metrics (`main`)

| Governance Control | Verified Metric | Operational Purpose | Source |
| :--- | :--- | :--- | :--- |
| **Trials Audited (`v1`–`v10`)** | **`172` cumulative trials** (`95` on `main` + `77` on archive tags `v4`–`v10`) | Prevents cherry-picking via append-only trial logging and Deflated Sharpe penalties | [`v3/TRIAL_LEDGER.json`](v3/TRIAL_LEDGER.json) |
| **Active Automated Test Suite** | **`61` offline `pytest` tests passing** | Deterministic unit, Hypothesis property, and integration verification across all 4 active modules | [Running Automated Tests](#running-automated-tests) |
| **Daily CI/CD Safety Checks** | **`28` synthetic & injection tests / weekday** | Re-verifies `v3` engine logic and risk-control triggers automatically in GitHub Actions | [`.github/workflows/v3_stage0_shadow.yml`](.github/workflows/v3_stage0_shadow.yml) |
| **Stage 0 Live Shadow Streak** | **`7 / 20` clean days logged** (`<= 1e-6` engine parity) | Verifies daily zero-order production parity through Day `20/20` before freezing `v3` | [`v3/shadow/shadow_journal.json`](v3/shadow/shadow_journal.json) |
| **Cross-Vendor Data Parity** | **`<= 5.0 bps` return tolerance** (`P99` & daily outlier audit) | Flags missing dividends and vendor discrepancies across `Tiingo` vs. `Yahoo Finance` | [`data_foundation/tiingo_parity.py`](data_foundation/tiingo_parity.py) |
| **Deployment Stop-Rule Gate** | **`0` live capital deployed** (`FAIL — REJECT` on `v1`, `v2`, `v4`–`v10`) | Enforces pre-registered cost, turnover, and out-of-sample risk vetoes over optimism | [Empirical & Validation Summary](#empirical--validation-summary) |

### Authorship & AI-Assisted Engineering Governance

Genesis is built under a **human-in-the-loop governance model** where the repository owner operates as **Spec Owner & Technical Auditor** directing multi-agent AI engineering workflows. Rather than writing boilerplate Python by hand, every module, test suite, and GitHub Actions pipeline was specified, bounded, and audited through:
1. **Lock-before-code specifications** (`SPEC_v3.0.md`) fixing parameters, data windows, and failure gates prior to testing.
2. **Independent deterministic verification** (`61` offline tests, Hypothesis property tests, and strict `<= 1e-6` engine parity checks).
3. **Strict negative-result accountability**—documenting failed ideas and terminating rollout whenever real-world costs or out-of-sample tests invalidate an edge.

---

## Technical Engineering Highlights

- **Zero-Lookahead Portfolio & Accounting Engine (`v3/`):** Causal signal-to-open execution (`t -> t+1` and `t+2` stress), two-step overnight/intraday equity accounting, `5 pp` rebalance buffers, and strict `<= 1e-6` engine parity gates.
- **Multi-Source Data Ingestion & Vendor Parity (`data_foundation/`, `study1_factor_lab/`):** Reproducible ETL pipelines for FRED (`DGS10`, `DTB3`, `CPIAUCSL`), Kenneth French (`1963–2026` 5-factor, Momentum, 2x3 sorts, 49 Industries), Yahoo Finance, and Tiingo EOD (`<= 5.0 bps` daily return tolerance, `P99` & dividend parity auditing) with SHA-256 manifests.
- **Automated CI/CD Shadow Pipeline (`.github/workflows/v3_stage0_shadow.yml`):** Daily scheduled Mon–Fri GitHub Actions workflow fetching market closes, verifying `28` `v3` synthetic & injection tests, checking live-vs-engine parity, and committing atomic JSON ledger state (`7/20` clean days logged; scheduled through Day `20/20` before freeze).
- **Pre-Registered Empirical Governance:** Append-only trial ledger (`v3/TRIAL_LEDGER.json`, `95` trials on `main`; `172` cumulative trials across `v1`–`v10`) and Deflated Sharpe / Jobson–Korkie–Memmel statistical diagnostics to guard against data mining.
- **Offline Test Coverage (`61` active tests passing):** Unit, property-based (Hypothesis), and end-to-end integration tests across `v3/` (`28`), `data_foundation/` (`17`), `study1_factor_lab/` (`12`), and `track_stress_lab/` (`4`). *(Archived prototypes `v1`–`v2` and `v4`–`v10` and their legacy specs are preserved on Git tags `v1-mean-reversion-failed` and `archive/v2-design`–`archive/v10-design`.)*

---

## Repository Architecture

```text
Genesis/
├── README.md                          # Project overview, executive summary, architecture, and verification guide
├── ROADMAP.md                         # Executive summary, v1–v10 research lifecycle & changelog (r25–r26)
├── REFERENCES.md                      # APA 7th edition academic bibliography & data sources
├── SPEC_v3.0.md                       # Frozen v3 specification (locked prior to code & OOS evaluation)
├── LICENSE                            # MIT License (code & docs) + third-party data notice
├── .github/workflows/
│   ├── v3_stage0_shadow.yml           # Daily zero-order Stage 0 CI shadow workflow (active through 20/20)
│   └── tiingo_parity_audit.yml        # On-demand Tiingo vs. Yahoo Finance cross-vendor parity workflow
├── data_foundation/                   # 64-year FRED + Ken French macro atlas & Tiingo parity auditor (17 tests)
├── study1_factor_lab/                 # Empirical Ken French 5-factor + Momentum & 2x3 leg study (12 tests)
├── track_stress_lab/                  # Cross-track stress suite: v3 break-test, TSMOM, XS stat-arb (4 tests)
└── v3/                                # Active daily SPY/SHY zero-mean RMS vol-target engine + Stage 0 shadow (28 tests)
```

---

## Empirical & Validation Summary

| Module (`main`) | Scope / Dataset | Engineering & Validation Outcome | Status |
| :--- | :--- | :--- | :--- |
| **`v3/`** | `SPY`/`EFA`/`IWM` + `SHY` (`2002–2026`, `6,106` days) | Passed Gate 2 DD controls (`SPY` `14.38%`), **failed** post-2009 & UCITS `CSPX.L`/`IB01.L` break-test vs. static `45/55` (`0.60` vs. `0.70` Sharpe) | **Stage 0 CI Active (`7/20` -> freeze at `20/20`)** |
| **`data_foundation/`** | FRED (`1962–2026`) + Tiingo vs. Yahoo EOD | Exposed positive stock–bond correlation in inflation eras (`1962–1981`, `2022–2026`) and missing Yahoo dividend records | **Complete (Merged)** |
| **`study1_factor_lab/`** | Ken French `FF5` + `Mom` + `2x3` legs (`1963–2026`, `15,918` days) | `4F L/S` Sharpe decayed `1.69 -> 0.51` post-2000 (`0.20` after `2%/yr` drag); long-only tilts suffer full market crashes (`-54%` to `-67%`) | **Complete (Zero trials burned)** |
| **`track_stress_lab/`** | Track A (`v3` + UCITS), Track B (TSMOM vs. `DBMF`), Track C (`49` Ind / `9` Sector ETFs) | Daily stat-arb (`15,337%–16,185%/yr` turnover) collapses to `-4%` to `-14%/yr` at `5–10 bps`; TSMOM crisis alpha requires futures leverage | **Complete (Zero trials burned)** |

*(Earlier rejected/archived prototypes — `v1` hourly mean-reversion, `v2` kill-switch grid, and `v4`–`v10` multi-asset iterations — are summarized in [`ROADMAP.md`](ROADMAP.md) and preserved read-only on Git archive tags rather than `main`.)*

---

## Running Automated Tests

All active core and research suites run completely offline against deterministic fixtures and cached datasets:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r v3/requirements.txt -r data_foundation/requirements.txt hypothesis

# Run 61 active core, data-integrity, and research tests
python -B -m pytest -q -p no:cacheprovider \
  v3/tests \
  data_foundation/tests \
  study1_factor_lab/tests \
  track_stress_lab/tests
```

### Reproducing Empirical Reports

```bash
python -m study1_factor_lab.run_study1        # Outputs study1_factor_lab/results/study1_report.{md,json}
python -m track_stress_lab.run_all_tracks     # Outputs track_stress_lab/results/all_tracks_stress.{md,json}
```

---

## Governance & Key Artifacts

- `ROADMAP.md` — Executive summary, pre-registered governance rules, `v1`–`v10` empirical lifecycle outcomes, and recent repository changelog (`r25`–`r26`; raw `r2`–`r25` audit log preserved on tag `archive/v2-design`).
- `REFERENCES.md` — Verified APA 7th edition academic literature and market-data bibliography (non-distributable educational study references).
- `SPEC_v3.0.md` — Pre-registered `v3` specification locked prior to code and out-of-sample evaluation.
- `v3/TRIAL_LEDGER.json` — Append-only cumulative trial accounting on `main` (`M = 95` across `v1`–`v3`, including `16` informational stress/ablation runs; `172` cumulative across `v1`–`v10` tags).
- `v3/shadow/shadow_journal.json` — Live Stage 0 shadow-run parity log (`7/20` clean days logged).
- `LICENSE` — MIT License (source code and documentation only; third-party market/academic datasets remain under their providers' terms).
- **Historical Prototypes (Git Tags):** Earlier research cycles (`v1` mean-reversion bot, `v2` kill-switch grid, `v4`–`v10` designs, and historical handover docs) were cleanly removed from `main` and remain preserved on Git tags (`v1-mean-reversion-failed`, `archive/v2-design` through `archive/v10-design`).
