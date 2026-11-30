# Genesis v8 — Sleeve 2 Low-Turnover Broad Multi-Asset Continuous Trend & Two-Stage Risk Parity (`SPEC_v8.0.md`)

> **Status:** `FROZEN` (Owner approved `V8-DEC-1`–`V8-DEC-9` via 2-round `grill-me`, `yes approve`, 2026-11-30)
> **Branch:** `v8-design` (branched cleanly off `origin/main`; `v2/`–`v7/`, `SPEC_v3.0.md`, and active `v3/shadow/` Stage 0 untouched)
> **Scope:** Solve `v7`'s sole binding failure (`C3` annualized turnover `443.47%/yr` > `150%/yr`, `72.1` legs/yr) from first principles via Carver Proportional Edge-Buffering with Clean Zero-Exit + Minimum Trade Floor + Asymmetric `max(40d, 126d)` Vol Stabilization + Slower Canonical Speed Triad, validated on a **brand-new `12/12` untouched `OOS_V8_GLOBAL` ETF universe** (`C6`) and a **100% USD Accumulating `12`-ETF LSE UCITS Multi-Asset Mirror** (`V8-D7`).

---

## 1. Locked Owner Decision Register (`V8-DEC-1` – `V8-DEC-9`)

| ID | Topic | Frozen Rule |
|---|---|---|
| `V8-DEC-1` | Core Turnover Execution (`monthly_carver_prop_edge`) | Monthly `21`-trading-day cycle (`offset = 0`, `T+1` open fill, `3 bps`/side, day-0 entry cost `DEC-3`). On each rebalance date: (1) **Clean Zero-Exit:** if $w^*_{i,t} \le 10^{-12}$, set $\tilde{w}_i = 0$ unconditionally (bypasses min-trade floor; zero stuck crash exposure); (2) **Proportional Carver Edge Buffer ($b = 0.50$):** for $w^*_{i,t} > 10^{-12}$, clip $w_{i,t}$ to nearest edge of $[(1 - b)\, w^*_{i,t},\; (1 + b)\, w^*_{i,t}]$, and execute **only if** $|\tilde{w}_i - w_{i,t}| \ge 0.02$ (`2.0 pp` minimum trade size); (3) **Buy-Only Simplex Cap:** if $\sum \tilde{w}_i > 1.0$, trim **only buy legs** proportionally to enforce $\sum \tilde{w}_i = 1.0$ without resetting unchanged/sold legs. |
| `V8-DEC-2` | Asymmetric Vol Stabilization | Keep trailing `40d` zero-mean daily RMS return vol for `EWMAC` signal normalization ($z_{i,t}$, preserving exact closed-form random-walk standardization). Use **asymmetric fast-down / slow-up** position-sizing volatility $\hat{\sigma}^{\text{size}}_{i,t} = \max(\hat{\sigma}_{40d, i, t},\; \hat{\sigma}_{126d, i, t})$ and Stage-2 portfolio covariance vol cap $\hat{\sigma}^{\text{port}}_{t} = \max(\hat{\sigma}^{\text{port}}_{60d, t},\; \hat{\sigma}^{\text{port}}_{126d, t})$. Use the identical $\hat{\sigma}^{\text{size}}_{i,t}$ inside the static Equal-Risk Parity benchmark ($f \equiv 1$) for 100% apples-to-apples fairness. |
| `V8-DEC-3` | `3×3` Speed Grid & Sole Shippable Centre | $\sigma_{\text{target}} \in \{0.06, 0.08, 0.10\}$ × speed triads `{Medium: (16/64, 32/128, 64/256), Slow [Centre]: (24/96, 48/192, 96/384), VerySlow: (32/128, 64/256, 128/512)}`. Sole shippable Centre under Reading A: **`(8%, Slow)`**. Append-only `TRIAL_LEDGER.json`: `M = 142 + 10 (9 PRIMARY + 1 OOS_V8_GLOBAL) = 152`. |
| `V8-DEC-4` | `PRIMARY` & Sealed `12/12` Untouched `OOS_V8_GLOBAL` | **`PRIMARY` (`12` ETFs + `SHV`, 4 equal-risk `25%` pillars = `8.3333%` each):** `SPY, VGK, EEM` (Equities), `IEF, TIP, MBB` (Rates/Inflation), `HYG, LQD, VNQ` (Credit/REIT), `GLD, SLV, XLE` (Real Assets) + `SHV` (`SGOV` post-2020 cash parity). **Sealed `OOS_V8_GLOBAL` (`12/12` completely untouched in `v1`–`v7`, `0` overlap with all `42` prior `TRIAL_LEDGER.json` markets, all non-K1 USD ETFs incepted `<= 2007-04-10`, 4 equal-risk `25%` pillars = `8.3333%` each):** **Equities** (`IJR, EWL, EWY`), **Rates/Bonds** (`TLH, BLV, BIV`), **Credit/Pref/REIT** (`IGIB, PFF, IYR`), **Natural Resources** (`IXC, MXI, PHO`) + `SHV` *(Pre-Lock Gate 1A Review Fix: replaced `TLT`, which was spent in `v4`, with untouched `BLV` prior to any data fetch)*. Common window `2007-04-11..2026-11-27` (`266` warm-up sessions), active **`2008-05-01..2026-11-27`** (`4,674` days). `OOS_V8_GLOBAL` evaluated **ONLY at single locked Centre `(8%, Slow)`**. |
| `V8-DEC-5` | 100% USD Accumulating LSE UCITS Diagnostic Mirror (`V8-D7`) | Non-binding diagnostic on `12` verified USD-denominated `0`-dividend Accumulating LSE UCITS ETFs (`2019-02-20..2026-11-27`, active `2020-03-02..2026-11-27`): **Equities (`25%`):** `CSPX.L, IWDA.L, EIMI.L` (`8.3333%` each); **Rates/TIPS (`25%`):** `CBU0.L, IDTP.L, DTLA.L` (`8.3333%` each); **Credit (`25%`):** `LQDA.L, IHYA.L` (`12.50%` each); **Real Assets (`25%`):** `IGLN.L, ISLN.L, IUES.L` (`8.3333%` each); **Cash:** `IB01.L`. Verifies `currency == "USD"` and `0` cash dividends across all `12` tickers + measures real IBKR LSE UCITS economics. |
| `V8-DEC-6` | Strict Binding Gate 2 Criteria (Zero Relaxed Thresholds + New Leg Cap) | `C1` (`PRIMARY` Centre DD `<= 15.0%`), `C2a` (`bracket_ok` & `gap <= 0.00 pp`), `C2b` (`>= 7/9` plateau `DD <= 18%`, `gap <= 1.00 pp`, `bracket_ok`), **`C3` (Two-way Turnover `<= 150.0%/yr`, Ongoing Traded Legs `<= 45.0/yr`, 21-offset median DD `<= 16.0%`, CAGR IQR `<= 1.00 pp`)**, `C4a`/`C4b` (`T+2 3 bps` & `T+1 6 bps`, fixed base `α*`: `DD <= 16.0%`, `gap <= +0.50 pp`, `bracket_ok`), `C5` (Sleeve complementarity vs frozen `v3`: `corr < 0.60`, 50/50 `v3+v8` strictly beats `v3` on BOTH Excess SR AND Max DD), `C6` (`OOS_V8_GLOBAL` Centre: `bracket_ok`, `DD <= 18.0%`, `gap <= 0.00 pp`, `Excess SR > 0`), and 4-series Top-3 (+#4) Tie Tripwire `CLEAR`. |
| `V8-DEC-7` | Edge-Case Math & Ablations | Formal mathematical theorem guarantees buy-only simplex trim `sum(buys) >= excess` whenever `sum(w_risky) <= 1.0` (zero full-reset fallback). Non-binding diagnostics include zero-buffer ablation (`b=0, min_trade=0`), `40d`-vol ablation, LOCO, `SGOV` cash parity, Huang `TSH`/`CVOL` benchmarks, DSR (`M=10, 152`), JKM/CER, and Track F (`\$200..\$60k`). |
| `V8-DEC-8` | Gate 1B Provenance & Quota Protection | Tiingo EOD primary (`26` US ETFs <= `50 req/hr`, or SHA-256-verified reuse of frozen `v7` `PRIMARY` CSVs when available) + Yahoo Finance multi-quantile secondary parity (`P50 <= 1.0 bps`, `P95 <= 5.0 bps`, `P99 <= 50.0 bps`, `>= 99%` XNYS overlap) + frozen `v3` `SPY`/`SHY` SHA-256 refs + Yahoo LSE UCITS (`12` USD Acc ETFs). Live network fetch strictly gated on `workflow_dispatch` in `.github/workflows/v8_gate1b_fetch.yml`; every `push` runs Gate 1A synthetic tests + offline integrity verification once locked. |
| `V8-DEC-9` | Post-Gate-2 Promotion Governance | `FAIL — REJECT` on any single binding gate closes `v8-design` with zero post-hoc retuning (`main` & `v3` Stage 0 untouched). `PASS — PROMOTE TO STAGE 0` (all 9 gates passed + Independent Pure-Stdlib Gate 2 Audit `VERIFIED`) keeps `main` untouched until explicit owner approval to open a Stage 0 shadow-runner PR (`20` clean trading days for `v8` + `50/50` `v3+v8`), followed by Stage 1 Alpaca Paper Trading (`3` months / `63` trading days) prior to any live capital. |

---

## 2. Exact Mathematical Specification

### 2.1 Continuous Multi-Speed `EWMAC` Signal & Asymmetric Vol (`v8/ewmac_signal.py`)
For each risky ETF $i \in \{1, \dots, N\}$ with adjusted closing prices $C_{i,0}, \dots, C_{i,T-1} > 0$:

1. **Simple daily return & log price:**
   $$r_{i,t} = \frac{C_{i,t}}{C_{i,t-1}} - 1 \quad (t \ge 1), \qquad p_{i,t} = \ln(C_{i,t})$$
2. **Signal-normalization volatility (`40d` zero-mean daily RMS, $t \ge 40$):**
   $$\hat{\sigma}_{\text{daily}, 40, i, t} = \sqrt{\frac{1}{40}\sum_{k=0}^{39} r_{i, t-k}^2}, \qquad \hat{\sigma}_{40, i, t} = \hat{\sigma}_{\text{daily}, 40, i, t} \sqrt{252}$$
3. **Asymmetric position-sizing volatility (`max(40d, 126d)` annualized RMS, $t \ge 126$):**
   $$\hat{\sigma}_{126, i, t} = \sqrt{\frac{1}{126}\sum_{k=0}^{125} r_{i, t-k}^2}\;\sqrt{252}, \qquad \hat{\sigma}^{\text{size}}_{i,t} = \max\!\left(\hat{\sigma}_{40, i, t},\; \hat{\sigma}_{126, i, t}\right)$$
   Fail closed (`ValueError`) if $\hat{\sigma}_{\text{daily}, 40, i, t} \le 10^{-12}$ or $\hat{\sigma}^{\text{size}}_{i,t} \le 10^{-12}$ on any date $\ge \text{first\_signal\_date}$.
4. **Causal recursive log-price EMA (`adjust=False`) & exact closed-form random-walk std:**
   $$E_{i,0}(S) = p_{i,0}, \qquad E_{i,t}(S) = \alpha_S p_{i,t} + (1 - \alpha_S) E_{i,t-1}(S), \qquad \alpha_S = \frac{2}{S + 1}$$
   $$s_{\text{RW}}(L_f, L_s) = \sqrt{\frac{k_f^2}{1 - k_f^2} + \frac{k_s^2}{1 - k_s^2} - \frac{2 k_f k_s}{1 - k_f k_s}}, \qquad k_f = 1 - \alpha_{L_f},\; k_s = 1 - \alpha_{L_s}$$
5. **Standardized 3-speed forecast & linear long-only ramp:**
   $$z_{i,t}^{(m)} = \frac{E_{i,t}(L_{f,m}) - E_{i,t}(L_{s,m})}{\hat{\sigma}_{\text{daily}, 40, i, t}\; s_{\text{RW}}(L_{f,m}, L_{s,m})}, \qquad \bar{z}_{i,t} = \frac{1}{3}\sum_{m=1}^{3} z_{i,t}^{(m)}, \qquad f_{i,t} = \text{clip}\!\left(\frac{\bar{z}_{i,t}}{2.0},\; 0.0,\; 1.0\right)$$

### 2.2 Two-Stage Pillar Risk Parity + Asymmetric Stage-2 Covariance Vol Cap
1. **Stage 1 (Handcrafted Pillar Risk Parity × Trend × fixed $\text{IDM} = 2.0$):**
   $$w^{(1)}_{i,t} = \text{IDM} \cdot \sigma_{\text{target}} \cdot \frac{p_i}{\hat{\sigma}^{\text{size}}_{i,t}} \cdot f_{i,t}, \qquad \sum_{i=1}^N p_i = 1.0$$
2. **Stage 2 (One-Sided Asymmetric `max(60d, 126d)` Zero-Mean Covariance Portfolio Vol Cap + Unlevered Cap):**
   For window $W \in \{60, 126\}$, let $R_{W, t} \in \mathbb{R}^{W \times N}$ be trailing daily returns $[t - W + 1, \dots, t]$:
   $$\hat{\sigma}_{\text{port}, W, t} = \sqrt{\frac{252}{W} \left\| R_{W, t}\, w^{(1)}_t \right\|_2^2}, \qquad \hat{\sigma}_{\text{port}, t} = \max\!\left(\hat{\sigma}_{\text{port}, 60, t},\; \hat{\sigma}_{\text{port}, 126, t}\right)$$
   $$c_{\text{vol}, t} = \begin{cases} \min(1.0,\; \sigma_{\text{target}} / \hat{\sigma}_{\text{port}, t}) & \text{if } \hat{\sigma}_{\text{port}, t} > 10^{-12} \\ 1.0 & \text{otherwise} \end{cases}, \qquad w^{(2)}_{i,t} = c_{\text{vol}, t}\, w^{(1)}_{i,t}$$
   $$w^*_{i,t} = \begin{cases} w^{(2)}_{i,t} / \sum_{j=1}^N w^{(2)}_{j,t} & \text{if } \sum_{j=1}^N w^{(2)}_{j,t} > 1.0 \\ w^{(2)}_{i,t} & \text{otherwise} \end{cases}, \qquad w^*_{\text{cash}, t} = 1.0 - \sum_{i=1}^N w^*_{i,t}$$

### 2.3 Execution Engine (`v8/portfolio_engine.py`, `monthly_carver_prop_edge`)
- Signal computed on close $t - \text{fill\_delay}$ (`fill_delay = 1` base, `2` for `C4a`) executes at **open of active day $t$** (`cost_rate = 0.0003` base, `0.0006` for `C4b`), with Day-0 entry cost `DEC-3`.
- Rebalance schedule: `step == 0` (initial entry to exact $w^*$) and `(step - offset) % 21 == 0` (`offset = 0` base, `0..20` for `C3`).
- On rebalance day (`step >= 1`), given pre-trade drifted risky weights $w_i$ and target risky weights $w^*_i$:
  1. For each risky asset $i = 1, \dots, N$:
     - If $w^*_i \le 10^{-12}$: set $\tilde{w}_i = 0.0$ unconditionally (clean zero-exit).
     - Else: let $L_i = (1 - b)\, w^*_i$, $U_i = (1 + b)\, w^*_i$ ($b = 0.50$). Set
       $$c_i = \begin{cases} L_i & \text{if } w_i < L_i \\ U_i & \text{if } w_i > U_i \\ w_i & \text{otherwise} \end{cases}$$
       Set $\tilde{w}_i = c_i$ if $|c_i - w_i| \ge \delta_{\min}$ ($\delta_{\min} = 0.02$), else $\tilde{w}_i = w_i$.
  2. **Buy-Only Simplex Cap:** If $E = \sum_{i=1}^N \tilde{w}_i - 1.0 > 10^{-12}$:
     Let $B_i = \max(0.0, \tilde{w}_i - w_i)$ and $S_B = \sum_{i=1}^N B_i$. Since $\sum w_i \le 1$, $S_B \ge E$ holds identically (with proportional rescale fallback only for sub-`1e-12` numerical noise):
     $$\tilde{w}_i \leftarrow \tilde{w}_i - E \cdot \frac{B_i}{S_B}$$
  3. Set cash weight $\tilde{w}_{\text{cash}} = \max(0.0, 1.0 - \sum_{i=1}^N \tilde{w}_i)$, trade cost $= \text{cost\_rate} \cdot \sum_{k=1}^{N+1} |\tilde{w}_k - w_k|$, and count ongoing traded legs $= \sum_{k=1}^{N+1} \mathbf{1}\{|\tilde{w}_k - w_k| > 10^{-9}\}$.

### 2.4 Static Equal-Risk Benchmark (`v8/benchmark.py`)
For static scaling $\alpha \in [0, 1]$ on `PRIMARY` or `OOS_V8_GLOBAL`:
- Uses identical asymmetric sizing vol $\hat{\sigma}^{\text{size}}_{i,t} = \max(\hat{\sigma}_{40, i, t},\; \hat{\sigma}_{126, i, t})$ with $f_i \equiv 1.0$:
  $$w^{\text{RP}}_{i,t} = \frac{p_i / \hat{\sigma}^{\text{size}}_{i,t}}{\sum_{j=1}^N (p_j / \hat{\sigma}^{\text{size}}_{j,t})}, \qquad w^{\text{bench}}_{i,t}(\alpha) = \alpha \cdot w^{\text{RP}}_{i,t}, \qquad w^{\text{bench}}_{\text{cash}, t}(\alpha) = 1.0 - \alpha$$
- Executed via `periodic_21d_exact` (`offset = 0`, `cost_rate = 0.0003`, `fill_delay = 1`). Monotone bisection finds $\alpha^* \in [0, 1]$ matching strategy `max_dd` within `tol = 0.0001` (fails closed `bracket_ok = False` if unbracketed or `MAX_ITER_REACHED`).

---

## 3. Tech Stack, Commands, Project Structure & Boundaries

- **Tech Stack:** Python `3.12`, pinned `v8/requirements.txt` (same audited 0-advisory pins as `v7`: `numpy==2.4.6`, `pandas==3.1.1`, `exchange-calendars==4.13.2`, `toolz==1.2.0`, `curl-cffi==0.17.0`, `yfinance==1.8.0`, `pytest==9.2.0`, `hypothesis==6.170.24`, etc.).
- **Commands:**
  - Lint: `ruff check v8/`
  - Gate 1A Synthetic Tests: `python -B -m pytest -v -p no:cacheprovider v8/tests`
  - Gate 1B Fetch (CI `workflow_dispatch` only): `python -B -m v8.fetch_data && python -B -m v8.generate_integrity_report`
  - Gate 1B Offline Verify: `python -B -m v8.generate_integrity_report`
  - Gate 2 Single-Shot Run: `python -B -m v8.run_grid`
- **Project Structure:**
  - `SPEC_v8.0.md` — Frozen specification
  - `v8/` — Strictly self-contained package (`zero` runtime imports from `v2/`–`v7/` or `data_foundation/`): `validation.py`, `data_loader.py`, `ewmac_signal.py`, `portfolio_engine.py`, `benchmark.py`, `metrics.py`, `episodes.py`, `v3_reference.py`, `scorer.py`, `diagnostics.py`, `fetch_data.py`, `generate_integrity_report.py`, `run_grid.py`, `requirements.txt`, `TRIAL_LEDGER.json`, `tests/`
  - `.github/workflows/v8_gate1b_fetch.yml` — Dispatch-gated Tiingo fetch + automatic push Gate 1A tests & offline Gate 1B verification
- **Boundaries:**
  - **Always:** TDD synthetic tests first (RED -> GREEN), Hypothesis property tests, isolated mutation tests, independent read-only Gate 1A `ponytail-review` (`Verdict: Ship.`) BEFORE Gate 1B data lock, independent read-only Pure-Python-Stdlib Gate 2 Audit (`GATE 2 AUDIT: VERIFIED`) BEFORE close-out.
  - **Never:** Peek at `OOS_V8_GLOBAL` or UCITS returns before Gate 1B lock, retune `v8` after Gate 2, hardcode secrets (`TIINGO_API_KEY` via GitHub Secrets only), import from `v2/`–`v7/`, or push/merge to `main`.
- **Out of Scope (Deferred):** Live brokerage order routing, Stage 0 `v8` shadow runner (gated on `PASS` + owner PR approval), Sleeve 3 Carry / Yield-Curve strategy.
