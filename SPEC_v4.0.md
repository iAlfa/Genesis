# Genesis v4.0 Specification (`SPEC_v4.0.md`)

> Educational analysis and research code only — not financial advice. A backtest is evidence, not proof, and nothing in this specification promises future profitability.

- **Status:** `FROZEN — OWNER APPROVED (2026-11-29)` (frozen prior to any `v4/` code or `TLT`/`GLD`/`DBC`/`BIL`/`LQD`/`VNQ`/`EEM` data download/inspection; SHA-256 recorded in `ROADMAP.md` `r17`)
- **Date:** 2026-11-29 (Manila)
- **Branch:** `v4-design` (branched off `origin/main` at `4cba6c8`, leaving `v2/`, `v3/`, `SPEC_v3.0.md`, and active Stage 0 `v3/shadow/shadow_journal.json` completely untouched)
- **Governance:** Track D `D6` (freeze spec before code), Workflow `A-7` (separate Architect / Executor / read-only Auditor; never run frozen backtests or audits under Teamwork/Orchestrator), Verdict Policy (`DEPLOY TO PAPER TRADING` / `REVISE` / `REJECT` + top 3 risks; `FAIL` is a valid result and is never patched or rescued), Standing Rules `S-1` / `D2` / `E5`.

---

## 0. Motivation, Thesis Framing & Explicit Prohibitions

### 0.1 Why v4 Exists Alongside v3
Genesis `v3` (`SPEC_v3.0.md`, `5f6f7938...`) passed Gate 2 across `SPY` (`14.38%` DD), `EFA` (`18.45%` DD), and `IWM` (`16.91%` DD) and is currently executing its 20-day Stage 0 shadow run (`v3/shadow/shadow_journal.json`). However, `v3`'s Gate 2 audit (`ROADMAP.md` `r15`) exposed two concrete structural vulnerabilities of single-equity vol-targeting with a `SHY` cash sleeve:
1. **Inflation / rate-hike shocks (`2021–2023`):** `v3`'s worst 24-year drawdown on both unseen OOS ETFs occurred in `2021–2023` (`EFA 18.45%`, `IWM 16.91%`, `SPY 13.84%`) when `SHY` (1–3y Treasuries) lost `-5.71%` alongside a moderate-vol equity bear market.
2. **Single-asset equity-only exposure:** `v3` cannot profit from non-equity macro trends (commodities, gold, or sovereign duration rallies) and remains structurally correlated to global equities.

### 0.2 Pre-Registered v4 Thesis (`V4-DEC-1`, `V4-DEC-12`)
Genesis `v4` tests an **uncorrelated multi-asset macro trend & drawdown-control sleeve** — long-only, unlevered, monthly rebalanced excess-over-T-bill (`BIL`) absolute trend combined with un-renormalized inverse-volatility risk parity, with **strictly 2 free parameters (`L`, `N`)**:
- **Primary claim tested:** Applying binary excess-over-`BIL` time-series momentum (`R_L(asset) > R_L(BIL)`) with un-renormalized `N`-day zero-mean RMS inverse-volatility weights (routing failed-asset weight directly into `BIL`) on a non-equity macro core (`TLT` + `GLD` + `DBC` + `BIL`) and an unseen cross-asset OOS basket (`LQD` + `VNQ` + `EEM` + `BIL`):
  1. Bounds never-reset maximum drawdown within basket-calibrated risk budgets (`<= 18.0%` Primary, `<= 25.0%` OOS) across base and execution-stress runs (`10 bps`, `fill_delay = 2`);
  2. Stays within `<= 1.00 pp` CAGR gap of a matched-DD unmasked monthly inverse-vol + `BIL` benchmark at the pre-designated Reading A centre (`189d / 40d`) and across a `>= 7/9` parameter plateau; and
  3. Delivers genuine diversification against `v3` (`corr(v4_primary_centre, v3_SPY_centre) <= 0.30` over `2008-06-02..2026-11-05`).
- **Explicit non-claim:** `v4` does **not** claim guaranteed standalone Sharpe-ratio superiority over US equities in disinflationary bull markets, nor statistically significant single-series TSMOM alpha against the Huang, Li, Wang & Zhou (2020) positive-drift null on every asset. This framing is locked *before* inspecting any `v4` asset data and may not be retroactively changed.
- **Research basis (`D2` source labeling):**
  - Moskowitz, Ooi & Pedersen (2012, *JFE* 104(2): 228–250) — `peer-reviewed`, `abstract/excerpts only`.
  - Hurst, Ooi & Pedersen (2017, *JPM* 44(1): 15–29) — `peer-reviewed`, `abstract/excerpts only`.
  - Babu et al. (2020, *JOIM* 18(1): 52–68) & Baltas & Kosowski (2020) — `peer-reviewed`, `abstract/excerpts only`.
  - Huang, Li, Wang & Zhou (2020, *JFE* 135(3): 774–794, *"Time series momentum: Is it there?"*) — `peer-reviewed`, `abstract/excerpts only` (primary skeptic benchmark; explicitly tested in Diagnostic `V4-D6`).

### 0.3 Explicit Prohibitions & Boundaries
- **Always:**
  - Validate every numeric/date/schema input fail-closed (reject `NaN`, `±inf`, `bool`, non-positive prices, non-monotone dates, degenerate zero-vol windows, and SHA-256 manifest mismatches).
  - Run all synthetic unit, invariant, causal-prefix, and mutation tests before touching real data.
  - Preserve full isolation from `v2/` and `v3/` (`zero imports` from `v2` or `v3`).
- **Ask First:**
  - Any modification to `SPEC_v4.0.md` after freeze (requires a new spec version `SPEC_v4.1.md`, never editing a frozen spec).
  - Adding new third-party dependencies beyond pinned `v4/requirements.txt`.
  - Modifying CI workflows or merging into `main`.
- **Never:**
  - Touch, edit, or import from `v2/`, `v3/`, `SPEC_v3.0.md`, `v3/shadow/shadow_journal.json`, or `.github/workflows/v3_stage0_shadow.yml`.
  - Push directly to `main` or force-push (`E5`).
  - Peek at `TLT`/`GLD`/`DBC`/`BIL`/`LQD`/`VNQ`/`EEM` strategy metrics prior to Gate 1A + Gate 1B `PASS`.
  - Renormalize active weights when assets fail trend (failed-asset weight MUST go to `BIL`).
  - Add a kill switch, rolling MVO covariance optimizer, spanning-regression pass/fail rule, or parameter retuning after inspecting results.
  - Commit secrets, API keys, or copyrighted third-party PDFs.

---

## 1. Owner Decision Register (`V4-DEC-1` – `V4-DEC-13`)

All decisions below were confirmed during the structured `/grill-me` design interview (2026-11-28/29) prior to drafting this specification:

| ID | Topic | Confirmed Rule |
|---|---|---|
| `V4-DEC-1` | Strategic Role (Q1) | Build an **uncorrelated second sleeve** to diversify alongside `v3` (targeting `v3`'s 2022 inflation-shock and slow-bear weakness). |
| `V4-DEC-2` | Architecture (Q2) | **Pure Multi-Asset Absolute Trend + Inverse-Vol Risk Parity** (2 free parameters: `L`, `N`). Drop Option 2 (Boyd `SPY/AGG/GLD`); defer Option 1 (turning points). |
| `V4-DEC-3` | Primary Risky Basket (Q3) | Pure 3-asset non-equity macro core: **`TLT` + `GLD` + `DBC`** (zero equity overlap with `v3`). |
| `V4-DEC-4` | Cash Sleeve & Window (Q4) | **`BIL` cash sleeve** + excess-return trend (`R_L(asset) > R_L(BIL)`). Main common window: **`2008-06-02` to `2026-11-05`** (`T = 4,638` trading days, zero synthetic splicing). Plus pre-registered **`SHY`-sleeve diagnostic from `2007-03-01`** to audit the pre-Lehman window. |
| `V4-DEC-5` | Unseen OOS Validation (Q5) | Require Gate 2 **`PASS` on BOTH** Primary (`TLT + GLD + DBC + BIL`) **AND** distinct unseen OOS basket (**`LQD + VNQ + EEM + BIL`**) using identical frozen parameters; permanently burn `LQD`/`VNQ`/`EEM` in `v4/TRIAL_LEDGER.json`; plus forward `DEC-19` Stage 0/1 proof. |
| `V4-DEC-6` | Weighting & Cash Routing (Q6) | **Un-renormalized Inverse-Vol Risk Parity masked to `BIL`:** compute baseline $\tilde{w}_i = (1/\hat{\sigma}_i)/\sum_j(1/\hat{\sigma}_j)$ across all 3 risky assets, apply $w_i = s_i \tilde{w}_i$ ($s_i \in \{0, 1\}$), route failed weight directly to `BIL` ($w_{\text{BIL}} = 1 - \sum w_i$). |
| `V4-DEC-7` | Rebalance Cadence (Q7) | **Monthly rebalancing** (signal at month-end close, trade at next month's first open, zero buffer), plus pre-registered **4-offset rebalance-timing-luck diagnostic** (trading days 1 / 6 / 11 / 16 of each month). |
| `V4-DEC-8` | Grid & Reading A (Q8) | **3×3 grid:** `L ∈ {126, 189, 252}` trading days (6m / 9m / 12m) × `N ∈ {20, 40, 60}` zero-mean RMS vol days. Sole shippable Reading A centre: **`(189d / 40d)`**. |
| `V4-DEC-9` | Matched-DD Benchmark (Q9) | **Binding benchmark:** Scaled unmasked monthly inverse-vol + `BIL` ($\alpha \tilde{w}_i(t) + (1-\alpha)\,\text{BIL}$, bisected $\alpha \in [0, 1]$ matching `v4` Max DD within `0.01 pp`, fixed at base $\alpha^*$ during stress runs per `DEC-4`). Report static `1/3` matched-DD and `100%` equal-weight as informational diagnostics. |
| `V4-DEC-10` | Costs, Stress & Frictions (Q10) | Multi-asset traded notional $\sum_{k \in \text{assets}\cup\{\text{BIL}\}} |w_k^{\text{target}} - w_k^{\text{drifted}}|\cdot V_{\text{open,pre}}$. **`5 bps`/side base**, **`10 bps`/side (2×)** and **`fill_delay = 2`** (2nd trading day open) binding centre stresses, **`20 bps`/side** crash diagnostic. Defer PH tax/broker/UCITS, whole-share rounding, and `DBC` → `PDBC`/UCITS live-vehicle substitution (K-1 / IRS Sec. 1446(f)) to post-Gate-2 (`V3-DEC-4`). |
| `V4-DEC-11` | Gate 2 Max DD & Plateau (Q11) | Basket-calibrated Max DD cap: **`<= 18.0%`** Primary (`TLT/GLD/DBC/BIL`), **`<= 25.0%`** OOS (`LQD/VNQ/EEM/BIL`) at centre + `10 bps` + `fill_delay = 2` stresses (pre-registered for pro-cyclical `LQD/VNQ/EEM` intra-month liquidity shocks; `<= 20%` also printed). **Both baskets:** `cagr_gap_pp <= 1.00 pp` (centre + `>= 7/9` plateau + centre stresses) and `1e-9` episode tie tripwire `CLEAR`. |
| `V4-DEC-12` | Diversification Gate, Thesis & Ledger (Q12) | **Binding Criterion 3:** `corr(v4_primary_centre, v3_SPY_centre) <= 0.30` (`2008-06-02..2026-11-05`, using verbatim SHA-256-copied `SPY`/`SHY` CSVs from `v3/data/`, zero `v3` imports). Append-only `v4/TRIAL_LEDGER.json` carrying `M = 95 + 18 = 113` cumulative trials (alongside `M = 18` & `M = 9` / $\hat{N}$) in excess-over-`BIL` `DSR`/`DIR` (`1/(T-1)` floor + priors). Lock thesis + Huang et al. (2020) expanding-mean diagnostic. |
| `V4-DEC-13` | Isolation & Parallel Stage 0/1 (Q13) | Isolated `v4/` on `v4-design`; full A-7 gates. If Gate 2 passes: staggered `.github/workflows/v4_stage0_shadow.yml` at `35 22 * * 1-5` UTC with `git pull --rebase`, requiring **`>= 20` clean trading days AND `>= 1` live month-end rebalance event** + synthetic month-end & trend-flip injections; Stage 1 isolated on a separate paper account (`<= 5 bps` mean / `> 10 bps` 20-fill stop) or run sequentially after `v3`. |

---

## 2. Exact Mathematical & Engineering Specification

### 2.1 Multi-Asset Excess-Trend & Inverse-Vol Signal (`v4/trend_signal.py`)
Given a basket of $K = 3$ risky ETFs $i \in \{1, \dots, K\}$ and a cash sleeve $c$ (`BIL` in main runs; `SHY` in pre-Lehman diagnostic), with strictly aligned, strictly increasing chronological adjusted closing prices $C_{k,0}, C_{k,1}, \dots, C_{k,M} > 0$:

1. **Simple daily return** (close-to-close, zero look-ahead):
   $$r_{k,t} = \frac{C_{k,t}}{C_{k,t-1}} - 1 \qquad (t \ge 1)$$
2. **Trailing $N$-day annualized zero-mean RMS realized volatility** (matching `V3-DEC-12`, using returns $r_{i,t-N+1}, \dots, r_{i,t}$ up to and including close $t$):
   $$\hat{\sigma}_{i,t}(N) = \sqrt{\frac{1}{N} \sum_{u=0}^{N-1} r_{i,t-u}^2} \times \sqrt{252} \qquad (t \ge N)$$
   - **Fail-closed degenerate-vol guard:** If $\hat{\sigma}_{i,t}(N) \le 10^{-12}$ on any evaluation date $t \ge \max(L, N)$, raise `ValueError` (prevents `1/0` division and catches frozen/halted price feeds rather than treating zero variance as infinite safety).
3. **Unmasked baseline inverse-volatility risk-parity weights** ($t \ge N$):
   $$\tilde{w}_{i,t}(N) = \frac{1 / \hat{\sigma}_{i,t}(N)}{\sum_{j=1}^{K} 1 / \hat{\sigma}_{j,t}(N)}, \qquad \sum_{i=1}^{K} \tilde{w}_{i,t}(N) = 1.0$$
4. **Trailing $L$-trading-day cumulative total return & excess-over-cash binary trend filter** ($t \ge L$):
   $$R_{k,t}(L) = \frac{C_{k,t}}{C_{k,t-L}} - 1, \qquad s_{i,t}(L) = \begin{cases} 1 & \text{if } R_{i,t}(L) - R_{c,t}(L) > 10^{-12} \\ 0 & \text{otherwise} \end{cases}$$
   (Strict `1e-12` margin fails closed to cash on exact floating-point ties.)
5. **Un-renormalized masked target weights at close $t$** ($t \ge \max(L, N)$, `V4-DEC-6`):
   $$w_{i,t} = s_{i,t}(L) \cdot \tilde{w}_{i,t}(N), \qquad w_{c,t} = 1.0 - \sum_{i=1}^{K} w_{i,t}$$
   - First $\max(L, N)$ rows (indices `0 .. max(L, N) - 1`) are `NaN`. Requires at least $\max(L, N) + 1$ close prices on or before the initial signal date (`2008-05-30` for `fill_delay = 1`; `2008-05-29` for `fill_delay = 2`).
6. **Input validation guards:** Raise `ValueError` if `lookback < 2`, `vol_window < 2`, `annualization_factor <= 0`, any scalar parameter is `NaN`/`±inf`/bool, asset set is empty or overlaps cash ticker, dates are not strictly increasing or not 1-to-1 aligned across all $K + 1$ tickers, or any price is `NaN`/non-finite/`<= 0`.

### 2.2 Parameter Grid & Reading A (`v4/scorer.py`, `V4-DEC-8`)
- **Free parameters (2):**
  - `L ∈ (126, 189, 252)` trading days (6m / 9m / 12m trend lookback)
  - `N ∈ (20, 40, 60)` trading days (zero-mean RMS volatility window)
- **Total base variants:** `9` (`3 × 3`) per basket × `2` baskets (`Primary`, `OOS`) = **`18` base grid variants**.
- **Reading A:** Centre variant **`(L = 189, N = 40)`** is pre-designated as the **sole shippable candidate**. Neighbouring cells test parameter-plateau robustness only and can never be substituted if the centre fails.

### 2.3 Multi-Asset Monthly Portfolio Accounting Engine (`v4/portfolio_engine.py`, `V4-DEC-7`, `V4-DEC-10`)
Let $\mathcal{A} = \{a_1, a_2, a_3, c\}$ be the ordered basket tickers (3 risky + cash sleeve), $m(d) = \text{YYYY-MM}$ be the calendar month of trading date $d$, and $\text{dom\_idx}(d) \in \{0, 1, 2, \dots\}$ be the 0-based trading-day index of $d$ within calendar month $m(d)$. Let `rebalance_offset` default to `0` (`0, 5, 10, 15` for the 4-offset diagnostic corresponding to trading days 1, 6, 11, 16 of each month).

1. **Signal vs. overnight date separation & monthly rebalance trigger:**
   For each trading day `d_idx` from `first_trade_idx` (`2008-06-02`) through `last_trade_idx` (`2026-11-05`):
   - `prev_date = dates[d_idx - 1]` (always drives overnight drift `open_d / close_{d-1}`).
   - `signal_date = dates[d_idx - fill_delay]` (`fill_delay = 1` base/cost stress; `fill_delay = 2` late-fill stress).
   - **Day 1 initial entry (`step_idx == 0`, `2008-06-02`):**
     - `open_pre_equity = V_0 = 1.0`, `drifted_weights = NaN`, `traded = True`.
     - `traded_notional = 1.0 * V_0` (buys initial target portfolio from cash, one side per dollar invested).
     - `trade_cost = cost_rate * traded_notional`; `open_post_equity = V_0 - trade_cost`.
     - `open_post_w[k] = target_w[k](signal_date)` for all $k \in \mathcal{A}$.
     - Record `last_rebalance_month = m(dates[first_trade_idx])` (`"2008-06"`). Because Day 1 is already June 2008's entry, neither `2008-06-02` (`dom_idx = 0`) nor `2008-06-03` (`dom_idx = 1` under `fill_delay = 2`) double-triggers a second rebalance in June 2008.
   - **Subsequent days (`step_idx >= 1`):**
     - **Step 1 (Overnight drift):**
       For every $k \in \mathcal{A}$:
       $$V_{k,\text{open,pre}}(d) = V_{k,\text{close}}(d-1) \cdot \frac{O_{k,d}}{C_{k,d-1}}, \qquad V_{\text{open,pre}}(d) = \sum_{k \in \mathcal{A}} V_{k,\text{open,pre}}(d), \qquad w_{k,\text{drifted}}(d) = \frac{V_{k,\text{open,pre}}(d)}{V_{\text{open,pre}}(d)}$$
     - **Step 2 (Monthly rebalance trigger & cost deduction, zero buffer):**
       Trigger rebalance iff `m(curr_date) != last_rebalance_month` AND `dom_idx(curr_date) == rebalance_offset + (fill_delay - 1)`.
       (Under `rebalance_offset = 0`: `fill_delay = 1` trades on the 1st trading day open of each new month using the prior month-end close; `fill_delay = 2` trades on the 2nd trading day open of each new month using that exact same prior month-end close 1 trading day late.)
       - If `is_rebalance_day`:
         $$\text{traded\_notional}(d) = V_{\text{open,pre}}(d) \cdot \sum_{k \in \mathcal{A}} \left|w_{k,\text{target}}(\text{signal\_date}) - w_{k,\text{drifted}}(d)\right|$$
         $$\text{trade\_cost}(d) = \text{cost\_rate} \cdot \text{traded\_notional}(d), \qquad V_{\text{open,post}}(d) = V_{\text{open,pre}}(d) - \text{trade\_cost}(d)$$
         $$w_{k,\text{open,post}}(d) = w_{k,\text{target}}(\text{signal\_date})\quad \forall k \in \mathcal{A}, \qquad \text{last\_rebalance\_month} \leftarrow m(\text{curr\_date})$$
         (Note: when $K = 1$, $|\Delta w_1| + |\Delta w_c| = 2|\Delta w_1|$, reducing identically to `v3`.)
       - Else (`traded = False`):
         `traded_notional = 0.0`, `trade_cost = 0.0`, `open_post_equity = open_pre_equity`, `open_post_w[k] = drifted_w[k]`.
     - **Step 3 (Intraday open-to-close):**
       For every $k \in \mathcal{A}$:
       $$V_{k,\text{close}}(d) = \left(V_{\text{open,post}}(d) \cdot w_{k,\text{open,post}}(d)\right) \cdot \frac{C_{k,d}}{O_{k,d}}, \qquad V_{\text{close}}(d) = \sum_{k \in \mathcal{A}} V_{k,\text{close}}(d), \qquad w_{k,\text{close}}(d) = \frac{V_{k,\text{close}}(d)}{V_{\text{close}}(d)}$$
2. **Input Guards:**
   - Reject `NaN`/`±inf`/bool on `cost_rate`, `initial_equity`, `rebalance_offset`, and all prices/weights.
   - Enforce `0.0 <= cost_rate < 0.5` (guarantees `trade_cost < open_pre_equity` even on 100% single-day full rotation where $\sum |\Delta w_k| = 2.0$), `initial_equity > 0.0`, `fill_delay in (1, 2)`, `0 <= rebalance_offset <= 15`.
   - Enforce strictly increasing dates and exact 1-to-1 equality across all $K + 1$ tickers over `[first_trade_idx - fill_delay, end]` (no extra trailing dates).
   - Assert simplex conservation $|\sum_{k \in \mathcal{A}} w_{k,\text{target}} - 1.0| \le 10^{-9}$ and $0 \le w_{k,\text{target}} \le 1$ on every active signal date.

### 2.4 Binding Matched-DD Unmasked Inverse-Vol Benchmark (`v4/benchmark.py`, `V4-DEC-9`)
- For each variant $(L, N)$ on basket $b$, take the exact unmasked monthly inverse-vol baseline weights $\tilde{w}_{i,t}(N)$ (zero trend filter, $s_i \equiv 1$).
- Parameterize the passive benchmark by scalar $\alpha \in [0, 1]$:
  $$w_{i,t}^{\text{bench}}(\alpha) = \alpha \cdot \tilde{w}_{i,t}(N), \qquad w_{c,t}^{\text{bench}}(\alpha) = 1.0 - \alpha$$
- Evaluate through the **identical** monthly multi-asset portfolio engine (`fill_delay = 1`, `cost_rate = 0.0005`, `V_0 = 1.0`, `rebalance_offset = 0`, Day-1 entry + 1st trading day of each calendar month).
- **Bisection Solver (`solve_benchmark`):**
  1. Validate finite inputs: `0.0 <= target_max_dd < 1.0`, `0.0 <= cost_rate < 0.5`, `tol = 0.0001`, `max_iter = 100`, exact date alignment.
  2. Evaluate endpoints `dd_0 = DD(α = 0.0)` and `dd_1 = DD(α = 1.0)`. Verify monotonicity `dd_0 <= dd_1 + 1e-12`.
  3. **Explicit non-bracket handling:** If `target_max_dd > dd_1 + tol`, do NOT silently clamp — record `bracket_status = "EXCEEDS_UNMASKED_MAX_DD"` (trend filter worsened drawdown vs. 100% unmasked inverse-vol; automatically fails Criterion 2). If `target_max_dd < dd_0 - tol`, record `"BELOW_CASH_MAX_DD"` and raise/flag cleanly.
  4. **Endpoint short-circuit:** If `abs(dd_0 - target_max_dd) <= tol`, return `α = 0.0` (`iterations = 0`); else if `abs(dd_1 - target_max_dd) <= tol`, return `α = 1.0` (`iterations = 0`).
  5. Otherwise bisect `α ∈ [0, 1]` verifying monotonicity at every midpoint until `|dd_mid - target_max_dd| <= tol`.
- **`DEC-4` stress benchmark rule:** Fix $\alpha^*$ and `cost_rate = 0.0005` from the base centre run during `late_fill` (`fill_delay = 2`), `doubled_cost` (`10 bps`), and informational `20 bps` crash-spread runs.
- **Informational Benchmarks:** Additionally compute (1) Scaled Static `1/3` Equal-Weight + `BIL` matched-DD benchmark, (2) `100%` unmasked monthly inverse-vol (`α = 1.0`), and (3) `100%` static `1/3` monthly equal-weight.

### 2.5 Core Metrics & Self-Contained `v3` Reference Leg (`v4/metrics.py`, `v4/v3_reference.py`)
- `cagr = (close_equity[-1] / V_0) ** (252.0 / T) - 1.0`
- `max_dd = max_t ((P_t - V_t) / P_t)` where `P_t = max(V_0, cummax(V_t))` (never-reset).
- `cagr_gap_pp = (bench_cagr - strat_cagr) * 100.0` (negative = strategy outperforms benchmark; `<= 1.00 pp` passes).
- **Excess returns over `BIL`:** `r_bil[t] = BIL_close[t] / BIL_close[t-1] - 1`; `r_ex[t] = r_p[t] - r_bil[t]`. All `v4` Sharpe ratios and `DSR` use **excess returns over `BIL`** (`SR_ann = (mean(r_ex) / std(r_ex, ddof=1)) * sqrt(252)`).
- **Active returns over binding matched benchmark:** `r_act[t] = r_p[t] - r_bench[t]`; `IR_ann = (mean(r_act) / std(r_act, ddof=1)) * sqrt(252)`.
- **Self-Contained `v3 SPY (8%/40)` Reference Leg (`v4/v3_reference.py`, zero `v3` imports):**
  - Recomputes `v3` centre (`SPY`, `target_vol = 0.08`, `N = 40`, zero-mean RMS, daily + 5 pp buffer, `3 bps`/side, `SHY` cash sleeve) over `2002-08-01..2026-11-05` using verbatim SHA-256-copied `v4/data/spy_daily_adj.csv` and `v4/data/shy_daily_adj.csv`.
  - **Mandatory parity assertion:** Assert `|cagr_ref - 0.071557926707| <= 1e-6` AND `|max_dd_ref - 0.143759499947| <= 1e-6` against `v3`'s published frozen metrics before slicing its daily net returns to `2008-06-02..2026-11-05` for Criterion 3 (`corr <= 0.30`) and the `50% v3 + 50% v4` combined portfolio diagnostic.

---

## 3. Data Governance & Sealed Out-of-Sample Protocol (`v4/data/`)

### 3.1 Frozen Dataset Universe (`V4-DEC-3`, `V4-DEC-4`, `V4-DEC-5`)
- **Primary Basket:** `TLT`, `GLD`, `DBC` + cash sleeve `BIL`.
- **Unseen OOS Basket:** `LQD`, `VNQ`, `EEM` + cash sleeve `BIL`.
- **Reference / Diagnostic Tickers:** `SPY` and `SHY` (copied byte-for-byte from `v3/data/` and verified against frozen `v3/data/MANIFEST.json` SHA-256 hashes: `spy_daily_raw.csv` `09316097...`, `spy_daily_adj.csv` `1677615c...`, `shy_daily_raw.csv` `a23a5b40...`, `shy_daily_adj.csv` `ae521e42...`).
- **Main active window:** **`2008-06-02` to `2026-11-05`** (`T = 4,638` trading days, aligned strictly to `v3`'s cutoff `2026-11-05`).
- **Warm-up requirement:** Every ticker in both baskets must have `>= 253` close bars on or before `2008-05-29` (supporting `L = 252` + `fill_delay = 2`). Verified on the NYSE calendar: `2007-05-25..2008-05-29` contains `255` sessions (`2007-05-30..2008-05-29` contains `253`). For the pre-Lehman `SHY`-sleeve diagnostic (`2007-03-01` start), `2006-02-06..2007-02-27` contains `266` sessions (`>= 253`).
- **Ingestion & Integrity (`v4/fetch_daily.py`, `v4/generate_integrity_report.py`):**
  - Fetch `TLT`, `GLD`, `DBC`, `BIL`, `LQD`, `VNQ`, `EEM` via pinned `yfinance==1.8.0` truncated strictly at `2026-11-05`, saving `<ticker>_daily_raw.csv` and `<ticker>_daily_adj.csv`.
  - Pre-freeze integrity checks (run **without** computing strategy returns): exact 1-to-1 date alignment across all 9 tickers over `2007-05-30..2026-11-05` (and `TLT/GLD/DBC/SHY` over `2006-02-06..2026-11-05`); zero `NaN`/non-positive prices; `high >= max(open, close) >= min(open, close) >= low` sanity; adjusted-open consistency `|adj_open - raw_open * (adj_close / raw_close)| <= 1e-4`; zero degenerate 20-day flatline windows (`σ_i > 1e-12`); write `v4/data/MANIFEST.json` with SHA-256 digests.
  - **External data-parity check (Gate 1B):** Where available (Alpaca/Stooq read-only spot check), compare recent daily total-return bars across tickers and log any discrepancies transparently in `v4/integrity_metrics.json`.

### 3.2 Sealed One-Shot OOS Rules (Bailey & López de Prado 2014, pp. 96–97)
1. **Zero real-data reads in unit tests:** All `v4/tests/` use 100% synthetic in-memory DataFrames only.
2. **Zero peeking:** No strategy returns or metrics may be computed on any `v4` ticker until Gate 1A (tests + mutation proofs + `ponytail-review`) and Gate 1B (manifest SHA-256 lock + integrity checks) both pass.
3. **One-shot Gate 2 run:** `v4/run_grid.py` runs **once** on the frozen manifest, producing `v4/results/v4_grid_metrics.json`, `v4/results/v4_baseline_report.md`, and writing `v4/TRIAL_LEDGER.json`.
4. **Burn rule:** Once evaluated in Gate 2, `LQD`, `VNQ`, and `EEM` (alongside `TLT`, `GLD`, `DBC`, `BIL`) are permanently in-sample for all future Genesis generations and may never be recycled as unseen OOS data.

---

## 4. Binding Gate 2 Pass/Fail Criteria (`v4/scorer.py`, `V4-DEC-11`, `V4-DEC-12`)

Let `SCORER_EPS = 1e-12` on all `<=` comparisons. Let baskets $b \in \{\text{PRIMARY}, \text{OOS}\}$ where `PRIMARY = (TLT, GLD, DBC | BIL)` and `OOS = (LQD, VNQ, EEM | BIL)`:

| Criterion | Scope | Threshold | Pass Rule |
|---|---|---|---|
| **Criterion 1** (Max DD) | Centre `(189d, 40d)` base run | `PRIMARY <= 0.18`; `OOS <= 0.25` | `centre_max_dd <= limit[b] + 1e-12` |
| **Criterion 2a** (Centre Gap) | Centre `(189d, 40d)` base run | `cagr_gap_pp <= 1.00 pp` (vs. matched unmasked InvVol+BIL) | `bracket_ok` AND `centre_cagr_gap_pp <= 1.0 + 1e-12` |
| **Criterion 2b** (Plateau) | All 9 variants in 3×3 grid per basket | `>= 7 / 9` variants pass `cagr_gap_pp <= 1.00 pp` | `n_c2_pass >= 7` on BOTH baskets |
| **Criterion 3** (Diversification) | Primary centre vs. `v3 SPY (8%/40)` (`2008-06-02..2026-11-05`) | Daily return correlation `<= 0.30` | `corr_primary_v3 <= 0.30 + 1e-12` |
| **Criterion 5a** (Late Fill) | Centre `(189d, 40d)`, `fill_delay = 2`, `5 bps` | Same C1 & C2a limits (`DEC-4` fixed base $\alpha^*$) | `lf_max_dd <= limit[b] + 1e-12` AND `lf_gap_pp <= 1.0 + 1e-12` |
| **Criterion 5b** (2× Cost) | Centre `(189d, 40d)`, `fill_delay = 1`, `10 bps` | Same C1 & C2a limits (`DEC-4` fixed base $\alpha^*$) | `dc_max_dd <= limit[b] + 1e-12` AND `dc_gap_pp <= 1.0 + 1e-12` |
| **Tie Tripwire** | Top-3 drawdown episodes per basket | `min_adjacent_depth_diff > 1e-9` | `CLEAR` on BOTH baskets |

- **Pre-registered rationale for `OOS <= 0.25` (written prior to data fetch):** Unlike `PRIMARY` (which mixes sovereign duration `TLT`, gold `GLD`, and commodities `DBC`), `OOS` (`LQD`, `VNQ`, `EEM`) contains 100% pro-cyclical credit/REIT/emerging-market assets with no sovereign-bond safe haven. Because `v4` rebalances monthly and holds up to 100% gross exposure when all 3 assets are in uptrends, a sudden 3-week correlated liquidity panic (e.g., March 2020) can occur strictly between monthly rebalances. `<= 25%` remains less than half of `LQD/VNQ/EEM` buy-and-hold drawdown, and the report will also print whether OOS cleared `<= 20%` transparently.

**Global Gate 2 Verdict (`V4-C7`):**
- **`PASS` (`DEPLOY TO PAPER TRADING` — Stage 0 shadow run first):** Iff **every** criterion above passes on **both** `PRIMARY` and `OOS` (plus Criterion 3 on `PRIMARY`).
- **`FAIL` (`REJECT` — do not ship, no paper trading):** If *any* criterion fails on *either* basket. Report exact failure reasons + top 3 risks; never alter thresholds or substitute grid neighbours.

---

## 5. Mandatory Informational Diagnostics (`v4/diagnostics.py`, `V4-DEC-12`)

> All diagnostics below are **strictly informational** — they illuminate failure modes and overfitting risk, and **cannot rescue a `FAIL`** from Section 4.

- **V4-D1 — Corrected `DSR` & `DIR` + Cumulative Trial Ledger (`v4/TRIAL_LEDGER.json`):**
  - Exact Bailey & López de Prado (2014) Eq. (1)–(2) & Appendix C $\hat{N}$ on daily **excess returns over `BIL`** (`DSR`) and **active returns over binding benchmark** (`DIR`), with population skewness/kurtosis (`ddof=0`), `sqrt(T - 1)` numerator, `1/(T - 1)` pure-noise variance floor (`V_ann,floor = 252 / 4637 = 0.05435`), and external strategy-class priors `V_ann ∈ {0.10, 0.25, 0.50}`.
  - Copy `v3/TRIAL_LEDGER.json` (`M = 95`) forward into append-only `v4/TRIAL_LEDGER.json` and append `v4`'s `18` base grid trials (`9` Primary + `9` OOS) → report at `M_v4_single = 9` (plus implied $\hat{N}$), `M_v4_all = 18`, and **`M_cum_all = 113`** (with `v1` sensitivity footnote).
- **V4-D2 — Direct Sharpe & Mean-Variance Utility Tests:**
  - Jobson–Korkie–Memmel two-sided `ΔSR` (`z`-stat, `p`-value) and DeMiguel `ΔCER` (`γ ∈ {2, 5, 10}`) for centre `(189d, 40d)` against (a) binding matched-DD unmasked InvVol+`BIL`, (b) static `1/3` matched-DD + `BIL`, and (c) `100%` static `1/3` buy-and-hold.
- **V4-D3 — Crisis Attribution, Leave-One-Crisis-Out & Sub-Periods:**
  - Method-A rebased sub-periods: `2008-06-02..2012-12-31`, `2013-01-01..2019-12-31` (classic choppy sideways whipsaw test for gold/commodities), and `2020-01-01..2026-11-05`.
  - Leave-one-crisis-out checks: ex-GFC (`2008-06-02..2009-06-30`), ex-COVID (`2020-02-01..2020-05-31`), and **ex-2022 inflation shock (`2022-01-01..2022-12-31`)**.
  - Top-3 drawdown episodes per basket (`DEC-2`, `DEC-6`, `1e-9` tie tripwire).
- **V4-D4 — Exposure, Cash Allocation, Tail Risk & Turnover:**
  - Per-asset average/median/P90 weights, `% of months in 100% BIL`, `% of months all 3 assets ON`, annualized two-sided turnover, rolling 21-day 1%/5% CVaR & 95%/99% exceedance, and Vol-of-Vol.
- **V4-D5 — Execution, Timing-Luck & Pre-Lehman Ablations (at centre `189d / 40d`):**
  1. **4-Offset Rebalance-Timing-Luck Check (`V4-DEC-7`):** Run offsets `0, 5, 10, 15` (trading days 1, 6, 11, 16 of each month) and report CAGR/Max DD/Sharpe dispersion across offsets.
  2. **Pre-Lehman `SHY`-Sleeve Diagnostic (`V4-DEC-4`):** Run Primary (`TLT/GLD/DBC`) with `SHY` cash sleeve from **`2007-03-01` to `2026-11-05`** (`T = 4,954` trading days) to audit pre-Lehman / early-2008 behavior without splicing `BIL`.
  3. **Crash-Spread Diagnostic (`20 bps`/side):** Centre run at `cost_rate = 0.0020` against `DEC-4` fixed benchmark.
  4. **Raw-vs-Adjusted `BIL` Cash-Leg Bound:** Re-run centre using raw unadjusted `BIL` (zero-dividend lower bound).
- **V4-D6 — Huang, Li, Wang & Zhou (2020) Expanding-Mean-Sign Ablation:**
  - Replace the trailing `L`-day trend indicator $s_{i,t}(L)$ with the static/expanding positive-drift rule $s_{i,t}^{\text{exp}} = \mathbb{1}[\bar{r}_{i,\text{ex}}(0..t) > 0]$ (strictly causal expanding mean of excess daily returns over `BIL`, requiring `>= 189` initial days), using identical inverse-vol weights and monthly cadence. Tests whether `v4`'s performance comes from genuine time-varying trend switching vs. unconditional positive drift.
- **V4-D7 — Portfolio Diversification & Combined `50% v3 + 50% v4` Analytics:**
  - Full-sample and crisis-regime (`2008–2009`, `2020`, `2022`) daily correlations between `v4` Primary centre, `v3 SPY (8%/40)`, and `100% SPY`.
  - Monthly-rebalanced **`50% v3 SPY + 50% v4 Primary`** combined portfolio CAGR, Max DD, 2022 drawdown, excess Sharpe, and Calmar ratio vs. standalone `v3 SPY`.

---

## 6. Paper-Trading & Promotion Gates (`V4-DEC-13` / `DEC-19`)

Paper trading starts **only** if Gate 2 returns **`PASS`**. Gates are frozen before any result exists:

- **Stage 0 — Shadow Run (`>= 20` clean trading days AND `>= 1` live calendar month-end rebalance event, zero orders):**
  - Staggered GitHub Actions workflow `.github/workflows/v4_stage0_shadow.yml` at **`35 22 * * 1-5` UTC** (5 min after `v3`), isolated concurrency group `genesis-v4-stage0-shadow`, writing ONLY `v4/shadow/shadow_journal.json`, executing `git pull --rebase origin main` (with bounded retry) before `git push`.
  - Each trading day, live decision code recomputes fresh full rolling history from scratch (eliminating `BIL`/`TLT` monthly ex-dividend retroactive rescaling drift discovered in `v3` `r16`) and verifies parity against `v4/portfolio_engine.py`: **gate:** `max_k |w_live[k] - w_engine[k]| <= 1e-6` across all 4 tickers every day.
  - **Mandatory pre-Stage-1 synthetic injection tests:**
    1. Month-end → next-month-open rebalance transition verifying exact multi-asset inverse-vol weights (`<= 1e-6`).
    2. Single-asset trend flip ON → OFF verifying **zero renormalization** of surviving assets and exact weight routing to `BIL`.
    3. All-assets OFF transition routing `100%` to `BIL`.
    4. Mid-month non-rebalance day verifying `traded = False` and drifted weights held unchanged.
    5. Ex-dividend retroactive rescaling resilience & incomplete intraday bar drop check.
  - Any parity mismatch or unhandled error halts Stage 0, requires root-cause fix, and resets the clean-day and month-end counters to `0`.
- **Stage 1 — Paper Orders (`3 months` / `63` trading days, isolated Alpaca paper account or sequential after `v3`):**
  - Every order matches target within documented share-rounding tolerance; zero missed trading days and zero unhandled errors; mean realized fill cost against assumed open price **`<= 5 bps`/side** over the stage; immediate stop and review if 20-fill rolling mean exceeds **`10 bps`/side**.
  - Failed Stage 1 stops immediately and is never rerun with loosened gates.
- **Live Capital:** Blocked until Stage 0 `PASS` + Stage 1 `PASS` + Philippine-resident broker/UCITS/tax structuring check (explicitly addressing `DBC` → `PDBC`/UCITS substitution for K-1 / IRS Sec. 1446(f) 10% gross-proceeds PTP withholding) + capital/rounding audit + explicit owner sign-off.

---

## 7. Isolated `v4/` Architecture, Commands & Enhanced Verification Matrix

### 7.1 Directory Layout & Commands
```text
Genesis/
├── SPEC_v4.0.md                  # Frozen specification (SHA-256 recorded in ROADMAP.md r17)
└── v4/                           # Strictly isolated from frozen v2/ and v3/
    ├── requirements.txt          # Pinned deps matching v3/requirements.txt (audited pre-freeze)
    ├── TRIAL_LEDGER.json         # Append-only v1/v2/v3/v4 trial ledger (M = 113)
    ├── data/
    │   ├── MANIFEST.json         # SHA-256 locks for TLT, GLD, DBC, BIL, LQD, VNQ, EEM, SPY, SHY
    │   └── *_daily_{raw,adj}.csv
    ├── fetch_daily.py            # Deterministic ingestion / CSV normalizer (cutoff 2026-11-05)
    ├── generate_integrity_report.py
    ├── data_loader.py            # Multi-ETF SHA-256 & strict 1-to-1 date alignment
    ├── trend_signal.py           # Excess-over-BIL trend + zero-mean RMS inverse-vol weights
    ├── portfolio_engine.py       # N-asset two-step daily accounting + monthly rebalance engine
    ├── benchmark.py              # Scaled unmasked inverse-vol + static 1/3 benchmark & bisection
    ├── metrics.py                # CAGR, MaxDD, excess-over-BIL SR, active IR, CVaR
    ├── episodes.py               # Top-3 episodes (DEC-2/DEC-6) + 1e-9 tripwire
    ├── v3_reference.py           # Self-contained v3 SPY (8%/40) recompute + 1e-6 parity assert
    ├── scorer.py                 # 3x3 two-basket + C3 diversification Gate 2 scorer
    ├── diagnostics.py            # V4-D1 through V4-D7 (incl. Huang et al. 2020 & 4-offset)
    ├── run_grid.py               # Single-shot frozen runner + report generator
    ├── results/                  # Created ONLY during Gate 2 frozen run
    ├── shadow/                   # Created ONLY if Gate 2 PASSES (Stage 0 harness)
    └── tests/                    # 100% synthetic unit, invariant, causal & mutation tests
```

- **Pinned Stack:** Python 3.11+, `numpy==2.4.6`, `pandas==3.1.1`, `pytest==9.2.0`, `yfinance==1.8.0`, `exchange-calendars==4.13.2`, `pandas-market-calendars==5.6.0` (exact parity with `v3/requirements.txt`).
- **Canonical Commands:**
  - Gate 1A synthetic tests: `python -B -m pytest -q -p no:cacheprovider v4/tests`
  - Gate 1B data lock & integrity: `python -B -m v4.fetch_daily && python -B -m v4.generate_integrity_report`
  - Gate 2 single frozen run: `python -B -m v4.run_grid`

### 7.2 Enhanced Testing Strategy & Skills Robustness Protocol
To eliminate subtle multi-asset quantitative bugs before touching real data, Gate 1A–Gate 2 enforce:
1. **Test-Driven Development (`test-driven-development`):** Write failing synthetic tests first for every `v4/` module (red → green → refactor), verifying zero real-data imports in `v4/tests/`.
2. **Causal Prefix-Invariance Proof (Zero-Look-Ahead Test):** Mutate all synthetic prices by 100× after arbitrary split date $k$ and assert bit-for-bit equality of signals, trades, and `close_equity` for all dates $\le k$ (`<= k+1` for `fill_delay = 2`).
3. **Accounting Conservation & Zero-Renormalization Invariants:** Randomized multi-asset path tests (including all-OFF `100% BIL`, single-asset survival, 90% crash, and short holiday months) asserting $\sum w_k = 1 \pm 10^{-12}$, $0 \le w_k \le 1$, exact `open_post_equity == open_pre_equity - cost_rate * traded_notional`, zero trades on non-rebalance days, and surviving weights strictly unchanged when another asset fails trend.
4. **Boundary & Degeneracy Tests:** Day-1-equals-month-start (`2008-06-02`) single-entry charge (no double rebalance under `fill_delay = 1` OR `fill_delay = 2`), `K = 1` reduction matching `2 * |Δw|`, fail-closed `ValueError` on degenerate `σ_i <= 1e-12` flatlines, `cost_rate >= 0.5` rejection, `solve_benchmark` non-bracketed failure (`target_max_dd > dd_1`), and 1-byte CSV tamper SHA-256 failure.
5. **Targeted Mutation Proofs:** Deliberately inject high-risk bugs on temporary isolated copies (signal shifted `-1` day, active-weight renormalization, missing `BIL` leg in `traded_notional`, Day-1 double rebalance, disabled hash check) and prove `v4/tests/` kills 100% of mutants.
6. **Multi-Skill & Independent Subagent Audits:**
   - **`supply-chain-risk-auditor`** on `v4/requirements.txt` before Gate 1B.
   - **`ponytail-review`** across all `v4/` modules at Gate 1A before touching real data.
   - **Independent Read-Only Subagent Audit (`research`)** at Gate 2: independently recomputes key metrics directly from `v4/data/*.csv` without importing `v4` and audits `v4_baseline_report.md` / `v4_grid_metrics.json` against frozen `SPEC_v4.0.md`.
   - **`insecure-defaults` / `vibe-security`** audit before enabling `.github/workflows/v4_stage0_shadow.yml` or Stage 1 paper-order execution (if Gate 2 passes).
   - **`code-review-and-quality`** before opening any PR from `v4-design` to `main`.

---

## 8. Pre-Registered Top 4 Structural Risks

1. **Multi-Year Sideways Macro Whipsaw (e.g., `2013–2018`):** Slow 9-month excess trend filters bleed in prolonged range-bound markets (gold and broad commodities post-2011), generating repeated false entries/exits around zero excess return.
2. **Sudden Correlated Intra-Month Liquidity Shocks:** Monthly rebalancing cannot react to a 2–3 week cross-asset crash (e.g., March 2020) before month-end, particularly on pro-cyclical OOS `LQD/VNQ/EEM` which lacks a sovereign-bond safe haven.
3. **Commodity Carry / Fee Drag & Live-Vehicle Tax Friction (`DBC`):** `DBC` carries an ~`0.84%–0.85%` expense ratio and historical futures contango roll drag (already baked conservatively into its historical adjusted returns). Furthermore, `DBC` is structured as a US commodity pool issuing Schedule K-1s and exposing non-US investors to IRS Section 1446(f) 10% gross-proceeds PTP withholding — requiring live-capital substitution to a 1099/UCITS equivalent (`PDBC` or UCITS commodity ETF) after Gate 2.
4. **Monthly Ex-Dividend Retroactive Rescaling in Live Shadow Runs:** `BIL`, `TLT`, and `LQD` distribute dividends monthly; `yfinance(auto_adjust=True)` retroactively rescales prior adjusted bars on every ex-date. `v4/shadow/` must recompute full trailing windows from fresh data on each daily step rather than caching historical adjusted prices.

---

## 9. Out of Scope (Deferred to Future Specs)

- **Goulding, Harvey & Mazzoleni (2023/2024) 4-state turning-point fast/slow trend blend** (Option 1 — deferred to `v5` candidate if `v4` exposes unacceptable whipsaw/turning-point lag).
- **Explicit portfolio-level vol targeting overlay on top of multi-asset trend** (adds a 3rd free parameter `target_vol`; deferred unless Gate 2 reveals un-vol-capped monthly trend fails Max DD).
- **Dynamic `v3 + v4` allocation optimizer / live multi-sleeve broker router** (deferred until both `v3` and `v4` clear Stage 0 + Stage 1 independently).
- **Philippine-resident broker, UCITS replacement mapping (`DBC` → `PDBC`/UCITS, `BIL` → Ireland-domiciled Treasury ETF), dividend withholding tax, and small-account whole-share rounding** (deferred to post-Gate-2 structuring per `V4-DEC-10` / `V3-DEC-4`).
