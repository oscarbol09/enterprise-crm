"use client";

import React, { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { AlertCircle, ArrowRightCircle, CheckCircle2, Plus, Search, Target } from "lucide-react";
import { Contact, LeadStatus } from "../../../types/crm";
import { createContact } from "../../../lib/api-client";
import { useAuth } from "../../../lib/auth-context";
import { useAppLocale, useSafeTranslations } from "../../../lib/i18n/provider";
import { useLeadsQuery, useUpdateContactMutation } from "../../../lib/query/hooks";
import { ContactCreateSchema } from "../../../lib/schemas";
import { Badge } from "../../ui/badge";
import { Button } from "../../ui/button";
import { LeadQualifyModal } from "./lead-qualify-modal";

const LEAD_STATUS_OPTIONS: LeadStatus[] = [
  "new",
  "attempting",
  "connected",
  "qualified",
  "unqualified",
];

export function LeadsWorkspace() {
  const { user, accessToken } = useAuth();
  const { translateError } = useAppLocale();
  const t = useSafeTranslations("leads");
  const queryClient = useQueryClient();

  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [searchQuery, setSearchQuery] = useState("");
  const [selectedLead, setSelectedLead] = useState<Contact | null>(null);
  const [showNewLeadForm, setShowNewLeadForm] = useState(false);
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [jobTitle, setJobTitle] = useState("");
  const [isCreating, setIsCreating] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const leadsQuery = useLeadsQuery(accessToken, {
    q: searchQuery || undefined,
    lead_status: statusFilter !== "all" ? statusFilter : undefined,
  });
  const updateContactMutation = useUpdateContactMutation(accessToken);

  const isReadonly = user?.role === "readonly";
  const leads = leadsQuery.data ?? [];

  const handleCreateLead = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setFeedback(null);
    const parsed = ContactCreateSchema.safeParse({
      first_name: firstName,
      last_name: lastName,
      email,
      phone: phone.trim() || undefined,
      job_title: jobTitle.trim() || undefined,
      lifecycle_stage: "lead",
      lead_status: "new",
    });
    if (!parsed.success) {
      setError(parsed.error.issues[0]?.message ?? translateError("VALIDATION_ERROR"));
      return;
    }

    setIsCreating(true);
    try {
      await createContact(parsed.data, accessToken ?? undefined);
      setFirstName("");
      setLastName("");
      setEmail("");
      setPhone("");
      setJobTitle("");
      setShowNewLeadForm(false);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["leads"] }),
        queryClient.invalidateQueries({ queryKey: ["contacts"] }),
      ]);
    } catch (err) {
      setError(translateError(err));
    } finally {
      setIsCreating(false);
    }
  };

  const handleStatusChange = async (contact: Contact, nextStatus: LeadStatus) => {
    setError(null);
    setFeedback(null);
    try {
      await updateContactMutation.mutateAsync({
        contactId: contact.id,
        payload: { lead_status: nextStatus },
      });
      setFeedback(t("statusUpdated"));
    } catch (err) {
      setError(translateError(err));
    }
  };

  return (
    <div className="flex flex-col gap-5 p-6 max-w-6xl w-full mx-auto">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-4 border-b border-border">
        <div>
          <h1 className="text-xl font-bold text-foreground">{t("title")}</h1>
          <p className="text-xs text-muted-foreground mt-0.5">{t("subtitle")}</p>
        </div>
        {!isReadonly && (
          <Button
            type="button"
            variant="primary"
            size="sm"
            onClick={() => setShowNewLeadForm((prev) => !prev)}
            className="gap-1.5"
          >
            <Plus className="h-4 w-4" />
            <span>{t("newLead")}</span>
          </Button>
        )}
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

      {feedback && (
        <div className="flex items-center gap-2 p-3 text-xs text-emerald-700 dark:text-emerald-300 bg-emerald-500/10 border border-emerald-500/20 rounded-md">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span>{feedback}</span>
        </div>
      )}

      {showNewLeadForm && (
        <form
          onSubmit={handleCreateLead}
          className="bg-card border border-border rounded-xl p-4 grid grid-cols-1 sm:grid-cols-3 gap-3"
        >
          <input
            type="text"
            required
            placeholder="Nombre"
            aria-label="Nombre lead"
            value={firstName}
            onChange={(e) => setFirstName(e.target.value)}
            className="h-9 px-3 bg-background border border-border rounded-md text-xs"
          />
          <input
            type="text"
            required
            placeholder="Apellido"
            aria-label="Apellido lead"
            value={lastName}
            onChange={(e) => setLastName(e.target.value)}
            className="h-9 px-3 bg-background border border-border rounded-md text-xs"
          />
          <input
            type="email"
            placeholder="Email (opcional)"
            aria-label="Correo lead"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            className="h-9 px-3 bg-background border border-border rounded-md text-xs"
          />
          <input
            type="text"
            placeholder="Teléfono (opcional)"
            aria-label="Teléfono lead"
            value={phone}
            onChange={(e) => setPhone(e.target.value)}
            className="h-9 px-3 bg-background border border-border rounded-md text-xs"
          />
          <input
            type="text"
            placeholder="Cargo (opcional)"
            aria-label="Cargo lead"
            value={jobTitle}
            onChange={(e) => setJobTitle(e.target.value)}
            className="h-9 px-3 bg-background border border-border rounded-md text-xs"
          />
          <div className="flex justify-end gap-2">
            <Button type="submit" variant="primary" size="sm" isLoading={isCreating}>
              {t("newLead")}
            </Button>
          </div>
        </form>
      )}

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="relative flex-1 min-w-60 max-w-md">
          <Search className="absolute left-3 top-2.5 h-4 w-4 text-muted-foreground" />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder={t("searchPlaceholder")}
            className="w-full h-9 pl-9 pr-3 bg-card border border-border rounded-md text-xs"
          />
        </div>

        <div className="flex flex-wrap gap-1.5">
          {["all", ...LEAD_STATUS_OPTIONS].map((status) => (
            <button
              key={status}
              type="button"
              onClick={() => setStatusFilter(status)}
              className={`px-3 py-1.5 rounded-md text-xs font-medium border transition-colors ${
                statusFilter === status
                  ? "bg-primary text-primary-foreground border-primary"
                  : "bg-card text-muted-foreground border-border hover:text-foreground"
              }`}
            >
              {status === "all" ? t("allStatuses") : t(`statuses.${status}` as "statuses.new")}
            </button>
          ))}
        </div>
      </div>

      <div className="bg-card border border-border rounded-xl overflow-hidden">
        {leads.length === 0 ? (
          <div className="p-10 text-center flex flex-col items-center gap-2">
            <Target className="h-7 w-7 text-muted-foreground/60" />
            <h2 className="text-sm font-medium text-foreground">{t("emptyTitle")}</h2>
            <p className="text-xs text-muted-foreground">{t("emptySubtitle")}</p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="bg-muted/50 border-b border-border text-muted-foreground uppercase text-[11px]">
                <tr>
                  <th className="py-2.5 px-4">Lead</th>
                  <th className="py-2.5 px-4">Contacto</th>
                  <th className="py-2.5 px-4">Estado</th>
                  <th className="py-2.5 px-4 text-right">Acción</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {leads.map((lead) => {
                  const currentStatus = (lead.lead_status || "new") as LeadStatus;
                  const isQualified = currentStatus === "qualified";
                  return (
                    <tr key={lead.id} className="hover:bg-muted/20">
                      <td className="py-3 px-4">
                        <div className="font-medium text-foreground">
                          {lead.first_name} {lead.last_name}
                        </div>
                        {lead.job_title && (
                          <div className="text-muted-foreground text-[11px]">{lead.job_title}</div>
                        )}
                      </td>
                      <td className="py-3 px-4 text-muted-foreground">
                        <div>{lead.email || t("noEmail")}</div>
                        {lead.phone && <div className="font-mono text-[11px]">{lead.phone}</div>}
                      </td>
                      <td className="py-3 px-4">
                        <select
                          aria-label={`Estado ${lead.first_name} ${lead.last_name}`}
                          disabled={isReadonly || isQualified}
                          value={currentStatus}
                          onChange={(e) => void handleStatusChange(lead, e.target.value as LeadStatus)}
                          className="h-8 px-2 bg-background border border-border rounded text-xs"
                        >
                          {LEAD_STATUS_OPTIONS.map((st) => (
                            <option key={st} value={st}>
                              {t(`statuses.${st}` as "statuses.new")}
                            </option>
                          ))}
                        </select>
                      </td>
                      <td className="py-3 px-4 text-right">
                        {isQualified ? (
                          <Badge variant="secondary">{t("qualifiedLabel")}</Badge>
                        ) : (
                          !isReadonly && (
                            <Button
                              type="button"
                              variant="primary"
                              size="sm"
                              onClick={() => setSelectedLead(lead)}
                              className="gap-1.5"
                            >
                              <ArrowRightCircle className="h-3.5 w-3.5" />
                              <span>{t("qualifyAction")}</span>
                            </Button>
                          )
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {selectedLead && (
        <LeadQualifyModal
          key={selectedLead.id}
          lead={selectedLead}
          onClose={() => setSelectedLead(null)}
          onSuccess={(dealTitle) => {
            setSelectedLead(null);
            setFeedback(`${t("qualifySuccess")} (${dealTitle})`);
          }}
        />
      )}
    </div>
  );
}
