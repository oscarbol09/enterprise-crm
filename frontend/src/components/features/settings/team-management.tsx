"use client";

import React, { useState } from "react";
import { AlertCircle, CheckCircle2, MailPlus, Shield, Trash2, Users } from "lucide-react";
import { useAuth } from "../../../lib/auth-context";
import { useAppLocale, useSafeTranslations } from "../../../lib/i18n/provider";
import {
  useInvitationsQuery,
  useInviteUserMutation,
  useRevokeInvitationMutation,
  useTeamMutations,
  useTeamsQuery,
  useUpdateUserMutation,
  useUsersQuery,
} from "../../../lib/query/hooks";
import { InviteUserSchema } from "../../../lib/schemas";
import { Badge } from "../../ui/badge";
import { Button } from "../../ui/button";

export function TeamManagement() {
  const { user, accessToken } = useAuth();
  const { translateError } = useAppLocale();
  const t = useSafeTranslations("teamSettings");
  const tCommon = useSafeTranslations("common");

  const isAdmin = user?.role === "admin";
  const usersQuery = useUsersQuery(accessToken, isAdmin);
  const invitationsQuery = useInvitationsQuery(accessToken, isAdmin);
  const teamsQuery = useTeamsQuery(accessToken, isAdmin);

  const inviteMutation = useInviteUserMutation(accessToken);
  const revokeMutation = useRevokeInvitationMutation(accessToken);
  const updateUserMutation = useUpdateUserMutation(accessToken);
  const teamMutations = useTeamMutations(accessToken);

  const [inviteName, setInviteName] = useState("");
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState<"sales_rep" | "sales_manager" | "readonly">("sales_rep");
  const [inviteTeamId, setInviteTeamId] = useState("");
  const [teamName, setTeamName] = useState("");
  const [teamDescription, setTeamDescription] = useState("");
  const [feedback, setFeedback] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  if (!isAdmin) {
    return (
      <div className="p-6 max-w-4xl mx-auto">
        <div className="p-4 border border-border rounded-xl bg-card text-sm text-muted-foreground">
          {t("adminOnlyNotice")}
        </div>
      </div>
    );
  }

  const handleInvite = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setFeedback(null);
    const parsed = InviteUserSchema.safeParse({
      full_name: inviteName,
      email: inviteEmail,
      role: inviteRole,
      team_id: inviteTeamId || null,
    });
    if (!parsed.success) {
      setError(parsed.error.issues[0]?.message ?? translateError("VALIDATION_ERROR"));
      return;
    }
    try {
      await inviteMutation.mutateAsync(parsed.data);
      setInviteName("");
      setInviteEmail("");
      setInviteTeamId("");
      setFeedback(t("inviteSent"));
    } catch (err) {
      setError(translateError(err));
    }
  };

  const handleCreateTeam = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!teamName.trim()) return;
    setError(null);
    try {
      await teamMutations.create.mutateAsync({
        name: teamName.trim(),
        description: teamDescription.trim() || null,
      });
      setTeamName("");
      setTeamDescription("");
    } catch (err) {
      setError(translateError(err));
    }
  };

  const handleDeleteTeam = async (teamId: string) => {
    setError(null);
    try {
      await teamMutations.remove.mutateAsync(teamId);
    } catch (err) {
      setError(translateError(err));
    }
  };

  const handleRevokeInvitation = async (invitationId: string) => {
    setError(null);
    try {
      await revokeMutation.mutateAsync(invitationId);
    } catch (err) {
      setError(translateError(err));
    }
  };

  const handleToggleUserActive = async (userId: string, nextActive: boolean) => {
    setError(null);
    try {
      await updateUserMutation.mutateAsync({ userId, payload: { is_active: nextActive } });
    } catch (err) {
      setError(translateError(err));
    }
  };

  const handleChangeUserRole = async (
    userId: string,
    role: "admin" | "sales_manager" | "sales_rep" | "readonly"
  ) => {
    setError(null);
    try {
      await updateUserMutation.mutateAsync({ userId, payload: { role } });
    } catch (err) {
      setError(translateError(err));
    }
  };

  const handleChangeUserTeam = async (userId: string, teamId: string) => {
    setError(null);
    try {
      await updateUserMutation.mutateAsync({ userId, payload: { team_id: teamId || null } });
    } catch (err) {
      setError(translateError(err));
    }
  };

  const teams = teamsQuery.data ?? [];
  const members = usersQuery.data ?? [];
  const invitations = invitationsQuery.data ?? [];

  return (
    <div className="flex flex-col gap-6 p-6 max-w-6xl w-full mx-auto">
      <div className="border-b border-border pb-4">
        <h1 className="text-xl font-bold text-foreground">{t("title")}</h1>
        <p className="text-xs text-muted-foreground mt-1">{t("subtitle")}</p>
      </div>

      {error && (
        <div
          role="alert"
          className="flex items-center gap-2 p-3 text-xs text-destructive bg-destructive/10 border border-destructive/20 rounded-lg"
        >
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {feedback && (
        <div className="flex items-center gap-2 p-3 text-xs text-emerald-700 dark:text-emerald-300 bg-emerald-500/10 border border-emerald-500/20 rounded-lg">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span>{feedback}</span>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <section className="bg-card border border-border rounded-xl p-5 flex flex-col gap-4">
          <div className="flex items-center gap-2">
            <MailPlus className="h-4 w-4 text-primary" />
            <h2 className="text-sm font-semibold text-foreground">{t("inviteTitle")}</h2>
          </div>
          <form onSubmit={handleInvite} className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div className="flex flex-col gap-1">
              <label htmlFor="invite-name" className="text-xs font-medium">
                {t("inviteName")}
              </label>
              <input
                id="invite-name"
                type="text"
                required
                value={inviteName}
                onChange={(e) => setInviteName(e.target.value)}
                className="h-9 px-3 bg-background border border-border rounded-md text-sm"
              />
            </div>
            <div className="flex flex-col gap-1">
              <label htmlFor="invite-email" className="text-xs font-medium">
                {t("inviteEmail")}
              </label>
              <input
                id="invite-email"
                type="email"
                required
                value={inviteEmail}
                onChange={(e) => setInviteEmail(e.target.value)}
                className="h-9 px-3 bg-background border border-border rounded-md text-sm"
              />
            </div>
            <div className="flex flex-col gap-1">
              <label htmlFor="invite-role" className="text-xs font-medium">
                {t("inviteRole")}
              </label>
              <select
                id="invite-role"
                value={inviteRole}
                onChange={(e) =>
                  setInviteRole(e.target.value as "sales_rep" | "sales_manager" | "readonly")
                }
                className="h-9 px-3 bg-background border border-border rounded-md text-sm"
              >
                <option value="sales_rep">sales_rep</option>
                <option value="sales_manager">sales_manager</option>
                <option value="readonly">readonly</option>
              </select>
            </div>
            <div className="flex flex-col gap-1">
              <label htmlFor="invite-team" className="text-xs font-medium">
                {t("inviteTeam")}
              </label>
              <select
                id="invite-team"
                value={inviteTeamId}
                onChange={(e) => setInviteTeamId(e.target.value)}
                className="h-9 px-3 bg-background border border-border rounded-md text-sm"
              >
                <option value="">{t("noTeam")}</option>
                {teams.map((team) => (
                  <option key={team.id} value={team.id}>
                    {team.name}
                  </option>
                ))}
              </select>
            </div>
            <div className="sm:col-span-2 flex justify-end">
              <Button type="submit" variant="primary" size="sm" isLoading={inviteMutation.isPending}>
                {t("inviteSubmit")}
              </Button>
            </div>
          </form>
        </section>

        <section className="bg-card border border-border rounded-xl p-5 flex flex-col gap-4">
          <div className="flex items-center gap-2">
            <Users className="h-4 w-4 text-primary" />
            <h2 className="text-sm font-semibold text-foreground">{t("teamsTitle")}</h2>
          </div>
          <form onSubmit={handleCreateTeam} className="flex flex-col sm:flex-row gap-2">
            <input
              type="text"
              required
              aria-label={t("teamName")}
              placeholder={t("teamName")}
              value={teamName}
              onChange={(e) => setTeamName(e.target.value)}
              className="flex-1 h-9 px-3 bg-background border border-border rounded-md text-sm"
            />
            <input
              type="text"
              aria-label={t("teamDescription")}
              placeholder={t("teamDescription")}
              value={teamDescription}
              onChange={(e) => setTeamDescription(e.target.value)}
              className="flex-1 h-9 px-3 bg-background border border-border rounded-md text-sm"
            />
            <Button type="submit" variant="secondary" size="sm" isLoading={teamMutations.create.isPending}>
              {t("createTeam")}
            </Button>
          </form>
          <div className="flex flex-col gap-2">
            {teams.map((team) => (
              <div
                key={team.id}
                className="flex items-center justify-between px-3 py-2 border border-border rounded-lg text-xs"
              >
                <div>
                  <span className="font-medium text-foreground">{team.name}</span>
                  {team.description && (
                    <span className="text-muted-foreground ml-2">{team.description}</span>
                  )}
                </div>
                <button
                  type="button"
                  aria-label={`${tCommon("delete")} ${team.name}`}
                  onClick={() => void handleDeleteTeam(team.id)}
                  className="text-muted-foreground hover:text-destructive p-1"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            ))}
          </div>
        </section>
      </div>

      <section className="bg-card border border-border rounded-xl p-5 flex flex-col gap-3">
        <div className="flex items-center gap-2">
          <Shield className="h-4 w-4 text-primary" />
          <h2 className="text-sm font-semibold text-foreground">{t("usersTitle")}</h2>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b border-border text-left text-muted-foreground">
                <th className="py-2 pr-3 font-medium">Usuario</th>
                <th className="py-2 pr-3 font-medium">Rol</th>
                <th className="py-2 pr-3 font-medium">Equipo</th>
                <th className="py-2 pr-3 font-medium">Estado</th>
                <th className="py-2 text-right font-medium">Acción</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {members.map((member) => (
                <tr key={member.id}>
                  <td className="py-2.5 pr-3">
                    <div className="font-medium text-foreground">{member.full_name}</div>
                    <div className="text-muted-foreground">{member.email}</div>
                  </td>
                  <td className="py-2.5 pr-3">
                    <select
                      aria-label={`Rol ${member.email}`}
                      value={member.role}
                      onChange={(e) =>
                        void handleChangeUserRole(
                          member.id,
                          e.target.value as "admin" | "sales_manager" | "sales_rep" | "readonly"
                        )
                      }
                      className="h-8 px-2 bg-background border border-border rounded text-xs"
                    >
                      <option value="admin">admin</option>
                      <option value="sales_manager">sales_manager</option>
                      <option value="sales_rep">sales_rep</option>
                      <option value="readonly">readonly</option>
                    </select>
                  </td>
                  <td className="py-2.5 pr-3">
                    <select
                      aria-label={`Equipo ${member.email}`}
                      value={member.team_id ?? ""}
                      onChange={(e) => void handleChangeUserTeam(member.id, e.target.value)}
                      className="h-8 px-2 bg-background border border-border rounded text-xs"
                    >
                      <option value="">{t("noTeam")}</option>
                      {teams.map((team) => (
                        <option key={team.id} value={team.id}>
                          {team.name}
                        </option>
                      ))}
                    </select>
                  </td>
                  <td className="py-2.5 pr-3">
                    <Badge variant={member.is_active === false ? "warning" : "secondary"}>
                      {member.is_active === false ? "Inactivo" : "Activo"}
                    </Badge>
                  </td>
                  <td className="py-2.5 text-right">
                    <Button
                      type="button"
                      size="sm"
                      variant="secondary"
                      onClick={() =>
                        void handleToggleUserActive(member.id, member.is_active === false)
                      }
                    >
                      {member.is_active === false ? t("activate") : t("deactivate")}
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {invitations.length > 0 && (
        <section className="bg-card border border-border rounded-xl p-5 flex flex-col gap-3">
          <h2 className="text-sm font-semibold text-foreground">{t("invitationsTitle")}</h2>
          <div className="flex flex-col gap-2">
            {invitations.map((inv) => {
              const statusLabel = inv.accepted_at
                ? t("accepted")
                : inv.revoked_at
                  ? t("revoked")
                  : t("pending");
              return (
                <div
                  key={inv.id}
                  className="flex items-center justify-between px-3 py-2 border border-border rounded-lg text-xs"
                >
                  <div>
                    <span className="font-medium text-foreground">{inv.full_name}</span>{" "}
                    <span className="text-muted-foreground">({inv.email}) · {inv.role}</span>
                  </div>
                  <div className="flex items-center gap-2">
                    <Badge variant="secondary">{statusLabel}</Badge>
                    {!inv.accepted_at && !inv.revoked_at && (
                      <Button
                        type="button"
                        size="sm"
                        variant="ghost"
                        onClick={() => void handleRevokeInvitation(inv.id)}
                      >
                        {t("revoke")}
                      </Button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </section>
      )}
    </div>
  );
}
