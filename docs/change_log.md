# Change log

## Phase 0

- Repo scaffold, config, docs headings.

## Phase 1

- Added `scenarios/members.yaml` (2 plans, 3 clinics, 10 members, 14 claims, all synthetic).
- Added `reference/adjustment_codes.yaml` (9 reason codes, 3 group codes) and `reference/glossary.yaml` (22 terms), in our own words.
- Added pydantic models and validation in `src/models/` (shapes, balance, network, cost-sharing replay, accumulators, synthetic guards).
- 24 tests in `tests/models/`.
