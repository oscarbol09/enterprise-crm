import React from "react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { QueryClientProvider } from "@tanstack/react-query";

import { server } from "../mocks/server";
import { API_BASE_URL } from "../lib/api-client";
import { createAppQueryClient } from "../lib/query/query-client";
import { I18nProvider } from "../lib/i18n/provider";
import { ContactsTable } from "../components/features/contacts/contacts-table";
import { ContactDetailDrawer } from "../components/features/contacts/contact-detail-drawer";
import { LeadsWorkspace } from "../components/features/leads/leads-workspace";
import { TeamManagement } from "../components/features/settings/team-management";
import type { Account, Contact } from "../types/crm";

let mockUserRole = "admin";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/contacts",
  useSearchParams: () => new URLSearchParams(),
}));

vi.mock("../lib/auth-context", () => ({
  useAuth: () => ({
    user: {
      id: "admin-1",
      tenant_id: "t-1",
      email: "admin@acme.io",
      full_name: "Admin Acme",
      role: mockUserRole,
      locale: "es",
      tenant_name: "Acme",
      tenant_slug: "acme",
    },
    accessToken: "tok-admin",
    isLoading: false,
    login: vi.fn(),
    register: vi.fn(),
    logout: vi.fn(),
  }),
}));

function renderWithQuery(ui: React.ReactNode) {
  const qc = createAppQueryClient();
  return render(
    <QueryClientProvider client={qc}>
      <I18nProvider>{ui}</I18nProvider>
    </QueryClientProvider>
  );
}

const SAMPLE_ACCOUNTS: Account[] = [
  {
    id: "acc-1",
    tenant_id: "t-1",
    name: "Acme Corp",
    owner_id: "admin-1",
    created_at: "2026-12-03T00:00:00Z",
    updated_at: "2026-12-03T00:00:00Z",
  },
];

const SAMPLE_CONTACTS: Contact[] = [
  {
    id: "c-1",
    tenant_id: "t-1",
    account_id: "acc-1",
    owner_id: "admin-1",
    first_name: "Lucia",
    last_name: "Vega",
    email: null,
    phone: "+573001234567",
    job_title: "CTO",
    lead_score: 75,
    lifecycle_stage: "lead",
    lead_status: "new",
    created_at: "2026-12-03T00:00:00Z",
    updated_at: "2026-12-03T00:00:00Z",
  },
  {
    id: "c-2",
    tenant_id: "t-1",
    account_id: null,
    owner_id: "admin-1",
    first_name: "Diego",
    last_name: "Mora",
    email: "diego@beta.io",
    phone: null,
    job_title: null,
    lead_score: 40,
    lifecycle_stage: "marketing_qualified",
    lead_status: "attempting",
    created_at: "2026-12-03T00:00:00Z",
    updated_at: "2026-12-03T00:00:00Z",
  },
];

describe("Contacts modular UI, Leads creation, and Team actions", () => {
  beforeEach(() => {
    mockUserRole = "admin";
  });

  it("renders ContactsTable actions including empty state, inline edit, stage change, and delete confirm", async () => {
    const user = userEvent.setup();
    const onSelect = vi.fn();
    const onStageChange = vi.fn();
    const onDelete = vi.fn();
    const onStartEdit = vi.fn();
    const onSetPendingDelete = vi.fn();

    const { rerender } = render(
      <ContactsTable
        contacts={[]}
        accounts={SAMPLE_ACCOUNTS}
        isLoading={false}
        isReadonly={false}
        canManageDelete={true}
        hasFilters={false}
        editingJobId={null}
        jobTitleDraft=""
        pendingDeleteId={null}
        onOpenCreate={vi.fn()}
        onSelectContact={onSelect}
        onStartEditJob={onStartEdit}
        onJobTitleDraftChange={vi.fn()}
        onSaveJobTitle={vi.fn()}
        onCancelEditJob={vi.fn()}
        onStageChange={onStageChange}
        onSetPendingDelete={onSetPendingDelete}
        onDeleteContact={onDelete}
      />
    );
    expect(screen.getByText(/No hay contactos coincidentes/i)).toBeInTheDocument();

    rerender(
      <ContactsTable
        contacts={SAMPLE_CONTACTS}
        accounts={SAMPLE_ACCOUNTS}
        isLoading={false}
        isReadonly={false}
        canManageDelete={true}
        hasFilters={false}
        editingJobId="c-1"
        jobTitleDraft="VP Engineering"
        pendingDeleteId="c-2"
        onOpenCreate={vi.fn()}
        onSelectContact={onSelect}
        onStartEditJob={onStartEdit}
        onJobTitleDraftChange={vi.fn()}
        onSaveJobTitle={vi.fn()}
        onCancelEditJob={vi.fn()}
        onStageChange={onStageChange}
        onSetPendingDelete={onSetPendingDelete}
        onDeleteContact={onDelete}
      />
    );

    expect(screen.getByText("Sin correo registrado")).toBeInTheDocument();
    expect(screen.getByText("Acme Corp")).toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText("Cambiar etapa de Diego Mora"), "customer");
    expect(onStageChange).toHaveBeenCalledWith(SAMPLE_CONTACTS[1], "customer");

    await user.click(screen.getByRole("button", { name: "Confirmar" }));
    expect(onDelete).toHaveBeenCalledWith("c-2");

    await user.click(screen.getByText("Diego Mora"));
    expect(onSelect).toHaveBeenCalledWith(SAMPLE_CONTACTS[1]);
  });

  it("renders ContactDetailDrawer timeline, affiliations, quick note, and duplicate merge", async () => {
    const user = userEvent.setup();
    const onQuickNoteSubmit = vi.fn((e: React.FormEvent) => e.preventDefault());
    const onMergeSubmit = vi.fn((e: React.FormEvent) => e.preventDefault());
    const onLoadMore = vi.fn();

    render(
      <ContactDetailDrawer
        contact={SAMPLE_CONTACTS[0]}
        contacts={SAMPLE_CONTACTS}
        accounts={SAMPLE_ACCOUNTS}
        affiliations={[
          {
            id: "aff-1",
            tenant_id: "t-1",
            account_id: "acc-1",
            contact_id: "c-1",
            role_title: "CTO",
            is_primary: true,
            is_active: true,
            created_at: "2026-12-03T00:00:00Z",
            updated_at: "2026-12-03T00:00:00Z",
          },
        ]}
        timeline={[
          {
            id: "int-1",
            tenant_id: "t-1",
            user_id: "admin-1",
            contact_id: "c-1",
            type: "call",
            direction: "outbound",
            subject: "Discovery Call",
            content_body: "Reviewed Q1 roadmap",
            occurred_at: "2026-12-03T00:00:00Z",
            created_at: "2026-12-03T00:00:00Z",
          },
        ]}
        timelineCursor="next-123"
        quickNoteText="Seguimiento viernes"
        mergeSourceId="c-2"
        isMerging={false}
        canManageDelete={true}
        onClose={vi.fn()}
        onQuickNoteChange={vi.fn()}
        onQuickNoteSubmit={onQuickNoteSubmit}
        onMergeSourceChange={vi.fn()}
        onMergeSubmit={onMergeSubmit}
        onLoadMoreTimeline={onLoadMore}
      />
    );

    expect(screen.getByText("Discovery Call")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Guardar" }));
    expect(onQuickNoteSubmit).toHaveBeenCalledTimes(1);

    await user.click(screen.getByRole("button", { name: "Fusionar" }));
    expect(onMergeSubmit).toHaveBeenCalledTimes(1);

    await user.click(screen.getByRole("button", { name: /Cargar siguientes actividades/i }));
    expect(onLoadMore).toHaveBeenCalledTimes(1);
  });

  it("creates a new lead without email and updates lead_status inline in LeadsWorkspace", async () => {
    const user = userEvent.setup();
    const store: Contact[] = [...SAMPLE_CONTACTS];

    server.use(
      http.get(`${API_BASE_URL}/contacts`, () => HttpResponse.json(store)),
      http.post(`${API_BASE_URL}/contacts`, async ({ request }) => {
        const body = (await request.json()) as {
          first_name: string;
          last_name: string;
          email?: string | null;
        };
        const created: Contact = {
          id: "c-3",
          tenant_id: "t-1",
          owner_id: "admin-1",
          first_name: body.first_name,
          last_name: body.last_name,
          email: body.email ?? null,
          lead_score: 0,
          lifecycle_stage: "lead",
          lead_status: "new",
          created_at: "2026-12-03T00:00:00Z",
          updated_at: "2026-12-03T00:00:00Z",
        };
        store.unshift(created);
        return HttpResponse.json(created, { status: 201 });
      }),
      http.patch(`${API_BASE_URL}/contacts/c-1`, async ({ request }) => {
        const body = (await request.json()) as { lead_status?: string };
        store[0] = { ...store[0], lead_status: body.lead_status ?? store[0].lead_status };
        return HttpResponse.json(store[0]);
      })
    );

    renderWithQuery(<LeadsWorkspace />);
    expect(await screen.findByText("Lucia Vega")).toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText("Estado Lucia Vega"), "connected");
    expect(await screen.findByText(/Estado del lead actualizado/i)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Nuevo Lead/i }));
    await user.type(screen.getByLabelText("Nombre lead"), "Camila");
    await user.type(screen.getByLabelText("Apellido lead"), "Ortiz");
    await user.click(screen.getAllByRole("button", { name: /Nuevo Lead/i })[1]);

    expect(await screen.findByText("Camila Ortiz")).toBeInTheDocument();
  });

  it("handles team creation, user updates, invitation revocation, and non-admin notice in TeamManagement", async () => {
    const user = userEvent.setup();
    let revoked = false;
    let updatedRole = "";

    server.use(
      http.get(`${API_BASE_URL}/teams`, () =>
        HttpResponse.json([
          {
            id: "team-1",
            tenant_id: "t-1",
            name: "Ventas Norte",
            created_at: "2026-12-03T00:00:00Z",
            updated_at: "2026-12-03T00:00:00Z",
          },
        ])
      ),
      http.post(`${API_BASE_URL}/teams`, async ({ request }) => {
        const body = (await request.json()) as { name: string };
        return HttpResponse.json(
          {
            id: "team-2",
            tenant_id: "t-1",
            name: body.name,
            created_at: "2026-12-03T00:00:00Z",
            updated_at: "2026-12-03T00:00:00Z",
          },
          { status: 201 }
        );
      }),
      http.delete(`${API_BASE_URL}/teams/team-1`, () => new HttpResponse(null, { status: 204 })),
      http.get(`${API_BASE_URL}/users`, () =>
        HttpResponse.json([
          {
            id: "rep-1",
            tenant_id: "t-1",
            email: "rep@acme.io",
            full_name: "Rep Uno",
            role: "sales_rep",
            team_id: null,
            is_active: true,
          },
        ])
      ),
      http.patch(`${API_BASE_URL}/users/rep-1`, async ({ request }) => {
        const body = (await request.json()) as { role?: string };
        if (body.role) updatedRole = body.role;
        return HttpResponse.json({
          id: "rep-1",
          tenant_id: "t-1",
          email: "rep@acme.io",
          full_name: "Rep Uno",
          role: body.role ?? "sales_rep",
          is_active: true,
        });
      }),
      http.get(`${API_BASE_URL}/users/invitations`, () =>
        HttpResponse.json(
          revoked
            ? []
            : [
                {
                  id: "inv-1",
                  tenant_id: "t-1",
                  email: "pending@acme.io",
                  full_name: "Pendiente",
                  role: "sales_rep",
                  invited_by: "admin-1",
                  expires_at: "2026-12-10T00:00:00Z",
                  created_at: "2026-12-03T00:00:00Z",
                },
              ]
        )
      ),
      http.delete(`${API_BASE_URL}/users/invitations/inv-1`, () => {
        revoked = true;
        return new HttpResponse(null, { status: 204 });
      })
    );

    const { rerender } = renderWithQuery(<TeamManagement />);
    expect(await screen.findByText("Rep Uno")).toBeInTheDocument();

    await user.type(screen.getByPlaceholderText(/Nombre del equipo/i), "Enterprise");
    await user.click(screen.getByRole("button", { name: /Crear equipo/i }));

    await user.selectOptions(screen.getByLabelText("Rol rep@acme.io"), "sales_manager");
    await waitFor(() => expect(updatedRole).toBe("sales_manager"));

    await user.click(screen.getByRole("button", { name: "Revocar" }));
    await waitFor(() => expect(revoked).toBe(true));

    mockUserRole = "sales_rep";
    rerender(
      <QueryClientProvider client={createAppQueryClient()}>
        <I18nProvider>
          <TeamManagement />
        </I18nProvider>
      </QueryClientProvider>
    );
    expect(screen.getByText(/Solo administradores pueden gestionar/i)).toBeInTheDocument();
  });
});
