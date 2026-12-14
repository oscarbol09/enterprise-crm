import { parseApiErrorPayload } from "../schemas/common";
import { AuthTokenResponse, StageGateFieldRequirement } from "../../types/crm";

export const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || "/api/bff";

let inMemoryAccessToken: string | null = null;
let refreshInFlight: Promise<AuthTokenResponse | null> | null = null;

type SessionRefreshListener = (auth: AuthTokenResponse | null) => void;
const sessionRefreshListeners = new Set<SessionRefreshListener>();

export function subscribeSessionRefresh(listener: SessionRefreshListener): () => void {
  sessionRefreshListeners.add(listener);
  return () => {
    sessionRefreshListeners.delete(listener);
  };
}

export function setAccessToken(token: string | null): void {
  inMemoryAccessToken = token;
}

export function getAccessToken(): string | null {
  return inMemoryAccessToken;
}

export class ApiError extends Error {
  status: number;
  errorCode?: string;
  data: unknown;
  stageGateFields?: StageGateFieldRequirement[];

  constructor(
    status: number,
    message: string,
    data?: unknown,
    stageGateFields?: StageGateFieldRequirement[],
    errorCode?: string
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.data = data;
    this.stageGateFields = stageGateFields;
    this.errorCode = errorCode ?? parseApiErrorPayload(data).errorCode;
  }
}

export function buildAuthHeaders(explicitToken?: string): Record<string, string> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
  };
  const resolvedToken = explicitToken ?? inMemoryAccessToken;
  if (resolvedToken) {
    headers["Authorization"] = `Bearer ${resolvedToken}`;
  }
  return headers;
}

function parseStageGateHeader(headers: Headers): StageGateFieldRequirement[] | undefined {
  const raw = headers.get("X-Stage-Gate-Fields");
  if (!raw) return undefined;
  try {
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? (parsed as StageGateFieldRequirement[]) : undefined;
  } catch {
    return undefined;
  }
}

export async function refreshSessionSafe(): Promise<AuthTokenResponse | null> {
  if (!refreshInFlight) {
    refreshInFlight = (async () => {
      try {
        const resp = await fetch(`${API_BASE_URL}/auth/refresh`, {
          method: "POST",
          credentials: "include",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({}),
        });
        if (!resp.ok) {
          setAccessToken(null);
          sessionRefreshListeners.forEach((listener) => listener(null));
          return null;
        }
        const data = (await resp.json()) as AuthTokenResponse;
        setAccessToken(data.access_token);
        sessionRefreshListeners.forEach((listener) => listener(data));
        return data;
      } catch {
        setAccessToken(null);
        sessionRefreshListeners.forEach((listener) => listener(null));
        return null;
      } finally {
        refreshInFlight = null;
      }
    })();
  }
  return refreshInFlight;
}

export async function fetchWithAuthRetry(
  endpoint: string,
  options: RequestInit = {},
  token?: string,
  allowRefresh = true
): Promise<Response> {
  const response = await fetch(`${API_BASE_URL}${endpoint}`, {
    ...options,
    credentials: "include",
    headers: {
      ...buildAuthHeaders(token),
      ...(options.headers || {}),
    },
  });

  if (response.status === 401 && allowRefresh && !endpoint.startsWith("/auth/")) {
    const refreshed = await refreshSessionSafe();
    if (refreshed?.access_token) {
      return fetch(`${API_BASE_URL}${endpoint}`, {
        ...options,
        credentials: "include",
        headers: {
          ...buildAuthHeaders(refreshed.access_token),
          ...(options.headers || {}),
        },
      });
    }
  }

  return response;
}

export async function requestJson<T>(
  endpoint: string,
  options: RequestInit = {},
  token?: string,
  allowRefresh = true
): Promise<T> {
  const response = await fetchWithAuthRetry(endpoint, options, token, allowRefresh);

  if (response.status === 204) {
    return undefined as T;
  }

  const text = await response.text();
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = text;
    }
  }

  if (!response.ok) {
    const parsedError = parseApiErrorPayload(data);
    const message = parsedError.message ?? `HTTP Error ${response.status}`;
    const stageGateFields = parseStageGateHeader(response.headers);
    throw new ApiError(response.status, message, data, stageGateFields, parsedError.errorCode);
  }

  return data as T;
}
