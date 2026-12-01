# Genesis

> **AI-Assisted Quantitative Research & Validation Project**  
> *Educational project only. Not financial advice.*

Genesis is a financial strategy-validation and empirical research repository exploring whether systematic retail ETF strategies survive real-world transaction costs, out-of-sample testing, and small-account fee math.

**Authorship & AI Disclosure:** The Python modules, test suites, and CI/CD workflows in this repository were **built using AI-assisted agent workflows** rather than hand-written by a computer engineer. The repository owner directed the research questions, pre-registered specifications, risk limits, negative-result stop rules, and final accept/reject decisions (`172` trials across `v1`–`v10`), relying on AI tooling and automated `pytest` / parity checks for implementation.

Rather than cherry-picking backtests, the repository documents **negative results with full auditability**—showing how transaction costs, multiple-testing penalties, and small-account fee structures eliminate apparent trading edges in real markets.

---

## Engineering Highlights

- **Zero-Lookahead Portfolio & Accounting Engine (`v3/`):** Causal signal-to-open execution (`t -> t+1` and `t+2` stress), two-step overnight/intraday equity accounting, `5 pp` rebalance buffers, and strict `<= 1e-6` engine parity gates.
- **Multi-Source Data Ingestion & Vendor Parity (`data_foundation/`, `study1_factor_lab/`):** Reproducible ETL pipelines for FRED (`DGS10`, `DTB3`, `CPIAUCSL`), Kenneth French (`1963–2026` 5-factor, Momentum, 2x3 sorts, 49 Industries), Yahoo Finance, and Tiingo EOD (`P99 <= 5 bps` parity auditing) with SHA-256 manifests.
- **Automated CI/CD Shadow Pipeline (`.github/workflows/v3_stage0_shadow.yml`):** Daily scheduled Mon–Fri GitHub Actions workflow fetching market closes, verifying `28` synthetic & injection tests, checking live-vs-engine parity, and committing atomic JSON ledger state (`7/20` clean days logged; scheduled through Day `20/20` before freeze).
- **Pre-Registered Empirical Governance:** Append-only trial ledger (`v3/TRIAL_LEDGER.json`, `172` cumulative trials logged across `v1`–`v10`) and Deflated Sharpe / Jobson–Korkie–Memmel statistical diagnostics to guard against data mining.
- **Offline Test Coverage (`61` active tests passing):** Unit, property-based (Hypothesis), and end-to-end integration tests across `v3/`, `data_foundation/`, `study1_factor_lab/`, and `track_stress_lab/`. *(Archived prototypes `v1`–`v2` and `v4`–`v10` and their legacy specs are preserved on Git tags `v1-mean-reversion-failed` and `archive/v2-design`–`archive/v10-design`.)*

---

## Repository Architecture

```text
Genesis/
├── README.md                          # Project overview, architecture, and verification guide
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
└── v3/                                # Daily SPY/SHY zero-mean RMS vol-target engine + Stage 0 shadow (28 tests)
```

---

## Empirical & Validation Summary

| Module | Scope / Dataset | Engineering & Validation Outcome | Status |
| :--- | :--- | :--- | :--- |
| **`v3/`** | `SPY`/`EFA`/`IWM` + `SHY` (`2002–2026`, `6,106` days) | Passed Gate 2 DD controls (`SPY` `14.38%`), **failed** post-2009 & UCITS `CSPX.L`/`IB01.L` break-test vs. static `45/55` (`0.60` vs. `0.70` Sharpe) | **Stage 0 CI Active (`7/20` -> freeze at `20/20`)** |
| **`data_foundation/`** | FRED (`1962–2026`) + Tiingo vs. Yahoo EOD | Exposed positive stock–bond correlation in inflation eras (`1962–1981`, `2022–2026`) and missing Yahoo dividend records | **Complete (Merged)** |
| **`study1_factor_lab/`** | Ken French `FF5` + `Mom` + `2x3` legs (`1963–2026`, `15,918` days) | `4F L/S` Sharpe decayed `1.69 -> 0.51` post-2000 (`0.20` after `2%/yr` drag); long-only tilts suffer full market crashes (`-54%` to `-67%`) | **Complete (Zero trials burned)** |
| **`track_stress_lab/`** | Track A (`v3` + UCITS), Track B (TSMOM vs. `DBMF`), Track C (`49` Ind / `9` Sector ETFs) | Daily stat-arb (`15,337%–16,185%/yr` turnover) collapses to `-4%` to `-14%/yr` at `5–10 bps`; TSMOM crisis alpha requires futures leverage | **Complete (Zero trials burned)** |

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
- `v3/TRIAL_LEDGER.json` — Append-only cumulative trial accounting (`M = 172` historical trials logged across `v1`–`v10`).
- `v3/shadow/shadow_journal.json` — Live Stage 0 shadow-run parity log.
- `LICENSE` — MIT License (source code and documentation only; third-party market/academic datasets remain under their providers' terms).
- **Historical Prototypes (Git Tags):** Earlier research cycles (`v1` mean-reversion bot, `v2` kill-switch grid, `v4`–`v10` designs, and historical handover docs) were cleanly removed from `main` and remain preserved on Git tags (`v1-mean-reversion-failed`, `archive/v2-design` through `archive/v10-design`).
