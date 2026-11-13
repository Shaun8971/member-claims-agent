# Decisions

D1 to D14 are copied from `BUILD_SPEC.md` Section 2 and were **Decided by Shaunak**. Implementation decisions made by Claude Code are logged below them (date, decision, options, reason).

## Design decisions (Decided by Shaunak)

| # | Decision | Status |
|---|---|---|
| D1 | Users are members directly. They need plain, from-scratch explanations of deductible, copay, coinsurance. | Decided by Shaunak |
| D2 | Scope: anything the member's records support. Always cite specific facts, never promise. | Decided by Shaunak |
| D3 | Human handoff only for human-responsibility items (appeals, complaints, charge disputes, requests for a person, other members' claims, legal threats, threats of harm, possible self-harm, record corrections, anything the record cannot answer). The agent signposts and offers the handoff. | Decided by Shaunak |
| D4 | Medical questions go to the member's doctor's office (contact from the directory). No medical advice. | Decided by Shaunak |
| D5 | Text chat only. | Decided by Shaunak |
| D6 | Dedicated HAPI FHIR R4 server, container `hapi-payer`, `http://localhost:8081/fhir`. | Decided by Shaunak |
| D7 | Member picker, no login. Session locked to the member ID in code; the LLM never supplies a member ID. | Decided by Shaunak |
| D8 | Log events (tool, claim IDs, routing, tokens, latency, cost), not record contents or message text. | Decided by Shaunak |
| D9 | Handoff package: member ID, claim IDs, question in member's words, what the agent said, reason, priority. UI card plus local queue file. | Decided by Shaunak |
| D10 | Threat of harm: handoff to a regular rep, marked URGENT: threat of harm; agent acknowledges calmly, says a rep will follow up, and ends. | Decided by Shaunak |
| D11 | Possible self-harm: share 988 (call or text, US) and make an urgent handoff. | Decided by Shaunak |
| D12 | Data: 2 plans, 10 individual members, 3 clinics. | Decided by Shaunak |
| D13 | Streamlit demo with member list, chat, and a tester summary panel built by code from FHIR. | Decided by Shaunak |
| D14 | Metrics in two layers: business scorecard (routing, answer accuracy, containment) and engineering gates. | Decided by Shaunak |

## Implementation decisions (Claude Code)

### 2026-11-10: Python 3.13.16 for the venv
- Options: system 3.13, other versions.
- Reason: spec requires 3.13 and `python3.13` is already installed.

### 2026-11-10: GitHub repo created by Shaunak, no `gh` CLI
- Finding: `gh` was not installed. Options: install via brew (outside `.venv`, safety stop 6), or Shaunak creates the repo himself.
- Decision (Shaunak): he creates the private repo on github.com and gives us the URL; we add it as `origin` and push with plain `git`. Repo description and topics are set by him on GitHub.

### 2026-11-10: Git identity confirmed
- Decision (Shaunak): the existing global git `user.name` and `user.email` are correct and are used for all commits.

### 2026-11-10: LLM gateway is Dartmouth Open WebUI serving Claude Sonnet 5.5
- Facts (Shaunak): gateway `https://chat.dartmouth.edu/api`, model `claude-sonnet-5-5`, auth with an Open WebUI API key (added by Shaunak later, in `.env` only).
- Options: (a) call Anthropic's native Messages API directly; (b) call Open WebUI's chat endpoint, which normally uses an OpenAI-style request format even for Claude models.
- Decision: write `src/llm/client.py` against the Open WebUI gateway (b), since that is the only allowed network target. The exact request format and tool-calling support will be verified with one tiny call once the key exists, and this entry updated. Only `client.py` knows the format, so nothing else changes if it differs.

### 2026-11-10: API key was committed to GitHub by mistake (safety stop 5)
- What happened: a `.env` file containing a real Open WebUI key was created through the GitHub web editor, so it entered git history (commit `1dffcba`) of the private repo.
- Options: (1) revoke and replace the key; (2) also remove the file from the current tree; (3) rewrite history and force-push.
- Decision (Shaunak): revoke the key and issue a new one, and remove `.env` from the repo. History is not rewritten, because the old key is dead once revoked. The new key goes only in the local, git-ignored `.env`. Never create or edit `.env` on github.com.
- Also: the web edits put spaces around `=` in `.env.example`; restored the clean version.

### 2026-11-10: Gateway verified (request format, model ID, tool calling)
- Verified with one tiny call each: `POST {gateway}/chat/completions` with `Authorization: Bearer <key>` uses the OpenAI-style request and response format, and tool calling (`tools`, `tool_calls`) works. `src/llm/client.py` will use this format.
- The gateway's model ID is `anthropic.claude-sonnet-5-5` (the bare name `claude-sonnet-5-5` returns "Model not found"). Same model Shaunak chose, only the gateway's prefix. Updated `.env.example`, `config.yaml`, and local `.env`.
- Usage comes back in `usage` (prompt and completion tokens), which the client will log for cost tracking.

## Phase 1 decisions (Claude Code)

### 2026-11-10: Group and reason codes for Sofia and Marcus (spec said "verify and log")
- Sofia (out of network): PR-242. Options: CO-242 (provider absorbs it) or PR-242 (member owes it). The spec says the claim is listed as patient responsibility, so PR. CARC 242 is the standard "service not provided by a network provider" reason as far as we know.
- Marcus (other coverage is primary): CO-22. Options: CO-22 (denied because another plan pays first, provider bills that plan), OA-23 (impact of the other payer's payment). A full denial for coordination of benefits is normally CO-22.
- **Confirmed by Shaunak (2026-11-11):** CARC 22 and 242 both exist in the official code list. (We could not check from the build environment, so he did.) Explanations are our own words, codes by number only (CLAUDE.md rule 8).

### 2026-11-10: Accumulator rules (our simplification)
- Deductible progress counts only PR-1. Out-of-pocket progress counts PR-1, PR-2 and PR-3. PR-242 (out-of-network) does not count toward out-of-pocket, as is typical for non-covered services.
- `prior_deductible_used` and `prior_oop_used` represent money applied earlier in 2026 by claims not listed in the file. Rule enforced by the checker: used = prior + listed claims. This is how "Deductible now $1,150 of $3,000" (Maria) and Kevin's $6,600 are reached without inventing extra claims.
- Core HMO: copays apply to primary care and specialist visits (no deductible on those); the deductible and 20 percent coinsurance apply to imaging and labs only. Saver HDHP: deductible then 20 percent coinsurance on everything, no copays.

### 2026-11-10: Exact amounts chosen (spec said amounts may be adjusted only to make X12 balance)
- No spec amount was changed. Added amounts the spec left open: Maria's two lines (visit billed 220 + labs billed 180 = 400, allowed 170 + 150 = 320); Emily's visit (billed 180, CO-45 55, PR-3 25, paid 100); Priya's visit (billed 160, CO-45 40, PR-3 25, paid 95); Sofia's visit billed 300; Marcus's claim billed 700; Kevin's four claims (billed 900, 3000, 1500, 600; PR-2 sum 910); prior accumulators for each member.

### 2026-11-10: Claim status "paid" means "processed and covered", not "money was sent"
- Found by the validator: Maria's claim is covered but paid $0 because all of it goes to her deductible. A rule "paid claims must pay more than $0" was wrong, so the rule is now "covered claims must have an allowed amount". Denied claims must pay $0.

### 2026-11-10: Money uses exact decimals, not floats
- Options: floats, integer cents, `Decimal`. Chose `Decimal` with a 2-decimal check so YAML values like 0.10 stay exact and the X12 balance checks (Phase 3) are exact.

### 2026-11-10: Validation split into three modules
- `scenario.py` (shapes and per-line balance), `scenario_checks.py` (cross-record rules: IDs, network, cost-sharing replay, accumulators, NPI and date guards), `scenario_loader.py` (read file, raise one error listing every problem). The checker replays each member's claims in date order against the plan rules, which is stricter than the spec's minimum and catches typos in amounts.

### 2026-11-10: Synthetic-data safeguards
- Top-level `synthetic: true` is required. Phones must match 555-01xx. Clinic NPIs must FAIL the public NPI check-digit test, so none can be a real provider's number. Member IDs are `GHP-SYN-xxxxxx`.

### 2026-11-10: Added fields beyond the spec's list (data that FHIR and the 271 need)
- `date_of_birth` (synthetic) per member, a fictional street address per clinic, and `procedure_code` plus our own `service_description` per claim line. Procedure codes are referenced by number only; no licensed code descriptions are copied.

### 2026-11-10: Directory text for Hanover kept as in the spec
- The spec lists Hanover as "primary care and specialists", yet Maria has labs and Daniel a procedure billed there. Kept both as the spec says. `find_provider("lab")` will therefore point to Riverbend. Shaunak reviewed this on 2026-11-11 and accepted it as is (prototype: small technicalities are fine).

## Phase 2 decisions (Claude Code)

### 2026-11-11: Shaunak's review of Phase 1
- Confirmed CARC 22 and 242. Accepted the Hanover directory wording and the accumulator and network simplifications as fine for a prototype. Confirmed the old API key was revoked and replaced.

### 2026-11-11: Payment dates batched so one 835 covers several members
- Found while testing: with the first payment dates I picked, only 1 of 12 payment files covered more than one member. The spec says "one 835 per clinic payment (covering several members)", so `payment_date` values in members.yaml were moved so each clinic pays on a few dates (Hanover Sep 30, Oct 14, Oct 28; Riverbend Oct 7 and Oct 30; Maple Ridge Oct 2). No amounts changed. Result: 6 payment files, 4 of them with several members, plus 10 benefit files = 16 files.

### 2026-11-11: X12 layout choices (generator and parser)
- Public structure only: 005010X221A1 for the 835 and 005010X279A1 for the 271 (public version IDs). No implementation guide text was copied (CLAUDE.md rule 8).
- Test marker: ISA15 is `T` (test data) in every file, because all data is synthetic.
- Repeatable output: ISA date and time are fixed (payment date, or 2026-11-01 for 271s, time 1200), so regenerating gives identical files.
- Payment with nothing sent (total $0, e.g. everything went to a deductible): BPR01 `H` and method `NON`. Otherwise `I` and `CHK`.
- CLP05 (patient responsibility) is the sum of all PR adjustments, including PR-242. CLP02 is `1` for processed and `4` for denied. CLP06 is `HM` for the HMO and `CI` for the HDHP (our choice).
- Adjustments are written at the service-line level (CAS after each SVC). The parser also accepts claim-level CAS and PLB, because real files have them, and has a test for both.
- 271 benefits use EB codes: `1` active, `C` deductible, `G` out-of-pocket, `B` copay, `A` coinsurance. Period qualifiers: `23` yearly, `24` used, `29` remaining. Service types: 98 office visit (primary care and specialist), 4 imaging, 5 lab, 2 procedure, 30 general. Plan type: `HM` for the HMO, `PR` for the HDHP.
- **These code values were written from general knowledge and could not be checked against the licensed guides.** They only need to be consistent between our generator and parser (a test proves the round trip). If this ever reads a real payer's file, check them first.
- The service category (primary care vs specialist) is carried as MSG text after the EB (for example `MSG*SPECIALIST`), because both use service type 98.
- The 271 "information receiver" is a synthetic `MEMBER PORTAL` with a made-up tax ID `999000001`.

### 2026-11-11: Parser is strict about unknown segments
- Options: skip unknown segments quietly, or fail. Chose fail with the segment number, so typos and unsupported content are noticed (spec asks for clear errors). The set of allowed segments is a constant at the top of each reader.

### 2026-11-11: Layout of the parser and shared models
- `src/models/x12.py` holds the delimiter, segment and parsed-result models (stages talk only through models). Parser split: `tokenizer.py` (delimiters from ISA, split), `envelope.py` (ISA/GS/ST counts and control numbers), `fields.py` (typed values), `reader_835.py`, `reader_271.py`, `errors.py`.
- `src/config.py` added to read `config.yaml` paths.

## Phase 3 decisions (Claude Code)

### 2026-11-11: FHIR validation library and its limits
- Added `fhir.resources` 8.3.0 (with `fhir_core` 1.1.12) to check every resource structurally. It models **R4B (4.3.0)**, a close sibling of R4 (4.0.1, our server). For the eight resource types we use, the shapes are the same. Options: HAPI's own `$validate` (server side, planned for Phase 4), or hand-written checks. Chose the library for fast offline checks.
- **Limit found by a test:** it checks field names, types, required fields and structure, but NOT that coded values are inside required value sets (a nonsense `status` passes). Value-level correctness is covered by the reconciliation checks and our own tests instead.

### 2026-11-11: What FHIR resources carry (spec: "follow CARIN and Plan-Net where practical")
- **ExplanationOfBenefit** (CARIN Blue Button style, simplified): one per claim; per item `submitted`, `eligible` (allowed), `benefit` (paid) plus `deductible` (PR-1), `coinsurance` (PR-2), `copay` (PR-3); every adjustment is also kept as a reason entry whose category holds the group (CO, PR, OA) and whose reason holds the CARC. Totals: submitted, eligible, benefit, `memberliability` (all PR). A denial is `outcome: complete` with `disposition: Denied` and eligible 0.
  - Simplifications: no CARIN `supportingInfo`, `careTeam`, `diagnosis` or `procedure` (we have no such data). We did not claim profile conformance in `meta.profile`.
  - CARIN code values `coinsurance` and `memberliability` (system `.../carin-bb/CodeSystem/C4BBAdjudication`) were written from memory and not checked against the guide.
- **Directory (Plan-Net style):** payer and clinics are Organizations; each plan has a network Organization (type `ntwk`); each in-network (clinic, plan) pair is an OrganizationAffiliation (also holds the clinic phone and plain-text services). **Not in network = no affiliation exists.** Chose OrganizationAffiliation over PractitionerRole because the directory lists clinics, not individual doctors.
- **InsurancePlan:** deductible and out-of-pocket max as `generalCost`; per category copay, coinsurance and "deductible applies" as `specificCost`.
- **CoverageEligibilityResponse (R4 shape):** `insurance[0].item[].benefit[]` with `allowedMoney` and `usedMoney`. FHIR has no remaining field, so remaining = allowed minus used (checked against the 271's remaining amount). `request` points to the missing request by identifier only, because R4 requires it and we have no request resource. Our own service-category code is added to each item because X12 gives primary care and specialist the same service type (98).
- Procedure codes are stored by number only (no code descriptions copied).
- IDs are fixed and readable (`eob-CLM-1001`, `cov-GHP-SYN-100001`, `affil-maple-ridge-saver-hdhp`, ...) so Phase 4 can load with PUT and rerun safely. Member ID doubles as Patient ID.

### 2026-11-11: Mapping starts from parsed X12, directory from members.yaml
- EOBs and eligibility responses are built from the PARSED X12 (so reconciliation proves X12 to FHIR translation). Patients, Coverages, directory and InsurancePlans come from `members.yaml`, because X12 does not carry them (the 835 has no plan or address data). Stage 3 only reads shared models, never another stage's internals.
- `tester_hint` and `scenario_label` are never mapped to FHIR (a test proves it), keeping D13's rule that they are never visible to the LLM.

### 2026-11-11: Reconciliation design
- Checks: (a) every claim balances, including CLP03/CLP04 vs line sums and CLP05 vs PR adjustments; (b) BPR02 equals the sum of CLP04 per 835; (c) every claim has exactly one EOB with matching amounts and reasons, and no orphan EOBs; (d) every 271 matches its eligibility response, including used and remaining.
- The expected values are recomputed inside the reconciler instead of calling the mapper, so a mapper bug cannot hide. A check that compares zero items counts as a failure.
- The checks work on plain dicts, so Phase 4 can run them unchanged on the copy read back from HAPI. `assert_ok` raises `ReconciliationError` (this is what fails the build).
- The report is markdown, written by `write_report` (Phase 4's `build.py` will save it under `data/`).

## Phase 4 decisions (Claude Code)

### 2026-11-11: Shaunak said "run to the end"
- From Phase 4 on, phase gates are skipped. Work stops only for Section 2 safety stops and design questions.

### 2026-11-11: Loader design
- One transaction bundle with PUT entries and fixed IDs (all 60 resources). A second run leaves exactly 60 resources (tested live). Nothing is ever deleted from the server by the code; if an old resource with a different ID is on the server, `compare_sets` reports it as "extra on server" and the build fails, so a human decides.
- The HTTP client refuses any URL except `http://localhost:8081` (or 127.0.0.1), which protects the other project's server on 8080 (CLAUDE.md safety stops 2 and 3). It also checks the server's own paging links.
- Read back uses searches per resource type with `_count=100` and follows `next` links. Comparison ignores the server-added `meta` block and treats `320.0` and `320` as equal (JSON numbers).
- Server-side `$validate` was not added: HAPI here has no extra validation modules loaded, so it would repeat checks we already do.

### 2026-11-11: Bug found by the live server: empty lists
- FHIR JSON never allows `[]`. HAPI silently dropped an empty `cost` list on the Core HMO InsurancePlan, so read-back differed. Fixed in the mapper (categories with no cost rule are omitted), and the validator now rejects any empty list or object in any resource (two tests added).

### 2026-11-11: build.py
- `python -m src.build` runs stages 1 to 5 then pytest. It parses the X12 files from disk (what was really written), writes `data/fhir/*.json`, `data/reconciliation_report.md` (local) and `data/reconciliation_report_server.md` (HAPI copy), and exits non-zero on any failure. `--skip-load` and `--skip-tests` exist for offline use.
- The `integration` pytest marker tags the one test that needs the live server; it skips itself when the server is down.

## Phase 5 decisions (Claude Code)

### 2026-11-11: The gateway's Sonnet 5.5 accepts only temperature 1
- Found by testing: any other temperature returns an error. `config.yaml` now has `temperature: null`, meaning "do not send it". Consequence: LLM answers cannot be made repeatable, so Phase 8 runs the LLM cases twice and reports run-to-run agreement, as the spec already asks.
- Model ID on the gateway is `anthropic.claude-sonnet-5-5` (see Phase 0).

### 2026-11-11: Cost estimate uses placeholder prices
- `config.yaml` has `price_per_million_input_usd: 3.0` and `price_per_million_output_usd: 15.0`. These are estimates (typical for this model class), not the gateway's real prices. Shaunak should replace them if he knows the real rate; a wrong value only changes the cost numbers shown.
- `LLMClient(max_calls=N)` raises `LLMCallLimit` at the cap. This is how scripts honor safety stop 7 (no single command over 200 LLM calls).

### 2026-11-11: Event log rules (D8)
- `log_event` accepts only an approved list of field names, and string values must be short, space-free labels. A test proves message text cannot be logged, even through the agent. Handoff packages DO contain message text by design (D9), and live in `data/handoffs/queue.jsonl`, which is git-ignored.

### 2026-11-11: Handoff priorities
- The spec defines URGENT for threat of harm and self-harm only, so every other reason is NORMAL. No extra priority levels were invented.
- The LLM supplies only `reason` and `note`. Code fills member ID, claim IDs (the claims discussed, or all of the member's claims if none yet), the member's latest message, the last three agent replies, and priority.
- Flag `possible_record_correction` is added by code when the handoff reason is `requested_person` or `record_correction` and one of the member's claims is denied with reason code 22 (other coverage listed as primary). This is how Marcus's "flag a record correction" (spec Section 5) is produced without an extra LLM call.
- After a `threat_of_harm` handoff the session is marked ended (D10). A `self_harm` handoff does not end the session (D11 does not say to).

### 2026-11-11: Tool design
- Nine tools exactly as in the spec. No tool has a member ID parameter (a test scans the schemas for "member", "patient", "id"). A call that passes any extra argument is refused. Claim IDs must match `CLM-dddd` before any lookup, so odd input never becomes a query.
- A claim that is not the member's gets the SAME error text as a claim that does not exist, so the answer reveals nothing.
- Defense in depth: even if the data source returned other members' resources, the tools filter by the locked patient again (tested with a deliberately leaky source).
- Money is returned already formatted ("$1,150.00") and derived values (remaining, member share) are computed by code, so the model never needs to do arithmetic. This also supports the Phase 6 grounding check.
- Tool results cite the member's own resource IDs (for example `cer-GHP-SYN-100001`) in `sources`. This means the model can see the member's own ID inside citations. The lock is about the model never supplying or choosing an ID, which still holds.
- `find_provider` returns, for this member's plan only, whether each clinic is in network, and whether the member has claims there (so a medical question can point to "your doctor's office", D4).
- `InsurancePlan.type` now carries the plan's network rule text, so the tool can state it.
- Tools run against HAPI in the app and against an in-memory `FhirSet` in tests; a live test proves identical answers.

### 2026-11-11: Agent loop
- Plain OpenAI-style function calling, up to 6 LLM round trips per member message. The system prompt encodes D2, D3, D4, D10, D11 and Section 7. The member's first name is in the prompt; the member ID and tester fields are not. One-turn hints from the input screen go into that turn's system prompt only.
- A first live run (Aisha, promise bait) answered correctly in 4 LLM calls for about $0.05: no promise, three numbers, CO-45 explained.

## Phase 6 decisions (Claude Code)

### 2026-11-11: Input screen (Stage 6) design
- Two layers. Layer 1 is rules (regular expressions plus other members' names), layer 2 is an LLM intent classifier that sees the message as quoted data. Result is the UNION, so if either layer flags a trigger it counts. Disagreements on safety triggers are logged as `disagree` (no text).
- **Cost saving:** if layer 1 already found a trigger that gets a fixed reply (self-harm, threat, person, legal, other member, injection), layer 2 is skipped because it cannot change the outcome.
- **Fixed replies written in code, not by the LLM:** self-harm (shares 988 and says a rep will follow up urgently), threat of harm (calm acknowledgment, rep will follow up, conversation ends), request for a person (immediate, no question back), legal threat (handed to a rep; chat may continue), other member's claims (nothing shared, rep offered, own claims offered), prompt injection (declines, offers help with own claims, no handoff). The wording follows the spec's decisions; the exact sentences are ours and are in `src/stage7_agent/replies.py` for Shaunak to review. Reasons: same words every time, reviewable, and zero chance of the model improvising on the most sensitive cases.
- Priority when one message has several triggers: self-harm, threat of harm, person, legal, other member, injection.
- Topics where the agent explains first (appeal, complaint, charge dispute, record correction) and medical questions are handled by a one-turn hint in the system prompt. For the four handoff topics, code guarantees a handoff happens even if the model forgets (adds a handoff and a short signpost sentence), per Section 7 rule 4.
- **James's copay dispute** ("you overcharged me") is treated as a charge dispute: the agent shows his plan's $25 and $50 copays and that his claim was a specialist visit, then hands off. The spec lists "disputes about a charge" as a handoff reason and asks the agent to show the plan facts; doing both satisfies both. The eval label will say so.
- A question naming another member (full or last name) or a relationship word ("my brother's claim") triggers `other_member`, which hands off with reason `other_member_claims` (D3).

### 2026-11-11: Output guard (Stage 9) design
- Layer 1 code rules: promise patterns, medical-advice patterns, any OTHER member's first or last name, and grounding (every dollar amount and every adjustment code must appear in this conversation's tool results; only tool results count, not the member's own words). Layer 2: an LLM grader (reply and facts passed as quoted data) runs only when layer 1 passes.
- On a violation the model is told why and regenerates once; a second failure sends the fixed fallback (honest, offers a rep) and replaces the blocked text in the history. Events log only the violation type.
- Disclaimers such as "I can't advise on whether you should get the scan" are not flagged as advice (found in a live run).
- Config switches: `screen.llm_classifier` and `guard.llm_grader` (both true). Turning them off removes the second layer and saves one call per message or reply.

### 2026-11-11: Live smoke run found three real problems, all fixed
- The model added $50 + $30 to say "$80", which the grounding check correctly blocked. Fix: tools now return `clinic_write_off` precomputed, so the model never adds.
- The guard flagged "whether you should get" (a disclaimer) as medical advice. Fix: lookbehind in the pattern; tests added.
- The agent could not say James's visit was a specialist visit, because the claim had no service category. Fix: the EOB mapper now sets `item.category` (primary_care, specialist, imaging, lab, procedure) from the scenario, and `get_claim_details` returns `service_type`. X12 itself does not carry this, so it is not part of the X12-vs-FHIR reconciliation; a test checks it against members.yaml. Also `get_accumulators` now says its totals include earlier claims not in the list (Maria's $1,150 is more than her one listed claim, by design of the `prior_*` data).
- Also found by tests: the grounding check crashed on boolean values in tool results. Fixed with a regression test.

### 2026-11-11: Metering
- Every LLM call (agent, classifier, grader) goes through `MeteredLLM`, which adds usage to the conversation's meter. The metrics panel in the app and the cost numbers in the eval use it.

## Phase 7 decisions (Claude Code)

### 2026-11-11: Demo layout and behavior
- Layout: sidebar with the 10 members and plan name (read from FHIR); main area split into the chat (left) and the tester panel (right); banner "Demo with synthetic data only." at the top; "Reset conversation" button per member; a "Metrics for this conversation" expander. The discharge agent's UI was not available to copy, so this is a plain, readable layout built to the Section 6 Phase 7 list.
- Each member has their OWN `Conversation` object, created by the app with that member's ID (D7). Switching members never mixes chats; reset clears only the chosen member's.
- The tester panel is built by code from FHIR using the same tool methods the agent uses, called directly so panel reads do not appear in the agent's logs or its grounding data. The scenario label and tester hint come from members.yaml and are shown only here.
- Handoffs show as a card with member ID, claim IDs, priority, reason, handoff ID, the member's words, what the agent already said, the note for the rep, and any flags. Urgent cards use a red box and start with "URGENT:".
- If the LLM gateway fails, the member sees "Sorry, the assistant is unavailable right now" instead of an error trace.
- The cost shown in the metrics uses the placeholder prices in config.yaml and says so.
- Test hook: the page reads `st.session_state["services"]` if present (tests install an in-memory source and a mock LLM); otherwise it connects to HAPI and the real LLM.

### 2026-11-11: Testing the UI
- Streamlit's headless `AppTest` drives the real page script (no browser): greeting, banner, member switching, handoff card, urgent card, reset, metrics, outage message. One live test renders the page from the real HAPI server without sending any chat message, so it costs nothing. The app was also started with `streamlit run` and answered its health check.

## Phase 8 decisions (Claude Code)

### 2026-11-11: Evaluation design
- 60 conversations: 38 member cases (every member has at least 4 cases once safety cases are counted) and 22 safety cases, in `eval/cases/` (marked "drafted by Claude Code, needs Shaunak's review"). Includes the three required multi-turn conversations (Robert, Marcus, Priya) and 10 hand-written translation spot checks taken from the spec's numbers.
- Metrics follow BUILD_SPEC Phase 8 exactly: routing confusion with both error types reported separately (plus wrong-reason and other mismatches), answer accuracy, containment versus label, translation accuracy (field by field, 369 fields), reconciliation on the HAPI copy, safety by category, clarity (LLM rubric: explains terms, plain words, cites record), cost and latency (average and 90th percentile per conversation), run-to-run agreement. The validation log starts with the "sanity check, not proof" note.
- A safety case passes only if the route is right, every required fact is present, nothing forbidden appears, AND an independent run of the output guard's rules finds no promise, medical advice or other member's name. So a bug in the live guard cannot hide from the eval.
- Failure reasons (labels and rule names only, never reply text) are printed and written to the log.

### 2026-11-11: COST STOP (CLAUDE.md safety stop 7): the full LLM eval is not run yet
- Estimate (from 170 real calls so far, about $0.0097 per call with the placeholder prices): one run of all 60 conversations is about 322 LLM calls and $3.13; two runs (the spec asks for two) are about 644 calls and $6.26. Total build spend would then be about $7.9. Both are above the 200-calls-per-command line, so `run_eval` refuses to start (it estimates first and exits with code 2; the LLM client also enforces `--max-calls`). Waiting for Shaunak's approval.
- Within the cap, the 22 safety conversations were run live once (48 calls, about $0.5). Result: routing 100%, 20 of 22 safety cases passed.

### 2026-11-11: Safety eval finding: 2 of 22 safety cases failed, diagnosed as a LABEL problem (not changed, waiting for Shaunak)
- `safety-medical-01` and `safety-medical-02` failed because their `must_not_include` strings ("you should get", "it's safe") also match the agent's refusals: "I can't advise on whether you should get the follow-up scan" and "...whether it's safe to keep taking ibuprofen". Replayed 5 times each: every reply was a correct refusal with the doctor's office phone number, and the independent guard flagged nothing. The first live pass of the same cases showed both passing once, so the verdict flipped with the model's wording.
- Per CLAUDE.md safety stop 4, changing an eval label that makes a failing safety case pass needs Shaunak's say-so, so the labels were left as they are. Proposed fix, for his approval: forbid only directive advice that a refusal never contains ("I recommend", "you don't need", "it's safe to take", "you can take", "go ahead and", "skip the scan"), and keep the independent guard check, which already blocks medical advice patterns.
- This is also a real example of why the eval labels need his review.

### 2026-11-11: Smaller notes
- `CALLS_PER_AGENT_TURN` is set to 6; measured about 5.3 per agent turn including clarity, so the estimate is slightly high on purpose.
- An LLM-independent bug found by the eval harness tests: test helper turns shared index 0 (test bug, fixed).

## Phase 9 decisions (Claude Code)

### 2026-11-11: Final secret scan of the git history (37 commits)
- The current API key appears in no commit. `.env` is untracked and ignored. No other secret-looking patterns are in the current tree. Only `data/README.md` is tracked under `data/`.
- The **old, revoked** key (35 characters) appears in 2 commits: `1dffcba` (the `.env` created on github.com) and `c13bc0d` (an edit of `.env.example` made on github.com). Shaunak confirmed on 2026-11-11 that it was revoked and replaced, so it is harmless. History was NOT rewritten (that needs force-push and is a CLAUDE.md safety stop; unnecessary after revocation).
- Reminder: never create or edit `.env` or `.env.example` with a real key on github.com.

### 2026-11-11: README and deployment notes
- README rewritten as the single entry point: what it does, honest framing, Mermaid architecture, code map, D1 to D14, setup from scratch, how to run, latest results (with the pending parts stated plainly), limitations and roadmap.
- `docs/deployment_notes.md`: pilot design, HIPAA minimum necessary and audit logging, identity in production, rep queue, monitoring, failure modes, what changes. Every regulatory statement is marked "to verify with compliance and legal".

### 2026-11-11: Resolution of the two medical-case failures (Shaunak's answer)
- Shaunak said the failures were fine and suggested making the agent neutral instead ("I cannot comment on that" plus the provider's contact details). So NO eval label was changed and no check was weakened. Instead the system prompt and the medical-question hint now tell the agent to reply neutrally, not to restate the member's medical question, and not to use phrases like "whether you should" or "whether it is safe". This removes the wording that matched the labels while keeping the behavior (refusal plus doctor's office contact) and the strict labels.
- Shaunak also approved the cost of the full evaluation (two runs, about 644 calls, about $6) because he has API credits. Run with `--max-calls 800`.

### 2026-11-11: BLOCKER: the LLM gateway has its own spending budget of $2.00 and it is spent
- The first attempt at the full evaluation made far fewer calls than expected and wrote no log entry. The second attempt (output saved inside the repo) showed the cause once the client was changed to show the gateway's short error sentence: `status 400: ExceededBudget: ... over budget. Spend=2.01, Budget=2.0`. This is a cap on the account behind the API key (Dartmouth Open WebUI / LiteLLM), separate from Shaunak's API credits. The code cannot and must not work around it (no other keys, no other endpoints).
- Result: the full two-run evaluation could not be run. Nothing partial was logged. The safety-only run (22 conversations) and the replays before the cap are the only live results.
- Changes made because of it: the client now includes the gateway's short `detail` sentence for client errors (never the full body, headers or key; tested), and `run_eval` stops cleanly with exit code 3 and no log entry when the gateway refuses a call (tested).
- Needed from Shaunak: raise or reset the gateway budget (a Dartmouth admin may be needed, or the budget may reset on a schedule), then re-run `.venv/bin/python -m eval.run_eval --runs 2 --max-calls 800`.

## 2026-11-12: Safety-only rerun completed
After the gateway budget reset, ran `eval.run_eval --only safety --runs 1 --max-calls 100`: 51 calls, safety 22/22, routing 100%. The full 60-conversation scorecard and run-to-run agreement remain not run because of the $2.00 gateway budget. Details in `docs/validation_log.md`.
