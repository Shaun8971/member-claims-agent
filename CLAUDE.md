# CLAUDE.md: Standing rules for this repo

You are building `member-claims-agent`, a portfolio project for Shaunak, who is learning AI deployment in healthcare. A health plan member chats with an agent that explains their claims, denials, and plan status from their own records, and hands off to a human rep when a human is responsible. The full plan is in `BUILD_SPEC.md`. These rules apply at all times.

## 1. Who decides what

**Shaunak made every design decision.** They are written in `BUILD_SPEC.md` Section 2. Do not change them, reinterpret them, or "improve" them.

- **Design questions are Shaunak's.** If you hit a choice that is not covered by the spec AND changes what a member sees, what the agent may say, who gets a handoff, what data exists, or what is measured, STOP, explain the choice in plain words with 2 or 3 options and their trade-offs, and wait for his answer.
- **Implementation details are yours.** Library choice, function names, file layout inside a folder, test structure, refactors: decide, log it in `docs/decisions.md` (date, decision, options, reason), and keep going.
- **Phase gates.** At the end of every phase, print a phase summary (what was built, files touched, test results, commit message, anything Shaunak should look at) and WAIT for him to say "continue." If he says "run to the end," stop only for Section 2 safety stops and design questions from then on.
- **Debugging.** Fix errors yourself first. Try at least three distinct fixes before asking. If you still need help, explain the error in plain words, what you tried, and the one question you need answered.

## 2. Safety stops: STOP AND ASK, then wait for Shaunak's reply

Stop, explain the risk in two or three plain sentences, propose options, and do not continue that part until he replies, if any of these come up:

1. **Real personal data.** Anything that is or might be a real person's health, insurance, or financial information. This project uses synthetic data only.
2. **External systems.** Allowed network calls are only: the LLM gateway in `.env`, the HAPI FHIR server at `http://localhost:8081/fhir`, PyPI for installing packages into `.venv`, and GitHub for creating and pushing to this project's own repo. Nothing may send email, SMS, webhooks, or calls. Never change the GitHub repo's visibility to public; that is Shaunak's action.
3. **Other Docker containers.** You may run `docker start hapi-payer`, `docker ps`, and `docker logs hapi-payer`. Never stop, remove, or modify any other container, especially `hapi` on port 8080, which belongs to another project. Never run `docker rm`, `docker system prune`, or delete volumes.
4. **Weakening a safety rule.** Changing or relaxing anything in `BUILD_SPEC.md` Section 7 (member lock, no promises, no medical advice, handoff rules, threat and self-harm handling, output guard), or changing a test or eval threshold just to make it pass.
5. **Secrets.** Anything that looks like an API key or token would end up in a committed file, a log, or printed output.
6. **Destructive or system-level actions.** Installing anything outside `.venv` (brew, sudo, global pip or npm), deleting files outside this repo, `git push --force`, or rewriting Git history.
7. **Cost.** A single command would make more than 200 LLM calls, or you estimate total build LLM spend will pass USD 10.
8. **Licensing.** You are unsure whether something may go in a public repo. X12 implementation guides and official code-list descriptions are licensed: never copy their text. Write our own plain-language explanations and reference codes by number only.

## 3. Comments: maximum explanation

Shaunak must be able to understand every file from the comments alone, months from now, without this chat. Write for a smart reader who is new to software engineering, X12, and FHIR.

- **Every module** starts with a docstring containing:
  - one plain sentence on what the file does
  - where it sits in the pipeline, using the stage numbers in `BUILD_SPEC.md` Section 3 (for example, "Stage 2 of 9: X12 parser")
  - what goes in and what comes out
  - which other files it talks to
  - a **table of contents** listing the numbered sections in the file
- **Every function and class** has a docstring: what it does, why it exists, each argument, the return value, and a small input and output example where helpful.
- **Inline comments** on every non-obvious line, especially X12 segments and element positions (for example, "CLP04 is the 4th element of the CLP segment: the amount the payer actually paid"), FHIR paths (for example, "`ExplanationOfBenefit.item.adjudication` holds the per-line money breakdown"), money math, regular expressions, and all safety logic. Explain WHY, not only WHAT.
- **Every new library** gets a comment at its first import explaining what it is for.
- **Every config value** has a comment saying what it controls and what happens if you change it.
- **Every test** has a one-line comment naming the real-world situation it represents (for example, "member asks about another member's claim").
- Explain jargon the first time it appears in each file (for example, "CARC = Claim Adjustment Reason Code, the standard code explaining why money was adjusted").
- Plain language throughout. Do not use em dashes in comments, docs, or UI text.

## 4. Partitions: clear structure everywhere

- **One pipeline stage per folder** (see `BUILD_SPEC.md` Section 4). One responsibility per module. No module reaches into another stage's internals; stages talk only through the models in `src/models/`.
- **Inside every file**, group code into numbered sections with a banner, matching the table of contents in the module docstring:

```python
# =============================================================================
# SECTION 2: Read CLP segments (one CLP = one claim in the payment report)
# =============================================================================
```

- Keep each function short enough to explain in one sentence. If it needs two sentences, split it.
- `README.md` has a **Code map** table: every folder, its stage number, and a one-line purpose.

## 5. Engineering habits

- Python 3.13 in `.venv`. Pin exact versions in `requirements.txt`. If a package does not support 3.13, use the newest version that does and log it.
- Always run tools through `.venv/bin/python` and `.venv/bin/pip`.
- Git from the start: `.gitignore` and `.env.example` first. Never commit `.env`. Commit after each working step with a clear message (for example, `feat(x12): parse CAS adjustment segments`). Push at the end of each phase. Before every push, check `git status` and scan staged files for anything resembling a secret.
- Deterministic logic in plain Python. The LLM is used only to explain, phrase, and classify intent.
- All LLM calls go through `src/llm/client.py`, which reads gateway settings from `.env`, the model from `config.yaml`, and logs tokens, latency, and estimated cost. Every LLM-dependent component has a mock mode so unit tests run offline at zero cost.
- If you are unsure how a library, FHIR profile, or X12 element works, check documentation or inspect real output instead of guessing, and note it in `docs/decisions.md`.

## 6. Definition of done for any step

The code runs, its tests pass, comments and section banners meet Sections 3 and 4, the relevant doc is updated, and the work is committed.
