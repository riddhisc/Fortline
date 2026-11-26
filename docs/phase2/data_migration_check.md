# Phase 2 data migration check

Migration target: PostgreSQL `nexus`, revision `003_phase2_exceptions`.

## Preservation

| Check | Before | After | Result |
|---|---:|---:|---|
| Shipment rows | 1 | 1 | matched |
| `shipments` checksum | `8f563ae715053c54cbf25a77c644ffc29c6edcdf5509dc7f14527774b3a27a9a` | `8f563ae715053c54cbf25a77c644ffc29c6edcdf5509dc7f14527774b3a27a9a` | matched |
| `shipment_items` checksum | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` | matched |
| `shipment_events` checksum | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` | matched |
| Existing exceptions checksum | empty | empty | matched |
| Existing investigations checksum | empty | empty | matched |
| Existing draft actions checksum | empty | empty | matched |

The migration added four default `rule_configs` rows, `exception_events`, and `required_documents`. No existing shipment or prototype investigation/draft data was lost or altered.

## Downgrade verification

The Phase 2 revision was upgraded and downgraded on a restored scratch PostgreSQL database. It returned to `002_phase1_canonical`, preserved 1 shipment, and removed the Phase 2 tables.
