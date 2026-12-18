# Project: Custom AI-Powered Loan Distribution CRM

You are a senior full-stack Python & React engineer. Help me build a production-ready, code-first, cloud-hosted **AI-Powered Loan Distribution CRM** for my finance company.

## 1. Core Tech Stack (Strict — do not substitute)
- **Backend:** Python 3.12, **FastAPI**, **Pydantic v2** (strict schemas & validation)
- **Database:** **PostgreSQL** with **SQLAlchemy 2.0 (async)** and **Alembic** migrations
- **Background Jobs:** **Redis + Celery** (for heavy AI OCR, bank statement analysis, and call transcription) — keep routes thin and non-blocking
- **File Storage:** **S3-compatible private object storage** (Cloudflare R2 / AWS S3 via `boto3`) with short-lived pre-signed URLs (never store raw PDFs/images in Postgres)
- **AI Layer:** OpenAI SDK (`gpt-4o-mini` / vision-capable models) with structured JSON outputs + Pydantic parsing
- **Frontend:** **Next.js (App Router)**, TypeScript, **Tailwind CSS**
- **Infra:** **Docker** + `docker-compose.yml` (API, Worker, Redis, Postgres) ready for cloud deployment

## 2. Project Folder Structure
Create and follow this modular monolith layout:
```text
loan-crm/
├── docker-compose.yml
├── Dockerfile
├── alembic.ini
├── requirements.txt
├── .env.example
├── backend/
│   └── app/
│       ├── main.py                 # FastAPI app, lifespan DB pool, CORS, /healthz, /readyz
│       ├── core/
│       │   ├── config.py           # Pydantic BaseSettings loading .env
│       │   ├── database.py         # Async SQLAlchemy engine, sessionmaker, get_db()
│       │   └── security.py         # JWT auth, password hashing, RBAC (admin, agent, reception)
│       ├── models/                 # SQLAlchemy 2.0 ORM models
│       │   ├── user.py
│       │   ├── lead.py
│       │   ├── document.py
│       │   ├── lender.py
│       │   └── audit_log.py
│       ├── schemas/                # Pydantic v2 request/response schemas
│       │   ├── user.py
│       │   ├── lead.py
│       │   ├── document.py
│       │   └── eligibility.py
│       ├── services/               # Pure business logic (keep routes thin)
│       │   ├── eligibility.py      # Deterministic FOIR / LTV / income math (NO LLM math)
│       │   ├── parser.py           # Indian currency parser ("65k", "1.2L", "1.5 cr") & phone validator
│       │   ├── ocr_service.py      # Vision LLM extraction for PAN, Aadhaar, salary slips, paper forms
│       │   ├── bank_analyzer.py    # Bank statement summary (salary credits, AMB, EMIs, bounces)
│       │   ├── lender_matcher.py   # Rule filter + RAG policy matching engine
│       │   ├── storage.py          # Private S3/R2 upload & pre-signed URL generator
│       │   └── cam_generator.py    # One-click Credit Appraisal Memo (CAM) PDF builder
│       ├── api/routes/
│       │   ├── auth.py             # Login, token refresh, staff management
│       │   ├── leads.py            # CRUD, filters, walk-in QR endpoint, quick reception add
│       │   ├── webhooks.py         # Meta WhatsApp Cloud API & Instagram Graph API webhooks
│       │   ├── documents.py        # Upload, pre-signed view URL, approve/verify queue
│       │   └── analytics.py        # Manager dashboard stats & idle-lead alerts
│       └── workers/
│           ├── celery_app.py
│           └── tasks.py            # process_document_ocr(), analyze_bank_statement(), transcribe_call()
└── frontend/                       # Next.js App Router + Tailwind CSS
    └── src/app/
        ├── login/
        ├── dashboard/              # Pipeline overview & KPI cards
        ├── leads/                  # Filterable table + Lead Detail view
        ├── review-queue/           # Side-by-side paper form photo vs. AI-extracted fields
        ├── walk-in/                # Public mobile-friendly QR form for office visitors
        └── analytics/              # Source ROI, conversion funnel, agent performance
