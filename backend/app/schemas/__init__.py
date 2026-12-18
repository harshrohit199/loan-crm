"""Pydantic v2 request and response schemas."""

from app.schemas.document import (
    DocumentCreate,
    DocumentListResponse,
    DocumentOCRUpdate,
    DocumentPresignedURLResponse,
    DocumentRead,
    DocumentVerifyRequest,
)
from app.schemas.eligibility import (
    EligibilityRequest,
    EligibilityResult,
    LenderMatchItem,
    LenderMatchResponse,
)
from app.schemas.lead import (
    LeadAssignRequest,
    LeadCreate,
    LeadDetailRead,
    LeadListResponse,
    LeadRead,
    LeadStageUpdate,
    LeadUpdate,
    WalkInLeadCreate,
)
from app.schemas.lender import (
    AuditLogListResponse,
    AuditLogRead,
    LenderCreate,
    LenderRead,
    LenderUpdate,
)
from app.schemas.user import (
    LoginRequest,
    RefreshTokenRequest,
    TokenPayload,
    TokenResponse,
    UserCreate,
    UserRead,
    UserSummary,
    UserUpdate,
)

__all__ = [
    "AuditLogListResponse",
    "AuditLogRead",
    "DocumentCreate",
    "DocumentListResponse",
    "DocumentOCRUpdate",
    "DocumentPresignedURLResponse",
    "DocumentRead",
    "DocumentVerifyRequest",
    "EligibilityRequest",
    "EligibilityResult",
    "LeadAssignRequest",
    "LeadCreate",
    "LeadDetailRead",
    "LeadListResponse",
    "LeadRead",
    "LeadStageUpdate",
    "LeadUpdate",
    "LenderCreate",
    "LenderMatchItem",
    "LenderMatchResponse",
    "LenderRead",
    "LenderUpdate",
    "LoginRequest",
    "RefreshTokenRequest",
    "TokenPayload",
    "TokenResponse",
    "UserCreate",
    "UserRead",
    "UserSummary",
    "UserUpdate",
    "WalkInLeadCreate",
]
