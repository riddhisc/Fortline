# MARITERA ↔ Portline: job cancellation — contract proposal

**Status: DRAFT. PENDING JOINT APPROVAL by the MARITERA and Portline owners. NOT IMPLEMENTED. NOT AGREED.**
Nothing in this document is part of the published Portline contract. Portline has not been modified and has not reviewed this text.
Every "proposed" item below is a suggestion for discussion; every "OPEN" item needs a decision from both sides before any code is written.

## 1. The gap

The Portline contract (changelog "Unreleased" after 1.0.0; 19 event schemas) has **no cancellation**: no cancellation event, no cancel endpoint, and a job's `status`
is a free string. Consequences today:
- A job cancelled in Portline cannot be mirrored in MARITERA, and a shipment cancelled in MARITERA cannot cancel its Portline job.
- **Current MARITERA behaviour (verified locally):** an unknown event type such as `job.cancelled` is stored in `inbound_events` with status `flagged` and
  **changes no state** (`{"status": "flagged", "message": "Unknown event type 'job.cancelled' stored and flagged"}`). It is safe, but nothing acts on it.
- MARITERA's own `cancelled` shipment status is local only, and it is not sent to Portline.

## 2. Conventions the proposal reuses (these already exist and are not being changed)

| Topic | Existing rule |
|---|---|
| Envelope | `schema_version: "1"`, `event_id` (UUID), `job_ref` (`JOB-YYYY-NNNNNN`), `event_type`, `occurred_at` (date-time), `source` (`portline` or `fortline`), `data` (object) |
| Portline to MARITERA | `POST /api/integrations/portline/events` on MARITERA; headers `X-Api-Key` (Portline's `webhook_api_key`), `X-Signature`, `Idempotency-Key` |
| MARITERA to Portline | `POST /api/integrations/fortline/events` on Portline; `X-Api-Key` (`api_key`), `X-Signature` (`inbound_secret`), `Idempotency-Key` |
| Signature (HMAC v2) | `X-Signature: t=<unix seconds>,v2=<hex>`; HMAC-SHA256 over `v2.<t>.<METHOD>.<request path>.<raw body>` with the shared secret; timestamp tolerance ±300 s |
| Delivery | at-least-once; 2xx means delivered; transient failures retried with exponential backoff and jitter; dead-lettered after the sender's max attempts (Portline default 10; MARITERA `OUTBOX_MAX_ATTEMPTS`, 20 in the Render blueprint); administrators can replay |
| Idempotency | receivers deduplicate by `event_id` |

## 3. Proposed event(s)  (OPEN: who may originate a cancellation?)

OPEN-1. The parties must decide which direction(s) exist. Two candidates; both can exist:

| Event | Direction | Meaning |
|---|---|---|
| `job.cancelled` | Portline to MARITERA | The road job was cancelled in Portline (customer, dispatcher or system) |
| `shipment.cancelled` | MARITERA to Portline | The shipment behind the job was cancelled in MARITERA; Portline should cancel any open job |

Proposed `data` (both events; one JSON schema file per event, like the existing ones):

| Field | Type | Required | Notes |
|---|---|---|---|
| `job_ref` | string, `^JOB-\d{4}-\d{6}$` | yes | repeats the envelope value; must match it, else 422 |
| `cancelled_at` | date-time | yes | when the cancellation took effect at the source. This, not arrival time, orders events (section 6) |
| `reason_code` | string enum | yes | proposed: `customer_request`, `duplicate_job`, `shipment_cancelled`, `no_capacity`, `other`. OPEN-2: agree the list |
| `reason` | string, at most 500 chars | no | free text for humans |
| `cancelled_by` | string | yes | the acting system (`portline` or `fortline`) and, if available, a user or role label. Never a credential |
| `previous_status` | string | no | the sender's status before cancelling (diagnostic only; the receiver must not trust it) |
| `shipment_ref`, `container_no` | string | no | correlation aids |

A cancellation carries **no new secret and no new header**.

## 4. Authentication and signature (proposed: nothing new, but stricter)

- Same `X-Api-Key` and HMAC v2 `X-Signature` as every other event; the same ±300 s timestamp window; the same secrets.
- Because a cancellation is high-impact and hard to reverse, both receivers should require **v2 only** for it (MARITERA: `HMAC_REQUIRE_V2=true`; OPEN-3: Portline to confirm it can do the same).
- A cancellation without a valid API key and signature is rejected with 401 and has no effect. A request whose `source` does not match the authenticated sender is rejected with 403
  (a sender may only cancel on its own behalf as `source`).
- `event_id` is a new UUID for each cancellation decision, and the `Idempotency-Key` header equals it.

## 5. Duplicate and retry behaviour (proposed)

- **Same `event_id` again** (a retry or a replay): 200 with `already_processed`; no state change.
- **A different `event_id` for a job that is already cancelled** (two people cancelled it): 200; stored as a duplicate and ignored; not an error. A cancellation is idempotent per job.
- **Retries:** the sender retries on network errors, 429 and 5xx using the existing backoff, and dead-letters after its maximum attempts. 4xx other than 429 are permanent: the sender must not retry and must raise an operator alert.
  Replaying a dead-lettered cancellation by an administrator is safe because of the two rules above.
- **Validation failures** (bad schema, `job_ref` mismatch, unknown `reason_code`): 422, no state change, not retried.
- **Unknown job:** 404 `job_not_found`. OPEN-4: should the receiver record a "tombstone" so that a later `job.created` for the same `job_ref` is refused? (This protects against a cancellation overtaking creation.)

## 6. Late and out-of-order events (proposed)

The order of events is decided by `occurred_at` compared with `cancelled_at`, never by arrival order.
- **Event occurred after `cancelled_at`** (a driver update arrives for a job already cancelled): accept with 200, store it flagged `ignored_after_cancel`, **change no state**. Do not retry-loop the sender.
- **Event occurred before `cancelled_at` but arrives after the cancellation:** accept and add it to the journey history; **do not reopen** the job or change its terminal status.
- **Cancellation arrives before earlier events** (reordering): apply it; the earlier events then fall under the previous rule.
- **A cancellation arriving before `job.created`:** OPEN-4 (above).

## 7. Terminal-state rules (proposed)

- `delivered` and `cancelled` are **terminal** for a job and its road leg. No transition leaves a terminal state. A cancelled job is never reopened; the remedy is a new job with a new `job_ref`.
- On cancellation: the road leg becomes `cancelled` (not `completed`); no further truck assignment is accepted; open pickup requests for the job are cancelled (OPEN-5: Portline to confirm it will do this).
- **Conflicting terminal events** (a cancellation and `delivery.completed` for the same job): the event with the **earlier** `occurred_at` wins. The later one is stored, flagged `conflict_terminal`,
  and MARITERA raises an exception for a human to resolve. It is never applied silently. OPEN-6: agree this precedence rule.
- **Effect on the MARITERA shipment:** a road-leg cancellation must not automatically cancel the shipment (ocean freight and customs may continue). Proposed: it opens a MARITERA exception
  "Road leg cancelled in Portline" for an analyst. OPEN-7: confirm.
- `cancelled` already exists in MARITERA's shipment-status rules as a terminal status; nothing about it changes.

## 8. What each side would have to build once the contract is approved (NOT done)

| Side | Work |
|---|---|
| MARITERA | vendor the new schema(s); add the event type to the inbound handler; add road-leg and job status `cancelled` and the late-event and terminal-conflict rules; an exception for the shipment owner; an outbound `shipment.cancelled` through the existing outbox (if OPEN-1 includes it); tests for duplicate, replay, late, out-of-order, terminal conflict, bad signature and wrong `source`; extend the contract-sync check |
| Portline | the same schema files; accept `shipment.cancelled` on `/api/integrations/fortline/events`; emit `job.cancelled` through its outbox; a cancel action and a terminal `cancelled` status; cancel open pickup requests; update the contract changelog and OpenAPI |

## 9. Decisions needed (owners to fill in)

| # | Decision | MARITERA owner | Portline owner | Agreed? |
|---|---|---|---|---|
| OPEN-1 | Which direction(s) and event names | | | no |
| OPEN-2 | `reason_code` list | | | no |
| OPEN-3 | v2-only signatures for cancellations | | | no |
| OPEN-4 | Cancellation before creation (tombstone) | | | no |
| OPEN-5 | Cancel open pickup requests on cancellation | | | no |
| OPEN-6 | Precedence between cancellation and delivery | | | no |
| OPEN-7 | Effect on the MARITERA shipment | | | no |

Until every row is agreed and signed off by both owners, this document is a proposal, and no cancellation behaviour should be assumed or tested as "compatible".
