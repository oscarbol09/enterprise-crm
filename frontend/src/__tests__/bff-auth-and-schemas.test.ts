import React from "react";
import { describe, it, expect } from "vitest";
import { http, HttpResponse } from "msw";
import { NextRequest } from "next/server";
import { QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor, act } from "@testing-library/react";

import { server } from "../mocks/server";
import { API_BASE_URL, ApiError } from "../lib/api-client";
import {
  ContactCreateSchema,
  LeadQualifyRequestSchema,
  parseApiErrorPayload,
} from "../lib/schemas";
import { resolveRouteGuardRedirect } from "../lib/server/route-guard";
import { REFRESH_COOKIE_NAME } from "../lib/server/bff";
import { POST as authPost } from "../app/api/auth/[...path]/route";
import { GET as bffGet } from "../app/api/bff/[...path]/route";
import { createAppQueryClient } from "../lib/query/query-client";
import { useLeadsQuery, useQualifyLeadMutation } from "../lib/query/hooks";

describe("Slice 1.5 — Zod schemas, BFF, Route Guard, and TanStack Query", () => {
  it("validates lead payloads and extracts structured error_code from backend payloads", () => {
    const validLead = ContactCreateSchema.safeParse({
      first_name: "Ana",
      last_name: "Ruiz",
      email: "",
      lead_status: "new",
    });
    expect(validLead.success).toBe(true);
    if (validLead.success) {
      expect(validLead.data.email).toBeNull();
    }

    const badQualify = LeadQualifyRequestSchema.safeParse({
      deal_title: "   ",
      amount: -10,
    });
    expect(badQualify.success).toBe(false);

    const parsedErr = parseApiErrorPayload({
      error_code: "LEAD_ALREADY_QUALIFIED",
      detail: "Lead has already been qualified.",
    });
    expect(parsedErr.errorCode).toBe("LEAD_ALREADY_QUALIFIED");
    expect(parsedErr.message).toBe("Lead has already been qualified.");
  });

  it("computes server route guard redirects safely without open redirects", () => {
    expect(resolveRouteGuardRedirect("/deals", false, "")).toBe("/login?next=%2Fdeals");
    expect(resolveRouteGuardRedirect("/contacts", false, "?lead_status=new")).toBe(
      "/login?next=%2Fcontacts%3Flead_status%3Dnew"
    );
    expect(resolveRouteGuardRedirect("/login", false, "")).toBeNull();
    expect(resolveRouteGuardRedirect("/invite/accept", false, "?token=abc")).toBeNull();
    expect(resolveRouteGuardRedirect("/forgot-password", false, "")).toBeNull();
    expect(resolveRouteGuardRedirect("/reset-password", false, "?token=abc")).toBeNull();

    expect(resolveRouteGuardRedirect("/login", true, "?next=%2Fleads")).toBe("/leads");
    expect(resolveRouteGuardRedirect("/login", true, "?next=https://evil.example")).toBe("/deals");
    expect(resolveRouteGuardRedirect("/login", true, "?next=//evil.example")).toBe("/deals");
    expect(resolveRouteGuardRedirect("/login", true, "?next=/%09/evil.example")).toBe("/deals");
    expect(resolveRouteGuardRedirect("/login", true, "?next=/\\evil.example")).toBe("/deals");
    expect(resolveRouteGuardRedirect("/leads", true, "")).toBeNull();
  });

  it("handles same-origin BFF login, cookie-backed refresh rotation, logout, and header forwarding", async () => {
    const internalBase = process.env.INTERNAL_API_URL || "http://localhost:8000/api/v1";

    server.use(
      http.post(`${internalBase}/auth/login`, () =>
        HttpResponse.json({
          access_token: "acc-1",
          token_type: "bearer",
          expires_in: 900,
          refresh_token: "ref-1",
          user: {
            id: "u-1",
            tenant_id: "t-1",
            email: "rep@acme.io",
            full_name: "Rep Uno",
            role: "sales_rep",
            locale: "es",
          },
        })
      ),
      http.post(`${internalBase}/auth/refresh`, async ({ request }) => {
        const body = (await request.json()) as { refresh_token?: string };
        if (body.refresh_token !== "ref-1") {
          return HttpResponse.json({ error_code: "AUTH_INVALID_REFRESH_TOKEN", detail: "Invalid" }, { status: 401 });
        }
        return HttpResponse.json({
          access_token: "acc-2",
          token_type: "bearer",
          expires_in: 900,
          refresh_token: "ref-2",
          user: {
            id: "u-1",
            tenant_id: "t-1",
            email: "rep@acme.io",
            full_name: "Rep Uno",
            role: "sales_rep",
            locale: "en",
          },
        });
      }),
      http.post(`${internalBase}/auth/logout`, () => new HttpResponse(null, { status: 204 })),
      http.get(`${internalBase}/contacts`, ({ request }) => {
        const auth = request.headers.get("authorization");
        const url = new URL(request.url);
        expect(auth).toBe("Bearer acc-2");
        expect(url.searchParams.get("lead_status")).toBe("new");
        return HttpResponse.json([], {
          status: 200,
          headers: { "X-Next-Cursor": "cursor-xyz" },
        });
      })
    );

    const loginReq = new NextRequest("http://localhost:3000/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email: "rep@acme.io", password: "Password123!" }),
    });
    const loginRes = await authPost(loginReq, { params: Promise.resolve({ path: ["login"] }) });
    expect(loginRes.status).toBe(200);
    const loginJson = await loginRes.json();
    expect(loginJson.access_token).toBe("acc-1");
    expect(loginJson.refresh_token).toBe("");
    const loginCookie = loginRes.cookies.get(REFRESH_COOKIE_NAME);
    expect(loginCookie?.value).toBe("ref-1");

    const refreshReq = new NextRequest("http://localhost:3000/api/auth/refresh", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        cookie: `${REFRESH_COOKIE_NAME}=ref-1`,
      },
      body: JSON.stringify({}),
    });
    const refreshRes = await authPost(refreshReq, { params: Promise.resolve({ path: ["refresh"] }) });
    expect(refreshRes.status).toBe(200);
    const refreshJson = await refreshRes.json();
    expect(refreshJson.access_token).toBe("acc-2");
    expect(refreshJson.user.locale).toBe("en");
    expect(refreshRes.cookies.get(REFRESH_COOKIE_NAME)?.value).toBe("ref-2");

    const contactsReq = new NextRequest("http://localhost:3000/api/bff/contacts?lead_status=new", {
      method: "GET",
      headers: { Authorization: "Bearer acc-2" },
    });
    const contactsRes = await bffGet(contactsReq, { params: Promise.resolve({ path: ["contacts"] }) });
    expect(contactsRes.status).toBe(200);
    expect(contactsRes.headers.get("X-Next-Cursor")).toBe("cursor-xyz");

    const logoutReq = new NextRequest("http://localhost:3000/api/auth/logout", {
      method: "POST",
      headers: { cookie: `${REFRESH_COOKIE_NAME}=ref-2` },
      body: JSON.stringify({}),
    });
    const logoutRes = await authPost(logoutReq, { params: Promise.resolve({ path: ["logout"] }) });
    expect(logoutRes.status).toBe(204);
    expect(logoutRes.cookies.get(REFRESH_COOKIE_NAME)?.value).toBe("");
  });

  it("queries leads and propagates structured ApiError.errorCode in TanStack Query mutations", async () => {
    const queryClient = createAppQueryClient();
    const wrapper = ({ children }: { children: React.ReactNode }) =>
      React.createElement(QueryClientProvider, { client: queryClient }, children);

    server.use(
      http.get(`${API_BASE_URL}/contacts`, () =>
        HttpResponse.json([
          {
            id: "c-1",
            tenant_id: "t-1",
            owner_id: "u-1",
            first_name: "Clara",
            last_name: "Mendez",
            email: "clara@acme.io",
            lead_score: 40,
            lifecycle_stage: "lead",
            lead_status: "connected",
            metadata: {},
            created_at: "2026-12-03T00:00:00Z",
            updated_at: "2026-12-03T00:00:00Z",
          },
        ])
      ),
      http.post(`${API_BASE_URL}/contacts/c-1/qualify`, () =>
        HttpResponse.json(
          {
            error_code: "LEAD_ALREADY_QUALIFIED",
            detail: "Already qualified.",
          },
          { status: 409 }
        )
      )
    );

    const { result } = renderHook(
      () => ({
        leads: useLeadsQuery("acc-token", { lead_status: "connected" }),
        qualify: useQualifyLeadMutation("acc-token"),
      }),
      { wrapper }
    );

    await waitFor(() => expect(result.current.leads.isSuccess).toBe(true));
    expect(result.current.leads.data?.[0].lead_status).toBe("connected");

    await act(async () => {
      try {
        await result.current.qualify.mutateAsync({
          contactId: "c-1",
          payload: { deal_title: "Acme Expansion", amount: 12000, currency: "USD" },
        });
      } catch (err) {
        expect(err).toBeInstanceOf(ApiError);
        expect((err as ApiError).errorCode).toBe("LEAD_ALREADY_QUALIFIED");
      }
    });
  });
});
