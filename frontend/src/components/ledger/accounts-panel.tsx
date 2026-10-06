"use client";

import { ListChecksIcon, PlusIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { FormError } from "@/components/auth/form-error";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { CheckboxField } from "@/components/ui/checkbox-field";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { QueryState } from "@/components/ui/query-state";
import { SectionToolbar } from "@/components/ui/section-toolbar";
import { SelectField } from "@/components/ui/select-field";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { toast } from "@/components/ui/toast";
import {
  LEDGER_ACCOUNT_TYPES,
  useCreateLedgerAccount,
  useLedgerAccounts,
  useUpdateLedgerAccount,
  type LedgerAccount,
  type LedgerAccountType,
} from "@/lib/api/ledger";
import { fieldError } from "@/lib/backoffice/forms";
import { useCan, useSurface } from "@/lib/surface";

import { groupAccounts } from "./logic";

/** The chart of accounts, grouped by type. Adding, renaming and deactivating need accounting.manage. */
export function AccountsPanel() {
  const t = useTranslations("ledgerAccounts");
  const { location } = useSurface();
  const canManage = useCan("accounting.manage");
  const [showInactive, setShowInactive] = useState(false);
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<LedgerAccount | null>(null);
  const [deactivating, setDeactivating] = useState<LedgerAccount | null>(null);
  const query = useLedgerAccounts(location.id, showInactive);
  return (
    <div className="flex flex-col gap-6">
      <SectionToolbar
        title={t("title")}
        description={t("help")}
        actions={
          <>
            <CheckboxField
              label={t("showInactive")}
              checked={showInactive}
              onChange={(e) => setShowInactive(e.target.checked)}
            />
            {canManage ? (
              <Button
                variant="primary"
                icon={<PlusIcon aria-hidden className="size-4" />}
                onClick={() => setAdding(true)}
              >
                {t("add")}
              </Button>
            ) : null}
          </>
        }
      />
      <QueryState query={query}>
        {(accounts) =>
          accounts.length === 0 ? (
            <EmptyState
              icon={<ListChecksIcon className="size-10" />}
              title={t("emptyTitle")}
              body={t("emptyBody")}
              action={
                canManage ? (
                  <Button variant="primary" onClick={() => setAdding(true)}>
                    {t("add")}
                  </Button>
                ) : null
              }
            />
          ) : (
            groupAccounts(accounts).map((group) => (
              <section key={group.type} aria-label={t(`type.${group.type}`)} className="flex flex-col gap-2">
                <h2 className="text-h3 font-semibold tracking-tight">{t(`type.${group.type}`)}</h2>
                <Table>
                  <caption className="sr-only">{t("tableCaption", { type: t(`type.${group.type}`) })}</caption>
                  <THead>
                    <tr>
                      <Th className="w-28">{t("colCode")}</Th>
                      <Th>{t("colName")}</Th>
                      <Th>{t("colStatus")}</Th>
                      {canManage ? <Th className="w-56 text-right">{t("colActions")}</Th> : null}
                    </tr>
                  </THead>
                  <TBody>
                    {group.accounts.map((account) => (
                      <Tr key={account.id}>
                        <Td className="tabular font-mono">{account.code}</Td>
                        <Td className={account.is_active ? "font-medium" : "text-muted"}>{account.name}</Td>
                        <Td>
                          <span className="flex flex-wrap gap-1">
                            {account.is_active ? null : <Badge tone="neutral">{t("inactive")}</Badge>}
                            {account.system_key ? <Badge tone="info">{t("system")}</Badge> : null}
                          </span>
                        </Td>
                        {canManage ? (
                          <Td className="text-right">
                            <span className="flex justify-end gap-2">
                              <Button
                                size="sm"
                                variant="ghost"
                                aria-label={t("renameAria", { name: account.name })}
                                onClick={() => setEditing(account)}
                              >
                                {t("rename")}
                              </Button>
                              {account.is_active ? (
                                <Button
                                  size="sm"
                                  variant="ghost"
                                  aria-label={t("deactivateAria", { name: account.name })}
                                  onClick={() => setDeactivating(account)}
                                >
                                  {t("deactivate")}
                                </Button>
                              ) : (
                                <ReactivateButton account={account} />
                              )}
                            </span>
                          </Td>
                        ) : null}
                      </Tr>
                    ))}
                  </TBody>
                </Table>
              </section>
            ))
          )
        }
      </QueryState>
      {adding ? <AccountDialog onClose={() => setAdding(false)} /> : null}
      {editing ? <AccountDialog account={editing} onClose={() => setEditing(null)} /> : null}
      {deactivating ? <DeactivateDialog account={deactivating} onClose={() => setDeactivating(null)} /> : null}
    </div>
  );
}

function ReactivateButton({ account }: { account: LedgerAccount }) {
  const t = useTranslations("ledgerAccounts");
  const tc = useTranslations("common");
  const { location } = useSurface();
  const update = useUpdateLedgerAccount(location.id);
  return (
    <Button
      size="sm"
      variant="ghost"
      aria-label={t("reactivateAria", { name: account.name })}
      loading={update.isPending}
      onClick={() =>
        update.mutate(
          { id: account.id, body: { is_active: true } },
          {
            onSuccess: () => toast({ tone: "success", title: t("reactivated", { name: account.name }) }),
            onError: () => toast({ tone: "error", title: tc("errorGeneric") }),
          },
        )
      }
    >
      {t("reactivate")}
    </Button>
  );
}

function AccountDialog({ account, onClose }: { account?: LedgerAccount; onClose: () => void }) {
  const t = useTranslations("ledgerAccounts");
  const tc = useTranslations("common");
  const { location } = useSurface();
  const create = useCreateLedgerAccount(location.id);
  const update = useUpdateLedgerAccount(location.id);
  const [code, setCode] = useState(account?.code ?? "");
  const [name, setName] = useState(account?.name ?? "");
  const [type, setType] = useState<LedgerAccountType>(account?.type ?? "expense");
  const mutation = account ? update : create;
  const pending = mutation.isPending;
  const valid = name.trim() !== "" && (account !== undefined || code.trim() !== "");
  const done = () => {
    toast({
      tone: "success",
      title: account ? t("renamed", { name: name.trim() }) : t("added", { name: name.trim() }),
    });
    onClose();
  };
  return (
    <Dialog
      open
      onOpenChange={(next) => !next && !pending && onClose()}
      title={account ? t("renameTitle", { code: account.code }) : t("addTitle")}
      description={account ? t("renameHelp") : t("addHelp")}
      closeLabel={tc("close")}
    >
      <form
        className="flex flex-col gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (account) update.mutate({ id: account.id, body: { name: name.trim() } }, { onSuccess: done });
          else create.mutate({ code: code.trim(), name: name.trim(), type, system_key: "" }, { onSuccess: done });
        }}
      >
        {account ? null : (
          <>
            <Input
              label={t("colCode")}
              value={code}
              maxLength={20}
              autoComplete="off"
              error={fieldError(create.error, "code")}
              onChange={(e) => setCode(e.target.value)}
            />
            <SelectField
              label={t("colType")}
              value={type}
              options={LEDGER_ACCOUNT_TYPES.map((value) => ({ value, label: t(`type.${value}`) }))}
              error={fieldError(create.error, "type")}
              onChange={(e) => setType(e.target.value as LedgerAccountType)}
            />
          </>
        )}
        <Input
          label={t("colName")}
          value={name}
          maxLength={120}
          autoComplete="off"
          error={fieldError(mutation.error, "name")}
          onChange={(e) => setName(e.target.value)}
        />
        <FormError
          error={mutation.error}
          fallback={tc("errorGeneric")}
          referenceLabel={(id) => tc("reference", { id })}
        />
        <div className="flex justify-end gap-2">
          <Button type="button" onClick={onClose} disabled={pending}>
            {tc("cancel")}
          </Button>
          <Button type="submit" variant="primary" loading={pending} disabled={!valid}>
            {account ? t("save") : t("add")}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function DeactivateDialog({ account, onClose }: { account: LedgerAccount; onClose: () => void }) {
  const t = useTranslations("ledgerAccounts");
  const tc = useTranslations("common");
  const { location } = useSurface();
  const update = useUpdateLedgerAccount(location.id);
  return (
    <ConfirmDialog
      open
      onOpenChange={(next) => !next && onClose()}
      title={t("deactivateTitle", { name: account.name })}
      body={t("deactivateBody")}
      confirmLabel={t("deactivate")}
      cancelLabel={tc("cancel")}
      closeLabel={tc("close")}
      pending={update.isPending}
      onConfirm={() =>
        update.mutate(
          { id: account.id, body: { is_active: false } },
          {
            onSuccess: () => {
              toast({ tone: "success", title: t("deactivated", { name: account.name }) });
              onClose();
            },
          },
        )
      }
    >
      <FormError error={update.error} fallback={tc("errorGeneric")} referenceLabel={(id) => tc("reference", { id })} />
    </ConfirmDialog>
  );
}
