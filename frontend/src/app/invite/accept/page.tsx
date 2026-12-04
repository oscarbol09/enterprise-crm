"use client";

import React, { Suspense, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { AlertCircle, Lock, User } from "lucide-react";
import { acceptInvite } from "../../../lib/api-client";
import { useAuth } from "../../../lib/auth-context";
import { AcceptInviteSchema } from "../../../lib/schemas";
import { useAppLocale, useSafeTranslations, type AppLocale } from "../../../lib/i18n/provider";
import { Button } from "../../../components/ui/button";

function AcceptInviteForm() {
  const searchParams = useSearchParams();
  const router = useRouter();
  const { setSession } = useAuth();
  const { locale: activeLocale, setLocale, translateError } = useAppLocale();
  const t = useSafeTranslations("auth");
  const tCommon = useSafeTranslations("common");

  const [token, setToken] = useState(searchParams.get("token") ?? "");
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [preferredLocale, setPreferredLocale] = useState<AppLocale>(activeLocale);
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    const parsed = AcceptInviteSchema.safeParse({
      token,
      full_name: fullName.trim() || undefined,
      password,
      locale: preferredLocale,
    });
    if (!parsed.success) {
      setError(parsed.error.issues[0]?.message ?? t("inviteSubtitle"));
      return;
    }

    setIsSubmitting(true);
    try {
      const auth = await acceptInvite(parsed.data);
      setSession?.(auth);
      await setLocale(preferredLocale);
      router.push("/deals");
    } catch (err) {
      setError(translateError(err));
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="w-full max-w-md bg-card border border-border rounded-xl shadow-subtle p-6 flex flex-col gap-5">
      <div>
        <h1 className="text-lg font-bold text-foreground">{t("inviteTitle")}</h1>
        <p className="text-xs text-muted-foreground mt-1">{t("inviteSubtitle")}</p>
      </div>

      {error && (
        <div
          role="alert"
          className="flex items-center gap-2 p-3 text-xs text-destructive bg-destructive/10 border border-destructive/20 rounded-md"
        >
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      <form onSubmit={handleSubmit} className="flex flex-col gap-3.5">
        {!searchParams.get("token") && (
          <div className="flex flex-col gap-1.5">
            <label htmlFor="invite-token" className="text-xs font-medium text-foreground">
              {t("resetToken")}
            </label>
            <input
              id="invite-token"
              type="text"
              required
              value={token}
              onChange={(e) => setToken(e.target.value)}
              className="w-full h-10 px-3 bg-background border border-border rounded-md text-xs font-mono"
            />
          </div>
        )}

        <div className="flex flex-col gap-1.5">
          <label htmlFor="invite-full-name" className="text-xs font-medium text-foreground">
            {t("inviteFullName")}
          </label>
          <div className="relative">
            <User className="absolute left-3 top-3 h-4 w-4 text-muted-foreground" />
            <input
              id="invite-full-name"
              type="text"
              required
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              className="w-full h-10 pl-9 pr-3 bg-background border border-border rounded-md text-sm"
            />
          </div>
        </div>

        <div className="flex flex-col gap-1.5">
          <label htmlFor="invite-password" className="text-xs font-medium text-foreground">
            {t("invitePassword")}
          </label>
          <div className="relative">
            <Lock className="absolute left-3 top-3 h-4 w-4 text-muted-foreground" />
            <input
              id="invite-password"
              type="password"
              required
              minLength={8}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full h-10 pl-9 pr-3 bg-background border border-border rounded-md text-sm"
            />
          </div>
        </div>

        <div className="flex flex-col gap-1.5">
          <label htmlFor="invite-locale" className="text-xs font-medium text-foreground">
            {t("inviteLocale")}
          </label>
          <select
            id="invite-locale"
            value={preferredLocale}
            onChange={(e) => setPreferredLocale(e.target.value as AppLocale)}
            className="w-full h-10 px-3 bg-background border border-border rounded-md text-sm"
          >
            <option value="es">Español (ES)</option>
            <option value="en">English (EN)</option>
          </select>
        </div>

        <Button type="submit" variant="primary" size="md" isLoading={isSubmitting}>
          {t("inviteSubmit")}
        </Button>
      </form>

      <Link href="/login" className="text-xs text-primary hover:underline self-start">
        {tCommon("backToLogin")}
      </Link>
    </div>
  );
}

export default function AcceptInvitePage() {
  return (
    <div className="min-h-screen w-full flex items-center justify-center bg-background p-4">
      <Suspense fallback={<div className="text-xs text-muted-foreground">...</div>}>
        <AcceptInviteForm />
      </Suspense>
    </div>
  );
}
