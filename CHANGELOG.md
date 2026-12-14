# Changelog

All notable changes to Enterprise CRM are documented in this file following [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) conventions.

## [Unreleased]

### Security
- Log redaction now walks nested dicts, lists and tuples, redacting sensitive keys at any depth, and scrubs `sk-...`, `AIza...` and `Bearer ...` credentials from every string value, including exception messages passed as `error=str(exc)`. The caller's objects are copied, not modified.
- Record visibility (`owner_only` / `team`) is now enforced on every route that returns tenant data: deal sub-resources, task list and updates, analytics, CSV export, MCP tools and copilot search/summarize. `readonly` users can no longer export, and tasks validate the linked records and assignee.
- Role, team and active status are read from the database on each request, so demotions and deactivations apply to tokens already issued.
- Login is rate-limited per account (10 attempts / 15 min) in addition to per IP; copilot limits are per user. `FORWARDED_ALLOW_IPS` is documented for deployments behind a proxy.
- The `crm_app` database password is no longer committed: `python -m src.core.db_bootstrap` provisions and rotates it from `CRM_APP_DB_PASSWORD`, which must be non-default in staging/production.
- Frontend dev dependency `cross-spawn` updated to 7.1.2 for GHSA-ghv9-86vm-4v8m (command injection on Windows when spawning batch files).
- The backend runtime image now applies pending Debian security updates (`apt-get upgrade`), and CI always rebuilds the runtime stage of both images so Trivy scans current OS patches instead of a cached layer.
- The `tenants` table is under forced RLS (migration `0004`): `crm_app` only sees and updates the bound workspace and can no longer delete workspaces. Registration and login by slug resolve the workspace through the new `lookup_tenant_by_slug` function.
- A sales rep can only roll back CSV import batches they created; `admin` and `sales_manager` can still roll back any batch. A colleague's batch answers `404`.
- `users.role` only accepts `admin`, `sales_manager`, `sales_rep` or `readonly` (constraint `ck_users_role`, migration `0005`), so an unknown role can no longer reach the permission checks.
- Company affiliation endpoints (`/contacts/{id}/affiliations`, `/accounts/{id}/affiliations`) and `/ai/proposals` now enforce workspace `record_visibility_mode` (`owner_only` / `team`) consistently.
- `sanitize_user_input_for_llm` now flags XML framing tags such as `</crm_interaction_content>` as suspicious, so `ai_audit_logs.is_safe_eval` is false for them, and strips tags with whitespace, attributes or a self-closing slash (for example `<system role="root">` or `<system/>`) instead of only escaping them.

### Changed
- Contact `email` is now optional (`NULL` allowed), stored lowercase, and enforced case-insensitively unique only among non-deleted contacts (`uq_tenant_contact_email_active`, migration `0006`).
- Unified interaction timelines on contacts and accounts now paginate with SQL keyset queries (`fetch_interaction_timeline_page`), and `cf_key` custom-field filters execute directly in PostgreSQL JSONB queries when possible.
- Relicensed the project from PolyForm Noncommercial 1.0.0 to `AGPL-3.0-only`, with a separate commercial license available from the maintainer (`LICENSING.md`). Contribution terms in `CONTRIBUTING.md` now include the grant needed to offer contributions under both licenses.
- Alembic is the only schema source. `database/schema.sql` was removed and Docker Compose runs a one-shot `migrate` service (`db_bootstrap` + `alembic upgrade head`) before the backend starts.
- The AI copilot and BYOK vault are disabled by default behind `FEATURE_AI_COPILOT` / `NEXT_PUBLIC_FEATURE_AI_COPILOT`; `litellm` moved to the optional `requirements-ai.txt`.
- Backend dependencies are locked with hashes (`requirements*.in` → `requirements*.txt`) and installed with `--require-hashes` in Docker and CI.
- IBM Plex fonts are self-hosted, so `next build` no longer needs network access to Google Fonts.
- Repository line endings are normalized to LF via `.gitattributes`.

### Added
- Structured `error_code` taxonomy in every HTTP, domain, and validation JSON response (`exceptions.py`), translated on the frontend per user locale.
- Teams CRUD (`/api/v1/teams`), user lifecycle administration (`/api/v1/users`), single-use SMTP email invitations (`/users/invite`, `/auth/accept-invite`), anti-enumeration password reset (`/auth/forgot-password`, `/auth/reset-password`), per-user `locale` preference (`es`/`en`), and `LAST_ADMIN_PROTECTED` protection (migration `0007`).
- Lead lifecycle tracking (`contacts.lead_status` + `CHECK` constraints `ck_contacts_lead_status` / `ck_contacts_lifecycle_stage`, migration `0008`) and atomic `POST /api/v1/contacts/{id}/qualify` conversion into an opportunity deal, initial stage history, primary buying participant, and optional account.
- Next.js same-origin BFF (`/api/auth/*`, `/api/bff/*`) storing rotated refresh tokens in `httpOnly` `SameSite=Lax` cookies at `Path=/`, Next.js `proxy.ts` server route guard, Zod schema contracts, TanStack Query v5 hooks, `next-intl` Spanish/English i18n, `/leads`, `/settings/team`, `/invite/accept`, `/forgot-password`, `/reset-password`, and modularized contact directory components.
- `/health/live` and `/health/ready` probes; readiness returns 503 without PostgreSQL and `degraded` without Redis.
- Migration `0003` adds `id DESC` to the interaction timeline indexes and default privileges for `crm_app`.
- PostgreSQL schema invariant tests (ORM/schema parity, forced RLS on every tenant table, runtime role privileges) and an upgrade/downgrade round trip in CI.
- **B2B Data Architecture & RBAC**: Added `company_affiliations`, `deal_participants` (buying committee), SCD Type 2 `deal_stage_history`, `custom_field_definitions` JSONB registry with GIN indexes, RFC 5322 `synced_email_messages` idempotent sync ledger, `entity_audit_logs`, hierarchical `team_id` RBAC (`rbac_service.py`), cursor-paginated roll-up timelines, and non-destructive entity merges (`0002_b2b_graph_fx_and_analytics.py`).
- **Operational Pipeline & Directory UI**: Added high-density `DealDataGrid` with inline amount/stage editing and footer aggregations, slide-over `DealPeekDrawer` with Omnibox slash commands (`/call`, `/note`, `/meeting`, `/task`), native HTML5 Drag-and-Drop in `DealKanbanBoard`, single-key shortcuts (`C`, `D`, `/`), email-domain auto-inference in `ContactForm`, and dedicated `/accounts` and `/tasks` workspaces.
- **Multi-Currency FX, Merge Redirects & Task Hygiene**: Added `Decimal` multi-currency normalization (`exchange_rate_to_usd`, `normalized_amount_usd`) with immutable FX locking on deal close (`409 Conflict`), transparent `merged_into_id` redirect resolution, `POST /contacts/{id}/restore` undo soft-delete, `POST /accounts/{id}/merge`, automatic stale task cancellation on deal close + `POST /tasks/prune-zombies`, stage-gated `min_stage_position` custom field validation rejecting placeholder strings, and `GET /deals/{id}/playbook`.
- **Design System & Typography Refresh**: Adopted `IBM Plex Sans` + `IBM Plex Mono`, a warm Stone & Pine light/dark palette with sidebar theme toggle, themed browser primitives (`::selection`, `caret-color`, `prefers-reduced-motion`), 6px/8px component radii, plain-language operational copy, and automated design-system regression checks (`design-system-guardrails.test.tsx`).
- **Revenue Analytics, Attribution & CSV Data Transfer**: Added `/api/v1/analytics/forecast`, `/funnel`, `/attribution`, `/snapshots`, `/waterfall`, and `/win-loss` endpoints with exact `Decimal` USD normalization, Sales Velocity, Pipeline Coverage Ratio, bidirectional engagement health (`last_inbound_activity_at` vs `last_outbound_activity_at` Ghosting Risk detection), Pipeline Waterfall Bridge (`pipeline_snapshots`), structured Win/Loss Matrix (`loss_category`, `competitor_name`, `missing_feature_tag`), and `source_channel` revenue attribution; added Bundled CSV Importer (`/api/v1/data/contacts/import`) creating accounts, contacts, and deals with automatic HubSpot/Salesforce header mapping, Dry-Run preview, deduplication, quarantine reporting, and atomic 1-click batch rollback (`POST /api/v1/data/imports/{batch_id}/rollback` via `import_batches`), plus formula-sanitized CSV exports (`/api/v1/data/export/{entity}`).
- **Keyboard Flow & Inline Stage-Gate UX**: Added `X-Stage-Gate-Fields` header metadata on HTTP `422` stage-gate rejections driving an inline 1-field popover in `DealKanbanBoard` with auto-retry on save, structured Closed-Lost taxonomy inputs, `j`/`k`/`ArrowDown`/`ArrowUp` + `Space`/`Enter` keyboard row navigation in `DealDataGrid`, cursor pagination (`X-Next-Cursor`) on master listings, live `Cmd+K` contact/deal search, debounced server-side contact filtering, and stale-deal badges (`>14d`) on Kanban cards.
- Community and governance files: `LICENSE` (PolyForm Noncommercial 1.0.0), `SECURITY.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md` (Contributor Covenant 2.1), issue and pull request templates, `CODEOWNERS`, and Dependabot configuration.
- Per-provider LLM model ids are read from `GEMINI_MODEL`, `ANTHROPIC_MODEL` and `OPENAI_MODEL`; an unknown provider is a configuration error instead of silently using a Gemini model.

### Fixed
- Migration `0001` no longer enables the unused `uuid-ossp` extension (UUIDs come from the built-in `gen_random_uuid()`), so it runs on PostgreSQL builds that ship without it.
- Copilot replies wrapped in Markdown blocks or surrounded by prose are now parsed: the first embedded JSON object that passes `LLMAnalysisOutput` validation is used.
- Closed deals now reject currency changes (`409 Conflict`) and preserve their locked `exchange_rate_to_usd` when `currency` is sent unchanged; CSV batch rollbacks release soft-deleted contact emails so re-importing the same CSV succeeds, and `POST /contacts/{id}/restore` returns `409 Conflict` when an active contact already uses that email.
- Frontend API requests passing an in-memory `accessToken` now trigger a single silent `/auth/refresh` retry on `401` and synchronize `AuthContext` state, including CSV exports.

## [1.0.0] - 2026-11-20

### Security
- Enforced PostgreSQL `FORCE ROW LEVEL SECURITY` and dual `USING` + `WITH CHECK` policies across all 14 tenant-scoped tables under least-privilege `crm_app` (`NOBYPASSRLS`) role.
- Replaced invalid `SET LOCAL` interpolation with parameterized `SELECT set_config('app.current_tenant_id', :tenant_id, true)` transaction-local binding.
- Added fail-fast production hardening validation (`config.py`) rejecting default AES/JWT secrets, wildcard CORS, and offline AI stubs in `staging` and `production`.
- Replaced deprecated `passlib` with non-blocking `asyncio.to_thread` `bcrypt` hashing and added constant-time comparison helpers.
- Implemented JWT `type="access"` + `jti` claims, opaque SHA-256 refresh tokens with family rotation, and automatic family revocation on token reuse detection.
- Fixed silent exception suppression in BYOK decryption and eliminated unauthorized fallback to fake AI stubs when a live provider request fails.
- Hardened `backend/Dockerfile` (`--proxy-headers` without wildcard forwarded-allow-ips, UID `10001`), added hardened multi-stage `frontend/Dockerfile` (`nextjs` UID `10001`), and upgraded `next` to `16.4.6` / `react` to `19.3.1` / `vitest` to `5.1.1` (0 `npm audit` and `pip-audit` vulnerabilities).

### Added
- **Database & Migrations**: Added `refresh_tokens`, `lead_embeddings`, missing FK indexes, `SECURITY DEFINER` pre-auth lookup helpers, and initial Alembic migration (`0001_initial_crm_schema.py`).
- **Backend API & Services**:
  - Auth router (`/api/v1/auth/*`), Contacts CRUD + search/filter (`/api/v1/contacts`), Deals & pipeline bootstrap (`/api/v1/deals`), Accounts & Tasks (`/api/v1/accounts`, `/api/v1/tasks`), AI Copilot + `pgvector` search + HITL approval/rejection execution (`/api/v1/ai/*`), and database-backed MCP tools (`/api/v1/mcp/*`).
  - Sliding-window Redis rate limiter (`rate_limit.py`), `structlog` JSON logging with secret redaction (`logging.py`), transactional outbox worker (`outbox_service.py`), and idempotent dev seed script (`src.core.seed`).
- **Frontend**:
  - Auth context, `/login` authentication & workspace onboarding, `/ai` Copilot + semantic search + HITL proposal queue, deal creation & detail timeline modals, contact filtering & creation route handling, and real API wiring across `AppShell`.
- **Testing & CI/CD**:
  - Backend suite (`pytest`, `pytest-asyncio`, `respx`, `hypothesis`, `fakeredis`, plus `test_postgres_rls_integration.py` executed in CI against live `pgvector/pgvector:pg16`).
  - Frontend suite (`vitest`, Testing Library, `msw`) with `api-client`, `AppShell`, `DealKanbanBoard`, `CommandPalette`, `ContactForm`, and `LLMCredentialsManager` coverage.
  - Full GitHub Actions pipeline (`.github/workflows/ci.yml`) running Gitleaks, Ruff, Mypy, Bandit, `pip-audit`, Alembic + DDL checks, Pytest coverage + Postgres RLS tests, `npm audit`/lint/typecheck/Vitest/Next build, non-root UID verification, and Trivy container vulnerability scans.
  - Root `docker-compose.yml` for one-command local stack startup.

### Fixed
- Fixed `DealKanbanBoard` frozen initial state (`useState(initialDeals)`), invalid stage subset dropdowns, and missing mandatory `loss_reason` enforcement when moving deals to `Closed Lost`.
- Fixed `CommandPalette` keyboard shortcut toggling (`Ctrl/Cmd+K`) and dead 404 navigation links.
- Fixed `LLMCredentialsManager` inline revocation (replacing `window.confirm`) and removed hardcoded URLs in favor of `api-client.ts`.
- Eliminated React 19 `eslint-plugin-react-hooks` `set-state-in-effect` violations across `ContactForm`, `AppShell`, and `LLMCredentialsManager`.
