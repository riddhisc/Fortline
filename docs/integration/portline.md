# Fortline & Portline Integration Guide

## 1. System Responsibilities & Demarcation
- **Portline (Parent System)**: Owns the **road logistics leg** in India (trucks, drivers, pickup, delivery, e-way bills, lorry receipts, GPS breadcrumbs, and proof of delivery).
- **Fortline (This System)**: Owns the **ocean/rail legs**, customs, documentation audits, deterministic exception detection, and Forward-Deployed Engineer (FDE) operational tooling.
- **Shared Identifier**: Canonical reference `job_ref` (format `JOB-YYYY-NNNNNN`), unique across both services.

---

## 2. Fortline Outbound Events Matrix (Fortline → Portline)
All outbound events are persisted to `outbox_events` within the **same database transaction** as the triggering business action. They are emitted **only for shipments linked to a Portline `job_ref`**.

| Event Type | Fortline Trigger Action | Contract Schema | Payload Highlights | Portline Impact |
|------------|-------------------------|-----------------|-------------------|-----------------|
| `shipment.customs_cleared` | ICEGATE BOE cleared status or manual customs release | `shipment_customs_cleared.json` | `job_ref`, `boe_no`, `cleared_at` | Portline can dispatch import pickup truck |
| `container.released` | Delivery Order (DO) validated & terminal release | `container_released.json` | `job_ref`, `container_no`, `valid_until` | Physical container gate-out unblocked |
| `shipment.held` | Customs hold, PGA hold, or cargo inspection order | `shipment_held.json` | `job_ref`, `reason`, `held_by` | Freezes driver dispatch and pickup |
| `vessel.departed` | Carrier tracking confirms vessel ATD | `vessel_departed.json` | `job_ref`, `vessel_name`, `voyage`, `atd` | Marks export ocean leg active |
| `cutoff.at_risk` | Rule detects road ETA exceeds gate cutoff buffer | `cutoff_at_risk.json` | `job_ref`, `gate_cutoff_at`, `risk_level` | Portline prioritizes truck / driver relief |
| `free_days.running_out` | Demurrage free time has $\le 48\text{h}$ remaining | `free_days_running_out.json` | `job_ref`, `free_days_end`, `days_left` | Portline escalates urgent evacuation |
| `exception.opened` | Exception engine flags discrepancy on job-linked shipment | `exception_opened.json` | `job_ref`, `exception_type`, `severity` | Displays risk badge on Portline driver dashboard |
| `exception.resolved` | Analyst approves resolution proposal or clears exception | `exception_resolved.json` | `job_ref`, `resolution_type`, `resolved_by` | Unblocks paused road milestone |
| `document.approved` | Invoice, Packing List, or Shipping Bill approved | `document_approved.json` | `job_ref`, `doc_type`, `doc_id` | Attaches validated document to Portline LR |

---

## 3. Resilient Outbox Dispatcher
- **Transactional Outbox**: Events are committed atomically with business entities. A rolled back transaction writes zero outbox records.
- **Mutual HMAC Authentication**: All requests to Portline `/api/integrations/fortline/events` carry:
  - `X-Api-Key`: Portline client key
  - `X-Signature`: `t=<timestamp>,v1=<HMAC-SHA256(FORTLINE_TO_PORTLINE_SECRET, t + "." + raw_body)>`
  - `X-Request-ID`: Trace UUID
  - `Idempotency-Key`: Payload `event_id`
- **Retry with Exponential Backoff & Jitter**: Failed deliveries retry at $2^{\text{attempts}} \times 0.5\text{s} + \text{jitter}$.
- **Dead-Letter Queue**: Events failing 5 consecutive attempts move to `status = 'dead_letter'`.
- **Replay API**: `POST /api/integrations/portline/outbox/{event_id}/replay` resets attempts and dispatches immediately.
- **Poll Repair**: Scheduled sync calls `GET /api/jobs?updated_since=` to reconcile missed webhooks without duplicate processing.
