# Genesis v9 — Sleeve 2 Symmetric Boyd L1 Turnover-Budget Broad Multi-Asset Trend (`SPEC_v9.0.md`)

> **Status:** `FROZEN` (Owner approved `V9-DEC-1`–`V9-DEC-9` via 2-round `grill-me`, `yes approve`, 2026-11-30)
> **Branch:** `v9-design` (branched cleanly off `origin/main`; `v2/`–`v8/`, `SPEC_v3.0.md`, and active `v3/shadow/` Stage 0 untouched)
> **Scope:** Combine `v7`'s proven `Canonical (16/64, 32/128, 64/256)` multi-asset continuous `EWMAC` + Two-Stage Risk Parity alpha (`8/9` gates passed, `-1.23 pp` `PRIMARY`, `-0.56 pp` `OOS_BROAD`, `50/50` `v3` Sharpe `0.740`) with **Closed-Form Boyd L1 Turnover-Budget Projection (`||w - w_pre||_1 <= τ_norm`) + Deterministic Top-K Leg Cap + One-Sided Systemic Crash Safety Valve** and **Symmetric `50/50` Blended Volatility (`0.5·40d + 0.5·126d`)** — solving BOTH `v7`'s turnover failure and `v8`'s buy-starvation failure cleanly from first principles, validated on a **brand-new `12/12` untouched `OOS_V9_GLOBAL` universe** (`0/62` overlap with `v1`–`v8`) and our `12`-ETF `100%` USD Accumulating LSE UCITS Diagnostic Mirror (`V9-D7`).

---

## 1. Locked Owner Decision Register (`V9-DEC-1` – `V9-DEC-9`)

| ID | Topic | Frozen Rule |
|---|---|---|
| `V9-DEC-1` | Core Execution (`monthly_boyd_l1_topk`) | Monthly `21`-trading-day cycle (`offset = 0`, `T+1` open fill, `3 bps`/side, Day-0 `DEC-3`/`DEC-7` one-side notional `1.0`). Normal months: (1) Symmetric `1.0 pp` dust filter targeting `100%` of $w^*_i$ (never half-clipped; clean zero-exit $w^*_i \le 10^{-12}$ bypasses floor); (2) Deterministic Top-2 risky leg selection sorted by `(-|cand_i - w_pre_i|, i)`; (3) Buy-only simplex cap if $\sum \text{cand}_i > 1.0$; (4) Closed-form convex L1 turnover-budget projection onto $\|w_{\text{new}} - w_{\text{pre}}\|_1 \le \tau_{\text{norm}} = 0.100$. |
| `V9-DEC-2` | Symmetric `50/50` Blended Volatility | Keep trailing `40d` zero-mean daily RMS return vol for `EWMAC` signal normalization ($z_{i,t}$, exact closed-form random-walk std). Use symmetric `50/50` blended vol for position sizing $\hat{\sigma}^{\text{size}}_{i,t} = 0.50\,\hat{\sigma}_{40d, i, t} + 0.50\,\hat{\sigma}_{126d, i, t}$ and Stage-2 covariance cap $\hat{\sigma}^{\text{port}}_{t} = 0.50\,\hat{\sigma}^{\text{port}}_{60d, t} + 0.50\,\hat{\sigma}^{\text{port}}_{126d, t}$. Use identical `50/50` sizing vol inside the matched static Equal-Risk Parity benchmark ($f \equiv 1$). |
| `V9-DEC-3` | `3×3` Speed Grid & Sole Shippable Centre | Restores `v7`'s winning `3×3` grid: $\sigma_{\text{target}} \in \{0.06, 0.08, 0.10\}$ × `{Fast: (8/32, 16/64, 32/128), Canonical [Centre]: (16/64, 32/128, 64/256), Slow: (24/96, 48/192, 96/384)}`. Sole shippable Centre under Reading A: **`(8%, Canonical)`**. Append-only `TRIAL_LEDGER.json`: `M = 152 + 10 (9 PRIMARY + 1 OOS_V9_GLOBAL) = 162`. |
| `V9-DEC-4` | Proven `12`-ETF `PRIMARY` Universe | Exact 4 equal-risk `25%` pillars (`8.3333%` each): **Equities** (`SPY, VGK, EEM`), **Rates/Inflation** (`IEF, TIP, MBB`), **Credit/REIT** (`HYG, LQD, VNQ`), **Real Assets** (`GLD, SLV, XLE`) + Cash `SHV` (`SGOV` post-2020 parity diagnostic). Common window `2007-04-11..2026-11-27` (`266` warm-up), active **`2008-05-01..2026-11-27`** (`4,674` days). |
| `V9-DEC-5` | Brand-New Sealed `12/12` Untouched `OOS_V9_GLOBAL` (`C6`) + UCITS Mirror (`V9-D7`) | **`OOS_V9_GLOBAL` (`0 / 62` overlap with all `v1`–`v8` markets, all non-K1 USD ETFs/grantor trusts incepted `<= 2007-04-10`, 4 equal-risk `25%` pillars = `8.3333%` each):** **Equities** (`EWA, EWG, EWZ`), **Bonds/Gov-Credit** (`GVI, BSV, IGSB`), **REIT/Defensive/Safe-Haven FX** (`ICF, XLP, FXY`), **Natural Resources/Materials** (`IGE, VAW, SLX`) + Cash `SHV`. Evaluated **ONLY** at locked Centre `(8%, Canonical)`. Non-binding `V9-D7`: `12`-ETF `100%` USD Accumulating LSE UCITS Mirror (`CSPX.L, IWDA.L, EIMI.L / CBU0.L, IDTP.L, DTLA.L / LQDA.L, IHYA.L / IGLN.L, ISLN.L, IUES.L + IB01.L`, active `2020-03-02..2026-11-27`). |
| `V9-DEC-6` | Strict Unchanged 9 Binding Gates | `C1` (`PRIMARY` Centre DD `<= 15.0%`), `C2a` (`bracket_ok` & `gap <= 0.00 pp`), `C2b` (`>= 7/9` plateau `DD <= 18%`, `gap <= 1.00 pp`, `bracket_ok`), `C3` (Two-way Turnover `<= 150.0%/yr`, Ongoing Traded Legs `<= 45.0/yr`, 21-offset median DD `<= 16.0%`, CAGR IQR `<= 1.00 pp`), `C4a`/`C4b` (`T+2 3 bps` & `T+1 6 bps`, fixed base `α*`: `DD <= 16.0%`, `gap <= +0.50 pp`, `bracket_ok`), `C5` (`50/50` `v3+v9`: `corr < 0.60`, strictly beats `v3` on BOTH Excess SR AND Max DD), `C6` (`OOS_V9_GLOBAL` Centre: `bracket_ok`, `DD <= 18.0%`, `gap <= 0.00 pp`, `Excess SR > 0`), and 4-series Top-3 (+#4) Tie Tripwire `CLEAR`. |
| `V9-DEC-7` | Systemic Crash De-Risking Safety Valve | On any monthly rebalance day (`step >= 1`), if `derisk_need = sum(w_pre_risky) - sum(tw_risky) >= 0.25` (a systemic risk-off shock where `>= 25%` of total portfolio wants to exit to cash at once), activate **Sell-Only Crash Valve**: restrict candidates to $\text{cand}_i = \min(w_{\text{pre}, i}, w^*_i)$ (zero buys), raise leg cap to `top_k_crash = 6`, and raise L1 budget to `τ_crash = 0.40`. |
| `V9-DEC-8` | Deterministic Order of Operations & Ablations | Exact tie-break `(-|cand_i - w_pre_i|, i)`, buy-only simplex trim theorem, convex L1 scaling guaranteeing simplex preservation ($\sum w = 1, w \ge 0$). Non-binding diagnostics: `zero_cap_exact` ablation, `plain_L1_no_valve` ablation (`τ = 0.115, K = 2`), `crash_valve_count`, `SGOV` parity, LOCO, Huang `TSH`/`CVOL`, DSR (`M = 10, 162`), JKM/CER, Track F (`\$200..\$60k`), and `V9-D7` UCITS mirror. |
| `V9-DEC-9` | Gate 1A/1B Governance & Promotion Rules | Programmatic Gate 1A test asserting `0` overlap vs real `v9/TRIAL_LEDGER.json` (`v1`–`v8`), unified `V_0 = 1.0` CAGR/peak anchor, Day-0 `DEC-3` notional `1.0`, exact `SPEC_v3.0.md` `v3_reference.py`, strict RFC-8259 `sanitize_json(..., allow_nan=False)`, CSV-level UCITS `div_cash == 0`, multi-quantile Tiingo-vs-Yahoo parity (`P50 <= 1.0`, `P95 <= 5.0`, `P99 <= 50.0` bps, `>= 99%` XNYS overlap), dispatch-only live fetch in `.github/workflows/v9_gate1b_fetch.yml`. Promotion requires ALL 9 gates + Pure-Stdlib Gate 2 Audit `VERIFIED`; `main` remains untouched until explicit owner PR approval. |

---

## 2. Exact Mathematical Specification

### 2.1 Continuous Multi-Speed `EWMAC` Signal & Symmetric `50/50` Blended Vol (`v9/ewmac_signal.py`)
For risky ETFs $i \in \{1, \dots, N\}$ with adjusted closes $C_{i,0}, \dots, C_{i,T-1} > 0$:
1. $r_{i,t} = C_{i,t}/C_{i,t-1} - 1$ ($t \ge 1$), $p_{i,t} = \ln(C_{i,t})$.
2. Signal-normalization vol (`40d` zero-mean daily RMS): $\hat{\sigma}_{\text{daily}, 40, i, t} = \sqrt{\frac{1}{40}\sum_{k=0}^{39} r_{i, t-k}^2}$.
3. Symmetric `50/50` blended annualized sizing vol ($t \ge 126$):
   $$\hat{\sigma}^{\text{size}}_{i,t} = 0.50\,\hat{\sigma}_{40, i, t} + 0.50\,\hat{\sigma}_{126, i, t}, \qquad \hat{\sigma}_{W, i, t} = \sqrt{\frac{252}{W}\sum_{k=0}^{W-1} r_{i, t-k}^2}$$
4. Causal recursive log-price EMA (`adjust=False`) & exact closed-form random-walk std $s_{\text{RW}}(L_f, L_s)$, equal-weight 3-speed forecast $\bar{z}_{i,t}$, linear ramp $f_{i,t} = \text{clip}(\bar{z}_{i,t} / 2.0,\; 0.0,\; 1.0)$.
5. Stage 1: $w^{(1)}_{i,t} = \text{IDM} \cdot \sigma_{\text{target}} \cdot (p_i / \hat{\sigma}^{\text{size}}_{i,t}) \cdot f_{i,t}$ ($\text{IDM} = 2.0$).
6. Stage 2: Symmetric `50/50` blended zero-mean portfolio covariance vol cap:
   $$\hat{\sigma}_{\text{port}, t} = 0.50\,\hat{\sigma}_{\text{port}, 60, t} + 0.50\,\hat{\sigma}_{\text{port}, 126, t}, \qquad c_{\text{vol}, t} = \min\!\left(1.0,\; \frac{\sigma_{\text{target}}}{\hat{\sigma}_{\text{port}, t}}\right)$$
   followed by unlevered simplex cap $\sum_{i=1}^N w^*_{i,t} \le 1.0$, remainder $w^*_{\text{cash}, t} = 1.0 - \sum_{i=1}^N w^*_{i,t}$.

### 2.2 Execution Engine (`v9/portfolio_engine.py`, `monthly_boyd_l1_topk`)
- Day 0 (`step == 0`): enter exact $w^*_{t-\text{fill\_delay}}$ from USD cash (`w_pre = 0`, `traded_notional = 1.0`, `cost = cost_rate * 1.0`).
- Monthly rebalance (`step >= 1`, `(step - offset) % 21 == 0`):
  1. Compute `derisk_need = sum(w_pre[:N]) - sum(tw[:N])`.
  2. **If `crash_valve_thresh is not None` and `derisk_need >= 0.25` (Crash Valve):**
     - `cand_i = min(w_pre[i], tw[i])` for all $i \in \{0, \dots, N-1\}$ (sell-only), `tk = 6`, `tau = 0.40`.
  3. **Else (Normal Month):**
     - `cand_i = tw[i]` if `abs(tw[i] - w_pre[i]) >= 0.01` or `tw[i] <= 1e-12` else `w_pre[i]`, `tk = 2`, `tau = 0.100`.
  4. **Deterministic Top-K Filter:** Among indices with `abs(cand_i - w_pre[i]) > 1e-12`, keep only the first `tk` sorted by `(-abs(cand_i - w_pre[i]), i)`; set all other risky assets back to `w_pre[i]`.
  5. **Buy-Only Simplex Trim:** If `sum(cand) > 1.0 + 1e-12`, trim only positive buy legs `max(0, cand_i - w_pre[i])` proportionally so `sum(cand) == 1.0`.
  6. **Closed-Form Convex L1 Turnover Projection:** Form `cand_full = [cand_0, ..., cand_{N-1}, max(0, 1 - sum(cand))]`. Let `raw_to = sum(|cand_full - w_pre|)`. If `tau > 0` and `raw_to > tau`:
     $$w_{\text{new}} = w_{\text{pre}} + \frac{\tau}{\text{raw\_to}} (\text{cand}_{\text{full}} - w_{\text{pre}})$$
     else $w_{\text{new}} = \text{cand}_{\text{full}}$.
  7. Deduct `cost_rate * sum(|w_new - w_pre|)` and count ongoing traded legs (`step >= 1`, `|w_new[k] - w_pre[k]| > 1e-9`).

---

## 3. Commands, Structure & Boundaries

- **Commands:** `ruff check v9/`, `python -B -m pytest -v -p no:cacheprovider v9/tests`, `python -B -m v9.fetch_data && python -B -m v9.generate_integrity_report`, `python -B -m v9.run_grid`.
- **Self-Contained Package:** `v9/` has zero runtime imports from `v2/`–`v8/` or `data_foundation/`.
- **Quality Gates:** TDD RED -> GREEN synthetic + Hypothesis tests -> `12+` isolated mutations killed -> `supply-chain-risk-auditor` -> Independent Read-Only Gate 1A `ponytail-review` (`Verdict: Ship.`) -> Gate 1B CI Lock -> Single-Shot Gate 2 -> Independent Pure-Python-Stdlib Gate 2 Audit (`GATE 2 AUDIT: VERIFIED`).
