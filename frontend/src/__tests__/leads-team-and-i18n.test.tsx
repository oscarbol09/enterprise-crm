import React from "react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { QueryClientProvider } from "@tanstack/react-query";

import { server } from "../mocks/server";
import { API_BASE_URL } from "../lib/api-client";
import { createAppQueryClient } from "../lib/query/query-client";
import { I18nProvider, useAppLocale } from "../lib/i18n/provider";
import { TeamManagement } from "../components/features/settings/team-management";
import { LeadsWorkspace } from "../components/features/leads/leads-workspace";
import AcceptInvitePage from "../app/invite/accept/page";

const pushMock = vi.fn();
let mockSearchParams = new URLSearchParams("token=invite-token-1234567890");
const setSessionMock = vi.fn();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: pushMock, replace: vi.fn() }),
  usePathname: () => "/leads",
  useSearchParams: () => mockSearchParams,
}));

vi.mock("../lib/auth-context", () => ({
  useAuth: () => ({
    user: {
      id: "admin-1",
      tenant_id: "t-1",
      email: "admin@acme.io",
      full_name: "Admin Acme",
      role: "admin",
      locale: "es",
      tenant_name: "Acme",
      tenant_slug: "acme",
    },
    accessToken: "tok-admin",
    isLoading: false,
    login: vi.fn(),
    register: vi.fn(),
    logout: vi.fn(),
    setSession: setSessionMock,
    updateLocalUser: vi.fn(),
  }),
}));

function I18nProbe() {
  const { locale, setLocale, translateError } = useAppLocale();
  return (
    <div>
      <span data-testid="current-locale">{locale}</span>
      <span data-testid="translated-err">{translateError("LAST_ADMIN_PROTECTED")}</span>
      <button type="button" onClick={() => void setLocale(locale === "es" ? "en" : "es")}>
        SwitchLocale
      </button>
    </div>
  );
}

function renderWithProviders(ui: React.ReactNode) {
  const qc = createAppQueryClient();
  return render(
    <QueryClientProvider client={qc}>
      <I18nProvider>{ui}</I18nProvider>
    </QueryClientProvider>
  );
}

describe("Slice 1.6 — i18n ES/EN, Team Management, Leads Qualification & Accept Invite", () => {
  beforeEach(() => {
    pushMock.mockReset();
    setSessionMock.mockReset();
    mockSearchParams = new URLSearchParams("token=invite-token-1234567890");
  });

  it("switches between ES and EN, translates API error codes, and syncs user preference", async () => {
    const user = userEvent.setup();
    let savedLocale = "";
    server.use(
      http.patch(`${API_BASE_URL}/auth/me/preferences`, async ({ request }) => {
        const body = (await request.json()) as { locale: string };
        savedLocale = body.locale;
        return HttpResponse.json({
          id: "admin-1",
          tenant_id: "t-1",
          email: "admin@acme.io",
          full_name: "Admin Acme",
          role: "admin",
          locale: body.locale,
        });
      })
    );

    renderWithProviders(<I18nProbe />);
    expect(screen.getByTestId("current-locale")).toHaveTextContent("es");
    expect(screen.getByTestId("translated-err").textContent).toMatch(/último administrador/i);

    await user.click(screen.getByRole("button", { name: "SwitchLocale" }));
    await waitFor(() => expect(screen.getByTestId("current-locale")).toHaveTextContent("en"));
    expect(screen.getByTestId("translated-err").textContent).toMatch(/last active administrator/i);
    expect(savedLocale).toBe("en");
  });

  it("renders TeamManagement, invites a sales rep, and shows translated LAST_ADMIN_PROTECTED error", async () => {
    const user = userEvent.setup();
    server.use(
      http.get(`${API_BASE_URL}/teams`, () =>
        HttpResponse.json([
          {
            id: "team-1",
            tenant_id: "t-1",
            name: "Ventas LATAM",
            description: "Equipo regional",
            created_at: "2026-12-03T00:00:00Z",
            updated_at: "2026-12-03T00:00:00Z",
          },
        ])
      ),
      http.get(`${API_BASE_URL}/users`, () =>
        HttpResponse.json([
          {
            id: "admin-1",
            tenant_id: "t-1",
            email: "admin@acme.io",
            full_name: "Admin Acme",
            role: "admin",
            locale: "es",
            is_active: true,
          },
        ])
      ),
      http.get(`${API_BASE_URL}/users/invitations`, () => HttpResponse.json([])),
      http.post(`${API_BASE_URL}/users/invite`, async ({ request }) => {
        const body = (await request.json()) as { email: string; full_name: string; role: string };
        return HttpResponse.json(
          {
            id: "inv-1",
            tenant_id: "t-1",
            email: body.email,
            full_name: body.full_name,
            role: body.role,
            invited_by: "admin-1",
            expires_at: "2026-12-06T00:00:00Z",
            created_at: "2026-12-03T00:00:00Z",
          },
          { status: 201 }
        );
      }),
      http.patch(`${API_BASE_URL}/users/admin-1`, () =>
        HttpResponse.json(
          {
            error_code: "LAST_ADMIN_PROTECTED",
            detail: "Cannot deactivate the last active admin.",
          },
          { status: 409 }
        )
      )
    );

    renderWithProviders(<TeamManagement />);
    const teamMatches = await screen.findAllByText("Ventas LATAM");
    expect(teamMatches.length).toBeGreaterThan(0);

    await user.type(screen.getByLabelText(/Nombre completo/i), "Laura Rep");
    await user.type(screen.getByLabelText(/Correo de invitación/i), "laura@acme.io");
    await user.click(screen.getByRole("button", { name: /Enviar invitación/i }));
    expect(await screen.findByText(/Invitación enviada/i)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Desactivar/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/último administrador/i);
  });

  it("creates a lead without email and atomically qualifies it into an opportunity", async () => {
    const user = userEvent.setup();
    const leads = [
      {
        id: "lead-1",
        tenant_id: "t-1",
        owner_id: "admin-1",
        first_name: "Sofia",
        last_name: "Pardo",
        email: null,
        phone: "+573001112233",
        lead_score: 20,
        lifecycle_stage: "lead",
        lead_status: "new",
        metadata: {},
        created_at: "2026-12-03T00:00:00Z",
        updated_at: "2026-12-03T00:00:00Z",
      },
    ];

    server.use(
      http.get(`${API_BASE_URL}/contacts`, () => HttpResponse.json(leads)),
      http.get(`${API_BASE_URL}/deals/stages`, () =>
        HttpResponse.json([
          {
            id: "st-1",
            pipeline_id: "p-1",
            name: "Prospección",
            position: 1,
            default_probability: 0.1,
            is_closed_won: false,
            is_closed_lost: false,
          },
        ])
      ),
      http.get(`${API_BASE_URL}/accounts`, () => HttpResponse.json([])),
      http.post(`${API_BASE_URL}/contacts/lead-1/qualify`, async ({ request }) => {
        const body = (await request.json()) as { deal_title: string; amount: number };
        leads[0] = { ...leads[0], lead_status: "qualified", lifecycle_stage: "sales_qualified" };
        return HttpResponse.json(
          {
            contact: leads[0],
            deal: {
              id: "deal-99",
              tenant_id: "t-1",
              pipeline_id: "p-1",
              stage_id: "st-1",
              owner_id: "admin-1",
              contact_id: "lead-1",
              title: body.deal_title,
              amount: body.amount,
              currency: "USD",
              forecast_category: "pipeline",
              win_probability: 0.1,
              is_won: false,
              is_lost: false,
              created_at: "2026-12-03T00:00:00Z",
              updated_at: "2026-12-03T00:00:00Z",
            },
            account: null,
          },
          { status: 201 }
        );
      })
    );

    renderWithProviders(<LeadsWorkspace />);
    expect(await screen.findByText("Sofia Pardo")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Calificar/i }));
    const titleInput = await screen.findByLabelText(/Título de la oportunidad/i);
    await user.type(titleInput, "Sofia Enterprise Plan");
    await user.clear(screen.getByLabelText(/Monto/i));
    await user.type(screen.getByLabelText(/Monto/i), "15000");
    await user.click(screen.getByRole("button", { name: /Crear Oportunidad/i }));

    expect(await screen.findByText(/Lead convertido en oportunidad/i)).toBeInTheDocument();
  });

  it("accepts invitation token, stores session, and redirects to /deals", async () => {
    const user = userEvent.setup();
    server.use(
      http.patch(`${API_BASE_URL}/auth/me/preferences`, () =>
        HttpResponse.json({
          id: "rep-1",
          tenant_id: "t-1",
          email: "rep@acme.io",
          full_name: "Rep Nuevo",
          role: "sales_rep",
          locale: "es",
        })
      ),
      http.post(`${API_BASE_URL}/auth/accept-invite`, () =>
        HttpResponse.json(
          {
            access_token: "acc-rep",
            token_type: "bearer",
            expires_in: 900,
            refresh_token: "",
            user: {
              id: "rep-1",
              tenant_id: "t-1",
              email: "rep@acme.io",
              full_name: "Rep Nuevo",
              role: "sales_rep",
              locale: "es",
            },
          },
          { status: 201 }
        )
      )
    );

    renderWithProviders(<AcceptInvitePage />);
    await user.type(screen.getByLabelText(/Nombre completo/i), "Rep Nuevo");
    await user.type(screen.getByLabelText(/^Contraseña/i), "StrongPassword123!");
    await user.click(screen.getByRole("button", { name: /Activar cuenta/i }));

    await waitFor(() => expect(setSessionMock).toHaveBeenCalledTimes(1));
    expect(pushMock).toHaveBeenCalledWith("/deals");
  });
});
