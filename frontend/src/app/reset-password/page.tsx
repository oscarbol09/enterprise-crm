"use client";

import React, { Suspense, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { AlertCircle, CheckCircle2, Lock } from "lucide-react";
import { resetPassword } from "../../lib/api-client";
import { ResetPasswordSchema } from "../../lib/schemas";
import { useAppLocale, useSafeTranslations } from "../../lib/i18n/provider";
import { Button } from "../../components/ui/button";

function ResetPasswordForm() {
  const searchParams = useSearchParams();
  const initialToken = searchParams.get("token") ?? "";
  const t = useSafeTranslations("auth");
  const tCommon = useSafeTranslations("common");
  const { translateError } = useAppLocale();

  const [token, setToken] = useState(initialToken);
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (newPassword !== confirmPassword) {
      setError(t("resetMismatch"));
      return;
    }

    const parsed = ResetPasswordSchema.safeParse({ token, new_password: newPassword });
    if (!parsed.success) {
      setError(parsed.error.issues[0]?.message ?? t("resetSubtitle"));
      return;
    }

    setIsSubmitting(true);
    try {
      await resetPassword(parsed.data);
      setDone(true);
    } catch (err) {
      setError(translateError(err));
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="w-full max-w-md bg-card border border-border rounded-xl shadow-subtle p-6 flex flex-col gap-5">
      <div>
        <h1 className="text-lg font-bold text-foreground">{t("resetTitle")}</h1>
        <p className="text-xs text-muted-foreground mt-1">{t("resetSubtitle")}</p>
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

      {done ? (
        <div className="flex items-start gap-2.5 p-3.5 text-xs text-emerald-700 dark:text-emerald-300 bg-emerald-500/10 border border-emerald-500/20 rounded-md">
          <CheckCircle2 className="h-4 w-4 shrink-0 mt-0.5" />
          <span>{t("resetSuccess")}</span>
        </div>
      ) : (
        <form onSubmit={handleSubmit} className="flex flex-col gap-3.5">
          <div className="flex flex-col gap-1.5">
            <label htmlFor="reset-token" className="text-xs font-medium text-foreground">
              {t("resetToken")}
            </label>
            <input
              id="reset-token"
              type="text"
              required
              value={token}
              onChange={(e) => setToken(e.target.value)}
              className="w-full h-10 px-3 bg-background border border-border rounded-md text-xs font-mono"
            />
          </div>

          <div className="flex flex-col gap-1.5">
            <label htmlFor="reset-password" className="text-xs font-medium text-foreground">
              {t("resetNewPassword")}
            </label>
            <div className="relative">
              <Lock className="absolute left-3 top-3 h-4 w-4 text-muted-foreground" />
              <input
                id="reset-password"
                type="password"
                required
                minLength={8}
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                className="w-full h-10 pl-9 pr-3 bg-background border border-border rounded-md text-sm"
              />
            </div>
          </div>

          <div className="flex flex-col gap-1.5">
            <label htmlFor="reset-confirm" className="text-xs font-medium text-foreground">
              {t("resetConfirmPassword")}
            </label>
            <input
              id="reset-confirm"
              type="password"
              required
              minLength={8}
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              className="w-full h-10 px-3 bg-background border border-border rounded-md text-sm"
            />
          </div>

          <Button type="submit" variant="primary" size="md" isLoading={isSubmitting}>
            {t("resetSubmit")}
          </Button>
        </form>
      )}

      <Link href="/login" className="text-xs text-primary hover:underline self-start">
        {tCommon("backToLogin")}
      </Link>
    </div>
  );
}

export default function ResetPasswordPage() {
  return (
    <div className="min-h-screen w-full flex items-center justify-center bg-background p-4">
      <Suspense fallback={<div className="text-xs text-muted-foreground">...</div>}>
        <ResetPasswordForm />
      </Suspense>
    </div>
  );
}
