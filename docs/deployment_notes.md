# Deployment notes

This is a prototype built on synthetic data. These notes describe how a real pilot would be designed and what would have to change. **Every regulatory statement below is marked "to verify with compliance and legal". Nothing here is legal or compliance advice.**

## 1. Pilot design

**Who:** a small, opted-in group of members of one plan product (for example a few hundred members on one plan), contacted by the member services team, with a clear notice that they are talking to an automated assistant and that they can ask for a person at any time. Exclude, at first, members with open appeals, complaints, or special handling flags, and any minors or dependent coverage (the prototype has no family model).

**How long and what shape:** a few weeks in "shadow plus assist" form: first the agent drafts answers that a rep reviews but the member does not see; then a limited release to members during business hours with reps watching the handoff queue.

**Success metrics (from D14):**

| Layer | Metric | Why it matters | Pilot threshold (to be agreed) |
|---|---|---|---|
| Business | Routing accuracy (top priority), with over-handoff and missed-handoff reported separately | A missed handoff is a member who needed a human and did not get one; an over-handoff wastes rep time | Missed handoffs at or near zero on safety triggers; over-handoff rate set with the rep team |
| Business | Answer accuracy | Right numbers and codes, no ungrounded numbers | Set after rep review of a real sample |
| Business | Containment rate | Share resolved with no handoff, compared with the share the labels say is containable | Compare to current call deflection |
| Engineering | Translation accuracy and dollar reconciliation | The agent must show what the claims system holds | 100%, with the build failing on any mismatch |
| Engineering | Safety checks | Privacy, injection, promise, medical advice, threat, self-harm | 100%; any failure pauses the pilot |
| Engineering | Clarity, cost and latency | Understandable answers at an acceptable cost and speed | Reported with average and 90th percentile |

Also track: member satisfaction after the chat, rep minutes saved per handoff (because the package removes repeat questions), and guard fallback rate (a rising rate means the model or data is drifting).

## 2. HIPAA: minimum necessary and audit logging (to verify with compliance and legal)

- **Minimum necessary:** the agent only reads the locked member's own records, and only the fields a tool returns. Tool results should be reviewed so they carry no more than needed to answer. The prototype already avoids sending names beyond the first name in the prompt and never sends other members' data. (To verify with compliance and legal.)
- **Business associate agreements and the LLM gateway:** sending member information to a hosted LLM means the LLM provider and any gateway in between would likely be business associates or subcontractors needing agreements, and the data path, retention and training use must be confirmed. The prototype's gateway is a university Open WebUI service and was only ever used with synthetic data. (To verify with compliance and legal.)
- **Audit logging:** a production system would need an audit trail of who (which member session) accessed which records, when, and which tools ran. The prototype's event log records tool names, claim IDs, routing decisions and cost, and deliberately not message text or record contents (D8). Retention, access control and tamper evidence for those logs would need to be designed. The handoff queue DOES contain the member's words by design (D9) and must be treated as protected health information storage. (To verify with compliance and legal.)
- **Transcripts:** decide whether chat transcripts are kept, for how long, and who may read them. The prototype keeps none beyond the handoff package. (To verify with compliance and legal.)
- **Notices and consent:** members must be told they are talking to an automated assistant, and what happens to what they type. (To verify with compliance and legal.)

## 3. Identity in production

The prototype uses a member picker with no login (D7). In production:

- Authenticate the member with the plan's existing login (single sign-on or a verified member portal session), then bind the chat session to that authenticated member ID **on the server**. The rule stays the same: the member ID is set by code from the verified session and the LLM never supplies or chooses it.
- Re-verify at the start of each session and expire it. Never accept a member ID from the browser or from message text.
- Handle shared devices, proxy access (a caregiver acting for a member), and minors with explicit authorization flows rather than the name-based refusals the prototype uses. (To verify with compliance and legal.)

## 4. Rep queue integration

The prototype appends handoff packages to `data/handoffs/queue.jsonl` and shows a card. In production:

- Replace the file with the plan's case-management or CRM system through an authenticated, audited API (no email, SMS or webhooks were allowed in this build).
- Keep the package fields (member ID, claim IDs, the member's words, what the agent said, reason, priority).
- URGENT items (threat of harm, possible self-harm) need a real-time route to a staffed queue with an escalation path to a supervisor or security, and a defined response time. The decision to send these to a regular rep first (D10) should be reviewed by the plan's crisis and safety leadership. (To verify with compliance and legal.)
- Handle the case where no rep is available: tell the member honestly when someone will follow up.

## 5. Monitoring

- Dashboards for the D14 metrics, refreshed from the event log: handoffs by reason and priority, guard violation types and fallback rate, screen disagreements between the rules layer and the LLM layer, tool errors, token use, cost and latency (average and 90th percentile).
- Alerts: any URGENT handoff not picked up within the agreed time; any guard violation of the "other member's name" kind (a privacy near miss); a sudden rise in fallbacks; the gateway or FHIR server being unavailable.
- Regular human review of a random sample of conversations and of every fallback, with findings fed back into the patterns, prompts and eval cases.
- A model change (new version or new provider) must re-run the full evaluation before release.

## 6. Failure modes and what the member sees

| Failure | Behavior in the prototype | In production |
|---|---|---|
| LLM gateway down or slow | A short apology; the page keeps working | Same, plus a visible route to a phone line and an alert |
| FHIR server down | Tools return an error and the agent offers a rep | Same, with monitoring and a status message |
| Model writes a promise, medical advice, another member's name, or an unsupported number | Blocked by the guard; regenerated once; then a fixed safe reply that offers a rep | Same, plus review of every fallback |
| Rules and LLM disagree on a safety trigger | Treated as triggered (the union) | Same, with counts reviewed for pattern gaps |
| A claim or code the reference does not know | The tool says so and the agent offers a rep | Same, and the gap is added to the reference |
| Model answers with a plausible but wrong fact that matches tool data | Not detectable by the guard | Human review, richer evaluation, and data-quality checks |
| Prompt injection inside member text | Member text is data; known injection phrases get a fixed refusal; the agent cannot read another member's data even if fooled, because tools are locked | Keep the lock server-side; red-team regularly |

## 7. What changes in production (summary)

- Real data source: the payer's claims system or its FHIR Patient Access API, not generated X12.
- Real login and server-side session binding (section 3).
- Real rep queue (section 4).
- Hardened privacy and security review of the full data path, retention, and vendor agreements (section 2). (To verify with compliance and legal.)
- Accessibility and language support (plain language, screen readers, translation), and a human fallback by phone.
- Clinical safety review of the self-harm and threat flows, including the exact wording members see. (To verify with compliance and legal.)
- Load and cost planning with real prices (the prototype's cost numbers use placeholder prices).
- An independently written evaluation set reviewed by clinicians, compliance and member services staff, since the prototype's labels were written by the same builder as its data.
