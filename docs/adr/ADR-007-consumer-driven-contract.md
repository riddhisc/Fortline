# ADR-007: Consumer-driven Portline contract

## Decision

Fortline treats the pinned Portline OpenAPI/event schemas under `contracts/vendor/portline/` as a consumer-driven contract. Fortline validates the payloads it sends and receives against that pinned contract, and CI runs `scripts/sync-portline-contract.py --check` so drift is visible before merge.

## Consequences

Fortline can evolve its consumer safely while Portline remains a separate repository. A Portline contract change requires an explicit sync and review; a local demo stack alone is not considered proof of compatibility. The contract does not replace live integration tests.
