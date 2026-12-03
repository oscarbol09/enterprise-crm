# Roadmap

Enterprise CRM is moving from an advanced MVP to a CRM a sales team can run in production, self-hosted under AGPL-3.0 or as a hosted service. Work ships in milestones; each one closes with green CI and a review before the next starts. Dates are set when the previous milestone closes.

| Milestone | Status |
|---|---|
| 0. Stabilization | Done |
| 1. Core CRM | In progress |
| 2. Scale and integrations | Planned |
| 3. Hardening and delivery | Planned |

## Milestone 0: Stabilization (done)

Closed the record-visibility leaks between sales reps, made Alembic the only schema source, locked backend dependencies with hashes, added liveness/readiness probes and per-account login rate limits, put the AI copilot behind a flag, and relicensed to AGPL-3.0-only with a commercial option. See the `[Unreleased]` section of `CHANGELOG.md`.

Still open:
- [x] `docker compose up --build` from scratch on a clean machine (verified in WSL2 Ubuntu with healthy `postgres`, `redis`, `migrate`, `backend`, `frontend` and seed/login smoke test).
- [ ] Confirm Dependabot regenerates the hashed `requirements*.txt` locks correctly on its first backend PR; otherwise move to `uv.lock` and Dependabot's `uv` ecosystem.

## Milestone 1: Core CRM (in progress)

Goal: a team can be invited, work leads and convert them into opportunities, in Spanish or English.

- [x] Security debt: forced RLS on `tenants`, import rollback limited to the batch owner for reps, `users.role` restricted to the four known roles.
- [ ] Stable error codes in API responses (`error_code` alongside `detail`).
- [ ] Contacts: optional email, stored lowercase, unique only among non-deleted contacts.
- [ ] Teams table and user management: invite by email (SMTP), accept invite, change role or team, deactivate (revokes sessions), password reset, per-user language; the last admin cannot be removed.
- [ ] Leads: `lifecycle_stage` and `lead_status` (`new`, `attempting`, `connected`, `qualified`, `unqualified`) enforced in the database, a leads view, and an atomic qualify action that creates the opportunity.
- [ ] Frontend foundation: TanStack Query, Zod validation, same-origin backend-for-frontend so the session survives a reload, server-side route guard.
- [ ] Spanish and English with next-intl; API error codes translated on the client.
- [ ] Screens: users and teams admin, invite and reset pages, leads view, contacts page split into modules.
- [ ] Unified activity timeline paginated in SQL instead of in memory.

Done when an admin invites a rep, the rep signs in, creates a lead and converts it into an opportunity, in both languages, with CI green.

## Milestone 2: Scale and integrations (planned)

- Saved views, bulk actions and duplicate detection.
- Background worker (arq on the existing Redis) with its own database role: outbox delivery, email sending, reminders, nightly snapshots, exchange rates.
- Search with `pg_trgm` and `tsvector`; analytics aggregated in SQL.
- Gmail, phase 1: BCC/forwarding address and per-install OAuth.
- Billing: SaaS subscriptions with Stripe; quotes and invoices in the CRM, with Colombian e-invoicing (DIAN) through an authorized provider.
- Webhooks and, if needed, finer permissions than the four roles.

## Milestone 3: Hardening and delivery (planned)

- OpenTelemetry and Sentry.
- Playwright end-to-end and k6 load tests with RLS active.
- Point-in-time recovery backups; staging and production environments.
- SSO/OIDC and MFA; personal data deletion on request.
- Re-enable the AI copilot on top of the stable core.
- Release `v1.1.0`.
