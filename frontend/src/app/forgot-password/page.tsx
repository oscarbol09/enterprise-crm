"use client";

import React, { useState } from "react";
import Link from "next/link";
import { AlertCircle, CheckCircle2, Mail } from "lucide-react";
import { forgotPassword } from "../../lib/api-client";
import { ForgotPasswordSchema } from "../../lib/schemas";
import { useAppLocale, useSafeTranslations } from "../../lib/i18n/provider";
import { Button } from "../../components/ui/button";

export default function ForgotPasswordPage() {
  const t = useSafeTranslations("auth");
  const tCommon = useSafeTranslations("common");
  const { translateError } = useAppLocale();

  const [email, setEmail] = useState("");
  const [tenantSlug, setTenantSlug] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sent, setSent] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    const parsed = ForgotPasswordSchema.safeParse({
      email,
      tenant_slug: tenantSlug.trim() || undefined,
    });
    if (!parsed.success) {
      setError(parsed.error.issues[0]?.message ?? tCommon("save"));
      return;
    }

    setIsSubmitting(true);
    try {
      await forgotPassword(parsed.data);
      setSent(true);
    } catch (err) {
      setError(translateError(err));
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen w-full flex items-center justify-center bg-background p-4">
      <div className="w-full max-w-md bg-card border border-border rounded-xl shadow-subtle p-6 flex flex-col gap-5">
        <div>
          <h1 className="text-lg font-bold text-foreground">{t("forgotTitle")}</h1>
          <p className="text-xs text-muted-foreground mt-1">{t("forgotSubtitle")}</p>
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

        {sent ? (
          <div className="flex items-start gap-2.5 p-3.5 text-xs text-emerald-700 dark:text-emerald-300 bg-emerald-500/10 border border-emerald-500/20 rounded-md">
            <CheckCircle2 className="h-4 w-4 shrink-0 mt-0.5" />
            <span>{t("forgotSent")}</span>
          </div>
        ) : (
          <form onSubmit={handleSubmit} className="flex flex-col gap-3.5">
            <div className="flex flex-col gap-1.5">
              <label htmlFor="forgot-email" className="text-xs font-medium text-foreground">
                {t("email")}
              </label>
              <div className="relative">
                <Mail className="absolute left-3 top-3 h-4 w-4 text-muted-foreground" />
                <input
                  id="forgot-email"
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="w-full h-10 pl-9 pr-3 bg-background border border-border rounded-md text-sm"
                />
              </div>
            </div>

            <div className="flex flex-col gap-1.5">
              <label htmlFor="forgot-slug" className="text-xs font-medium text-foreground">
                {t("tenantSlug")}{" "}
                <span className="text-muted-foreground font-normal">{t("slugOptional")}</span>
              </label>
              <input
                id="forgot-slug"
                type="text"
                value={tenantSlug}
                onChange={(e) => setTenantSlug(e.target.value.toLowerCase())}
                className="w-full h-10 px-3 bg-background border border-border rounded-md text-sm font-mono"
              />
            </div>

            <Button type="submit" variant="primary" size="md" isLoading={isSubmitting}>
              {t("forgotSubmit")}
            </Button>
          </form>
        )}

        <Link href="/login" className="text-xs text-primary hover:underline self-start">
          {tCommon("backToLogin")}
        </Link>
      </div>
    </div>
  );
}
