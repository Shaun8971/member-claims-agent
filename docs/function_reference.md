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
