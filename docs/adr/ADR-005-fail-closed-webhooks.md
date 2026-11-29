# ADR-005: Fail-closed webhook authentication

Portline-to-Fortline requests require a configured inbound API key, constant-time comparison, a fresh timestamped HMAC over the raw request body, matching idempotency key, and schema validation before persistence. Missing configuration returns 401 rather than accepting unsigned traffic.
