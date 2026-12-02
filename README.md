# Enterprise CRM

Multi-tenant B2B Customer Relationship Management platform built with FastAPI, PostgreSQL 16 (Forced Row-Level Security + `pgvector`), Redis, and Next.js 16 (React 19 + TypeScript).

## Why This Exists

Most multi-tenant SaaS backends enforce isolation solely through application-level `WHERE tenant_id = ...` filters, leaving a single omitted filter or raw query exposed to cross-tenant data leakage. Similarly, most AI-enabled CRMs couple database transactions directly to external LLM calls or let models mutate records without an audit boundary.

This repository demonstrates an isolated reference architecture combining:

- **Database-enforced multi-tenancy**: PostgreSQL `ENABLE` + `FORCE ROW LEVEL SECURITY` on all 22 tenant-scoped tables under a least-privilege `crm_app` (`NOBYPASSRLS`) role, bound per transaction via `SELECT set_config('app.current_tenant_id', :tenant_id, true)`.
- **Tenant-scoped BYOK cryptographic vault**: Customer LLM API keys (Gemini, Claude, OpenAI) encrypted with AES-256-GCM bound to the tenant UUID as Associated Authenticated Data (`AAD`).
- **Zero-I/O segmented AI Copilot with Human-in-the-Loop (HITL)**: Database reads close before outbound HTTP requests to LLM providers; write actions proposed by the AI are stored as `pending_review` proposals and only mutate CRM tables (`tasks`, `deals`) upon explicit approval.

## Architecture Summary

| Layer | Technology | Key Responsibilities |
| :--- | :--- | :--- |
| API & Domain | FastAPI, Python 3.12, SQLAlchemy 2 Async, Pydantic v2 | Auth + refresh rotation, hierarchical RBAC (`admin`, `sales_manager`, `sales_rep`, `readonly`), multi-entity B2B graph (`accounts`, `contacts`, `deals`, `company_affiliations`, `deal_participants`), dynamic custom fields (`min_stage_position` + `X-Stage-Gate-Fields`), multi-currency FX locking, bundled CSV import + atomic batch rollback, pipeline snapshots & waterfall bridge, Win/Loss analytics, RFC 5322 email sync, HITL queue, MCP endpoints |
| Persistence | PostgreSQL 16 + `pgvector` + Alembic | 22 tenant-scoped tables with `FORCE ROW LEVEL SECURITY`, SCD Type 2 `deal_stage_history`, `pipeline_snapshots`, `import_batches`, `entity_audit_logs`, HNSW cosine index (`vector(768)`), `SECURITY DEFINER` pre-auth lookup helpers, transactional `outbox_events` (`SKIP LOCKED`) |
| Caching & Rate Limits | Redis 7 | Sliding-window rate limiting on auth and AI endpoints with in-memory fallback |
| Web Client | Next.js 16.4 (App Router), React 19, Tailwind CSS, IBM Plex | In-memory access token with single silent refresh retry (`httpOnly` cookie), Kanban (HTML5 DnD + inline 1-field Stage-Gate popover + structured Closed-Lost taxonomy) + High-Density Data Grid (`DealDataGrid` with `j`/`k`/`Space` keyboard row navigation, inline editing & USD FX normalization), Slide-over `DealPeekDrawer` with Omnibox slash commands & Rep Playbooks, Executive `/reports` dashboard (Forecast, Waterfall Bridge, Win/Loss Matrix, Risk Radar with Ghosting detection, Attribution), Dry-Run Bundled CSV Importer with 1-click Batch Rollback & Safe CSV Exports, Command Palette (`Ctrl/Cmd+K` live search + `C`/`D`/`/`), `/accounts`, `/tasks`, `/ai`, `/settings/llm-credentials`, Stone & Pine light/dark palette |
| Verification & CI | Pytest + Hypothesis + Vitest + MSW + Trivy + Gitleaks | 89%+ backend coverage locally (48 tests, SQLite + FakeRedis), live Postgres Forced RLS integration test in CI, 82%+ frontend statement / 84%+ line coverage (34 tests) |

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for sequence diagrams, database policies, and failure boundaries.

## LLM Model Selection

The Copilot uses the model configured for the selected provider. Set GEMINI_MODEL, ANTHROPIC_MODEL, or OPENAI_MODEL in the backend environment to override the defaults shown in .env.example. These model settings apply to both tenant BYOK credentials and global provider keys.

## Quickstart (Docker Compose)

1. Copy the environment template and adjust values if deploying beyond localhost:

```bash
cp .env.example .env
```

2. Build and start PostgreSQL (`pgvector:pg16`), Redis, the one-shot `migrate` job (role bootstrap + `alembic upgrade head`), FastAPI, and Next.js:

```bash
docker compose up -d --build
```

3. Optionally seed the idempotent demo workspace (`acme-corp`):

```bash
docker compose exec backend python -m src.core.seed
```

Seeded demo accounts (development only):
- Admin: `admin@acme.io` / `DemoAdmin123!` (workspace slug: `acme-corp`)
- Sales Rep: `rep@acme.io` / `DemoRep123!`

Endpoints:
- Frontend UI: `http://localhost:3000`
- Backend API & Swagger UI (non-production): `http://localhost:8000/docs`
- Healthcheck: `http://localhost:8000/health`

## Local Development Setup

### Backend (`backend/`)

Requires Python 3.12+ and PostgreSQL 16 with `pgvector` (or SQLite via tests).

```bash
cd backend
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
python -m src.core.db_bootstrap   # creates/updates the crm_app role (needs MIGRATION_DATABASE_URL + CRM_APP_DB_PASSWORD)
alembic upgrade head
python -m src.core.seed
uvicorn src.main:app --reload --port 8000
```

### Frontend (`frontend/`)

Requires Node.js 22+.

```bash
cd frontend
npm ci
NEXT_PUBLIC_API_URL=http://localhost:8000/api/v1 npm run dev
```

## Verification & Quality Gates

### Backend Checks

```bash
cd backend
ruff check src tests
mypy src
bandit -r src -ll
pip-audit --desc on
pytest --cov=src --cov-report=term-missing --cov-fail-under=80
```

To execute the live PostgreSQL tests (`tests/test_postgres_rls_integration.py` and `tests/test_postgres_schema_invariants.py`) locally instead of skipping them, migrate a database and point `TEST_POSTGRES_URL` at it using the non-superuser `crm_app` role. `TEST_MIGRATION_POSTGRES_URL` additionally enables the role-rotation test:

```bash
TEST_POSTGRES_URL="postgresql+asyncpg://crm_app:crm_app_dev_pass@localhost:5432/crm_enterprise_db" \
TEST_MIGRATION_POSTGRES_URL="postgresql+asyncpg://crm_user:crm_secure_pass@localhost:5432/crm_enterprise_db" \
CRM_APP_DB_PASSWORD="crm_app_dev_pass" pytest
```

### Frontend Checks

```bash
cd frontend
npm audit --audit-level=moderate
npm run typecheck
npm run lint
npm run test:coverage
npm run build
```

## Project Layout

```text
.
├── .github/workflows/ci.yml   # Gitleaks, Ruff/Mypy/Bandit/pip-audit/Pytest+Postgres RLS, Next/Vitest, Docker + Trivy
├── backend/
│   ├── alembic/               # Schema migrations: the only source of truth for the database schema
│   ├── src/
│   │   ├── api/v1/            # auth, contacts, deals, accounts, communications, custom_fields, analytics, data_transfer, ai_copilot, llm_credentials, mcp
│   │   ├── core/              # config, database (RLS), security (AES-GCM/bcrypt/JWT), logging, rate_limit
│   │   ├── models/            # Portable SQLAlchemy 2 models (PostgreSQL + SQLite test variants)
│   │   ├── schemas/           # Strict Pydantic v2 contracts
│   │   └── services/          # ai_service, analytics_service, audit_service, auth_service, currency_service, custom_fields_service, data_transfer_service, email_sync_service, embedding_service, outbox_service, pipeline_service, rbac_service, mcp_crm_server
│   ├── tests/                 # Unit, property-based (Hypothesis), API, analytics/migration, and Postgres RLS integration tests
│   ├── Dockerfile
│   └── pyproject.toml
├── docs/
│   └── ARCHITECTURE.md
├── frontend/
│   ├── src/
│   │   ├── __tests__/         # Vitest + Testing Library + MSW integration, reports & design-system test suite
│   │   ├── app/               # App Router pages (/login, /deals, /reports, /contacts, /accounts, /tasks, /ai, /settings/llm-credentials)
│   │   ├── components/        # AppShell, CommandPalette, DealKanbanBoard, DealDataGrid, DealPeekDrawer, RevenueReportsDashboard, CsvImportModal, ContactForm, LLMCredentialsManager
│   │   └── lib/               # Typed API client with Decimal normalization & silent refresh retry
│   ├── Dockerfile
│   └── package.json
├── CHANGELOG.md
└── docker-compose.yml
```

## Known Limitations & Trade-offs

- **Offline / Deterministic Vector Embeddings**: `embedding_service.py` generates deterministic normalized 768-dimensional vectors derived via cryptographic hashing (`SHA-256` token projection) rather than calling a remote embedding endpoint on every contact write. This guarantees zero external API failures during CI, offline local development, and bulk seeding, while exercising the real PostgreSQL `pgvector` HNSW cosine operator (`<=>`). Production deployments seeking semantic synonym recall should swap `compute_deterministic_embedding()` for a batched provider call in the Outbox worker.
- **Outbox Worker Execution**: Domain events are recorded atomically in `outbox_events` and claimed via `SELECT ... FOR UPDATE SKIP LOCKED` in `outbox_service.py`, ready to be invoked by a scheduled worker or webhook dispatcher; no separate background scheduler daemon is spawned inside the web worker containers.
- **Session Persistence on Page Reload**: Access tokens are kept strictly in JavaScript memory (mitigating XSS exfiltration of bearer tokens via `localStorage`), paired with an `httpOnly` refresh cookie (`Path=/api/v1/auth`). In cross-origin local development (`localhost:3000` -> `localhost:8000`) or browsers blocking third-party cookies in production, both origin hosts should share a parent site behind a reverse proxy or BFF.
- **SQLite vs. PostgreSQL Parity in Local Runs**: When `TEST_POSTGRES_URL` is unset, `tests/test_postgres_rls_integration.py` is skipped cleanly because SQLite lacks PostgreSQL RLS and `pgvector` operators; full Forced RLS verification executes inside GitHub Actions against `pgvector/pgvector:pg16`.
- **Static Reference FX Table**: `currency_service.py` ships with deterministic fallback USD conversion rates (`USD`, `EUR`, `GBP`, `MXN`, `COP`, `BRL`, `CAD`) when callers do not pass an explicit `exchange_rate_to_usd`. Closed deals lock their FX rate permanently (`409 Conflict` on mutation), but live daily treasury feed ingestion (e.g., ECB/OpenExchangeRates) must be wired in production deployments requiring automated spot updates.

## Contributing, Security & License

- Contributions: read [CONTRIBUTING.md](CONTRIBUTING.md) and the [Code of Conduct](CODE_OF_CONDUCT.md) first.
- Vulnerabilities: report them privately as described in [SECURITY.md](SECURITY.md), not in public issues.
- License: [PolyForm Noncommercial 1.0.0](LICENSE). You may use, modify, and share the code for noncommercial purposes (personal use, study, research, hobby projects, and noncommercial organizations). Commercial use requires separate permission from the maintainer. This is a source-available license, not an OSI-approved open source license, so GitHub may show it as "Other".
