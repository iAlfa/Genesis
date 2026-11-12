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
