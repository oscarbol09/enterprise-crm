export const PUBLIC_ROUTES = new Set([
  "/login",
  "/invite/accept",
  "/forgot-password",
  "/reset-password",
]);

const CONTROL_CHAR_RE = /[\u0000-\u001f\u007f]/;

export function isPublicPath(pathname: string): boolean {
  if (PUBLIC_ROUTES.has(pathname)) {
    return true;
  }
  return (
    pathname.startsWith("/api/") ||
    pathname.startsWith("/_next/") ||
    pathname === "/favicon.ico"
  );
}

export function sanitizeNextPath(nextParam: string | null | undefined): string {
  if (!nextParam) {
    return "/deals";
  }
  const trimmed = nextParam.trim();
  if (
    !trimmed.startsWith("/") ||
    trimmed.startsWith("//") ||
    trimmed.includes("\\") ||
    CONTROL_CHAR_RE.test(trimmed)
  ) {
    return "/deals";
  }
  try {
    const parsed = new URL(trimmed, "https://guard.local");
    if (
      parsed.origin !== "https://guard.local" ||
      !parsed.pathname.startsWith("/") ||
      parsed.pathname.startsWith("//")
    ) {
      return "/deals";
    }
    return `${parsed.pathname}${parsed.search}${parsed.hash}`;
  } catch {
    return "/deals";
  }
}

export function resolveRouteGuardRedirect(
  pathname: string,
  hasSessionCookie: boolean,
  search = ""
): string | null {
  if (!hasSessionCookie) {
    if (isPublicPath(pathname)) {
      return null;
    }
    const target = `${pathname}${search}`;
    return `/login?next=${encodeURIComponent(target)}`;
  }

  if (pathname === "/login") {
    const params = new URLSearchParams(search.startsWith("?") ? search.slice(1) : search);
    return sanitizeNextPath(params.get("next"));
  }

  return null;
}
