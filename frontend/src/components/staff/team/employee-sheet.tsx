"use client";

import { DownloadSimpleIcon, LockKeyIcon, PencilSimpleIcon, TrashIcon, UploadSimpleIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useRef, useState, type FormEvent, type ReactNode } from "react";

import { ConfirmDialog } from "@/components/staff/confirm-dialog";
import { MoneyInput, parseMoneyInput } from "@/components/staff/money-input";
import { ErrorPanel, fieldError, FormLevelError, QueryState } from "@/components/staff/query-state";
import { useRoleLabel } from "@/components/staff/roles";
import { SelectField } from "@/components/staff/select-field";
import { useBusinessDay, useLocationFormat } from "@/components/staff/use-location-format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { MoneyText } from "@/components/ui/money";
import { Sheet } from "@/components/ui/sheet";
import { toast } from "@/components/ui/toast";
import {
  useDeleteCertification,
  useResetMfa,
  useDeleteDocument,
  useDocuments,
  useDownloadDocument,
  useSaveCertification,
  useSaveProfile,
  useSetWage,
  useUploadDocument,
  type Certification,
  type Employee,
} from "@/lib/api/staff";
import { useCan, useSurface } from "@/lib/surface";

import { certState } from "./cert-state";

/** One employee's record (STF-01). Each section saves on its own. */
export function EmployeeSheet({ employee, onClose }: { employee: Employee | null; onClose: () => void }) {
  const tc = useTranslations("common");
  const roleLabel = useRoleLabel();
  const canDocs = useCan("staff.documents");
  const canResetMfa = useCan("accounts.reset_mfa");
  return (
    <Sheet
      open={employee !== null}
      onOpenChange={(open) => !open && onClose()}
      title={employee?.name ?? ""}
      description={employee ? `${employee.email} · ${employee.roles.map(roleLabel).join(", ")}` : undefined}
      closeLabel={tc("close")}
    >
      {employee ? (
        <div key={employee.user_id} className="flex flex-col gap-8">
          <ProfileSection employee={employee} />
          {employee.wage_rates !== null ? <WagesSection employee={employee} /> : null}
          <CertificationsSection employee={employee} />
          {canDocs ? <DocumentsSection employee={employee} /> : null}
          {canResetMfa ? <SecuritySection employee={employee} /> : null}
        </div>
      ) : null}
    </Sheet>
  );
}

function SectionTitle({ children, hint }: { children: ReactNode; hint?: string }) {
  return (
    <div className="mb-3 flex flex-col gap-1">
      <h3 className="text-h3 font-semibold">{children}</h3>
      {hint ? <p className="text-label text-muted">{hint}</p> : null}
    </div>
  );
}

function ProfileSection({ employee }: { employee: Employee }) {
  const t = useTranslations("staffTeam");
  const { location } = useSurface();
  const canManage = useCan("staff.manage");
  const save = useSaveProfile(location.id);
  const p = employee.profile;
  const [values, setValues] = useState({
    phone: p?.phone ?? "",
    emergency_contact_name: p?.emergency_contact_name ?? "",
    emergency_contact_phone: p?.emergency_contact_phone ?? "",
    hire_date: p?.hire_date ?? "",
    notes: p?.notes ?? "",
  });
  const set = (key: keyof typeof values) => (value: string) => setValues((v) => ({ ...v, [key]: value }));
  const submit = (event: FormEvent) => {
    event.preventDefault();
    save.mutate(
      { userId: employee.user_id, body: { ...values, hire_date: values.hire_date || null } },
      { onSuccess: () => toast({ tone: "success", title: t("profileSaved") }) },
    );
  };
  const field = (key: keyof typeof values, label: string, type = "text") => (
    <Input
      label={label}
      type={type}
      value={values[key]}
      onChange={(e) => set(key)(e.target.value)}
      readOnly={!canManage}
      error={fieldError(save.error, key)}
    />
  );
  return (
    <section aria-labelledby={`profile-${employee.user_id}`}>
      <form onSubmit={submit} className="flex flex-col gap-3" noValidate>
        <SectionTitle>
          <span id={`profile-${employee.user_id}`}>{t("profile")}</span>
        </SectionTitle>
        {field("phone", t("phone"), "tel")}
        {field("hire_date", t("hireDate"), "date")}
        {field("emergency_contact_name", t("emergencyName"))}
        {field("emergency_contact_phone", t("emergencyPhone"), "tel")}
        {field("notes", t("notes"))}
        <FormLevelError error={save.error} shownFields={Object.keys(values)} />
        {canManage ? (
          <Button type="submit" variant="primary" className="self-end" loading={save.isPending}>
            {t("saveProfile")}
          </Button>
        ) : null}
      </form>
    </section>
  );
}

function WagesSection({ employee }: { employee: Employee }) {
  const t = useTranslations("staffTeam");
  const { location } = useSurface();
  const fmt = useLocationFormat();
  const roleLabel = useRoleLabel();
  const { today } = useBusinessDay();
  const save = useSetWage(location.id);
  const payRoles = employee.roles.filter((r) => r !== "owner");
  const [role, setRole] = useState(payRoles[0] ?? "");
  const [rate, setRate] = useState("");
  const [from, setFrom] = useState(today);
  const [rateError, setRateError] = useState<string | undefined>();
  const rates = [...(employee.wage_rates ?? [])].sort(
    (a, b) => a.role.localeCompare(b.role) || b.effective_from.localeCompare(a.effective_from),
  );
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const amount = parseMoneyInput(rate, location.currency);
    if (amount === null || amount === 0) {
      setRateError(t("rateInvalid"));
      return;
    }
    setRateError(undefined);
    save.mutate(
      {
        userId: employee.user_id,
        body: { role, hourly_rate: { amount, currency: location.currency }, effective_from: from },
      },
      {
        onSuccess: () => {
          setRate("");
          toast({ tone: "success", title: t("wageSaved") });
        },
      },
    );
  };
  return (
    <section aria-label={t("wages")}>
      <SectionTitle hint={t("wagesHint")}>{t("wages")}</SectionTitle>
      {rates.length === 0 ? (
        <p className="mb-3 text-body text-muted">{t("noWages")}</p>
      ) : (
        <ul className="mb-4 flex flex-col gap-1">
          {rates.map((r) => (
            <li
              key={`${r.role}-${r.effective_from}`}
              className="flex justify-between gap-2 border-b border-border py-1 text-body"
            >
              <span>
                {roleLabel(r.role)}{" "}
                <span className="text-caption text-muted">{t("fromDate", { date: fmt.date(r.effective_from) })}</span>
              </span>
              <span>
                <MoneyText value={r.hourly_rate} /> <span className="text-caption text-muted">{t("perHour")}</span>
              </span>
            </li>
          ))}
        </ul>
      )}
      {payRoles.length > 0 ? (
        <form onSubmit={submit} className="flex flex-col gap-3 rounded-md bg-surface-sunken p-3" noValidate>
          <SelectField
            label={t("role")}
            value={role}
            onChange={(e) => setRole(e.target.value)}
            options={payRoles.map((r) => ({ value: r, label: roleLabel(r) }))}
            error={fieldError(save.error, "role")}
          />
          <MoneyInput
            currency={location.currency}
            label={t("hourlyRate")}
            value={rate}
            onChange={(e) => setRate(e.target.value)}
            error={rateError ?? fieldError(save.error, "hourly_rate")}
          />
          <Input
            label={t("effectiveFrom")}
            type="date"
            value={from}
            onChange={(e) => setFrom(e.target.value)}
            error={fieldError(save.error, "effective_from")}
          />
          <FormLevelError error={save.error} shownFields={["role", "hourly_rate", "effective_from"]} />
          <Button type="submit" variant="secondary" className="self-end" loading={save.isPending}>
            {t("setWage")}
          </Button>
        </form>
      ) : null}
    </section>
  );
}

/** Owner-only: reset a person's two-step sign-in when they lose their phone (PLT-02). Audited. */
function SecuritySection({ employee }: { employee: Employee }) {
  const t = useTranslations("teamSecurity");
  const { location, user } = useSurface();
  const reset = useResetMfa(location.id);
  const [confirming, setConfirming] = useState(false);
  const isSelf = user?.id === employee.public_id;
  return (
    <section aria-labelledby={`security-${employee.user_id}`}>
      <SectionTitle hint={isSelf ? t("mfaSelfHint") : t("mfaHint")}>
        <span id={`security-${employee.user_id}`}>{t("security")}</span>
      </SectionTitle>
      <Button variant="secondary" disabled={isSelf} onClick={() => setConfirming(true)}>
        {t("mfaReset")}
      </Button>
      <ConfirmDialog
        open={confirming}
        onOpenChange={(open) => {
          setConfirming(open);
          if (!open) reset.reset();
        }}
        title={t("mfaResetTitle", { name: employee.name })}
        body={t("mfaResetBody", { name: employee.name })}
        confirmLabel={t("mfaResetConfirm")}
        destructive
        pending={reset.isPending}
        error={reset.error}
        onConfirm={() =>
          reset.mutate(employee.public_id, {
            onSuccess: () => {
              setConfirming(false);
              toast({ tone: "success", title: t("mfaResetDone", { name: employee.name }) });
            },
          })
        }
      />
    </section>
  );
}

function CertificationsSection({ employee }: { employee: Employee }) {
  const t = useTranslations("staffTeam");
  const { location } = useSurface();
  const fmt = useLocationFormat();
  const { today } = useBusinessDay();
  const canManage = useCan("staff.manage");
  const save = useSaveCertification(location.id);
  const remove = useDeleteCertification(location.id);
  const [editing, setEditing] = useState<Certification | null>(null);
  const [name, setName] = useState("");
  const [expires, setExpires] = useState("");
  const reset = () => {
    setEditing(null);
    setName("");
    setExpires("");
  };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    save.mutate(
      { userId: employee.user_id, certId: editing?.id, body: { name: name.trim(), expires_on: expires || null } },
      {
        onSuccess: () => {
          toast({ tone: "success", title: t("certSaved") });
          reset();
        },
      },
    );
  };
  return (
    <section aria-label={t("certifications")}>
      <SectionTitle hint={t("certificationsHint")}>{t("certifications")}</SectionTitle>
      {employee.certifications.length === 0 ? (
        <p className="mb-3 text-body text-muted">{t("noCerts")}</p>
      ) : (
        <ul className="mb-4 flex flex-col gap-2">
          {employee.certifications.map((c) => {
            const state = certState(c, today);
            return (
              <li key={c.id} className="flex flex-wrap items-center gap-2 rounded-sm border border-border p-2">
                <span className="flex-1 font-medium">{c.name}</span>
                {state === "none" ? (
                  <Badge>{t("noExpiry")}</Badge>
                ) : (
                  <Badge tone={state === "expired" ? "danger" : state === "expiring" ? "warning" : "success"}>
                    {t(`cert_${state}`, { date: fmt.date(c.expires_on!) })}
                  </Badge>
                )}
                {canManage ? (
                  <>
                    <Button
                      size="sm"
                      variant="ghost"
                      aria-label={t("editCert", { name: c.name })}
                      icon={<PencilSimpleIcon aria-hidden className="size-4" />}
                      onClick={() => {
                        setEditing(c);
                        setName(c.name);
                        setExpires(c.expires_on ?? "");
                      }}
                    />
                    <Button
                      size="sm"
                      variant="ghost"
                      aria-label={t("deleteCert", { name: c.name })}
                      loading={remove.isPending && remove.variables === c.id}
                      icon={<TrashIcon aria-hidden className="size-4 text-danger" />}
                      onClick={() => remove.mutate(c.id)}
                    />
                  </>
                ) : null}
              </li>
            );
          })}
        </ul>
      )}
      {remove.error ? <ErrorPanel error={remove.error} /> : null}
      {canManage ? (
        <form onSubmit={submit} className="flex flex-col gap-3 rounded-md bg-surface-sunken p-3" noValidate>
          <Input
            label={t("certName")}
            value={name}
            onChange={(e) => setName(e.target.value)}
            maxLength={80}
            error={fieldError(save.error, "name")}
          />
          <Input
            label={t("certExpires")}
            type="date"
            value={expires}
            onChange={(e) => setExpires(e.target.value)}
            helper={t("certExpiresHelp")}
            error={fieldError(save.error, "expires_on")}
          />
          <FormLevelError error={save.error} shownFields={["name", "expires_on"]} />
          <div className="flex justify-end gap-2">
            {editing ? (
              <Button variant="ghost" onClick={reset}>
                {t("cancelEdit")}
              </Button>
            ) : null}
            <Button type="submit" variant="secondary" loading={save.isPending} disabled={!name.trim()}>
              {editing ? t("saveCert") : t("addCert")}
            </Button>
          </div>
        </form>
      ) : null}
    </section>
  );
}

function DocumentsSection({ employee }: { employee: Employee }) {
  const t = useTranslations("staffTeam");
  const { location } = useSurface();
  const fmt = useLocationFormat();
  const docs = useDocuments(location.id, employee.user_id);
  const upload = useUploadDocument(location.id, employee.user_id);
  const download = useDownloadDocument(location.id);
  const remove = useDeleteDocument(location.id, employee.user_id);
  const fileRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [name, setName] = useState("");
  const [toDelete, setToDelete] = useState<{ id: string; name: string } | null>(null);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!file) return;
    upload.mutate(
      { file, name: name.trim() },
      {
        onSuccess: () => {
          toast({ tone: "success", title: t("docUploaded") });
          setFile(null);
          setName("");
          if (fileRef.current) fileRef.current.value = "";
        },
      },
    );
  };
  return (
    <section aria-label={t("documents")}>
      <SectionTitle hint={t("documentsHint")}>
        <span className="flex items-center gap-2">
          <LockKeyIcon aria-hidden className="size-5 text-muted" />
          {t("documents")}
        </span>
      </SectionTitle>
      <QueryState query={docs} rows={2}>
        {(rows) =>
          rows.length === 0 ? (
            <p className="mb-3 text-body text-muted">{t("noDocs")}</p>
          ) : (
            <ul className="mb-4 flex flex-col gap-2">
              {rows.map((d) => (
                <li key={d.id} className="flex flex-wrap items-center gap-2 rounded-sm border border-border p-2">
                  <span className="flex flex-1 flex-col">
                    <span className="font-medium">{d.name}</span>
                    <span className="text-caption text-muted">
                      {t("docMeta", { size: Math.max(1, Math.round(d.size / 1024)), date: fmt.dateTime(d.created_at) })}
                    </span>
                  </span>
                  <Button
                    size="sm"
                    variant="ghost"
                    aria-label={t("downloadDoc", { name: d.name })}
                    loading={download.isPending && download.variables?.id === d.id}
                    icon={<DownloadSimpleIcon aria-hidden className="size-4" />}
                    onClick={() => download.mutate(d)}
                  />
                  <Button
                    size="sm"
                    variant="ghost"
                    aria-label={t("deleteDoc", { name: d.name })}
                    icon={<TrashIcon aria-hidden className="size-4 text-danger" />}
                    onClick={() => setToDelete({ id: d.id, name: d.name })}
                  />
                </li>
              ))}
            </ul>
          )
        }
      </QueryState>
      {download.error ? <ErrorPanel error={download.error} /> : null}
      <form onSubmit={submit} className="flex flex-col gap-3 rounded-md bg-surface-sunken p-3" noValidate>
        <div className="flex flex-col gap-1">
          <label htmlFor={`doc-file-${employee.user_id}`} className="text-label font-medium">
            {t("docFile")}
          </label>
          <input
            ref={fileRef}
            id={`doc-file-${employee.user_id}`}
            type="file"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            className="text-body file:mr-3 file:h-8 file:rounded-sm file:border file:border-border-strong file:bg-surface file:px-3 file:text-label file:font-semibold file:text-text"
            aria-describedby={`doc-file-help-${employee.user_id}`}
          />
          <p id={`doc-file-help-${employee.user_id}`} className="text-caption text-muted">
            {fieldError(upload.error, "file") ?? t("docFileHelp")}
          </p>
        </div>
        <Input
          label={t("docName")}
          value={name}
          onChange={(e) => setName(e.target.value)}
          maxLength={120}
          helper={t("docNameHelp")}
        />
        <FormLevelError error={upload.error} shownFields={["file"]} />
        <Button
          type="submit"
          variant="secondary"
          className="self-end"
          disabled={!file}
          loading={upload.isPending}
          icon={<UploadSimpleIcon aria-hidden className="size-4" />}
        >
          {t("uploadDoc")}
        </Button>
      </form>
      <ConfirmDialog
        open={toDelete !== null}
        onOpenChange={(open) => !open && setToDelete(null)}
        title={t("deleteDocTitle", { name: toDelete?.name ?? "" })}
        body={t("deleteDocBody")}
        confirmLabel={t("deleteDocConfirm")}
        destructive
        pending={remove.isPending}
        error={remove.error}
        onConfirm={() =>
          toDelete &&
          remove.mutate(toDelete.id, {
            onSuccess: () => {
              setToDelete(null);
              toast({ tone: "success", title: t("docDeleted") });
            },
          })
        }
      />
    </section>
  );
}
