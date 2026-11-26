# Portline Contracts & Integration Specification

**Provider:** Portline (Road Freight, Fleet, Driver Management, Pickup & Delivery)  
**Consumer:** Fortline (Container Logistics, Ocean/Rail, Customs, Exceptions & AI)  
**Contract Version:** `1.0.0`  
**Schema Version:** `1`

## 1. Overview
Portline operates as an authoritative service for the road transportation leg of shipments in India. Fortline interacts with Portline via:
1. **Public REST API (`/api/*`)**: Protected by API Key and HMAC-SHA256 signatures.
2. **Outbox Webhook Delivery**: Portline sends signed HTTP POST event notifications to Fortline's webhook URL with transactional guarantees and automatic retry.
3. **Inbound Webhook (`/api/integrations/fortline/events`)**: Fortline notifies Portline of customs releases, holds, vessel departures, and free-day alerts.

---

## 2. Event Envelope Specification
Every event emitted or accepted by Portline adheres to the following envelope:

```json
{
  "schema_version": "1",
  "event_id": "c1f7b4c9-6a3f-4e08-9df5-bc1a357f8421",
  "job_ref": "JOB-2026-000123",
  "event_type": "truck.assigned",
  "occurred_at": "2026-11-26T12:00:00Z",
  "source": "portline",
  "data": {
    "container_no": "CSQU3054383",
    "truck": {
      "reg_no": "MH04AB1234",
      "class": "Container truck",
      "driver_name": "Ramesh Patil",
      "driver_phone": "+91 98200 11001"
    },
    "eta_port": "2026-11-28T14:00:00Z"
  }
}
```

---

## 3. Supported Events

### Outbound (Portline -> Fortline)
- `job.created`
- `truck.assigned`
- `truck.departed_pickup`
- `container.gated_in_port`
- `road_leg.delayed`
- `truck.arrived_consignee`
- `delivery.completed`
- `pod.uploaded`
- `truck.compliance_issue`

### Inbound (Fortline -> Portline)
- `shipment.customs_cleared`
- `container.released`
- `shipment.held`
- `vessel.departed`
- `cutoff.at_risk`
- `free_days.running_out`
- `exception.opened`
- `exception.resolved`
- `document.approved`

---

## 4. Authentication & Signature Protocol
System-to-system requests require two headers:
1. `X-Api-Key`: The client API Key token.
2. `X-Signature`: Formatted as `t=<timestamp>,v1=<hmac_hex>`.
   - `timestamp` is UNIX epoch in seconds.
   - Signature validation rejects timestamps older or newer than 300 seconds ($5$ minutes).
   - `v1` is computed as:
     $$\text{HMAC-SHA256}(\text{client\_secret}, \text{timestamp} + "." + \text{raw\_body})$$

---

## 5. Idempotency
POST requests accept an `Idempotency-Key` header. Duplicate submissions with identical payloads return the cached original response. Duplicate submissions with mismatched payloads return `409 Conflict`.
