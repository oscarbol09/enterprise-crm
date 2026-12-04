"use client";

import React, { useState } from "react";
import { AlertCircle, X } from "lucide-react";
import { Contact } from "../../../types/crm";
import { useAuth } from "../../../lib/auth-context";
import { useAppLocale, useSafeTranslations } from "../../../lib/i18n/provider";
import {
  useAccountsQuery,
  usePipelineStagesQuery,
  useQualifyLeadMutation,
} from "../../../lib/query/hooks";
import { LeadQualifyRequestSchema } from "../../../lib/schemas";
import { Button } from "../../ui/button";

interface LeadQualifyModalProps {
  lead: Contact | null;
  onClose: () => void;
  onSuccess: (dealTitle: string) => void;
}

export function LeadQualifyModal({ lead, onClose, onSuccess }: LeadQualifyModalProps) {
  const { accessToken } = useAuth();
  const { translateError } = useAppLocale();
  const t = useSafeTranslations("leads");
  const tCommon = useSafeTranslations("common");

  const stagesQuery = usePipelineStagesQuery(accessToken, Boolean(lead));
  const accountsQuery = useAccountsQuery(accessToken, undefined, Boolean(lead));
  const qualifyMutation = useQualifyLeadMutation(accessToken);

  const [dealTitle, setDealTitle] = useState("");
  const [amount, setAmount] = useState("5000");
  const [currency, setCurrency] = useState("USD");
  const [stageId, setStageId] = useState("");
  const [accountId, setAccountId] = useState("");
  const [accountName, setAccountName] = useState("");
  const [error, setError] = useState<string | null>(null);

  if (!lead) return null;

  const openStages = (stagesQuery.data ?? []).filter((s) => !s.is_closed_won && !s.is_closed_lost);
  const accounts = accountsQuery.data ?? [];

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    const parsed = LeadQualifyRequestSchema.safeParse({
      deal_title: dealTitle,
      amount: Number(amount),
      currency: currency.toUpperCase(),
      stage_id: stageId || openStages[0]?.id,
      account_id: accountId || undefined,
      account_name: !accountId && accountName.trim() ? accountName.trim() : undefined,
    });
    if (!parsed.success) {
      setError(parsed.error.issues[0]?.message ?? translateError("VALIDATION_ERROR"));
      return;
    }

    try {
      const res = await qualifyMutation.mutateAsync({
        contactId: lead.id,
        payload: parsed.data,
      });
      onSuccess(res.deal.title);
    } catch (err) {
      setError(translateError(err));
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-background/80 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-label={t("qualifyModalTitle")}
      onClick={onClose}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-lg bg-card border border-border rounded-xl shadow-elevated p-6 flex flex-col gap-4"
      >
        <div className="flex items-start justify-between">
          <div>
            <h2 className="text-base font-bold text-foreground">{t("qualifyModalTitle")}</h2>
            <p className="text-xs text-muted-foreground mt-0.5">
              {lead.first_name} {lead.last_name} {lead.email ? `· ${lead.email}` : ""}
            </p>
          </div>
          <button type="button" onClick={onClose} className="text-muted-foreground hover:text-foreground">
            <X className="h-4 w-4" />
          </button>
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

        <form onSubmit={handleSubmit} className="flex flex-col gap-3">
          <div className="flex flex-col gap-1">
            <label htmlFor="qualify-deal-title" className="text-xs font-medium">
              {t("dealTitleLabel")}
            </label>
            <input
              id="qualify-deal-title"
              type="text"
              required
              value={dealTitle}
              onChange={(e) => setDealTitle(e.target.value)}
              className="h-9 px-3 bg-background border border-border rounded-md text-sm"
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div className="flex flex-col gap-1">
              <label htmlFor="qualify-amount" className="text-xs font-medium">
                {t("amountLabel")}
              </label>
              <input
                id="qualify-amount"
                type="number"
                min="0"
                step="0.01"
                required
                value={amount}
                onChange={(e) => setAmount(e.target.value)}
                className="h-9 px-3 bg-background border border-border rounded-md text-sm font-mono"
              />
            </div>

            <div className="flex flex-col gap-1">
              <label htmlFor="qualify-currency" className="text-xs font-medium">
                {t("currencyLabel")}
              </label>
              <select
                id="qualify-currency"
                value={currency}
                onChange={(e) => setCurrency(e.target.value)}
                className="h-9 px-3 bg-background border border-border rounded-md text-sm font-mono"
              >
                <option value="USD">USD</option>
                <option value="COP">COP</option>
                <option value="EUR">EUR</option>
                <option value="MXN">MXN</option>
              </select>
            </div>
          </div>

          {openStages.length > 0 && (
            <div className="flex flex-col gap-1">
              <label htmlFor="qualify-stage" className="text-xs font-medium">
                {t("stageLabel")}
              </label>
              <select
                id="qualify-stage"
                value={stageId || openStages[0]?.id || ""}
                onChange={(e) => setStageId(e.target.value)}
                className="h-9 px-3 bg-background border border-border rounded-md text-sm"
              >
                {openStages.map((stage) => (
                  <option key={stage.id} value={stage.id}>
                    {stage.name}
                  </option>
                ))}
              </select>
            </div>
          )}

          {!lead.account_id && (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div className="flex flex-col gap-1">
                <label htmlFor="qualify-existing-account" className="text-xs font-medium">
                  {t("existingAccountLabel")}
                </label>
                <select
                  id="qualify-existing-account"
                  value={accountId}
                  onChange={(e) => setAccountId(e.target.value)}
                  className="h-9 px-3 bg-background border border-border rounded-md text-sm"
                >
                  <option value="">—</option>
                  {accounts.map((acc) => (
                    <option key={acc.id} value={acc.id}>
                      {acc.name}
                    </option>
                  ))}
                </select>
              </div>
              {!accountId && (
                <div className="flex flex-col gap-1">
                  <label htmlFor="qualify-new-account" className="text-xs font-medium">
                    {t("accountNameLabel")}
                  </label>
                  <input
                    id="qualify-new-account"
                    type="text"
                    value={accountName}
                    onChange={(e) => setAccountName(e.target.value)}
                    className="h-9 px-3 bg-background border border-border rounded-md text-sm"
                  />
                </div>
              )}
            </div>
          )}

          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="outline" size="sm" onClick={onClose}>
              {tCommon("cancel")}
            </Button>
            <Button type="submit" variant="primary" size="sm" isLoading={qualifyMutation.isPending}>
              {t("submitQualify")}
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}
