# Spec v2.1 decision record

Written 2026-11-09. Educational analysis only, not financial advice.
Status: DRAFT. All owner decisions are made (DEC-1 to DEC-6). Nothing is frozen as v2.1 until the owner replies "approved" to the engine prompt.

## What this record is

The frozen v2.0 numbers are unchanged. This record lists the decisions that fill gaps the frozen text left open, plus the diagnostics added as C1 to C5 and C7. It does not change any frozen item.

Source of the frozen block: Prompt D v2 (the version audited 2026-11-09). The Part 6 text itself was not seen in the v7 handoff. UNCERTAIN: owner to compare the two once Section H is found. Any difference means this record is wrong, not Part 6.

Source of the design plan: Argon's revised plan (SEEN in chat, audited). Save the plan text next to this file so it is not lost.

## Decisions (owner confirmed 2026-11-09)

| ID | Decision | Adds a rule beyond the frozen text? |
|----|----------|-------------------------------------|
| DEC-1 | Reading A. The grid centre (target_vol 10%, N 40, K 8%) is designated, before any result, as the single variant that can ship. Criterion 4 plateau is checked on the base run (all 27 pass criterion 1; at least 21 of 27 pass criterion 2). The centre variant must pass criteria 1, 2, 3 and 5. | Yes: names the shipped variant and checks criteria 3 and 5 at that point only |
| DEC-2 | Episode rule E2. SPY's running peak is initialised from SPY's true high before the sample start (from spy_daily_adj.csv), so episodes begin at real peaks, not at the sample start date. | Yes |
| DEC-3 | Day one is a trade. The first allocation at the 2002-08 open pays 3 bps per side on both ETFs. V0 = 1.0 before that cost. | Yes |
| DEC-4 | In the late-fill and doubled-cost runs, the benchmark stays fixed from the base run: same SPY share, same 3 bps monthly rebalancing cost. | Yes |
| DEC-5 | Benchmark matching tolerance: 0.01 percentage point of max drawdown. This number was suggested by the reviewer and confirmed by the owner. It is not derived from the spec. | Yes |
| DEC-6 | OP-1 decided (owner, 2026-11-09): "count it". The 2000 to 2002 episode already in progress at the sample start is eligible to be one of the three deepest. SPY depth is measured from the true pre-sample peak; the strategy window starts at the sample start and is marked "truncated". | Yes |

## Trade-offs the owner accepted with DEC-1

- Criterion 5 (late fills, doubled costs) is checked at the centre variant only. The other 26 grid points are not stress-tested.
- The plateau (criterion 4) covers criteria 1 and 2 only, on the base run.
- If the centre variant fails, the outcome is FAIL. No other variant can ship and no variant is substituted after seeing results.

## Resolved item (was open)

| ID | Question | Reviewer lean |
|----|----------|---------------|
| OP-1 | The 2000 to 2002 bear market is already in progress at the sample start. Under DEC-2, is that episode (SPY depth measured from the true pre-sample peak, strategy window starting at the sample start and marked "truncated") eligible to be one of the three deepest episodes, or excluded? | Eligible and marked "truncated", because the strategy lives through it from day one. Either is defensible. Decide on the principle, before looking at any episode ranking. |

## Clarifications to restate in the engine prompt (no owner decision needed)

- CL-1: under late fills, the 21-day pause counts from the first day actually held in 100% SHY.
- CL-2: DEC-2 must be written as one precise sentence in the engine prompt. Argon's E2 wording mixed two readings.
- CL-3: the adjusted-open check (adj open = raw open x adj close / raw close) needs a stated tolerance, set in T1.
- CL-4: the Deflated Sharpe formula is checked against the paper before use. Kurtosis is non-excess (normal = 3).

## Unchanged

All frozen numbers and criteria. Diagnostics C1 to C5 and the outcome rule C7 remain diagnostics only and cannot pass, fail or rescue a variant. C6 (the hypothesis log) is not part of this design. A fail means report and do not ship.

## Order from here

1. DONE: owner decided OP-1 (DEC-6).
2. Commit this record, the plan text and the updated ROADMAP.md (one Flash session, no push to main).
3. T1 (Flash): 9 unproven mutation tests, plus the adjusted-open consistency test with its tolerance.
4. Engine prompt (Argon), new session, carrying DEC-1 to DEC-6 and CL-1 to CL-4.

## Addendum 2026-11-09 (Engine Session 1)

- DEC-7 Cost convention. Day one: cost = c x 1.0 of notional (V0 = 1.0 before cost). Later rebalances: cost = 2 x c x delta-w x equity at the open, deducted from equity, then the net equity is split at the target weights. Second-order effect about 9e-9, negligible.
- DEC-8 The 5 pp comparison uses the target from the close of day t against the pre-trade drifted weight at the open of day t+1.
- DEC-9 A 1e-12 guard on the strict "> 5 pp" test, because 0.65 - 0.60 evaluates to 0.050000000000000044 in floating point (ASSUMPTION, labeled in code).
- CL-1 (carried to Session 2) Under late fills, the 21-day pause counts from the first day actually held in SHY.
- Session 2 note: the docstring in v2/portfolio_engine.py says a two-day fill delay is "a single line" change (d_idx - 1 to d_idx - fill_delay). That is misleading, because prev_date also feeds the overnight close. Session 2 must use a separate signal_date variable.

## Addendum 2026-11-11 (Engine Session 2)

- DEC-10 Kill-switch trigger: fires when net close drawdown (after costs) against the operational peak is >= K, with K in {7%, 8%, 9%}. A 1e-12 guard is applied so an exact decimal K triggers.
- DEC-11 Entry and resume: the target becomes 100% SHY after fill_delay days. Only the ENTRY is a forced trade that bypasses the 5 pp rebalance buffer. The resume uses the normal 5 pp buffer.
- DEC-12 Pause length: 21 trading days actually held in SHY. Under fill_delay=1 these are t+1..t+21. Under fill_delay=2, day t+1 stays risk-on and the pause runs t+2..t+22.
- DEC-13 Peaks: the operational peak resets at the resume. The reset first appears on the resume-day row as max(close equity at the end of the pause, resume-day close). The headline peak never resets, so stacked drawdowns show (1 - 0.92^2 = 15.36% for two 8% hits).
- DEC-14 No new trigger is evaluated while one is pending or active.
- DEC-15 Timing: the signal uses day d - fill_delay. Overnight returns always use day d-1.
- DEC-16 Data ending mid-pause or with a trigger pending: behavior is not specified by a test. Status: UNTESTED.
- DEC-17 Ledger: without a policy the ledger has 15 columns. With a policy it has 21 (6 extra), and the first 15 are bit-identical to the no-policy run (PassThroughPolicy test).

### Session 2 review notes

- (a) The engine's up-front weight validation is stricter than Session 1: it also checks the last date.
- (b) The policy's initial_peak is not wired to initial_equity.
- (c) The policy object is stateful, so a fresh one is needed for every run.
- (d) DEC-16 has no test.

## Addendum 2026-11-12 (T4 and T5, Session 2 test proofs)

- E1 (equivalent mutant, reviewer assessment, ASSUMPTION): M01 (trigger uses > instead of >= with the 1e-12 guard) survives because the two forms differ only when the drawdown lands exactly on K - 1e-12. M02 (guard removed) is killed, so the guard itself is tested. Accepted, no new test.
- R-1 (Session 4 runner requirement): every run of the 27-variant grid must build a fresh KillSwitchPolicy (use a factory). The policy object is stateful. M15 (state carried across runs) is NOT-MUTABLE because the code has no reset path, and no existing test reuses an instance across runs. The runner must not reuse an instance.
- DEC-16 remains OPEN: behavior when data ends mid-pause or with a trigger pending is not decided. The T5 net-of-cost scenario ends mid-pause without error but asserts nothing about the intended behavior. Owner decision required before Session 4.
- Test note: v2/tests/test_kill_switch_t5.py carries its own copy of _make_synthetic_adj_df instead of importing the one in test_engine_s2.py (low risk of drift). Its docstring label "Building Block B4" is unverified against the handoff.

## Addendum 2026-11-12 (DEC-16 decided)

- DEC-16 DECIDED (owner approved; supersedes the OPEN line of the 2026-11-12 addendum, which is not edited because this log is append-only): if the data ends during a pause or with a trigger pending, the episode is scored as observed (equity and drawdown as of the last date) and flagged INCOMPLETE. It is never dropped and never treated as completed. A sensitivity view that excludes INCOMPLETE episodes may be shown beside the main result, labeled as such.
- The INCOMPLETE flag is derived by the Session 3 scorer from the ledger. It is not a new engine column; DEC-17 (15 columns without a policy, 21 with one) stands.
- ASSUMPTION for Session 3 to fix and test: an episode is INCOMPLETE if the last ledger row has kill_active True (ended mid-pause), or if a trigger fired on the last row's close so the forced entry would have been on the next open (last-row operational_drawdown >= K with no active pause). The final rule belongs to the Session 3 spec.
- Rationale: this is censoring, the standard treatment of unfinished observations. Dropping the episode could hide the worst one, and treating it as completed would record a resume that never happened.

## Addendum 2026-11-12 (DEC-16 characterization tests, T6)

- DEC-16 is now covered by characterization tests (commit ebf0f22, v2/tests/test_dec16_end_of_data.py, 173 lines, sha256 893d6990c587e9a0eb90902ee61ecd7bbd7a7db51279d3da09b1dc6616ccd547). With data ending mid-pause (4 dates) and with a trigger pending at the last close (2 dates), the engine runs without error and every row equals the matching row of the full run (prefix invariance, check_exact=True). No engine change was made.
- Observed behavior at the end of data: a trigger fired on the last close shows kill_active False and days_in_pause 0 on that row, because the forced entry would be on the next open, which is outside the data. A mid-pause end shows kill_active True with days_in_pause below pause_days.
- Session 3 requirements carried from this work: (1) the scorer must derive INCOMPLETE from the ledger per DEC-16 and must handle a zero-row ledger (the engine returns an empty ledger, without raising, if its loop is cut to nothing); (2) under fill_delay=2 a trigger stays pending for two rows, and on the in-flight row drawdown may fall back below K while the trigger is still pending, so the ASSUMPTION rule "last-row operational_drawdown >= K with no active pause" can miss a pending trigger; Session 3 must test fill_delay=2 explicitly and, if the ledger cannot settle it, read the pending state from the policy object after the run (DEC-17 keeps the ledger at 15 or 21 columns); (3) _make_synthetic_adj_df now exists as separate copies in three test files (low drift risk, not a blocker).

## Addendum 2026-11-15 (Session 3 merged; DEC-18; CL-5; review dispositions)

- DEC-18 (owner, 2026-11-12, decided before any result exists): Criterion 2 is one-sided. gap_pp = (benchmark CAGR minus strategy CAGR) x 100. A variant passes Criterion 2 if and only if gap_pp <= 1.0, with a 1e-12 guard. A variant that beats its matched benchmark has a negative gap and passes. The direction in the frozen text was not found in the repo (plan lines 236-238 give only column names). This adds a rule beyond the frozen text.
- CL-5 (owner confirmed): each of the 27 variants is compared with its own matched benchmark, with the SPY weight solved from that variant's base-run never-reset max drawdown (DEC-5 tolerance). The centre variant's late-fill and 6 bps runs reuse that variant's base-run weight and 3 bps (DEC-4). Basis: plan Table 1 and D13 (CLAIMED).
- Stress scope closed: DEC-1 already says Criterion 5 is checked at the centre only and the other 26 points are not stress-tested. No all-27 stress view. If the centre fails, the outcome is FAIL and no neighbour ships.
- Scorer facts as built (from the session handovers, CLAIMED): 27-row grid target_vol {8,10,12}% x N {20,40,60} x K {7,8,9}%, centre 10/40/8; all 27 must pass Criterion 1; the plateau needs at least 21 of 27 on Criterion 2; limits 0.10 (Criterion 1), 1.0 pp (Criterion 2), 1.5 pp (Criterion 3, centre only).
- Finding 3 (episodes.py line 117, i >= sample_start_idx): closed, keep >=. Per DEC-2 the running peak starts from the true pre-sample high; per DEC-6 the episode in progress at sample start is eligible and marked truncated. Excluding it would be a new rule beyond the frozen text. Residual risk: a 1-day truncated episode could occupy one of the three deepest slots in a C4 slice that starts on such a day; the Session 4 read-only probes are listed in ROADMAP.md r10.
- Finding 4 (equal-depth ties sort on raw float): closed as a documented known limitation. Tripwire in the Session 4 output: if two adjacent ranked episode depths are within about 1e-9, stop and look. No tolerance rule added.
- Known limitations from the adversarial review, not fixed (findings 1, 8, 9, 10): solve_benchmark rejects an exact endpoint target through float noise (target 0.0 returns w = 1/2048); inf inputs and cost_rate >= 1.0 are not rejected; run_benchmark ignores extra trailing SHY dates; is_incomplete_episode reads the private policy attributes _in_pause and _opens_until_entry. Guards added at 693b841 for findings 2, 5 and 7: see ROADMAP.md r10.
- Criterion 3 source status: definition at phase2_design_plan_argon.txt line 207; frozen source not found; 1.5 pp is CLAIMED.
- Merged state: v2-core-portfolio at 693b841c4d568f2df16ee080b6c22fc76b3093b0, 92 tests passed. sha256 of the 8 Session 3 files at that commit (SEEN, formatted agent output):
  7170c136a12165a9b8718f0614610b3e4b9d792dceed1927b6028e387866528c  v2/benchmark.py
  af97c251fba5d8647b69a8643ea6018e7184afcb4da569b946e3a1e114043891  v2/episodes.py
  440b42f51cbb766c6c606eba2f4805040e414e29c9ab6c802b9f7e140288f1ce  v2/metrics.py
  8485de7020be409a6a4d549153b21d86f5b92204d6fec442a6ceb58014f67d26  v2/scorer.py
  81709d15f07984c4e15aa7f53498d67b778c6825602cfde8fc8a89660434bf4a  v2/tests/test_benchmark.py
  7e91d93047f032540340f79c962d33aa9a9dc2029d15f379b8e0007e7ab116b9  v2/tests/test_episodes.py
  b002a9f68026dfc5827a168275c398aef9d48f0777517410f9a5312dd120608c  v2/tests/test_metrics.py
  c24faf3f966110c21b92a8be234525a5d83770cf51ca0a77b8af89395f79c30e  v2/tests/test_scorer.py

## Addendum 2026-11-16 (DEC-19 paper-trading stages; delegated closures of findings 3 and 4; Criterion 3 basis; bot probe)

- DEC-19 (paper-trading stages; the owner chose the Stage 1 length of 3 months on 2026-11-16, the rest was proposed by Claude and is approved by the owner running this prompt; decided before any real-data result exists): paper trading starts only if Session 4 returns PASS on every criterion. A FAIL means no paper trading and no live capital for this version. Paper trading checks plumbing and cost assumptions; it does not test the 10% never-reset drawdown goal.
- DEC-19 Stage 0 (shadow run, no orders): at least 20 trading days. Each day the decision path produces target weights from that day's data and they are compared with an independent recompute by the backtest engine on the same data; gate: no weight differs by more than 1e-6 on any day. The kill-switch path is tested in this stage with injected synthetic price series (a decline that triggers the switch, then the pause, then re-entry); gate: the triggered state, pause and re-entry dates equal the engine's on the same series. Any mismatch stops the stage, is investigated, and restarts the 20-day count.
- DEC-19 Stage 1 (Alpaca paper orders): 3 months, about 63 trading days, same decision path. Gates: every order matches its target within the documented share rounding; no missed trading day and no unhandled error; mean realised cost per fill against the price the backtest assumes is at or below 3 bps over the stage; if the rolling mean over the latest 20 fills exceeds 6 bps (the stress level), stop and review. A failed gate stops the stage; the stage is not rerun with changed gates.
- DEC-19 live capital: only after both stages pass, the capital/broker/risk questions are answered, the structure and tax check for a Philippine resident is done, and the owner decides. No automatic promotion. The numbers in DEC-19 (20 days, 1e-6, 3 bps, 6 bps, 20 fills) are fixed now so they are not chosen after a result. UNCERTAIN: Alpaca paper-account eligibility for Philippine residents; whether paper fills model SHY dividends.
- Findings 3 and 4 (closed in the 2026-11-15 addendum): closures confirmed on 2026-11-16 by the owner's delegation to Claude. No change: keep >= at episodes.py line 117; raw-float tie sort with the 1e-9 tripwire. Reasons (INFERRED, code not re-read): a rule change after a real result would be data snooping because the whole sample has been seen; the 8 file hashes and the test and mutation proofs would be invalidated; an open item cannot be resolved mid-run; the tripwire stops a tie instead of resolving it silently.
- Criterion 3 source status (updates the 2026-11-15 line): the owner accepted 1.5 pp on 2026-11-16 as the plan's definition at phase2_design_plan_argon.txt line 207 (also 238 and 242). Correction: the plan also has Reading B (at least 21 of 27) at lines 100 and 279, which was not adopted; the plan text is not internally consistent. The frozen source is still not found, so 1.5 pp stays CLAIMED. A side-by-side read of lines 100, 207, 238, 242 and 279 is an open item.
- Bot probe and Deflated Sharpe trial count (proposed by Claude, approved by the owner running this prompt): spy_mean_reversion_bot (one commit, d06091b, 2026-11-04, hourly SPY 2016-01-01 to 2026-11-03, failed validation) is a different strategy and is not added to v2's trial count. No parameter-search evidence was found in two result files, which does not show that none was done. Its dates overlap about 11 of the roughly 24 years of v2's sample (CLAIMED), so it is a disclosed caveat. The Session 4 brief must report Deflated Sharpe at more than one trial count.

## Addendum 2026-11-16 (r12: Criterion 3 basis corrected)

- Correction to the 2026-11-16 addendum above (append-only, that text is not edited): the sentence that the plan text is not internally consistent, and that Reading B was the only other reading, overstates it. Plan line 96 says the frozen text is silent on where Criteria 3 and 5 apply; plan lines 99, 101 and 103 mark Readings A, B and C as rules added beyond the frozen text. The 1.5 pp figure appears at plan lines 100, 207, 238 and 279 (SEEN, formatted); line 242 has no number.
- DEC-1 is the adoption record for Reading A (Criterion 3 and Criterion 5 at the centre only). No decision changes. 1.5 pp stays CLAIMED because the frozen source is not found.
- phase2_design_plan_argon.txt sha256 is 8b39d57264581f36cb579312cd5ee2c457c776432798668e46c9ebc37ad79676 (SEEN, formatted).
- Session 4 requirement: the brief must define the centre-only no-kill-switch run used for the whipsaw cost.
