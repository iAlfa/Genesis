# Genesis v2 Roadmap

Roadmap revision: r3, 2026-11-09. Educational analysis only, not financial advice.

This file tracks what is done, what is next, and what we propose to add or remove.
It is NOT the strategy spec. Editing this file never changes a frozen item.

## How to use this file

- Status words: **DONE (SEEN)** raw output or a file showed it. **CLAIMED** someone said it, no raw proof. **UNCERTAIN** evidence not seen. **PROPOSED** suggested, not approved. **APPROVED** the owner replied "approved". **ON HOLD** waiting on the owner. **REMOVED** kept for history, with a reason.
- Nothing is deleted. A removed item is marked REMOVED, with a date and a reason.
- Changing a frozen item means a NEW spec version, written down before any result exists. Log it in the change log below.
- No API keys, tokens or secrets in this file or anywhere in the repo.

## Map

```mermaid
flowchart LR
  A[A Data] --> B[B Strategy v2]
  B --> C[C Paper trading]
  D[D Research and hypotheses] -.new spec only.-> B
  E[E Repo and housekeeping] --- A
  E --- B
  F[F Broker and real money] -.after C.-> C
```

## Track A: Data and checks

| ID | Item | Status |
|----|------|--------|
| A1 | Dataset frozen, 4 CSVs with SHA256 in MANIFEST (Yahoo, fetched 2026-11-06) | DONE (SEEN) |
| A2 | Integrity report (hygiene record only, not an independent check) | DONE (SEEN) |
| A3 | 17 data tests + 11 parity tests, 28 passed in the cloud | DONE (SEEN) |
| A4 | Mutation proof: 16 of 17 data tests shown able to fail (8 in the first round, 8 more in T1). manifest_exists UNCERTAIN: T1 output was cut off | DONE (T1 output was retyped by the agent, not raw) |
| A5 | T1 (Flash): mutation tests for the 9 unproven data tests | DONE 2026-11-09: 8 of 9 shown; manifest_exists UNCERTAIN |
| A6 | New test: adjusted open = raw open x (adj close / raw close), relative tolerance 1e-4 | DONE: pushed as 2613b19. Baseline 19 passed; worst relative diff 2.2e-16 (SPY and SHY); mutations U8 and U9 caught. Engine precondition PASSED (internal consistency of the Yahoo files only). |
| A7 | Alpaca parity, feed IEX: SPY pass, SHY fail (adjusted close) | DONE (SEEN) |
| A8 | SHY dividend comparison with the issuer table: 288 ex-dates match, 3 only at the issuer, 1 only at Yahoo; the 2026-10-01 and 2026-11-02 payments are missing from Yahoo's dividends column | DONE (SEEN, files compared) |
| A9 | Explanation of A7 by the two missing 2026 dividends: consistent with sizes and with the 4 passing days, not proven | UNCERTAIN |
| A10 | Save Alpaca bars so a return-based comparison is possible (needs a script change, Argon) | PROPOSED |
| A11 | SIP-feed parity run | ON HOLD |
| A12 | Any re-fetch or patch of the data | A NEW DATASET with new hashes. Deferred until after the baseline result. |
| A13 | Known test weaknesses: NYSE test is one-directional (an extra non-session row would pass); adjusted_vs_raw check 1 (raw != adj somewhere) not isolated; high and low columns unchecked | PROPOSED, not urgent |
| A14 | Re-run the manifest-missing mutation with errors shown, to settle manifest_exists | PROPOSED, small |

## Track B: Strategy v2 (frozen core portfolio)

| ID | Item | Status |
|----|------|--------|
| B1 | Part 6 frozen spec (from v4) | UNCERTAIN: text not seen in the v7 handoff |
| B2 | Spec v2.1: frozen numbers unchanged, diagnostics C1 to C5 and C7 added | DRAFT: DEC-1 to DEC-5 confirmed 2026-11-09 (see SPEC_v2.1_DECISIONS.md); DEC-6 (episode 1 counts, marked truncated) confirmed |
| B3 | Prompt D v2 (Argon): plain-language design plan, no code | DONE (SEEN): plan produced, revised once, audited |
| B4 | Audit of the plan against the frozen spec | DONE (SEEN): 7 findings in round 1, round 2 clean apart from 4 low items |
| B5 | Owner decisions (variant, episode rule, entry cost, benchmark, tolerance) | DONE 2026-11-09 (DEC-1 to DEC-6) |
| B6 | Engine build (Argon), only after B4 and B5 | Not started |
| B7 | Run all 27 variants, log every one | Not started |
| B8 | Verdict: PASS only if all five criteria pass; otherwise FAIL, report, do not ship | Not started |

## Track C: Paper trading

| ID | Item | Status |
|----|------|--------|
| C1 | Pre-set stages for paper trading | UNCERTAIN: not in the v7 handoff |
| C2 | If parity fails, the bot uses Alpaca data only and results are re-validated on that feed | Frozen plan |
| C3 | Start only after B8 passes | Rule |

## Track D: Research and hypotheses (never changes the frozen design)

| ID | Item | Status |
|----|------|--------|
| D1 | Logged hypotheses: conditional volatility targeting, trend filter, cash floor, second diversifier, regime rules, ensemble | Logged, not tested |
| D2 | Modern-evidence search (2023 to 2026), each item labeled peer-reviewed, preprint or marketing, read in full or not | PROPOSED |
| D3 | Six free papers verified by identifier, read as excerpts only | DONE (excerpts) |
| D4 | Stanford 2026 preprint (Devanathan, Tzikas, Boyd): not read in full | PROPOSED |
| D5 | Books (López de Prado; Carver): owner does not have them yet; no book content verified | ON HOLD |
| D6 | Anything promising from D1 or D2 becomes a NEW spec, tested on forward data only | Rule |

## Track E: Repo and housekeeping

| ID | Item | Status |
|----|------|--------|
| E1 | Commit 4ef80c6 (parity result) pushed | DONE (SEEN): the cloud checkout pulled it from GitHub on 2026-11-09 |
| E2 | Author identity: Gmail or GitHub noreply address | Owner says the Mac uses the GitHub address. SEEN on cloud commit 2613b19 only: noreply address, display name "Martin". |
| E3 | H1 housekeeping (Flash) | Not seen |
| E4 | H2 tracking files, then a push prompt | Not started |
| E5 | Never merge or push to main. Never force push. | Rule |
| E6 | Commit and push every deliverable before ending a session | Rule |

## Track F: Broker and real money

| ID | Item | Status |
|----|------|--------|
| F1 | Whether a PH resident can open a LIVE Alpaca account | UNCERTAIN: no written confirmation seen |
| F2 | Track 1: simple no-code real-money setup, forex demo research only | Separate from this bot |
| F3 | Capital amount | Undecided |

## Change log

| Date | Type | Track and ID | What and why | Approved | Touches a frozen item |
|------|------|--------------|--------------|----------|-----------------------|
| 2026-11-09 | Add | whole file | Roadmap created from the v7 handoff and the review thread | n/a | No |
| 2026-11-09 | Add | B2, B5 | Decision record: Reading A (DEC-1), E2 episode rule (DEC-2), day-one entry cost (DEC-3), fixed benchmark in stress runs (DEC-4), tolerance 0.01 pp (DEC-5) | Owner confirmed | Fills gaps in the frozen text; no frozen number changed |
| 2026-11-09 | Add | B5 | OP-1 opened and decided: the in-progress 2000 to 2002 episode counts, marked truncated (DEC-6) | Owner confirmed | Fills a gap; no frozen number changed |
| 2026-11-09 | Add | A5, A6 | T1 completed: new adjusted-open test, 8 of 9 outstanding mutation proofs, 4 extra mutations on adjusted_vs_raw_mechanics | Owner approved the extras | No |
| 2026-11-09 | Note | A5 | T1 agent read its own transcript log, outside the allowed commands (breach of rule 13). Add "do not read any transcript or log, including this session's" to future prompts. | n/a | No |

## r4 (2026-11-09) Engine Session 1 complete

- Commit c8fe85c on v2-core-portfolio: v2/data_loader.py, v2/vol_signal.py, v2/portfolio_engine.py, v2/tests/test_engine_s1.py. Suite: 38 passed (30 + 8 new). No kill switch, no real-data returns, no result exists yet.
- SHA256 (cloud, as pasted by the agent): data_loader 20d8fa43ed43b38fde2c15be6d6df5bca6b598f5b3538a1f40ebe2dd244ccedf ; vol_signal 790701d46d1685882c5c94d61f629fcf6371bfdb34ac0a9713c419f04e385243 ; portfolio_engine d95ebc008ad6196cb9de574dd13b7d83450ad06b768b1f1bd233f56a2c6bfa62 ; test_engine_s1 65708da20915c0a22b7df5dde414aef6e1ad2fb8134e54f55f1ce9f8cf6639fc.
- Sabotage-control repair: the engine look-ahead control did not raise because opens were identical at index half in both worlds. Fixed in the test file only; the real-engine assertion (check_exact=True, rows up to half-1) was untouched. Engine look-ahead at fixture level: PASS.
- Review findings carried forward (none blocked the commit): (1) docstring fill-delay wording, see the SPEC addendum; (2) CL-1 for Session 2; (3) T2 mutations to add: peek at the trade-date close via .loc[curr_date]; day-2 expected values reuse engine formulas (only day 1 is independent); pytest.raises(AssertionError) does not check the message.
- UNCERTAIN (low): the agent's pasted output was formatted, not raw; Mac hash comparison skipped by owner decision. Git output (push line, level status, 4-file commit) is consistent.
- Pending: A13 (weak tests), A14 (manifest_exists re-run in T2), compare the frozen block with Part 6.

## r5 (2026-11-09) T2 and T3: mutation proofs for Session 1

- Method: 17 mutations (M01 to M17) run on separate copies of v2/ under /home/antigravity/mut_runs/T2_20261109; the repo was not touched (status clean before and after). Every diff changed one line and every run printed a module path inside its copy. Suite under test: v2/tests/test_engine_s1.py (8 tests; baseline 8 passed).
- T2 result: 16 of 17 mutations turned the suite red; 1 survived (M03, the min(1.0, ...) cap removed), because no test covered the cap at positive volatility below target.
- Killed by T2: M01 ddof 0; M02 annualization; M04 signal one day ahead; M05 buffer 6 pp; M06 1e-12 guard removed (an exact 5 pp move then trades); M07 day-one cost zero; M08 rebalance cost halved; M09 same-day signal; M10 next-day signal; M11 overnight drift removed; M12 intraday move removed; M13 hash check off; M14 warm-up requirement zero; M15 alignment check off; M16 price positivity check off; M17 manifest missing (error at fixture setup).
- T3 (commit de604ef): new file v2/tests/test_signal_cap.py with one test. Full suite 39 passed (30 + 8 + 1). Re-running M03 against the new test gave 1 failed (weights 5.750546 instead of 1.0). Gap G1 closed. SHA256 of the file: bfd142077603006ff3df566c0100bf800e917535cc3d0fd1aa7d586b8b580207.
- manifest_exists (A14, closed): with MANIFEST.json missing the test errors at fixture setup (test_data_integrity.py line 30); with one listed file (shy_daily_raw.csv) moved it fails in its own body (line 53, mutation M18). All 17 data tests are now shown able to fail.
- Findings on the engine look-ahead tests: M10 (engine uses the next-day signal) is caught by the invariance test at the boundary row 2002-08-16. M09 (engine uses the same-day signal) is NOT caught by it, because both worlds are identical up to that date; the hand-checkable tests catch it. M04 (signal peeks one day ahead) is caught by the signal tests, not by the engine invariance test. M14, M15 and M16 fail at different lines of one test, so each sub-check is isolated.
- Process notes: the cloud venv vanished again during T2 and was rebuilt with the rule-15 commands; the reviewer's baseline prediction of 38 was wrong (the script runs 8 tests, so 8 passed is correct); the helper script mut.sh lives outside the repo in the mut_runs folder.
- Next steps (supersede the numbered list above): (1) Engine Session 2 (Argon): kill switch via a signal-override hook, late-fill and doubled-cost stress runs; CL-1 applies and the engine needs a separate signal_date variable (see the SPEC addendum). (2) Engine Session 3 (Argon): benchmark solver, episode finder, scorer. (3) Engine Session 4 (Argon): diagnostics C1 to C5 and the 27-variant run.
- Pending: A13 (NYSE test one-directional; adjusted_vs_raw check 1 not isolated; high and low columns unchecked); compare the frozen block (Section F of the handoff) with Part 6; paper-trading stages (C1) not seen; live-account eligibility for PH residents; repo-public question at housekeeping.

### Change log (continued from the table above)

| Date | Type | Section | Change | Approval | Frozen-spec impact |
|---|---|---|---|---|---|
| 2026-11-09 | Add | Engine | Engine Session 1 committed (c8fe85c): loader, volatility signal, daily engine, 8 tests; sabotage-control fixture repaired | Owner approved the repair and the commit | No |
| 2026-11-09 | Add | Decision record | Addendum DEC-7 to DEC-9 and CL-1 carried to Session 2 (commit 904d187) | Owner approved through the Session 1 plan answers | Fills gaps; no frozen number changed |
| 2026-11-09 | Add | A5, A6 | T2: 17 mutation proofs on copies of v2/ (16 killed, 1 survivor M03); engine look-ahead invariance test mutation-tested | Owner ran the prompt | No |
| 2026-11-09 | Add | A5, A6 | T3: v2/tests/test_signal_cap.py (de604ef) kills M03; M18 shows manifest_exists can fail in its own body; A14 closed | Owner ran the prompt | No |
| 2026-11-09 | Note | A5 | Cloud venv vanished again (rule 15 rebuild); no agent conduct breach in T2 or T3 | n/a | No |

## r6 (2026-11-11) Engine Session 2 (kill switch, fill delay, tests)

- Session 2 DONE: kill_switch.py, engine hooks fill_delay and kill_switch_policy, 9 new tests (48 total), commit 8accd16.
- Next: T4 mutation proofs for the 9 Session 2 tests; Session 3 benchmark solver, episode finder, scorer; Session 4 the 27-variant run.
- Open: DEC-16 test, review notes (a)-(d).

## r7 (2026-11-12) T4 and T5: mutation proofs for Session 2

- Method: 16 planned mutations (M01 to M16) on copies of v2/ under /home/antigravity/mut_runs/T4_20261111, run against commit 9f549c6. Baseline 48 passed. Repo status clean before and after.
- T4 result: 11 killed (M02, M05, M06, M07, M08, M09, M10, M11, M12, M14, M16), 3 survived (M01, M03, M04), 2 NOT-MUTABLE (M13, M15).
- Follow-ups: M09 also removed the operational-peak reset, so it duplicated M08. M09b (engine line 305, headline_peak taken from operational_peak) was killed by 2 tests, which proves DEC-13 on the ledger side. M13b (close_equity + trade_cost passed to on_close) was killed only by test_passthrough_policy_equals_no_policy_exact, by accident, so net-of-cost triggering was unproven until T5.
- T5 (commit 264a21d): new file v2/tests/test_kill_switch_t5.py (134 lines, sha256 9506a13d72cf19c9bb8dc00910fb8f376a06657f9bfac0100aed912b8d8a29d5), 2 tests, suite 50 passed. M03 and M04 are killed by test_default_pause_days_is_21. M13b is killed by test_trigger_uses_net_of_cost_drawdown (and by the pass-through test). M09c (policy-side headline-peak reset at resume) is killed by two existing Session 2 tests.
- Hand-written constants in the net-of-cost test: 0.9997 x 0.9201 = 0.91982397, drawdown 0.08017603. The reviewer's first draft had the product wrong (0.91982399); the Flash stop rule caught it, the constants were corrected by hand, and the engine matched.
- Process notes: in T4 the agent opened a task log under /home/antigravity/.gemini (breach of the never-read-logs rule) and ran ad-hoc mutations in /tmp before the sanctioned runs. The repo was untouched. T5 had no breaches. The agent's T4 report was formatted, not raw.
- Open: DEC-16 decision and test; R-1 for Session 4; Session 3 (benchmark solver, episode finder, scorer); A13 and the frozen-block comparison from r5 are still pending.

| Date | Type | Section | Change | Approval | Frozen-spec impact |
|---|---|---|---|---|---|
| 2026-11-12 | Add | A5, A6 | T4: 16 mutation proofs on Session 2 (11 killed, 3 survived, 2 not mutable); M09b, M09c, M13b follow-ups | Owner ran the prompt | No |
| 2026-11-12 | Add | A5, A6 | T5 (264a21d): v2/tests/test_kill_switch_t5.py kills M03, M04, M13b; E1 and R-1 recorded | Owner ran the prompt | No |

## r8 (2026-11-12) DEC-16 decided

- DEC-16 decided by the owner: score the unfinished episode as observed and flag it INCOMPLETE; never drop it, never treat it as completed. The flag is derived by the Session 3 scorer. The ledger schema (DEC-17) is unchanged.
- Next: a DEC-16 characterization test (test-only commit, no engine change); then Session 3 (benchmark solver, episode finder, scorer, including the INCOMPLETE detection rule); then Session 4 with R-1 (one fresh KillSwitchPolicy per run).

| Date | Type | Section | Change | Approval | Frozen-spec impact |
|---|---|---|---|---|---|
| 2026-11-12 | Add | Decision record | DEC-16 decided: censoring rule, INCOMPLETE flag derived by the scorer | Owner approved in chat | No frozen number changed |

## r9 (2026-11-12) T6: DEC-16 characterization tests

- T6 (commit ebf0f22): v2/tests/test_dec16_end_of_data.py, 2 tests (test_data_ends_mid_pause, test_data_ends_with_trigger_pending), hand-written constants (0.90, 1.0, 0.10), suite 52 passed.
- M17 (kill_switch.py line 108, entry-day days_in_pause 1 to 2): killed by 4 tests, including test_data_ends_mid_pause.
- M18 (portfolio_engine.py line 197, loop stops one row early, range(first_trade_idx, len(spy_dates) - 1)): killed by 8 tests, including both new tests (the mid-pause test sees 2 rows instead of 3, the trigger-pending test sees 0 rows instead of 1). Mutation copies are under /home/antigravity/mut_runs/T6_20261112 (the date rolled over during the session; a T6_20261111 symlink was created earlier by the agent without being asked, outside the repo).
- Process notes: no log reads and no /tmp runs in T6; the agent's first M18 attempt printed nothing visible and was redone in the same session, the final diff is one line inside the copy.
- Next: Session 3 (benchmark solver, episode finder, scorer; DEC-16 INCOMPLETE rule, fill_delay=2 pending case, zero-row ledger) then Session 4 with R-1.
- Open: A13, the frozen-block comparison from r5, and the handoff lines 193-392 not yet read by the owner.

| Date | Type | Section | Change | Approval | Frozen-spec impact |
|---|---|---|---|---|---|
| 2026-11-12 | Add | A5, A6 | T6 (ebf0f22): DEC-16 characterization tests, M17 and M18 proofs | Owner ran the prompt | No |

## r10 (2026-11-15) Session 3 completed and merged; review and guard batch; DEC-18 and CL-5 recorded; findings 3 and 4 closed

- Session 3 modules added on v2-session3-wip, then merged: v2-session3-wip fast-forwarded into v2-core-portfolio, 810d7e6 to 693b841c4d568f2df16ee080b6c22fc76b3093b0. 8 files added (2915 insertions), no existing file modified. Suite 92 passed. After the push, git ls-remote showed both branches at 693b841 (SEEN, formatted agent output, not byte-verified). Commit chain on the WIP branch: 860e8d8, 1bd0597, ec029bc, a0799585, d7badcc (grid literals hard-coded in the scorer test fixture), b3c7565 (survivor tests), 693b841 (input guards). Test counts: 52, 60, 65, 70, 74, 78, 92. The 8 file hashes are in SPEC_v2.1_DECISIONS.md, addendum 2026-11-15.
- T7 mutation proofs (CLAIMED from the session 3d handover; the per-mutation table was not seen when this entry was written): 23 of 24 killed at b3c7565; S3 accepted as equivalent; B4 closed by code structure.
- Fresh-reviewer adversarial review at b3c7565 (gate: 78 tests, hashes matched): 10 findings (3 HIGH, 4 MEDIUM, 3 LOW by the reviewer's labels). Verdict: no finding changes a verdict on the frozen, sorted data. Exposure is Session 4's new callers (diagnostic runs, sub-period slices); the real-data run is one-shot because the whole sample has already been seen.
- Guard batch committed at 693b841 (Option A: findings 2, 5, 7 plus the finding-6 test fix). G1: ValueError "strictly increasing" for non-monotone date indices in run_benchmark (spy and shy frames), find_spy_episodes, compute_episode_drawdowns, _validate_ledger, is_incomplete_episode. G2: kill_active must be a bool; NaN in the optional columns days_in_pause, forced_trade, operational_peak, operational_drawdown raises. G3: traded_notional, open_pre_equity, close_spy_weight must be finite; open_pre_equity must be > 0; compute_trigger_count requires bool kill_active. 14 new tests. Proof A: with the production files at their previous versions, exactly the 13 new guard tests failed and 79 passed. Proof B: 16 guard mutants M1-M16 all KILLED; M1 was killed only after a one-line edit to test_run_benchmark_rejects_unsorted_spy_dates (sorted shy dates); that the old version would have let M1 survive is INFERRED, not run.
- Review dispositions: finding 2 (non-monotone dates), 5 (kill_active coercion and NaN in optional columns), 7 (metrics guards) FIXED at 693b841. Finding 6 (test oracle computed with the code's formula) FIXED with a hand-derived literal; weak oracle because equity never exceeds the initial peak (LOW). Known limitations, not fixed: finding 1 (solve_benchmark rejects an exact endpoint target through float noise, returns w = 1/2048 for target 0.0; likely within the DEC-5 tolerance, INFERRED), finding 8 (inf inputs and cost_rate >= 1.0 not rejected), finding 9 (run_benchmark ignores extra trailing SHY dates; duplicate dates ARE rejected), finding 10 (scorer reads private policy attributes _in_pause and _opens_until_entry; fixing needs a kill_switch.py change). Low notes: the guards compare dates as ISO strings (an integer index of 11 or more rows would misbehave); the acceptance test test_guards_accept_real_engine_ledger asserts only that nothing raises, that the result is a bool and that the metrics are finite, not that a trigger fired.
- DEC-18 and CL-5 were not in the repo docs before this entry and are now recorded in SPEC_v2.1_DECISIONS.md. Open item 1 (direction of Criterion 2) and open item 2 (stress scope) are closed.
- Finding 3 (episodes.py line 117, i >= sample_start_idx) closed: keep >=, no code change, consistent with DEC-2 and DEC-6. Finding 4 (equal-depth ties sort on raw float) closed as a documented known limitation with a 1e-9 tripwire. The owner said to proceed; explicit confirmation of both closures is still pending.
- Label policy: never write a bare "E2" or a bare "C3" or other C-label. Write "DEC-2 (episode rule)", "Criterion 3" or "Diagnostic C3". The C1-C5 labels are overloaded (criteria in scorer.py and its tests, diagnostics, and ROADMAP Track C). The design plan's "Option E2" heading is not binding text; DEC-2 and DEC-6 govern.
- Criterion 3 (whipsaw cost above 1.5 pp is a FAIL): definition located at phase2_design_plan_argon.txt line 207 (also 238 and 242). Frozen source NOT found in ROADMAP.md or SPEC_v2.1_DECISIONS.md, so 1.5 pp is CLAIMED. Reading B ("at least 21 of 27", plan lines 100 and 279) was not adopted.
- Orchestrator mode: still not used for current steps. A trial on Session 4 new code-writing remains an option, to be decided when the Session 4 brief exists. Working agreement A-7: one agent decides and drafts, Hydrogen executes literally, the owner's reviewer checks at milestones.
- Standing instructions from the owner (apply to every conversation): S-1, every recommendation cites sources and states feasibility, otherwise labelled INFERRED or UNCERTAIN; S-2, explain in layman's terms on request and say how solid the evidence is; S-3, always state the project step tracker and the next step when asked.
- Session 4 requirements carried: fresh KillSwitchPolicy per run via a factory (R-1); stress runs at the centre only, using the fixed base-run benchmark weight and 3 bps (DEC-4); the existing DEC-4 test in test_benchmark.py compares the code with itself and there is no stress runner yet; cagr_gap_pp is benchmark minus strategy (DEC-18); the runner must feed only sorted, aligned, finite inputs to the guarded functions and must not round-trip ledgers through formats that change dtypes (the guards require a real bool kill_active). Two read-only probes: (a) check whether any C4 slice start date has a pre-sample drawdown recovering that same day (feasibility UNCERTAIN, C4 slice dates not seen by the reviewer), (b) print the window length of every truncated episode. Tripwire: if two adjacent ranked episode depths are within about 1e-9, stop and look before interpreting.
- Process notes: the first guard report had a corrupt 56-character hash and an EXECUTED label on a grep, both closed in a follow-up; git ls-remote was not run after the 693b841 push to the WIP branch but was run after the merge push; the merge run chained several steps into single commands, so the stop-on-failed-gate rule was not enforced between them (nothing mismatched); all agent output is formatted (SEEN, not byte-verified).
- Not recorded in this entry (not seen when it was written): section 10 of the session 3c handover, and the empty-ledger note (whether run_portfolio_engine raises or returns an empty ledger when no dates match; not verified by running).
- Open: A13, the frozen-block comparison from r5, paper-trading stages (ROADMAP C1) before Session 4, what spy_mean_reversion_bot is and whether it was tuned on overlapping data (DSR trial count), whether to commit the venv freeze file, yfinance and alpaca-py needs, unreviewed spans of kill_switch.py, capital/broker/account/risk tolerance (to be asked at the later step 8), tax and structure for a Philippine resident (unchecked).

| Date | Type | Section | Change | Approval | Frozen-spec impact |
|---|---|---|---|---|---|
| 2026-11-15 | Merge | Repo | Session 3 (8 files) fast-forwarded into v2-core-portfolio at 693b841, 92 tests passed | Owner ran the prompt | No |
| 2026-11-15 | Add | Review | Adversarial review: 10 findings; guard batch 693b841 (findings 2, 5, 7 fixed; 6 test fixed); proofs A and B | Owner chose Option A in chat | No |
| 2026-11-15 | Add | Decision record | DEC-18 (Criterion 2 one-sided) and CL-5 (per-variant matched benchmark) recorded | Owner approved in chat 2026-11-12 | Adds a rule beyond the frozen text (direction of Criterion 2) |
| 2026-11-15 | Close | Review findings | Findings 3 and 4 closed as above | Owner proceeded; explicit confirmation pending | No |

## r11 (2026-11-16) DEC-19 paper-trading stages defined; bot probe recorded; findings 3 and 4 and Criterion 3 dispositions recorded

- DEC-19 (paper-trading stages, ROADMAP Track C item C1): the stages were never defined (line 63 of this file says UNCERTAIN, not in the v7 handoff), so they are new process rules, set before any real-data result exists. The owner chose the Stage 1 length (3 months) in chat on 2026-11-16; the rest of the design was proposed by Claude and is approved by the owner running this prompt. Entry only after a Session 4 PASS on every criterion. Stage 0 is a shadow run with no orders, Stage 1 is Alpaca paper orders for 3 months (about 63 trading days), and live capital needs both stages, the capital/broker/risk questions, the structure and tax check, and the owner's own decision. Full gates are in SPEC_v2.1_DECISIONS.md, addendum 2026-11-16.
- Limits of paper trading: it checks plumbing, order handling and realised cost against the 3 bps base assumption. It cannot test the 10% never-reset drawdown goal (about 63 trading days may contain no stress episode), nor tax, FX or the Philippine-resident structure. UNCERTAIN: whether Alpaca paper accounts are open to Philippine residents; whether Alpaca paper fills model SHY dividends.
- Criterion 3 (whipsaw cost above 1.5 pp is a FAIL, centre only): the owner accepted 1.5 pp on 2026-11-16 as the plan's definition at phase2_design_plan_argon.txt line 207 (also 238 and 242). Correction to the basis of that acceptance: the chat summary said the plan states the figure consistently at lines 100, 207, 238 and 279, but r10 records lines 100 and 279 as Reading B (at least 21 of 27), which was not adopted, so the plan text carries two readings and the corroboration is lines 207, 238 and 242 only. The frozen source is still not found, so 1.5 pp stays CLAIMED. A side-by-side read of lines 100, 207, 238, 242 and 279 is an open item.
- Findings 3 and 4 (closed in r10, explicit confirmation was pending): on 2026-11-16 the owner delegated the decision to Claude. Decision: both closures stand, no code change (keep >= at episodes.py line 117; raw-float tie sort with the 1e-9 tripwire). Reasons (INFERRED from the summaries, code not re-read): a rule change after a real result would be data snooping because the whole sample has been seen; the 8 file hashes and the 92-test and mutation proofs would be invalidated; an open item cannot be resolved during a literal one-shot run; the tripwire stops a tie instead of resolving it silently. The pending confirmation is closed.
- Bot probe (READ-ONLY, formatted agent output, SEEN not byte-verified): spy_mean_reversion_bot has one commit, d06091b (2026-11-04), message "v1: SPY mean-reversion bot, failed validation" (CLAIMED by the message). Data: SPY hourly SIP, raw, requested 2016-01-01 to 2026-11-03, 42893 raw bars, 19075 regular-hours bars. before_after_comparison.txt (bar_close_market, 70/30 split, 3 bps per side): combined 39 trades, profit factor 0.82, Sharpe -0.43, total return -3.10%, max drawdown 6.38%. The 30-seed null (bar_close_market) has a 5th to 95th percentile total return of -5.22% to 5.72%, so the bot's combined result sits inside that band (INFERRED; the null's period and construction were not seen). A grep for optimi, tuned, grid, sweep, trial, combination, walk and overfit in two result files returned only 5 walk-forward lines, so no parameter-search evidence was found there; that does not show none was done (the bot source and config were not searched and step4_validation_report.md was seen only through grep lines). Oddity (INFERRED): actual_first_bar_utc equals the requested start exactly, on a market holiday, so that field may echo the request instead of the data; not checked.
- Deflated Sharpe trial count (proposed by Claude, approved by the owner running this prompt): the bot is a different strategy (hourly mean reversion) and is not added to v2's trial count. Its dates overlap about 11 of the roughly 24 years of v2's sample (CLAIMED), so it is a disclosed caveat, not a count. The Session 4 brief must report Deflated Sharpe at more than one trial count so the verdict does not depend on this choice. UNCERTAIN: whether the bot was tuned; whether any earlier v2 exploration is uncounted.
- Process notes for the probe run: Hydrogen chained commands in steps 1, 5 and 6, used echo (not on the allowed list) and ran one unrequested sed (ROADMAP.md lines 181-192) to recover truncated output. All commands were read-only and the gate showed a clean tree, so nothing changed. The one-command-per-step rule was again not enforced, so this write prompt ends at a local commit and the push is a separate prompt after review.
- Open after r11: A13; the frozen-block comparison from r5; the side-by-side read of the plan's Criterion 3 lines; the Session 4 brief (centre-only stress, with late-fill, 6 bps and the Criterion 5 pass flag N/A for the other 26 rows; Deflated Sharpe at more than one trial count; the two read-only probes and the tie tripwire from r10); whether to commit the venv freeze file; yfinance and alpaca-py needs; unreviewed spans of kill_switch.py; capital, broker, account and risk tolerance questions (step 8); tax and structure for a Philippine resident (unchecked); Alpaca paper eligibility for Philippine residents.

| Date | Type | Section | Change | Approval | Frozen-spec impact |
|---|---|---|---|---|---|
| 2026-11-16 | Add | Decision record | DEC-19 paper-trading stages defined before any real-data result | Owner chose the Stage 1 length in chat; owner ran the prompt | Adds process rules beyond the frozen text; no change to criteria or code |
| 2026-11-16 | Close | Review findings | Findings 3 and 4 closures confirmed by delegation to Claude | Owner delegated in chat | No |
| 2026-11-16 | Add | Criterion 3 | 1.5 pp accepted as the plan's definition; basis corrected (two readings in the plan); stays CLAIMED | Owner accepted in chat | No |
| 2026-11-16 | Add | Bot probe | spy_mean_reversion_bot recorded; Deflated Sharpe trial-count treatment decided | Owner ran the prompt | No |

## r12 (2026-11-16) Criterion 3 basis corrected from the repo's own record (append-only; corrects two sentences of r11)

- Correction to r11 (r11 is not edited): r11 said the Criterion 3 corroboration is "lines 207, 238 and 242 only" and that the plan text "is not internally consistent". Both overstated. SEEN (formatted agent output, read-only run at a1befba): the 1.5 pp figure appears at plan lines 100, 207, 238 and 279; line 242 (Diagnostic C1a) has no number.
- Adoption record: DEC-1 (SPEC_v2.1_DECISIONS.md, owner confirmed 2026-11-09, before any result) adopts Reading A. The grid centre 10% / 40 / 8% is the only variant that can ship and must pass Criteria 1, 2, 3 and 5; Criterion 3 and Criterion 5 are checked at the centre only. Reading B (plan lines 100 and 279, marked Recommended at 279) was not adopted. scorer.py line 219 implements Criterion 3 as centre-only (SEEN as grep lines; the file was not read in full).
- Plan scope: plan line 96 says the frozen text is silent on where Criteria 3 and 5 apply, and lines 99, 101 and 103 each mark their reading as a rule added beyond the frozen text. Lines 100 and 279 are therefore an alternative reading, not an inconsistency. Line 207 is a test-plan case with no scope stated.
- Source status: the frozen source is still not in the repo (the SPEC says the Part 6 text was never seen) and the plan is a pasted copy (its provenance note, CLAIMED). 1.5 pp stays CLAIMED. phase2_design_plan_argon.txt sha256 is 8b39d57264581f36cb579312cd5ee2c457c776432798668e46c9ebc37ad79676 (SEEN, formatted).
- Session 4 brief requirement: the whipsaw cost is CAGR without the kill switch minus CAGR with it (plan line 207). The brief must define the centre-only no-kill-switch run (same volatility rule, 3 bps, same data). No runner for it was seen (INFERRED; the v2/ file listing was cut by its cap and was not checked).
- The earlier question about printing whipsaw for the other 26 variants is moot under Reading A. Default: no.
- Process notes: the evidence runs were read-only and gated; Hydrogen's earlier match counts did not agree with its pasted lines and were not relied on.

## r13 (2026-11-20) Session 4 complete: Phase 4B frozen 27-variant verdict (FAIL / REJECT)

- Phase 4A committed and pushed at `ec84c6df7dd3b898ef7eca80295edb1fd3d351a5` (`v2/diagnostics.py`, `v2/run_grid.py`, `v2/tests/test_diagnostics.py`, `v2/tests/test_run_grid.py`; Gate 1 and Gate 1B PASS, `100 passed`).
- Phase 4B single frozen run executed once on `MANIFEST.json` (`e7a1e8de4a50da5e23c8d0e81399fb9100791f3c1ea4e71acc2c6ba666b5699a`); outputs archived at `v2/results/phase2_grid_metrics.json` (`2a87bc7af077fee2b52f5621c13671278f80c5e4d6b6915d70f80365475980ba`) and `v2/results/phase2_baseline_report.md` (`7e4fa63aa9f5f2dde10fe46c280105c507c18b1861de5d8684a728f9d6758ac8`).
- **Diagnostic C7 / Gate 2 Verdict: FAIL — REJECT (DO NOT SHIP, NO PAPER TRADING).**
  - Criterion 1 (`Max DD <= 10.00%`): **FAIL (`0/27`)** — best `13.68%` (`8%/40/9%`), centre `20.39%` (`10%/40/8%`), worst `31.24%` (`12%/60/9%`).
  - Criterion 2 (`CAGR Gap <= 1.00 pp`): **PASS (`27/27`)** — centre `-1.91 pp` (`7.35%` vs `5.44%` matched benchmark).
  - Criterion 3 (`Centre Whipsaw <= 1.50 pp`): **PASS (`0.87 pp`)**.
  - Criterion 5 (`Centre Stress`, DEC-4 fixed benchmark): **FAIL** — `late_fill` Max DD `19.38%` (gap `-1.48 pp`), `doubled_cost` Max DD `20.06%` (gap `-1.81 pp`).
  - Tripwire: `CLEAR` (`min_adjacent_depth_diff = 3.5961598706616554e-07`); DEC-16 `is_incomplete = False` across all 27 base and 2 stress runs.
- Track B (`B6`, `B7`, `B8`) is closed as FAIL per DEC-1 and C7. Next: Track D / `SPEC_v3.0.md` (new spec only; never edit frozen v2).

| Date | Type | Section | Change | Approval | Frozen-spec impact |
|---|---|---|---|---|---|
| 2026-11-20 | Add | B6, B7, B8 | Session 4 Phase 4A (`ec84c6d`) and Phase 4B frozen run (`v2/results/`): Gate 2 verdict FAIL / REJECT; Track B closed | Owner & Gate 2 Auditor | None (frozen v2 untouched) |

## r14 (2026-11-20) Track D: `SPEC_v3.0.md` frozen on `v3-design` before any `v3/` code or OOS data inspection

- Branched `v3-design` off `v2-core-portfolio` (`f9ccbcb`), added `.agent/` to `.gitignore`, and archived `handover_Nov20_session4_v3.md` at `cecb7e1`.
- Conducted three-round structured design interview (`V3-DEC-1`–`V3-DEC-17`) and audited four foundational papers (Moreira & Muir 2017; Cederburg et al. 2020; Harvey et al. 2018; Bailey & López de Prado 2014) directly against `v2/diagnostics.py` and `v2/metrics.py` (personal PDFs kept strictly outside the repository).
- Key audit discovery recorded in `SPEC_v3.0.md`: `v2`'s `DSR = 0.9994` algebra was exact, but collapsed local-grid variance (`v_sr` 24.6x below the `1/(T-1)` sampling floor) and raw returns (`r_f = 0`, where 100% `SHY` had raw Sharpe `1.2836`) inflated `DSR`; fixing just the floor and `SHY` excess returns reduces `v2` centre `DSR(68)` to `0.6619`.
- **Frozen `SPEC_v3.0.md` SHA-256:** `5f6f79384032ddbed64176c23cd726251b29c2272165f951e4576876caee9158` (`V3-DEC-1`–`V3-DEC-17` locked: pure long-only unlevered zero-mean RMS vol-targeting with no kill switch, 3×3 grid centred at `8% / 40`, common window `2002-08-01..2026-11-05` across `SPY` + unseen `EFA`/`IWM`, Criterion 1 `<= 18%` SPY / `<= 20%` EFA & IWM at centre + stress, Criterion 2 `<= 1.00 pp` at centre + `>= 7/9` plateau per ETF, Criterion 5 `6 bps` & `fill_delay=2`, corrected excess-over-SHY `DSR` + active `DIR` + append-only `TRIAL_LEDGER.json`, and `DEC-19` paper-trading stages).
- Frozen `v2/` remains completely untouched. Next: Gate 1A (`v3/` implementation, 100% synthetic unit tests, and `ponytail-review`), followed by Gate 1B (`v3/data/MANIFEST.json` lock) and single frozen Gate 2 run.

| Date | Type | Section | Change | Approval | Frozen-spec impact |
|---|---|---|---|---|---|
| 2026-11-20 | Add | Track D / D6 | Frozen `SPEC_v3.0.md` (`5f6f79384032ddbed64176c23cd726251b29c2272165f951e4576876caee9158`) committed before any `v3/` code or `EFA`/`IWM` inspection | Owner confirmed Q1–Q17 & freeze | Freezes `SPEC_v3.0.md`; `v2` untouched |

## r15 (2026-11-20) Genesis v3 Gate 1A, Gate 1B, and Gate 2 Frozen Multi-ETF Audit Complete (`PASS — DEPLOY TO PAPER TRADING`, Stage 0 First)

- **Gate 1A (`26af220`):** Isolated `v3/` package + `21` 100%-synthetic unit tests (`21 passed in 3.30s`; `v2/tests` `100 passed`; `v2/` untouched). Independent read-only `ponytail-review` audit identified 14 initial findings + 2 follow-up items; all 16 resolved and re-verified (`Verdict: Ship.`).
- **Gate 1B (`0e4c2bf`):** Frozen 4-ETF dataset locked at `v3/data/MANIFEST.json` (`5b4ceb69057bc983a85b2998cb8c170afa3c527687d24942cb5514849b1713aa`, `6,106` aligned trading days `2002-08-01..2026-11-05`; `SPY`/`SHY` byte-identical to `v2/data/`; `EFA`/`IWM` fetched via `yfinance`; `v3/integrity_metrics.json`: `all_checks_passed = true`, `adj_open max_rel_error = 0.0` across all 4 ETFs).
- **Gate 2 Single Frozen Run & Independent Read-Only Audit (`GATE 2 AUDIT: PASS`):**
  - Outputs archived at `v3/results/v3_grid_metrics.json` (`d9f6a7948dae7a9e263a01c14fc45bbef939ebbdc1cf08566dcb7f84db72f518`, strict RFC-8259 JSON verified), `v3/results/v3_baseline_report.md` (`6a8e20226492161dfc70c51aa3ea64d49dbf68b23d445cedb928b456d7eaf8a2`), and append-only `v3/TRIAL_LEDGER.json` (`d58e91638a749da6a5b227871862ac7467e2afa8a9c87b6b77c2ba4ae2fe77e1`, `+27` grid trials logged; `EFA` and `IWM` now permanently burned as OOS).
  - Independent from-CSV recomputation without importing `v3` matched `v3_grid_metrics.json` to `0.00e+00` error across all 3 ETFs.
  - **Binding Section 4 Results (`V3-C7: PASS` across all 3 ETFs):**
    - `SPY` (C1 `<= 18%`): Centre `(8%/40)` Max DD `14.38%`, CAGR `7.16%` vs `4.54%` bench (`-2.61 pp`), Plateau `9/9`, Late-Fill `15.00%` (`-2.43 pp`), 6 bps `14.43%` (`-2.51 pp`), Tripwire `CLEAR` (`0.0767`).
    - `EFA` (unseen, C1 `<= 20%`): Centre Max DD `18.45%`, CAGR `4.98%` vs `3.80%` bench (`-1.18 pp`), Plateau `9/9`, Late-Fill `18.31%` (`-1.01 pp`), 6 bps `18.53%` (`-1.10 pp`), Tripwire `CLEAR` (`0.0176`).
    - `IWM` (unseen, C1 `<= 20%`): Centre Max DD `16.91%`, CAGR `4.75%` vs `4.56%` bench (`-0.19 pp`), Plateau `9/9`, Late-Fill `16.72%` (`-0.22 pp`), 6 bps `16.97%` (`-0.13 pp`), Tripwire `CLEAR` (`0.0246`).
  - **Mandatory Honest Caveats (`V3-D1`–`V3-D5`, confirming `SPEC_v3.0.md` Section 0.2 risk-budgeting framing):**
    - Zero statistically significant Sharpe lift on any ETF (`JKM p = 0.42–0.81`; `IWM` `ΔSR = -0.0717` vs B&H / `-0.0578` vs Bench). At `1/(T-1)` floor (`M=95`), Excess `DSR = 0.673 / 0.255 / 0.218` and Active `DIR = 0.553 / 0.152 / 0.019`.
    - GFC (`2002–2009`) was the only sub-period where strategy Excess Sharpe beat the matched benchmark; removing GFC turns `ΔSR` negative on all 3 ETFs (`IWM` `p = 0.064–0.074`).
    - Worst 24-year drawdown on BOTH unseen OOS ETFs occurred in 2021–2023 (`EFA 18.45%` / `824d`, `IWM 16.91%` / `752d`; `SPY 13.84%`) when `SHY` lost `-5.71%` during a moderate-vol equity bear market (`raw_shy` puts `EFA` at `19.99%`).
    - Monthly rebalance ablation failed C1 on all 3 ETFs (`18.25% / 22.32% / 25.30%`), proving daily monitoring + 5 pp buffer (`186%–315%` turnover) is load-bearing.
- **Verdict:** **`DEPLOY TO PAPER TRADING`** (`V3-DEC-15` / `DEC-19` Stage 0 shadow run >= 20 trading days first, then Stage 1 63-day paper orders; strictly NO live capital until Stage 0 + Stage 1 PASS, capital/commission check, and PH broker/UCITS/tax review).

| Date | Type | Section | Change | Approval | Frozen-spec impact |
|---|---|---|---|---|---|
| 2026-11-20 | Add | Track D / Gate 2 | Gate 1A (`26af220`), Gate 1B (`0e4c2bf`), and single frozen Gate 2 run (`v3/results/`): `GATE 2 AUDIT: PASS` (`DEPLOY TO PAPER TRADING` — Stage 0 first); `EFA`/`IWM` permanently logged in `TRIAL_LEDGER.json` | Owner & Read-Only Gate 2 Auditor | None (frozen `SPEC_v3.0.md` & `v2/` untouched) |

## r16 (2026-11-20) Genesis v3 Stage 0 Shadow-Run Harness (`V3-DEC-15` / `DEC-19`) Built, Audited & Day 1/20 Logged

- Built isolated Stage 0 shadow harness under `v3/shadow/` (`decision.py`, `injections.py`, `runner.py`) plus synthetic tests (`v3/tests/test_shadow_stage0.py`), leaving frozen `v2/`, `SPEC_v3.0.md`, `v3/*.py`, and `v3/results/` completely untouched.
- Independent read-only `ponytail-review` caught 10 concrete operational issues (including `SHY` monthly ex-dividend retroactive rescaling in `auto_adjust=True`, skipped trading days, ticker mismatch, stale pre-fix injections on reset, intraday `NaN` bar ordering, and CLI validation) + 1 follow-up test restoration; all resolved and verified (`27 passed in 3.73s`).
- Both mandatory `V3-DEC-15` synthetic injection tests passed (`max_weight_parity_diff = 0.0`): `vol_spike_next_open_derisking` (`1.0 -> 0.39364`) and `rebalance_buffer_5pp_bracket` (`0.0499`/`0.0500` hold, `0.0501` rebalances).
- **Stage 0 Day 1/20 logged (`v3/shadow/shadow_journal.json`):** `2026-11-19` (`signal_date=2026-11-18`, incomplete `2026-11-20` intraday NYSE bar automatically dropped), `SPY` 40-day RMS vol `17.19%`, target `46.54% SPY / 53.46% SHY`, independent parity against `v3/portfolio_engine.py`: `max_weight_diff = 1.11e-16` (`<= 1e-6`), `status = IN_PROGRESS` (`1/20` clean days).

| Date | Type | Section | Change | Approval | Frozen-spec impact |
|---|---|---|---|---|---|
| 2026-11-20 | Add | Stage 0 / V3-DEC-15 | Added `v3/shadow/` harness + synthetic injections (`ponytail-review` verified, `27 passed`) and logged Stage 0 Day 1/20 (`2026-11-19`, parity `1.11e-16`) | Owner authorized Stage 0 | None (`v2/`, `SPEC_v3.0.md`, `v3/*.py` untouched) |

## r17 (2026-11-29) Track D: `SPEC_v4.0.md` frozen on `v4-design` before any `v4/` code or market data inspection

- Branched `v4-design` off `origin/main` (`4cba6c8`, leaving frozen `v2/`, `v3/`, `SPEC_v3.0.md`, and active Stage 0 `v3/shadow/shadow_journal.json` completely untouched).
- Completed 13-question structured `/grill-me` design interview (`V4-DEC-1`–`V4-DEC-13`) and drafted `SPEC_v4.0.md` following `spec-driven-development` and Genesis Track D `D6` governance.
- **Frozen `SPEC_v4.0.md` SHA-256:** `5f074fef96c8a0bab2b6fad74f35d8300b901e1f6bb98df8f90d4b2b97b60ba0` (`V4-DEC-1`–`V4-DEC-13` locked: long-only monthly excess-over-`BIL` absolute trend with un-renormalized zero-mean RMS inverse-vol risk parity, 3×3 grid `L ∈ {126, 189, 252}` × `N ∈ {20, 40, 60}` centred at `(189d / 40d)`, main window `2008-06-02..2026-11-05` `T = 4,638` across Primary `TLT/GLD/DBC/BIL` + sealed OOS `LQD/VNQ/EEM/BIL`, binding matched-DD unmasked InvVol+`BIL` benchmark, `5 bps` base / `10 bps` + `fill_delay=2` binding stresses / `20 bps` crash diagnostic, Criterion 1 `<= 18%` Primary / `<= 25%` OOS, Criterion 2 `<= 1.00 pp` centre + `>= 7/9` plateau, Criterion 3 `corr(v4_primary, v3_SPY) <= 0.30`, cumulative `TRIAL_LEDGER.json` `M = 113`, Huang et al. 2020 expanding-mean diagnostic, 4-offset timing-luck check, pre-Lehman `SHY` diagnostic `2007-03-01..2026-11-05` `T = 4,954`, and parallel Stage 0 `>= 20` clean days + `>= 1` live month-end rebalance event).
- Next: Gate 1A (`v4/` implementation under `test-driven-development`, 100% synthetic unit + causal-prefix + invariant + mutation tests, and `ponytail-review`), followed by Gate 1B (`supply-chain-risk-auditor`, data lock & `v4/data/MANIFEST.json`) and single-shot Gate 2 + independent read-only subagent audit.

| Date | Type | Section | Change | Approval | Frozen-spec impact |
|---|---|---|---|---|---|
| 2026-11-29 | Add | Track D / D6 | Frozen `SPEC_v4.0.md` (`5f074fef96c8a0bab2b6fad74f35d8300b901e1f6bb98df8f90d4b2b97b60ba0`) committed on `v4-design` before any `v4/` code or ticker data download/inspection | Owner approved Q1–Q13 & freeze | Freezes `SPEC_v4.0.md`; `v2/`, `v3/`, `main` untouched |

## r18 (2026-11-29) Genesis v4 Gate 1A, Gate 1B, and Gate 2 Frozen Multi-Basket Audit Complete (`FAIL — REJECT`, Do Not Ship)

- **Gate 1A (`f67fe21`):** Isolated `v4/` package + `33` 100%-synthetic TDD, causal-prefix-invariance, accounting-conservation, 6/6 isolated mutation-proof, and regression tests (`33 passed in 30.09s`; `v3/tests` `28 passed`; zero imports from `v2/` or `v3/`). Independent read-only `ponytail-review` subagent identified 13 findings (6 Must-Fix, 5 Should-Fix, 2 Nice-to-Have); all 13 resolved and re-verified (`Verdict: Ship.`). `supply-chain-risk-auditor` scanned all 32 dependencies in `v4/requirements.txt` and flagged 3 OSV advisories on `soupsieve==2.10` (`GHSA-6655-6qjp-jx7x`, `GHSA-7g44-g9rc-x53w`, `GHSA-mmhr-3c5m-f64f`); upgrading to `soupsieve==4.1.3` cleared all 3 (`0/32` flagged advisories on re-scan; `v3/requirements.txt` untouched).
- **Gate 1B (`fc89d81`):** Frozen 9-ETF dataset locked at `v4/data/MANIFEST.json` (`5b0c572f0cd07bf730b51cc485064754df491ef920650c67509ea5a1865a08c5`; `SPY`/`SHY` byte-identical to `v3/data/`; `TLT`, `GLD`, `DBC`, `BIL`, `LQD`, `VNQ`, `EEM` fetched via `yfinance==1.8.0` truncated at `2026-11-05`; `T = 4,638` aligned trading days `2008-06-02..2026-11-05`, `254` warm-up bars; pre-Lehman `SHY` `T = 4,954` `2007-03-01..2026-11-05`; `v4/integrity_metrics.json`: `all_checks_passed = true`, `adj_open max_rel_error = 0.0` across all 9 ETFs).
- **Gate 2 Single Frozen Run & Independent Read-Only Audit (`GATE 2 AUDIT: VERIFIED — FAIL / REJECT`):**
  - Outputs archived at `v4/results/v4_grid_metrics.json` (`5d5e60874d0418ea1043723ed2ce40495a27f9bc3b91ca8728948590d38b6625`, strict RFC-8259 JSON verified), `v4/results/v4_baseline_report.md` (`0f2f42ca85e1a3eba98ad0746e8407d37e9d309e852e0a9bf72c1de88ac158ef`), and append-only `v4/TRIAL_LEDGER.json` (`b28ce00589f4764de1053e9c6fe3fcf384dbe6339160780862dd55192ea742c3`, `+18` base grid trials logged → cumulative `M = 113`; `TLT`, `GLD`, `DBC`, `BIL`, `LQD`, `VNQ`, `EEM` now permanently burned as OOS).
  - Independent pure-stdlib from-CSV recomputation (zero imports from `v4`/`v3`/`v2`) matched `v4_grid_metrics.json` across all 18 grid variants, 6 centre stresses, `v3` reference parity (`7.16%` CAGR / `14.38%` DD), and daily correlation to max abs diff `4.441e-14`.
  - **Binding Section 4 Results (`V4-C7: FAIL — REJECT`):**
    - `PRIMARY` (`TLT/GLD/DBC + BIL`, C1 `<= 18%`): **FAIL** — Centre `(189d/40d)` Max DD **`21.95%`** (`> 18%`), Late-Fill `21.24%` (`> 18%`, gap `-0.79 pp`), 2× Cost (`10 bps`) `23.00%` (`> 18%`, gap `-0.56 pp`). Passed C2a (`4.16%` vs `3.38%` bench, `-0.79 pp`), C2b Plateau (`9/9`), and Tripwire (`CLEAR`, `0.0504`).
    - `OOS` (`LQD/VNQ/EEM + BIL`, C1 `<= 25%`): **PASS** — Centre Max DD `24.02%` (`<= 25%`; `<= 20%` info `False`), CAGR `3.13%` vs `3.10%` bench (`-0.04 pp`), Plateau `9/9`, Late-Fill `24.02%` (`-0.00 pp`), 2× Cost `24.04%` (`+0.19 pp`), Tripwire (`CLEAR`, `0.0084`).
    - `Criterion 3` (Diversification vs `v3 SPY 8%/40`): **PASS** — `corr = -0.0351 <= 0.30` (monthly `50% v3 + 50% v4` reduced Max DD `13.84% -> 10.81%`, lifted Excess SR `0.673 -> 0.761`, and cut 2022 DD `13.84% -> 9.63%` with `v4` `+1.69%` in 2022).
  - **Observed Top 3 Structural Risks & Failure Diagnosis:**
    1. *Multi-year sideways whipsaw bleed under ZIRP (`PRIMARY`):* `21.95%` Max DD occurred slowly across `2011-09-06..2017-10-26` (underwater `2,164` trading days / `8.6` years; `DBC -13.59%`, `GLD -13.46%`, tx costs `-1.15%`, `BIL +0.16%`, `TLT +6.09%`), not in a crash.
    2. *Binary lookback cliff & timing-luck fragility:* Reading A centre `L = 189` had worse DD than both neighbours (`126d: 16.46%`, `189d: 21.95%`, `252d: 17.60%` on Primary; `20.28% / 24.02% / 20.69%` on OOS), and shifting monthly rebalance dates (days 1/6/11/16) swung Primary Max DD by `5.71 pp` (`16.35%..22.06%`) and OOS CAGR by `1.46 pp`.
    3. *Intra-month liquidity shock + weak statistical signal:* `OOS` held `69.1% LQD / 0% BIL` entering March 2020 and plunged `-24.02%` in 19 trading days (`2020-02-21..2020-03-19`). `JKM ΔSR` vs matched InvVol was insignificant on Primary (`+0.050, p = 0.757`) and negative on OOS (`-0.017, p = 0.928`); Huang et al. (2020) expanding-mean beat `v4` on OOS (`4.68%` vs `3.13%` CAGR; SR `0.401` vs `0.284`); `1/(T-1)`-floored `DSR(M=113)` was `0.180` (Primary) / `0.090` (OOS) and `DIR(M=113)` was `0.031` / `0.006`.
- **Verdict:** **`REJECT` (DO NOT SHIP, NO STAGE 0 / NO PAPER TRADING).** Frozen `SPEC_v4.0.md` is closed as `FAIL` and never retuned or rescued; `v3` Stage 0 shadow run on `main` continues completely unaffected.

| Date | Type | Section | Change | Approval | Frozen-spec impact |
|---|---|---|---|---|---|
| 2026-11-29 | Add | Track D / Gate 2 | Gate 1A (`f67fe21`), Gate 1B (`fc89d81`), and single-shot Gate 2 (`v4/results/`, `v4/TRIAL_LEDGER.json` `M=113`): `GATE 2 AUDIT: VERIFIED — FAIL / REJECT`; `v4` closed without shipping | Independent Read-Only Gate 2 Auditor | None (frozen `SPEC_v4.0.md`, `v2/`, `v3/`, `main` untouched) |



