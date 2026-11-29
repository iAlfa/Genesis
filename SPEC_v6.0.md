# Genesis v6.0 — Specification (`V6-DEC-1` to `V6-DEC-9`)

> Educational quantitative research and portfolio engineering specification only — not investment, tax, or legal advice.
> **Status:** FROZEN upon owner `approve` before writing any `v6/` code or inspecting any `v6` / `OOS_INTL` backtest returns (`spec-driven-development` + Track D Rule `D6`). Any change to a locked parameter requires a new spec version (`SPEC_v6.1.md`) logged in `ROADMAP.md` prior to running Gate 2.

---

## 0. Objective & Structural Upgrades Over `v5` (`FAIL — REJECT`)

Genesis `v5` proved the `50% SPY / 30% IEF / 20% GLD + BIL` core outperformed its drawdown-matched benchmark (`9/9` variants), cleared `7/9` plateau, beat `v3 SPY` on Excess Sharpe (`0.763` vs `0.586`) and turnover (`73.5%` vs `315.1%/yr`), and cut 45-year pre-ETF `1962–2007` Max DD (`25.57%` vs `32.25%`). However, `v5` **failed Gate 2** on two structural weaknesses:
1. **Single-window `40d` vol lag in 2008 GFC (`C1` `16.66%` > `15.0%`):** Slow single-window estimation kept risky exposure too high when stock–bond–gold correlations spiked rapidly in Sep–Nov 2008.
2. **Nearest-edge rebalancing micro-trade trap on IBKR (`V5-D7`):** `daily_ntz_edge` hugged the `±5 pp` band and fired **`61.54` trades/yr**, generating **`2.451%/yr` drag at `\$10k`** on IBKR LSE UCITS (`\$1.90/leg` minimum commission), vs **`0.385%/yr`** (`6.14` trades/yr) for center-rebalancing.

**`v6` introduces three genuine structural changes (zero post-hoc parameter picking from `v5`'s grid):**
1. **Dual-Horizon Conservative Volatility Envelope (`max(RMS_fast, RMS_slow)`):** Cuts exposure rapidly on crash spikes (`N_short`) and re-enters conservatively after volatility aftershocks (`N_long = 3 × N_short`), while keeping the **exact same `8%` centre target vol** as `v3` and `v5`.
2. **Dual-Broker-Friendly Center-Rebalancing Deadband (`daily_center_buffer`, `±5 pp`):** Rebalances back to exact target `w*` only when any risky sleeve breaches `±5 pp`, protecting both `\$0`-commission Alpaca (`\$200`) and minimum-ticket-fee IBKR LSE UCITS (`\$10k–\$60k`).
3. **Fresh Untouched International OOS Binding Gate (`C6`: `VEA / TIP / IAU + BIL`) + 100% Accumulating USD UCITS Mirror (`CBU0.L`):** Proves `v6` on three ETFs **never tested in Genesis `v1`–`v5`**, while replacing distributing `IDTM.L` with 100% accumulating **`CBU0.L`** (iShares `$` Treasury Bond 7–10yr UCITS ETF USD Acc).

---

## 1. Locked Design Decisions (`V6-DEC-1` through `V6-DEC-9`)

| ID | Decision Area | Locked Rule |
|---|---|---|
| **`V6-DEC-1`** | **`MAIN` Risky Universe & Base Weights** | Fixed **`w_base = {"SPY": 0.50, "IEF": 0.30, "GLD": 0.20}`** + **`BIL`** cash (`SGOV` live Alpaca parity `2020-06..2026-11`; warm-up `2007-05-30..2007-08-31`, active **`2007-09-04..2026-11-27`**). |
| **`V6-DEC-2`** | **Untouched `OOS_INTL` Universe (`C6`)** | Fixed **`w_base = {"VEA": 0.50, "TIP": 0.30, "IAU": 0.20}`** + **`BIL`** cash (zero prior Genesis trials on `VEA`, `TIP`, `IAU`; warm-up `2007-07-26..2007-10-31`, active **`2007-11-01..2026-11-27`**). Evaluated ONLY at the single locked Centre `(8% / max(15d, 45d))` — zero grid search on `OOS_INTL`. |
| **`V6-DEC-3`** | **45-Yr `PRE_ETF_OOS` (`C5`) & 100% Acc `UCITS_MIRROR`** | (1) **`PRE_ETF_OOS` (`1962-04-02..2007-12-31`):** Ken French `Mkt-RF+RF` (`62.5%`) + FRED `DGS10` Harvey par-bond (`37.5%`) + FRED `DTB3` causal carry (compounding equity across bond holidays); (2) **`UCITS_MIRROR` (`2019-06-03..2026-11-27`, Diagnostic):** **`50% CSPX.L / 30% CBU0.L / 20% IGLN.L + IB01.L`** (all 4 are **100% USD, 100% Accumulating** LSE Ireland UCITS). |
| **`V6-DEC-4`** | **Data Governance & Integrity** | **Tiingo EOD REST API Primary** + **Yahoo Finance Secondary Parity (`P99 <= 5 bps`)** for all US ETFs (`MAIN` + `OOS_INTL` + `SGOV` + `SHY`), Yahoo LSE for `UCITS_MIRROR`, `curl_cffi` for FRED/Ken French, SHA-256 verified frozen `v3` reference copies; locked in `v6/data/MANIFEST.json`. |
| **`V6-DEC-5`** | **Stage-2 Dual-Horizon Risk Dial & `3×3` Grid** | Basket zero-mean RMS envelope: $\hat{\sigma}_s = \max(\hat{\sigma}_{\text{RMS}}(N_{\text{short}}),\; \hat{\sigma}_{\text{RMS}}(N_{\text{long}}))$ with fixed `1:3` horizon ratio: **`σ_target ∈ {0.07, 0.08, 0.09}` × `(N_short, N_long) ∈ {(10, 30), (15, 45), (20, 60)}`** (`9` `MAIN` variants). Centre = **`(8% target vol, max(15d, 45d))`**. |
| **`V6-DEC-6`** | **Dual-Broker Rebalancing Mechanics** | Daily-checked (`fill_delay = 1` open) **`daily_center_buffer` (`B = 0.05`)**: rebalance all sleeves back to exact target `w*` iff $\exists k \in R: |w_{\text{pre}, k} - w^*_k| > 0.05 + 10^{-12}$. Informational ablation vs `daily_ntz_edge` + 21-offset `periodic_21d` timing-luck sweep. |
| **`V6-DEC-7`** | **Cost & Stress Protocol** | Baseline **`3 bps`/side** (`0.0003`); binding Centre stresses: **Late-Fill (`fill_delay = 2, 3 bps`)** and **Doubled-Cost (`fill_delay = 1, 6 bps`)** against `DEC-4` fixed base $\alpha^*$; informational `10 bps` crash spread + **Track F (`\$200 / \$10k / \$25k / \$60k`)** real-money Alpaca vs IBKR LSE drag audit. |
| **`V6-DEC-8`** | **Binding Gate 2 Criteria (`C1`–`C6` + Tie Tripwire)** | All 6 hard criteria + Tie Tripwire must pass simultaneously (`SCORER_EPS = 1e-12`). Zero post-hoc retuning if any gate fails. |
| **`V6-DEC-9`** | **Append-Only Trial Ledger (`M = 132`)** | Continues from `v5/TRIAL_LEDGER.json` (`M = 122`): appends **`+10` trials** (`9` `MAIN` grid + `1` `OOS_INTL` Centre) -> cumulative **`M = 132`**. |

---

## 2. Exact Mathematical Specification

### 2.1 Stage-1 Basket Return & Stage-2 Dual-Horizon RMS Signal (`v6/portfolio_signal.py`)
1. Daily Stage-1 basket return: $r_{\text{basket}, s} = \sum_{k \in R} w_{\text{base}, k} \left(\frac{P^{\text{adj\_close}}_{k, s}}{P^{\text{adj\_close}}_{k, s - 1}} - 1\right)$.
2. Dual-horizon zero-mean annualized RMS volatility for every date $s \ge N_{\text{long}}$:
   $$\hat{\sigma}_{\text{RMS}}(N, s) = \sqrt{\frac{1}{N} \sum_{j = s - N + 1}^{s} r_{\text{basket}, j}^2} \times \sqrt{252}$$
   $$\hat{\sigma}_{\text{basket}, s} = \max\!\left(\hat{\sigma}_{\text{RMS}}(N_{\text{short}}, s),\; \hat{\sigma}_{\text{RMS}}(N_{\text{long}}, s)\right)$$
   - Fail-closed guard (`ZERO_STD_EPS = 1e-12`): raise `ValueError` if non-finite or `<= 1e-12` on any active signal date.
3. Unlevered Stage-2 target weights:
   $$w_{\text{risky}, s} = \min\!\left(1.0,\; \frac{\sigma_{\text{target}}}{\hat{\sigma}_{\text{basket}, s}}\right), \quad w^*_{k, s} = w_{\text{base}, k} \cdot w_{\text{risky}, s}, \quad w^*_{\text{cash}, s} = 1.0 - w_{\text{risky}, s}$$

### 2.2 Two-Step Daily Accounting & `daily_center_buffer` (`v6/portfolio_engine.py`)
- Identical causal two-step accounting (`Close_{t-1} -> Open_t`, signal at `d_idx - fill_delay`, `DEC-3` day-0 entry cost `cost_rate * 1.0`, two-way `traded_notional = open_pre_equity * sum(|w_post - w_pre|)`, intraday `Open_t -> Close_t`).
- **Binding default (`daily_center_buffer`, `B = 0.05`):** Trigger iff $\max_{k \in R} |w_{\text{pre}, k} - w^*_k| > 0.05 + 10^{-12}$; on trigger set $w_{\text{post}} = w^*$ identically (preserving $0 \le w_i \le 1$, $\sum w_i = 1$).
- **Matched Static Benchmark (`v6/benchmark.py`):** Same `daily_center_buffer` (`B = 0.05`, same `cost_rate`) bisected over $\alpha \in [0, 1]$ (`tol = 0.0001`, `max_iter = 100`).

---

## 3. Binding Gate 2 Pass/Fail Criteria (`v6/scorer.py`, `SCORER_EPS = 1e-12`)

| Gate | Scope | Threshold | Pass Rule |
|---|---|---|---|
| **C1** (Drawdown Cap) | `MAIN` Centre `(8% / max(15,45))` | `Max DD <= 15.0%` | `centre_max_dd <= 0.15 + 1e-12` |
| **C2a** (Beats Matched Static) | `MAIN` Centre | `CAGR gap <= 0.00 pp` vs DD-matched static `50/30/20` | `bracket_ok` AND `gap_pp <= 0.0 + 1e-12` |
| **C2b** (`3×3` Plateau) | All 9 `MAIN` variants | `>= 7 / 9` pass (`Max DD <= 18%` & `gap <= 1.00 pp`) | `n_plateau_pass >= 7` |
| **C3** (Dual-Broker Fee Efficiency) | `MAIN` Centre | **Events `<= 15.0/yr` AND Two-way turnover `<= 200%/yr`** | Both `<=` limits `+ 1e-12` |
| **C4a** (Late-Fill Stress) | `MAIN` Centre, `fill_delay = 2, 3 bps` | `Max DD <= 16.0%` & `gap <= 0.50 pp` (`DEC-4` fixed $\alpha^*$) | Both `<=` limits `+ 1e-12` |
| **C4b** (2× Cost Stress) | `MAIN` Centre, `fill_delay = 1, 6 bps` | `Max DD <= 16.0%` & `gap <= 0.50 pp` (`DEC-4` fixed $\alpha^*$) | Both `<=` limits `+ 1e-12` |
| **C5** (45-Yr Pre-ETF OOS) | `PRE_ETF_OOS` `(8% / max(15,45))` (`1962–2007`) | `v6_dd < static_dd - 1e-12` AND `v6_ex_sr > 0.0` | Both true |
| **C6** (Untouched Intl OOS) | `OOS_INTL` (`VEA/TIP/IAU+BIL`, `2007-11..2026-11`) Centre | **`Max DD <= 18.0%` AND `gap_pp <= 0.00 pp` AND `ex_sr > 0.0`** | `bracket_ok` & all 3 true |
| **Tie Tripwire** | Top-3 (+#4 boundary) DD episodes (`MAIN` & `OOS_INTL`) | `min_adjacent_depth_diff > 1e-9` | All `CLEAR` |

**Global Gate 2 Verdict:** **`PASS — DEPLOY TO PAPER TRADING`** iff **ALL** of `C1`–`C6` and `Tie Tripwire` pass simultaneously; else **`FAIL — REJECT`**.

---

## 4. Informational Diagnostics (`V6-D1`–`V6-D7`) & Isolation Rules

- **`V6-D1`–`V6-D7`:** Cumulative `DSR`/`DIR` (`M ∈ {10, 132}`), JKM `ΔSR` & DeMiguel `ΔCER`, sub-periods/LOCO/episodes, `center` vs `edge` & `21`-offset timing-luck ablation, `v3 SPY` overlap (`2007-09-04..2026-11-05`) + `SGOV`/`SHY` parity, **100% Accumulating `UCITS_MIRROR` (`CSPX.L/CBU0.L/IGLN.L/IB01.L`)**, and empirical **Track F (`\$200 / \$10k / \$25k / \$60k`)** broker/WHT drag table.
- **Isolation & Governance:** `v6/` is 100% self-contained (zero runtime imports from `v2/`–`v5/`), 100%-synthetic TDD + targeted mutations + independent Gate 1A `ponytail-review` + `supply-chain-risk-auditor` + Gate 1B GitHub Actions data lock before single-shot Gate 2 + pure-stdlib independent audit.
- **Post-Gate-2 Deployment (Only If PASS):** Stage 0 live shadow (`>= 20d`) -> Stage 1 Alpaca paper (`63d`, `\$200`) -> real `\$200` Alpaca (`SPY/IEF/GLD/SGOV`) -> migrate to IBKR Pro + USD Ireland Acc UCITS (`CSPX.L/CBU0.L/IGLN.L/IB01.L`) around `\$10k–\$25k` and strictly `< \$60k`.
