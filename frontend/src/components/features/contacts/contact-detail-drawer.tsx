"use client";

import React from "react";
import { Calendar, GitMerge, Send, X } from "lucide-react";
import { Account, CompanyAffiliation, Contact, InteractionItem } from "../../../types/crm";
import { useSafeTranslations } from "../../../lib/i18n/provider";
import { Badge } from "../../ui/badge";
import { Button } from "../../ui/button";

interface ContactDetailDrawerProps {
  contact: Contact | null;
  contacts: Contact[];
  accounts: Account[];
  affiliations: CompanyAffiliation[];
  timeline: InteractionItem[];
  timelineCursor: string | null;
  quickNoteText: string;
  mergeSourceId: string;
  isMerging: boolean;
  canManageDelete: boolean;
  onClose: () => void;
  onQuickNoteChange: (value: string) => void;
  onQuickNoteSubmit: (e: React.FormEvent) => void;
  onMergeSourceChange: (value: string) => void;
  onMergeSubmit: (e: React.FormEvent) => void;
  onLoadMoreTimeline: () => void;
}

export function ContactDetailDrawer({
  contact,
  contacts,
  accounts,
  affiliations,
  timeline,
  timelineCursor,
  quickNoteText,
  mergeSourceId,
  isMerging,
  canManageDelete,
  onClose,
  onQuickNoteChange,
  onQuickNoteSubmit,
  onMergeSourceChange,
  onMergeSubmit,
  onLoadMoreTimeline,
}: ContactDetailDrawerProps) {
  const t = useSafeTranslations("contacts");
  if (!contact) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-background/50 backdrop-blur-[1px]"
      role="dialog"
      aria-modal="true"
      aria-label={`Ficha de ${contact.first_name} ${contact.last_name}`}
      onClick={onClose}
    >
      <aside
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-lg h-full bg-card border-l border-border shadow-elevated flex flex-col overflow-hidden"
      >
        <header className="px-5 py-4 border-b border-border flex items-start justify-between bg-muted/20">
          <div>
            <h2 className="text-base font-bold text-foreground">
              {contact.first_name} {contact.last_name}
            </h2>
            <p className="text-xs text-muted-foreground font-mono">
              {contact.email || t("noEmail")} · Score {contact.lead_score}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Cerrar ficha de contacto"
            className="p-1.5 text-muted-foreground hover:text-foreground"
          >
            <X className="h-4 w-4" />
          </button>
        </header>

        <div className="p-4 border-b border-border flex flex-col gap-3">
          <form onSubmit={onQuickNoteSubmit} className="flex gap-2">
            <input
              type="text"
              value={quickNoteText}
              onChange={(e) => onQuickNoteChange(e.target.value)}
              placeholder="Registrar nota o llamada rápida en este contacto..."
              className="flex-1 h-8 px-2.5 bg-background border border-border rounded text-xs"
            />
            <Button
              type="submit"
              variant="primary"
              size="sm"
              disabled={!quickNoteText.trim()}
              className="h-8 text-xs gap-1"
            >
              <Send className="h-3 w-3" />
              <span>Guardar</span>
            </Button>
          </form>

          {canManageDelete && contacts.length > 1 && (
            <form
              onSubmit={onMergeSubmit}
              className="flex items-center gap-2 pt-2 border-t border-border/60"
            >
              <GitMerge className="h-3.5 w-3.5 text-muted-foreground shrink-0" />
              <select
                aria-label="Seleccionar contacto duplicado para fusionar"
                value={mergeSourceId}
                onChange={(e) => onMergeSourceChange(e.target.value)}
                className="flex-1 h-7 px-2 bg-background border border-border rounded text-[11px]"
              >
                <option value="">Fusionar duplicado dentro de este contacto...</option>
                {contacts
                  .filter((c) => c.id !== contact.id)
                  .map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.first_name} {c.last_name} ({c.email || t("noEmail")})
                    </option>
                  ))}
              </select>
              <Button
                type="submit"
                variant="outline"
                size="sm"
                isLoading={isMerging}
                disabled={!mergeSourceId}
                className="h-7 text-[11px]"
              >
                {t("merge")}
              </Button>
            </form>
          )}
        </div>

        <div className="flex-1 overflow-y-auto p-5 flex flex-col gap-4">
          {affiliations.length > 0 && (
            <div className="flex flex-col gap-1.5">
              <h3 className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                {t("affiliations")} ({affiliations.length})
              </h3>
              <div className="flex flex-wrap gap-1.5">
                {affiliations.map((aff) => {
                  const accName = accounts.find((a) => a.id === aff.account_id)?.name || aff.account_id;
                  return (
                    <Badge
                      key={aff.id}
                      variant={aff.is_primary ? "default" : "secondary"}
                      className="text-[11px]"
                    >
                      {accName} {aff.role_title ? `· ${aff.role_title}` : ""}
                    </Badge>
                  );
                })}
              </div>
            </div>
          )}

          <div className="flex flex-col gap-2">
            <h3 className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
              {t("timeline")} ({timeline.length})
            </h3>
            {timeline.length === 0 ? (
              <p className="text-xs text-muted-foreground">
                Sin interacciones registradas para este contacto.
              </p>
            ) : (
              <ul className="flex flex-col gap-2">
                {timeline.map((item) => (
                  <li
                    key={item.id}
                    className="p-3 rounded-lg bg-muted/30 border border-border text-xs flex flex-col gap-1"
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-foreground">{item.subject}</span>
                      <span className="text-[10px] text-muted-foreground flex items-center gap-1 tabular-nums">
                        <Calendar className="h-3 w-3" />
                        {new Date(item.occurred_at).toLocaleDateString()}
                      </span>
                    </div>
                    <p className="text-muted-foreground">{item.content_body}</p>
                  </li>
                ))}
              </ul>
            )}

            {timelineCursor && (
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={onLoadMoreTimeline}
                className="text-xs self-center mt-2"
              >
                Cargar siguientes actividades
              </Button>
            )}
          </div>
        </div>
      </aside>
    </div>
  );
}
