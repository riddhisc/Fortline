# Phase 3 baseline test report

- Command: `docker compose run --rm -v <workspace>:/workspace -w /workspace api sh -c "uv pip install --system '.[dev]' && pytest -vv --timeout=60 --tb=short"`
- Date: 2026-11-21
- Environment: Docker API container with PostgreSQL Compose service
- Collected: 30
- Passed: 30
- Failed: 0
- Timed out: 0
- Pytest duration: 19.70 seconds
- End-to-end command duration: 50.75 seconds

## Per-test result

All 30 tests passed; no test stalled or timed out.

- `tests/test_api.py::test_day_first_dates_and_numbers`
- `tests/test_api.py::test_seed_scan_and_mundra_story`
- `tests/test_api.py::test_out_of_scope_and_prompt_injection`
- `tests/test_api.py::test_rotterdam_has_no_delay_rows`
- `tests/test_api.py::test_approve_is_idempotent_and_audited`
- `tests/test_api.py::test_rule_setting_change_is_audited`
- `tests/test_api.py::test_messy_csv_partial_success_and_duplicate`
- `tests/test_api.py::test_customer_mapping_report`
- `tests/test_api.py::test_carrier_sync_retries`
- `tests/test_api.py::test_planner_matches_eval_set`
- `tests/test_phase1_auth.py::test_registered_routes_require_auth_outside_public_allowlist`
- `tests/test_phase1_auth.py::test_public_health_and_login_are_reachable_without_token`
- `tests/test_phase2_api.py::test_exception_pagination_and_optimistic_lock`
- `tests/test_phase2_api.py::test_reconciliation_auto_resolves_reopens_and_respects_dismissal`
- `tests/test_phase2_api.py::test_rule_configuration_write_is_admin_only`
- `tests/test_phase2_rules.py::test_canonical_shipment_rules[changes0-expected0-absent0]`
- `tests/test_phase2_rules.py::test_canonical_shipment_rules[changes1-expected1-absent1]`
- `tests/test_phase2_rules.py::test_canonical_shipment_rules[changes2-expected2-absent2]`
- `tests/test_phase2_rules.py::test_canonical_shipment_rules[changes3-expected3-absent3]`
- `tests/test_phase2_rules.py::test_canonical_shipment_rules[changes4-expected4-absent4]`
- `tests/test_phase2_rules.py::test_missing_fields_edge_when_all_required_fields_present`
- `tests/test_remaining.py::test_dashboard_and_impact_preview`
- `tests/test_remaining.py::test_break_it_mode_and_aliases`
- `tests/test_remaining.py::test_pdf_invoice_ingest`
- `tests/test_remaining.py::test_sample_pdf_file_exists_or_buildable`
- `tests/test_rules.py::test_qty_mismatch_and_pass`
- `tests/test_rules.py::test_invoice_total_tolerance`
- `tests/test_rules.py::test_missing_hs_and_delay_severity`
- `tests/test_rules.py::test_missing_document_weight_and_currency`
- `tests/test_verifier.py::test_missing_ref_is_downgraded_and_fake_number_is_dropped`

Warning: one existing Starlette/httpx deprecation warning; no failures.
