# Genesis v10 — Sleeve 2 Pure Symmetric Boyd L1 Turnover-Budget Broad Multi-Asset Trend (`SPEC_v10.0.md`)

> **Status:** `FROZEN` (Owner pre-approved `V10-DEC-1`–`V10-DEC-9` via `grill-me` stress test, 2026-11-30)
> **Branch:** `v10-design` (branched cleanly off `origin/main`; `v2/`–`v9/`, `SPEC_v3.0.md`, and active `v3/shadow/` Stage 0 untouched)
> **Scope:** Simplify `SPEC_v9.0.md` by **removing** its 3-parameter hair-trigger Systemic Crash Safety Valve (`23×` false-alarm exits in `v9`) and locking **Pure Closed-Form Symmetric Boyd L1 Turnover-Budget (`||w - w_pre||_1 <= τ = 0.115`) + Deterministic Top-2 Leg Cap + `1.0 pp` Dust Filter** with `v9`'s proven **Symmetric `50/50` Blended Volatility (`0.5·40d + 0.5·126d`)** and **`Canonical (16/64, 32/128, 64/256)`** multi-speed `EWMAC` + Two-Stage Risk Parity. By mathematical theorem over 18.6 years, annualized two-way turnover is strictly bounded by `<= 143.4%/yr (< 150%)` and ongoing legs by `<= 36.0/yr (< 45)` on any universe. Validated on a **brand-new `12/12` untouched `OOS_V10_GLOBAL` universe (`0/74` overlap with `v1`–`v9`)** and our `12`-ETF `100%` USD Accumulating LSE UCITS Diagnostic Mirror (`V10-D7`).

---

## 1. Locked Owner Decision Register (`V10-DEC-1` – `V10-DEC-9`)

| ID | Topic | Frozen Rule |
|---|---|---|
| `V10-DEC-1` | Pure Execution (`monthly_boyd_l1_topk`, Zero Crash Valve) | Monthly `21`-trading-day cycle (`offset = 0`, `T+1` open fill, `3 bps`/side, Day-0 `DEC-3`/`DEC-7` one-side notional `1.0`). Zero crash valve (deletes 3 parameters from `v9`): (1) Symmetric `1.0 pp` dust filter targeting `100%` of $w^*_i$ (clean zero-exit $w^*_i \le 10^{-12}$ bypasses floor); (2) Deterministic Top-2 risky leg selection sorted by `(-|cand_i - w_pre_i|, i)`; (3) Buy-only simplex trim if $\sum \text{cand}_i > 1.0$; (4) Closed-form convex L1 turnover-budget projection onto $\|w_{\text{new}} - w_{\text{pre}}\|_1 \le \tau = 0.115$. |
| `V10-DEC-2` | Mathematical Bounds (`K = 2, τ = 0.115`) | Guarantees by theorem over `4,674` trading days (`18.55` yrs): two-way annualized turnover $\le 12 \times 0.115 + 1.0 / 18.55 = 143.4\%/\text{yr} < 150.0\%$, and ongoing traded legs $\le 12 \times 3 = 36.0/\text{yr} < 45.0$. |
| `V10-DEC-3` | Symmetric `50/50` Blended Vol & `3×3` Grid | Keep trailing `40d` zero-mean daily RMS return vol for `EWMAC` signal normalization ($z_{i,t}$, exact closed-form `s_RW`). Position sizing uses $\hat{\sigma}^{\text{size}}_{i,t} = 0.50\,\hat{\sigma}_{40d, i, t} + 0.50\,\hat{\sigma}_{126d, i, t}$ (matched identically in static RP benchmark) and Stage-2 cov cap uses $0.50\,\hat{\sigma}^{\text{port}}_{60d, t} + 0.50\,\hat{\sigma}^{\text{port}}_{126d, t}$. Grid: $\sigma_{\text{target}} \in \{0.06, 0.08, 0.10\}$ × `{Fast: (8/32, 16/64, 32/128), Canonical [Centre]: (16/64, 32/128, 64/256), Slow: (24/96, 48/192, 96/384)}`. Sole shippable Centre under Reading A: **`(8%, Canonical)`**. Append-only `TRIAL_LEDGER.json`: `M = 162 + 10 (9 PRIMARY + 1 OOS_V10_GLOBAL) = 172`. |
| `V10-DEC-4` | Proven `12`-ETF `PRIMARY` Universe | Exact 4 equal-risk `25%` pillars (`8.3333%` each): **Equities** (`SPY, VGK, EEM`), **Rates/Inflation** (`IEF, TIP, MBB`), **Credit/REIT** (`HYG, LQD, VNQ`), **Real Assets** (`GLD, SLV, XLE`) + Cash `SHV` (`SGOV` post-2020 parity diagnostic). Common window `2007-04-11..2026-11-27` (`267` warm-up), active **`2008-05-01..2026-11-27`** (`4,674` days). |
| `V10-DEC-5` | Brand-New Sealed `12/12` Untouched `OOS_V10_GLOBAL` (`C6`) + UCITS Mirror (`V10-D7`) | **`OOS_V10_GLOBAL` (`0 / 74` overlap with all `v1`–`v9` markets, all metadata-verified non-K1 USD ETFs/grantor trusts incepted `<= 2007-01-05`, active through `2026-11-27`, 4 equal-risk `25%` pillars = `8.3333%` each):** **Global Equities** (`EWU, EWT, EWW`), **Bonds & Safe-Haven FX** (`AGG, USIG, FXF`), **Defensive Sectors & Euro FX** (`XLV, VPU, FXE`), **Real Assets / Energy / Materials / Global Industrials** (`VDE, IYM, EXI`) + Cash `SHV`. Evaluated **ONLY** at locked Centre `(8%, Canonical)`. Non-binding `V10-D7`: `12`-ETF `100%` USD Accumulating LSE UCITS Mirror (`CSPX.L, IWDA.L, EIMI.L / CBU0.L, IDTP.L, DTLA.L / LQDA.L, IHYA.L / IGLN.L, ISLN.L, IUES.L + IB01.L`, active `2020-03-02..2026-11-27`, `5 bps`/side). |
| `V10-DEC-6` | Strict Unchanged 9 Binding Gates | `C1` (`PRIMARY` Centre DD `<= 15.0%`), `C2a` (`bracket_ok` & `gap <= 0.00 pp`), `C2b` (`>= 7/9` plateau `DD <= 18%`, `gap <= 1.00 pp`, `bracket_ok`), `C3` (Two-way Turnover `<= 150.0%/yr`, Ongoing Traded Legs `<= 45.0/yr`, 21-offset median DD `<= 16.0%`, CAGR IQR `<= 1.00 pp`), `C4a`/`C4b` (`T+2 3 bps` & `T+1 6 bps`, fixed base `α*`: `DD <= 16.0%`, `gap <= +0.50 pp`, `bracket_ok`), `C5` (`50/50` `v3+v10`: `corr < 0.60`, strictly beats `v3` on BOTH Excess SR AND Max DD), `C6` (`OOS_V10_GLOBAL` Centre: `bracket_ok`, `DD <= 18.0%`, `gap <= 0.00 pp`, `Excess SR > 0`), and 4-series Top-3 (+#4) Tie Tripwire `CLEAR`. |
| `V10-DEC-7` | Order of Operations & Non-Binding Diagnostics | Exact tie-break `(-|cand_i - w_pre_i|, i)`, buy-only simplex trim, convex L1 scaling (`if raw_to > tau`). Non-binding diagnostics: `zero_cap_exact` ablation, `tighter_l1_tau_090` (`τ = 0.090, K = 2`) ablation, `SGOV` parity, subperiods/LOCO, Huang `TSH`/`CVOL`, DSR (`M = 10, 172`), JKM/CER, Track F (`\$200..\$60k`), and `V10-D7` UCITS mirror. |
| `V10-DEC-8` | Gate 1A/1B Governance Hardening | Programmatic Gate 1A test asserting `0/74` overlap vs real `v10/TRIAL_LEDGER.json` (`v1`–`v9`), strict simplex & positive OHLC validation, `tau > 0` `strict_min=True`, unified `V_0 = 1.0` peak/CAGR anchor across `benchmark.py`/`metrics.py`/`episodes.py`, Python 3.12 stdlib `statistics.NormalDist`, strict RFC-8259 `sanitize_json(..., allow_nan=False)`, full-CSV UCITS `div_cash == 0` check, multi-quantile Tiingo-vs-Yahoo parity (`P50 <= 1.0, P95 <= 5.0, P99 <= 50.0` bps, `>= 99%` XNYS overlap), dispatch-only `.github/workflows/v10_gate1b_fetch.yml`. |
| `V10-DEC-9` | Promotion & Branch Policy | Promotion to Sleeve 2 Stage 0 requires ALL `9/9` binding gates + Independent Pure-Stdlib Gate 2 Audit `VERIFIED`. `main` and active `v3` Stage 0 harness remain untouched until explicit owner PR approval (`E5`). |

---

## 2. Exact Mathematical Specification

### 2.1 Continuous Multi-Speed `EWMAC` Signal & Symmetric `50/50` Blended Vol (`v10/ewmac_signal.py`)
Identical to `SPEC_v9.0.md` Section 2.1:
1. $r_{i,t} = C_{i,t}/C_{i,t-1} - 1$ ($t \ge 1$), $p_{i,t} = \ln(C_{i,t})$.
2. Signal-normalization vol (`40d` zero-mean daily RMS): $\hat{\sigma}_{\text{daily}, 40, i, t} = \sqrt{\frac{1}{40}\sum_{k=0}^{39} r_{i, t-k}^2}$.
3. Symmetric `50/50` blended annualized sizing vol ($t \ge 126$):
   $$\hat{\sigma}^{\text{size}}_{i,t} = 0.50\,\hat{\sigma}_{40, i, t} + 0.50\,\hat{\sigma}_{126, i, t}, \qquad \hat{\sigma}_{W, i, t} = \sqrt{\frac{252}{W}\sum_{k=0}^{W-1} r_{i, t-k}^2}$$
4. Causal recursive log-price EMA (`adjust=False`) & exact closed-form random-walk std $s_{\text{RW}}(L_f, L_s)$, equal-weight 3-speed forecast $\bar{z}_{i,t}$, linear ramp $f_{i,t} = \text{clip}(\bar{z}_{i,t} / 2.0,\; 0.0,\; 1.0)$.
5. Stage 1: $w^{(1)}_{i,t} = \text{IDM} \cdot \sigma_{\text{target}} \cdot (p_i / \hat{\sigma}^{\text{size}}_{i,t}) \cdot f_{i,t}$ ($\text{IDM} = 2.0$).
6. Stage 2: Symmetric `50/50` blended zero-mean portfolio covariance vol cap:
   $$\hat{\sigma}_{\text{port}, t} = 0.50\,\hat{\sigma}_{\text{port}, 60, t} + 0.50\,\hat{\sigma}_{\text{port}, 126, t}, \qquad c_{\text{vol}, t} = \min\!\left(1.0,\; \frac{\sigma_{\text{target}}}{\hat{\sigma}_{\text{port}, t}}\right)$$
   followed by unlevered simplex cap $\sum_{i=1}^N w^*_{i,t} \le 1.0$, remainder $w^*_{\text{cash}, t} = 1.0 - \sum_{i=1}^N w^*_{i,t}$.

### 2.2 Pure Execution Engine (`v10/portfolio_engine.py`, `monthly_boyd_l1_topk`)
- Day 0 (`step == 0`): enter exact $w^*_{t-\text{fill\_delay}}$ from USD cash (`w_pre = 0`, `traded_notional = 1.0`, `cost = cost_rate * 1.0`).
- Monthly rebalance (`step >= 1`, `(step - offset) % 21 == 0`):
  1. **Symmetric Dust Filter (`min_trade = 0.01`, clean zero-exit bypass):**
     $\text{cand}_i = w^*_i$ if $w^*_i \le 10^{-12}$ or $|w^*_i - w_{\text{pre}, i}| \ge 0.01$, else $w_{\text{pre}, i}$.
  2. **Deterministic Top-2 Filter (`top_k = 2`):** Among indices with $|\text{cand}_i - w_{\text{pre}, i}| > 10^{-12}$, keep only the first `top_k` sorted by `(-|cand_i - w_pre_i|, i)`; reset remaining risky assets to $w_{\text{pre}, i}$.
  3. **Buy-Only Simplex Trim:** If $\sum_{i=1}^N \text{cand}_i > 1.0 + 10^{-12}$, trim only positive buy legs $\max(0, \text{cand}_i - w_{\text{pre}, i})$ proportionally so $\sum_{i=1}^N \text{cand}_i = 1.0$.
  4. **Closed-Form Convex L1 Turnover Projection (`tau = 0.115`):** Form $\text{cand}_{\text{full}} = [\text{cand}_0, \dots, \text{cand}_{N-1}, \max(0, 1 - \sum \text{cand})]$. Let $\text{raw\_to} = \|\text{cand}_{\text{full}} - w_{\text{pre}}\|_1$. If $\text{raw\_to} > \tau$:
     $$w_{\text{new}} = w_{\text{pre}} + \frac{\tau}{\text{raw\_to}} (\text{cand}_{\text{full}} - w_{\text{pre}})$$
     else $w_{\text{new}} = \text{cand}_{\text{full}}$.
  5. Deduct `cost_rate * sum(|w_new - w_pre|)` and count ongoing traded legs (`step >= 1`, `|w_new[k] - w_pre[k]| > 1e-9`).

---

## 3. Commands, Structure & Boundaries

- **Commands:** `ruff check v10/`, `python -B -m pytest -v -p no:cacheprovider v10/tests`, `python -B -m v10.fetch_data && python -B -m v10.generate_integrity_report`, `python -B -m v10.run_grid`.
- **Self-Contained Package:** `v10/` has zero runtime imports from `v2/`–`v9/` or `data_foundation/`.
- **Quality Gates:** TDD RED -> GREEN synthetic + Hypothesis tests -> `12+` isolated mutations killed -> `supply-chain-risk-auditor` -> Independent Read-Only Gate 1A `ponytail-review` (`Verdict: Ship.`) -> Gate 1B CI Lock -> Single-Shot Gate 2 -> Independent Pure-Python-Stdlib Gate 2 Audit (`GATE 2 AUDIT: VERIFIED`).
