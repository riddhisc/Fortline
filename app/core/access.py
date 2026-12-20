"""Record-level authorisation.

Admins and analysts are team-wide roles and see every record. Viewers only see shipments assigned
to them, and anything derived from those shipments. A hidden record is reported as 404, never 403,
so its existence is not disclosed.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select

from app.models.entities import PortlineJob, Shipment, User


def is_scoped(user: User) -> bool:
    return user.role not in {"admin", "analyst"}


def visible_shipment_ids(user: User):
    """Subquery of the shipment ids a scoped user may see."""
    return select(Shipment.id).where(Shipment.assigned_to == user.id)


def can_see_shipment(user: User, shipment: Shipment | None) -> bool:
    if not is_scoped(user):
        return True
    return shipment is not None and shipment.assigned_to == user.id


def visible_job_refs(user: User):
    return (
        select(PortlineJob.job_ref)
        .join(Shipment, Shipment.job_ref == PortlineJob.job_ref)
        .where(Shipment.assigned_to == user.id)
    )


def assigned_filter(user: User) -> UUID | None:
    return user.id if is_scoped(user) else None
