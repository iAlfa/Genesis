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
