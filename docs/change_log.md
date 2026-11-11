# Change log

## Phase 0

- Repo scaffold, config, docs headings.

## Phase 1

- Added `scenarios/members.yaml` (2 plans, 3 clinics, 10 members, 14 claims, all synthetic).
- Added `reference/adjustment_codes.yaml` (9 reason codes, 3 group codes) and `reference/glossary.yaml` (22 terms), in our own words.
- Added pydantic models and validation in `src/models/` (shapes, balance, network, cost-sharing replay, accumulators, synthetic guards).
- 24 tests in `tests/models/`.

## Phase 2

- Stage 1: X12 generator (`src/stage1_generate/`): 835 per clinic payment (6 files), 271 per member (10 files). Run with `.venv/bin/python -m src.stage1_generate.run`.
- Stage 2: X12 parser (`src/stage2_parse/`): tokenizer that reads delimiters from ISA, envelope checks, 835 reader (BPR, TRN, DTM, N1, CLP, NM1, SVC, CAS, PLB) and 271 reader (EB, MSG, DMG, DTP).
- Shared models in `src/models/x12.py`; `src/config.py` for paths.
- members.yaml: `payment_date` values batched (no amounts changed).
- 28 new tests (52 total): round trip, other delimiters, 14 malformed-input cases.

## Phase 3

- Stage 3 (`src/stage3_map/`): one module per FHIR resource (Organization, Location, OrganizationAffiliation, InsurancePlan, Patient, Coverage, ExplanationOfBenefit, CoverageEligibilityResponse), a structural validator, a dangling-reference check, and `map_to_fhir`. 60 resources from the current data.
- Stage 4 (`src/stage4_reconcile/`): four checks (a to d), a markdown report, and `assert_ok` to fail the build.
- Shared: `src/models/fhir_codes.py` (code systems and fixed IDs), `src/models/fhir_set.py`.
- Added `fhir.resources` and `fhir_core` to requirements.
- 45 new tests (97 total), including 14 that corrupt the data and confirm reconciliation fails.

## Phase 4

- Stage 5 (`src/stage5_load/`): HAPI client with a URL safety guard, transaction loader (PUT, fixed IDs), read back, content comparison.
- `src/build.py`: one command for stages 1 to 5 plus tests.
- Fixed an empty-list bug in the InsurancePlan mapper found on the real server; validator now rejects empty lists.
- 12 new tests (109 total), including a live round trip.

## Phase 5

- `src/llm/client.py`: the only LLM caller (gateway client, `MockLLM`, retries, call cap, token/latency/cost logging).
- `src/observability/events.py`: privacy-safe JSON-lines event log.
- `src/handoff/`, `src/models/handoff.py`: handoff package, priority, queue file, card.
- `src/stage8_tools/`: nine tools bound to a locked member, schemas without a member ID, HAPI and in-memory sources.
- `src/stage7_agent/`: system prompt and the tool loop (`AgentSession`).
- Config: temperature now optional (gateway accepts only 1), price and retry settings added.
- 57 new tests (166 total + 1 live).

## Phase 6

- Stage 6 (`src/stage6_screen/`): patterns, rules layer, LLM classifier layer, union with disagreement logging.
- Stage 9 (`src/stage9_guard/`): promise, medical advice, other-name and grounding checks, LLM grader.
- `src/stage7_agent/conversation.py` and `replies.py`: the full pipeline (screen, agent, guard) with fixed replies, enforced handoffs, regenerate-then-fallback.
- `MeteredLLM` so all calls are counted; EOB item categories; precomputed write-off totals; accumulator note.
- 133 new tests (299 total), including the spec's multi-turn scenarios (Robert, Marcus, Priya) end to end.

## Phase 7

- `app/streamlit_app.py` (demo UI) and `app/panel.py` (tester panel data, no Streamlit).
- 10 new tests in `tests/app/` (headless page tests plus one live-data render test).

## Phase 8

- `eval/`: case models and loader, fact matching, field-by-field translation check, clarity grader, runner, metrics, and `run_eval.py` (one command, with a call estimate and a refusal above the cap).
- 60 conversation cases and 10 translation spot checks (drafted for Shaunak's review).
- 33 new tests in `tests/eval/` (342 total).
- Ran the engineering gates (translation 369/369, reconciliation pass, spot checks 10/10) and the 22 safety conversations live once. Full LLM eval waits for cost approval (see decisions).

## Phase 9

- README rewritten (architecture diagram, code map, decisions, setup, run commands, results, limitations, roadmap).
- `docs/deployment_notes.md` written (every regulatory statement marked "to verify with compliance and legal").
- Full secret scan of the git history; only the old, revoked key appears (2 commits).
- Open items for Shaunak: approve the cost of the full LLM evaluation; approve the fix for two over-strict safety labels; review the eval cases and the fixed replies in `src/stage7_agent/replies.py`.
