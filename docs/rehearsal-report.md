# Rehearsal Report

## Scope

This report records a full branch rehearsal for `investment_risk_skill`, including:

- main pipeline: `manual`
- scheduler path: `external_schedule`
- event follow-up: `event_triggered`
- verification path: `verification`
- cleanup path: `maintenance`
- tidy paths: `tidy_weekly`, `tidy_monthly`, `tidy_quarterly`
- research paths: `research_batch`, `research_sweep`, `research_walk_forward`
- data source branches: primary success, fallback success, all-source failure
- alert dispatch failure branch: webhook failure with persistence
- prediction dedupe branch
- attribution sample-gate branch

Execution date: 2026-03-12 (UTC)

## Rehearsal Matrix

| Case | Goal | Result |
| --- | --- | --- |
| A_manual_no_event | main pipeline without active event window | Pass |
| B_manual_event | `manual` + active event triggers follow-up `event_triggered` | Pass |
| C_external_event | `external_schedule` + active event triggers follow-up | Pass |
| D_fallback_success | primary source fails, fallback succeeds | Pass |
| E_all_sources_fail | all sources fail with explicit stage + reason | Pass |
| F_webhook_fail | webhook channel failure persisted to DB | Pass |
| G_prediction_dedupe | repeated signal within interval should not create extra pending records | Pass |
| H_verification_branches | no-due branch + due-branch verification and sample gate | Pass |
| I_maintenance_cleanup | stale report metadata/file cleanup | Pass |
| J_tidy_modes | weekly/monthly/quarterly tidy execution | Pass |
| K_research_modes | research batch/sweep/walk-forward outputs | Pass |

## Issues Found During Rehearsal

### 1. Report file overwrite risk in same-second runs

- Symptom: `manual` and `event_triggered` reports could share the same timestamp-based filename.
- Impact: report overwrite in high-frequency successive writes.

### 2. Event-trigger scheduling log mode ambiguity

- Symptom: execution log mode for event scheduling used a generic label instead of real parent mode.
- Impact: ambiguous audit trail for whether trigger came from `manual` or `external_schedule`.

### 3. Missing execution audit logs for non-main modes

- Symptom: `verification`, `maintenance`, `tidy_*`, and `research_*` did not consistently write start/finish/error logs.
- Impact: operational diagnosis gaps outside main pipeline.

## Fixes Applied

### Fix A: unique report filenames with microseconds

- Change: report timestamp format upgraded to `%Y%m%d-%H%M%S-%f`.
- File: `src/investment_risk_skill/report_generator.py`

### Fix B: parent mode preserved in event scheduling logs

- Change: `_run_pending_event_trigger_if_needed(parent_mode)` now logs with actual parent mode.
- File: `src/investment_risk_skill/skill_engine.py`

### Fix C: full execution audit coverage

- Change: added `start/finish/error` execution logs for:
  - `verification`
  - `maintenance`
  - `tidy_*`
  - `research_*`
- Files:
  - `src/investment_risk_skill/skill_engine.py`
  - `src/investment_risk_skill/data_store.py` (`execution_logs` persistence)

## Additional Guardrails Already Effective

- data-source traceability in reports (`source_used`, fallback errors, latest timestamp)
- prediction dedupe by signal signature + interval
- dual risk scoring (`Risk_Score` and `Risk_Score_Active`)
- event-trigger follow-up sequencing with non-reentrant behavior
- attribution sample gate (`min_attributable_samples`)

## Verification After Fixes

- Rehearsal re-check: event-trigger run now produces independent report files in same second window.
- Execution logs now include mode-level trace for `manual`, `event_triggered`, `verification`, `maintenance`, `tidy_*`, `research_*`.
- Test suite result:
  - `PYTHONPATH=src python3 -m unittest discover -s tests -p 'test_*.py' -q`
  - `Ran 9 tests ... OK`

## Recommended Next Step

- Add an automated script/command (for example `scripts/rehearse_all.py`) to regenerate this report in CI and detect branch regressions on each PR.

