"""Admin-only RBAC routes for staff management, lender policies, lead assignment, and audit logs."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import hash_password, require_admin
from app.models.audit_log import AuditAction, AuditLog
from app.models.lead import Lead
from app.models.lender import Lender, LenderType
from app.models.user import User, UserRole
from app.schemas.lead import LeadAssignRequest, LeadRead
from app.schemas.lender import (
    AuditLogListResponse,
    AuditLogRead,
    LenderCreate,
    LenderRead,
    LenderUpdate,
)
from app.schemas.user import UserCreate, UserRead, UserUpdate
from app.services.audit import record_audit_log

router = APIRouter(
    prefix="/admin",
    tags=["Admin"],
    dependencies=[Depends(require_admin)],
)


# ---------------------------------------------------------------------------
# Staff User & Role Management
# ---------------------------------------------------------------------------


@router.get("/users", response_model=list[UserRead])
async def list_staff_users(
    role: UserRole | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> list[UserRead]:
    """List all CRM staff users with optional role/active filters."""
    filters = []
    if role is not None:
        filters.append(User.role == role)
    if is_active is not None:
        filters.append(User.is_active == is_active)

    result = await db.execute(
        select(User).where(*filters).order_by(User.created_at.desc())
    )
    users = result.scalars().all()
    return [UserRead.model_validate(u) for u in users]


@router.post("/users", response_model=UserRead, status_code=status.HTTP_201_CREATED)
async def create_staff_user(
    payload: UserCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_admin: User = Depends(require_admin),
) -> UserRead:
    """Create a new staff user with a hashed password and RBAC role."""
    normalized_email = str(payload.email).strip().lower()
    existing = await db.execute(select(User).where(User.email == normalized_email))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with this email already exists",
        )

    user = User(
        email=normalized_email,
        full_name=payload.full_name,
        phone=payload.phone,
        hashed_password=hash_password(payload.password),
        role=payload.role,
        is_active=payload.is_active,
    )
    db.add(user)
    await db.flush()
    record_audit_log(
        db,
        action=AuditAction.CREATE,
        entity_type="user",
        entity_id=user.id,
        actor_id=current_admin.id,
        changes={"email": user.email, "role": user.role.value, "is_active": user.is_active},
        request=request,
    )
    await db.commit()
    await db.refresh(user)
    return UserRead.model_validate(user)


@router.patch("/users/{user_id}", response_model=UserRead)
async def update_staff_user(
    user_id: UUID,
    payload: UserUpdate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_admin: User = Depends(require_admin),
) -> UserRead:
    """Update a staff user's role, active status, profile, or password."""
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    updates = payload.model_dump(exclude_unset=True)
    if user.id == current_admin.id:
        if updates.get("is_active") is False:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Admins cannot deactivate their own account",
            )
        if "role" in updates and updates["role"] != UserRole.ADMIN:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Admins cannot demote their own role",
            )

    changes: dict[str, Any] = {}
    if "password" in updates and updates["password"] is not None:
        user.hashed_password = hash_password(updates.pop("password"))
        changes["password"] = "updated"

    for field, new_value in updates.items():
        old_value = getattr(user, field)
        if old_value != new_value:
            changes[field] = {
                "old": old_value.value if hasattr(old_value, "value") else old_value,
                "new": new_value.value if hasattr(new_value, "value") else new_value,
            }
            setattr(user, field, new_value)

    if changes:
        record_audit_log(
            db,
            action=AuditAction.UPDATE,
            entity_type="user",
            entity_id=user.id,
            actor_id=current_admin.id,
            changes=changes,
            request=request,
        )
        await db.commit()
        await db.refresh(user)

    return UserRead.model_validate(user)


# ---------------------------------------------------------------------------
# Lender Policy CRUD
# ---------------------------------------------------------------------------


@router.get("/lenders", response_model=list[LenderRead])
async def list_lenders(
    is_active: bool | None = Query(default=None),
    lender_type: LenderType | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> list[LenderRead]:
    """List configured partner lenders and their credit policy thresholds."""
    filters = []
    if is_active is not None:
        filters.append(Lender.is_active == is_active)
    if lender_type is not None:
        filters.append(Lender.lender_type == lender_type)

    result = await db.execute(
        select(Lender).where(*filters).order_by(Lender.name.asc())
    )
    lenders = result.scalars().all()
    return [LenderRead.model_validate(item) for item in lenders]


@router.post("/lenders", response_model=LenderRead, status_code=status.HTTP_201_CREATED)
async def create_lender(
    payload: LenderCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_admin: User = Depends(require_admin),
) -> LenderRead:
    """Register a new partner bank/NBFC credit policy."""
    normalized_code = payload.code.strip().upper()
    dup = await db.execute(
        select(Lender).where(or_(Lender.name == payload.name, Lender.code == normalized_code))
    )
    if dup.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A lender with this name or code already exists",
        )

    lender = Lender(
        name=payload.name,
        code=normalized_code,
        lender_type=payload.lender_type,
        is_active=payload.is_active,
        supported_loan_types=[lt.value for lt in payload.supported_loan_types],
        supported_employment_types=[et.value for et in payload.supported_employment_types],
        min_loan_amount=payload.min_loan_amount,
        max_loan_amount=payload.max_loan_amount,
        min_monthly_income=payload.min_monthly_income,
        min_cibil_score=payload.min_cibil_score,
        max_foir_percent=payload.max_foir_percent,
        max_ltv_percent=payload.max_ltv_percent,
        min_age=payload.min_age,
        max_age=payload.max_age,
        min_tenure_months=payload.min_tenure_months,
        max_tenure_months=payload.max_tenure_months,
        base_interest_rate_min=payload.base_interest_rate_min,
        base_interest_rate_max=payload.base_interest_rate_max,
        processing_fee_percent=payload.processing_fee_percent,
        turnaround_days=payload.turnaround_days,
        policy_notes=payload.policy_notes,
        policy_rules=payload.policy_rules,
    )
    db.add(lender)
    await db.flush()
    record_audit_log(
        db,
        action=AuditAction.CREATE,
        entity_type="lender",
        entity_id=lender.id,
        actor_id=current_admin.id,
        changes={"name": lender.name, "code": lender.code},
        request=request,
    )
    await db.commit()
    await db.refresh(lender)
    return LenderRead.model_validate(lender)


@router.get("/lenders/{lender_id}", response_model=LenderRead)
async def get_lender(
    lender_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> LenderRead:
    """Fetch a single lender policy by ID."""
    result = await db.execute(select(Lender).where(Lender.id == lender_id))
    lender = result.scalar_one_or_none()
    if lender is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lender not found")
    return LenderRead.model_validate(lender)


@router.patch("/lenders/{lender_id}", response_model=LenderRead)
async def update_lender(
    lender_id: UUID,
    payload: LenderUpdate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_admin: User = Depends(require_admin),
) -> LenderRead:
    """Update an existing lender's credit policy criteria."""
    result = await db.execute(select(Lender).where(Lender.id == lender_id))
    lender = result.scalar_one_or_none()
    if lender is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lender not found")

    updates = payload.model_dump(exclude_unset=True)
    if "name" in updates and updates["name"] != lender.name:
        dup = await db.execute(select(Lender).where(Lender.name == updates["name"]))
        if dup.scalar_one_or_none() is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Another lender already uses this name",
            )

    if "supported_loan_types" in updates and updates["supported_loan_types"] is not None:
        updates["supported_loan_types"] = [
            lt.value if hasattr(lt, "value") else str(lt)
            for lt in updates["supported_loan_types"]
        ]
    if (
        "supported_employment_types" in updates
        and updates["supported_employment_types"] is not None
    ):
        updates["supported_employment_types"] = [
            et.value if hasattr(et, "value") else str(et)
            for et in updates["supported_employment_types"]
        ]

    changes: dict[str, Any] = {}
    for field, new_value in updates.items():
        old_value = getattr(lender, field)
        if old_value != new_value:
            changes[field] = {
                "old": str(old_value) if old_value is not None else None,
                "new": str(new_value) if new_value is not None else None,
            }
            setattr(lender, field, new_value)

    if changes:
        record_audit_log(
            db,
            action=AuditAction.UPDATE,
            entity_type="lender",
            entity_id=lender.id,
            actor_id=current_admin.id,
            changes=changes,
            request=request,
        )
        await db.commit()
        await db.refresh(lender)

    return LenderRead.model_validate(lender)


@router.delete("/lenders/{lender_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_lender(
    lender_id: UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_admin: User = Depends(require_admin),
) -> Response:
    """Delete a partner lender policy (associated leads keep selected_lender_id=NULL)."""
    result = await db.execute(select(Lender).where(Lender.id == lender_id))
    lender = result.scalar_one_or_none()
    if lender is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lender not found")

    record_audit_log(
        db,
        action=AuditAction.DELETE,
        entity_type="lender",
        entity_id=lender.id,
        actor_id=current_admin.id,
        changes={"name": lender.name, "code": lender.code},
        request=request,
    )
    await db.delete(lender)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Lead Assignment & Audit Logs
# ---------------------------------------------------------------------------


@router.patch("/leads/{lead_id}/assign", response_model=LeadRead)
async def assign_lead_to_agent(
    lead_id: UUID,
    payload: LeadAssignRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_admin: User = Depends(require_admin),
) -> LeadRead:
    """Assign or unassign a lead to an active loan agent or admin."""
    lead_res = await db.execute(select(Lead).where(Lead.id == lead_id))
    lead = lead_res.scalar_one_or_none()
    if lead is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lead not found")

    if payload.assigned_agent_id is not None:
        user_res = await db.execute(select(User).where(User.id == payload.assigned_agent_id))
        target_user = user_res.scalar_one_or_none()
        if target_user is None or not target_user.is_active:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Target agent does not exist or is inactive",
            )
        if target_user.role not in {UserRole.AGENT, UserRole.ADMIN}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Leads can only be assigned to active agent or admin users",
            )

    old_agent_id = lead.assigned_agent_id
    lead.assigned_agent_id = payload.assigned_agent_id
    lead.last_activity_at = datetime.now(UTC)

    record_audit_log(
        db,
        action=AuditAction.ASSIGNMENT,
        entity_type="lead",
        entity_id=lead.id,
        actor_id=current_admin.id,
        lead_id=lead.id,
        changes={
            "old_agent_id": str(old_agent_id) if old_agent_id else None,
            "new_agent_id": str(payload.assigned_agent_id) if payload.assigned_agent_id else None,
        },
        request=request,
    )
    await db.commit()
    await db.refresh(lead)
    return LeadRead.model_validate(lead)


@router.get("/audit-logs", response_model=AuditLogListResponse)
async def list_audit_logs(
    actor_id: UUID | None = Query(default=None),
    lead_id: UUID | None = Query(default=None),
    action: AuditAction | None = Query(default=None),
    entity_type: str | None = Query(default=None, max_length=64),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
) -> AuditLogListResponse:
    """Query immutable audit log entries for compliance and activity oversight."""
    filters = []
    if actor_id is not None:
        filters.append(AuditLog.actor_id == actor_id)
    if lead_id is not None:
        filters.append(AuditLog.lead_id == lead_id)
    if action is not None:
        filters.append(AuditLog.action == action)
    if entity_type is not None:
        filters.append(AuditLog.entity_type == entity_type.strip())

    total = int((await db.execute(select(func.count(AuditLog.id)).where(*filters))).scalar_one())
    items_res = await db.execute(
        select(AuditLog)
        .where(*filters)
        .order_by(AuditLog.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    entries = items_res.scalars().all()
    return AuditLogListResponse(
        items=[AuditLogRead.model_validate(item) for item in entries],
        total=total,
    )
