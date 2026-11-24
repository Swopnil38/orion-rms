"use client";

import {
  ChefHatIcon,
  CashRegisterIcon,
  DeviceTabletIcon,
  MonitorIcon,
  PlusIcon,
  ProhibitIcon,
  ArmchairIcon,
} from "@phosphor-icons/react";
import type { ReactNode } from "react";
import { useFormatter, useTranslations } from "next-intl";
import { useState } from "react";

import { FormError } from "@/components/auth/form-error";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { PageHeader } from "@/components/ui/page-header";
import { Spinner } from "@/components/ui/spinner";
import { Card } from "@/components/ui/card";
import { toast } from "@/components/ui/toast";
import { useDevices, useIssueDeviceCode, useRevokeDevice, type Device, type DeviceKind } from "@/lib/api/hooks";

const KIND_KEYS = { pos: "kindPos", kds: "kindKds", host: "kindHost", display: "kindDisplay" } as const;
const KIND_ICONS: Record<DeviceKind, ReactNode> = {
  pos: <CashRegisterIcon aria-hidden className="size-6" />,
  kds: <ChefHatIcon aria-hidden className="size-6" />,
  host: <ArmchairIcon aria-hidden className="size-6" />,
  display: <MonitorIcon aria-hidden className="size-6" />,
};
const SURFACE_PATHS = { pos: "/pos", kds: "/kds", host: "/host", display: "/display" } as const;

/** PLT-04: a GM registers tablets as POS, KDS or Host devices via one-time codes. */
export function DeviceManager({ locationId }: { locationId: string }) {
  const t = useTranslations("devices");
  const tc = useTranslations("common");
  const format = useFormatter();
  const devices = useDevices(locationId);
  const issue = useIssueDeviceCode(locationId);
  const revoke = useRevokeDevice(locationId);
  const [addOpen, setAddOpen] = useState(false);
  const [kind, setKind] = useState<DeviceKind>("pos");
  const [toRevoke, setToRevoke] = useState<Device | null>(null);

  const openAdd = () => {
    issue.reset();
    setAddOpen(true);
  };

  return (
    <>
      <PageHeader
        title={t("title")}
        description={t("description")}
        action={
          <Button variant="primary" icon={<PlusIcon aria-hidden className="size-5" />} onClick={openAdd}>
            {t("addDevice")}
          </Button>
        }
      />

      {devices.isPending ? (
        <div className="flex justify-center p-10">
          <Spinner label={tc("loading")} />
        </div>
      ) : devices.isError ? (
        <FormError
          error={devices.error}
          fallback={tc("errorGeneric")}
          referenceLabel={(id) => tc("reference", { id })}
        />
      ) : devices.data.length === 0 ? (
        <EmptyState
          icon={<DeviceTabletIcon className="size-10" />}
          title={t("title")}
          body={t("empty")}
          action={
            <Button variant="primary" onClick={openAdd}>
              {t("addDevice")}
            </Button>
          }
        />
      ) : (
        <ul aria-label={t("title")} className="grid grid-cols-1 gap-6 md:grid-cols-2 xl:grid-cols-3">
          {devices.data.map((device) => (
            <li key={device.id}>
              <Card className="flex h-full flex-col gap-4">
                <div className="flex items-start gap-4">
                  <span
                    aria-hidden
                    className={
                      device.revoked_at
                        ? "flex size-12 shrink-0 items-center justify-center rounded-lg bg-surface-sunken text-muted"
                        : "flex size-12 shrink-0 items-center justify-center rounded-lg bg-info-bg text-info"
                    }
                  >
                    {KIND_ICONS[device.kind]}
                  </span>
                  <div className="flex min-w-0 flex-1 flex-col gap-1">
                    <h2 className="truncate text-h3 font-semibold tracking-tight">{device.name}</h2>
                    <p className="text-label text-muted">{t(KIND_KEYS[device.kind])}</p>
                  </div>
                  {device.revoked_at ? (
                    <Badge tone="neutral">{t("revoked")}</Badge>
                  ) : (
                    <Badge tone="success">{t("active")}</Badge>
                  )}
                </div>
                <dl className="flex items-center justify-between gap-2 border-t border-border pt-4 text-label">
                  <dt className="text-muted">{t("lastSeen")}</dt>
                  <dd className="font-medium">
                    {device.last_seen_at ? format.relativeTime(new Date(device.last_seen_at), new Date()) : t("never")}
                  </dd>
                </dl>
                {!device.revoked_at ? (
                  <Button
                    variant="ghost"
                    size="sm"
                    className="self-start"
                    icon={<ProhibitIcon aria-hidden className="size-4" />}
                    onClick={() => setToRevoke(device)}
                  >
                    {t("revoke")}
                    <span className="sr-only"> {device.name}</span>
                  </Button>
                ) : null}
              </Card>
            </li>
          ))}
        </ul>
      )}

      <Dialog
        open={addOpen}
        onOpenChange={setAddOpen}
        title={issue.data ? t("codeTitle") : t("addDevice")}
        closeLabel={tc("close")}
        footer={
          issue.data ? (
            <Button onClick={() => setAddOpen(false)}>{tc("close")}</Button>
          ) : (
            <>
              <Button onClick={() => setAddOpen(false)}>{tc("cancel")}</Button>
              <Button variant="primary" loading={issue.isPending} onClick={() => issue.mutate(kind)}>
                {t("issueCode")}
              </Button>
            </>
          )
        }
      >
        {issue.data ? (
          <div className="flex flex-col gap-4">
            <p className="rounded-md bg-surface-sunken p-4 text-center font-mono text-display font-bold tracking-widest select-all">
              {issue.data.code}
            </p>
            <p className="text-body text-muted">
              {t("codeInstructions", {
                surface: SURFACE_PATHS[issue.data.kind],
                time: format.dateTime(new Date(issue.data.expires_at), { hour: "numeric", minute: "2-digit" }),
              })}
            </p>
          </div>
        ) : (
          <fieldset className="flex flex-col gap-2">
            <legend className="mb-2 text-label font-medium">{t("kind")}</legend>
            {(Object.keys(KIND_KEYS) as DeviceKind[]).map((k) => (
              <label
                key={k}
                className="flex h-11 cursor-pointer items-center gap-3 rounded-sm border border-border px-3 has-checked:border-primary"
              >
                <input
                  type="radio"
                  name="kind"
                  value={k}
                  checked={kind === k}
                  onChange={() => setKind(k)}
                  className="accent-primary"
                />
                {t(KIND_KEYS[k])}
              </label>
            ))}
            <FormError
              error={issue.error}
              fallback={tc("errorGeneric")}
              referenceLabel={(id) => tc("reference", { id })}
            />
          </fieldset>
        )}
      </Dialog>

      <Dialog
        open={toRevoke !== null}
        onOpenChange={(open) => !open && setToRevoke(null)}
        title={t("revokeConfirmTitle", { name: toRevoke?.name ?? "" })}
        description={t("revokeConfirmBody")}
        closeLabel={tc("close")}
        footer={
          <>
            <Button onClick={() => setToRevoke(null)}>{tc("cancel")}</Button>
            <Button
              variant="danger"
              loading={revoke.isPending}
              onClick={() =>
                toRevoke &&
                revoke.mutate(toRevoke.id, {
                  onSuccess: (device) => {
                    setToRevoke(null);
                    toast({ tone: "success", title: t("revokedToast", { name: device.name }) });
                  },
                  onError: (error) => toast({ tone: "error", title: error.message }),
                })
              }
            >
              {t("revokeConfirm")}
            </Button>
          </>
        }
      />
    </>
  );
}
