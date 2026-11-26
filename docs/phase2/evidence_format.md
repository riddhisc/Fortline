# Phase 2 exception evidence format

Every exception stores a JSON object with this stable outer shape:

```json
{
  "count": 1,
  "items": [
    {
      "rule_code": "SHP_ETA_DELAY",
      "reference_no": "SHP-1001",
      "expected_arrival_date": "2026-11-10",
      "days_late": 11,
      "threshold_days": 5
    }
  ]
}
```

`count` is the number of deterministic findings grouped into one exception. `items` contains the compared values, source context, and the effective tolerance or rule parameters used for the evaluation. Evidence is data, not instructions. The `fingerprint` is a SHA-256 hash of the canonical JSON evidence and is used for idempotent reconciliation.

The API exposes `canonical_rule_code` while retaining the legacy `rule_code` value for prototype clients (`SHP_ETA_DELAY` is serialized as `SHIPMENT_DELAYED` in that compatibility field).
