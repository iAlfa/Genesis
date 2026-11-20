# Handover: Genesis v2 Session 4 Complete (FAIL) -> v3 Transition (2026-11-20, Manila)

Educational analysis and code only, not financial advice. A backtest is evidence, not proof, and nothing here promises future profitability.

## 0. Evidence Key & Standing Rules (Carry Forward)

- **SEEN** = raw output pasted into chat or read directly from disk.
- **CLAIMED** = an agent report, handover, or commit message without raw stdout.
- **UNCERTAIN** = not checked.
- **INFERRED** = reasoning from pasted/read material, not run.
- **Label policy:** Never write bare `E2` or `C3`. Always write `DEC-2 (episode rule)`, `Criterion 3`, or `Diagnostic C3`.
- **Verdict policy:** Every strategy ends with `DEPLOY TO PAPER TRADING` / `REVISE` / `REJECT` + top 3 risks. A `FAIL` is a valid result: report it and never patch or rescue a frozen run.
- **Workflow (A-7):** Separate Architect (Neon in Antigravity), Executor (Hydrogen Extra High, Session A — literal single-command execution, `-B`, no `cd`/`&&`/`;`/`echo`, stop on first failed gate, no `/home/antigravity/.gemini` log reads), and Auditor (Hydrogen Extra High, Session B — read-only Gate 1 / Gate 2). Never run frozen backtests or audits under Teamwork / Orchestrator.
- **Step tracker (S-3):** Always state the project step tracker and the next step.

## 1. Repo State (SEEN as of 2026-11-20)

- **Repo:** `iAlfa/Genesis` (private), path `/home/antigravity/iAlfa/Genesis`, branch `v2-core-portfolio`.
- **HEAD & `origin/v2-core-portfolio`:** `ec84c6df7dd3b898ef7eca80295edb1fd3d351a5` (Phase 4A commit: `v2/diagnostics.py`, `v2/run_grid.py`, `v2/tests/test_diagnostics.py`, `v2/tests/test_run_grid.py`).
- **Frozen dataset manifest SHA-256 (`v2/data/MANIFEST.json`):** `e7a1e8de4a50da5e23c8d0e81399fb9100791f3c1ea4e71acc2c6ba666b5699a`.
- **Phase 4A file SHA-256 hashes (audited `GATE 1B PASS`, 0 defects):**
  - `v2/diagnostics.py`: `48638251267b2c3f0fea5e199dd6d0fe60e5202581b4089c007f91a6e027aa54`
  - `v2/run_grid.py`: `73cefd5153798ecb8d221e0f8cda240ccacc0ea98aa49d4ca195ea4855464d73`
  - `v2/tests/test_diagnostics.py`: `6b9f458f7889db835073c930e71dd38302d826bc837a1b70453cac1d3270af68`
  - `v2/tests/test_run_grid.py`: `d14653a881911cc82f19101fcf0b7f266e15d52fb7ec1b85180ff15ff42d4753`
- **Test suite (`SEEN`):** `/home/antigravity/.venv/bin/python -B -m pytest -q -p no:cacheprovider v2/tests` -> `100 passed in 6.07s`.
- **Untracked Phase 4B outputs (generated once on frozen data, NOT yet committed/pushed):**
  - `v2/results/phase2_grid_metrics.json`: `2a87bc7af077fee2b52f5621c13671278f80c5e4d6b6915d70f80365475980ba`
  - `v2/results/phase2_baseline_report.md`: `7e4fa63aa9f5f2dde10fe46c280105c507c18b1861de5d8684a728f9d6758ac8`

## 2. Phase 4B Frozen Run Results (SEEN — Partial, Lines 1-56 Truncated in Terminal)

- **Diagnostic C7 Final Verdict:** **`FAIL`** (`REJECT` — do not ship, do not deploy to paper trading).
- **Episode-Depth Tie Tripwire:** `CLEAR` (min adjacent depth gap: `3.5961598706616554e-07`).
- **Probe (a) (C4 slice same-day pre-slice recovery):** `2002-08-01`: `False`; `2010-01-04`: `False`; `2020-01-02`: `True`.
- **Probe (b) (Truncated SPY episodes):** 1 episode (`2000-03-24..2006-10-26`, depth `47.52%`, active `1069` trading days, full `1658` trading days).
- **Key Failure Mechanisms (`SEEN` in Diagnostics C1a, C2, C4, C5):**
  1. **Stacked 21-day kill-switch resets (`D15`):** Centre variant (`10%/40/8%`) fired 14 times and stacked never-reset drawdowns to **20.39%** in 2008 (2 triggers, recovered `2010-04-09`), **19.92%** in 2022 (3 triggers, recovered `2024-05-15`), and **14.06%** in 2018 (2 triggers, recovered `2019-11-14`).
  2. **Overnight gap risk:** `2020-02-27` -> `2020-02-28` overshot by `+1.5914%` (`9.18%` trigger close -> `10.77%` post-entry open drawdown).
  3. **Kill switch did not reduce Max DD:** Diagnostic C1a (`10%/40`, no kill switch) had `19.91%` Max DD and `8.22%` CAGR (Sharpe `0.82`); with the 8% kill switch active, worst trough was `20.39%`.
  4. **Vol-targeting core beat the equal-risk benchmark in all 3 sub-periods (Diagnostic C4):** `6.47%` vs `4.18%` (`2002-2009`), `8.48%` vs `5.63%` (`2010-2019`), `6.69%` vs `6.55%` (`2020-2026`).
  5. **Diagnostic C5 (Deflated Sharpe, Bailey & Lopez de Prado 2014):** Centre `DSR(27)=0.9996`, `DSR(39)=0.9995`, `DSR(68)=0.9994` (Best SR `8%/20/8%`: `0.9999/0.9999/0.9998`; `spy_mean_reversion_bot` excluded from `M` and disclosed as a caveat).
  6. **Diagnostic C3 (Raw SHY bound):** Adj-minus-Raw CAGR difference ranged `0.12 pp` to `1.29 pp` (`0.8583 pp` at centre).
- **Unread / Pending Inspection:** Lines 1-56 of `v2/results/phase2_baseline_report.md` (Table 1 and exact `score_grid` reasons) were truncated by terminal output cap and MUST be read in full first.

## 3. Immediate Actions for the New Antigravity Session

1. **Read lines 1-60 of `v2/results/phase2_baseline_report.md`** (and verify the two `v2/results/` SHA-256 hashes above) to complete **Gate 2** and inspect Criteria 2, 3, and 5 across all 27 variants.
2. **Close Track B (`r13`) cleanly:** Append the `r13` `FAIL` verdict + hashes to `ROADMAP.md`, commit `v2/results/` and `ROADMAP.md`, and push to `origin/v2-core-portfolio` (never `main`).
3. **Decide the `v3` risk/return trade-off (Owner Decision Required):**
   - Option A: Lower `target_vol` (e.g., `5%–6%`) without a resetting kill switch to target `Max DD <= 10%` (~5%–6% CAGR expectation).
   - Option B: Replace the blind 21-day cooldown timer with a state-based trend/regime gate (e.g., SPY > slow SMA) so the portfolio does not re-enter mid-crash.
   - Option C: Relax the `10%` Max-DD cap if ~8% CAGR is the priority.
4. **Anti-Overfitting Rule for `v3` (Track D `D6`):** Freeze `SPEC_v3.0.md` before writing code, keep free parameters to 2–3 max, and validate on an out-of-sample / second equity index or strict forward paper-trading holdout—never curve-fit to the seen 2008/2020/2022 SPY dates.

## 4. Project Step Tracker (S-3)

| Step | Status | Evidence |
|---|---|---|
| Phase 4A commit & push (`ec84c6d`) | DONE | SEEN |
| Phase 4B single frozen 27-variant run (`100 passed`, Tripwire `CLEAR`) | DONE (`FAIL`) | SEEN (lines 1-56 truncated) |
| **Gate 2 audit (read lines 1-60 of `phase2_baseline_report.md` + hash check)** | **NEXT** | Pending |
| Commit & push `v2/results/` + `r13` `ROADMAP.md` close-out | Pending Gate 2 | — |
| `SPEC_v3.0.md` hypothesis & out-of-sample validation design | After `r13` push | — |
