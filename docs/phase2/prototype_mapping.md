# Phase 2 prototype mapping

| Prototype capability | Location | Phase 2 mapping |
|---|---|---|
| Rule list and evaluation loop | `app/rules/engine.py` | Becomes the single canonical registry and rule dispatch layer. |
| Rule context and findings | `app/rules/types.py` | Preserved as service-layer context, extended with canonical scope, params, and fingerprints. |
| Invoice/packing quantity mismatch | `app/rules/invoice_packing_qty.py` | Existing behavior retained; canonical code remains `INVOICE_PACKING_QTY_MISMATCH`. |
| Invoice total mismatch | `app/rules/invoice_total.py` | Existing behavior retained; canonical code remains `INVOICE_TOTAL_MISMATCH`. |
| Missing HS code | `app/rules/missing_hs.py` | Existing behavior retained; canonical code remains `MISSING_HS_CODE`. |
| Duplicate invoice | `app/rules/duplicate_invoice.py` | Existing behavior retained; canonical code remains `DUPLICATE_INVOICE`. |
| Shipment delay | `app/rules/shipment_delayed.py` | Mapped to canonical `SHP_ETA_DELAY`; compatibility alias retained at the API boundary. |
| Missing document | `app/rules/missing_document.py` | Retained as a shipment completeness rule; required-document configuration moves to `required_documents`. |
| Weight anomaly | `app/rules/weight_anomaly.py` | Existing behavior retained; canonical evidence and fingerprint added. |
| Currency mismatch | `app/rules/currency_mismatch.py` | Existing behavior retained; canonical evidence and fingerprint added. |
| Scan/reconciliation | `app/services/scan.py` | Becomes the one exception reconciliation service; no second engine will be introduced. |
| Investigation planner | `app/investigation/planner.py` | Preserved as the deterministic shipment investigation planner. |
| Investigation execution | `app/investigation/service.py` | Preserved; Phase 2 adds exception/timeline tools without LLM or agent tables. |
| Investigation tools | `app/investigation/tools/registry.py` | Reused as read-only shipment investigation helpers. |
| Carrier simulator | `app/services/carrier_sim.py` | Extended to persist canonical `shipment_events`, gated by `ENABLE_SIMULATOR` and admin role. |
| Sync/retry flow | `app/services/sync.py` | Reused to call the simulator and trigger event-based revalidation. |
| Draft actions | `app/services/drafting.py`, `ProposedAction` | Preserved as prototype draft workflow; no new agent/email tables are added. |
| Existing exception rows | `ShipmentException` in `app/models/entities.py` | Migrated into canonical `exceptions` rows with event history and fingerprints. |

No document, extraction, job, or agent feature is part of this mapping.
