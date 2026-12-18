"""Lead management, walk-in QR intake, and private R2 document routes."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
    status,
)
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database import get_db
from app.core.security import require_agent_or_admin, require_any_staff
from app.models.audit_log import AuditAction
from app.models.document import Document, DocumentType, OCRStatus, VerificationStatus
from app.models.lead import Lead, LeadSource, LeadStage, LoanType
from app.models.user import User, UserRole
from app.schemas.document import (
    DocumentListResponse,
    DocumentPresignedURLResponse,
    DocumentRead,
)
from app.schemas.lead import (
    LeadCreate,
    LeadDetailRead,
    LeadListResponse,
    LeadRead,
    LeadStageUpdate,
    LeadUpdate,
    WalkInLeadCreate,
)
from app.services.audit import record_audit_log
from app.services.eligibility import compute_lead_eligibility_snapshot
from app.services.parser import try_parse_indian_currency, validate_indian_phone
from app.services.storage import (
    StorageConfigurationError,
    StorageOperationError,
    storage_service,
)

router = APIRouter(prefix="/leads", tags=["Leads"])

MAX_UPLOAD_BYTES = 20 * 1024 * 1024  # 20 MB
ALLOWED_UPLOAD_MIME_TYPES: frozenset[str] = frozenset(
    {
        "application/pdf",
        "image/jpeg",
        "image/png",
        "image/webp",
        "image/heic",
        "audio/mpeg",
        "audio/mp4",
        "audio/wav",
        "audio/ogg",
    }
)


async def _get_lead_with_access_check(
    db: AsyncSession,
    lead_id: UUID,
    current_user: User,
    *,
    load_agent: bool = False,
) -> Lead:
    stmt = select(Lead).where(Lead.id == lead_id)
    if load_agent:
        stmt = stmt.options(selectinload(Lead.assigned_agent))
    result = await db.execute(stmt)
    lead = result.scalar_one_or_none()
    if lead is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lead not found")

    if current_user.role == UserRole.AGENT and lead.assigned_agent_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this lead",
        )
    return lead


def _apply_eligibility_snapshot(lead: Lead) -> None:
    snapshot = compute_lead_eligibility_snapshot(
        monthly_income=lead.monthly_income,
        existing_monthly_emi=lead.existing_monthly_emi,
        requested_amount=lead.requested_amount,
        loan_type=lead.loan_type,
        employment_type=lead.employment_type,
        tenure_months=lead.tenure_months,
        property_value=lead.property_value,
        cibil_score=lead.cibil_score,
    )
    if snapshot is not None:
        lead.foir_percent = snapshot.foir_percent
        lead.ltv_percent = snapshot.ltv_percent
        lead.max_eligible_amount = snapshot.max_eligible_amount


@router.post("/walk-in", response_model=LeadRead, status_code=status.HTTP_201_CREATED)
async def create_walk_in_lead(
    payload: WalkInLeadCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> LeadRead:
    """Public QR intake endpoint for office walk-in visitors (no auth required)."""
    try:
        normalized_phone = validate_indian_phone(payload.phone)
        requested_amount = payload.requested_amount or try_parse_indian_currency(
            payload.requested_amount_text,
            allow_zero=False,
        )
        monthly_income = try_parse_indian_currency(
            payload.monthly_income_text,
            allow_zero=True,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    lead = Lead(
        full_name=payload.full_name,
        phone=normalized_phone,
        email=str(payload.email) if payload.email else None,
        city=payload.city,
        loan_type=payload.loan_type,
        employment_type=payload.employment_type,
        requested_amount=requested_amount,
        monthly_income=monthly_income,
        existing_monthly_emi=0,
        source=LeadSource.WALK_IN_QR,
        stage=LeadStage.NEW,
        notes=payload.notes,
        raw_intake_payload=payload.model_dump(mode="json"),
    )
    _apply_eligibility_snapshot(lead)

    db.add(lead)
    await db.flush()
    record_audit_log(
        db,
        action=AuditAction.CREATE,
        entity_type="lead",
        entity_id=lead.id,
        lead_id=lead.id,
        changes={"source": LeadSource.WALK_IN_QR.value},
        request=request,
    )
    await db.commit()
    await db.refresh(lead)
    return LeadRead.model_validate(lead)


@router.post("", response_model=LeadRead, status_code=status.HTTP_201_CREATED)
async def create_lead(
    payload: LeadCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_any_staff),
) -> LeadRead:
    """Create a lead manually from reception, agent, or admin workspaces."""
    assigned_agent_id = payload.assigned_agent_id
    if current_user.role == UserRole.AGENT:
        if assigned_agent_id is not None and assigned_agent_id != current_user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Agents cannot assign new leads to other staff members",
            )
        assigned_agent_id = current_user.id
    elif assigned_agent_id is not None:
        agent_res = await db.execute(select(User).where(User.id == assigned_agent_id))
        target_agent = agent_res.scalar_one_or_none()
        if target_agent is None or not target_agent.is_active:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Assigned agent does not exist or is inactive",
            )

    default_source = (
        LeadSource.RECEPTION
        if current_user.role == UserRole.RECEPTION and payload.source == LeadSource.MANUAL
        else payload.source
    )

    lead = Lead(
        full_name=payload.full_name,
        phone=payload.phone,
        alternate_phone=payload.alternate_phone,
        email=str(payload.email) if payload.email else None,
        city=payload.city,
        pincode=payload.pincode,
        pan_number=payload.pan_number,
        aadhaar_last4=payload.aadhaar_last4,
        date_of_birth=payload.date_of_birth,
        source=default_source,
        stage=LeadStage.NEW,
        loan_type=payload.loan_type,
        employment_type=payload.employment_type,
        employer_or_business_name=payload.employer_or_business_name,
        requested_amount=payload.requested_amount,
        monthly_income=payload.monthly_income,
        existing_monthly_emi=payload.existing_monthly_emi,
        property_value=payload.property_value,
        tenure_months=payload.tenure_months,
        cibil_score=payload.cibil_score,
        assigned_agent_id=assigned_agent_id,
        external_source_id=payload.external_source_id,
        notes=payload.notes,
    )
    _apply_eligibility_snapshot(lead)

    db.add(lead)
    await db.flush()
    record_audit_log(
        db,
        action=AuditAction.CREATE,
        entity_type="lead",
        entity_id=lead.id,
        actor_id=current_user.id,
        lead_id=lead.id,
        changes={"source": default_source.value, "loan_type": lead.loan_type.value},
        request=request,
    )
    await db.commit()
    await db.refresh(lead)
    return LeadRead.model_validate(lead)


@router.get("", response_model=LeadListResponse)
async def list_leads(
    stage: LeadStage | None = Query(default=None),
    source: LeadSource | None = Query(default=None),
    loan_type: LoanType | None = Query(default=None),
    assigned_agent_id: UUID | None = Query(default=None),
    search: str | None = Query(default=None, min_length=1, max_length=100),
    idle_hours: int | None = Query(default=None, ge=1, le=8760),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_any_staff),
) -> LeadListResponse:
    """List and filter leads with role-based visibility scoping."""
    filters = []
    if current_user.role == UserRole.AGENT:
        filters.append(Lead.assigned_agent_id == current_user.id)
    elif assigned_agent_id is not None:
        filters.append(Lead.assigned_agent_id == assigned_agent_id)

    if stage is not None:
        filters.append(Lead.stage == stage)
    if source is not None:
        filters.append(Lead.source == source)
    if loan_type is not None:
        filters.append(Lead.loan_type == loan_type)
    if idle_hours is not None:
        cutoff = datetime.now(UTC) - timedelta(hours=idle_hours)
        filters.append(Lead.last_activity_at < cutoff)
    if search:
        pattern = f"%{search.strip()}%"
        filters.append(
            or_(
                Lead.full_name.ilike(pattern),
                Lead.phone.ilike(pattern),
                Lead.reference_code.ilike(pattern),
                Lead.email.ilike(pattern),
                Lead.pan_number.ilike(pattern),
            )
        )

    count_stmt = select(func.count(Lead.id)).where(*filters)
    total = int((await db.execute(count_stmt)).scalar_one())

    items_stmt = (
        select(Lead)
        .where(*filters)
        .order_by(Lead.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    leads = (await db.execute(items_stmt)).scalars().all()

    return LeadListResponse(
        items=[LeadRead.model_validate(item) for item in leads],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/{lead_id}", response_model=LeadDetailRead)
async def get_lead(
    lead_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_any_staff),
) -> LeadDetailRead:
    """Fetch a single lead detail view with assigned agent summary."""
    lead = await _get_lead_with_access_check(
        db, lead_id, current_user, load_agent=True
    )
    return LeadDetailRead.model_validate(lead)


@router.patch("/{lead_id}", response_model=LeadRead)
async def update_lead(
    lead_id: UUID,
    payload: LeadUpdate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_any_staff),
) -> LeadRead:
    """Partially update lead profile, KYC summary, or financial figures."""
    lead = await _get_lead_with_access_check(db, lead_id, current_user)
    updates = payload.model_dump(exclude_unset=True)
    if not updates:
        return LeadRead.model_validate(lead)

    changes: dict[str, Any] = {}
    for field, new_value in updates.items():
        if field == "email" and new_value is not None:
            new_value = str(new_value)
        old_value = getattr(lead, field)
        if old_value != new_value:
            changes[field] = {
                "old": str(old_value) if old_value is not None else None,
                "new": str(new_value) if new_value is not None else None,
            }
            setattr(lead, field, new_value)

    if changes:
        lead.last_activity_at = datetime.now(UTC)
        _apply_eligibility_snapshot(lead)
        record_audit_log(
            db,
            action=AuditAction.UPDATE,
            entity_type="lead",
            entity_id=lead.id,
            actor_id=current_user.id,
            lead_id=lead.id,
            changes=changes,
            request=request,
        )
        await db.commit()
        await db.refresh(lead)

    return LeadRead.model_validate(lead)


@router.patch("/{lead_id}/stage", response_model=LeadRead)
async def update_lead_stage(
    lead_id: UUID,
    payload: LeadStageUpdate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_agent_or_admin),
) -> LeadRead:
    """Transition a lead to a new pipeline stage."""
    lead = await _get_lead_with_access_check(db, lead_id, current_user)
    old_stage = lead.stage
    if old_stage != payload.stage:
        lead.stage = payload.stage
        lead.last_activity_at = datetime.now(UTC)
        record_audit_log(
            db,
            action=AuditAction.STAGE_CHANGE,
            entity_type="lead",
            entity_id=lead.id,
            actor_id=current_user.id,
            lead_id=lead.id,
            changes={
                "old_stage": old_stage.value,
                "new_stage": payload.stage.value,
                "reason": payload.reason,
            },
            request=request,
        )
        await db.commit()
        await db.refresh(lead)
    return LeadRead.model_validate(lead)


@router.post(
    "/{lead_id}/documents",
    response_model=DocumentRead,
    status_code=status.HTTP_201_CREATED,
)
async def upload_lead_document(
    lead_id: UUID,
    request: Request,
    document_type: DocumentType = Form(...),
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_any_staff),
) -> DocumentRead:
    """Upload a borrower image/PDF/audio file to private R2 storage and index metadata."""
    lead = await _get_lead_with_access_check(db, lead_id, current_user)

    content_type = (file.content_type or "application/octet-stream").lower()
    if content_type not in ALLOWED_UPLOAD_MIME_TYPES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"Unsupported file type: {content_type}",
        )

    raw_bytes = await file.read()
    file_size = len(raw_bytes)
    if file_size == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty",
        )
    if file_size > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds maximum size of {MAX_UPLOAD_BYTES // (1024 * 1024)} MB",
        )

    original_filename = file.filename or f"{document_type.value}.bin"
    object_key = storage_service.build_object_key(
        lead_id=lead.id,
        document_type=document_type.value,
        filename=original_filename,
    )

    try:
        bucket, key = await storage_service.upload_bytes(
            key=object_key,
            data=raw_bytes,
            content_type=content_type,
            metadata={
                "lead_id": str(lead.id),
                "document_type": document_type.value,
            },
        )
    except StorageConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except StorageOperationError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc

    doc = Document(
        lead_id=lead.id,
        uploaded_by_id=current_user.id,
        document_type=document_type,
        original_filename=original_filename[:255],
        mime_type=content_type,
        file_size_bytes=file_size,
        s3_key=key,
        s3_bucket=bucket,
        ocr_status=OCRStatus.PENDING,
        verification_status=VerificationStatus.PENDING_REVIEW,
    )
    lead.last_activity_at = datetime.now(UTC)

    db.add(doc)
    await db.flush()
    record_audit_log(
        db,
        action=AuditAction.DOC_UPLOAD,
        entity_type="document",
        entity_id=doc.id,
        actor_id=current_user.id,
        lead_id=lead.id,
        changes={
            "document_type": document_type.value,
            "original_filename": doc.original_filename,
            "file_size_bytes": file_size,
        },
        request=request,
    )
    await db.commit()
    await db.refresh(doc)
    return DocumentRead.model_validate(doc)


@router.get("/{lead_id}/documents", response_model=DocumentListResponse)
async def list_lead_documents(
    lead_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_any_staff),
) -> DocumentListResponse:
    """List all uploaded documents for a lead."""
    await _get_lead_with_access_check(db, lead_id, current_user)
    result = await db.execute(
        select(Document)
        .where(Document.lead_id == lead_id)
        .order_by(Document.created_at.desc())
    )
    docs = result.scalars().all()
    return DocumentListResponse(
        items=[DocumentRead.model_validate(doc) for doc in docs],
        total=len(docs),
    )


@router.get(
    "/{lead_id}/documents/{document_id}/presigned-url",
    response_model=DocumentPresignedURLResponse,
)
@router.get(
    "/{lead_id}/documents/{document_id}/url",
    response_model=DocumentPresignedURLResponse,
    include_in_schema=False,
)
async def get_document_presigned_url(
    lead_id: UUID,
    document_id: UUID,
    expires_in: int | None = Query(default=None, ge=60, le=3600),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_any_staff),
) -> DocumentPresignedURLResponse:
    """Generate a short-lived pre-signed download URL for a private R2 document."""
    await _get_lead_with_access_check(db, lead_id, current_user)
    result = await db.execute(
        select(Document).where(Document.id == document_id, Document.lead_id == lead_id)
    )
    doc = result.scalar_one_or_none()
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found",
        )

    try:
        url, ttl = await storage_service.generate_presigned_download_url(
            key=doc.s3_key,
            bucket=doc.s3_bucket,
            expires_in=expires_in,
            download_filename=doc.original_filename,
        )
    except StorageConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except StorageOperationError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc

    return DocumentPresignedURLResponse(
        document_id=doc.id,
        url=url,
        expires_in_seconds=ttl,
    )
