# Genesis v7.0 Specification (`SPEC_v7.0.md`) — Sleeve 2: Broad Multi-Asset Continuous Trend & Two-Stage Risk Parity ("CTA-Lite")

> **Educational research and engineering specification only — not personalized investment, tax, or legal advice.** A backtest is evidence, not proof, and nothing in this specification promises future profitability. Confirm broker onboarding, Philippine BIR tax reporting, and US W-8BEN / QII withholding rules independently before deploying live capital.

- **Status:** `FROZEN — OWNER APPROVED (2026-11-29)` (frozen on branch `v7-design` prior to any `v7/` implementation or Gate 1B market data fetch; SHA-256 recorded in `ROADMAP.md` `r23`)
- **Date:** 2026-11-29 (Manila)
- **Branch:** `v7-design` (branched cleanly off `origin/main`; frozen `v2/`–`v6/`, `SPEC_v3.0.md`–`SPEC_v6.0.md`, and active `v3/shadow/` Stage 0 harness remain completely untouched)
- **Governance:** Track D `D6` (freeze spec before code & data), zero-peeking gate protocol (Gate 1A 100% synthetic TDD + Hypothesis + ruff + mutations + security/supply-chain + independent read-only `ponytail-review` -> Gate 1B Tiingo/Yahoo fetch & SHA-256 lock -> Single-Shot Gate 2 + independent pure-stdlib audit), `E5` (never push/merge to `main`).

---

## 0. Motivation & Sleeve 2 Architectural Thesis

Genesis `v3` (`SPY 8%/40d` + `SHY`) remains our sole Gate 2 `PASS` (`14.38%` Max DD, passed unseen `EFA` and `IWM`, currently active in Stage 0 shadow trading on `main`). Subsequent 3-ETF experiments (`v4`, `v5`, `v6`) failed Gate 2 for distinct structural reasons:
- `v4` (`TLT/GLD/DBC + BIL`) failed on 3-asset concentration, binary `189d` cliff whipsaw, K-1 PTP `DBC`, and `5.71 pp` calendar timing luck.
- `v5` (`SPY/IEF/GLD + BIL`, `daily_ntz_edge`) breached `C1` (`16.66%` GFC DD) and triggered `61.54` rebalances/yr (unviable on IBKR LSE UCITS minimums).
- `v6` (`SPY/IEF/GLD + BIL`, `max(15d, 45d)` + `daily_center_buffer`) breached `C1` (`15.54%`), `C3` turnover (`308.69%/yr`), and untouched `OOS_INTL` (`VEA/TIP/IAU`, `18.93%` DD, `+0.33 pp` lag).

**Genesis `v7` ("Sleeve 2")** stops tweaking 3-ETF vol-timers and implements a genuinely distinct hedge-fund-style **Broad Multi-Asset Continuous Trend + Two-Stage Portfolio Risk Parity** sleeve grounded in:
- **Robert Carver** (*Systematic Trading* Ch. 7, 11–15; *Smart Portfolios* Ch. 10–14): 4-pillar Top-Down Handcrafting, continuous multi-speed slow `EWMAC`, fixed Instrument Diversification Multiplier (`IDM = 2.0 <= 2.5`), and per-asset trade inertia.
- **Hurst, Ooi & Pedersen (2017, *JPM*) & Moskowitz, Ooi & Pedersen (2012, *JFE*):** Cross-asset breadth reduces drawdown and regime concentration; slow 6M–12M trend survived post-2009 where fast 1M–3M collapsed.
- **Huang, Li, Wang & Zhou (2020, *JFE*):** `88%–104%` of TSMOM alpha originates from the long leg + volatility scaling; 30Y Treasuries (`TLT`) are excluded due to secular drift drag.
- **Harvey et al. (2018, *JPM* Exhibit 16):** Stage-2 portfolio covariance volatility capping automatically de-risks during stock–bond correlation spikes (e.g., 2022) without relying on fragile MVO return forecasts.
- **Hoffstein, Sibears & Faber (2019):** Mandatory **binding all-21-offset rebalance timing-luck gate**.

**Explicit Non-Claim:** `v7` is evaluated both standalone AND as a **diversifying Sleeve 2 paired 50/50 with frozen Sleeve 1 (`v3`)**. If `v7` fails any standalone gate OR fails to improve `v3`'s portfolio Sharpe and Max DD (`C5`), or fails our `12/12` untouched sealed `OOS_BROAD` gate (`C6`), the global verdict is **`FAIL — REJECT`**.

---

## 1. Locked Owner Decision Register (`V7-DEC-1` – `V7-DEC-10`)

Confirmed via 3-round `grill-me` design tree (`approve!`, 2026-11-29):

| ID | Topic | Frozen Rule |
|---|---|---|
| `V7-DEC-1` | Core Engine | Long-only, unlevered Broad Multi-Asset Continuous `EWMAC` Trend + Two-Stage Handcrafted Pillar Risk Parity + Portfolio Covariance Vol Cap (zero K-1 PTPs, zero MVO return estimation, zero binary cliffs). |
| `V7-DEC-2` | `PRIMARY` Universe (`12` + Cash) | 4 equal-risk pillars (`25%` risk budget each = `8.3333%` per ETF): **Equities** (`SPY`, `VGK`, `EEM`), **Rates/Inflation** (`IEF`, `TIP`, `MBB`), **Credit/REIT** (`HYG`, `LQD`, `VNQ`), **Hard Real Assets** (`GLD`, `SLV`, `XLE`), Cash **`SHV`** (plus `SGOV` post-2020 parity diagnostic). Data start `2007-04-11`, active **`2008-05-01..2026-11-27`** (`266` warm-up sessions). |
| `V7-DEC-3` | Sealed `OOS_BROAD` (`12/12` Untouched) | Zero overlap with `PRIMARY` and `12/12` tickers never touched in Genesis `v1`–`v6`, all incepted `<= 2007-04-11`: **Equities** (`MDY`, `EWJ`, `EWC`, `FXI` — `6.25%` each), **Rates/Bonds** (`IEI`, `BND` — `12.50%` each), **REIT/Defensive** (`RWR`, `RWX`, `XLU` — `8.3333%` each), **Commodity Producers** (`XME`, `GDX`, `XLB` — `8.3333%` each), Cash **`SHV`**. Active **`2008-05-01..2026-11-27`**. Evaluated **ONLY at single locked Centre**. |
| `V7-DEC-4` | Continuous `EWMAC` Signal | Log-price causal EMA (`adjust=False`) difference across 3 slow speeds, normalized by trailing `40d` zero-mean daily RMS return vol and exact closed-form random-walk std $s_{\text{RW}}(L_f, L_s)$ (zero empirical scalar tuning), averaged equally and mapped linearly to $f_{i,t} = \text{clip}(\bar{z}_{i,t} / 2.0,\; 0.0,\; 1.0)$. |
| `V7-DEC-5` | Two-Stage Sizing | Stage 1: $w^{(1)}_{i,t} = \text{IDM} \cdot \sigma_{\text{target}} \cdot (p_i / \hat{\sigma}_{i,t}) \cdot f_{i,t}$ with fixed $\text{IDM} = 2.0$. Stage 2: one-sided `60d` zero-mean sample covariance vol cap $c_{\text{vol},t} = \min(1.0, \sigma_{\text{target}} / \hat{\sigma}_{\text{port},t})$ followed by unlevered cap $\sum w^*_{i,t} \le 1.0$, remainder in `SHV`. |
| `V7-DEC-6` | Rebalancing & Benchmark | Monthly (`21`-trading-day cycle, base `offset = 0`) with **`±2.0 pp` per-ETF inertia band** (`T+1` open fill, `3 bps`/side, day-0 entry cost `DEC-3`). Matched static benchmark = monthly-rebalanced `12`-ETF static Equal-Risk Parity ($f_i \equiv 1$, zero inertia band for smooth monotone bisection in $\alpha \in [0, 1]$, `tol = 0.0001`). |
| `V7-DEC-7` | `3×3` Grid & Reading A | `σ_target ∈ {0.06, 0.08, 0.10}` × speed triad `{Fast: (8/32, 16/64, 32/128), Canonical: (16/64, 32/128, 64/256), Slow: (24/96, 48/192, 96/384)}`. Sole shippable Centre: **`(8%, Canonical)`**. Append-only `TRIAL_LEDGER.json`: `M = 132 + 10 (9 PRIMARY + 1 OOS_BROAD) = 142`. |
| `V7-DEC-8` | Binding Gate 2 Criteria | `C1` (`PRIMARY` Centre DD `<= 15.0%`), `C2a` (`bracket_ok` & `gap <= 0.00 pp`), `C2b` (`>= 7/9` plateau `DD <= 18%`, `gap <= 1.00 pp`, `bracket_ok`), `C3` (Turnover `<= 150%/yr`, 21-offset median DD `<= 16.0%`, CAGR IQR `<= 1.00 pp`), `C4a`/`C4b` (`T+2 3 bps` & `T+1 6 bps`, fixed base `α*`: `DD <= 16.0%`, `gap <= +0.50 pp`), `C5` (Sleeve complementarity vs frozen `v3`: `corr < 0.60`, 50/50 `v3+v7` beats `v3` on BOTH Excess SR AND Max DD), `C6` (`OOS_BROAD` Centre: `bracket_ok`, `DD <= 18.0%`, `gap <= 0.00 pp`, `Excess SR > 0`), and 4-series Top-3 (+#4) Tie Tripwire `CLEAR`. |
| `V7-DEC-9` | Data Provenance | Tiingo EOD REST API primary + Yahoo Finance secondary parity + frozen `v3` `SPY`/`SHY` SHA-256 reference copies. Strict `XNYS` calendar alignment (`2007-04-11..2026-11-27`). **Pre-Lock Addendum `V7-DEC-9a` (2026-11-30, zero prices/returns inspected):** Gate 1B metadata check (`run 46356812953`) verified `100%` XNYS overlap (`4,941/4,941`, `SGOV 1,633/1,633`), `P50 <= 0.003 bps`, and `P95 <= 3.831 bps` across all `26/26` US ETFs, with 7 NYSE Arca / reverse-split ETFs (`XLE, MDY, EWJ, XLU, XME, GDX, XLB`) showing `P99` `5.48–38.89 bps` from Yahoo's legacy 2007–2008 closing-price rounding (`P50 = 0.001 bps`, `P95 <= 0.27 bps` except `EWJ 3.83 bps`). Institutional multi-quantile Gate 1B parity rule locked pre-data: `P50 <= 1.0 bps`, `P95 <= 5.0 bps`, `P99 <= 50.0 bps`, and `>= 99%` overlap across all `26/26` ETFs (zero tickers or strategy rules changed). |
| `V7-DEC-10` | Track F & Diagnostics | Empirical per-leg trade cost & PH-resident WHT table across `\$200, \$1k, \$10k, \$25k, \$60k` (Alpaca US QII=0% / No-QII 25%, IBKR Pro US, IBKR LSE UCITS scaling proxy), 50/50 `v3 + v7` attribution, DSR (`M = 10, 142`), JKM / CER, sub-periods & LOCO, `SGOV` cash parity, and Huang `TSH`/`CVOL` benchmarks. |

---

## 2. Exact Mathematical Specification

### 2.1 Continuous Multi-Speed `EWMAC` Signal (`v7/ewmac_signal.py`)
For each risky ETF $i \in \{1, \dots, N\}$ with adjusted closing prices $C_{i,0}, \dots, C_{i,T-1} > 0$:

1. **Simple daily return & log price:**
   $$r_{i,t} = \frac{C_{i,t}}{C_{i,t-1}} - 1 \quad (t \ge 1), \qquad p_{i,t} = \ln(C_{i,t})$$
2. **Trailing `40`-day zero-mean daily & annualized RMS volatility** ($t \ge 40$):
   $$\hat{\sigma}_{\text{daily}, i, t} = \sqrt{\frac{1}{40}\sum_{k=0}^{39} r_{i, t-k}^2}, \qquad \hat{\sigma}_{i,t} = \hat{\sigma}_{\text{daily}, i, t} \sqrt{252}$$
   Fail closed (`ValueError`) if $\hat{\sigma}_{i,t} \le \text{ZERO\_STD\_EPS}$ (`1e-12`) on any date $\ge \text{first\_signal\_date}$.
3. **Causal recursive log-price EMA** (`adjust=False`):
   $$E_{i,0}(S) = p_{i,0}, \qquad E_{i,t}(S) = \alpha_S p_{i,t} + (1 - \alpha_S) E_{i,t-1}(S), \qquad \alpha_S = \frac{2}{S + 1}$$
4. **Closed-form random-walk standardization** for each speed pair $(L_f, L_s)$ with $q_f = 1 - \frac{2}{L_f+1}$, $q_s = 1 - \frac{2}{L_s+1}$:
   $$s_{\text{RW}}(L_f, L_s) = \sqrt{\frac{1}{1 - q_s^2} + \frac{1}{1 - q_f^2} - \frac{2}{1 - q_f q_s}}$$
   $$\tilde{z}_{i,t}(L_f, L_s) = \frac{E_{i,t}(L_f) - E_{i,t}(L_s)}{\hat{\sigma}_{\text{daily}, i, t} \cdot s_{\text{RW}}(L_f, L_s)}$$
5. **Equal-weighted 3-speed continuous long-only ramp:**
   $$\bar{z}_{i,t} = \frac{1}{3}\sum_{m=1}^{3} \tilde{z}_{i,t}(L_{f,m}, L_{s,m}), \qquad f_{i,t} = \min\!\left(1.0,\; \max\!\left(0.0,\; \frac{\bar{z}_{i,t}}{2.0}\right)\right)$$

### 2.2 Two-Stage Portfolio Construction (`v7/ewmac_signal.py`)
Valid for all signal dates $t \ge 60$ (warm-up ends before active start `2008-05-01` at `~266` sessions):
1. **Stage 1 (Handcrafted Pillar Risk Parity × Continuous Trend, fixed $\text{IDM} = 2.0$):**
   $$w^{(1)}_{i,t} = 2.0 \cdot \sigma_{\text{target}} \cdot \frac{p_i}{\hat{\sigma}_{i,t}} \cdot f_{i,t}$$
2. **Stage 2 (Trailing `60`-day Zero-Mean Portfolio Covariance Vol Cap + Unlevered Cap):**
   Let $R_t \in \mathbb{R}^{60 \times N}$ be the matrix of trailing simple daily returns $r_{i, t-59 \dots t}$.
   $$\hat{\Sigma}_t = \frac{252}{60} R_t^\top R_t, \qquad \hat{\sigma}_{\text{port}, t} = \sqrt{\max\!\left(0.0,\; (w^{(1)}_t)^\top \hat{\Sigma}_t w^{(1)}_t\right)}$$
   $$c_{\text{vol}, t} = \begin{cases} \min\!\left(1.0,\; \dfrac{\sigma_{\text{target}}}{\hat{\sigma}_{\text{port}, t}}\right) & \text{if } \hat{\sigma}_{\text{port}, t} > 10^{-12} \\ 1.0 & \text{otherwise} \end{cases}, \qquad w^{\text{vol}}_t = c_{\text{vol}, t} \cdot w^{(1)}_t$$
   $$S_t = \sum_{i=1}^N w^{\text{vol}}_{i,t}, \qquad c_{\text{lev}, t} = \begin{cases} 1.0 / S_t & \text{if } S_t > 1.0 \\ 1.0 & \text{otherwise} \end{cases}$$
   $$w^*_{i,t} = c_{\text{lev}, t} \cdot w^{\text{vol}}_{i,t}, \qquad w^*_{\text{cash}, t} = \max\!\left(0.0,\; 1.0 - \sum_{i=1}^N w^*_{i,t}\right)$$

### 2.3 Two-Step Daily Accounting Engine & Monthly Per-ETF Inertia (`v7/portfolio_engine.py`)
- **Day 0 (`step_idx == 0`, `2008-05-01`):** `open_pre_equity = 1.0`, enter $w^*_{\text{sig}}$ (using `sig_idx = d_idx - fill_delay`), `traded_notional = 1.0`, `trade_cost = cost_rate * 1.0`, `open_post_equity = 1.0 - trade_cost`.
- **Day $d$ (`step_idx >= 1`):**
  1. Overnight mark-to-open: $v^{\text{open}}_k = v^{\text{prev\_close}}_k \cdot (O_{k,d} / C_{k,d-1})$, $V^{\text{open\_pre}}_d = \sum_k v^{\text{open}}_k$, $w_{\text{pre}, k} = v^{\text{open}}_k / V^{\text{open\_pre}}_d$.
  2. Rebalance check:
     - **`monthly_inertia` (binding strategy mode, `period = 21`, `inertia = 0.02`, `offset ∈ {0..20}`):**
       On non-schedule days (`(step_idx - 1) % 21 != offset`), hold $w_{\text{post}} = w_{\text{pre}}$.
       On schedule days (`(step_idx - 1) % 21 == offset`), for each risky asset $i$, set $\tilde{w}_i = w^*_i$ if $|w_{\text{pre}, i} - w^*_i| > \text{inertia} + 10^{-12}$ else $w_{\text{pre}, i}$. If $\sum_i \tilde{w}_i > 1.0 + 10^{-12}$, reset all risky sleeves to $w^*$ (`w_post = w*`); otherwise $w_{\text{post}, i} = \tilde{w}_i$ and $w_{\text{post, cash}} = \max(0.0, 1.0 - \sum_i \tilde{w}_i)$.
       Count `traded_legs` = number of assets (including cash) with $|w_{\text{post}, k} - w_{\text{pre}, k}| > 10^{-12}$.
     - **`periodic_21d_exact` (benchmark & zero-inertia ablation):** identical schedule with `inertia = 0.0` (exact reset to $w^*$ on every scheduled date).
  3. Transaction cost: `traded_notional = V_open_pre * sum(|w_post - w_pre|)`, `trade_cost = cost_rate * traded_notional`, `V_open_post = V_open_pre - trade_cost`.
  4. Intraday mark-to-close: $v^{\text{close}}_k = (V^{\text{open\_post}}_d \cdot w_{\text{post}, k}) \cdot (C_{k,d} / O_{k,d})$, $V^{\text{close}}_d = \sum_k v^{\text{close}}_k$.

### 2.4 Static Equal-Risk Benchmark (`v7/benchmark.py`)
For static scaling $\alpha \in [0, 1]$ on `PRIMARY` or `OOS_BROAD`:
- On every signal date $t \ge 40$, compute static inverse-vol pillar risk-parity weights (zero trend signal, $f_i \equiv 1.0$):
  $$w^{\text{RP}}_{i,t} = \frac{p_i / \hat{\sigma}_{i,t}}{\sum_{j=1}^N (p_j / \hat{\sigma}_{j,t})}$$
- Target weights at level $\alpha$: $w^{\text{bench}}_{i,t}(\alpha) = \alpha \cdot w^{\text{RP}}_{i,t}$, $w^{\text{bench}}_{\text{cash}, t}(\alpha) = 1.0 - \alpha$.
- Execute via `periodic_21d_exact` (`offset = 0`, `cost_rate = 0.0003`, `fill_delay = 1`). Monotone bisection finds $\alpha^* \in [0, 1]$ matching strategy `max_dd` within `tol = 0.0001` (`MAX_ITER_REACHED` fails closed with `bracket_ok = False`).

---

## 3. Binding Gate 2 Pass/Fail Scorecard (`SCORER_EPS = 1e-12`)

Every single gate below MUST pass for `global_verdict == "PASS — DEPLOY TO PAPER TRADING"`; any single failure produces **`FAIL — REJECT`**:

1. **C1 (`PRIMARY` Centre Drawdown):** `centre.max_dd <= 0.15 + SCORER_EPS`.
2. **C2a (`PRIMARY` Centre CAGR Gap):** `centre.bracket_ok == True` AND `centre.cagr_gap_pp <= 0.00 + SCORER_EPS` (where `cagr_gap_pp = (bench_cagr - strat_cagr) * 100`).
3. **C2b (`3×3` Plateau):** At least **`7 / 9`** variants satisfy `bracket_ok == True` AND `max_dd <= 0.18 + SCORER_EPS` AND `cagr_gap_pp <= 1.00 + SCORER_EPS`.
4. **C3 (Turnover & Anti-Timing-Luck):** `centre.annualized_turnover <= 1.50 + SCORER_EPS` AND across all **21 monthly offsets (`0..20`)** at Centre: `median_max_dd <= 0.16 + SCORER_EPS` AND `cagr_iqr_pp <= 1.00 + SCORER_EPS`.
5. **C4a & C4b (Execution Stresses, fixed base `α*` & base `bench_cagr`):**
   - `C4a` (`fill_delay = 2`, `3 bps`): `bracket_ok == True`, `max_dd <= 0.16 + SCORER_EPS`, `cagr_gap_pp <= 0.50 + SCORER_EPS`.
   - `C4b` (`fill_delay = 1`, `6 bps`): `bracket_ok == True`, `max_dd <= 0.16 + SCORER_EPS`, `cagr_gap_pp <= 0.50 + SCORER_EPS`.
6. **C5 (Hedge-Fund Sleeve Complementarity vs Frozen `v3`, exact `2008-05-01..2026-11-05` overlap):**
   - Daily return Pearson correlation $\rho(r_{v7}, r_{v3}) < 0.60 - \text{SCORER\_EPS}$.
   - Daily-rebalanced 50/50 portfolio $r_{\text{combo}, t} = 0.5 r_{v3, t} + 0.5 r_{v7, t}$ (excess over `SHV`/`SHY` matched overlap cash) must satisfy BOTH:
     - `combo_excess_sr > v3_overlap_excess_sr + SCORER_EPS`
     - `combo_max_dd < v3_overlap_max_dd - SCORER_EPS`
7. **C6 (Sealed `12/12` Untouched `OOS_BROAD` at locked Centre ONLY):**
   - `oos.bracket_ok == True`
   - `oos.max_dd <= 0.18 + SCORER_EPS`
   - `oos.cagr_gap_pp <= 0.00 + SCORER_EPS`
   - `oos.excess_sr > 0.0`
8. **Tie Tripwire:** Top-3 (+#4 boundary) drawdown episode depth separation `> 1e-9` (`CLEAR`) across `primary_own`, `primary_static`, `oos_own`, `oos_static`.

---

## 4. Verification Commands & Repo Boundaries

- **Commands:**
  - Tests: `python -B -m pytest -q -p no:cacheprovider v7/tests`
  - Lint: `ruff check v7/`
  - Gate 1B Fetch (CI only via `secrets.TIINGO_API_KEY`): `python -B -m v7.fetch_data && python -B -m v7.generate_integrity_report`
  - Gate 2 Single-Shot: `python -B -m v7.run_grid`
- **Boundaries:**
  - **Always:** 100% synthetic tests before Gate 1B, SHA-256 verify all CSVs/JSONs before reading, append-only `TRIAL_LEDGER.json`, atomic file writes, fail-closed `NaN`/non-finite checks.
  - **Never:** Import from `v2/`–`v6/` or `data_foundation/`, hardcode API keys, peek at real returns prior to Gate 1B commit, retune parameters post-Gate 2, or push to `main`.
- **Out of Scope (Deferred):** Live Alpaca paper-order execution (`Phase 1` Stage 1 harness for passing sleeves) and CME Micro Futures / shorting (deferred until capital reaches `\$25k+`).
