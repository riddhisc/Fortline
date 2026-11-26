# Phase 1 baseline test report

- Command: `.\\.venv\\Scripts\\python.exe -m pytest -vv --timeout=60 --tb=short`
- Date: 2026-11-21
- Collected: 19
- Passed: 1
- Failed: 0
- Timed out: 1
- Not run after timeout: 17
- Duration: approximately 100.4 seconds
- Exact stalled test: `tests/test_api.py::test_seed_scan_and_mundra_story`

## Per-test result

| Test | Result |
|---|---|
| `tests/test_api.py::test_day_first_dates_and_numbers` | passed |
| `tests/test_api.py::test_seed_scan_and_mundra_story` | timed out after 60s |
| `tests/test_api.py::test_out_of_scope_and_prompt_injection` | not run |
| `tests/test_api.py::test_rotterdam_has_no_delay_rows` | not run |
| `tests/test_api.py::test_approve_is_idempotent_and_audited` | not run |
| `tests/test_api.py::test_rule_setting_change_is_audited` | not run |
| `tests/test_api.py::test_messy_csv_partial_success_and_duplicate` | not run |
| `tests/test_api.py::test_customer_mapping_report` | not run |
| `tests/test_api.py::test_carrier_sync_retries` | not run |
| `tests/test_api.py::test_planner_matches_eval_set` | not run |
| `tests/test_remaining.py::test_dashboard_and_impact_preview` | not run |
| `tests/test_remaining.py::test_break_it_mode_and_aliases` | not run |
| `tests/test_remaining.py::test_pdf_invoice_ingest` | not run |
| `tests/test_remaining.py::test_sample_pdf_file_exists_or_buildable` | not run |
| `tests/test_rules.py::test_qty_mismatch_and_pass` | not run |
| `tests/test_rules.py::test_invoice_total_tolerance` | not run |
| `tests/test_rules.py::test_missing_hs_and_delay_severity` | not run |
| `tests/test_rules.py::test_missing_document_weight_and_currency` | not run |
| `tests/test_verifier.py::test_missing_ref_is_downgraded_and_fake_number_is_dropped` | not run |

## Stall evidence

The timeout stack was in the `client` fixture while entering `starlette.testclient.TestClient(app)` and waiting for AnyIO's Windows blocking portal to start. The visible current test was `test_seed_scan_and_mundra_story`. The stack included `asyncio.windows_events.ProactorEventLoop` and `socket.socketpair()`.

## Baseline environment change

`pytest-timeout>=2.3` was added to the development dependencies before this run, then installed as version 2.4.0. No application code was changed before the baseline run.
