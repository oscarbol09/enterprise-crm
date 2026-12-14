import { NextRequest, NextResponse } from "next/server";
import { REFRESH_COOKIE_NAME } from "./lib/server/bff";
import { resolveRouteGuardRedirect } from "./lib/server/route-guard";

export function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  const hasSessionCookie = Boolean(request.cookies.get(REFRESH_COOKIE_NAME)?.value);
  const redirectTarget = resolveRouteGuardRedirect(pathname, hasSessionCookie, search);

  if (redirectTarget) {
    return NextResponse.redirect(new URL(redirectTarget, request.url));
  }
  return NextResponse.next();
}

export const config = {
  matcher: ["/((?!_next/static|_next/image|favicon.ico|api/).*)"],
};
