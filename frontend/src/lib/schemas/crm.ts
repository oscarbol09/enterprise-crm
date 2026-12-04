import { z } from "zod";

export const LeadStatusSchema = z.enum([
  "new",
  "attempting",
  "connected",
  "qualified",
  "unqualified",
]);

export const LifecycleStageSchema = z.enum([
  "lead",
  "marketing_qualified",
  "sales_qualified",
  "customer",
  "churned",
]);

const optionalEmail = z.preprocess((value) => {
  if (typeof value !== "string") return value;
  const trimmed = value.trim();
  return trimmed.length === 0 ? null : trimmed;
}, z.string().email().max(255).nullable().optional());

export const ContactCreateSchema = z.object({
  first_name: z.string().trim().min(1).max(100),
  last_name: z.string().trim().min(1).max(100),
  email: optionalEmail,
  phone: z.string().trim().max(50).optional(),
  job_title: z.string().trim().max(150).optional(),
  account_id: z.string().optional(),
  lifecycle_stage: LifecycleStageSchema.default("lead"),
  lead_status: LeadStatusSchema.default("new"),
  source_channel: z.string().trim().max(100).optional(),
  metadata: z.record(z.string(), z.unknown()).optional(),
});

export const ContactUpdateSchema = z.object({
  first_name: z.string().trim().min(1).max(100).optional(),
  last_name: z.string().trim().min(1).max(100).optional(),
  email: optionalEmail,
  phone: z.string().trim().max(50).optional(),
  job_title: z.string().trim().max(150).optional(),
  account_id: z.string().optional(),
  lifecycle_stage: LifecycleStageSchema.optional(),
  lead_status: LeadStatusSchema.optional(),
  source_channel: z.string().trim().max(100).optional(),
  lead_score: z.coerce.number().min(0).max(100).optional(),
  metadata: z.record(z.string(), z.unknown()).optional(),
});

export const ContactSchema = z
  .object({
    id: z.string(),
    tenant_id: z.string(),
    account_id: z.string().nullable().optional(),
    owner_id: z.string(),
    first_name: z.string(),
    last_name: z.string(),
    email: z.string().nullable().optional(),
    phone: z.string().nullable().optional(),
    job_title: z.string().nullable().optional(),
    lead_score: z.coerce.number(),
    lifecycle_stage: z.string(),
    lead_status: z.string().default("new"),
    source_channel: z.string().nullable().optional(),
    metadata: z.record(z.string(), z.unknown()).optional(),
    merged_into_id: z.string().nullable().optional(),
    created_at: z.string(),
    updated_at: z.string(),
  })
  .passthrough();

export const AccountSchema = z
  .object({
    id: z.string(),
    tenant_id: z.string(),
    parent_account_id: z.string().nullable().optional(),
    name: z.string(),
    industry: z.string().nullable().optional(),
    website: z.string().nullable().optional(),
    annual_revenue: z.coerce.number().nullable().optional(),
    employee_count: z.coerce.number().nullable().optional(),
    owner_id: z.string(),
    metadata: z.record(z.string(), z.unknown()).optional(),
    created_at: z.string(),
    updated_at: z.string(),
  })
  .passthrough();

export const DealSchema = z
  .object({
    id: z.string(),
    tenant_id: z.string(),
    pipeline_id: z.string(),
    stage_id: z.string(),
    account_id: z.string().nullable().optional(),
    contact_id: z.string().nullable().optional(),
    owner_id: z.string(),
    title: z.string(),
    amount: z.coerce.number(),
    currency: z.string(),
    exchange_rate_to_usd: z.coerce.number().optional(),
    normalized_amount_usd: z.coerce.number().optional(),
    expected_close_date: z.string().nullable().optional(),
    forecast_category: z.enum(["pipeline", "best_case", "commit", "closed", "omitted"]),
    win_probability: z.coerce.number(),
    is_won: z.boolean(),
    is_lost: z.boolean(),
    loss_reason: z.string().nullable().optional(),
    closed_at: z.string().nullable().optional(),
    metadata: z.record(z.string(), z.unknown()).optional(),
    stage_entered_at: z.string().nullable().optional(),
    last_interaction_at: z.string().nullable().optional(),
    close_date_push_count: z.number().optional(),
    created_at: z.string(),
    updated_at: z.string(),
  })
  .passthrough();

export const LeadQualifyRequestSchema = z.object({
  deal_title: z.string().trim().min(1).max(255),
  amount: z.coerce.number().min(0),
  currency: z.string().trim().length(3).regex(/^[A-Z]{3}$/).default("USD"),
  exchange_rate_to_usd: z.coerce.number().positive().optional(),
  stage_id: z.string().optional(),
  expected_close_date: z.string().optional(),
  source_channel: z.string().trim().max(100).optional(),
  deal_metadata: z.record(z.string(), z.unknown()).optional(),
  account_id: z.string().optional(),
  account_name: z.string().trim().min(1).max(255).optional(),
  account_industry: z.string().trim().max(100).optional(),
});

export const LeadQualifyResponseSchema = z.object({
  contact: ContactSchema,
  deal: DealSchema,
  account: AccountSchema.nullable().optional(),
});
