# ADR-006: Transactional outbound outbox

Business changes enqueue an outbound event in the same database transaction. The background dispatcher retries with backoff, records attempts and errors, dead-letters exhausted events, and supports replay. This prevents a committed Fortline action from silently losing its Portline notification.
