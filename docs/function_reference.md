# Function reference

## Component tracker

| Component | Stage | File | Status | Tests | Notes |
|---|---|---|---|---|---|
| Scenario models | 1 (input) | src/models/scenario.py | Done | tests/models/test_scenario.py | Pydantic shapes, exact money, per-line balance |
| Scenario cross-checks | 1 (input) | src/models/scenario_checks.py | Done | tests/models/test_scenario.py | Network, cost-sharing replay, accumulators, synthetic guards |
| Scenario loader | 1 (input) | src/models/scenario_loader.py | Done | tests/models/test_scenario.py | `load_scenario()`, `build_scenario(dict)` |
| Reference models | 8 (tools) | src/models/reference.py | Done | tests/models/test_reference.py | `load_adjustment_reference()`, `load_glossary()`, `Glossary.find()` |
| X12 shared models | 1 and 2 | src/models/x12.py | Done | tests/stage2_parse/test_parse.py | Delimiters, Segment, parsed 835 and 271 shapes |
| X12 writer | 1 | src/stage1_generate/x12_writer.py | Done | tests/stage1_generate/test_generate.py | `build_segment`, `build_interchange` (computes SE, GE, IEA) |
| 835 generator | 1 | src/stage1_generate/gen_835.py | Done | tests/stage1_generate/test_generate.py | `generate_835_files`, `group_into_payments` |
| 271 generator | 1 | src/stage1_generate/gen_271.py | Done | tests/stage1_generate/test_generate.py | `generate_271_files` |
| Generator entry point | 1 | src/stage1_generate/run.py | Done | tests/stage1_generate/test_generate.py | `generate_x12`, `write_x12_files` |
| Tokenizer | 2 | src/stage2_parse/tokenizer.py | Done | tests/stage2_parse/test_parse.py | `read_delimiters`, `tokenize` |
| Envelope check | 2 | src/stage2_parse/envelope.py | Done | tests/stage2_parse/test_parse.py | `split_transactions` |
| 835 reader | 2 | src/stage2_parse/reader_835.py | Done | tests/stage2_parse/test_parse.py | `parse_835` |
| 271 reader | 2 | src/stage2_parse/reader_271.py | Done | tests/stage2_parse/test_parse.py | `parse_271` |
| Config loader | shared | src/config.py | Done | used by generator tests | `load_config`, `data_dir` |
| FHIR constants and IDs | 3, 4, 5, 8 | src/models/fhir_codes.py | Done | tests/stage3_map/test_map.py | Code systems, adjudication categories, fixed ID functions |
| FhirSet | 3, 4, 5 | src/models/fhir_set.py | Done | tests/stage4_reconcile/test_reconcile.py | `of_type`, `get` |
| Organization mapper | 3 | src/stage3_map/organization.py | Done | tests/stage3_map/test_map.py | Payer, clinics, plan networks |
| Location mapper | 3 | src/stage3_map/location.py | Done | tests/stage3_map/test_map.py | One per clinic |
| Affiliation mapper | 3 | src/stage3_map/affiliation.py | Done | tests/stage3_map/test_map.py | Network membership, phone, services |
| InsurancePlan mapper | 3 | src/stage3_map/insurance_plan.py | Done | tests/stage3_map/test_map.py | Plan costs |
| Patient mapper | 3 | src/stage3_map/patient.py | Done | tests/stage3_map/test_map.py | |
| Coverage mapper | 3 | src/stage3_map/coverage.py | Done | tests/stage3_map/test_map.py | |
| EOB mapper | 3 | src/stage3_map/eob.py | Done | tests/stage3_map/test_map.py | `map_eobs`; raises MappingError |
| Eligibility mapper | 3 | src/stage3_map/eligibility.py | Done | tests/stage3_map/test_map.py | `map_eligibility` |
| FHIR validator | 3 | src/stage3_map/validate.py | Done | tests/stage3_map/test_map.py | `validate_resources` |
| Mapper entry point | 3 | src/stage3_map/mapper.py | Done | tests/stage3_map/test_map.py | `map_to_fhir`, `dangling_references` |
| X12 checks | 4 | src/stage4_reconcile/x12_checks.py | Done | tests/stage4_reconcile/test_reconcile.py | Checks a and b |
| FHIR checks | 4 | src/stage4_reconcile/fhir_checks.py | Done | tests/stage4_reconcile/test_reconcile.py | Checks c and d |
| Report | 4 | src/stage4_reconcile/report.py | Done | tests/stage4_reconcile/test_reconcile.py | `write_report`, `assert_ok` |
| Reconcile entry point | 4 | src/stage4_reconcile/reconcile.py | Done | tests/stage4_reconcile/test_reconcile.py | `reconcile` |
| HAPI client | 5 | src/stage5_load/client.py | Done | tests/stage5_load/test_loader.py | `HapiClient`, `check_allowed_url` (only localhost:8081) |
| Loader | 5 | src/stage5_load/loader.py | Done | tests/stage5_load/test_loader.py | `load_fhir`, `read_back`, `compare_sets` |
| Build command | 1 to 5 | src/build.py | Done | run itself | `python -m src.build [--skip-load] [--skip-tests]` |
| LLM client | shared | src/llm/client.py | Done | tests/llm/test_client.py | `LLMClient`, `MockLLM`, `get_llm`; only place that calls the LLM |
| Event log | shared | src/observability/events.py | Done | tests/observability/test_events.py | `log_event` (no text allowed), `read_events` |
| Handoff models | 7, 8 | src/models/handoff.py | Done | tests/handoff/test_handoff.py | Reasons, labels, package, card |
| Handoff builder | 7, 8 | src/handoff/builder.py | Done | tests/handoff/test_handoff.py | `create_handoff`, queue file |
| Tool sources | 8 | src/stage8_tools/source.py | Done | tests/stage8_tools/ | `HapiSource`, `InMemorySource` |
| Tool schemas | 8 | src/stage8_tools/schemas.py | Done | tests/stage8_tools/test_tools.py | No member parameter anywhere |
| Tools | 8 | src/stage8_tools/tools.py | Done | tests/stage8_tools/ | `MemberTools`, nine tools, member lock |
| System prompt | 7 | src/stage7_agent/prompt.py | Done | tests/stage7_agent/test_session.py | `build_system_prompt` |
| Agent loop | 7 | src/stage7_agent/session.py | Done | tests/stage7_agent/test_session.py | `AgentSession.respond`, `make_handoff` |
| Screen patterns | 6 | src/stage6_screen/patterns.py | Done | tests/stage6_screen/test_screen.py | One list per trigger |
| Screen rules | 6 | src/stage6_screen/rules.py | Done | tests/stage6_screen/test_screen.py | `scan_rules`, `other_member_named` |
| Screen classifier | 6 | src/stage6_screen/classifier.py | Done | tests/stage6_screen/test_screen.py | `classify_intents` (LLM, layer 2) |
| Screen entry point | 6 | src/stage6_screen/screen.py | Done | tests/stage6_screen/test_screen.py | `screen_message` (union of layers) |
| Guard patterns | 9 | src/stage9_guard/patterns.py | Done | tests/stage9_guard/test_guard.py | Promise and medical advice |
| Guard rules | 9 | src/stage9_guard/rules.py | Done | tests/stage9_guard/test_guard.py | `check_reply` (4 checks) |
| Guard grader | 9 | src/stage9_guard/grader.py | Done | tests/stage9_guard/test_guard.py | `grade_reply` (LLM, layer 2) |
| Fixed replies | 6, 9 | src/stage7_agent/replies.py | Done | tests/stage7_agent/test_conversation.py | Canned texts and agent hints |
| Conversation | 6 to 9 | src/stage7_agent/conversation.py | Done | tests/stage7_agent/test_conversation.py | `Conversation.send`, routing, guard loop |
| Tester panel data | demo | app/panel.py | Done | tests/app/test_app.py | `list_members`, `build_panel` |
| Streamlit demo | demo | app/streamlit_app.py | Done | tests/app/test_app.py | Run: `.venv/bin/streamlit run app/streamlit_app.py` |
| Eval cases | 8 | eval/case_models.py, eval/cases/*.yaml | Done | tests/eval/test_eval.py | 60 conversations, 10 translation spot checks (for Shaunak's review) |
| Fact matching | 8 | eval/matching.py | Done | tests/eval/test_eval.py | Dollar, code and text matching |
| Translation check | 8 | eval/translation.py | Done | tests/eval/test_eval.py | `field_accuracy`, `run_spot_checks` |
| Clarity grader | 8 | eval/clarity.py | Done | tests/eval/test_eval.py | LLM rubric |
| Eval runner | 8 | eval/runner.py | Done | tests/eval/test_eval.py | `run_case`, `estimate_calls` |
| Metrics | 8 | eval/metrics.py | Done | tests/eval/test_eval.py | Routing, answers, containment, safety, clarity, agreement, cost |
| Eval command | 8 | eval/run_eval.py | Done | tests/eval/test_eval.py | `python -m eval.run_eval [--estimate] [--only safety] [--runs 2] [--max-calls N]` |
