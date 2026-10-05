"use client";

import { PlusIcon, PrinterIcon } from "@phosphor-icons/react";
import { useFormatter, useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { FormError } from "@/components/auth/form-error";
import { SecretDialog } from "@/components/integrations/secret-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { CheckboxField } from "@/components/ui/checkbox-field";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { LoadError, TableSkeleton } from "@/components/ui/query-state";
import { SectionToolbar } from "@/components/ui/section-toolbar";
import { SelectField } from "@/components/ui/select-field";
import { Sheet } from "@/components/ui/sheet";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { toast } from "@/components/ui/toast";
import {
  PAPER_WIDTHS,
  PRINTER_DRIVERS,
  PRINTER_KINDS,
  useRotateToken,
  usePrinters,
  useSavePrinter,
  useTestPrint,
  type Printer,
  type PrinterDriver,
  type PrinterKind,
} from "@/lib/api/printing";
import { useKitchenStations } from "@/lib/api/settings";
import { fieldError } from "@/lib/backoffice/forms";
import { useCan, useSurface } from "@/lib/surface";

/** A printer is "connected" when its bridge polled in the last two minutes (it polls every ~2 s). */
const CONNECTED_WITHIN_MS = 120_000;

export function isBridgeConnected(lastSeenAt: string | null, now: number = Date.now()): boolean {
  return lastSeenAt !== null && now - new Date(lastSeenAt).getTime() <= CONNECTED_WITHIN_MS;
}

/** INT-04: add, edit and switch off printers, set the cash-drawer kick, issue and rotate bridge tokens. */
export function PrinterSettings({ locationId }: { locationId: string }) {
  const t = useTranslations("printing");
  const tc = useTranslations("common");
  const format = useFormatter();
  const { location } = useSurface();
  const canManage = useCan("print.manage");
  const printers = usePrinters(locationId);
  const stations = useKitchenStations(locationId, { enabled: useCan("kitchen.view") });
  const test = useTestPrint(locationId);
  const rotate = useRotateToken(locationId);
  const [editing, setEditing] = useState<Printer | "new" | null>(null);
  const [rotating, setRotating] = useState<Printer | null>(null);
  const [token, setToken] = useState<{ title: string; secret: string } | null>(null);
  const stationName = (id: string | null) => stations.data?.find((s) => s.id === id)?.name;

  const action = canManage ? (
    <Button variant="primary" icon={<PlusIcon aria-hidden className="size-5" />} onClick={() => setEditing("new")}>
      {t("newPrinter")}
    </Button>
  ) : null;

  const sendTest = (printer: Printer) =>
    test.mutate(printer.id, {
      onSuccess: () => toast({ tone: "success", title: t("testQueued", { name: printer.name }) }),
      onError: (error) => toast({ tone: "error", title: error.message || tc("errorGeneric") }),
    });

  const doRotate = () => {
    if (!rotating) return;
    const printer = rotating;
    rotate.mutate(printer.id, {
      onSuccess: (done) => {
        setRotating(null);
        setToken({ title: t("rotatedTitle", { name: printer.name }), secret: done.bridge_token });
      },
      onError: (error) => toast({ tone: "error", title: error.message || tc("errorGeneric") }),
    });
  };

  return (
    <section>
      <SectionToolbar title={t("printersTitle")} description={t("printersHelp")} actions={action} />
      {printers.isPending ? (
        <TableSkeleton rows={3} />
      ) : printers.isError ? (
        <LoadError error={printers.error} onRetry={() => void printers.refetch()} />
      ) : printers.data.length === 0 ? (
        <EmptyState
          icon={<PrinterIcon className="size-10" />}
          title={t("emptyTitle")}
          body={t("emptyBody")}
          action={action}
        />
      ) : (
        <Table aria-label={t("printersTitle")}>
          <THead>
            <Tr>
              <Th>{t("name")}</Th>
              <Th>{t("kind")}</Th>
              <Th>{t("details")}</Th>
              <Th>{t("bridge")}</Th>
              <Th>{t("queued")}</Th>
              <Th>
                <span className="sr-only">{t("actions")}</span>
              </Th>
            </Tr>
          </THead>
          <TBody>
            {printers.data.map((p) => (
              <Tr key={p.id}>
                <Td className="font-medium">
                  {p.name} {p.is_active ? null : <Badge tone="neutral">{t("off")}</Badge>}
                </Td>
                <Td>{t(`kinds.${p.kind}`)}</Td>
                <Td className="text-muted">
                  {[
                    t("widthValue", { width: p.width }),
                    p.driver !== "bridge" ? `${t(`drivers.${p.driver}`)} ${p.host}` : null,
                    p.opens_drawer ? t("opensDrawer") : null,
                    p.station_id ? stationName(p.station_id) : null,
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </Td>
                <Td>
                  {isBridgeConnected(p.last_seen_at) ? (
                    <Badge tone="success">{t("connected")}</Badge>
                  ) : p.last_seen_at ? (
                    <span className="text-muted">
                      {t("lastSeen", {
                        time: format.dateTime(new Date(p.last_seen_at), {
                          dateStyle: "medium",
                          timeStyle: "short",
                          timeZone: location.timezone,
                        }),
                      })}
                    </span>
                  ) : (
                    <Badge tone="warning">{t("neverConnected")}</Badge>
                  )}
                </Td>
                <Td className="tabular">{p.queued}</Td>
                <Td className="text-right">
                  <div className="flex justify-end gap-1">
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={!p.is_active}
                      loading={test.isPending && test.variables === p.id}
                      aria-label={t("testNamed", { name: p.name })}
                      onClick={() => sendTest(p)}
                    >
                      {t("test")}
                    </Button>
                    {canManage ? (
                      <>
                        <Button
                          size="sm"
                          variant="ghost"
                          aria-label={t("rotateNamed", { name: p.name })}
                          onClick={() => setRotating(p)}
                        >
                          {t("rotate")}
                        </Button>
                        <Button
                          size="sm"
                          variant="ghost"
                          aria-label={t("editNamed", { name: p.name })}
                          onClick={() => setEditing(p)}
                        >
                          {t("edit")}
                        </Button>
                      </>
                    ) : null}
                  </div>
                </Td>
              </Tr>
            ))}
          </TBody>
        </Table>
      )}
      <Sheet
        open={editing !== null}
        onOpenChange={(open) => !open && setEditing(null)}
        title={editing === "new" ? t("newPrinter") : (editing?.name ?? "")}
        closeLabel={tc("close")}
      >
        {editing !== null ? (
          <PrinterForm
            key={editing === "new" ? "new" : editing.id}
            locationId={locationId}
            printer={editing === "new" ? null : editing}
            stations={(stations.data ?? []).filter((s) => !s.is_expo).map((s) => ({ value: s.id, label: s.name }))}
            onDone={() => setEditing(null)}
            onToken={(secret, name) => setToken({ title: t("createdTitle", { name }), secret })}
          />
        ) : null}
      </Sheet>
      <ConfirmDialog
        open={rotating !== null}
        onOpenChange={(open) => !open && setRotating(null)}
        title={t("rotateTitle", { name: rotating?.name ?? "" })}
        body={t("rotateBody")}
        confirmLabel={t("rotateConfirm")}
        cancelLabel={tc("cancel")}
        closeLabel={tc("close")}
        pending={rotate.isPending}
        onConfirm={doRotate}
      />
      <SecretDialog
        title={token?.title ?? ""}
        description={t("tokenHelp")}
        secretLabel={t("tokenLabel")}
        secret={token?.secret ?? null}
        onClose={() => setToken(null)}
      />
    </section>
  );
}

function PrinterForm({
  locationId,
  printer,
  stations,
  onDone,
  onToken,
}: {
  locationId: string;
  printer: Printer | null;
  stations: { value: string; label: string }[];
  onDone: () => void;
  onToken: (secret: string, name: string) => void;
}) {
  const t = useTranslations("printing");
  const tc = useTranslations("common");
  const save = useSavePrinter(locationId);
  const [name, setName] = useState(printer?.name ?? "");
  const [kind, setKind] = useState<PrinterKind>(printer?.kind ?? "receipt");
  const [width, setWidth] = useState(String(printer?.width ?? 42));
  const [stationId, setStationId] = useState(printer?.station_id ?? "");
  const [driver, setDriver] = useState<PrinterDriver>(printer?.driver ?? "bridge");
  const [host, setHost] = useState(printer?.host ?? "");
  const [useHttps, setUseHttps] = useState(printer?.use_https ?? false);
  const [opensDrawer, setOpensDrawer] = useState(printer?.opens_drawer ?? false);
  const [isActive, setIsActive] = useState(printer?.is_active ?? true);
  const [nameError, setNameError] = useState<string>();
  const [hostError, setHostError] = useState<string>();

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!name.trim()) return setNameError(t("nameRequired"));
    if (driver !== "bridge" && !host.trim()) {
      setNameError(undefined);
      return setHostError(t("hostRequired"));
    }
    setNameError(undefined);
    setHostError(undefined);
    const common = {
      name: name.trim(),
      width: Number(width) as (typeof PAPER_WIDTHS)[number],
      station_id: kind === "kitchen" && stationId ? stationId : null,
      opens_drawer: kind === "receipt" && opensDrawer,
      driver,
      host: driver === "bridge" ? "" : host.trim(),
      use_https: driver !== "bridge" && useHttps,
    };
    save.mutate(
      printer ? { id: printer.id, patch: { ...common, is_active: isActive } } : { create: { ...common, kind } },
      {
        onSuccess: (saved) => {
          onDone();
          // Only a create carries the bridge token, and it is never shown again.
          const issued = (saved as { bridge_token?: string }).bridge_token;
          if (issued) onToken(issued, saved.name);
          else toast({ tone: "success", title: t("saved", { name: saved.name }) });
        },
      },
    );
  };

  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-4">
      <Input
        label={t("name")}
        value={name}
        maxLength={60}
        onChange={(e) => setName(e.target.value)}
        error={nameError ?? fieldError(save.error, "name")}
      />
      <SelectField
        label={t("kind")}
        value={kind}
        disabled={printer !== null}
        helper={printer ? t("kindLocked") : undefined}
        options={PRINTER_KINDS.map((k) => ({ value: k, label: t(`kinds.${k}`) }))}
        onChange={(e) => setKind(e.target.value as PrinterKind)}
        error={fieldError(save.error, "kind")}
      />
      <SelectField
        label={t("width")}
        value={width}
        options={PAPER_WIDTHS.map((w) => ({ value: String(w), label: t("widthValue", { width: w }) }))}
        onChange={(e) => setWidth(e.target.value)}
        error={fieldError(save.error, "width")}
      />
      <SelectField
        label={t("driver")}
        value={driver}
        helper={t("driverHelp")}
        options={PRINTER_DRIVERS.map((d) => ({ value: d, label: t(`drivers.${d}`) }))}
        onChange={(e) => setDriver(e.target.value as PrinterDriver)}
        error={fieldError(save.error, "driver")}
      />
      {driver !== "bridge" ? (
        <>
          <Input
            label={t("host")}
            value={host}
            maxLength={120}
            inputMode="url"
            autoComplete="off"
            placeholder="192.168.1.50"
            onChange={(e) => setHost(e.target.value)}
            error={hostError ?? fieldError(save.error, "host")}
          />
          <CheckboxField
            label={t("useHttpsLabel")}
            description={t("useHttpsHelp")}
            checked={useHttps}
            onChange={(e) => setUseHttps(e.target.checked)}
          />
        </>
      ) : null}
      {kind === "kitchen" ? (
        <SelectField
          label={t("station")}
          value={stationId}
          placeholder={t("anyStation")}
          helper={t("stationHelp")}
          options={stations}
          onChange={(e) => setStationId(e.target.value)}
          error={fieldError(save.error, "station_id")}
        />
      ) : (
        <CheckboxField
          label={t("opensDrawerLabel")}
          description={t("opensDrawerHelp")}
          checked={opensDrawer}
          onChange={(e) => setOpensDrawer(e.target.checked)}
        />
      )}
      {printer ? (
        <CheckboxField
          label={t("active")}
          description={t("activeHelp")}
          checked={isActive}
          onChange={(e) => setIsActive(e.target.checked)}
        />
      ) : (
        <p className="text-caption text-muted">{t("tokenAfterCreate")}</p>
      )}
      <FormError error={save.error} fallback={tc("errorGeneric")} referenceLabel={(id) => tc("reference", { id })} />
      <div className="flex justify-end gap-2">
        <Button onClick={onDone}>{tc("cancel")}</Button>
        <Button type="submit" variant="primary" loading={save.isPending}>
          {printer ? t("save") : t("createPrinter")}
        </Button>
      </div>
    </form>
  );
}
