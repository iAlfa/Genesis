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

## r17–r18 (2026-11-29) Genesis v4 Closed (`FAIL — REJECT`, `M = 113`) & Path 1 Dual-Vendor / Library Synthesis

- On branch `v4-design` (`de806ce`), `SPEC_v4.0.md` (`5f074fef96c8a0bab2b6fad74f35d8300b901e1f6bb98df8f90d4b2b97b60ba0`) completed Gate 1A (`33/33` tests, `ponytail-review` verified, `supply-chain-risk-auditor` `0/32`), Gate 1B (`v4/data/MANIFEST.json`), and single-shot Gate 2 (`GATE 2 AUDIT: VERIFIED <= 4.441e-14`): **Global Verdict `FAIL — REJECT` (Do Not Ship)**. Primary `TLT/GLD/DBC + BIL` hit `21.95%` Max DD (`> 18%`) during `2011–2017` ZIRP sideways whipsaw (`5.71 pp` timing dispersion), confirming binary 3-asset trend + uninvestable `DBC` PTP must be retired. Cumulative trial ledger updated to `M = 113`.
- Completed full page-by-page analysis (`18/18` Drive library docs = `868` pages/sections, `472,000` words: 16 academic/TAA papers + both Carver books), empirical Track F `$200 -> $100k` broker/tax cross-check (`Alpaca` fractional `$0`-comm Stage 1 vs `IBKR LSE UCITS` `$15k–$25k` crossover / mandatory `<$60k`), and live Path 1 setup on `path1-data-foundation` (`96aac35`: `64`-yr FRED/Ken French macro atlas + live Tiingo-vs-Yahoo parity run `46260961352` exposing Yahoo `AGG` duplicate dividend & `SHY`/`TLT` missing `2012-11-01` dividend).

## r19 (2026-11-29) Track D: `SPEC_v5.0.md` Frozen on `v5-design` Before Coding or Data Fetching

- Branched `v5-design` off `origin/main` (`v2/`, `v3/`, `SPEC_v3.0.md`, and active `v3/shadow/` Stage 0 untouched).
- Completed 9-question `/grill-me` specification lock (`V5-DEC-1`–`V5-DEC-9`, Option 1 — Two-Stage Multi-Asset Vol-Targeted Core) and obtained explicit owner `approve`.
- **Frozen `SPEC_v5.0.md` SHA-256:** `804e581d867cf5da4ce07adb46f6e4a5e850009375ff032e3ecf55ecd3b4b389` (`50% SPY / 30% IEF / 20% GLD` + `BIL` T-bill cash [`SGOV` live / `IB01.L` UCITS], Tiingo primary + Yahoo parity, `3×3` Stage-2 basket zero-mean RMS grid `{7%, 8%, 9%} × {20d, 40d, 60d}` centred at `(8%/40d)`, Carver `±5 pp` NTZ nearest-edge rebalancing, `3 bps` base / `T+2` & `6 bps` stresses, binding C1–C5 gates incl. `<= 15%` DD, `<= 0.00 pp` gap, `>= 7/9` plateau, `<= 150%/yr` turnover, and 45-yr `1962–2007` FRED/Ken French pre-ETF OOS check, plus `CSPX.L/IDTM.L/IGLN.L/IB01.L` UCITS mirror and Track F `$200..$60k` diagnostics; `TRIAL_LEDGER.json` continues from `M = 113 -> 122`).

| Date | Type | Section | Change | Approval | Frozen-spec impact |
|---|---|---|---|---|---|
| 2026-11-29 | Add | Track D / Track F / `SPEC_v5.0.md` | Frozen `SPEC_v5.0.md` (`804e581d867cf5da4ce07adb46f6e4a5e850009375ff032e3ecf55ecd3b4b389`) on `v5-design` prior to any `v5/` implementation or market data lock | Owner approved Q1–Q9 & `approve` | Freezes `SPEC_v5.0.md`; `v2/`, `v3/`, `main` untouched |

## r20 (2026-11-29) Genesis v5 Gate 1A, Gate 1B, and Single-Shot Gate 2 Audit Complete (`FAIL — REJECT`, `M = 122`)

- **Gate 1A (`5ec2890`, `1d8ef54`, `135024d`):** Isolated `v5/` package (`zero` runtime imports from `v2/`–`v4/`/`data_foundation/`) + `31` 100%-synthetic unit tests (`31 passed in 109.30s`; `v3/tests` `28 passed in 8.61s` untouched), `7/7` targeted mutations killed, `supply-chain-risk-auditor` (`0/31` known advisories/yanked/archived), `vibe-security` (`0` exposed credentials), and independent read-only `ponytail-review` finding `10` concrete issues (bond-holiday compounding & causal `DTB3` ffill, Track F `open_pre_equity` normalization + `y_cash`, Top-3 tripwire scope & `initial_peak=1.0`, `NaN` `raw_open`/`raw_close` guard, stale integrity SHA guard & idempotent `--allow-repeat`, overlap daily-return compounding, `evaluate_fixed_benchmark` DataFrame normalization, atomic CSV writes, and shared helpers) — all `10` resolved and verified (`Verdict: Ship.`).
- **Gate 1B (`4784786` via GitHub Actions `46267459111`):** Locked `15` CSVs & `2` parity JSONs under `v5/data/MANIFEST.json` (`839841cb69d421758e5cb4960ae2778e0315cc4770f85c132c4d8ecbf12fc237`, `4,907` XNYS sessions `2007-05-30..2026-11-27` for `SPY/IEF/GLD/BIL/SHY`, `1,633` `SGOV` rows, `1,962` USD LSE `CSPX.L/IDTM.L/IGLN.L/IB01.L` rows, `1962–2007` FRED/Ken French series, and `v3` SHA-256 verified reference copies). Tiingo-vs-Yahoo parity cleared `P99 <= 5 bps` across all 6 US tickers (`0.05–1.55 bps` P99; caught Yahoo `2012-11-01` missing `SHY` dividend). Offline `v5/integrity_metrics.json`: `all_checks_passed = true`.
- **Gate 2 Single-Shot Frozen Run & Independent Pure-Stdlib Audit (`GATE 2 AUDIT: VERIFIED`, max diff `6.661e-14`):**
  - Artifacts archived at `v5/results/v5_grid_metrics.json` (`f541185fe0f4fdf97fef6877001a575c1e28d8f2b6761fa90eca34fa3cf64bef`), `v5/results/v5_baseline_report.md` (`9b750e59a4b2d7710f709e784352681d2e3e3170234617f726e5667d4cc39145`), and append-only `v5/TRIAL_LEDGER.json` (`M = 113 + 9 = 122`).
  - **Binding Gate 2 Scorecard (`SPEC_v5.0.md` Section 4):**
    - `C2a` (`PASS`): Centre `(8%/40d)` beat DD-matched static `50/30/20` (`α*=0.64453125`) by **`-0.43 pp`** (`6.92%` vs `6.49%`; `9/9` variants beat matched benchmark `-0.82..-0.09 pp`).
    - `C2b` (`PASS`): **`7/9`** grid variants passed plateau (`Max DD <= 18%` & `gap <= 1.00 pp`; `v9_w40` `18.11%`, `v9_w60` `18.95%` failed).
    - `C3` (`PASS`): Centre turnover **`73.51%/yr`** (`<= 150%/yr`, saving `89.78 pp/yr` vs `163.28%/yr` center-rebalance).
    - `C5` (`PASS`): 45-year `1962–2007` Pre-ETF OOS cut Max DD **`25.57%` vs `32.25%`** static with `Excess SR = 0.347`.
    - `Tripwire` (`PASS`): Top-3 episodes (`16.66%` GFC, `14.73%` 2022 Rate Shock, `11.50%` COVID) `CLEAR`.
    - **`C1` (`FAIL`), `C4a` (`FAIL`), `C4b` (`FAIL`):** Centre `(8%/40d)` hit **`16.66%`** Max DD during May 2008–Mar 2009 GFC (`> 15.00%` `C1` threshold; note `7%/20d` `14.51%` and `7%/40d` `14.87%` cleared `15%`), pushing `C4a` Late-Fill (`17.25%`, `-0.34 pp`) and `C4b` 2× Cost (`16.70%`, `-0.41 pp`) above `16.00%`.
  - **Key Diagnostic Insights (`V5-D1`–`V5-D7`):**
    - `v5` outperformed `v3 SPY (8%/40d)` over the `4,825`-day overlap (`2007-09-04..2026-11-05`) on CAGR (`7.05%` vs `6.80%`), Excess SR (`0.763` vs `0.586`), and turnover (`73.5%/yr` vs `315.1%/yr`), while lagging on GFC DD (`16.66%` vs `14.38%`).
    - `SGOV` (`2020-09..2026-11`) parity vs `BIL`: `7.27%` vs `7.25%` CAGR, `14.69%` vs `14.74%` DD; `UCITS_MIRROR` (`2019-06..2026-11`): `8.55%` CAGR (`14.94%` DD) vs US same-window `8.54%` (`14.73%` DD). (`IDTM.L` logged 16 semi-annual distributions via `auto_adjust=True`).
    - **Track F Rebalance Discovery (`V5-D7`):** Daily NTZ-edge cuts dollar turnover by `89.78 pp/yr` (best on $0-comm Alpaca US at `0.154%/yr`), but hugs the boundary causing `61.54 events/yr` vs `6.14/yr` for center-rebalancing — triggering `$1.90/leg` minimum commissions on IBKR LSE UCITS (`2.451%/yr` at `$10k` edge vs `0.385%/yr` center).
- **Verdict:** **`FAIL — REJECT`** (no post-hoc retuning of `v5`; `main` & active `v3` Stage 0 harness untouched).

| Date | Type | Section | Change | Approval | Frozen-spec impact |
|---|---|---|---|---|---|
| 2026-11-29 | Add | Track D / Gate 2 | Gate 1A (`5ec2890..135024d`), Gate 1B (`4784786`), and single-shot Gate 2 (`v5/results/`): `GATE 2 AUDIT: VERIFIED` (`FAIL — REJECT` on GFC C1 DD `16.66%`; `M = 122` locked) | Independent Gate 1A & Gate 2 Auditors | None (frozen `SPEC_v5.0.md` closed; `v2/`–`v4/` & `main` untouched) |

## r21 (2026-11-29) Track D: `SPEC_v6.0.md` Frozen on `v6-design` Before Coding or Data Fetching

- Branched `v6-design` cleanly off `origin/main` (`v2/`, `v3/`, `SPEC_v3.0.md`, and active `v3/shadow/` Stage 0 untouched).
- Obtained explicit owner `approve` on Path A structural design (`V6-DEC-1`–`V6-DEC-9`).
- **Frozen `SPEC_v6.0.md` SHA-256:** `3f837d72070a510196027f4d230e9672104283c0834dcd9144eaa08ddd9f9a15`:
  - Dual-horizon conservative RMS risk dial $\hat{\sigma}_s = \max(\hat{\sigma}_{\text{RMS}}(N_{\text{short}}), \hat{\sigma}_{\text{RMS}}(N_{\text{long}}))$ at fixed `1:3` ratio (`σ_target ∈ {7%, 8%, 9%} × {(10,30), (15,45), (20,60)}`, Centre = `8% / max(15d, 45d)` — same `8%` centre as `v3`/`v5`, zero post-hoc parameter picking).
  - Dual-broker `daily_center_buffer` (`±5 pp` deadband) rebalancing (`C3`: `<= 15.0 events/yr` AND `<= 200%/yr` two-way turnover).
  - Brand-new untouched international multi-asset OOS binding gate `C6` (`50% VEA / 30% TIP / 20% IAU + BIL`, `2007-11-01..2026-11-27`, Centre only: `Max DD <= 18.0%`, `gap <= 0.00 pp`, `Excess SR > 0`).
  - 100% USD Accumulating LSE UCITS mirror (`CSPX.L / CBU0.L / IGLN.L / IB01.L`).
  - Append-only `TRIAL_LEDGER.json` continues from `M = 122 -> 132` (`+9` `MAIN` + `+1` `OOS_INTL`).

| Date | Type | Section | Change | Approval | Frozen-spec impact |
|---|---|---|---|---|---|
| 2026-11-29 | Add | Track D / Track F / `SPEC_v6.0.md` | Frozen `SPEC_v6.0.md` (`3f837d72070a510196027f4d230e9672104283c0834dcd9144eaa08ddd9f9a15`) on `v6-design` prior to any `v6/` implementation or market data lock | Owner `approve` on Path A | Freezes `SPEC_v6.0.md`; `v2/`, `v3/`, `main` untouched |

## r22 (2026-11-29) Genesis v6 Gate 1A, Gate 1B, and Single-Shot Gate 2 Audit Complete (`FAIL — REJECT`, `M = 132`)

- **Gate 1A (`0b68ed4`):** Self-contained `v6/` package (`zero` runtime imports from `v2/`–`v5/`/`data_foundation/`) + `28` 100%-synthetic unit & Hypothesis property-based tests (`28 passed`; `v3/tests` `28 passed` untouched), `ruff check v6/` 100% clean, `8/8` isolated mutations killed, `supply-chain-risk-auditor` (`0/33` known advisories/yanked/archived; unused `pandas-market-calendars` removed -> `32` exact pins), `vibe-security` / `insecure-defaults` clean (`TIINGO_API_KEY` fail-closed via GitHub Secrets), and independent read-only `ponytail-review` + `code-review-and-quality` audit catching `7` findings (most notably fail-open `MAX_ITER_REACHED` under discrete `daily_center_buffer` jumps, manifest omission & `NaN` parity guards, pre-write `TRIAL_LEDGER.json` `M=122` check, and `fetch_data.py` guards/tests) — all `7` fixed & re-verified (`Verdict: Ship.`).
- **Gate 1B (`5d3bda8` via GitHub Actions `46303362817` ✓):** Locked `18` CSVs & `2` metadata JSONs under `v6/data/MANIFEST.json` (`332bc92e45627558b0bd11a1919b62b3c3017b8a40cdade32bd35af1336fc178`): `4,907` XNYS `MAIN` rows (`2007-05-30..2026-11-27`), `4,867` XNYS `OOS_INTL` rows (`VEA/TIP/IAU`, `2007-07-26..2026-11-27`), `1,633` `SGOV` rows, `1,962` USD LSE `UCITS_MIRROR` rows (`CSPX.L/CBU0.L/IGLN.L/IB01.L`, **`0/4` dividends — 100% USD Accumulating verified**), `1962–2007` FRED/Ken French series, and frozen `v3` SHA-256 reference copies. Tiingo-vs-Yahoo parity cleared `P99 <= 5 bps` across all `9` US ETFs (`0.05–3.24 bps` P99). Offline `v6/integrity_metrics.json`: `all_checks_passed = true`.
- **Gate 2 Single-Shot Frozen Run & Independent Pure-Stdlib Audit (`GATE 2 AUDIT: VERIFIED`, `98/98` metrics matched, max diff `8.882e-14`):**
  - Artifacts archived at `v6/results/v6_grid_metrics.json` (`8acfc303b5ef252b758da53e684e780d64324dc881ef677632a687050a705d50`), `v6/results/v6_baseline_report.md` (`24fbab73c232d6cbb230461231300d7af3b47c6c1d78d1788e0a4ab139265617`), and append-only `v6/TRIAL_LEDGER.json` (`M = 122 + 10 = 132`; `VEA/TIP/IAU` now permanently logged as spent OOS).
  - **Binding Gate 2 Scorecard (`SPEC_v6.0.md` Section 3):**
    - `C5` (`PASS`): 45-yr Pre-ETF OOS (`1962–2007`) cut Max DD **`23.12%` vs `32.54%`** static (`-9.42 pp`), Excess SR `0.322 > 0`.
    - `Tripwire` (`PASS`): All 4 series (`main_own`, `main_static`, `oos_own`, `oos_static`) `CLEAR`.
    - **`C1` (`FAIL`):** Centre `(8% / max(15d, 45d))` GFC Max DD = **`15.54%`** (`> 15.00%`; improved `-1.12 pp` vs `v5`'s `16.66%`, still `0.54 pp` above cap).
    - **`C2a` / `C2b` (`FAIL`):** Centre beat matched benchmark on return (`-0.95 pp`, `6.90%` vs `5.96%`), but `daily_center_buffer` created a `0.78 pp` discrete jump in benchmark GFC DD at `α* ≈ 0.5829` (`15.26%` -> `16.05%`), triggering fail-closed `MAX_ITER_REACHED` (`bracket_ok=False`) on 4/9 cells (`5/9` plateau vs `>= 7/9`).
    - **`C3` (`FAIL`):** Events/yr **`10.99/yr`** (`<= 15.0/yr` PASS, `5.81×` fewer than `daily_ntz_edge` `63.83/yr`), BUT resetting all 4 sleeves on spiky `max(15d, 45d)` swings pushed two-way turnover to **`308.69%/yr`** (`> 200%/yr` FAIL).
    - **`C4a` / `C4b` (`FAIL`):** Late-fill (`T+2`) Max DD **`16.13%`** (`> 16.0%`), doubled-cost (`6 bps`) `15.61%` (both also carry `bracket_ok=False`).
    - **`C6` (`FAIL`, untouched `OOS_INTL` `50% VEA / 30% TIP / 20% IAU + BIL`):** Max DD **`18.93%`** (`> 18.0%`, vs `35.01%` unmasked static), CAGR **`3.53%` vs `3.86%`** DD-matched static (`α*=0.5278`, **`+0.33 pp` underperformance**, Excess SR `0.325` vs `0.416`, JKM `ΔSR = -0.091`) — proving fast `max(15d, 45d)` center-rebalancing (`322.6%/yr` turnover) whipsaws in choppy international equities.
  - **Durable Engineering Wins Carried Forward:**
    - `100% USD Accumulating LSE UCITS Mirror` (`50% CSPX.L / 30% CBU0.L / 20% IGLN.L + IB01.L`, `2019–2026`): `0` dividends across all 4 funds, CAGR **`8.49%`** vs US **`8.44%`** (`+0.05 pp` parity), IBKR LSE UCITS total drag reduced to **`1.040%/yr` at `$10k` / `0.541%/yr` at `$25k` / `0.378%/yr` at `$60k`**.
    - Existing passing `v3 SPY (8%/40d)` (Stage 0 active on `main`) remains the ONLY Gate 2 PASS in Genesis (`14.38%` Max DD over `2007–2026` overlap vs `v6`'s `15.54%`).
- **Verdict:** **`FAIL — REJECT`** (no post-hoc retuning of `v6`; `main` & active `v3` Stage 0 harness untouched).

| Date | Type | Section | Change | Approval | Frozen-spec impact |
|---|---|---|---|---|---|
| 2026-11-29 | Add | Track D / Gate 2 | Gate 1A (`0b68ed4`), Gate 1B (`5d3bda8`, CI `46303362817`), and single-shot Gate 2 (`v6/results/`): `GATE 2 AUDIT: VERIFIED` (`FAIL — REJECT`; `M = 132` locked) | Independent Gate 1A & Pure-Stdlib Gate 2 Auditors | None (frozen `SPEC_v6.0.md` closed; `v2/`–`v5/` & `main` untouched) |

## r23 (2026-11-29) Track D: `SPEC_v7.0.md` (Sleeve 2 — Broad Multi-Asset Continuous Trend & Two-Stage Risk Parity) Frozen on `v7-design`

- Branched `v7-design` cleanly off `origin/main` (`v2/`–`v6/`, `SPEC_v3.0.md`, and active `v3/shadow/` Stage 0 untouched).
- Completed 3-round `grill-me` design tree (`V7-DEC-1`–`V7-DEC-10`) after metadata-only verification of 53 US ETFs (zero prices/returns inspected) and obtained explicit owner `approve!`.
- **Frozen `SPEC_v7.0.md` SHA-256:** `2419d70fc0241cb23deead6a37b1adc69417e5cd8da315e88c792fe3dd504d3b`:
  - **Primary Universe (`12` non-K1 ETFs across 4 equal-risk `25%` pillars + `SHV` cash):** `SPY/VGK/EEM` (Equities), `IEF/TIP/MBB` (Rates/Inflation), `HYG/LQD/VNQ` (Credit/REIT), `GLD/SLV/XLE` (Real Assets), active `2008-05-01..2026-11-27` (`266` warm-up sessions from `2007-04-11`).
  - **Sealed `OOS_BROAD` (`12/12` completely untouched ETFs, zero overlap with `PRIMARY`):** `MDY/EWJ/EWC/FXI`, `IEI/BND`, `RWR/RWX/XLU`, `XME/GDX/XLB` + `SHV`, active `2008-05-01..2026-11-27`, evaluated ONLY at locked Centre.
  - **Signal & Sizing:** Closed-form random-walk-standardized 3-speed slow `EWMAC` (`16/64, 32/128, 64/256` Centre) linear long-only ramp $f_{i,t} \in [0, 1]$ -> Stage 1 handcrafted pillar risk parity ($\text{IDM} = 2.0$) -> Stage 2 one-sided `60d` zero-mean covariance portfolio vol cap ($\sigma_{\text{target}} = 8\%$ Centre) + unlevered cap.
  - **Execution & Binding Gates:** Monthly (`21d`) schedule + `±2.0 pp` per-ETF inertia band (`3 bps`/side), binding `C1` (`DD <= 15%`), `C2a`/`C2b` (`gap <= 0`, `>= 7/9` plateau vs smooth monthly static Equal-Risk benchmark), `C3` (`turnover <= 150%/yr`, 21-offset median DD `<= 16%` & IQR `<= 1.00 pp`), `C4a`/`C4b` stresses, **`C5` Sleeve complementarity vs frozen `v3` (`corr < 0.60`, 50/50 beats `v3` on BOTH Excess SR AND Max DD)**, **`C6` Sealed `OOS_BROAD`**, and 4-series Tripwire. Append-only `TRIAL_LEDGER.json`: `M = 132 + 10 = 142`.

| Date | Type | Section | Change | Approval | Frozen-spec impact |
|---|---|---|---|---|---|
| 2026-11-29 | Add | Track D / Sleeve 2 / `SPEC_v7.0.md` | Frozen `SPEC_v7.0.md` (`2419d70fc0241cb23deead6a37b1adc69417e5cd8da315e88c792fe3dd504d3b`) on `v7-design` prior to any `v7/` implementation or market data lock | Owner `approve!` on `V7-DEC-1`–`V7-DEC-10` | Freezes `SPEC_v7.0.md`; `v2/`–`v6/` & `main` untouched |

## r24 (2026-11-30) Genesis v7 Gate 1A, Gate 1B, and Single-Shot Gate 2 Audit Complete (`FAIL — REJECT` on `C3` Turnover Only; `8/9` Gates Passed, `M = 142`)

- **Gate 1A (`41a5958` -> `3adf368`, CI `46357317472` ✓):** Self-contained `v7/` package (`zero` runtime imports from `v2/`–`v6/`/`data_foundation/`) + `17` 100%-synthetic unit & Hypothesis property-based tests (`17 passed`), `ruff check v7/` 100% clean, `10/10` isolated mutations killed, `supply-chain-risk-auditor` (`0/33` known advisories/yanked/archived across `v7/requirements.txt`, including transitive pin `toolz==1.2.0`), `vibe-security` / isolation scan clean, and independent read-only `ponytail-review` + `code-review-and-quality` audit catching `11` findings (LOCO + Huang `TSH`/`CVOL` wiring, `SGOV` cold-start parity fix, `>= 99%` Yahoo overlap guard, `toolz==1.2.0`, full scorer fail-closed test coverage, non-flat OHLC / `offset=5` exact tests, `v3_reference` guards, strict RFC-8259 JSON sanitization, `benchmark.py` key checks & array fast-path, dynamic centre lookup, minor hygiene) — all `11` fixed & re-verified (`Verdict: Ship.`).
- **Gate 1B (`6aef27e` via GitHub Actions `46363449398` ✓):** Pre-Lock Addendum `V7-DEC-9a` (`SPEC_v7.0.md` SHA-256 `ea24a481b87ade3539b6fc29b569f675299a7fb260ec88cf0494ecdc8dc5264a`, zero prices/returns inspected, zero tickers/strategy rules changed) formalized multi-quantile cross-vendor parity (`P50 <= 1.0`, `P95 <= 5.0`, `P99 <= 50.0` bps, `>= 99%` overlap) after metadata-only check `46356812953` showed `100%` XNYS overlap (`4,941/4,941`, `SGOV 1,633/1,633`), `P50 <= 0.003 bps`, and `P95 <= 3.831 bps` across all `26/26` US ETFs with Yahoo 2007–2008 AMEX/Arca legacy-close noise at `P99` (`5.48–38.89 bps`) on 7 tickers. Locked `28` CSVs + `1` parity JSON under `v7/data/MANIFEST.json` (`514036b9a3b4873b4816461c54ba5d37094d5887d9c937fcc8343cf5c5b20e24`) and offline `v7/integrity_metrics.json` (`6b9137c39beba7644c3ff43659eee357438c8b03d2cfb74675de761492df05b1`, `all_checks_passed = true`).
- **Gate 2 Single-Shot Frozen Run & Independent Pure-Python-Stdlib Audit (`GATE 2 AUDIT: VERIFIED`, max diff `4.441e-14`, zero `v7/` / `numpy` / `pandas` imports):**
  - Artifacts archived at `v7/results/v7_grid_metrics.json` (`ffe811a81988d658b8fa25afbe4fd15837b2b5ad0b10d1f28d3dc2d1d5a1381f`), `v7/results/v7_baseline_report.md` (`2624271573cc6129006251fb224e61373ac3d3e13a64bb82271869a64aeee26f`), and append-only `v7/TRIAL_LEDGER.json` (`76ceaa36c70777b24280ae71754d4af07ca1b8ae0abb508dcc7912a35502b473`, `M = 132 + 10 = 142`; `OOS_BROAD` 12 ETFs permanently logged as spent).
  - **Binding Gate 2 Scorecard (`8 / 9` Passed — Failed ONLY `C3` Annualized Turnover):**
    - `C1` (`PASS`): `PRIMARY` Centre `(8% / Canonical)` Max DD = **`9.20%`** (`<= 15.00%`; GFC `1.86%`, Rate Shock 2022–2026 `3.30%`, COVID `9.20%`).
    - `C2a` (`PASS`): CAGR **`4.00%`** vs DD-matched Static RP **`2.77%`** (`α*=0.4531`, **`-1.23 pp` outperformance**, `bracket_ok=True`).
    - `C2b` (`PASS`): **`9 / 9` plateau** (`>= 7/9`, all 9 variants DD `8.54%–9.69%`, all 9 beat DD-matched Static RP by `0.44–1.41 pp/yr`).
    - **`C3` (`FAIL` — Sole Failure):** 21-offset median DD **`8.61%`** (`<= 16.0%` PASS) and CAGR IQR **`0.34 pp`** (`<= 1.00 pp` PASS), BUT two-way annualized turnover = **`443.47%/yr`** (`> 150.0%/yr` FAIL; `72.1` legs/yr vs `477.7%/yr` / `119.6` legs/yr with zero inertia).
    - `C4a` / `C4b` (`PASS`): Late-fill (`T+2`, `3 bps`) DD `9.34%`, gap `-1.16 pp`; Doubled-cost (`T+1`, `6 bps`) DD `9.22%`, gap `-1.09 pp`.
    - `C5` (`PASS` — Hedge-Fund Sleeve Complementarity vs frozen `v3`, `4,659` overlap days): daily corr **`0.558`** (`< 0.60`); standalone `v3` (`7.00%` CAGR, `13.84%` DD, `0.662` Excess SR) -> **50/50 (`v3 + v7`) Combo** (`5.56%` CAGR, **`10.07%` DD (`-3.77 pp`)**, **`0.740` Excess SR (`+0.078`)**).
    - `C6` (`PASS` — First-Ever Sealed Untouched OOS Win, `12/12` `OOS_BROAD` ETFs): Max DD **`7.31%`** vs `21.94%` static RP, CAGR **`2.72%` vs `2.15%`** (`α*=0.3486`, **`-0.56 pp` outperformance**), Excess SR **`0.367 > 0`**.
    - `Tripwire` (`PASS`): All 4 series (`primary_own`, `primary_static`, `oos_own`, `oos_static`) `CLEAR`.
  - **Huang `TSH` / `CVOL` & Track F Diagnostics:** `TSH` (100% Static RP) `4.33%` CAGR / `20.63%` DD / `0.481` SR; `CVOL` (`8%` Vol-Capped RP, zero trend) `4.01%` CAGR / `18.61%` DD / `0.474` SR -> `v7` continuous EWMAC trend delivers identical return (`4.00%`) at **half the drawdown (`9.20%`)** and `+44%` Sharpe lift (`0.684`, sampling-floor DSR `M=142` = `0.6134`). Track F total drag (`72.1` legs/yr): Alpaca US `0.532%/yr` (QII=0%) / `0.850%/yr` (No-QII 25%) across all NAVs; IBKR LSE UCITS `68.71%` at `$200`, `1.599%` at `$10k`, `0.790%` at `$25k`, `0.518%` at `$60k`.
- **Verdict:** **`FAIL — REJECT`** (strict pre-registered gate discipline honored — zero post-hoc editing of `v7`; `main` & active `v3` Stage 0 harness untouched). **Durable Breakthrough:** Multi-asset continuous EWMAC + Two-Stage Risk Parity genuinely works out-of-sample (`9/9` plateau, sealed `OOS_BROAD` pass, `50/50` `v3` complementarity win); the sole structural bottleneck to solve in a future `v8` spec is **turnover control** (forecast smoothing / larger proportional trade buffer / slower rebalance or EWMA weight damping without sacrificing drawdown protection).

| Date | Type | Section | Change | Approval | Frozen-spec impact |
|---|---|---|---|---|---|
| 2026-11-30 | Add | Track D / Sleeve 2 / Gate 2 | Pre-Lock `V7-DEC-9a` (`ea24a481...`), Gate 1A (`41a5958`->`3adf368`), Gate 1B (`6aef27e`, CI `46363449398`), and single-shot Gate 2 (`v7/results/`): `GATE 2 AUDIT: VERIFIED` (`FAIL — REJECT` on `C3` turnover only; `8/9` gates passed; `M = 142` locked) | Independent Gate 1A & Pure-Stdlib Gate 2 Auditors | None (frozen `SPEC_v7.0.md` closed; `v2/`–`v6/` & `main` untouched) |

## r25 (2026-11-30) Track D: `SPEC_v8.0.md` (Low-Turnover Broad Multi-Asset Sleeve 2) Frozen on `v8-design`

- Branched `v8-design` cleanly off `origin/main` (carrying `ROADMAP.md` `r17–r24` forward; `v2/`–`v7/`, `SPEC_v3.0.md`, and active `v3/shadow/` Stage 0 untouched).
- Completed 2-round `grill-me` interview (`V8-DEC-1`–`V8-DEC-9`, owner `yes approve`) backed by 100%-synthetic multi-asset turnover stress simulations (zero real data) and metadata-only inception/currency/dividend checks.
- **Frozen `SPEC_v8.0.md` SHA-256:** `ef557c826e49cabd71f98e09fd773649a5cbb4198a06a06293840921794ef216`:
  - **Execution (`monthly_carver_prop_edge`):** Monthly `21d` cycle + Carver proportional edge buffer (`b = 0.50`) + `2.0 pp` minimum trade floor + unconditional clean zero-exit (`w* == 0` -> `0.0` bypasses floor) + mathematically guaranteed buy-only simplex cap (zero full-reset fallback).
  - **Asymmetric Vol Stabilization:** Signal normalization keeps `40d` RMS (exact closed-form random-walk std); position-sizing vol uses `max(40d, 126d)` RMS (matched identically in static RP benchmark) and Stage-2 covariance cap uses `max(60d, 126d)` zero-mean sample covariance.
  - **`3×3` Grid & Centre:** `σ_target ∈ {6%, 8%, 10%}` × `{Medium: (16/64, 32/128, 64/256), Slow [Centre]: (24/96, 48/192, 96/384), VerySlow: (32/128, 64/256, 128/512)}`. Sole shippable Centre: **`(8%, Slow)`**. Append-only `TRIAL_LEDGER.json`: `M = 142 + 10 = 152`.
  - **Sealed `12/12` Untouched `OOS_V8_GLOBAL` (`C6`, zero overlap with all `34` prior tickers in `v1`–`v7`):** `IJR/EWL/EWY`, `TLH/TLT/BIV`, `IGIB/PFF/IYR`, `IXC/MXI/PHO` + `SHV` (`2008-05-01..2026-11-27`, Centre only) + non-binding `12`-ETF 100% USD Accumulating LSE UCITS Diagnostic Mirror (`V8-D7`: `CSPX.L/IWDA.L/EIMI.L`, `CBU0.L/IDTP.L/DTLA.L`, `LQDA.L/IHYA.L`, `IGLN.L/ISLN.L/IUES.L`, `IB01.L`, `0/12` dividends verified).
  - **Strict Binding Gates:** Unchanged `v7` thresholds (`C1`–`C6` + 4-series Tripwire) plus new stricter **`C3` traded-legs cap (`<= 45.0 legs/yr`)** alongside `<= 150.0%/yr` two-way turnover.

| Date | Type | Section | Change | Approval | Frozen-spec impact |
|---|---|---|---|---|---|
| 2026-11-30 | Add | Track D / Sleeve 2 / `SPEC_v8.0.md` | Frozen `SPEC_v8.0.md` (`ef557c826e49cabd71f98e09fd773649a5cbb4198a06a06293840921794ef216`) on `v8-design` prior to any `v8/` implementation or market data lock | Owner `yes approve` on `V8-DEC-1`–`V8-DEC-9` | Freezes `SPEC_v8.0.md`; `v2/`–`v7/` & `main` untouched |

## r26 (2026-11-30) Genesis v8 Gate 1A, Gate 1B, and Single-Shot Gate 2 Audit Complete (`FAIL — REJECT` on `C2a`/`C6` Buy-Starvation; `7/9` Gates Passed, `C3` Smashed, `M = 152`)

- **Gate 1A (`79e8d63`, `Verdict: Ship.`):** Self-contained `v8/` package (`zero` runtime imports from `v2/`–`v7/`/`data_foundation/`) + `15` 100%-synthetic unit & Hypothesis tests (`15 passed`), `ruff check v8/` clean, `12/12` isolated mutations killed, `supply-chain-risk-auditor` (`0/33` advisories), and independent read-only `ponytail-review` catching `9` findings before data lock (most notably replacing `v4`-spent `TLT` → genuinely untouched `BLV` in `OOS_V8_GLOBAL` [`SPEC_v8.0.md` SHA-256 `0c91a7d47973dad6f92f94059c9af1156d767214e333bd1a0dc203f717afa726`], unifying `V_0 = 1.0` CAGR/peak anchor, Day-0 `DEC-3` notional `1.0`, exact `SPEC_v3.0.md` `v3_reference.py` parity to `3.64e-14` over `6,106` days, real `TRIAL_LEDGER.json` `generation`/`markets` schema, RFC-8259 JSON sanitization, and CSV-level UCITS `div_cash == 0` check) — all `9` fixed & re-verified (`Verdict: Ship.`).
- **Gate 1B (`70c2944` via GitHub Actions `46374652389` ✓ in `57s`):** Locked `40` CSVs + `2` metadata JSONs under `v8/data/MANIFEST.json` (`0294e2443160652098af28c0ecb3034e5eb35a90f11c9556a6a0e9b83cdbc2a3`) and offline `v8/integrity_metrics.json` (`a98958b046d2f09ee5ea20107730ac695deff4fd6196592a7e18edd447086b57`, `all_checks_passed = true`): `26` Tiingo US ETFs (`12` `PRIMARY` + `12/12` untouched `OOS_V8_GLOBAL` + `SHV` + `SGOV`) clearing `V8-DEC-8` multi-quantile Yahoo parity + `100%` XNYS alignment, **`12/12` USD Accumulating LSE UCITS Mirror ETFs (`0` cash dividends verified both in metadata and CSV `div_cash`)**, and frozen `v3` refs.
- **Gate 2 Single-Shot Frozen Run & Independent Pure-Python-Stdlib Audit (`GATE 2 AUDIT: VERIFIED`, `234/234` scalars matched, max diff `8.882e-14`, zero `v8/` / `numpy` / `pandas` imports):**
  - Artifacts archived at `v8/results/v8_grid_metrics.json` (`5fda0a8eb1a67bbaac58543d419518e39e739782f131da8efe44730bae48c35a`), `v8/results/v8_baseline_report.md` (`d87704f56f2bf21e9ed6f79fff3146e31c303a74a5e9ee3266bec89c61ebcf89`), and append-only `v8/TRIAL_LEDGER.json` (`43b41bc7e29010dbc8d14362922253486a8ba0afb8f71599ca65a8d20e06f793`, `M = 142 + 10 = 152`; `OOS_V8_GLOBAL` 12 ETFs permanently logged as spent).
  - **Binding Gate 2 Scorecard (`7 / 9` Passed — `C3` Smashed, Failed `C2a` & `C6`):**
    - `C1` (`PASS`): `PRIMARY` Centre `(8% / Slow)` Max DD = **`7.12%`** (`<= 15.0%`; GFC `1.60%`, Rate Shock `2.67%`, COVID `7.12%`).
    - **`C2a` (`FAIL`):** CAGR **`2.28%`** vs DD-matched Static RP **`2.55%`** (`α*=0.3584`, **`+0.27 pp` lag**; note `v8_medium` `-0.29 pp` and all three `10%` variants `-0.48/-0.01/-0.11 pp` beat benchmark).
    - `C2b` (`PASS`): **`9 / 9` plateau** (`>= 7/9`, all DD `5.85%–7.55%`, all gaps `-0.48..+0.37 pp <= 1.00 pp`).
    - `C3` (`PASS` — Major Win): Two-way turnover plunged **`443.47%` → `120.10%/yr`** (`<= 150%`), ongoing legs plunged **`72.1` → `24.3 legs/yr`** (`<= 45`), 21-offset median DD **`7.27%`** (`<= 16%`), CAGR IQR **`0.16 pp`** (`<= 1.00 pp`).
    - `C4a` / `C4b` (`PASS`): Late-fill (`T+2`, `3 bps`) DD `7.28%`, gap `+0.24 pp`; Doubled-cost (`T+1`, `6 bps`) DD `7.13%`, gap `+0.30 pp`.
    - `C5` (`PASS`): Daily corr **`0.482`** (`< 0.60`); standalone `v3` (`6.97%` CAGR, `13.84%` DD, `0.659` SR) -> **50/50 Combo** (`4.68%` CAGR, **`9.01%` DD (`-4.83 pp`)**, **`0.662` SR**).
    - **`C6` (`FAIL`, Sealed `12/12` Untouched `OOS_V8_GLOBAL`):** Max DD **`10.20%`** (vs `23.71%` static RP), Excess SR `0.210 > 0`, Turnover `122.62%/yr`, `25.3` legs/yr, BUT CAGR **`1.95%` vs `2.93%`** (`α*=0.4326`, **`+0.99 pp` lag**).
    - `Tripwire` (`PASS`): All 4 series `CLEAR`.
  - **Root-Cause Proof (`V8_D3_ablations`) & Durable Wins:**
    - **Why `C2a` & `C6` lost return ("Half-In, Full-Out" Buy-Starvation Asymmetry):** Zero-buffer exact ablation (`b=0, min=0`, WITH asymmetric `max(40d, 126d)` vol) delivered **`3.95%` CAGR / `9.00%` Max DD** (matching `v7` CAGR while cutting DD `-0.69 pp` and cutting `TSH` static RP turnover `146.9%` → `98.9%`!). Adding `b = 0.50` edge-clipping + `2.0 pp` min-trade floor starved buys on `12` small-weight (`3%–7%`) ETFs: any ETF starting at `0%` with target `< 4.0%` was **never bought (`0.50 * w* < 2.0 pp`)**, and larger targets only bought **50%** while clean zero-exit sold **100%**, destroying `-1.67 pp/yr` of CAGR (`3.95%` → `2.28%`, esp. `covid_2020` `-0.27%` vs `+3.84%`).
    - **Track F & 12-ETF USD Acc LSE UCITS Win:** At `24.3` legs/yr, IBKR LSE UCITS total drag dropped to **`0.616%/yr` at `$10k`**, **`0.339%/yr` at `$25k`**, and **`0.232%/yr` at `$60k`**; real 12-ETF USD Acc LSE UCITS mirror (`2020–2026`, `0` dividends across all 12 ETFs) achieved `3.22%` CAGR vs `2.67%` `PRIMARY` over the same window (`25.6` legs/yr).
- **Verdict:** **`FAIL — REJECT`** (strict pre-registered gate discipline honored — zero post-hoc editing of `v8`; `main` & active `v3` Stage 0 harness untouched).

| Date | Type | Section | Change | Approval | Frozen-spec impact |
|---|---|---|---|---|---|
| 2026-11-30 | Add | Track D / Sleeve 2 / Gate 2 | Gate 1A (`79e8d63`, `BLV` OOS fix `0c91a7d4...`), Gate 1B (`70c2944`, CI `46374652389`), and single-shot Gate 2 (`v8/results/`): `GATE 2 AUDIT: VERIFIED` (`FAIL — REJECT` on `C2a`/`C6` buy-starvation; `7/9` pass incl. `C3` `120.1%/yr` & `24.3` legs/yr; `M = 152` locked) | Independent Gate 1A & Pure-Stdlib Gate 2 Auditors | None (frozen `SPEC_v8.0.md` closed; `v2/`–`v7/` & `main` untouched) |

## r27 (2026-11-30) Track D: `SPEC_v9.0.md` (Symmetric Boyd L1 Turnover-Budget Multi-Asset Sleeve 2) Frozen on `v9-design`

- Branched `v9-design` cleanly off `origin/main` (carrying `ROADMAP.md` `r17–r26` forward; `v2/`–`v8/`, `SPEC_v3.0.md`, and active `v3/shadow/` Stage 0 untouched).
- Completed 2-round `grill-me` interview (`V9-DEC-1`–`V9-DEC-9`, owner `yes approve`) backed by 100%-synthetic crash + V-shaped recovery simulations (zero real data) and metadata-only inception checks (`0/62` overlap with all prior `v1`–`v8` markets).
- **Frozen `SPEC_v9.0.md` SHA-256:** `8911043ad3a516485f512256eebcd24db0527b747937e8db478c06250e324312`:
  - **Execution (`monthly_boyd_l1_topk`):** Monthly `21d` cycle + symmetric `1.0 pp` dust filter (targeting `100%` of $w^*$, zero half-in buy starvation) + deterministic Top-2 risky leg cap (`(-|cand_i - w_pre_i|, i)`) + buy-only simplex trim + closed-form convex L1 turnover projection (`τ_norm = 0.100`) + one-sided **Systemic Crash Safety Valve** (`derisk_need >= 0.25` → sell-only `min(w_pre, tw)`, `top_k = 6`, `τ_crash = 0.40`).
  - **Symmetric `50/50` Blended Vol:** Signal normalization keeps `40d` RMS; position sizing uses `0.5·40d + 0.5·126d` RMS (matched identically in static RP benchmark) and Stage-2 cov cap uses `0.5·60d + 0.5·126d` zero-mean covariance.
  - **`3×3` Grid & Centre:** Restores `v7`'s winning `{Fast, Canonical [Centre], Slow} × {6%, 8%, 10%}` with sole shippable Centre **`(8%, Canonical = 16/64, 32/128, 64/256)`**. Append-only `TRIAL_LEDGER.json`: `M = 152 + 10 = 162`.
  - **Sealed `12/12` Untouched `OOS_V9_GLOBAL` (`C6`, `0/62` overlap with `v1`–`v8`):** `EWA/EWG/EWZ`, `GVI/BSV/IGSB`, `ICF/XLP/FXY`, `IGE/VAW/SLX` + `SHV` (`2008-05-01..2026-11-27`, Centre only) + non-binding `12`-ETF USD Accumulating LSE UCITS Mirror (`V9-D7`).
  - **Strict Unchanged 9 Binding Gates:** Identical `v8` thresholds (`C1`–`C6`, `C3` `<= 150%/yr` & `<= 45 legs/yr`, 4-series Tripwire).

| Date | Type | Section | Change | Approval | Frozen-spec impact |
|---|---|---|---|---|---|
| 2026-11-30 | Add | Track D / Sleeve 2 / `SPEC_v9.0.md` | Frozen `SPEC_v9.0.md` (`8911043ad3a516485f512256eebcd24db0527b747937e8db478c06250e324312`) on `v9-design` prior to any `v9/` implementation or market data lock | Owner `yes approve` on `V9-DEC-1`–`V9-DEC-9` | Freezes `SPEC_v9.0.md`; `v2/`–`v8/` & `main` untouched |

## r28 (2026-11-30) Genesis v9 Gate 1A, Gate 1B, and Single-Shot Gate 2 Audit Complete (`FAIL — REJECT` on Razor-Thin `C3`/`C6` Hair-Trigger Crash Valve; `7/9` Gates Passed, `C2a` & `9/9` Plateau Restored, `M = 162`)

- **Gate 1A (`0a4e6a9`, `Verdict: Ship.`):** Self-contained `v9/` package (`zero` runtime imports from `v2/`–`v8/`/`data_foundation/`) + `16` 100%-synthetic unit & Hypothesis tests (`16 passed`), `ruff check --no-cache v9/` clean, `12/12` isolated mutations killed, `supply-chain-risk-auditor` (`0/33` advisories), and independent read-only `ponytail-review` + re-review catching & fixing `5` Must/Should findings (+ `2` Nice-to-Have: `tau == 0.0` strict_min guard, simplex & positive OHLC checks in `portfolio_engine.py`, `compute_static_rp_weights` input guards, full-CSV UCITS `div_cash != 0` & fail-closed manifest check, expanded branch tests, `statistics.NormalDist`, and `V_0 = 1.0` peak anchor in `episodes.py`) -> **`Verdict: Ship.`**.
- **Gate 1B (`850dc52` via GitHub Actions `46420769019` ✓ in `1m 07s`):** Locked `40` CSVs + `2` metadata JSONs under `v9/data/MANIFEST.json` (`c2cbecad6ccb9ae1ceb4ee04df1b14e8ca4965062e3a70be464ce82b44176d2a`) and offline `v9/integrity_metrics.json` (`4f441409f35de9726f9054ab9abec41d1a6c9d11729b3da021ca988dac3e2784`, `all_checks_passed = true`): `26` Tiingo US ETFs (`12` `PRIMARY` + `12/12` untouched `OOS_V9_GLOBAL` + `SHV` + `SGOV`) clearing `V9-DEC-9` multi-quantile Yahoo parity + `100%` XNYS alignment (`4,941` sessions), `12/12` USD Accumulating LSE UCITS ETFs (`0` dividends verified), and frozen `v3` refs.
- **Gate 2 Single-Shot Frozen Run & Independent Pure-Python-Stdlib Audit (`GATE 2 AUDIT: VERIFIED`, `802/802` scalars & cryptographic digests matched, max float diff `1.998e-13`, zero `v9/` / `numpy` / `pandas` imports):**
  - Artifacts archived at `v9/results/v9_grid_metrics.json` (`7a4803866ed3446e00240405c53ee852244415dc2637c2cf9777fab844d68eaa`), `v9/results/v9_baseline_report.md` (`6982d6359fcb4ecc14e5093146145e8200b7285548f7e452a48e8b7c20afa396`), and append-only `v9/TRIAL_LEDGER.json` (`dab2d40b2ff6d401b2219c6fdc49b5a1a967c67c2f0a3937de0a442e5b73b63c`, `M = 152 + 10 = 162`; `OOS_V9_GLOBAL` 12 ETFs permanently logged as spent).
  - **Binding Gate 2 Scorecard (`7 / 9` Passed — Cured `v8` Buy-Starvation, Barely Missed `C3` by `+7.84%` TO & `C6` by `+0.066 pp`):**
    - `C1` (`PASS`): `PRIMARY` Centre `(8% / Canonical)` Max DD = **`7.74%`** (`<= 15.0%`; GFC `3.06%`, Rate Shock `4.57%`, COVID `7.74%`).
    - `C2a` (`PASS` — Major Fix over `v8`): CAGR **`3.08%`** vs DD-matched Static RP **`2.58%`** (`α* = 0.3789`, **`-0.51 pp` win!**); beats matched RP across GFC (`-0.59 pp`), ZIRP (`-1.08 pp`), Rate Shock (`-0.56 pp`), and ALL 3 LOCO slices (`-0.51 / -0.61 / -0.39 pp`).
    - `C2b` (`PASS`): **`9 / 9` plateau** (`>= 7/9`, `8/9` beat matched RP outright `< 0.00 pp`, all DD `7.59%–12.03%`).
    - **`C3` (`FAIL` by `+7.84%/yr` TO only):** Ongoing legs **`40.4 / yr`** (`<= 45.0` ✓), 21-offset median DD **`8.34%`** (`<= 16.0%` ✓), 21-offset CAGR IQR **`0.22 pp`** (`<= 1.00 pp` ✓), BUT two-way turnover = **`157.84%/yr`** vs `150.0%` cap.
    - `C4a` / `C4b` (`PASS`): Late-fill (`T+2`, `3 bps`) DD `7.97%`, gap **`-0.40 pp`**; Doubled-cost (`T+1`, `6 bps`) DD `7.74%`, gap **`-0.46 pp`**.
    - `C5` (`PASS`): Daily corr **`0.5429`** (`< 0.60`); standalone `v3` (`6.97%` CAGR, `13.84%` DD, `0.659` SR) -> **50/50 Combo** (`5.09%` CAGR, **`9.33%` DD (`-4.51 pp`)**, **`0.692` SR (`+0.034`)**).
    - **`C6` (`FAIL` by `+0.066 pp` = `6.6 bps`, Sealed `12/12` Untouched `OOS_V9_GLOBAL`):** Max DD **`9.75%`** (`<= 18%` ✓, vs `18.82%` static RP), Excess SR **`0.301`** (`> 0` ✓, JKM `ΔSR = +0.026`), TO **`149.17%/yr`** (`<= 150%` ✓), Legs **`40.0/yr`** (`<= 45` ✓), BUT CAGR **`2.07%` vs `2.14%`** (`α* = 0.5293`, **`+0.066 pp` lag**).
    - `Tripwire` (`PASS`): All 4 series `CLEAR`.
  - **Root-Cause Proof (`V9_D3_ablations` & `crash_valve_count`):**
    - The Systemic Crash Valve (`derisk_need >= 0.25`) was **too hair-trigger** on real multi-asset data: it fired **`23×`** on `PRIMARY` and **`21×`** on `OOS_V9_GLOBAL` (`> 1.2×/yr`, vs `8×` in synthetic stress tests), adding `~37%/yr` extra turnover (pushing `C3` from `~120%` to `157.84%`) AND whipsawing out of routine pullbacks (shaving `-0.60 pp/yr` off CAGR).
    - **Proof (`plain_l1_no_valve` ablation, `τ = 0.115, K = 2`, zero crash valve):** Delivered **`3.68%` CAGR** (`+60 bps/yr` higher!), **`11.97%` Max DD** (`<= 15%` ✓), **`136.78%/yr` turnover** (`<= 150%` ✓), and **`35.4` legs/yr** (`<= 45` ✓) — confirming symmetric Boyd L1 + Top-2 works cleanly when not interrupted by a hair-trigger crash valve.
    - **UCITS Mirror (`V9-D7`, `2020-03-02..2026-11-27`, `5 bps`/side):** `3.74%` CAGR (vs `3.52%` US `PRIMARY` same-window), `14.86%` DD, `42.3` legs/yr, `11×` crash valve; Track F IBKR LSE UCITS total drag `0.942%/yr` at `$10k`, `0.481%/yr` at `$25k`, `0.302%/yr` at `$60k`.
- **Verdict:** **`FAIL — REJECT`** (strict pre-registered gate discipline honored — zero post-hoc editing of `v9`; `main` & active `v3` Stage 0 harness untouched).

| Date | Type | Section | Change | Approval | Frozen-spec impact |
|---|---|---|---|---|---|
| 2026-11-30 | Add | Track D / Sleeve 2 / Gate 2 | Gate 1A (`0a4e6a9`, `Verdict: Ship.`), Gate 1B (`850dc52`, CI `46420769019`), and single-shot Gate 2 (`v9/results/`): `GATE 2 AUDIT: VERIFIED` (`802/802`, max diff `1.998e-13`; `FAIL — REJECT` on razor-thin `C3` `157.84%` & `C6` `+0.066 pp` from `23x` hair-trigger crash valve; `7/9` pass incl. `C2a` `-0.51 pp`, `9/9` plateau, `C5` SR `0.692`/DD `9.33%`; `M = 162` locked) | Independent Gate 1A & Pure-Stdlib Gate 2 Auditors | None (frozen `SPEC_v9.0.md` closed; `v2/`–`v8/` & `main` untouched) |

## r29 (2026-11-30) Track D: `SPEC_v10.0.md` (Pure Symmetric Boyd L1 Turnover-Budget Multi-Asset Sleeve 2 — Zero Crash Valve) Frozen on `v10-design`

- Branched `v10-design` cleanly off `origin/main` (carrying `ROADMAP.md` `r17–r28` forward; `v2/`–`v9/`, `SPEC_v3.0.md`, and active `v3/shadow/` Stage 0 untouched).
- Completed `grill-me` design-tree stress test (`V10-DEC-1`–`V10-DEC-9`, owner pre-approved all `(Recommended)` decisions) backed by 100%-synthetic multi-asset crash + pullback simulations (zero real data) and metadata-only inception checks (`0/74` overlap with all prior `v1`–`v9` markets).
- **Frozen `SPEC_v10.0.md` SHA-256:** `6544b550bae2df4144cdd6ad92f4562d3aea5a21a99a1a65b2e0ca24fd7a02a7`:
  - **Pure Execution (`monthly_boyd_l1_topk`, Zero Crash Valve):** Deletes 3 extra parameters from `v9` (`crash_valve_thresh`, `tau_crash`, `top_k_crash`). Monthly `21d` cycle + symmetric `1.0 pp` dust filter (targeting `100%` of $w^*$, zero-exit bypass `<= 1e-12`) + deterministic Top-2 risky leg cap (`(-|cand_i - w_pre_i|, i)`) + buy-only simplex trim + closed-form convex L1 turnover projection (`τ = 0.115`). Mathematical theorem guarantees `annualized_turnover <= 143.4%/yr (< 150.0%)` and `traded_legs_per_yr <= 36.0/yr (< 45.0)` over `4,674` days on any universe.
  - **Symmetric `50/50` Blended Vol & `3×3` Grid:** Unchanged from `v9` (`0.50·40d + 0.50·126d` sizing vol matched in static RP, `0.50·60d + 0.50·126d` Stage-2 cov cap, `40d` signal vol; sole shippable Centre **`(8%, Canonical = 16/64, 32/128, 64/256)`**). Append-only `TRIAL_LEDGER.json`: `M = 162 + 10 = 172`.
  - **Sealed `12/12` Untouched `OOS_V10_GLOBAL` (`C6`, `0/74` overlap with `v1`–`v9`, all incepted `<= 2007-01-05`, USD non-K1):** `EWU/EWT/EWW`, `AGG/USIG/FXF`, `XLV/VPU/FXE`, `VDE/IYM/EXI` + `SHV` (`2008-05-01..2026-11-27`, Centre only) + non-binding `12`-ETF USD Accumulating LSE UCITS Mirror (`V10-D7`).
  - **Strict Unchanged 9 Binding Gates:** Identical `v8`/`v9` thresholds (`C1`–`C6`, `C3`, 4-series Tripwire).

| Date | Type | Section | Change | Approval | Frozen-spec impact |
|---|---|---|---|---|---|
| 2026-11-30 | Add | Track D / Sleeve 2 / `SPEC_v10.0.md` | Frozen `SPEC_v10.0.md` (`6544b550bae2df4144cdd6ad92f4562d3aea5a21a99a1a65b2e0ca24fd7a02a7`) on `v10-design` prior to any `v10/` implementation or market data lock | Owner pre-approved `V10-DEC-1`–`V10-DEC-9` via `grill-me` | Freezes `SPEC_v10.0.md`; `v2/`–`v9/` & `main` untouched |

## r30 (2026-11-30) Genesis v10 Gate 1A, Gate 1B, and Single-Shot Gate 2 Audit Complete (`FAIL — REJECT` on `C5` Corr `0.614` & `C6` OOS `18.36%` DD / `+0.09 pp`; `100%` of `PRIMARY` Gates `C1`–`C4b` & `9/9` Plateau Passed, `M = 172`)

- **Gate 1A (`e53a22c`, first-pass `Verdict: Ship.`):** Self-contained `v10/` package (`zero` runtime imports from `v1/`–`v9/`/`data_foundation/`) + `15` 100%-synthetic unit & Hypothesis tests (`15 passed`), `ruff check --no-cache v10/` clean, `12/12` isolated mutations killed, `v10/requirements.txt` identical to audited `0/33`-advisory pins, and independent read-only `ponytail-review` confirming first-pass **`Verdict: Ship.`** (zero Must-Fix, zero Should-Fix, `v3_reference` verified to `3.64e-14` over `6,106` days).
- **Gate 1B (`6aa49d6` via GitHub Actions `46459076685` ✓ in `1m 08s`):** Locked `40` CSVs + `2` metadata JSONs under `v10/data/MANIFEST.json` (`6a271e9b2534aa990d258a4b6402c502a3030a4aa620ef6235f751eff60c695f`) and offline `v10/integrity_metrics.json` (`2032a1495cf876b5e0514c2f65a06adb304e931b1af58bf974bf71690d8b43c7`, `all_checks_passed = true`): `26` Tiingo US ETFs (`12` `PRIMARY` + `12/12` untouched `OOS_V10_GLOBAL` `0/74` overlap + `SHV` + `SGOV`) clearing multi-quantile Yahoo parity + `100%` XNYS alignment (`4,941` sessions), `12/12` USD Accumulating LSE UCITS ETFs (`0` dividends across `23,562` rows), and frozen `v3` refs.
- **Gate 2 Single-Shot Frozen Run & Independent Pure-Python-Stdlib Audit (`GATE 2 AUDIT: VERIFIED`, `788/788` checks [`614` JSON scalars + `174` file/ledger/UCITS checks], max float diff `6.661e-14`, zero `v10/` / `numpy` / `pandas` imports):**
  - Artifacts archived at `v10/results/v10_grid_metrics.json` (`3346301dcd8170e982f1243f7fa33ebe8ef79fc7c1b71b229eaa6317fcc7b72d`), `v10/results/v10_baseline_report.md` (`a335a47880cfc2e451e0e830e168212176084727626bf6ea38a40772cf88fda0`), and append-only `v10/TRIAL_LEDGER.json` (`e98a0e91c72c9dd2dd770b337a322a30ef32de73590642239fb41e1d43f1fad3`, `M = 162 + 10 = 172`; `OOS_V10_GLOBAL` 12 ETFs permanently logged as spent -> `86` total spent symbols).
  - **Binding Gate 2 Scorecard (`7 / 9` Passed — `100%` of `PRIMARY` Gates `C1`–`C4b` Swept):**
    - `C1` (`PASS`): `PRIMARY` Centre `(8% / Canonical)` Max DD = **`11.97%`** (`<= 15.0%`; GFC `3.12%`, Rate Shock `5.73%`, COVID `11.97%`).
    - `C2a` (`PASS`): CAGR **`3.68%`** vs DD-matched Static RP **`3.15%`** (`α* = 0.5693`, **`-0.54 pp` win!**); beats matched RP across GFC (`-0.80 pp`), ZIRP (`-0.80 pp`), Rate Shock (`-0.59 pp`), and ALL 3 LOCO slices (`-0.53 / -0.59 / -0.45 pp`).
    - `C2b` (`PASS`): **`9 / 9` plateau** (`9/9` beat matched RP outright `< 0.00 pp`, gaps `-0.14 pp` to `-0.87 pp`!).
    - `C3` (`PASS` — Theorem Verified): Two-way turnover **`136.78%/yr`** (`<= 150.0%`), ongoing legs **`35.4 / yr`** (`<= 45.0`), 21-offset median DD **`11.95%`** (`<= 16.0%`), CAGR IQR **`0.17 pp`** (`<= 1.00 pp`).
    - `C4a` / `C4b` (`PASS`): Late-fill (`T+2`, `3 bps`) DD `12.09%`, gap **`-0.58 pp`**; Doubled-cost (`T+1`, `6 bps`) DD `11.97%`, gap **`-0.49 pp`**.
    - **`C5` (`FAIL` on corr by `+0.014` only):** Daily corr **`0.6142`** (vs `< 0.60`), while `50/50` Combo still beat `v3` on BOTH Excess SR (`0.688` vs `0.659`) and Max DD (`11.59%` vs `13.84%`, `-2.25 pp`).
    - **`C6` (`FAIL`, Sealed `12/12` Untouched `OOS_V10_GLOBAL`):** Excess SR `0.370 > 0`, TO `137.69%/yr`, Legs `35.7/yr`, BUT March 2020 5-week flash crash drove Max DD to **`18.36%`** (`+0.36%` over `18.0%`, vs `28.46%` static RP) and CAGR **`3.16%` vs `3.25%`** (`+0.087 pp` lag).
    - `Tripwire` (`PASS`): All 4 series `CLEAR`.
  - **Structural Synthesis Across `v7`–`v10` (`M = 172`):** Four audited generations empirically mapped the hard long-only ETF trend trilemma under retail turnover caps: fast exits (`v7`) breach turnover (`443%`); heavy banding (`v8`) starves buys (`+0.27/+0.99 pp`); tight L1 + hair-trigger valve (`v9`) trims DD/corr (`7.7%`, `0.543`) but breaches turnover (`157.8%`) and whipsaws OOS (`+0.07 pp`); pure L1 with zero valve (`v10`) sweeps `PRIMARY` (`9/9` beat RP, `136.8%` TO, `35.4` legs) but slows crash exits just enough to push `v3` corr to `0.614` and 5-week OOS crash DD to `18.36%`. With `M = 172` (`Sampling-Floor DSR = 0.364`) and `86` ETFs spent (exhausting clean pre-2007 US bond ETFs), continuing minor parameter tweaks on the same `PRIMARY` window risks data mining; **frozen `v3` (`SPEC_v3.0.md`, `100%` gates passed, `6.97%` CAGR, `13.84%` DD, `0.659` SR)** remains our sole verified live-shadow strategy unless a structurally different, genuinely uncorrelated Sleeve 2 asset/instrument class (e.g., managed-futures / long-short / carry) is later explored.
- **Verdict:** **`FAIL — REJECT`** (strict pre-registered gate discipline honored — zero post-hoc editing of `v10`; `main` & active `v3` Stage 0 harness untouched).

| Date | Type | Section | Change | Approval | Frozen-spec impact |
|---|---|---|---|---|---|
| 2026-11-30 | Add | Track D / Sleeve 2 / Gate 2 | Gate 1A (`e53a22c`, `Verdict: Ship.`), Gate 1B (`6aa49d6`, CI `46459076685`), and single-shot Gate 2 (`v10/results/`): `GATE 2 AUDIT: VERIFIED` (`788/788`, max diff `6.661e-14`; `FAIL — REJECT` on `C5` corr `0.6142` & `C6` `18.36%` DD / `+0.09 pp`; `100%` `PRIMARY` `C1`–`C4b` & `9/9` plateau passed; `M = 172` locked) | Independent Gate 1A & Pure-Stdlib Gate 2 Auditors | None (frozen `SPEC_v10.0.md` closed; `v2/`–`v9/` & `main` untouched) |






