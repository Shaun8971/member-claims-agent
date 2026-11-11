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
