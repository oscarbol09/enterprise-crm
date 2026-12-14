import {
  CompanyAffiliation,
  Contact,
  ContactCreatePayload,
  ContactUpdatePayload,
  CursorPaginatedTimeline,
  LeadQualifyPayload,
  LeadQualifyResponse,
} from "../../types/crm";
import { normalizeAccount } from "./accounts-tasks";
import { normalizeDeal } from "./deals";
import { requestJson } from "./http";

export function normalizeContact(raw: Contact): Contact {
  return {
    ...raw,
    lead_score: Number(raw.lead_score),
    lead_status: raw.lead_status ?? "new",
  };
}

export interface FetchContactsFilter {
  q?: string;
  lifecycle_stage?: string;
  lead_status?: string;
  cf_key?: string;
  cf_value?: string;
}

export async function fetchContacts(
  token?: string,
  filters?: FetchContactsFilter
): Promise<Contact[]>;
export async function fetchContacts(
  filters?: FetchContactsFilter,
  token?: string
): Promise<Contact[]>;
export async function fetchContacts(
  tokenOrFilters?: string | FetchContactsFilter,
  filtersOrToken?: FetchContactsFilter | string
): Promise<Contact[]> {
  const token =
    typeof tokenOrFilters === "string"
      ? tokenOrFilters
      : typeof filtersOrToken === "string"
        ? filtersOrToken
        : undefined;
  const filters =
    typeof tokenOrFilters === "object" && tokenOrFilters !== null
      ? tokenOrFilters
      : typeof filtersOrToken === "object" && filtersOrToken !== null
        ? filtersOrToken
        : undefined;

  const params = new URLSearchParams();
  if (filters?.q && filters.q.trim()) params.set("q", filters.q.trim());
  if (filters?.lifecycle_stage && filters.lifecycle_stage !== "all") {
    params.set("lifecycle_stage", filters.lifecycle_stage);
  }
  if (filters?.lead_status && filters.lead_status !== "all") {
    params.set("lead_status", filters.lead_status);
  }
  if (filters?.cf_key) params.set("cf_key", filters.cf_key);
  if (filters?.cf_value) params.set("cf_value", filters.cf_value);
  const qs = params.toString();
  const path = qs ? `/contacts?${qs}` : "/contacts";
  const raw = await requestJson<Contact[]>(path, { method: "GET" }, token);
  return raw.map(normalizeContact);
}

export async function createContact(
  payload: ContactCreatePayload,
  token?: string
): Promise<Contact> {
  const raw = await requestJson<Contact>(
    "/contacts",
    { method: "POST", body: JSON.stringify(payload) },
    token
  );
  return normalizeContact(raw);
}

export async function updateContact(
  contactId: string,
  payload: ContactUpdatePayload,
  token?: string
): Promise<Contact> {
  const raw = await requestJson<Contact>(
    `/contacts/${contactId}`,
    { method: "PATCH", body: JSON.stringify(payload) },
    token
  );
  return normalizeContact(raw);
}

export async function deleteContact(contactId: string, token?: string): Promise<void> {
  return requestJson<void>(`/contacts/${contactId}`, { method: "DELETE" }, token);
}

export async function restoreContact(contactId: string, token?: string): Promise<Contact> {
  const raw = await requestJson<Contact>(
    `/contacts/${contactId}/restore`,
    { method: "POST", body: JSON.stringify({}) },
    token
  );
  return normalizeContact(raw);
}

export async function mergeContacts(
  targetContactId: string,
  sourceContactId: string,
  token?: string
): Promise<Contact> {
  const raw = await requestJson<Contact>(
    `/contacts/${targetContactId}/merge`,
    { method: "POST", body: JSON.stringify({ source_contact_id: sourceContactId }) },
    token
  );
  return normalizeContact(raw);
}

export async function qualifyLead(
  contactId: string,
  payload: LeadQualifyPayload,
  token?: string
): Promise<LeadQualifyResponse> {
  const raw = await requestJson<LeadQualifyResponse>(
    `/contacts/${contactId}/qualify`,
    { method: "POST", body: JSON.stringify(payload) },
    token
  );
  return {
    contact: normalizeContact(raw.contact),
    deal: normalizeDeal(raw.deal),
    account: raw.account ? normalizeAccount(raw.account) : raw.account ?? null,
  };
}

export async function fetchContactTimeline(
  contactId: string,
  cursor?: string,
  token?: string
): Promise<CursorPaginatedTimeline> {
  const qs = cursor ? `?cursor=${encodeURIComponent(cursor)}` : "";
  return requestJson<CursorPaginatedTimeline>(
    `/contacts/${contactId}/timeline${qs}`,
    { method: "GET" },
    token
  );
}

export async function fetchContactAffiliations(
  contactId: string,
  token?: string
): Promise<CompanyAffiliation[]> {
  return requestJson<CompanyAffiliation[]>(
    `/contacts/${contactId}/affiliations`,
    { method: "GET" },
    token
  );
}
