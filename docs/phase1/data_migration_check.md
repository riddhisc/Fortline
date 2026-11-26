# Phase 1 data migration check

Migration target: `nexus.db`, upgraded to `002_phase1_canonical`.

## Shipment preservation

| Check | Before | After | Result |
|---|---:|---:|---|
| Shipment rows | 201 | 201 | matched |
| Key shipment checksum | `7ff49b49aa2bb5d6a4bdcb869cdca328debed3bd613d6958c000c727c1e03335` | `7ff49b49aa2bb5d6a4bdcb869cdca328debed3bd613d6958c000c727c1e03335` | matched |
| Existing prototype tables | preserved | preserved | matched |

The migration backfilled `shipments.shipment_ref` from `reference_no`, `currency` from `agreed_currency`, `mode` to `sea`, `source` to `import`, empty JSON defaults for containers/extra, and `shipper_name` from the existing supplier name. No shipment row was lost or altered in the audited key-column checksum.

## Mapping decisions

- `reference_no` remains as a compatibility column; canonical `shipment_ref` is populated from it.
- `carrier` remains as a compatibility column; canonical API exposes it as `carrier_name`.
- `agreed_currency` remains as a compatibility column; canonical `currency` is populated from it.
- Existing `suppliers` remain; canonical `shipper_name` is denormalized from the supplier name.
- Existing `tracking_events` remain for the prototype; Phase 1 adds canonical `shipment_events` without destructive merging.
- Existing `rule_settings` remain for the prototype; Phase 1 adds canonical `rule_configs` without starting the Phase 2 exception work.
- No existing fields were dropped.

## Downgrade verification

The migration was upgraded and downgraded on a scratch copy of the pre-Phase-1 database. It returned to `001_initial` with 201 shipments intact and removed the five Phase 1 tables. The original backup was not modified.
