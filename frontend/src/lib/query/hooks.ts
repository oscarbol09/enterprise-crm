"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  createTeam,
  deleteTeam,
  fetchAccounts,
  fetchContacts,
  fetchDeals,
  fetchInvitations,
  fetchPipelineStages,
  fetchTeams,
  fetchUsers,
  inviteUser,
  qualifyLead,
  revokeInvitation,
  updateContact,
  updateTeam,
  updateUser,
  type FetchContactsFilter,
} from "../api-client";
import type {
  ContactUpdatePayload,
  InviteUserPayload,
  LeadQualifyPayload,
  TeamPayload,
  UserUpdatePayload,
} from "../../types/crm";

export const queryKeys = {
  contacts: (filters?: FetchContactsFilter) => ["contacts", filters ?? {}] as const,
  leads: (filters?: FetchContactsFilter) => ["leads", filters ?? {}] as const,
  deals: (q?: string) => ["deals", { q: q ?? "" }] as const,
  stages: ["pipeline-stages"] as const,
  accounts: (q?: string) => ["accounts", { q: q ?? "" }] as const,
  users: ["users"] as const,
  invitations: ["invitations"] as const,
  teams: ["teams"] as const,
};

export function useContactsQuery(
  token: string | null | undefined,
  filters?: FetchContactsFilter,
  enabled = true
) {
  return useQuery({
    queryKey: queryKeys.contacts(filters),
    queryFn: () => fetchContacts(filters, token ?? undefined),
    enabled: Boolean(token) && enabled,
  });
}

export function useLeadsQuery(
  token: string | null | undefined,
  filters?: FetchContactsFilter,
  enabled = true
) {
  return useQuery({
    queryKey: queryKeys.leads(filters),
    queryFn: () => fetchContacts(filters, token ?? undefined),
    enabled: Boolean(token) && enabled,
  });
}

export function useUpdateContactMutation(token: string | null | undefined) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ contactId, payload }: { contactId: string; payload: ContactUpdatePayload }) =>
      updateContact(contactId, payload, token ?? undefined),
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["contacts"] }),
        queryClient.invalidateQueries({ queryKey: ["leads"] }),
      ]);
    },
  });
}

export function useQualifyLeadMutation(token: string | null | undefined) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ contactId, payload }: { contactId: string; payload: LeadQualifyPayload }) =>
      qualifyLead(contactId, payload, token ?? undefined),
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["leads"] }),
        queryClient.invalidateQueries({ queryKey: ["contacts"] }),
        queryClient.invalidateQueries({ queryKey: ["deals"] }),
        queryClient.invalidateQueries({ queryKey: ["accounts"] }),
      ]);
    },
  });
}

export function useDealsQuery(token: string | null | undefined, q?: string, enabled = true) {
  return useQuery({
    queryKey: queryKeys.deals(q),
    queryFn: () => fetchDeals(token ?? undefined, q),
    enabled: Boolean(token) && enabled,
  });
}

export function usePipelineStagesQuery(token: string | null | undefined, enabled = true) {
  return useQuery({
    queryKey: queryKeys.stages,
    queryFn: () => fetchPipelineStages(token ?? undefined),
    enabled: Boolean(token) && enabled,
  });
}

export function useAccountsQuery(token: string | null | undefined, q?: string, enabled = true) {
  return useQuery({
    queryKey: queryKeys.accounts(q),
    queryFn: () => fetchAccounts(token ?? undefined, q),
    enabled: Boolean(token) && enabled,
  });
}

export function useUsersQuery(token: string | null | undefined, enabled = true) {
  return useQuery({
    queryKey: queryKeys.users,
    queryFn: () => fetchUsers(token ?? undefined),
    enabled: Boolean(token) && enabled,
  });
}

export function useInvitationsQuery(token: string | null | undefined, enabled = true) {
  return useQuery({
    queryKey: queryKeys.invitations,
    queryFn: () => fetchInvitations(token ?? undefined),
    enabled: Boolean(token) && enabled,
  });
}

export function useTeamsQuery(token: string | null | undefined, enabled = true) {
  return useQuery({
    queryKey: queryKeys.teams,
    queryFn: () => fetchTeams(token ?? undefined),
    enabled: Boolean(token) && enabled,
  });
}

export function useInviteUserMutation(token: string | null | undefined) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: InviteUserPayload) => inviteUser(payload, token ?? undefined),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: queryKeys.invitations });
    },
  });
}

export function useRevokeInvitationMutation(token: string | null | undefined) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (invitationId: string) => revokeInvitation(invitationId, token ?? undefined),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: queryKeys.invitations });
    },
  });
}

export function useUpdateUserMutation(token: string | null | undefined) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ userId, payload }: { userId: string; payload: UserUpdatePayload }) =>
      updateUser(userId, payload, token ?? undefined),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: queryKeys.users });
    },
  });
}

export function useTeamMutations(token: string | null | undefined) {
  const queryClient = useQueryClient();
  const invalidateTeams = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: queryKeys.teams }),
      queryClient.invalidateQueries({ queryKey: queryKeys.users }),
      queryClient.invalidateQueries({ queryKey: queryKeys.invitations }),
    ]);
  };

  const create = useMutation({
    mutationFn: (payload: TeamPayload) => createTeam(payload, token ?? undefined),
    onSuccess: invalidateTeams,
  });

  const update = useMutation({
    mutationFn: ({ teamId, payload }: { teamId: string; payload: Partial<TeamPayload> }) =>
      updateTeam(teamId, payload, token ?? undefined),
    onSuccess: invalidateTeams,
  });

  const remove = useMutation({
    mutationFn: (teamId: string) => deleteTeam(teamId, token ?? undefined),
    onSuccess: invalidateTeams,
  });

  return { create, update, remove };
}
