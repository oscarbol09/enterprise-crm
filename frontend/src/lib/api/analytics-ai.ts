import {
  AIProposal,
  AttributionAnalytics,
  CSVImportPayload,
  CSVImportResponse,
  ForecastAnalytics,
  FunnelAnalytics,
  ImportBatchRollbackResponse,
  InteractionSummarizePayload,
  InteractionSummarizeResponse,
  LLMCredential,
  LLMCredentialCreatePayload,
  PipelineSnapshotResponse,
  SemanticSearchResponse,
  WaterfallBridge,
  WinLossAnalytics,
} from "../../types/crm";
import { ApiError, fetchWithAuthRetry, requestJson } from "./http";

export async function fetchLLMCredentials(token?: string): Promise<LLMCredential[]> {
  return requestJson<LLMCredential[]>("/settings/llm-credentials", { method: "GET" }, token);
}

export async function registerLLMCredential(
  payload: LLMCredentialCreatePayload,
  token?: string
): Promise<LLMCredential> {
  return requestJson<LLMCredential>(
    "/settings/llm-credentials",
    { method: "POST", body: JSON.stringify(payload) },
    token
  );
}

export async function revokeLLMCredential(credentialId: string, token?: string): Promise<void> {
  return requestJson<void>(
    `/settings/llm-credentials/${credentialId}`,
    { method: "DELETE" },
    token
  );
}

export async function summarizeInteraction(
  payload: InteractionSummarizePayload,
  token?: string
): Promise<InteractionSummarizeResponse> {
  return requestJson<InteractionSummarizeResponse>(
    "/ai/copilot/summarize-interaction",
    { method: "POST", body: JSON.stringify(payload) },
    token
  );
}

export async function fetchAIProposals(token?: string): Promise<AIProposal[]> {
  return requestJson<AIProposal[]>("/ai/proposals", { method: "GET" }, token);
}

export async function approveAIProposal(proposalId: string, token?: string): Promise<AIProposal> {
  return requestJson<AIProposal>(`/ai/proposals/${proposalId}/approve`, { method: "POST" }, token);
}

export async function rejectAIProposal(
  proposalId: string,
  rejectionReason: string,
  token?: string
): Promise<AIProposal> {
  return requestJson<AIProposal>(
    `/ai/proposals/${proposalId}/reject`,
    { method: "POST", body: JSON.stringify({ rejection_reason: rejectionReason }) },
    token
  );
}

export async function runSemanticSearch(
  query: string,
  limit = 5,
  token?: string
): Promise<SemanticSearchResponse> {
  return requestJson<SemanticSearchResponse>(
    "/ai/copilot/semantic-search",
    { method: "POST", body: JSON.stringify({ query, limit }) },
    token
  );
}

export async function fetchForecastAnalytics(
  quotaUsd?: number,
  staleDays = 14,
  token?: string
): Promise<ForecastAnalytics> {
  const params = new URLSearchParams();
  if (quotaUsd && quotaUsd > 0) params.set("quota_usd", String(quotaUsd));
  if (staleDays > 0) params.set("stale_days", String(staleDays));
  const qs = params.toString();
  const raw = await requestJson<ForecastAnalytics>(
    qs ? `/analytics/forecast?${qs}` : "/analytics/forecast",
    { method: "GET" },
    token
  );
  return {
    ...raw,
    closed_won_usd: Number(raw.closed_won_usd),
    closed_lost_usd: Number(raw.closed_lost_usd),
    open_pipeline_usd: Number(raw.open_pipeline_usd),
    commit_usd: Number(raw.commit_usd),
    best_case_usd: Number(raw.best_case_usd),
    weighted_open_usd: Number(raw.weighted_open_usd),
    total_projected_usd: Number(raw.total_projected_usd),
    win_rate: Number(raw.win_rate),
    avg_won_deal_usd: Number(raw.avg_won_deal_usd),
    avg_sales_cycle_days: Number(raw.avg_sales_cycle_days),
    sales_velocity_usd_per_day: Number(raw.sales_velocity_usd_per_day),
    quota_usd: raw.quota_usd !== null && raw.quota_usd !== undefined ? Number(raw.quota_usd) : null,
    pipeline_coverage_ratio:
      raw.pipeline_coverage_ratio !== null && raw.pipeline_coverage_ratio !== undefined
        ? Number(raw.pipeline_coverage_ratio)
        : null,
    usd_at_risk: Number(raw.usd_at_risk),
    at_risk_deals: raw.at_risk_deals.map((d) => ({
      ...d,
      normalized_amount_usd: Number(d.normalized_amount_usd),
    })),
    by_period: raw.by_period.map((p) => ({
      ...p,
      closed_won_usd: Number(p.closed_won_usd),
      commit_usd: Number(p.commit_usd),
      best_case_usd: Number(p.best_case_usd),
      pipeline_usd: Number(p.pipeline_usd),
      weighted_open_usd: Number(p.weighted_open_usd),
    })),
  };
}

export async function fetchFunnelAnalytics(token?: string): Promise<FunnelAnalytics> {
  const raw = await requestJson<FunnelAnalytics>("/analytics/funnel", { method: "GET" }, token);
  return {
    ...raw,
    stages: raw.stages.map((s) => ({
      ...s,
      conversion_to_next_pct: Number(s.conversion_to_next_pct),
      avg_dwell_days: Number(s.avg_dwell_days),
    })),
  };
}

export async function fetchAttributionAnalytics(token?: string): Promise<AttributionAnalytics> {
  const raw = await requestJson<AttributionAnalytics>(
    "/analytics/attribution",
    { method: "GET" },
    token
  );
  return {
    ...raw,
    total_closed_won_usd: Number(raw.total_closed_won_usd),
    channels: raw.channels.map((c) => ({
      ...c,
      win_rate: Number(c.win_rate),
      pipeline_generated_usd: Number(c.pipeline_generated_usd),
      closed_won_revenue_usd: Number(c.closed_won_revenue_usd),
      avg_deal_size_usd: Number(c.avg_deal_size_usd),
      revenue_share_pct: Number(c.revenue_share_pct),
    })),
  };
}

export async function importContactsCsv(
  payload: CSVImportPayload,
  token?: string
): Promise<CSVImportResponse> {
  return requestJson<CSVImportResponse>(
    "/data/contacts/import",
    { method: "POST", body: JSON.stringify(payload) },
    token
  );
}

export async function rollbackImportBatch(
  batchId: string,
  token?: string
): Promise<ImportBatchRollbackResponse> {
  return requestJson<ImportBatchRollbackResponse>(
    `/data/imports/${batchId}/rollback`,
    { method: "POST" },
    token
  );
}

export async function capturePipelineSnapshot(
  snapshotDate?: string,
  token?: string
): Promise<PipelineSnapshotResponse> {
  const qs = snapshotDate ? `?snapshot_date=${encodeURIComponent(snapshotDate)}` : "";
  const raw = await requestJson<PipelineSnapshotResponse>(
    `/analytics/snapshots${qs}`,
    { method: "POST" },
    token
  );
  return {
    ...raw,
    total_open_usd: Number(raw.total_open_usd),
  };
}

export async function fetchWaterfallBridge(
  fromDate?: string,
  toDate?: string,
  token?: string
): Promise<WaterfallBridge> {
  const params = new URLSearchParams();
  if (fromDate) params.set("from_date", fromDate);
  if (toDate) params.set("to_date", toDate);
  const qs = params.toString();
  const raw = await requestJson<WaterfallBridge>(
    qs ? `/analytics/waterfall?${qs}` : "/analytics/waterfall",
    { method: "GET" },
    token
  );
  return {
    ...raw,
    starting_open_usd: Number(raw.starting_open_usd),
    new_deals_usd: Number(raw.new_deals_usd),
    expansion_usd: Number(raw.expansion_usd),
    contraction_usd: Number(raw.contraction_usd),
    closed_won_usd: Number(raw.closed_won_usd),
    closed_lost_usd: Number(raw.closed_lost_usd),
    ending_open_usd: Number(raw.ending_open_usd),
  };
}

export async function fetchWinLossAnalytics(token?: string): Promise<WinLossAnalytics> {
  const raw = await requestJson<WinLossAnalytics>("/analytics/win-loss", { method: "GET" }, token);
  return {
    ...raw,
    total_lost_usd: Number(raw.total_lost_usd),
    by_category: raw.by_category.map((b) => ({ ...b, lost_usd: Number(b.lost_usd) })),
    by_competitor: raw.by_competitor.map((b) => ({ ...b, lost_usd: Number(b.lost_usd) })),
    by_missing_feature: raw.by_missing_feature.map((b) => ({ ...b, lost_usd: Number(b.lost_usd) })),
  };
}

export async function exportEntityCsv(
  entity: "contacts" | "deals" | "accounts",
  token?: string
): Promise<string> {
  const response = await fetchWithAuthRetry(`/data/export/${entity}`, { method: "GET" }, token);
  if (!response.ok) {
    throw new ApiError(
      response.status,
      `Error al exportar ${entity} (HTTP ${response.status})`
    );
  }
  return response.text();
}
