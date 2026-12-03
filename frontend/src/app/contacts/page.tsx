"use client";

import React, { Suspense, useCallback, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { AlertCircle, Plus, RefreshCw, Search, Upload } from "lucide-react";
import { CompanyAffiliation, Contact, InteractionItem } from "../../types/crm";
import {
  createContact,
  createInteraction,
  deleteContact,
  fetchContactAffiliations,
  fetchContactTimeline,
  mergeContacts,
  restoreContact,
  updateContact,
} from "../../lib/api-client";
import { useAuth } from "../../lib/auth-context";
import { useAppLocale, useSafeTranslations } from "../../lib/i18n/provider";
import { useAccountsQuery, useContactsQuery } from "../../lib/query/hooks";
import { ContactForm, ContactFormData } from "../../components/features/contacts/contact-form";
import { CsvImportModal } from "../../components/features/contacts/csv-import-modal";
import { ContactsTable } from "../../components/features/contacts/contacts-table";
import { ContactDetailDrawer } from "../../components/features/contacts/contact-detail-drawer";
import { Badge } from "../../components/ui/badge";
import { Button } from "../../components/ui/button";

function ContactsPageContent() {
  const { user, accessToken } = useAuth();
  const { translateError } = useAppLocale();
  const t = useSafeTranslations("contacts");
  const router = useRouter();
  const searchParams = useSearchParams();

  const [searchDraft, setSearchDraft] = useState<string | null>(null);
  const searchQuery = searchDraft ?? searchParams.get("q") ?? "";
  const [stageFilter, setStageFilter] = useState("all");
  const [isCreateModalOpen, setIsCreateModalOpen] = useState(false);
  const [isImportModalOpen, setIsImportModalOpen] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const [editingJobId, setEditingJobId] = useState<string | null>(null);
  const [jobTitleDraft, setJobTitleDraft] = useState("");
  const [pendingDeleteId, setPendingDeleteId] = useState<string | null>(null);
  const [lastDeletedContact, setLastDeletedContact] = useState<{ id: string; name: string } | null>(
    null
  );
  const [isRestoring, setIsRestoring] = useState(false);

  const [selectedContact, setSelectedContact] = useState<Contact | null>(null);
  const [contactTimeline, setContactTimeline] = useState<InteractionItem[]>([]);
  const [timelineCursor, setTimelineCursor] = useState<string | null>(null);
  const [contactAffiliations, setContactAffiliations] = useState<CompanyAffiliation[]>([]);
  const [quickNoteText, setQuickNoteText] = useState("");
  const [mergeSourceId, setMergeSourceId] = useState("");
  const [isMerging, setIsMerging] = useState(false);

  const showCreateModal = isCreateModalOpen || searchParams.get("new") === "1";

  const contactsQuery = useContactsQuery(accessToken, {
    q: searchQuery.trim() || undefined,
    lifecycle_stage: stageFilter !== "all" ? stageFilter : undefined,
  });
  const accountsQuery = useAccountsQuery(accessToken);

  const closeCreateModal = useCallback(() => {
    setIsCreateModalOpen(false);
    if (searchParams.get("new") === "1") router.replace("/contacts");
  }, [router, searchParams]);

  const contacts = contactsQuery.data ?? [];
  const accounts = accountsQuery.data ?? [];
  const error =
    actionError ?? (contactsQuery.error ? translateError(contactsQuery.error) : null);

  const reloadAll = useCallback(async () => {
    await contactsQuery.refetch();
  }, [contactsQuery]);

  const openContactDrawer = async (contact: Contact) => {
    setSelectedContact(contact);
    setMergeSourceId("");
    setActionError(null);
    try {
      const [tl, affs] = await Promise.all([
        fetchContactTimeline(contact.id, undefined, accessToken ?? undefined),
        fetchContactAffiliations(contact.id, accessToken ?? undefined),
      ]);
      setContactTimeline(tl.items);
      setTimelineCursor(tl.next_cursor ?? null);
      setContactAffiliations(affs);
    } catch (err) {
      setContactTimeline([]);
      setTimelineCursor(null);
      setContactAffiliations([]);
      setActionError(translateError(err));
    }
  };

  const handleLoadMoreTimeline = async () => {
    if (!selectedContact || !timelineCursor) return;
    try {
      const next = await fetchContactTimeline(selectedContact.id, timelineCursor, accessToken ?? undefined);
      setContactTimeline((prev) => [...prev, ...next.items]);
      setTimelineCursor(next.next_cursor ?? null);
    } catch (err) {
      setActionError(translateError(err));
    }
  };

  const handleQuickNoteSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedContact || !quickNoteText.trim()) return;
    try {
      const created = await createInteraction(
        {
          contact_id: selectedContact.id,
          account_id: selectedContact.account_id ?? undefined,
          type: "note",
          direction: "outbound",
          subject: `Nota rápida: ${quickNoteText.trim().slice(0, 60)}`,
          content_body: quickNoteText.trim(),
        },
        accessToken ?? undefined
      );
      setContactTimeline((prev) => [created, ...prev]);
      setQuickNoteText("");
    } catch (err) {
      setActionError(translateError(err));
    }
  };

  const handleMergeDuplicate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedContact || !mergeSourceId) return;
    setIsMerging(true);
    setActionError(null);
    try {
      const merged = await mergeContacts(selectedContact.id, mergeSourceId, accessToken ?? undefined);
      setSelectedContact(merged);
      setMergeSourceId("");
      await reloadAll();
      await openContactDrawer(merged);
    } catch (err) {
      setActionError(translateError(err));
    } finally {
      setIsMerging(false);
    }
  };

  const handleCreateContactSubmit = async (formData: ContactFormData) => {
    setIsSubmitting(true);
    try {
      await createContact(
        {
          first_name: formData.first_name,
          last_name: formData.last_name,
          email: formData.email.trim() || null,
          phone: formData.phone || undefined,
          job_title: formData.job_title || undefined,
          account_id: formData.account_id || undefined,
          lifecycle_stage: formData.lifecycle_stage,
        },
        accessToken ?? undefined
      );
      closeCreateModal();
      await reloadAll();
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleInlineStageChange = async (contact: Contact, newStage: string) => {
    if (contact.lifecycle_stage === newStage) return;
    try {
      await updateContact(contact.id, { lifecycle_stage: newStage }, accessToken ?? undefined);
      await reloadAll();
    } catch (err) {
      setActionError(translateError(err));
    }
  };

  const handleInlineJobTitleSave = async (contact: Contact) => {
    try {
      await updateContact(
        contact.id,
        { job_title: jobTitleDraft.trim() || undefined },
        accessToken ?? undefined
      );
      setEditingJobId(null);
      await reloadAll();
    } catch (err) {
      setActionError(translateError(err));
    }
  };

  const handleDeleteContact = async (id: string) => {
    setActionError(null);
    const target = contacts.find((c) => c.id === id);
    try {
      await deleteContact(id, accessToken ?? undefined);
      setPendingDeleteId(null);
      if (target) setLastDeletedContact({ id: target.id, name: `${target.first_name} ${target.last_name}` });
      if (selectedContact?.id === id) setSelectedContact(null);
      await reloadAll();
    } catch (err) {
      setActionError(translateError(err));
    }
  };

  const handleRestoreDeletedContact = async () => {
    if (!lastDeletedContact) return;
    setIsRestoring(true);
    setActionError(null);
    try {
      await restoreContact(lastDeletedContact.id, accessToken ?? undefined);
      setLastDeletedContact(null);
      await reloadAll();
    } catch (err) {
      setActionError(translateError(err));
    } finally {
      setIsRestoring(false);
    }
  };

  const filteredContacts = contacts.filter((c) => {
    if (stageFilter !== "all" && c.lifecycle_stage !== stageFilter) return false;
    const q = searchQuery.toLowerCase();
    const fullName = `${c.first_name} ${c.last_name}`.toLowerCase();
    return (
      fullName.includes(q) ||
      (c.email ?? "").toLowerCase().includes(q) ||
      (c.job_title && c.job_title.toLowerCase().includes(q))
    );
  });

  const canManageDelete = user?.role === "admin" || user?.role === "sales_manager";
  const isReadonly = user?.role === "readonly";

  return (
    <div className="flex flex-col h-full p-6 gap-5">
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4 pb-4 border-b border-border">
        <div className="flex items-center gap-2">
          <h1 className="text-xl font-bold text-foreground">{t("title")}</h1>
          <Badge variant="secondary" className="font-mono text-xs tabular-nums">
            {contacts.length}
          </Badge>
        </div>

        <div className="flex items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={() => void reloadAll()}
            isLoading={contactsQuery.isFetching}
            className="gap-1.5"
          >
            <RefreshCw className="h-3.5 w-3.5" />
          </Button>
          {!isReadonly && (
            <>
              <Button variant="outline" size="sm" onClick={() => setIsImportModalOpen(true)} className="gap-1.5">
                <Upload className="h-3.5 w-3.5" />
                <span>{t("importCsv")}</span>
              </Button>
              <Button variant="primary" size="sm" onClick={() => setIsCreateModalOpen(true)} className="gap-1.5">
                <Plus className="h-4 w-4" />
                <span>{t("newContact")}</span>
              </Button>
            </>
          )}
        </div>
      </div>

      {lastDeletedContact && (
        <div role="status" className="flex items-center justify-between p-3 text-xs bg-muted border border-border rounded-md">
          <span>
            Contacto <strong>{lastDeletedContact.name}</strong> archivado.
          </span>
          <Button variant="outline" size="sm" isLoading={isRestoring} onClick={handleRestoreDeletedContact} className="h-7 text-xs">
            {t("restore")}
          </Button>
        </div>
      )}

      {error && (
        <div role="alert" className="flex items-center justify-between p-3.5 text-xs text-destructive bg-destructive/10 border border-destructive/20 rounded-md">
          <div className="flex items-center gap-2">
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span>{error}</span>
          </div>
          <Button variant="ghost" size="sm" onClick={() => void reloadAll()} className="h-7 text-xs">
            Reintentar
          </Button>
        </div>
      )}

      <div className="flex flex-wrap items-center gap-3">
        <div className="relative flex-1 min-w-60 max-w-md">
          <Search className="absolute left-3 top-2.5 h-4 w-4 text-muted-foreground" aria-hidden="true" />
          <input
            type="text"
            aria-label="Buscar contactos"
            placeholder={t("searchPlaceholder")}
            value={searchQuery}
            onChange={(e) => setSearchDraft(e.target.value)}
            className="w-full h-9 pl-9 pr-3 bg-card border border-border rounded-md text-xs"
          />
        </div>
        <select
          aria-label="Filtrar por etapa"
          value={stageFilter}
          onChange={(e) => setStageFilter(e.target.value)}
          className="h-9 px-3 bg-card border border-border rounded-md text-xs"
        >
          <option value="all">Todas las etapas</option>
          <option value="lead">Lead</option>
          <option value="marketing_qualified">MQL</option>
          <option value="sales_qualified">SQL</option>
          <option value="customer">Customer</option>
          <option value="churned">Churned</option>
        </select>
      </div>

      <div className="flex-1 bg-card border border-border rounded-lg shadow-card overflow-hidden flex flex-col">
        <ContactsTable
          contacts={filteredContacts}
          accounts={accounts}
          isLoading={contactsQuery.isLoading}
          isReadonly={isReadonly}
          canManageDelete={canManageDelete}
          hasFilters={Boolean(searchQuery || stageFilter !== "all")}
          editingJobId={editingJobId}
          jobTitleDraft={jobTitleDraft}
          pendingDeleteId={pendingDeleteId}
          onOpenCreate={() => setIsCreateModalOpen(true)}
          onSelectContact={(c) => void openContactDrawer(c)}
          onStartEditJob={(c) => {
            setEditingJobId(c.id);
            setJobTitleDraft(c.job_title || "");
          }}
          onJobTitleDraftChange={setJobTitleDraft}
          onSaveJobTitle={(c) => void handleInlineJobTitleSave(c)}
          onCancelEditJob={() => setEditingJobId(null)}
          onStageChange={(c, st) => void handleInlineStageChange(c, st)}
          onSetPendingDelete={setPendingDeleteId}
          onDeleteContact={(id) => void handleDeleteContact(id)}
        />
      </div>

      {showCreateModal && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-background/80 backdrop-blur-sm"
          role="dialog"
          aria-modal="true"
          aria-label="Registrar contacto"
          onClick={closeCreateModal}
        >
          <div onClick={(e) => e.stopPropagation()} className="w-full max-w-2xl">
            <ContactForm
              accounts={accounts}
              onSubmit={handleCreateContactSubmit}
              onCancel={closeCreateModal}
              isLoading={isSubmitting}
            />
          </div>
        </div>
      )}

      <ContactDetailDrawer
        contact={selectedContact}
        contacts={contacts}
        accounts={accounts}
        affiliations={contactAffiliations}
        timeline={contactTimeline}
        timelineCursor={timelineCursor}
        quickNoteText={quickNoteText}
        mergeSourceId={mergeSourceId}
        isMerging={isMerging}
        canManageDelete={canManageDelete}
        onClose={() => setSelectedContact(null)}
        onQuickNoteChange={setQuickNoteText}
        onQuickNoteSubmit={handleQuickNoteSubmit}
        onMergeSourceChange={setMergeSourceId}
        onMergeSubmit={handleMergeDuplicate}
        onLoadMoreTimeline={() => void handleLoadMoreTimeline()}
      />

      <CsvImportModal
        isOpen={isImportModalOpen}
        authToken={accessToken ?? undefined}
        onClose={() => setIsImportModalOpen(false)}
        onImported={() => void reloadAll()}
      />
    </div>
  );
}

export default function ContactsPage() {
  return (
    <Suspense fallback={<div className="p-6 text-xs text-muted-foreground">Cargando directorio de contactos...</div>}>
      <ContactsPageContent />
    </Suspense>
  );
}
