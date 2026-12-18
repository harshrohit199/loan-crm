"""SQLAlchemy ORM models package (imported by Alembic for metadata discovery)."""

from app.models.audit_log import AuditAction, AuditLog
from app.models.document import Document, DocumentType, OCRStatus, VerificationStatus
from app.models.lender import Lender, LenderType
from app.models.lead import EmploymentType, Lead, LeadSource, LeadStage, LoanType
from app.models.user import User, UserRole

__all__ = [
    "AuditAction",
    "AuditLog",
    "Document",
    "DocumentType",
    "EmploymentType",
    "Lead",
    "LeadSource",
    "LeadStage",
    "Lender",
    "LenderType",
    "LoanType",
    "OCRStatus",
    "User",
    "UserRole",
    "VerificationStatus",
]
