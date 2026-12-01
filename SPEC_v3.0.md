# Genesis v3.0 Specification (`SPEC_v3.0.md`)

> Educational analysis and research code only — not financial advice. A backtest is evidence, not proof, and nothing in this specification promises future profitability.

- **Status:** `FROZEN — OWNER APPROVED (2026-11-20)` (frozen prior to any `v3/` code or `EFA`/`IWM` inspection; `r14` SHA-256 audit record and `v2/` baseline preserved on Git tag `archive/v2-design`)
- **Date:** 2026-11-20
- **Branch:** `v3-design` (branched off frozen Track B close-out `v2-core-portfolio` at `f9ccbcb`; `v2/` archived at `archive/v2-design`)
- **Governance:** Track D `D6` (freeze spec before code), Workflow `A-7` (separate Architect / Executor / read-only Auditor; never run frozen backtests or audits under Teamwork/Orchestrator), Verdict Policy (`DEPLOY TO PAPER TRADING` / `REVISE` / `REJECT` + top 3 risks; `FAIL` is a valid result and is never patched or rescued).

---

## 0. Motivation, Thesis Framing & Explicit Prohibitions

### 0.1 Why v2 Failed & What v3 Changes
Genesis `v2` (`f9ccbcb`, `ROADMAP.md` `r13`) ended in **`FAIL / REJECT`**:
- `0/27` variants met `Max DD <= 10.00%` (best `13.68%`, centre `20.39%`, worst `31.24%`).
- The blind 21-day resetting kill switch **increased** worst drawdown (`20.39%` vs. `19.91%` without kill switch at `10%/40`) and cost `0.87 pp` CAGR in whipsaw.
- Pure vol-targeting (Diagnostic C1a) beat its matched equal-risk benchmark across all three sub-periods (`2002–2009`, `2010–2019`, `2020–2026`), delivering `15.15%` Max DD (`7.08%` CAGR) at `8%/40`.
- An audit of `v2/diagnostics.py` against Bailey & López de Prado (2014) further revealed that `v2`'s headline `DSR = 0.9994` was a statistical mirage caused by collapsed local-grid variance (`v_sr` 24.6x below pure sampling noise) and raw total returns (`r_f = 0`, where 100% `SHY` alone had raw Sharpe `1.2836`); fixing just the `1/(T-1)` floor and `SHY` excess returns dropped `v2` Centre `DSR(68)` to `0.6619`.

### 0.2 Pre-Registered v3 Thesis (`V3-DEC-17`)
Genesis `v3` tests a **risk-budgeting and drawdown-control sleeve** — pure long-only, unlevered volatility targeting on a single equity ETF with a `SHY` cash sleeve, **zero kill switch**, and **2 free parameters**:
- **Primary claim tested:** Inverse-volatility scaling (`w_t = min(1.0, target_vol / realized_vol_t)`) bounds long-horizon maximum drawdown within a realistic risk budget (`<= 18%` on `SPY`, `<= 20%` on unseen `EFA` and `IWM`) while matching or beating a fixed-weight equal-risk benchmark within `<= 1.00 pp` CAGR gap across execution stresses and unseen equity markets.
- **Explicit non-claim:** `v3` does **not** claim guaranteed statistically significant standalone Sharpe-ratio superiority over 100% buy-and-hold on every ETF. Cederburg, O'Doherty, Wang & Yan (2020) show that standalone US market vol-timing Sharpe lift (`+0.09`, `p = 0.30`) is statistically insignificant and concentrated in 1926–1936, and pure small-cap (`SMB`) vol-timing alpha is negative (`-0.76%`). This framing is locked *before* inspecting `EFA` or `IWM` and may not be retroactively changed.

### 0.3 Explicit Prohibitions
1. **No kill switch** (no drawdown pause timer, no resetting operational peak).
2. **No modifications to frozen `v2/`** — `v3/` is completely isolated (`V3-DEC-5`).
3. **No rolling MVO blending** between vol-managed and static sleeves (proven to destroy out-of-sample CER in Cederburg et al. 2020, Tables 5–7).
4. **No spanning regression alpha as a Gate 2 pass/fail criterion** (can pass even after a 30%+ Sharpe drop; Cederburg et al. 2020, Section 4.1).
5. **No parameter retuning after inspecting `EFA` or `IWM`** — one-shot sealed out-of-sample test only.
6. **No live capital, non-US broker, UCITS, or tax structuring** in `SPEC_v3.0.md` — deferred until after Gate 2 `PASS` (`V3-DEC-4`).
7. **No copyrighted third-party research PDFs/extracts** in the GitHub repository (personal research stays strictly outside the repo).

---

## 1. Owner Decision Register (`V3-DEC-1` – `V3-DEC-17`)

All decisions below were confirmed by the owner prior to drafting this specification (2026-11-20):

| ID | Topic | Confirmed Rule |
|---|---|---|
| `V3-DEC-1` | Risk/Return Budget (Q1) | Relax Max DD cap to `<= 18.0%` on `SPY` and `<= 20.0%` on unseen `EFA` and `IWM` at centre (`8% / 40`). |
| `V3-DEC-2` | Core Mechanism (Q2) | Pure volatility targeting only; remove kill switch completely (2 free parameters). |
| `V3-DEC-3` | OOS Anti-Overfitting (Q3) | Require BOTH (a) unseen cross-market ETF validation (`EFA`, `IWM`) with identical frozen parameters and (b) forward paper trading (`V3-DEC-15` / `DEC-19`) before live capital. |
| `V3-DEC-4` | Jurisdictional Scope (Q4) | US-ETF research & paper-trading spec first; defer non-US broker/UCITS/tax structuring until after Gate 2 `PASS`. |
| `V3-DEC-5` | Repo Isolation (Q5) | Build `v3/` cleanly isolated on `v3-design`; never import from or edit frozen `v2/`. |
| `V3-DEC-6` | Grid & Reading A (Q6) | 3×3 grid: `target_vol ∈ {6%, 8%, 10%}` × `N ∈ {20, 40, 60}` (9 variants/ETF). Sole shippable centre: **`8% / 40`**. |
| `V3-DEC-7` | Unseen ETF Suite (Q7) | Freeze `EFA` (MSCI EAFE international developed) and `IWM` (Russell 2000 US small-cap) alongside `SPY` and `SHY`. |
| `V3-DEC-8` | Gate 2 Scope (Q8, Q10) | **Criterion 1** (`Max DD <= 18%` SPY / `<= 20%` EFA & IWM) applies to **centre (`8% / 40`) + centre stress runs**; **Criterion 2** (`cagr_gap_pp <= 1.00 pp`) applies to **centre + `>= 7/9` plateau** on every ETF; **Criterion 5** (`6 bps` & `fill_delay=2`) applies to **centre** on every ETF. |
| `V3-DEC-9` | Execution & Costs (Q9) | Carry forward `v2` two-step daily accounting: `t+1` open fills, 5 pp rebalance buffer (`> 0.05 + 1e-12`), `3 bps`/side cost on both ETFs, `V0 = 1.0` before Day 1 entry cost. |
| `V3-DEC-10` | Data Window & Provenance (Q11) | Common window **`2002-08-01` to `2026-11-05`** (`6,106` trading days). Copy `v2/data/` `SPY`/`SHY` verbatim; fetch `EFA`/`IWM` via `v3/fetch_daily.py` (`yfinance`, truncated strictly at `2026-11-05`, optional local CSV override) with full SHA-256 verification in `v3/data/MANIFEST.json`. |
| `V3-DEC-11` | Code Hygiene Fixes (Q13) | Fix all 4 documented `v2` review limitations: (1) `solve_benchmark` endpoint `0.0`/`1.0` check before bisection, (2) reject `NaN`/`±inf` across all numeric inputs, (3) reject `cost_rate >= 1.0` (and `< 0`), (4) enforce exact 1-to-1 trailing date equality on `SHY`. |
| `V3-DEC-12` | Volatility Estimator (Q15) | Upgrade from demeaned `std(ddof=1)` to **zero-mean RMS** (`sqrt(mean(r²)) * sqrt(252)`), per Harvey et al. (2018, fn. 8) and Cederburg et al. (2020, Eq. 4). |
| `V3-DEC-13` | Corrected DSR / DIR (Q14) | Compute Sharpe & `DSR` strictly on **excess returns over `SHY`**; add **Deflated Information Ratio (`DIR`)** on active returns over matched benchmark; implement Appendix C `N_hat`, `1/(T-1)` variance floor + fixed priors `V_ann ∈ {0.10, 0.25, 0.50}`, and append-only `v3/TRIAL_LEDGER.json`. |
| `V3-DEC-14` | Informational Diagnostics (Q16) | Add Jobson-Korkie-Memmel `ΔSR`, DeMiguel `ΔCER` (`γ ∈ {2, 5, 10}`), leave-one-crisis-out (ex-2008/09, ex-2020), `% days capped at w=1.0`, realized/target vol ratio, 1%/5% monthly CVaR & Vol-of-Vol, monthly-rebalance ablation, `10 bps`/side crash-spread diagnostic, raw-SHY bound, and RMS-vs-std SPY bridge. |
| `V3-DEC-15` | Paper-Trading Stages (Q13) | Carry forward `DEC-19`: Stage 0 (20-day shadow run, `<= 1e-6` match + synthetic vol-spike & 5 pp buffer test), Stage 1 (63-day paper orders, `<= 3 bps` mean cost, stop if 20-fill rolling mean `> 6 bps`). |
| `V3-DEC-16` | Episode Rules (Carried) | Carry forward `DEC-2` (pre-sample true peak), `DEC-4` (fixed base-run benchmark during stress runs), `DEC-5` (`0.0001` DD match tolerance), `DEC-6` (truncated in-progress episode eligible), and `1e-9` episode-depth tie tripwire. |
| `V3-DEC-17` | Thesis Framing (Q17) | Lock risk-budgeting & drawdown-control thesis (Section 0.2) before any `v3/` implementation or `EFA`/`IWM` inspection. |

---

## 2. Exact Mathematical & Engineering Specification

### 2.1 Volatility Signal (`v3/vol_signal.py`)
Given chronological adjusted closing prices $C_0, C_1, \dots, C_M > 0$ for an equity ETF (`SPY`, `EFA`, or `IWM`):

1. **Simple daily return** (close-to-close, zero look-ahead):
   $$r_t = \frac{C_t}{C_{t-1}} - 1 \qquad (t \ge 1)$$
2. **Trailing $N$-day annualized zero-mean RMS realized volatility** (`V3-DEC-12`, using returns $r_{t-N+1}, \dots, r_t$ up to and including close $t$):
   $$\hat{\sigma}_t(N) = \sqrt{\frac{1}{N} \sum_{k=0}^{N-1} r_{t-k}^2} \times \sqrt{252}$$
   The first $N$ rows (index $0$ with no return plus indices $1 \dots N-1$) are `NaN`. Requires at least $N + 1$ close prices on or before the initial signal date (`2002-07-31` for `fill_delay=1`, `2002-07-30` for `fill_delay=2`).
3. **Target weights at close $t$** (long-only, unlevered):
   $$w_t^{\text{eq}} = \begin{cases} 1.0 & \text{if } \hat{\sigma}_t(N) = 0 \\ \min\!\left(1.0,\; \dfrac{\sigma_{\text{target}}}{\hat{\sigma}_t(N)}\right) & \text{if } \hat{\sigma}_t(N) > 0 \end{cases}, \qquad w_t^{\text{SHY}} = 1.0 - w_t^{\text{eq}}$$
4. **Input validation guards (`V3-DEC-11`):** Raise `ValueError` if `window < 2`, `target_vol <= 0`, `annualization_factor <= 0`, any scalar parameter is `NaN`/`±inf`/bool, `close_series` is empty, or any close is `NaN`, non-finite, or `<= 0`.

### 2.2 Parameter Grid & Reading A (`v3/scorer.py`)
- **Free parameters (2):**
  - `target_vol ∈ (0.06, 0.08, 0.10)`
  - `N ∈ (20, 40, 60)`
- **Total base variants per ETF:** `9` (`3 × 3`).
- **Reading A (`V3-DEC-6`):** Centre variant **`(target_vol = 0.08, N = 40)`** is pre-designated as the **sole shippable candidate**. Neighbouring cells test parameter-plateau robustness only and can never be substituted if the centre fails.

### 2.3 Daily Portfolio Accounting Engine (`v3/portfolio_engine.py`)
Preserves exact `v2` two-step daily accounting without any kill-switch policy:

1. **Signal vs. overnight date separation:** For each trading day `d_idx` from `first_trade_idx` (`2002-08-01`) through end of sample (`2026-11-05`):
   - `prev_date = dates[d_idx - 1]` (always drives overnight drift `open_d / close_{d-1}`).
   - `signal_date = dates[d_idx - fill_delay]` (`fill_delay = 1` for base/cost stress; `fill_delay = 2` for late-fill stress).
   - `target_w_eq = target_eq_weights.loc[signal_date]`, `target_w_shy = 1.0 - target_w_eq`.
2. **Day 1 initial entry (`step_idx == 0`, `DEC-3`/`DEC-7`):**
   - `open_pre_equity = V_0 = 1.0`, `drifted_open_eq_weight = NaN`, `traded = True`.
   - `traded_notional = 1.0 * V_0` (buys `w_1` equity + `(1 - w_1)` `SHY`, one side each).
   - `trade_cost = cost_rate * traded_notional`; `open_post_equity = V_0 - trade_cost`.
   - Sleeve values at post-trade open: `eq_open_post = open_post_equity * target_w_eq`, `shy_open_post = open_post_equity * target_w_shy`.
3. **Subsequent days (`step_idx >= 1`):**
   - **Step 1 (Overnight):**
     `eq_open_pre = prev_close_eq_val * (eq_open_curr / eq_close_prev)`
     `shy_open_pre = prev_close_shy_val * (shy_open_curr / shy_close_prev)`
     `open_pre_equity = eq_open_pre + shy_open_pre`
     `drifted_open_eq_weight = eq_open_pre / open_pre_equity`
   - **Step 2 (Open rebalance check & cost deduction):**
     Let `weight_diff = abs(target_w_eq - drifted_open_eq_weight)`.
     - If `weight_diff > rebalance_buffer + 1e-12` (default `rebalance_buffer = 0.05`):
       `traded = True`, `traded_notional = 2.0 * weight_diff * open_pre_equity`, `trade_cost = cost_rate * traded_notional`, `open_post_equity = open_pre_equity - trade_cost`, `open_post_w_eq = target_w_eq`, `open_post_w_shy = target_w_shy`.
     - Else:
       `traded = False`, `traded_notional = 0.0`, `trade_cost = 0.0`, `open_post_equity = open_pre_equity`, `open_post_w_eq = drifted_open_eq_weight`, `open_post_w_shy = 1.0 - drifted_open_eq_weight`.
   - **Step 3 (Intraday open-to-close):**
     `close_eq_val = (open_post_equity * open_post_w_eq) * (eq_close_curr / eq_open_curr)`
     `close_shy_val = (open_post_equity * open_post_w_shy) * (shy_close_curr / shy_open_curr)`
     `close_equity = close_eq_val + close_shy_val`
4. **Ledger Schema (15 columns, indexed by `date`):**
   `['signal_date', 'target_eq_weight', 'open_pre_equity', 'drifted_open_eq_weight', 'traded', 'traded_notional', 'trade_cost', 'open_post_equity', 'open_post_eq_weight', 'open_post_shy_weight', 'close_eq_val', 'close_shy_val', 'close_equity', 'close_eq_weight', 'close_shy_weight']` indexed by `date`.
5. **Input Guards (`V3-DEC-11`):**
   - Reject `NaN`/`±inf`/bool on `rebalance_buffer`, `cost_rate`, `initial_equity`, and all price/weight values.
   - Enforce `0.0 <= rebalance_buffer <= 1.0`, `0.0 <= cost_rate < 1.0`, `initial_equity > 0.0`, `fill_delay in (1, 2)`.
   - Enforce strictly increasing dates and **exact full-length equality** between equity ETF dates and `SHY` dates over `[first_trade_idx - fill_delay, end]` (trailing extra `SHY` dates raise `ValueError`).

### 2.4 Matched Equal-Risk Benchmark (`v3/benchmark.py`)
- Fixed equity weight $w \in [0, 1]$, `SHY` weight $1 - w$, two-step daily accounting matching `v3/portfolio_engine.py`, `cost_rate = 0.0003`, `V_0 = 1.0`.
- Rebalances on Day 1 (cost `c * 1.0 * V_0`, no double charge if Day 1 is month-start) and on the open of the first trading day of each new calendar month (`curr_date[:7] != prev_date[:7]`), zero buffer (`cost = 2 * c * |w - drifted_w| * open_pre_equity`).
- **Bisection Solver (`solve_benchmark`, `V3-DEC-11`):**
  1. Validate finite inputs: `0.0 <= target_max_dd < 1.0`, `0.0 <= cost_rate < 1.0`, `tol > 0.0` (default `0.0001`), `max_iter >= 1` (default `100`), exact date alignment (no extra trailing `SHY` dates).
  2. Evaluate endpoints `dd_0 = DD(w = 0.0)` and `dd_1 = DD(w = 1.0)`. Verify monotonicity `dd_0 <= dd_1 + 1e-12` and bracket `dd_0 - 1e-12 <= target_max_dd <= dd_1 + 1e-12`.
  3. **Endpoint short-circuit (fixes `v2` review finding #1):** If `abs(dd_0 - target_max_dd) <= tol`, return `w = 0.0` (`iterations = 0`); else if `abs(dd_1 - target_max_dd) <= tol`, return `w = 1.0` (`iterations = 0`).
  4. Otherwise bisect `w ∈ [0, 1]` up to `max_iter` iterations verifying monotonicity at every midpoint until `|dd_mid - target_max_dd| <= tol`.
- **`DEC-4` stress benchmark rule:** Each base variant solves its own matched weight $w^*$. For centre stress runs (`late_fill`, `doubled_cost`, and informational `10 bps`), the benchmark stays **fixed** at the base-run $w^*$ and `cost_rate = 0.0003`.

### 2.5 Core Metrics (`v3/metrics.py`)
- `cagr = (close_equity[-1] / V_0) ** (252.0 / T) - 1.0`
- `max_dd = max_t ((P_t - V_t) / P_t)` where `P_t = max(V_0, cummax(V_t))` (never-reset).
- `cagr_gap_pp = (bench_cagr - strat_cagr) * 100.0` (negative = strategy outperforms benchmark; `<= 1.00 pp` passes).
- **Daily net returns:** `r_p[0] = V[0]/V_0 - 1`, `r_p[t] = V[t]/V[t-1] - 1`.
- **Excess returns over `SHY` (`V3-DEC-13`):**
  `r_shy[t] = SHY_close[t] / SHY_close[t-1] - 1` (aligned to trading dates `t = 0..T-1`, using `2002-07-31` close for Day 1 `2002-08-01`).
  `r_ex[t] = r_p[t] - r_shy[t]`.
  All reported Sharpe ratios in `v3` use **excess returns over `SHY`**: `SR_ann = (mean(r_ex) / std(r_ex, ddof=1)) * sqrt(252)` (raw 0%-rf Sharpe may be printed only in a clearly labeled bridge column for `v2` comparison).
- **Active returns over matched benchmark:** `r_act[t] = r_p[t] - r_bench[t]`; `IR_ann = (mean(r_act) / std(r_act, ddof=1)) * sqrt(252)`.

---

## 3. Data Governance & Sealed Out-of-Sample Protocol (`v3/data/`)

### 3.1 Frozen Dataset Universe (`V3-DEC-7`, `V3-DEC-10`)
- **Tickers:** `SPY` (seen US large-cap), `SHY` (cash sleeve, 1–3y Treasury), `EFA` (unseen MSCI EAFE developed international), `IWM` (unseen Russell 2000 US small-cap).
- **Common active trading window:** **`2002-08-01` to `2026-11-05`** (`T = 6,106` trading days).
- **Warm-up requirement:** Each equity ETF must have `>= 62` trading days strictly before `2002-08-01` (supporting `N = 60` + `fill_delay = 2` on `2002-07-30`). All three ETFs meet this (`SPY` inception 1993-01, `IWM` inception 2000-05, `EFA` inception 2001-08).
- **Files per ticker:** `<ticker>_daily_raw.csv` (unadjusted OHLCV + dividends/splits) and `<ticker>_daily_adj.csv` (total-return adjusted OHLCV: `date,open,high,low,close,volume`).
- **Provenance & Lock:**
  - `spy_daily_{raw,adj}.csv` and `shy_daily_{raw,adj}.csv` are copied byte-for-byte from `v2/data/` and verified against their frozen SHA-256 digests (`e7a1e8de...` manifest hashes).
  - `efa_daily_{raw,adj}.csv` and `iwm_daily_{raw,adj}.csv` are ingested from user-uploaded vendor CSVs (or fetched deterministically via `yfinance` pinned to `v2/requirements.txt` if not uploaded), truncated strictly at `last_date = 2026-11-05`.
  - Pre-freeze integrity checks (`v3/generate_integrity_report.py`, run **without** computing strategy returns): exact 1-to-1 date alignment of `SPY`, `SHY`, `EFA`, `IWM` over `2002-07-30..2026-11-05`; zero `NaN`/non-positive prices; adjusted-open consistency `|adj_open - raw_open * (adj_close / raw_close)| <= tol`; write `v3/data/MANIFEST.json` with SHA-256 digests.

### 3.2 Sealed One-Shot OOS Rules (Bailey & López de Prado 2014, pp. 96–97)
1. **Zero real-data reads in unit tests:** All `v3/tests/` use synthetic in-memory DataFrames only.
2. **Zero peaking at `EFA` / `IWM`:** Neither `EFA` nor `IWM` strategy metrics may be computed before Gate 1A (`pytest` + `ponytail-review`) and Gate 1B (manifest/hash integrity check) both pass.
3. **One-shot Gate 2 run:** `v3/run_grid.py` runs **once** on the frozen manifest, producing `v3/results/v3_grid_metrics.json`, `v3/results/v3_baseline_report.md`, and appending the run record to `v3/TRIAL_LEDGER.json`.
4. **Burn rule:** Once `EFA` and `IWM` are evaluated in Gate 2, they become permanently in-sample for any future `v4` work and may never be recycled as unseen OOS data.

---

## 4. Binding Gate 2 Pass/Fail Criteria (`v3/scorer.py`, `V3-DEC-8`)

Let `SCORER_EPS = 1e-12` on all `<=` comparisons. For each ETF $e \in \{\text{SPY}, \text{EFA}, \text{IWM}\}$:

| Criterion | Scope | Threshold | Pass Rule |
|---|---|---|---|
| **Criterion 1** (Max DD) | Centre `(8%, 40)` base run | `SPY <= 0.18`; `EFA <= 0.20`; `IWM <= 0.20` | `centre_max_dd <= limit[e] + 1e-12` |
| **Criterion 2a** (Centre Gap) | Centre `(8%, 40)` base run | `cagr_gap_pp <= 1.00 pp` | `centre_cagr_gap_pp <= 1.0 + 1e-12` |
| **Criterion 2b** (Plateau) | All 9 variants in 3×3 grid | `>= 7 / 9` variants pass `cagr_gap_pp <= 1.00 pp` | `n_c2_pass >= 7` |
| **Criterion 5a** (Late Fill) | Centre `(8%, 40)`, `fill_delay=2`, `3 bps` | Same C1 & C2a limits (DEC-4 fixed bench) | `lf_max_dd <= limit[e] + 1e-12` AND `lf_gap_pp <= 1.0 + 1e-12` |
| **Criterion 5b** (2× Cost) | Centre `(8%, 40)`, `fill_delay=1`, `6 bps` | Same C1 & C2a limits (DEC-4 fixed bench) | `dc_max_dd <= limit[e] + 1e-12` AND `dc_gap_pp <= 1.0 + 1e-12` |
| **Tie Tripwire** | Top-3 drawdown episodes per ETF | `min_adjacent_depth_diff > 1e-9` | `CLEAR` on all 3 ETFs |

**Global Gate 2 Verdict (`V3-C7`):**
- **`PASS` (`DEPLOY TO PAPER TRADING` — Stage 0 shadow run first):** Iff **every** row in the table above passes on **all three** ETFs (`SPY`, `EFA`, `IWM`).
- **`FAIL` (`REJECT` — do not ship, no paper trading):** If *any* criterion fails on *any* ETF. Report exact failure reasons + top 3 risks; do not alter thresholds or substitute grid neighbours.

---

## 5. Mandatory Informational Diagnostics (`v3/diagnostics.py`, `V3-DEC-13`, `V3-DEC-14`)

> All diagnostics below are **strictly informational** — they illuminate failure modes and overfitting risk, and **cannot rescue a `FAIL`** from Section 4.

### 5.1 Diagnostic V3-D1: Corrected Deflated Sharpe (`DSR`) & Deflated Information Ratio (`DIR`)
Implements Bailey & López de Prado (2014) Eq. (1)–(2) and Appendix C exact equations:
- **Inputs:** Non-annualized daily `SR_hat` on **excess returns over `SHY`** (`r_p - r_SHY`) for `DSR`, and non-annualized daily `IR_hat` on **active returns over matched benchmark** (`r_p - r_bench`) for `DIR`; population skewness `gamma_3` and non-excess kurtosis `gamma_4` (Normal = `3`, `ddof=0`); exact `sqrt(T - 1)` numerator.
- **Implied independent trials (`Appendix C`, Eqs. C-2 & C-3):** From the $M \times M$ daily excess-return (and active-return) correlation matrix across logged variants (asserting $T \ge \frac{1}{2}M(M-1)$), compute average off-diagonal correlation $\hat{\rho}$ and $\hat{N} = \hat{\rho} + (1 - \hat{\rho})M$. Guard: raise on `v_sr <= 0.0`; accept continuous `n_eff: float`; emit single-trial `PSR` fallback warning if `n_eff <= 2.0`.
- **Cumulative Trial Ledger (`v3/TRIAL_LEDGER.json`, Endnote 1):** Append-only ledger seeded with Genesis `v1` (`spy_mean_reversion_bot`, disclosed as overlapping-sample caveat + sensitivity row) and `v2` (`68` logged runs across `27` base + `9` C1a + `3` C1b + `2` stress + `27` C3), then appending `v3`'s `27` base grid runs (`9` per ETF) + stress/ablation runs. Report `DSR` and `DIR` at:
  - `M_v3_single = 9` (and implied `N_hat`)
  - `M_v3_all = 27` (3 ETFs × 9)
  - `M_cum_SPY = 77` (`v2: 68` + `v3 SPY: 9`)
  - `M_cum_all = 95` (`v2: 68` + `v3 all: 27`)
- **Three-Tier Variance Reporting (eliminates `v2` variance collapse):**
  1. Empirical cross-variant variance across distinct strategy runs (explicitly flagging if `< 1/(T-1)`).
  2. **Pure-noise sampling floor:** `V_daily = max(V_emp, 1.0 / (T - 1))` (`V_ann,floor = 252 / 6105 = 0.04128`).
  3. **External strategy-class prior table:** `V_ann ∈ {0.10, 0.25, 0.50}` (de-annualized as `V_daily = V_ann / 252`).

### 5.2 Diagnostic V3-D2: Direct Sharpe & Mean-Variance Utility Tests (Cederburg et al. 2020)
Evaluated for centre (`8% / 40`) on each ETF against **two** benchmarks: (a) 100% Buy-and-Hold ETF, and (b) static matched equal-risk ETF+`SHY` benchmark:
- **Jobson–Korkie (1981) / Memmel (2003) two-sided `ΔSR` test** (`z`-stat and `p`-value on daily excess returns over `SHY`).
- **Certainty-Equivalent Return difference `ΔCER`** (DeMiguel et al. 2009) at risk aversions `γ ∈ {2, 5, 10}`: $\text{CER} = \hat{\mu}_{\text{ex,ann}} - \frac{\gamma}{2}\hat{\sigma}_{\text{ex,ann}}^2$.
- Spanning regression `α` is explicitly **excluded** from pass/fail scoring; if logged at all, must be accompanied by Cederburg fn. 4 return-timing vs. vol-clustering decomposition and reverse spanning `α`.

### 5.3 Diagnostic V3-D3: Crisis Attribution, Leave-One-Crisis-Out & Sub-Periods
- **Sub-period rebased slices** (Method A rebasing from prior close equity): `2002-08-01..2009-12-31`, `2010-01-01..2019-12-31`, `2020-01-01..2026-11-05` for strategy vs. matched benchmark on each ETF.
- **Leave-one-crisis-out checks** on each ETF (recomputing excess CAGR, excess Sharpe, `ΔSR`, and `ΔCER` after excising daily returns in):
  - Ex-GFC: `2008-01-01..2009-06-30`
  - Ex-COVID: `2020-02-01..2020-05-31`
- **Top-3 drawdown episodes per ETF** (`DEC-2` pre-sample true peak, `DEC-6` truncated eligible, `1e-9` adjacent depth tie tripwire).

### 5.4 Diagnostic V3-D4: Exposure, Cap Binding, Tail Risk & Vol Stability (Harvey et al. 2018)
For every variant (and highlighted for centre on `SPY`, `EFA`, `IWM`):
- `% of trading days capped at w_t = 1.0`, weight quantiles (`P10`, `P50`, `P90`, mean), and `realized_vol / target_vol` ratio.
- Rolling 21-trading-day **1% and 5% Mean Shortfall (CVaR)** and **95% and 99% Mean Exceedance** (matching Harvey et al. Exhibit 5/8) for strategy vs. 100% Buy-and-Hold and matched benchmark.
- **Vol-of-Vol** (annualized std of rolling 21-day realized vol) and annualized two-sided turnover.

### 5.5 Diagnostic V3-D5: Execution, Rebalancing & Cash-Sleeve Ablations
Run at centre `(8%, 40)` on each ETF:
1. **Monthly-rebalance baseline ablation:** Compute zero-mean RMS vol at the last trading day of each month and rebalance at the open of the next month's first trading day (zero buffer, `3 bps`/side). Compares directly against daily + `5 pp` buffer net of costs.
2. **Crash-spread stress diagnostic (`10 bps`/side):** Centre run with `cost_rate = 0.0010` against `DEC-4` fixed benchmark (Moreira & Muir Table IV high-VIX spread check, especially relevant for `EFA`/`IWM`).
3. **Raw-vs-Adjusted `SHY` cash-leg bound:** Re-runs centre using raw unadjusted `SHY` (zero-dividend lower bound), reporting `adj_cagr - raw_cagr` in pp.
4. **`v2` Bridge (`SPY` only):** Single comparison row showing zero-mean RMS `(8%, 40)` vs. demeaned `std(ddof=1)` `(8%, 40)` (v2 Diagnostic C1a `15.15%` Max DD, `7.08%` CAGR) so the exact impact of `V3-DEC-12` is transparent.

---

## 6. Paper-Trading & Promotion Gates (`V3-DEC-15` / `DEC-19` Carried Forward)

Paper trading starts **only** if Gate 2 returns **`PASS`** on all three ETFs. Numbers below are fixed before any result exists:

- **Stage 0 — Shadow Run (`>= 20` trading days, zero orders):**
  - Each trading day, live decision code produces target weights from that day's data and compares against an independent recompute by `v3/portfolio_engine.py` on identical data; **gate:** `|w_live - w_engine| <= 1e-6` every day.
  - Synthetic injection tests run before Stage 1: (a) a synthetic volatility spike verifying immediate next-open de-risking to exact `target_vol / rms_vol`, and (b) a synthetic drift sequence bracketing `0.05` (`0.0499` holds, `0.0501` rebalances).
  - Any mismatch halts Stage 0, requires root-cause fix, and resets the 20-day counter to 0.
- **Stage 1 — Paper Orders (`3 months` / `63` trading days):**
  - Same decision path; **gates:** every order matches target within documented whole/fractional share rounding; zero missed trading days and zero unhandled errors; mean realized fill cost against assumed open price `<= 3 bps`/side over the stage; immediate stop and review if 20-fill rolling mean exceeds `6 bps`/side.
  - Failed Stage 1 stops immediately and is never rerun with loosened gates.
- **Live Capital:** Blocked until Stage 0 `PASS` + Stage 1 `PASS` + non-US broker/UCITS/tax structuring check + explicit owner sign-off. No automatic promotion.

---

## 7. Isolated `v3/` Architecture, Verification & Audit Workflow (`A-7`)

```text
Genesis/
├── SPEC_v3.0.md                  # Frozen specification (SHA-256 recorded before code)
└── v3/                           # Strictly isolated from frozen v2/
    ├── requirements.txt          # Pinned deps matching v2/requirements.txt
    ├── TRIAL_LEDGER.json         # Append-only v1/v2/v3 trial ledger
    ├── data/
    │   ├── MANIFEST.json         # SHA-256 locks for SPY, SHY, EFA, IWM
    │   └── *_daily_{raw,adj}.csv
    ├── fetch_daily.py            # Deterministic ingestion / CSV normalizer
    ├── generate_integrity_report.py
    ├── data_loader.py            # Multi-ETF SHA-256 & strict date alignment
    ├── vol_signal.py             # Zero-mean RMS vol & unlevered weights
    ├── portfolio_engine.py       # Two-step daily engine + strict V3-DEC-11 guards
    ├── benchmark.py              # Monthly equal-risk benchmark + fixed bisection
    ├── metrics.py                # CAGR, MaxDD, excess-over-SHY SR, active IR, CVaR
    ├── episodes.py               # Top-3 episodes (DEC-2/DEC-6) + 1e-9 tripwire
    ├── scorer.py                 # 3x3 multi-ETF Gate 2 scorer (Section 4)
    ├── diagnostics.py            # V3-D1 through V3-D5
    ├── run_grid.py               # Single-shot frozen runner + report generator
    ├── results/                  # Created ONLY during Gate 2 frozen run
    └── tests/                    # 100% synthetic unit & mutation tests
```

### Mandatory Execution Gates
1. **Spec Freeze:** Owner approves `SPEC_v3.0.md` and commits it to `v3-design` with its SHA-256 recorded in `ROADMAP.md` (`r14`).
2. **Gate 1A (Code & Tests):** Build `v3/` modules + synthetic `v3/tests/`; verify all tests pass via `python -B -m pytest -q -p no:cacheprovider v3/tests`; run **`ponytail-review`** across all `v3/` files and resolve every finding before touching real data.
3. **Gate 1B (Data Integrity):** Copy `SPY`/`SHY` from `v2/data/`, ingest `EFA`/`IWM`, run `v3/generate_integrity_report.py`, lock `v3/data/MANIFEST.json`, and commit code + manifest hashes before running `v3/run_grid.py`.
4. **Gate 2 (Single Frozen Run & Read-Only Audit):** Execute `v3/run_grid.py` **once** (never under Teamwork/Orchestrator), verify output hashes, audit full report against Section 4 criteria, record verdict (`DEPLOY TO PAPER TRADING` / `REVISE` / `REJECT` + top 3 risks) in `ROADMAP.md`, and push to `origin/v3-design`.

---

## 8. Pre-Registered Top 3 Structural Risks

1. **Low-Volatility Grinding Bear Markets:** Pure vol-targeting maintains high equity exposure during slow, orderly drawdowns (e.g., 1957–1987 US equities, Harvey et al. Exhibit 7) where volatility never spikes enough to de-risk.
2. **Small-Cap & Unhedged FX Out-of-Sample Drag:** Pure size (`SMB`) showed negative vol-timing alpha in Moreira & Muir (2017) and Cederburg et al. (2020), creating an expected headwind on `IWM`; `EFA` is USD-unhedged and currency volatility lacks the equity leverage effect (Harvey et al. Exhibit 15).
3. **Short-Treasury (`SHY`) Duration Risk & Overnight Gap Shocks:** At `6%–8%` target vol, `40%–70%` of capital sits in `SHY` (1–3y Treasuries, not risk-free T-bills), which can lose money alongside equities during rate-hike shocks (e.g., 2022); instantaneous gap crashes out of calm regimes (e.g., Feb–Mar 2020) occur before any trailing daily estimator can react.
