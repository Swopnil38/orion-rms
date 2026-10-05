"use client";

import { DeviceTabletIcon, PlusIcon, ProhibitIcon } from "@phosphor-icons/react";
import { useFormatter, useTranslations } from "next-intl";
import { useState } from "react";

import { FormError } from "@/components/auth/form-error";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { PageHeader } from "@/components/ui/page-header";
import { Spinner } from "@/components/ui/spinner";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { toast } from "@/components/ui/toast";
import { useDevices, useIssueDeviceCode, useRevokeDevice, type Device, type DeviceKind } from "@/lib/api/hooks";

const KIND_KEYS = { pos: "kindPos", kds: "kindKds", host: "kindHost", display: "kindDisplay" } as const;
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
        <Table>
          <THead>
            <Tr>
              <Th>{t("name")}</Th>
              <Th>{t("type")}</Th>
              <Th>{t("lastSeen")}</Th>
              <Th>{t("status")}</Th>
              <Th>
                <span className="sr-only">{t("revoke")}</span>
              </Th>
            </Tr>
          </THead>
          <TBody>
            {devices.data.map((device) => (
              <Tr key={device.id}>
                <Td className="font-medium">{device.name}</Td>
                <Td>{t(KIND_KEYS[device.kind])}</Td>
                <Td className="text-muted">
                  {device.last_seen_at ? format.relativeTime(new Date(device.last_seen_at)) : t("never")}
                </Td>
                <Td>
                  {device.revoked_at ? (
                    <Badge tone="neutral">{t("revoked")}</Badge>
                  ) : (
                    <Badge tone="success">{t("active")}</Badge>
                  )}
                </Td>
                <Td className="text-right">
                  {!device.revoked_at ? (
                    <Button
                      variant="ghost"
                      size="sm"
                      icon={<ProhibitIcon aria-hidden className="size-4" />}
                      onClick={() => setToRevoke(device)}
                    >
                      {t("revoke")}
                    </Button>
                  ) : null}
                </Td>
              </Tr>
            ))}
          </TBody>
        </Table>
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
