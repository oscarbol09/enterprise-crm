import {
  Account,
  AccountCreatePayload,
  AccountUpdatePayload,
  CompanyAffiliation,
  CompanyAffiliationCreatePayload,
  CursorPaginatedTimeline,
  InteractionCreatePayload,
  InteractionItem,
  TaskCreatePayload,
  TaskItem,
  TaskPruneZombiesResponse,
  TaskUpdatePayload,
} from "../../types/crm";
import { requestJson } from "./http";

export function normalizeAccount(raw: Account): Account {
  return {
    ...raw,
    annual_revenue:
      raw.annual_revenue !== null && raw.annual_revenue !== undefined
        ? Number(raw.annual_revenue)
        : null,
  };
}

export async function fetchAccounts(token?: string, q?: string): Promise<Account[]> {
  const qs = q && q.trim() ? `?q=${encodeURIComponent(q.trim())}` : "";
  const raw = await requestJson<Account[]>(`/accounts${qs}`, { method: "GET" }, token);
  return raw.map(normalizeAccount);
}

export async function createAccount(
  payload: AccountCreatePayload,
  token?: string
): Promise<Account> {
  const raw = await requestJson<Account>(
    "/accounts",
    { method: "POST", body: JSON.stringify(payload) },
    token
  );
  return normalizeAccount(raw);
}

export async function updateAccount(
  accountId: string,
  payload: AccountUpdatePayload,
  token?: string
): Promise<Account> {
  const raw = await requestJson<Account>(
    `/accounts/${accountId}`,
    { method: "PATCH", body: JSON.stringify(payload) },
    token
  );
  return normalizeAccount(raw);
}

export async function mergeAccounts(
  targetAccountId: string,
  sourceAccountId: string,
  token?: string
): Promise<Account> {
  const raw = await requestJson<Account>(
    `/accounts/${targetAccountId}/merge`,
    { method: "POST", body: JSON.stringify({ source_account_id: sourceAccountId }) },
    token
  );
  return normalizeAccount(raw);
}

export async function fetchAccountTimeline(
  accountId: string,
  cursor?: string,
  token?: string
): Promise<CursorPaginatedTimeline> {
  const qs = cursor ? `?cursor=${encodeURIComponent(cursor)}` : "";
  return requestJson<CursorPaginatedTimeline>(
    `/accounts/${accountId}/timeline${qs}`,
    { method: "GET" },
    token
  );
}

export async function fetchAccountAffiliations(
  accountId: string,
  token?: string
): Promise<CompanyAffiliation[]> {
  return requestJson<CompanyAffiliation[]>(
    `/accounts/${accountId}/affiliations`,
    { method: "GET" },
    token
  );
}

export async function createAccountAffiliation(
  accountId: string,
  payload: CompanyAffiliationCreatePayload,
  token?: string
): Promise<CompanyAffiliation> {
  return requestJson<CompanyAffiliation>(
    `/accounts/${accountId}/affiliations`,
    { method: "POST", body: JSON.stringify(payload) },
    token
  );
}

export async function createInteraction(
  payload: InteractionCreatePayload,
  token?: string
): Promise<InteractionItem> {
  return requestJson<InteractionItem>(
    "/interactions",
    { method: "POST", body: JSON.stringify(payload) },
    token
  );
}

export async function fetchTasks(token?: string): Promise<TaskItem[]> {
  return requestJson<TaskItem[]>("/tasks", { method: "GET" }, token);
}

export async function createTask(payload: TaskCreatePayload, token?: string): Promise<TaskItem> {
  return requestJson<TaskItem>(
    "/tasks",
    { method: "POST", body: JSON.stringify(payload) },
    token
  );
}

export async function updateTask(
  taskId: string,
  payload: TaskUpdatePayload,
  token?: string
): Promise<TaskItem> {
  return requestJson<TaskItem>(
    `/tasks/${taskId}`,
    { method: "PATCH", body: JSON.stringify(payload) },
    token
  );
}

export async function pruneZombieTasks(
  maxOverdueDays = 14,
  token?: string
): Promise<TaskPruneZombiesResponse> {
  return requestJson<TaskPruneZombiesResponse>(
    "/tasks/prune-zombies",
    { method: "POST", body: JSON.stringify({ max_overdue_days: maxOverdueDays }) },
    token
  );
}
