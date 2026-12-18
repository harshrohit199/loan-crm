"""Shared helper for recording immutable audit log entries."""

from typing import Any
from uuid import UUID

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditAction, AuditLog


def _extract_client_ip(request: Request | None) -> str | None:
    if request is None:
        return None
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()[:45]
    if request.client:
        return request.client.host[:45]
    return None


def record_audit_log(
    db: AsyncSession,
    *,
    action: AuditAction,
    entity_type: str,
    entity_id: str | UUID,
    actor_id: UUID | None = None,
    lead_id: UUID | None = None,
    changes: dict[str, Any] | None = None,
    request: Request | None = None,
) -> AuditLog:
    """Stage an AuditLog entry on the current async database session."""
    user_agent = (
        request.headers.get("user-agent")[:512]
        if request and request.headers.get("user-agent")
        else None
    )
    entry = AuditLog(
        actor_id=actor_id,
        lead_id=lead_id,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id),
        changes=changes,
        ip_address=_extract_client_ip(request),
        user_agent=user_agent,
    )
    db.add(entry)
    return entry
