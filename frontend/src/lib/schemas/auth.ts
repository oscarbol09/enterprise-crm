import { z } from "zod";

export const UserRoleSchema = z.enum(["admin", "sales_manager", "sales_rep", "readonly"]);
export const UserLocaleSchema = z.enum(["es", "en"]);

export const UserInfoSchema = z.object({
  id: z.string(),
  tenant_id: z.string(),
  email: z.string().email(),
  full_name: z.string().min(1),
  role: z.string(),
  team_id: z.string().nullable().optional(),
  locale: z.string().optional(),
  is_active: z.boolean().optional(),
  tenant_name: z.string().nullable().optional(),
  tenant_slug: z.string().nullable().optional(),
});

export const AuthTokenResponseSchema = z.object({
  access_token: z.string(),
  token_type: z.string(),
  expires_in: z.number(),
  refresh_token: z.string().default(""),
  user: UserInfoSchema,
});

export const LoginSchema = z.object({
  email: z.string().trim().email(),
  password: z.string().min(1),
  tenant_slug: z.string().trim().optional(),
});

export const RegisterWorkspaceSchema = z.object({
  tenant_name: z.string().trim().min(2).max(150),
  tenant_slug: z
    .string()
    .trim()
    .min(2)
    .max(80)
    .regex(/^[a-z0-9-]+$/),
  admin_full_name: z.string().trim().min(2).max(255),
  admin_email: z.string().trim().email(),
  password: z.string().min(8).max(128),
});

export const InviteUserSchema = z.object({
  email: z.string().trim().email().max(255),
  full_name: z.string().trim().min(2).max(255),
  role: UserRoleSchema,
  team_id: z.string().nullable().optional(),
});

export const AcceptInviteSchema = z.object({
  token: z.string().trim().min(16),
  password: z.string().min(8).max(128),
  full_name: z.string().trim().min(2).max(255).optional(),
  locale: UserLocaleSchema.default("es"),
});

export const ForgotPasswordSchema = z.object({
  email: z.string().trim().email().max(255),
  tenant_slug: z.string().trim().optional(),
});

export const ResetPasswordSchema = z.object({
  token: z.string().trim().min(16),
  new_password: z.string().min(8).max(128),
});

export const TeamSchema = z.object({
  id: z.string(),
  tenant_id: z.string(),
  name: z.string().min(1),
  description: z.string().nullable().optional(),
  created_at: z.string(),
  updated_at: z.string(),
});

export const UserInvitationSchema = z.object({
  id: z.string(),
  tenant_id: z.string(),
  email: z.string().email(),
  full_name: z.string(),
  role: z.string(),
  team_id: z.string().nullable().optional(),
  invited_by: z.string().optional(),
  expires_at: z.string(),
  accepted_at: z.string().nullable().optional(),
  revoked_at: z.string().nullable().optional(),
  created_at: z.string(),
});
