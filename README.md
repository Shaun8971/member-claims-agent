# member-claims-agent

A chat agent for a fictional health plan (Granite Health Plan) that explains a member's claims, denials, and plan status from their own records, and hands off to a human rep when a human is responsible. **Demo with synthetic data only.**

> Full README (architecture diagram, code map, results) is written in Phase 9. See `BUILD_SPEC.md` for the plan.

## Code map

| Folder | Stage | Purpose |
|---|---|---|
| `scenarios/` | input | `members.yaml`, the single source of truth (all synthetic) |
| `reference/` | 8 | Plain-language code explanations and glossary |
| `src/stage1_generate/` | 1 | Turns `members.yaml` into X12 835 and 271 files in `data/x12/` |
| `src/stage2_parse/` | 2 | Reads X12 text into clean Python models (delimiters come from ISA) |
| `src/stage3_map/` | 3 | Turns parsed X12 and the directory into FHIR R4 resources (one module per resource type) |
| `src/stage4_reconcile/` | 4 | Checks claims balance and X12 amounts equal FHIR amounts; any mismatch fails |
| `src/stage5_load/` | 5 | Writes FHIR to the payer HAPI server (PUT, fixed IDs), reads it back, compares |
| `src/build.py` | 1 to 5 | One command: stages 1 to 5, then tests |
| `src/llm/` | shared | The only code that calls the LLM (mock mode, usage and cost logging) |
| `src/stage6_screen/` | 6 | Input safety screen: rules first, LLM classifier second |
| `src/stage7_agent/` | 7 | System prompt and the conversation loop |
| `src/stage8_tools/` | 8 | The agent's nine tools, all locked to one member |
| `src/stage9_guard/` | 9 | Output guard: promises, medical advice, other members' names, grounded numbers |
| `src/handoff/` | 7, 8 | Handoff package builder and local queue |
| `src/observability/` | shared | Event log (identifiers and numbers only, never text) |
| `app/` | demo | Streamlit demo: member list, chat, tester panel, handoff cards, metrics |
| `src/models/` | shared | Pydantic models every stage uses, plus scenario validation |
| `tests/` | all | pytest, mirrors `src/` |
| others | 1 to 9 | Added in later phases; see `BUILD_SPEC.md` Section 4 |

## Setup from scratch

Run these from the repo root, in order.

```bash
python3.13 -m venv .venv                      # create an isolated Python environment
.venv/bin/pip install --upgrade pip           # update the installer inside it
.venv/bin/pip install -r requirements.txt     # install pinned dependencies
cp .env.example .env                          # create your private settings file (git-ignored)
# edit .env: fill in LLM_GATEWAY_URL, LLM_API_KEY, LLM_MODEL
docker start hapi-payer                       # start the payer FHIR server on port 8081
curl http://localhost:8081/fhir/metadata      # confirm it answers with fhirVersion 4.0.1
```

```bash
git init -b main                              # start version control
# On github.com, create an empty PRIVATE repo named member-claims-agent (no README)
git remote add origin <repo-url>              # point this folder at that GitHub repo
git push -u origin main                       # upload the first commit
```

```bash
.venv/bin/python -m pytest -q                 # run all tests (offline, no LLM calls)
```

```bash
.venv/bin/python -m src.stage1_generate.run   # write the synthetic X12 835 and 271 files into data/x12/
```

```bash
.venv/bin/python -m src.build                 # stages 1 to 5 (needs hapi-payer running), then all tests
```

```bash
.venv/bin/streamlit run app/streamlit_app.py  # the demo (needs hapi-payer running and data loaded by src.build)
```
