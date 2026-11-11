# Function reference

## Component tracker

| Component | Stage | File | Status | Tests | Notes |
|---|---|---|---|---|---|
| Scenario models | 1 (input) | src/models/scenario.py | Done | tests/models/test_scenario.py | Pydantic shapes, exact money, per-line balance |
| Scenario cross-checks | 1 (input) | src/models/scenario_checks.py | Done | tests/models/test_scenario.py | Network, cost-sharing replay, accumulators, synthetic guards |
| Scenario loader | 1 (input) | src/models/scenario_loader.py | Done | tests/models/test_scenario.py | `load_scenario()`, `build_scenario(dict)` |
| Reference models | 8 (tools) | src/models/reference.py | Done | tests/models/test_reference.py | `load_adjustment_reference()`, `load_glossary()`, `Glossary.find()` |
