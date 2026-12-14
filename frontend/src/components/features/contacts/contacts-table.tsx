"use client";

import React from "react";
import { Briefcase, Building2, Check, Edit3, Mail, Phone, Plus, Trash2, Users } from "lucide-react";
import { Account, Contact } from "../../../types/crm";
import { useSafeTranslations } from "../../../lib/i18n/provider";
import { Button } from "../../ui/button";

interface ContactsTableProps {
  contacts: Contact[];
  accounts: Account[];
  isLoading: boolean;
  isReadonly: boolean;
  canManageDelete: boolean;
  hasFilters: boolean;
  editingJobId: string | null;
  jobTitleDraft: string;
  pendingDeleteId: string | null;
  onOpenCreate: () => void;
  onSelectContact: (contact: Contact) => void;
  onStartEditJob: (contact: Contact) => void;
  onJobTitleDraftChange: (value: string) => void;
  onSaveJobTitle: (contact: Contact) => void;
  onCancelEditJob: () => void;
  onStageChange: (contact: Contact, newStage: string) => void;
  onSetPendingDelete: (id: string | null) => void;
  onDeleteContact: (id: string) => void;
}

export function ContactsTable({
  contacts,
  accounts,
  isLoading,
  isReadonly,
  canManageDelete,
  hasFilters,
  editingJobId,
  jobTitleDraft,
  pendingDeleteId,
  onOpenCreate,
  onSelectContact,
  onStartEditJob,
  onJobTitleDraftChange,
  onSaveJobTitle,
  onCancelEditJob,
  onStageChange,
  onSetPendingDelete,
  onDeleteContact,
}: ContactsTableProps) {
  const t = useSafeTranslations("contacts");

  if (isLoading) {
    return (
      <div className="p-12 text-center text-xs text-muted-foreground">
        Cargando directorio de contactos...
      </div>
    );
  }

  if (contacts.length === 0) {
    return (
      <div className="p-12 text-center flex flex-col items-center justify-center gap-2">
        <Users className="h-8 w-8 text-muted-foreground/60" aria-hidden="true" />
        <h3 className="text-sm font-medium text-foreground">{t("empty")}</h3>
        {!hasFilters && !isReadonly && (
          <Button
            variant="outline"
            size="sm"
            onClick={onOpenCreate}
            className="mt-2 text-xs gap-1.5"
          >
            <Plus className="h-3.5 w-3.5" />
            <span>{t("newContact")}</span>
          </Button>
        )}
      </div>
    );
  }

  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-xs tabular-nums" aria-label="Lista de contactos">
        <thead className="bg-muted/50 border-b border-border text-muted-foreground font-medium uppercase tracking-wider text-[11px]">
          <tr>
            <th scope="col" className="py-2.5 px-4">
              Nombre
            </th>
            <th scope="col" className="py-2.5 px-4">
              Correo Electrónico
            </th>
            <th scope="col" className="py-2.5 px-4">
              Empresa
            </th>
            <th scope="col" className="py-2.5 px-4">
              Cargo (Inline)
            </th>
            <th scope="col" className="py-2.5 px-4">
              Teléfono
            </th>
            <th scope="col" className="py-2.5 px-4">
              Etapa (Inline)
            </th>
            <th scope="col" className="py-2.5 px-4 text-right">
              Lead Score
            </th>
            {canManageDelete && (
              <th scope="col" className="py-2.5 px-4 text-right">
                Acciones
              </th>
            )}
          </tr>
        </thead>
        <tbody className="divide-y divide-border">
          {contacts.map((contact) => {
            const accountName = accounts.find((a) => a.id === contact.account_id)?.name;
            const isEditingJob = editingJobId === contact.id;

            return (
              <tr
                key={contact.id}
                onClick={() => onSelectContact(contact)}
                className="hover:bg-muted/25 transition-colors cursor-pointer"
              >
                <td className="py-2.5 px-4 font-medium text-foreground">
                  {contact.first_name} {contact.last_name}
                </td>
                <td className="py-2.5 px-4 text-muted-foreground">
                  <div className="flex items-center gap-1.5">
                    <Mail className="h-3.5 w-3.5 text-muted-foreground/70" />
                    <span>{contact.email || t("noEmail")}</span>
                  </div>
                </td>
                <td className="py-2.5 px-4 text-muted-foreground">
                  {accountName ? (
                    <span className="inline-flex items-center gap-1 text-foreground">
                      <Building2 className="h-3 w-3 text-muted-foreground" />
                      <span>{accountName}</span>
                    </span>
                  ) : (
                    "—"
                  )}
                </td>
                <td className="py-2.5 px-4 text-muted-foreground" onClick={(e) => e.stopPropagation()}>
                  {isEditingJob ? (
                    <div className="inline-flex items-center gap-1">
                      <input
                        type="text"
                        aria-label={`Cargo de ${contact.first_name}`}
                        value={jobTitleDraft}
                        onChange={(e) => onJobTitleDraftChange(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter") {
                            e.preventDefault();
                            onSaveJobTitle(contact);
                          } else if (e.key === "Escape") {
                            onCancelEditJob();
                          }
                        }}
                        className="h-7 px-2 bg-background border border-primary rounded text-xs text-foreground"
                        autoFocus
                      />
                      <button
                        type="button"
                        onClick={() => onSaveJobTitle(contact)}
                        className="p-1 text-success"
                        aria-label="Guardar cargo"
                      >
                        <Check className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  ) : (
                    <button
                      type="button"
                      disabled={isReadonly}
                      onClick={() => onStartEditJob(contact)}
                      aria-label={`Editar cargo de ${contact.first_name} ${contact.last_name}`}
                      className="inline-flex items-center gap-1.5 hover:text-foreground rounded px-1 py-0.5 hover:bg-muted transition-colors"
                    >
                      <Briefcase className="h-3.5 w-3.5 text-muted-foreground/70" />
                      <span>{contact.job_title || "Añadir cargo"}</span>
                      {!isReadonly && <Edit3 className="h-3 w-3 opacity-60" />}
                    </button>
                  )}
                </td>
                <td className="py-2.5 px-4 text-muted-foreground">
                  {contact.phone ? (
                    <div className="flex items-center gap-1.5 font-mono">
                      <Phone className="h-3.5 w-3.5 text-muted-foreground/70" />
                      <span>{contact.phone}</span>
                    </div>
                  ) : (
                    "—"
                  )}
                </td>
                <td className="py-2.5 px-4" onClick={(e) => e.stopPropagation()}>
                  <select
                    aria-label={`Cambiar etapa de ${contact.first_name} ${contact.last_name}`}
                    disabled={isReadonly}
                    value={contact.lifecycle_stage}
                    onChange={(e) => onStageChange(contact, e.target.value)}
                    className="h-7 px-2 bg-background border border-border rounded text-xs capitalize text-foreground focus:outline-none focus:ring-2 focus:ring-primary"
                  >
                    <option value="lead">Lead</option>
                    <option value="marketing_qualified">MQL</option>
                    <option value="sales_qualified">SQL</option>
                    <option value="customer">Customer</option>
                    <option value="churned">Churned</option>
                  </select>
                </td>
                <td className="py-2.5 px-4 text-right font-mono font-semibold text-foreground">
                  {contact.lead_score}
                </td>
                {canManageDelete && (
                  <td className="py-2.5 px-4 text-right" onClick={(e) => e.stopPropagation()}>
                    {pendingDeleteId === contact.id ? (
                      <div className="inline-flex items-center gap-1">
                        <Button
                          variant="destructive"
                          size="sm"
                          onClick={() => onDeleteContact(contact.id)}
                          className="h-7 px-2 text-[11px]"
                        >
                          Confirmar
                        </Button>
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => onSetPendingDelete(null)}
                          className="h-7 px-1.5 text-[11px]"
                        >
                          Cancelar
                        </Button>
                      </div>
                    ) : (
                      <button
                        type="button"
                        onClick={() => onSetPendingDelete(contact.id)}
                        aria-label={`Eliminar contacto ${contact.first_name} ${contact.last_name}`}
                        className="p-1.5 rounded text-muted-foreground hover:text-destructive hover:bg-destructive/10 transition-colors"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    )}
                  </td>
                )}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
