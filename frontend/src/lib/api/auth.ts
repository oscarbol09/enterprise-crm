import {
  AcceptInvitePayload,
  AuthTokenResponse,
  ForgotPasswordPayload,
  InviteUserPayload,
  LoginPayload,
  RegisterWorkspacePayload,
  ResetPasswordPayload,
  Team,
  TeamPayload,
  UserInfo,
  UserInvitation,
  UserUpdatePayload,
} from "../../types/crm";
import { requestJson, setAccessToken } from "./http";

export async function loginUser(payload: LoginPayload): Promise<AuthTokenResponse> {
  const data = await requestJson<AuthTokenResponse>(
    "/auth/login",
    { method: "POST", body: JSON.stringify(payload) },
    undefined,
    false
  );
  setAccessToken(data.access_token);
  return data;
}

export async function registerWorkspace(
  payload: RegisterWorkspacePayload
): Promise<AuthTokenResponse> {
  const data = await requestJson<AuthTokenResponse>(
    "/auth/register",
    { method: "POST", body: JSON.stringify(payload) },
    undefined,
    false
  );
  setAccessToken(data.access_token);
  return data;
}

export async function acceptInvite(payload: AcceptInvitePayload): Promise<AuthTokenResponse> {
  const data = await requestJson<AuthTokenResponse>(
    "/auth/accept-invite",
    { method: "POST", body: JSON.stringify(payload) },
    undefined,
    false
  );
  setAccessToken(data.access_token);
  return data;
}

export async function forgotPassword(
  payload: ForgotPasswordPayload
): Promise<{ accepted: boolean }> {
  return requestJson<{ accepted: boolean }>(
    "/auth/forgot-password",
    { method: "POST", body: JSON.stringify(payload) },
    undefined,
    false
  );
}

export async function resetPassword(
  payload: ResetPasswordPayload
): Promise<{ reset: boolean }> {
  return requestJson<{ reset: boolean }>(
    "/auth/reset-password",
    { method: "POST", body: JSON.stringify(payload) },
    undefined,
    false
  );
}

export async function logoutUser(): Promise<void> {
  try {
    await requestJson<void>("/auth/logout", { method: "POST", body: JSON.stringify({}) }, undefined, false);
  } finally {
    setAccessToken(null);
  }
}

export async function fetchCurrentUser(token?: string): Promise<UserInfo> {
  return requestJson<UserInfo>("/auth/me", { method: "GET" }, token);
}

export async function updateMyPreferences(
  payload: { locale: "es" | "en"; full_name?: string },
  token?: string
): Promise<UserInfo> {
  return requestJson<UserInfo>(
    "/auth/me/preferences",
    { method: "PATCH", body: JSON.stringify(payload) },
    token
  );
}

export async function fetchUsers(token?: string): Promise<UserInfo[]> {
  return requestJson<UserInfo[]>("/users", { method: "GET" }, token);
}

export async function updateUser(
  userId: string,
  payload: UserUpdatePayload,
  token?: string
): Promise<UserInfo> {
  return requestJson<UserInfo>(
    `/users/${userId}`,
    { method: "PATCH", body: JSON.stringify(payload) },
    token
  );
}

export async function fetchInvitations(token?: string): Promise<UserInvitation[]> {
  return requestJson<UserInvitation[]>("/users/invitations", { method: "GET" }, token);
}

export async function inviteUser(
  payload: InviteUserPayload,
  token?: string
): Promise<UserInvitation> {
  return requestJson<UserInvitation>(
    "/users/invite",
    { method: "POST", body: JSON.stringify(payload) },
    token
  );
}

export async function revokeInvitation(invitationId: string, token?: string): Promise<void> {
  return requestJson<void>(`/users/invitations/${invitationId}`, { method: "DELETE" }, token);
}

export async function fetchTeams(token?: string): Promise<Team[]> {
  return requestJson<Team[]>("/teams", { method: "GET" }, token);
}

export async function createTeam(payload: TeamPayload, token?: string): Promise<Team> {
  return requestJson<Team>("/teams", { method: "POST", body: JSON.stringify(payload) }, token);
}

export async function updateTeam(
  teamId: string,
  payload: Partial<TeamPayload>,
  token?: string
): Promise<Team> {
  return requestJson<Team>(
    `/teams/${teamId}`,
    { method: "PATCH", body: JSON.stringify(payload) },
    token
  );
}

export async function deleteTeam(teamId: string, token?: string): Promise<void> {
  return requestJson<void>(`/teams/${teamId}`, { method: "DELETE" }, token);
}
