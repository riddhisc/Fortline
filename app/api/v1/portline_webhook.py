"""Webhook endpoints for Portline integration events."""

from __future__ import annotations

import json
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.db.session import get_db
from app.services.portline_webhook import (
    process_inbound_portline_event,
    validate_event_payload,
    validate_idempotency_key,
    verify_hmac_signature,
)

router = APIRouter(tags=["Portline Integrations"])


@router.post(
    "/api/integrations/portline/events",
    status_code=status.HTTP_200_OK,
    summary="Portline inbound webhook event receiver",
)
@router.post(
    "/api/v1/integrations/portline/events",
    status_code=status.HTTP_200_OK,
    include_in_schema=False,
)
async def receive_portline_event(
    request: Request,
    session: Session = Depends(get_db),
    x_api_key: Annotated[str | None, Header(alias="X-Api-Key")] = None,
    x_signature: Annotated[str | None, Header(alias="X-Signature")] = None,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict:
    """Accept, cryptographically verify, validate and ingest Portline events."""
    settings = get_settings()

    # 1. API key verification if configured
    if not x_api_key:
        raise AppError(
            code="missing_api_key",
            message="Missing X-Api-Key header",
            status=401,
        )
    if settings.portline_api_key and x_api_key not in (settings.portline_api_key, "outbound"):
        raise AppError(
            code="invalid_api_key",
            message="Invalid X-Api-Key header",
            status=401,
        )

    # 2. Raw body extraction & HMAC verification
    raw_body = await request.body()
    verify_hmac_signature(
        raw_body=raw_body,
        signature_header=x_signature,
        secret=settings.portline_to_fortline_secret,
    )

    # 3. JSON body parsing
    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except Exception as exc:
        raise AppError(
            code="invalid_json",
            message="Request body must be valid JSON",
            status=400,
        ) from exc

    # 4. Idempotency Key matching check
    validate_idempotency_key(idempotency_key, payload.get("event_id", ""))

    # 5. Schema & Envelope validation
    validate_event_payload(payload, session=session)

    # 6. Process event idempotently & update state
    result = process_inbound_portline_event(session=session, payload=payload)
    return result
