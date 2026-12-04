import { NextRequest, NextResponse } from "next/server";

export const REFRESH_COOKIE_NAME = "crm_refresh_token";
const REFRESH_MAX_AGE_SECONDS = 7 * 24 * 60 * 60;

const FORWARDED_RESPONSE_HEADERS = [
  "content-type",
  "content-disposition",
  "x-next-cursor",
  "x-stage-gate-fields",
  "x-correlation-id",
  "retry-after",
] as const;

export function getInternalApiBaseUrl(): string {
  const configured = process.env.INTERNAL_API_URL?.trim();
  if (configured) {
    return configured.replace(/\/+$/, "");
  }
  const publicUrl = process.env.NEXT_PUBLIC_API_URL?.trim();
  if (publicUrl && (publicUrl.startsWith("http://") || publicUrl.startsWith("https://"))) {
    return publicUrl.replace(/\/+$/, "");
  }
  return "http://localhost:8000/api/v1";
}

function isSecureCookie(request: NextRequest): boolean {
  if (process.env.AUTH_COOKIE_SECURE === "true") {
    return true;
  }
  if (process.env.AUTH_COOKIE_SECURE === "false") {
    return false;
  }
  const proto = request.headers.get("x-forwarded-proto");
  if (proto === "https") {
    return true;
  }
  return request.nextUrl.protocol === "https:";
}

function setRefreshCookie(response: NextResponse, refreshToken: string, secure: boolean): void {
  response.cookies.set({
    name: REFRESH_COOKIE_NAME,
    value: refreshToken,
    httpOnly: true,
    sameSite: "lax",
    secure,
    path: "/",
    maxAge: REFRESH_MAX_AGE_SECONDS,
  });
}

function clearRefreshCookie(response: NextResponse, secure: boolean): void {
  response.cookies.set({
    name: REFRESH_COOKIE_NAME,
    value: "",
    httpOnly: true,
    sameSite: "lax",
    secure,
    path: "/",
    maxAge: 0,
  });
}

function validatePathSegments(segments: string[]): string | null {
  if (segments.length === 0) {
    return null;
  }
  for (const segment of segments) {
    if (!segment || segment === "." || segment === ".." || segment.includes("/") || segment.includes("\\")) {
      return null;
    }
  }
  return segments.join("/");
}

function copySafeHeaders(upstream: Response, targetHeaders: Headers): void {
  for (const name of FORWARDED_RESPONSE_HEADERS) {
    const val = upstream.headers.get(name);
    if (val !== null) {
      targetHeaders.set(name, val);
    }
  }
}

function forwardClientContextHeaders(request: NextRequest, headers: Headers): void {
  const authHeader = request.headers.get("authorization");
  if (authHeader) {
    headers.set("Authorization", authHeader);
  }
  const acceptLanguage = request.headers.get("accept-language");
  if (acceptLanguage) {
    headers.set("Accept-Language", acceptLanguage);
  }
  const forwardedFor = request.headers.get("x-forwarded-for");
  const realIp = request.headers.get("x-real-ip");
  if (forwardedFor) {
    headers.set("X-Forwarded-For", forwardedFor);
  } else if (realIp) {
    headers.set("X-Forwarded-For", realIp);
  }
  if (realIp) {
    headers.set("X-Real-IP", realIp);
  }
  const correlationId = request.headers.get("x-correlation-id");
  if (correlationId) {
    headers.set("X-Correlation-ID", correlationId);
  }
}

async function readJsonObjectBody(
  request: NextRequest
): Promise<{ ok: true; data: Record<string, unknown> } | { ok: false }> {
  try {
    const text = await request.text();
    if (!text.trim()) {
      return { ok: true, data: {} };
    }
    const parsed = JSON.parse(text) as unknown;
    if (typeof parsed !== "object" || parsed === null || Array.isArray(parsed)) {
      return { ok: false };
    }
    return { ok: true, data: parsed as Record<string, unknown> };
  } catch {
    return { ok: false };
  }
}

export async function proxyAuthEndpoint(
  request: NextRequest,
  subpathSegments: string[]
): Promise<NextResponse> {
  const joined = validatePathSegments(subpathSegments);
  if (!joined) {
    return NextResponse.json(
      { error_code: "BAD_REQUEST", detail: "Invalid auth endpoint path" },
      { status: 400 }
    );
  }

  const secure = isSecureCookie(request);
  const action = joined.toLowerCase();
  const method = request.method.toUpperCase();
  const targetUrl = `${getInternalApiBaseUrl()}/auth/${joined}${request.nextUrl.search}`;

  const headers = new Headers();
  forwardClientContextHeaders(request, headers);

  let bodyText: string | undefined;
  if (method !== "GET" && method !== "HEAD") {
    headers.set("Content-Type", "application/json");
    const bodyResult = await readJsonObjectBody(request);
    if (!bodyResult.ok) {
      return NextResponse.json(
        { error_code: "BAD_REQUEST", detail: "Request body must be a valid JSON object" },
        { status: 400 }
      );
    }
    const jsonBody = bodyResult.data;
    if (action === "refresh" || action === "logout") {
      const cookieToken = request.cookies.get(REFRESH_COOKIE_NAME)?.value;
      const bodyToken = typeof jsonBody.refresh_token === "string" ? jsonBody.refresh_token : undefined;
      const resolvedToken = bodyToken || cookieToken;
      if (action === "refresh" && !resolvedToken) {
        const missingResp = NextResponse.json(
          { error_code: "AUTH_MISSING_REFRESH_TOKEN", detail: "Missing refresh token" },
          { status: 401 }
        );
        clearRefreshCookie(missingResp, secure);
        return missingResp;
      }
      if (resolvedToken) {
        jsonBody.refresh_token = resolvedToken;
      }
    }
    bodyText = JSON.stringify(jsonBody);
  }

  let upstream: Response;
  try {
    upstream = await fetch(targetUrl, {
      method,
      headers,
      body: bodyText,
      cache: "no-store",
    });
  } catch {
    return NextResponse.json(
      { error_code: "UPSTREAM_UNAVAILABLE", detail: "Authentication service unavailable" },
      { status: 502 }
    );
  }

  if (upstream.status === 204) {
    const emptyResp = new NextResponse(null, { status: 204 });
    if (action === "logout") {
      clearRefreshCookie(emptyResp, secure);
    }
    return emptyResp;
  }

  const rawText = await upstream.text();
  let parsedPayload: Record<string, unknown> | null = null;
  try {
    const maybeObj = JSON.parse(rawText) as unknown;
    if (typeof maybeObj === "object" && maybeObj !== null && !Array.isArray(maybeObj)) {
      parsedPayload = maybeObj as Record<string, unknown>;
    }
  } catch {
    parsedPayload = null;
  }

  const issuesCookie =
    upstream.ok &&
    (action === "login" || action === "register" || action === "accept-invite" || action === "refresh") &&
    parsedPayload &&
    typeof parsedPayload.refresh_token === "string" &&
    parsedPayload.refresh_token.length > 0;

  if (issuesCookie && parsedPayload) {
    const refreshToken = parsedPayload.refresh_token as string;
    const sanitizedPayload = { ...parsedPayload, refresh_token: "" };
    const resp = NextResponse.json(sanitizedPayload, { status: upstream.status });
    copySafeHeaders(upstream, resp.headers);
    setRefreshCookie(resp, refreshToken, secure);
    return resp;
  }

  const respHeaders = new Headers();
  copySafeHeaders(upstream, respHeaders);
  if (!respHeaders.has("content-type")) {
    respHeaders.set("content-type", "application/json");
  }
  const resp = new NextResponse(rawText, {
    status: upstream.status,
    headers: respHeaders,
  });

  if (
    action === "logout" ||
    (action === "refresh" && upstream.status === 401) ||
    (action === "reset-password" && upstream.ok)
  ) {
    clearRefreshCookie(resp, secure);
  }

  return resp;
}

export async function proxyBffEndpoint(
  request: NextRequest,
  pathSegments: string[]
): Promise<NextResponse> {
  if (pathSegments[0] === "auth") {
    return proxyAuthEndpoint(request, pathSegments.slice(1));
  }

  const joined = validatePathSegments(pathSegments);
  if (!joined) {
    return NextResponse.json(
      { error_code: "BAD_REQUEST", detail: "Invalid API path" },
      { status: 400 }
    );
  }

  const method = request.method.toUpperCase();
  const targetUrl = `${getInternalApiBaseUrl()}/${joined}${request.nextUrl.search}`;

  const headers = new Headers();
  forwardClientContextHeaders(request, headers);
  const contentType = request.headers.get("content-type");
  if (contentType) {
    headers.set("Content-Type", contentType);
  }

  const body =
    method !== "GET" && method !== "HEAD" ? await request.arrayBuffer() : undefined;

  let upstream: Response;
  try {
    upstream = await fetch(targetUrl, {
      method,
      headers,
      body: body && body.byteLength > 0 ? body : undefined,
      cache: "no-store",
    });
  } catch {
    return NextResponse.json(
      { error_code: "UPSTREAM_UNAVAILABLE", detail: "Upstream API service unavailable" },
      { status: 502 }
    );
  }

  if (upstream.status === 204) {
    return new NextResponse(null, { status: 204 });
  }

  const respHeaders = new Headers();
  copySafeHeaders(upstream, respHeaders);
  const payload = await upstream.arrayBuffer();
  return new NextResponse(payload, {
    status: upstream.status,
    headers: respHeaders,
  });
}
