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
- **Not verified against the official list.** Network access is limited to the allowed systems, so the official CARC list could not be consulted. Shaunak should confirm 22 and 242 on the public code list. Explanations are our own words, codes by number only (CLAUDE.md rule 8).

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
- The spec lists Hanover as "primary care and specialists", yet Maria has labs and Daniel a procedure billed there. Kept both as the spec says. `find_provider("lab")` will therefore point to Riverbend. Shaunak may want to widen Hanover's service list; this changes what members see, so it is left for him.
