# Architecture Specification

This document describes the runtime topology, tenant isolation model, cryptographic key handling, and AI execution boundaries implemented in Enterprise CRM.

## 1. System Topology

```mermaid
flowchart LR
    Browser["Browser (Next.js 16 + React 19 + TanStack Query)"] -->|"Same-Origin /api/auth/* & /api/bff/* + HttpOnly Cookie"| BFF["Next.js Server Guard & BFF (proxy.ts)"]
    BFF -->|"INTERNAL_API_URL + Bearer JWT + X-Forwarded-For"| API["FastAPI Engine (Uvicorn)"]
    API -->|"Slide-Window Rate Limit"| Redis["Redis 7"]
    API -->|"Least-Privilege Role: crm_app (NOBYPASSRLS)"| PG["PostgreSQL 16 + pgvector"]
    API -->|"Phase 2 Outbound HTTP (Outside DB Tx)"| LLM["Gemini / Claude / OpenAI (BYOK)"]
    MCP["MCP Agent Client"] -->|"Bearer JWT + X-Tenant-ID"| API
```

## 2. Multi-Tenant Isolation (Shared Database with Forced RLS)

### Threat Model & Defense in Depth

1. **Application Layer Binding (`get_verified_user` → `get_tenant_db`)**:
   Every tenant-protected request decodes the Bearer access token, which only proves identity (`sub`, `tenant_id`). `get_verified_user` then re-reads the user's `role`, `team_id` and `is_active` plus the tenant's `is_active` from PostgreSQL in its own short session, so role changes and deactivations apply to already-issued tokens. `get_tenant_db` builds on it and invokes `set_tenant_rls_context(session, tenant_id)`.
2. **Transaction-Local GUC Binding**:
   `set_tenant_rls_context` executes `SELECT set_config('app.current_tenant_id', :tenant_id, true)` parameterized via `asyncpg`. Using `is_local = true` scopes the binding strictly to the active transaction and prevents tenant bleed across pooled SQLAlchemy connections.
3. **Database Policy Enforcement**:
   All 22 tenant-owned tables (`users`, `refresh_tokens`, `accounts`, `contacts`, `company_affiliations`, `pipelines`, `pipeline_stages`, `deals`, `deal_participants`, `deal_stage_history`, `custom_field_definitions`, `interactions`, `synced_email_messages`, `entity_audit_logs`, `tasks`, `lead_embeddings`, `outbox_events`, `ai_proposals`, `ai_audit_logs`, `tenant_llm_credentials`, `import_batches`, `pipeline_snapshots`) enable `ENABLE ROW LEVEL SECURITY` and `FORCE ROW LEVEL SECURITY` with dual predicates:
   ```sql
   USING (tenant_id = get_current_tenant_id())
   WITH CHECK (tenant_id = get_current_tenant_id())
   ```
   The `tenants` table itself is under forced RLS too, keyed on its primary key: `USING`/`WITH CHECK (id = get_current_tenant_id())`. `crm_app` sees and updates only its own workspace row and has no `DELETE` or `TRUNCATE` on it; registration binds the new tenant's id before inserting the row.
   Runtime queries execute under `crm_app` (`NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS`), while migrations run separately via `MIGRATION_DATABASE_URL` (`crm_user`). `python -m src.core.db_bootstrap` creates `crm_app` on first deploy, resets its password from `CRM_APP_DB_PASSWORD` on every deploy, and re-asserts those attributes. `tests/test_postgres_schema_invariants.py` fails the build if any table with a `tenant_id` column lacks forced RLS with both predicates; `tests/test_postgres_tenant_isolation.py` covers the `tenants` table.
4. **Controlled Pre-Auth Bootstrap (`SECURITY DEFINER`)**:
   Before a user presents a JWT (during registration, email+password login or cookie-based token refresh), PostgreSQL cannot resolve `app.current_tenant_id` directly. Narrow `SECURITY DEFINER` helper functions (`lookup_tenant_by_slug(VARCHAR)`, `lookup_user_tenants_by_email(VARCHAR)` and `lookup_refresh_token_tenant(VARCHAR)` pinned with `SET search_path = public`) return only the minimal metadata required to bind the subsequent tenant transaction. They run as the migration role, which must own the tables and be a superuser or hold `BYPASSRLS`; under `FORCE ROW LEVEL SECURITY` a plain owner would see no rows.

### Record Visibility Inside a Tenant

RLS separates tenants; `rbac_service.py` separates people inside one. There are four roles, enforced by the `ck_users_role` check constraint: `admin`, `sales_manager`, `sales_rep` and `readonly`. `admin` and `sales_manager` see the whole tenant. For other roles the workspace setting `record_visibility_mode` (`all`, `team`, `owner_only`) yields a set of visible owner ids, and every read path applies it: list and detail routes, deal sub-resources, tasks (assignee or creator), analytics aggregates, CSV export, MCP tools and copilot search. `readonly` cannot export. CSV import rollback is limited to the batch's importer unless the caller is `admin` or `sales_manager`; anyone else gets `404` for a colleague's batch. `enforce_owner_write_guard` additionally limits writes to the record owner. `tests/test_rbac_visibility_matrix.py` exercises each route.

## 3. Authentication, Refresh Rotation & Reuse Detection

```mermaid
sequenceDiagram
    participant C as Client
    participant A as Auth Router (/api/v1/auth)
    participant DB as PostgreSQL (refresh_tokens)

    C->>A: POST /login (email, password, optional tenant_slug)
    A->>DB: lookup_user_tenants_by_email + verify bcrypt hash
    A->>DB: Bind RLS & insert SHA-256(refresh_token) with family_id
    A-->>C: Access JWT (15m, jti, type=access) + HttpOnly Refresh Cookie

    C->>A: POST /refresh (cookie or body refresh_token)
    A->>DB: lookup_refresh_token_tenant + bind RLS
    alt Token already revoked
        A->>DB: Revoke entire family_id (TokenReuseDetectedError)
        A-->>C: 401 Unauthorized + Clear Cookie
    else Active token within TTL
        A->>DB: Mark old token revoked & issue rotated token in same family_id
        A-->>C: Fresh Access JWT + Rotated Refresh Token
    end
```

## 4. Zero-I/O AI Pipeline & Human-in-the-Loop (HITL) Governance

The copilot is disabled by default (`FEATURE_AI_COPILOT=false`): its routers are not mounted and `litellm` is an optional dependency (`requirements-ai.txt`). The rest of this section applies when it is enabled.

Holding a PostgreSQL transaction open across an external LLM HTTP call starves connection pools and risks holding row locks during upstream timeouts. The Copilot router (`backend/src/api/v1/ai_copilot.py`) strictly isolates database work from network I/O across three phases:

1. **Phase 1 (Short Read Session)**: Verify RBAC, fetch contact/deal context and encrypted BYOK ciphertext, decrypt AES-256-GCM key with `associated_data=str(tenant_id).encode()`, commit/close session.
2. **Phase 2 (Zero DB Locks Held)**: Strip prompt-injection delimiters (`xml_tags` case-insensitive, including tags with whitespace, attributes or a self-closing slash, + HTML escaping) and flag any match as suspicious, which is recorded as `is_safe_eval=false` in `ai_audit_logs`, call the configured LLM provider through `litellm` with strict Pydantic v2 JSON validation (`LLMAnalysisOutput`). If live inference fails, return structured error `502` rather than fabricating synthetic stub responses (`_call_provider_STUB` only runs in explicit non-production `ALLOW_OFFLINE_AI_STUB=true` testing/development modes when no live key exists).
3. **Phase 3 (Short Write Session)**: Persist redacted `Interaction`, log telemetry + SHA-256 prompt digest in `ai_audit_logs`, and queue suggested mutations (`create_task`, `move_deal_stage`, etc.) as `pending_review` rows in `ai_proposals`.

`MultiModelRouter.model_for()` maps each provider to its LiteLLM model id through the `GEMINI_MODEL`, `ANTHROPIC_MODEL` and `OPENAI_MODEL` settings and rejects unknown providers. Replies are not trusted to be bare JSON (Claude has no JSON response mode): `parse_llm_analysis_json()` decodes each JSON object embedded in the reply, whatever Markdown or prose surrounds it, and keeps the first one that validates against `LLMAnalysisOutput`. If none does, the request fails with `502` and the validation error is logged.

### Proposal Approval & Real Execution

Approving a proposal via `POST /api/v1/ai/proposals/{proposal_id}/approve` inside `ai_copilot.py` transitions status atomically and executes side effects in PostgreSQL:
- `create_task`: Inserts a real tenant-scoped `Task` assigned to the deal/contact owner.
- `move_deal_stage`: Moves the target `Deal` using stage probability/won/lost rules (recording `loss_reason` if closed lost).
- Rejection records reviewer identity, timestamp, and `rejection_reason` without mutating CRM state.

## 5. Semantic Search (`pgvector`) & Transactional Outbox

- **Vector Search**: Contact/account summaries are indexed into `lead_embeddings` (`vector(768)`) with an HNSW index (`vector_cosine_ops`, `m=16`, `ef_construction=64`). Runtime queries use parameterized cosine distance (`embedding <=> CAST(:qvec AS vector)`) gated by tenant RLS. Hermetic SQLite tests fall back cleanly to Python cosine similarity over JSON vectors.
- **Transactional Outbox**: CRM mutations insert domain events inside the same database transaction as state updates. `outbox_service.py` claims pending rows in bounded batches using `FOR UPDATE SKIP LOCKED` on PostgreSQL and increments `retry_count` / marks `failed` after `max_retries`.

## 6. Security Controls Summary

| Control | Implementation |
| :--- | :--- |
| Password Hashing | Direct `bcrypt` executed via `asyncio.to_thread` |
| BYOK Secret Encryption | AES-256-GCM (`cryptography.hazmat`) with random 96-bit nonce and `tenant_id` AAD |
| Production Secret Guard | `Settings.validate_security_posture()` rejects default keys, short secrets (<32 bytes), wildcard CORS (`*`), `ALLOW_OFFLINE_AI_STUB=True`, and a missing or default `CRM_APP_DB_PASSWORD` in `staging`/`production` |
| Constant-Time Token Checks | `hmac.compare_digest` via `constant_time_equals` |
| Rate Limiting | Redis sliding window with per-process memory fallback; per IP (real client IP requires `FORWARDED_ALLOW_IPS` behind a proxy), per account on login (10 / 15 min), per user on the copilot |
| Health Probes | `/health` and `/health/live` (no dependencies); `/health/ready` returns 503 without PostgreSQL and `degraded` without Redis |
| Supply Chain | Backend installs only from hash-locked `requirements*.txt` (`--require-hashes`); frontend from `package-lock.json`; fonts self-hosted |
| HTTP Security Headers | `X-Correlation-ID`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, strict `Content-Security-Policy`, `Referrer-Policy`, `Strict-Transport-Security`, `Permissions-Policy` |
| Containers | Multi-stage Dockerfiles running under non-root UID `10001` (`appuser` / `nextjs`) |
