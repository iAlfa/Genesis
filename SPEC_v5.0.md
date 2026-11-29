# Genesis v5.0 — Frozen Specification (`V5-DEC-1` to `V5-DEC-9`)

> Educational quantitative research and portfolio engineering specification only — not investment, tax, or legal advice.
> **Status:** FROZEN before writing any `v5/` code or inspecting any `v5` backtest returns (`spec-driven-development` + Track D Rule `D6`). Any change to a locked parameter requires a new spec version (`SPEC_v5.1.md`) logged in `ROADMAP.md` prior to running Gate 2.

---

## 0. Objective, Personal-Capital Scope & Evidence Basis

### 0.1 Core Objective
Build and strictly validate **Genesis v5 (`v5/`)**, an **all-in-one, unlevered, long-only multi-asset systematic ETF core portfolio** designed for real personal-capital deployment starting at **`10,000 PHP (~$200 USD)`** via fully automated API execution (Alpaca US fractional ETFs) and engineered to remain cost-efficient if capital later scales into **Interactive Brokers Pro (`IBKR`) + USD Ireland Accumulating UCITS ETFs**.

`v5` directly addresses the three structural lessons learned across Genesis `v1`–`v4`, the Track F broker/tax audit, the 64-year FRED/Ken French macro atlas, and the 18-document full-text research synthesis:
1. **Replace `v4`'s failed binary 3-asset trend switch** (`21.95%` ZIRP whipsaw Max DD, `5.71 pp` timing luck, uninvestable `DBC` PTP tax drag) with a **zero-return-forecasting, two-stage volatility-controlled multi-asset core** (Harvey, Hoyle, Korgaonkar, Rattray, Sargaison & Van Hemert 2018 *JPM* Exhibit 16; Devanathan, Tzikas & Boyd 2026 `50/30/20 VC`; Robert Carver *Smart Portfolios* 2017 & *Systematic Trading* 2015).
2. **Defend against positive stock–bond correlation shocks** (`1962–1981` `+0.21` corr; `2022–2026` `+0.10` corr) without unstable `3×3` covariance matrix inversion or ML feature overfitting (Boyd 2026 Appendix C.1 end-to-end bootstrap showed 42-feature Ridge collapsed to `Δ = -0.01, p = 0.51` over plain `50/30/20 VC`) by targeting volatility directly on the fixed `50/30/20` basket's own daily return stream.
3. **Slash turnover and kill calendar timing luck** using daily-checked **Carver `±5 pp` No-Trade-Zone (NTZ) nearest-edge rebalancing** (`T+1` open execution, trading only back to the nearest boundary edge of the deadband instead of the center).

### 0.2 Explicit Design Principles & Epistemic Framing
- `v5` makes **zero directional expected-return forecasts** and contains **zero kill switches / stop-losses** (avoiding `v2`'s failed kill switch and Cederburg et al. 2020's structural-break MVO failure).
- Every risky instrument is **100% investable, liquid, physical ETF exposure** without Schedule K-1 / IRS Sec. 1446(f) PTP traps (`DBC`), leveraged decay (`UST`/`SSO`), or Yahoo dividend bugs (`AGG` 2× duplicate).
- All rules execute strictly causally (`signal_date <= d_idx - fill_delay`), preserve unlevered simplex weights ($0 \le w_k \le 1$, $\sum w_k = 1$), and never peek at Gate 2 outputs before Gate 1A and Gate 1B pass.

---

## 1. Locked Design Decisions (`V5-DEC-1` through `V5-DEC-9`)

| ID | Decision Area | Frozen Rule |
|---|---|---|
| **`V5-DEC-1`** | **Stage-1 Risky Universe** | **`SPY`** (US Equities, `50%`) + **`IEF`** (7–10Y US Treasuries, `30%`) + **`GLD`** (Physical Gold, `20%`) |
| **`V5-DEC-2`** | **Cash / T-Bill Sleeve** | **`BIL`** (1–3M US T-bills) in main historical backtest (`2007-09-04..2026-11-27`); **`SGOV`** (`0–3M` T-bills) parity-verified (`2020-06..2026-11`) as live Alpaca target; **`IB01.L`** in UCITS mirror |
| **`V5-DEC-3`** | **Stage-1 Base Weights** | Fixed **`w_base = {"SPY": 0.50, "IEF": 0.30, "GLD": 0.20}`** (zero free weight optimization parameters) |
| **`V5-DEC-4`** | **Data Vendor & Integrity** | **Tiingo EOD REST API Primary** (dividend/split-adjusted `adjOpen`, `adjClose`, `divCash`, `splitFactor`) + **Yahoo Finance Secondary Parity Check**; locked in `v5/data/MANIFEST.json` via SHA-256 |
| **`V5-DEC-5`** | **Dual OOS Proof (No Extra Burned Trials)** | (1) **`PRE_ETF_OOS` (`1962-04-02..2007-12-31`, 45 yrs):** FRED `DGS10` (Harvey 2018 synthetic 10Y par bond) + Ken French US Market (`Mkt-RF + RF`) at fixed **`w_base = {"EQ": 0.625, "BD10Y": 0.375}`** (`50/30` normalized ex-gold) + FRED `DTB3` 3M T-bill cash; (2) **`UCITS_MIRROR` (`2019-06-03..2026-11-27`, Diagnostic):** **`CSPX.L` (`50%`) + `IDTM.L` (`30%`) + `IGLN.L` (`20%`) + `IB01.L` (cash)** (100% USD-denominated LSE Ireland Accumulating UCITS ETFs) |
| **`V5-DEC-6`** | **Stage-2 Risk Dial & `3×3` Grid** | Basket zero-mean RMS annualized vol over `N` days: **`σ_target ∈ {0.07, 0.08, 0.09}` × `N ∈ {20, 40, 60}`** (`9` base variants), Centre = **`(8% target vol, 40d lookback)`** |
| **`V5-DEC-7`** | **Rebalancing Mechanics** | Daily-checked (`fill_delay = 1` open) **Carver `±5 pp` NTZ nearest-edge rebalancing** (`B = 0.05`, cash `BIL` absorbs residual via exact unlevered surplus projection) + **21-offset periodic timing-luck diagnostic** |
| **`V5-DEC-8`** | **Cost & Stress Protocol** | Baseline cost **`3 bps`/side** (`0.0003`); binding stress runs at Centre: **Late-Fill (`fill_delay = 2, 3 bps`)** and **Doubled-Cost (`fill_delay = 1, 6 bps`)** + `DEC-4` fixed base benchmark $\alpha^*$; informational **10 bps** crash spread + **Track F (`\$200` Alpaca / `\$10k` & `\$25k` IBKR LSE)** real-money drag audit |
| **`V5-DEC-9`** | **Binding Gate 2 Criteria & Trial Ledger** | All 5 hard gates must pass (`SCORER_EPS = 1e-12`); cumulative ledger continues from `v4` (`M = 113 + 9 = 122`) in append-only `v5/TRIAL_LEDGER.json`; head-to-head comparison vs. frozen **`v3 SPY (8%/40)`** over overlapping sample (`2007-09-04..2026-11-05`) |

---

## 2. Exact Mathematical Specification

### 2.1 Stage-1 Basket Return & Stage-2 Zero-Mean RMS Signal (`v5/portfolio_signal.py`)
Given risk assets $R = (\text{SPY}, \text{IEF}, \text{GLD})$ with fixed base weights $w_{\text{base}} = (0.50, 0.30, 0.20)$ ($\sum_{k \in R} w_{\text{base}, k} = 1.0$) and aligned adjusted-close series $P^{\text{adj\_close}}_{k, s}$:
1. For each day $s \ge 1$, compute daily total returns:
   $$r_{k, s} = \frac{P^{\text{adj\_close}}_{k, s}}{P^{\text{adj\_close}}_{k, s - 1}} - 1$$
2. Compute the daily return of the fixed Stage-1 risky basket:
   $$r_{\text{basket}, s} = \sum_{k \in R} w_{\text{base}, k} \, r_{k, s}$$
3. For lookback window $N \in \{20, 40, 60\}$ and every date $s \ge N$:
   $$\hat{\sigma}_{\text{basket}, s} = \sqrt{\frac{1}{N} \sum_{j = s - N + 1}^{s} r_{\text{basket}, j}^2} \times \sqrt{252}$$
   - **Fail-closed guard (`ZERO_STD_EPS = 1e-12`):** If any active signal date has $\hat{\sigma}_{\text{basket}, s} \le 10^{-12}$ or non-finite values, raise `ValueError`.
4. Unlevered Stage-2 risky exposure multiplier and per-asset target weights:
   $$w_{\text{risky}, s} = \min\!\left(1.0,\; \frac{\sigma_{\text{target}}}{\hat{\sigma}_{\text{basket}, s}}\right)$$
   $$w^*_{k, s} = w_{\text{base}, k} \cdot w_{\text{risky}, s} \quad (\forall k \in R), \qquad w^*_{\text{cash}, s} = 1.0 - w_{\text{risky}, s}$$
   *(All weights satisfy $0 \le w^*_{i, s} \le 1$ and $\sum_{i \in R \cup \{\text{cash}\}} w^*_{i, s} = 1.0$ identically.)*

### 2.2 Two-Step Daily Accounting & Carver `±5 pp` NTZ Edge-Rebalancing (`v5/portfolio_engine.py`)
For trading session index `d_idx` (`curr_date = dates[d_idx]`) starting at `first_trade_idx`, let `sig_date = dates[d_idx - fill_delay]`, band half-width `rebalance_buffer = 0.05` (`B = 0.05`), and `REBALANCE_EPS = 1e-12`:

1. **Day 0 (`step_idx == 0`):**
   - Start with `open_pre_equity = initial_equity = 1.0` (`drifted_open_w = nan`).
   - Execute full initial investment to target $w^*(\text{sig\_date})$:
     - `traded = True`
     - `traded_notional = open_pre_equity * 1.0` (`DEC-3` full day-one entry cost across all funded weights)
     - `trade_cost = cost_rate * traded_notional`
     - `open_post_equity = open_pre_equity - trade_cost` (`<= 0` raises `ValueError`)
     - `w_post = w*(sig_date)`

2. **Day $t \ge 1$ (`step_idx >= 1`):**
   - **Step 1 — Overnight drift (`Close_{t-1} -> Open_t`):**
     $$\text{val}^{\text{pre}}_k = \text{prev\_close\_val}_k \cdot \frac{\text{adj\_open}_{k, t}}{\text{adj\_close}_{k, t - 1}} \quad \forall k \in R \cup \{\text{cash}\}$$
     $$\text{open\_pre\_equity} = \sum_{k \in R \cup \{\text{cash}\}} \text{val}^{\text{pre}}_k, \qquad w_{\text{pre}, k} = \frac{\text{val}^{\text{pre}}_k}{\text{open\_pre\_equity}}$$
   - **Step 2 — Rebalance check & target (`rebalance_mode`):**
     - **`daily_ntz_edge` (Binding Default, `V5-DEC-7`):**
       - Trigger iff **any** risky asset drifts outside its `[w*_k - B, w*_k + B]` box:
         $$\text{triggered} = \exists\, k \in R:\; |w_{\text{pre}, k} - w^*_k| > B + \text{REBALANCE\_EPS}$$
       - If `not triggered`: hold exact drifted weights $w_{\text{post}} = w_{\text{pre}}$, `traded = False`, `traded_notional = 0.0`, `trade_cost = 0.0`.
       - If `triggered`:
         1. Clip each risky weight to the **nearest feasible boundary edge** of its NTZ box:
            $$l_k = \max(0.0,\; w^*_k - B), \qquad u_k = \min(1.0,\; w^*_k + B), \qquad \tilde{w}_k = \operatorname{clip}(w_{\text{pre}, k},\; l_k,\; u_k)$$
         2. Let $S = \sum_{k \in R} \tilde{w}_k$.
            - If $S \le 1.0 + \text{REBALANCE\_EPS}$: clamp $S \le 1.0$, set $w_{\text{post}, k} = \tilde{w}_k$ for $k \in R$ and $w_{\text{post}, \text{cash}} = \max(0.0, 1.0 - \sum_{k \in R} w_{\text{post}, k})$.
            - If $S > 1.0 + \text{REBALANCE\_EPS}$ (exact simplex conservation when lifting an underweight risky asset above zero cash): let excess $E = S - 1.0 > 0$ and surplus above target $\Delta^+_k = \max(0.0, \tilde{w}_k - w^*_k)$. Since $\sum_{k \in R} w^*_k \le 1.0$ and $w^*_k \in [l_k, u_k]$, it holds mathematically that $\sum_{k \in R} \Delta^+_k \ge S - \sum w^*_k \ge E > 0$. Trim surpluses proportionally:
              $$w_{\text{post}, k} = \tilde{w}_k - \frac{E}{\sum_{j \in R} \Delta^+_j} \Delta^+_k \quad (\forall k \in R), \qquad w_{\text{post}, \text{cash}} = 0.0$$
              This strictly preserves $w_{\text{post}, k} \in [l_k, u_k] \subseteq [0, 1]$, leaves non-surplus clipped assets at their exact edge, and guarantees $\sum w_{\text{post}} = 1.0$ without borrowing.
         3. Compute exact two-way traded notional and fee deduction:
            $$\text{traded\_notional} = \text{open\_pre\_equity} \sum_{k \in R \cup \{\text{cash}\}} |w_{\text{post}, k} - w_{\text{pre}, k}|$$
            $$\text{trade\_cost} = \text{cost\_rate} \cdot \text{traded\_notional}, \qquad \text{open\_post\_equity} = \text{open\_pre\_equity} - \text{trade\_cost}$$
     - **`daily_center_buffer` (Ablation Mode):** Same trigger (`> B + 1e-12`), rebalances all assets directly back to $w^*$ (quantifies Carver NTZ edge-rebalancing turnover savings directly).
     - **`periodic_21d` (Timing-Luck Diagnostic Mode, `rebalance_offset ∈ 0..20`):** Rebalances back to $w^*$ whenever `(step_idx - 1) % 21 == rebalance_offset` (covering all 21 trading-day offsets in a 21-day cycle without overlapping biases; `step_idx == 1` starts `offset = 0`, etc., in addition to Day 0 entry).
     - **`monthly_eom_check` (Calendar Diagnostic):** Rebalances back to $w^*$ on the first session of each new calendar month (`curr_date[:7] != prev_date[:7]`).

3. **Step 3 — Intraday move (`Open_t -> Close_t`):**
   $$\text{close\_val}_k = (\text{open\_post\_equity} \cdot w_{\text{post}, k}) \cdot \frac{\text{adj\_close}_{k, t}}{\text{adj\_open}_{k, t}}, \qquad \text{close\_equity} = \sum_{k \in R \cup \{\text{cash}\}} \text{close\_val}_k$$

### 2.3 Matched Static Benchmark & Bisection Solver (`v5/benchmark.py`)
For $\alpha \in [0, 1]$, define the fixed static `50/30/20 + BIL` portfolio:
$$w_k(\alpha) = \alpha \cdot w_{\text{base}, k} \quad (\forall k \in R), \qquad w_{\text{cash}}(\alpha) = 1.0 - \alpha$$
simulated in the **exact same `portfolio_engine` loop** (`daily_ntz_edge`, `B = 0.05`, same `cost_rate`, same dates).
- **Bisection Solver (`solve_benchmark`):**
  - Bounds $\alpha \in [0, 1]$, `tol = 0.0001` (`0.01 pp`), `max_iter = 100`.
  - Assert monotonicity `dd_0 <= dd_1 + 1e-12`.
  - If `target_max_dd > dd_1 + tol`: `bracket_status = "EXCEEDS_UNMASKED_MAX_DD"` (`bracket_ok = False`).
  - If `target_max_dd < dd_0 - tol`: `bracket_status = "BELOW_CASH_MAX_DD"` (`bracket_ok = False`).
  - Short-circuit endpoints within `tol`, else bisect until `|dd_mid - target_max_dd| <= tol`.
- **`DEC-4` stress rule:** Fix base centre $\alpha^*$ and `cost_rate = 0.0003` when scoring Late-Fill (`fill_delay = 2`) and Doubled-Cost (`6 bps`) stress runs.

### 2.4 Core Metrics & Self-Contained `v3` Reference (`v5/metrics.py`, `v5/v3_reference.py`)
- `cagr = (close_equity[-1] / 1.0) ** (252.0 / T) - 1.0`
- `max_dd = max_t ((P_t - V_t) / P_t)` where `P_t = max(1.0, cummax(V_t))` (never-reset).
- `cagr_gap_pp = (bench_cagr - strat_cagr) * 100.0` (negative = strategy outperforms matched static benchmark; **`<= 0.00 pp`** passes C2a!).
- `annualized_turnover = mean(traded_notional / open_pre_equity) * 252.0` (exact `v3`/`v4` convention: sum of two-way notional trades averaged daily × 252).
- `excess_sr`: annualized Sharpe of daily returns minus daily cash-sleeve (`BIL` / `IB01.L` / `DTB3`) returns, with `ZERO_STD_EPS = 1e-12`.
- **Self-Contained `v3 SPY (8%/40)` Reference (`v5/v3_reference.py`, zero `v3/` imports):**
  - Verifies SHA-256 of copied `v5/data/ref_spy_daily_adj.csv` and `v5/data/ref_shy_daily_adj.csv` against frozen `v3/data/MANIFEST.json` (`1677615c...` and `ae521e42...`), runs `2002-08-01..2026-11-05`, and enforces **`|cagr - 0.071557926707| <= 1e-6` and `|max_dd - 0.143759499947| <= 1e-6`**. Slices overlap (`2007-09-04..2026-11-05`) for `v5 vs v3` head-to-head attribution.

---

## 3. Data Governance, Pre-ETF OOS & Sealed Verification Protocol

### 3.1 Universes & Exact Session Windows
1. **`MAIN` (US Core, Tiingo Primary + Yahoo Parity Check):**
   - Tickers: `SPY`, `IEF`, `GLD`, `BIL` (+ `SGOV` live-replacement parity series; `SPY`, `SHY` frozen reference copies for `v3` parity check).
   - Warm-up starts `2007-05-30` (`>= 62` aligned sessions before `2007-09-04`, verified `67` XNYS sessions through `2007-08-31`); Active window = **`2007-09-04..2026-11-27`** (`4,840` XNYS sessions).
   - Integrity rules (`v5/generate_integrity_report.py`): strict 1-to-1 date alignment across all 4 tickers, zero `NaN` / non-positive prices, `high >= max(open, close) >= min(open, close) >= low` sanity, `adj_open` ratio match `|adj_open / adj_close - raw_open / raw_close| <= 1e-4` (relative), zero flatline 20-day windows (`σ_basket > 1e-12`), plus **automated Tiingo-vs-Yahoo parity verification** (`P99 <= 5 bps` and missing-dividend logging).
2. **`PRE_ETF_OOS` (45-Year Unseen Pre-ETF Baseline, Zero API Key):**
   - Series: Kenneth French daily `Mkt-RF + RF` (`EQ`) + FRED `DGS10` transformed via Harvey et al. (2018) Exhibit 1 semiannual par-bond daily repricing (`BD10Y`) + FRED `DTB3` daily T-bill return `(DTB3[t-1] / 100.0) * (dt_days / 365.0)` (`TBILL3M`, forward-filled over isolated bond/equity holidays).
   - Causal daily close-to-close accounting (`open == prev_close`, cost `3 bps`/side on rebalance open prior to day `t`'s return, `signal_date = dates[d_idx - fill_delay]`).
   - Warm-up `1962-01-03..1962-03-30`; Active window = **`1962-04-02..2007-12-31`** (strictly pre-2008). Base risky weights: `{"EQ": 0.625, "BD10Y": 0.375}`.
3. **`UCITS_MIRROR` (Deployable Ireland Accumulating UCITS Check, Diagnostic):**
   - Tickers: `CSPX.L`, `IDTM.L`, `IGLN.L`, `IB01.L` (all USD-denominated on LSE/`XLON`).
   - Warm-up `2019-02-20..2019-05-31` (`69` XLON sessions); Active window = **`2019-06-03..2026-11-27`**. Zero FX mismatch. Note: LSE Yahoo data only runs through Yahoo's UCITS feed; any non-trading holiday misalignment between LSE tickers is resolved by exact inner date intersection across all 4 UCITS tickers logged explicitly in `v5/integrity_metrics.json`.

### 3.2 Sealed One-Shot Gate Governance (Bailey & López de Prado 2014)
- **Zero real data in `v5/tests/`:** All unit, causal, accounting, and mutation tests run on 100% synthetic data only.
- **Zero strategy evaluation before Gate 1A + Gate 1B pass:** `TIINGO_API_KEY` is never committed or hardcoded; Gate 1B fetches via `TIINGO_API_KEY` environment variable (via secure GitHub Actions workflow `.github/workflows/v5_gate1b_fetch.yml` or local `.env`) and locks every CSV hash in `v5/data/MANIFEST.json`.
- **Single-Shot Gate 2 Run (`v5/run_grid.py`):** Refuses to silently overwrite existing `v5/results/` without explicit override; updates append-only `v5/TRIAL_LEDGER.json` (`M = 113 + 9 = 122`).

---

## 4. Binding Gate 2 Pass/Fail Criteria (`v5/scorer.py`, `V5-DEC-9`)

Let `SCORER_EPS = 1e-12`:

| Gate | Scope | Threshold | Pass Rule |
|---|---|---|---|
| **C1** (Drawdown Cap) | `MAIN` Centre `(8% / 40d)` | `Max DD <= 15.0%` | `centre_max_dd <= 0.15 + 1e-12` |
| **C2a** (Centre Beats Benchmark) | `MAIN` Centre `(8% / 40d)` | `CAGR gap <= 0.00 pp` vs. matched static `50/30/20 + BIL` | `bracket_ok` AND `centre_cagr_gap_pp <= 0.0 + 1e-12` |
| **C2b** (`3×3` Plateau) | All 9 `MAIN` grid variants | `>= 7 / 9` variants pass (`Max DD <= 18%` AND `CAGR gap <= 1.00 pp`) | `n_plateau_pass >= 7` |
| **C3** (UCITS-Ready Turnover) | `MAIN` Centre `(8% / 40d)` | Annualized two-way turnover `<= 150%/yr` | `centre_turnover <= 1.50 + 1e-12` |
| **C4a** (Late-Fill Stress) | `MAIN` Centre, `fill_delay = 2`, `3 bps` | `Max DD <= 16.0%` AND `CAGR gap <= 0.50 pp` (`DEC-4` fixed $\alpha^*$) | Both `<=` limits `+ 1e-12` |
| **C4b** (2× Cost Stress) | `MAIN` Centre, `fill_delay = 1`, `6 bps` | `Max DD <= 16.0%` AND `CAGR gap <= 0.50 pp` (`DEC-4` fixed $\alpha^*$) | Both `<=` limits `+ 1e-12` |
| **C5** (45-Yr Pre-ETF OOS) | `PRE_ETF_OOS` `(8% / 40d)` (`1962-04-02..2007-12-31`) | Cuts Max DD below `100%` static `62.5/37.5` AND Excess SR `> 0` | `v5_dd < static_dd - 1e-12` AND `v5_ex_sr > 0.0` |
| **Tie Tripwire** | Top-3 DD episodes on `MAIN` centre & static `50/30/20` | `min_adjacent_depth_diff > 1e-9` | `CLEAR` |

**Global Gate 2 Verdict (`V5-C7`):**
- **`PASS — DEPLOY TO PAPER TRADING (STAGE 0 FIRST)`:** Iff **ALL** of `C1`, `C2a`, `C2b`, `C3`, `C4a`, `C4b`, `C5`, and `Tie Tripwire` pass simultaneously. Otherwise **`FAIL — REJECT`** (no post-hoc retuning).

---

## 5. Informational Diagnostics (`V5-D1` to `V5-D7`)

1. **`V5-D1` Cumulative `DSR` & `DIR`:** Excess-over-`BIL` DSR and Active DIR at `M ∈ {9, 122}` (with `1/(T-1)` sampling floor and `prior_v_ann ∈ {0.10, 0.25, 0.50}`, raw Pearson kurtosis `gamma_4`, non-annualized daily units, and `N_hat <= 2.0` single-trial PSR fallback warning).
2. **`V5-D2` Direct Statistical Tests:** Jobson–Korkie–Memmel `ΔSR` (`z`, `p`) and DeMiguel `ΔCER (pp)` (`γ ∈ {2, 5, 10}`) vs. `100%` static `50/30/20`, `100% SPY`, and matched static benchmark.
3. **`V5-D3` Sub-Periods, LOCO & Top-3 Episodes:** `2007–2009` GFC, `2010–2019` (incl. `2011–2017` ZIRP), `2020–2026` (incl. `2022–2026` Inflation/Rate Shock), Leave-One-Crisis-Out (`ex_gfc`, `ex_covid`, `ex_2022`), plus Top-3 equity/static drawdown episodes (`DEC-2`/`DEC-6`).
4. **`V5-D4` Carver NTZ-Edge vs. Center-Rebalance Ablation & 21-Offset Timing-Luck Check:** Quantifies exact turnover & CAGR savings of edge-rebalancing vs. center-rebalancing, and sweeps all `21` offsets of `periodic_21d` (report min/max/IQR of CAGR and Max DD) plus monthly calendar check.
5. **`V5-D5` Head-to-Head vs. Frozen `v3 SPY (8%/40)` & Stage-1 Bond Substitutes:** Overlap `2007-09-04..2026-11-05` comparison of CAGR, Max DD, Excess SR, Calmar, Turnover, `2022` drawdown, `BIL` vs. `SGOV` (`2020-06..2026-11`), and `BIL` vs. `SHY` (`2007-09..2026-11`).
6. **`V5-D6` USD Ireland UCITS Mirror (`CSPX.L / IDTM.L / IGLN.L + IB01.L`):** Full `2019-06-03..2026-11-27` simulation (report USD LSE CAGR, Max DD, Excess SR, Turnover, and direct comparison to US tickers over exact same dates).
7. **`V5-D7` Track F Real-Money Deployment Audit (`\$200 / \$10,000 / \$25,000 / \$60,000`):** Exact ticket-fee + spread + PH dividend WHT (`25%` vs `15%/0%` UCITS) simulation from `v5`'s actual historical trade ledger.

---

## 6. Paper-Trading & Deployment Gates (Post-Gate-2 Only)

- **Stage 0 — Live Shadow Run (`>= 20` trading days, zero real or paper orders):** Automated daily workflow logging live `v5` signals vs. independent replay parity (`max_weight_diff <= 1e-6`), zero missed trading days, plus `SGOV`/`BIL` substitution telemetry.
- **Stage 1 — Alpaca Live Paper Orders (`63` trading days, `\$200` simulated fractional-share testbed + limit/fractional execution checks):** Verify live fill slippage `<= 5 bps`/side mean (`<= 10 bps` rolling 20-fill stop trigger), zero unhandled exceptions, and clean PH-resident onboarding/funding confirmation (`F1`).
- **Real Capital Escalation Rule:** Deploy starting **`10,000 PHP (~$200 USD)`** on Alpaca US ETFs (`SPY / IEF / GLD / SGOV`) strictly after Stage 0 + Stage 1 PASS + owner sign-off; graduate core capital to **IBKR Pro + USD Ireland Accumulating UCITS (`CSPX.L / IDTM.L / IGLN.L / IB01.L`)** at the Track F cost crossover (`~\$15k–\$25k`) and strictly before the `\$60,000` US Estate Tax threshold.

---

## 7. Isolated `v5/` Architecture & Commands

```text
Genesis/
├── SPEC_v5.0.md                      # Frozen specification
├── .github/workflows/
│   └── v5_gate1b_fetch.yml           # Read-only Tiingo/Yahoo/FRED/LSE Gate 1B data lock (uses TIINGO_API_KEY secret)
└── v5/                               # 100% isolated from v2/, v3/, v4/, and data_foundation/
    ├── requirements.txt              # Pinned & supply-chain-audited deps (soupsieve==4.1.3)
    ├── TRIAL_LEDGER.json             # Append-only cumulative ledger (v1..v4 M=113 -> v5 M=122)
    ├── data/                         # Populated at Gate 1B only with SHA-256 MANIFEST.json
    ├── validation.py                 # Fail-closed finite/date/bool/schema validators (ZERO_STD_EPS=1e-12)
    ├── data_loader.py                # SHA-256 verified CSV loader + strict alignment
    ├── fetch_data.py                 # Deterministic Tiingo + Yahoo + FRED/KF + LSE UCITS fetcher
    ├── generate_integrity_report.py  # Dual-vendor parity + integrity report generator (zero returns math)
    ├── portfolio_signal.py           # Stage-1 fixed basket + Stage-2 zero-mean RMS vol dial
    ├── portfolio_engine.py           # Two-step daily engine + Carver NTZ edge-rebal + periodic_21d
    ├── benchmark.py                  # Matched static 50/30/20 + BIL bisection solver
    ├── metrics.py                    # CAGR, MaxDD, turnover, Excess SR, Sortino, Calmar, CVaR, Vol-of-Vol
    ├── episodes.py                   # DEC-2/DEC-6 top-3 drawdown episodes + 1e-9 tie tripwire
    ├── v3_reference.py               # Self-contained v3 SPY (8%/40) parity leg (zero v3 imports)
    ├── pre_etf_oos.py                # 1962-2007 FRED/Ken French causal close-to-close runner (Criterion 5)
    ├── diagnostics.py                # V5-D1 through V5-D7 (DSR/DIR, JKM, CER, Track F, UCITS mirror)
    ├── scorer.py                     # Binding Gate 2 scorer (C1-C5 + Tie Tripwire)
    ├── run_grid.py                   # Single-shot frozen runner + report + append-only ledger writer
    ├── results/                      # Created ONLY during Gate 2 run
    └── tests/                        # 100% synthetic TDD, causal, simplex, and mutation tests
```

- **Canonical Commands:**
  - Gate 1A synthetic tests: `python -B -m pytest -q -p no:cacheprovider v5/tests`
  - Gate 1B data lock & integrity: `python -B -m v5.fetch_data && python -B -m v5.generate_integrity_report`
  - Gate 2 single frozen run: `python -B -m v5.run_grid`

---

## 8. Pre-Registered Top 4 Structural Risks

1. **Higher Interest-Rate Sensitivity than `v3` (`30%` `IEF`):** Unlike `v3` (`SHY` short duration), `IEF` (7–10Y Treasuries) loses money when yields surge (1962–1981, 2022–2026). Mitigation: Stage-2 basket volatility dial shrinks exposure into `BIL` when equities and bonds fall together (`Criterion 5` tests 1962–1981 directly!).
2. **Gold (`20%` `GLD`) Multi-Decade Sideways Drag:** Gold pays zero yield and endured a `-45%` drawdown (`2011–2015`). Mitigation: Capped at `20%` Stage-1 weight, tested directly against `100%` `50/30/20` and `v3` (`SPY/SHY`).
3. **US ETF `BIL` Inception Cutoff (`2007-05-30`):** ETF history misses 2000–2002 Dot-Com. Mitigation: Binding `Criterion 5` covers 1962–2007 (`1962–1981` stagflation + `1987` crash + `2000–2002` Dot-Com).
4. **Ex-Dividend Retroactive Adjustment & Alpaca Fractional Tracking:** `SPY`, `IEF`, and `BIL`/`SGOV` distribute dividends regularly; live execution on `\$200` relies on `\$1` fractional shares (`SGOV`) and must confirm `20-day` Stage 0 parity before any real order.

---

## 9. Out of Scope (Deferred to Future Specs)

- **`Simple Markowitz` (`Option 2`) or Equity `LO-MED` Trend Overlay (`Option 3`):** Deferred strictly to a potential future `v6` only if `v5` reveals insufficient Sharpe or needs a trend overlay.
- **IBKR Gateway / Automated LSE UCITS Execution Adapter:** Deferred until personal capital approaches the `\$15k–\$25k` UCITS migration threshold.
- **Automated Dividend / Tax-Loss Re-Routing Engine:** Deferred beyond V5 initial live Stage 1 deployment.
