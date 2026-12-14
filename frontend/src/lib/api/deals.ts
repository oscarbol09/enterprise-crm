import {
  Deal,
  DealCreatePayload,
  DealParticipant,
  DealParticipantCreatePayload,
  DealPlaybookResponse,
  DealStageHistoryItem,
  DealUpdatePayload,
  InteractionItem,
  MoveDealStagePayload,
  PipelineStage,
} from "../../types/crm";
import { requestJson } from "./http";

export function normalizeDeal(raw: Deal): Deal {
  const amount = Number(raw.amount);
  const fx =
    raw.exchange_rate_to_usd !== undefined && raw.exchange_rate_to_usd !== null
      ? Number(raw.exchange_rate_to_usd)
      : 1;
  const normalizedUsd =
    raw.normalized_amount_usd !== undefined && raw.normalized_amount_usd !== null
      ? Number(raw.normalized_amount_usd)
      : Number((amount * fx).toFixed(2));
  return {
    ...raw,
    amount,
    exchange_rate_to_usd: fx,
    normalized_amount_usd: normalizedUsd,
    win_probability: Number(raw.win_probability),
  };
}

function normalizeStage(raw: PipelineStage): PipelineStage {
  return {
    ...raw,
    default_probability: Number(raw.default_probability),
  };
}

function normalizeStageHistory(raw: DealStageHistoryItem): DealStageHistoryItem {
  return {
    ...raw,
    amount_at_transition: Number(raw.amount_at_transition),
    win_probability_at_transition: Number(raw.win_probability_at_transition),
  };
}

export async function fetchDeals(token?: string, q?: string): Promise<Deal[]> {
  const qs = q && q.trim() ? `?q=${encodeURIComponent(q.trim())}` : "";
  const raw = await requestJson<Deal[]>(`/deals${qs}`, { method: "GET" }, token);
  return raw.map(normalizeDeal);
}

export async function createDeal(payload: DealCreatePayload, token?: string): Promise<Deal> {
  const raw = await requestJson<Deal>(
    "/deals",
    { method: "POST", body: JSON.stringify(payload) },
    token
  );
  return normalizeDeal(raw);
}

export async function updateDeal(
  dealId: string,
  payload: DealUpdatePayload,
  token?: string
): Promise<Deal> {
  const raw = await requestJson<Deal>(
    `/deals/${dealId}`,
    { method: "PATCH", body: JSON.stringify(payload) },
    token
  );
  return normalizeDeal(raw);
}

export async function fetchPipelineStages(token?: string): Promise<PipelineStage[]> {
  const raw = await requestJson<PipelineStage[]>("/deals/stages", { method: "GET" }, token);
  return raw.map(normalizeStage);
}

export async function bootstrapPipeline(token?: string): Promise<PipelineStage[]> {
  const raw = await requestJson<PipelineStage[]>(
    "/deals/pipelines/bootstrap",
    { method: "POST" },
    token
  );
  return raw.map(normalizeStage);
}

export async function moveDealStage(
  dealId: string,
  payload: MoveDealStagePayload,
  token?: string
): Promise<Deal> {
  const raw = await requestJson<Deal>(
    `/deals/${dealId}/move-stage`,
    { method: "POST", body: JSON.stringify(payload) },
    token
  );
  return normalizeDeal(raw);
}

export async function fetchDealInteractions(
  dealId: string,
  token?: string
): Promise<InteractionItem[]> {
  return requestJson<InteractionItem[]>(`/deals/${dealId}/interactions`, { method: "GET" }, token);
}

export async function fetchDealParticipants(
  dealId: string,
  token?: string
): Promise<DealParticipant[]> {
  return requestJson<DealParticipant[]>(`/deals/${dealId}/participants`, { method: "GET" }, token);
}

export async function addDealParticipant(
  dealId: string,
  payload: DealParticipantCreatePayload,
  token?: string
): Promise<DealParticipant> {
  return requestJson<DealParticipant>(
    `/deals/${dealId}/participants`,
    { method: "POST", body: JSON.stringify(payload) },
    token
  );
}

export async function fetchDealStageHistory(
  dealId: string,
  token?: string
): Promise<DealStageHistoryItem[]> {
  const raw = await requestJson<DealStageHistoryItem[]>(
    `/deals/${dealId}/stage-history`,
    { method: "GET" },
    token
  );
  return raw.map(normalizeStageHistory);
}

export async function fetchDealPlaybook(
  dealId: string,
  token?: string
): Promise<DealPlaybookResponse> {
  const raw = await requestJson<DealPlaybookResponse>(
    `/deals/${dealId}/playbook`,
    { method: "GET" },
    token
  );
  return {
    ...raw,
    normalized_amount_usd: Number(raw.normalized_amount_usd),
  };
}
