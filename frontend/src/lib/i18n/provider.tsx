"use client";

import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { createTranslator, NextIntlClientProvider } from "next-intl";
import esMessages from "../../../messages/es.json";
import enMessages from "../../../messages/en.json";
import { ApiError, updateMyPreferences } from "../api-client";
import { useAuth } from "../auth-context";

export type AppLocale = "es" | "en";

const MESSAGES: Record<AppLocale, typeof esMessages> = {
  es: esMessages,
  en: enMessages,
};

const LOCALE_COOKIE = "crm_locale";

interface I18nContextValue {
  locale: AppLocale;
  setLocale: (next: AppLocale) => Promise<void>;
  translateError: (errOrCode: unknown, fallback?: string) => string;
}

const I18nContext = createContext<I18nContextValue | undefined>(undefined);

function readInitialLocale(): AppLocale {
  if (typeof document !== "undefined") {
    const match = document.cookie.match(/(?:^|;\s*)crm_locale=(es|en)(?:;|$)/);
    if (match) {
      return match[1] as AppLocale;
    }
  }
  return "es";
}

function writeLocaleCookie(locale: AppLocale): void {
  if (typeof document !== "undefined") {
    document.cookie = `${LOCALE_COOKIE}=${locale}; path=/; max-age=31536000; SameSite=Lax`;
    document.documentElement.lang = locale;
  }
}

export function translateErrorCode(
  locale: AppLocale,
  errOrCode: unknown,
  fallback?: string
): string {
  const code =
    typeof errOrCode === "string"
      ? errOrCode
      : errOrCode instanceof ApiError
        ? errOrCode.errorCode
        : undefined;
  const map = MESSAGES[locale].errorCodes as Record<string, string>;
  if (code && code in map) {
    return map[code];
  }
  if (errOrCode instanceof ApiError && errOrCode.message) {
    return errOrCode.message;
  }
  if (errOrCode instanceof Error && errOrCode.message) {
    return errOrCode.message;
  }
  return fallback ?? map.UNKNOWN_ERROR;
}

export function I18nProvider({ children }: { children: React.ReactNode }) {
  const auth = useAuth();
  const [localeOverride, setLocaleOverride] = useState<AppLocale | null>(null);
  const authLocale = auth.user?.locale;
  const locale: AppLocale =
    localeOverride ??
    (authLocale === "es" || authLocale === "en" ? authLocale : readInitialLocale());

  useEffect(() => {
    writeLocaleCookie(locale);
  }, [locale]);

  const setLocale = useCallback(
    async (next: AppLocale) => {
      setLocaleOverride(next);
      writeLocaleCookie(next);
      if (auth.accessToken) {
        try {
          const updated = await updateMyPreferences({ locale: next }, auth.accessToken);
          auth.updateLocalUser?.({ locale: updated.locale ?? next });
        } catch {
          // Keep optimistic UI locale even if network preference sync fails temporarily
        }
      }
    },
    [auth]
  );

  const translateError = useCallback(
    (errOrCode: unknown, fallback?: string) => translateErrorCode(locale, errOrCode, fallback),
    [locale]
  );

  const contextValue = useMemo(
    () => ({ locale, setLocale, translateError }),
    [locale, setLocale, translateError]
  );

  return (
    <I18nContext value={contextValue}>
      <NextIntlClientProvider locale={locale} messages={MESSAGES[locale]}>
        {children}
      </NextIntlClientProvider>
    </I18nContext>
  );
}

export function useAppLocale(): I18nContextValue {
  const ctx = useContext(I18nContext);
  if (ctx) {
    return ctx;
  }
  const fallbackLocale: AppLocale = "es";
  return {
    locale: fallbackLocale,
    setLocale: async (next: AppLocale) => {
      writeLocaleCookie(next);
    },
    translateError: (errOrCode: unknown, fallback?: string) =>
      translateErrorCode(fallbackLocale, errOrCode, fallback),
  };
}

type MessageNamespace = keyof typeof esMessages;

export function useSafeTranslations<N extends MessageNamespace>(namespace: N) {
  const { locale } = useAppLocale();
  return useMemo(
    () =>
      createTranslator({
        locale,
        messages: MESSAGES[locale],
        namespace,
      }),
    [locale, namespace]
  );
}
