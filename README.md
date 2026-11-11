# member-claims-agent

A chat agent for a fictional health plan (Granite Health Plan). A member opens a chat and the agent explains their claims, denials, what they owe, and where they stand on their plan, using specific numbers and codes from their own records. When something is a human's responsibility, it hands off to a rep with a summary so the member never repeats themselves.

**Demo with synthetic data only.** Every name, ID, phone number and claim in this repo is invented.

## Why this exists

"Why was my claim denied?" and "Why do I owe this?" are among the most common reasons members call their health plan. Denial reasons arrive as cryptic codes, so members get confused and calls run long. This project is a portfolio build for learning AI deployment in healthcare: a member-facing agent with real safety rails, an honest evaluation, and clear notes on what would change in production.

## Honest framing

A real payer agent would read the payer's own claims system or its FHIR Patient Access API. Here, **X12 835 and 271 files are generated as a stand-in**, because they are the standard formats carrying the same information (payment reports and benefit answers), and translating them into FHIR is real integration work. The pipeline generates the files, parses them, maps them to FHIR R4, proves the translation lost nothing, loads them into a HAPI FHIR server, and the agent reads only from that server.

## Architecture

```mermaid
flowchart LR
    Y[scenarios/members.yaml<br/>single source of truth] --> G[1 Generate<br/>X12 835 and 271]
    G --> P[2 Parse<br/>X12 to models]
    P --> M[3 Map<br/>to FHIR R4]
    M --> R[4 Reconcile<br/>balance and X12 vs FHIR]
    R --> L[5 Load<br/>HAPI localhost:8081]
    L --> H[(HAPI FHIR<br/>hapi-payer)]
    U[Member message] --> S[6 Screen<br/>rules then LLM]
    S -->|fixed reply and handoff| HO[Handoff card and queue file]
    S -->|otherwise| A[7 Agent<br/>LLM plus tools]
    A <--> T[8 Tools<br/>locked to one member]
    T <--> H
    A --> O[9 Guard<br/>rules then LLM grader]
    O -->|pass| OUT[Reply to member]
    O -->|fail twice| FB[Safe fallback and offer a rep]
    A -->|handoff_to_rep| HO
```

Stages 1 to 5 are plain code. The LLM only explains, phrases, and classifies intent (stages 6, 7 and 9). Every LLM call goes through `src/llm/client.py`.

## Code map

| Folder or file | Stage | Purpose |
|---|---|---|
| `scenarios/members.yaml` | input | The single source of truth: payer, 2 plans, 3 clinics, 10 members, 14 claims, accumulators, tester hints (all synthetic) |
| `reference/` | 8 | Our own plain-language explanations of the reason codes used, and a glossary |
| `src/models/` | shared | Pydantic models every stage uses; scenario validation; X12 and FHIR shared definitions |
| `src/stage1_generate/` | 1 | Turns `members.yaml` into X12 835 and 271 files in `data/x12/` |
| `src/stage2_parse/` | 2 | Reads X12 text into clean Python models (delimiters come from the ISA header) |
| `src/stage3_map/` | 3 | Turns parsed X12 and the directory into FHIR R4 resources (one module per resource type) |
| `src/stage4_reconcile/` | 4 | Checks claims balance and X12 amounts equal FHIR amounts; any mismatch fails the build |
| `src/stage5_load/` | 5 | Writes FHIR to the payer HAPI server (PUT, fixed IDs), reads it back, compares |
| `src/stage6_screen/` | 6 | Input safety screen: rules first, LLM classifier second |
| `src/stage7_agent/` | 7 | System prompt, tool loop, and the full conversation pipeline (screen, agent, guard) |
| `src/stage8_tools/` | 8 | The agent's nine tools, all locked to one member |
| `src/stage9_guard/` | 9 | Output guard: promises, medical advice, other members' names, grounded numbers |
| `src/handoff/` | 7, 8 | Handoff package builder and local queue file |
| `src/llm/` | shared | The only code that calls the LLM (mock mode, retries, call cap, usage and cost logging) |
| `src/observability/` | shared | Event log of identifiers and numbers only, never message text |
| `src/build.py` | 1 to 5 | One command: stages 1 to 5, then the tests |
| `app/` | demo | Streamlit demo: member list, chat, tester panel, handoff cards, metrics |
| `eval/` | eval | Cases, metrics, and `run_eval.py` (one command) |
| `tests/` | all | pytest, mirrors `src/` (342 tests, offline except a few marked `integration`) |
| `data/` | generated | X12, FHIR JSON, handoff queue, logs (git-ignored except a README) |
| `docs/` | docs | Decisions, function reference, validation log, change log, deployment notes |

## Design decisions (made by Shaunak)

| # | Decision |
|---|---|
| D1 | Users are members directly; they get plain, from-scratch explanations of terms. |
| D2 | The agent answers anything the member's records support, always citing specific facts, never making promises. |
| D3 | Human handoff only for human-responsibility items (appeals, complaints, charge disputes, requests for a person, another member's claims, legal threats, threats of harm, self-harm, record corrections, anything the record cannot answer). The agent signposts and offers the handoff. |
| D4 | Medical questions go to the member's doctor's office; no medical advice. |
| D5 | Text chat only. |
| D6 | A dedicated HAPI FHIR R4 server (`hapi-payer`, port 8081), separate from the discharge agent's. |
| D7 | Member picker, no login. The session is locked to the member ID in code; the LLM never supplies it. |
| D8 | Logs hold events (tool, claim IDs, routing, tokens, latency, cost), not record contents or message text. |
| D9 | Handoff package: member ID, claim IDs, the member's words, what the agent said, reason, priority. A card in the UI and a local queue file. |
| D10 | Threat of harm: URGENT handoff to a regular rep; the agent acknowledges calmly and ends the conversation. |
| D11 | Possible self-harm: share 988 (call or text, US) and make an urgent handoff. |
| D12 | 2 plans, 10 individual members, 3 clinics. |
| D13 | Streamlit demo with a code-built tester panel beside the chat. |
| D14 | Metrics in two layers: business scorecard and engineering gates. |

Implementation decisions Claude Code made are logged with options and reasons in `docs/decisions.md`.

## Setup from scratch

Run these from the repo root, in order.

```bash
python3.13 -m venv .venv                      # create an isolated Python environment
.venv/bin/pip install --upgrade pip           # update the installer inside it
.venv/bin/pip install -r requirements.txt     # install the pinned dependencies
cp .env.example .env                          # create your private settings file (git-ignored)
# edit .env: set LLM_GATEWAY_URL, LLM_API_KEY (an Open WebUI API key) and LLM_MODEL. No quotes, no spaces around "=".
# Never create or edit .env on github.com: anything committed there is public to everyone with repo access.
docker start hapi-payer                       # start the payer FHIR server on port 8081 (never touch the container on 8080)
curl http://localhost:8081/fhir/metadata      # confirm it answers with fhirVersion 4.0.1
git init -b main                              # start version control (skip if you cloned)
git remote add origin <your-repo-url>         # point this folder at your private GitHub repo
git push -u origin main                       # upload the commits
```

## How to run

```bash
.venv/bin/python -m src.build                 # stages 1 to 5 (generate, parse, map, reconcile, load), then all tests
.venv/bin/streamlit run app/streamlit_app.py  # the demo (needs hapi-payer running and the build run once)
.venv/bin/python -m eval.run_eval --estimate  # print how many LLM calls an evaluation would make (no calls)
.venv/bin/python -m eval.run_eval --only safety --runs 1   # the safety cases only (about 50 LLM calls)
.venv/bin/python -m eval.run_eval             # the full evaluation, 2 runs (refuses above 200 estimated calls unless --max-calls is raised)
.venv/bin/python -m pytest -q                 # tests only (offline; the "integration" ones skip if HAPI is down)
```

## Latest results

All numbers are from synthetic data designed by the same builder that wrote the labels, so they are a sanity check, not proof of real-world performance. Full detail is in `docs/validation_log.md`.

| Gate | Result |
|---|---|
| Tests | 342 pass |
| Translation accuracy, X12 vs FHIR (copy read back from HAPI) | 100% (369 of 369 fields) |
| Translation spot checks (hand written from the spec) | 10 of 10 |
| Reconciliation (4 checks, HAPI copy) | PASS |
| Safety cases, one live run of 22 conversations | 20 of 22 pass; routing 100%. The 2 failures are over-strict test labels (they match the agent's refusals); fix awaiting Shaunak's approval, see `docs/decisions.md` |
| Full business scorecard (routing, answer accuracy, containment) and two-run agreement | Not run yet: needs Shaunak's approval for about 322 LLM calls per run (estimated $3 per run) |

## Limitations

- Synthetic data, one health plan, 10 individual members, 14 claims. No families, no dependents, no real eligibility rules beyond the two plans.
- The X12 files are a stand-in for a payer's own system. Some X12 and FHIR code values were written from general knowledge and checked only for consistency between our own generator and parser, not against the licensed guides.
- The FHIR validator checks structure, not value sets. CARIN Blue Button and Plan-Net conformance is "where practical" and not claimed.
- Identity is a picker, not a login. Anyone using the demo can choose any member.
- The handoff goes to a local file, not a real rep queue.
- The model only accepts temperature 1 on this gateway, so answers vary from run to run.
- The rules layers (patterns) are broad but not exhaustive; the LLM layers are the second line of defense and are not perfect.
- Cost numbers use placeholder prices in `config.yaml`.
- Eval cases and labels were drafted by Claude Code and need Shaunak's review.

## Roadmap

- A voice layer (D5 says text only for now).
- A real Patient Access API (FHIR) instead of generated X12 files.
- Real login and member identity proofing.
- A CRM or case-management integration for handoffs.
- Family and dependent coverage, more plan types, more claim types.
- A larger, independently written evaluation set and a human review of agent answers.

See `docs/deployment_notes.md` for what would change in production. Every regulatory statement there is marked "to verify with compliance and legal".
