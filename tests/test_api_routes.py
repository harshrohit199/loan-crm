"""API route tests covering health probes, n8n Instagram webhook, walk-in, and RBAC."""

from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock
import uuid

from fastapi.testclient import TestClient
import pytest

from app.core.config import settings
from app.core.database import get_db
from app.core.security import create_access_token, get_current_user
from app.main import app
from app.models.lead import LeadSource, LeadStage, LoanType
from app.models.user import User, UserRole


def _make_fake_db() -> AsyncMock:
    db = AsyncMock()
    db.add = MagicMock()

    async def _refresh(obj: object) -> None:
        now = datetime.now(UTC)
        if getattr(obj, "id", None) is None:
            setattr(obj, "id", uuid.uuid4())
        if getattr(obj, "reference_code", None) is None and hasattr(obj, "reference_code"):
            setattr(obj, "reference_code", f"LD-{uuid.uuid4().hex[:8].upper()}")
        if getattr(obj, "created_at", None) is None:
            setattr(obj, "created_at", now)
        if getattr(obj, "updated_at", None) is None:
            setattr(obj, "updated_at", now)
        if getattr(obj, "last_activity_at", None) is None and hasattr(obj, "last_activity_at"):
            setattr(obj, "last_activity_at", now)

    db.refresh = AsyncMock(side_effect=_refresh)
    db.flush = AsyncMock()
    db.commit = AsyncMock()
    db.rollback = AsyncMock()
    return db


@pytest.fixture
def client() -> TestClient:
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


class TestHealthProbes:
    def test_healthz_returns_ok(self, client: TestClient) -> None:
        resp = client.get("/healthz")
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"

    def test_readyz_returns_200_when_db_ok(self, client: TestClient) -> None:
        fake_db = _make_fake_db()

        async def _override_db() -> AsyncGenerator[AsyncMock, None]:
            yield fake_db

        app.dependency_overrides[get_db] = _override_db
        resp = client.get("/readyz")
        assert resp.status_code == 200
        assert resp.json() == {"status": "ready", "database": "connected"}

    def test_readyz_returns_503_when_db_down(self, client: TestClient) -> None:
        fake_db = _make_fake_db()
        fake_db.execute = AsyncMock(side_effect=RuntimeError("connection refused"))

        async def _override_db() -> AsyncGenerator[AsyncMock, None]:
            yield fake_db

        app.dependency_overrides[get_db] = _override_db
        resp = client.get("/readyz")
        assert resp.status_code == 503
        assert resp.json()["status"] == "unavailable"


class TestN8nInstagramWebhook:
    def test_rejects_missing_or_invalid_api_key(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(settings, "N8N_WEBHOOK_API_KEY", "super-secret-n8n-key")
        resp = client.post(
            "/api/webhooks/n8n/instagram",
            json={"name": "Aarav Sharma", "phone": "9876543210", "loan_type": "personal"},
        )
        assert resp.status_code == 401

        resp_wrong = client.post(
            "/api/webhooks/n8n/instagram",
            headers={"X-API-Key": "wrong-key"},
            json={"name": "Aarav Sharma", "phone": "9876543210", "loan_type": "personal"},
        )
        assert resp_wrong.status_code == 401

    def test_accepts_valid_api_key_and_computes_eligibility(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(settings, "N8N_WEBHOOK_API_KEY", "super-secret-n8n-key")
        fake_db = _make_fake_db()

        async def _override_db() -> AsyncGenerator[AsyncMock, None]:
            yield fake_db

        app.dependency_overrides[get_db] = _override_db

        resp = client.post(
            "/api/webhooks/n8n/instagram",
            headers={"X-API-Key": "super-secret-n8n-key"},
            json={
                "name": "Priya Nair",
                "phone": "+91 98765 43210",
                "loan_type": "Home Loan",
                "instagram_user_id": "ig_12345",
                "eligibility_criteria": {
                    "monthly_income": "1.2L",
                    "requested_amount": "50L",
                    "existing_monthly_emi": "10k",
                    "cibil_score": 780,
                },
            },
        )
        assert resp.status_code == 201
        body = resp.json()
        assert body["lead"]["source"] == LeadSource.INSTAGRAM.value
        assert body["lead"]["stage"] == LeadStage.NEW.value
        assert body["lead"]["loan_type"] == LoanType.HOME_LOAN.value
        assert body["lead"]["phone"] == "+919876543210"
        assert body["eligibility"] is not None
        assert body["eligibility"]["is_eligible"] is True


class TestWalkInAndAdminRBAC:
    def test_walk_in_qr_endpoint_parses_indian_currency(self, client: TestClient) -> None:
        fake_db = _make_fake_db()

        async def _override_db() -> AsyncGenerator[AsyncMock, None]:
            yield fake_db

        app.dependency_overrides[get_db] = _override_db

        resp = client.post(
            "/api/leads/walk-in",
            json={
                "full_name": "Rohan Verma",
                "phone": "9811122233",
                "loan_type": "business_loan",
                "requested_amount_text": "15L",
                "monthly_income_text": "1.5L",
                "city": "Mumbai",
            },
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["source"] == LeadSource.WALK_IN_QR.value
        assert data["phone"] == "+919811122233"
        assert data["requested_amount"] == "1500000.00"
        assert data["monthly_income"] == "150000.00"

    def test_admin_routes_reject_non_admin_user(self, client: TestClient) -> None:
        agent_user = User(
            id=uuid.uuid4(),
            email="agent@example.com",
            full_name="Loan Agent",
            hashed_password="x",
            role=UserRole.AGENT,
            is_active=True,
        )

        async def _override_current_user() -> User:
            return agent_user

        app.dependency_overrides[get_current_user] = _override_current_user
        token = create_access_token(subject=agent_user.id, role=UserRole.AGENT)

        resp = client.get(
            "/api/admin/users",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 403
