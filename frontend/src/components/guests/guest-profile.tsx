"use client";

import { DownloadSimpleIcon, ShieldCheckIcon, UserMinusIcon } from "@phosphor-icons/react";
import { useFormatter, useTranslations } from "next-intl";
import { useState } from "react";

import { FormError } from "@/components/auth/form-error";
import { CheckboxField } from "@/components/floor/fields";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { toast } from "@/components/ui/toast";
import { downloadJson, useAnonymizeGuest, useExportGuest, useGuest, type GuestDetail } from "@/lib/api/guests";
import { useCan, useSurface } from "@/lib/surface";

import { GuestDnaCard } from "./guest-dna";
import { GuestForm } from "./guest-form";
import { GuestLoyaltyCard } from "./guest-loyalty";
import { AllergyBand } from "./guest-summary";

/** One guest: details, allergies, tags, notes, visit history and no-shows (GST-01). */
export function GuestProfile({ guestId, onDeleted }: { guestId: string; onDeleted: () => void }) {
  const t = useTranslations("fohGuests");
  const tc = useTranslations("common");
  const format = useFormatter();
  const { location } = useSurface();
  const canEdit = useCan("guests.edit");
  const canPrivacy = useCan("guests.privacy");
  const canLoyalty = useCan("loyalty.view");
  const guest = useGuest(location.id, guestId);

  if (guest.isPending) {
    return (
      <Card className="flex justify-center">
        <Spinner label={tc("loading")} />
      </Card>
    );
  }
  if (guest.isError) {
    return (
      <FormError error={guest.error} fallback={tc("errorGeneric")} referenceLabel={(id) => tc("reference", { id })} />
    );
  }
  const g = guest.data;
  return (
    <div className="flex flex-col gap-6">
      <Card>
        <CardHeader
          title={
            <span className="flex items-center gap-3">
              <span
                aria-hidden
                className="flex size-12 shrink-0 items-center justify-center rounded-full bg-brand text-body font-semibold text-brand-fg"
              >
                {g.display_name
                  .split(/\s+/)
                  .filter(Boolean)
                  .map((w) => w[0])
                  .slice(0, 2)
                  .join("")
                  .toUpperCase()}
              </span>
              <span id="guest-profile-title" className="text-h2 font-bold">
                {g.display_name}
              </span>
            </span>
          }
          description={[g.phone, g.email].filter(Boolean).join(" · ") || undefined}
          actions={
            <div className="flex flex-wrap gap-1">
              <Badge tone="info">{t("visits", { count: g.visit_count })}</Badge>
              <Badge tone={g.no_show_count ? "warning" : "neutral"}>{t("noShows", { count: g.no_show_count })}</Badge>
            </div>
          }
        />
        <div className="mb-4">
          <AllergyBand allergies={g.allergies} />
        </div>
        <GuestForm
          key={`${g.id}-${g.first_name}-${g.last_name}-${g.phone}-${g.email}-${g.notes}-${g.allergies.join()}-${g.tags.join()}`}
          guest={g}
          disabled={!canEdit}
          onSaved={() => toast({ tone: "success", title: t("savedToast", { name: g.display_name }) })}
        />
      </Card>

      <GuestDnaCard guestId={g.id} />
      {canLoyalty ? <GuestLoyaltyCard guestId={g.id} guestName={g.display_name} /> : null}

      <Card>
        <CardHeader title={t("visitHistory")} />
        {g.visits.length === 0 ? (
          <p className="text-muted">{t("noVisits")}</p>
        ) : (
          <Table>
            <THead>
              <Tr>
                <Th>{t("visitDate")}</Th>
                <Th>{t("visitLocation")}</Th>
                <Th>{t("visitSource")}</Th>
                <Th numeric>{t("visitCovers")}</Th>
              </Tr>
            </THead>
            <TBody>
              {g.visits.map((visit) => (
                <Tr key={visit.id}>
                  <Td>
                    {format.dateTime(new Date(visit.visited_at), {
                      dateStyle: "medium",
                      timeStyle: "short",
                      timeZone: location.timezone,
                    })}
                  </Td>
                  <Td>{visit.location_name}</Td>
                  <Td>{t.has(`source.${visit.source}`) ? t(`source.${visit.source}`) : visit.source}</Td>
                  <Td numeric>{visit.covers}</Td>
                </Tr>
              ))}
            </TBody>
          </Table>
        )}
      </Card>

      {canPrivacy ? <PrivacyCard guest={g} onDeleted={onDeleted} /> : null}
    </div>
  );
}

/** GST-06: export a guest's data, or anonymize it (financial records keep working). */
function PrivacyCard({ guest, onDeleted }: { guest: GuestDetail; onDeleted: () => void }) {
  const t = useTranslations("fohGuests");
  const tc = useTranslations("common");
  const { location } = useSurface();
  const exporter = useExportGuest(location.id);
  const anonymize = useAnonymizeGuest(location.id);
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [confirmed, setConfirmed] = useState(false);

  return (
    <Card>
      <CardHeader
        title={
          <span className="flex items-center gap-2">
            <ShieldCheckIcon aria-hidden className="size-5" />
            {t("privacy")}
          </span>
        }
        description={t("privacyHelp")}
      />
      <div className="flex flex-col gap-3">
        <FormError
          error={exporter.error}
          fallback={tc("errorGeneric")}
          referenceLabel={(id) => tc("reference", { id })}
        />
        <div className="flex flex-wrap gap-2">
          <Button
            icon={<DownloadSimpleIcon aria-hidden className="size-4" />}
            loading={exporter.isPending}
            onClick={() =>
              exporter.mutate(guest.id, {
                onSuccess: (data) => {
                  downloadJson(`guest-${guest.id}.json`, data);
                  toast({ tone: "success", title: t("exportedToast") });
                },
              })
            }
          >
            {t("exportData")}
          </Button>
          <Button
            variant="danger"
            icon={<UserMinusIcon aria-hidden className="size-4" />}
            onClick={() => {
              anonymize.reset();
              setReason("");
              setConfirmed(false);
              setOpen(true);
            }}
          >
            {t("deleteData")}
          </Button>
        </div>
      </div>
      <Dialog
        open={open}
        onOpenChange={setOpen}
        title={t("deleteTitle", { name: guest.display_name })}
        description={t("deleteBody")}
        closeLabel={tc("close")}
        dismissible={!anonymize.isPending}
        footer={
          <>
            <Button onClick={() => setOpen(false)} disabled={anonymize.isPending}>
              {tc("cancel")}
            </Button>
            <Button
              variant="danger"
              disabled={!confirmed}
              loading={anonymize.isPending}
              onClick={() =>
                anonymize.mutate(
                  { id: guest.id, reason: reason.trim() },
                  {
                    onSuccess: () => {
                      setOpen(false);
                      toast({ tone: "success", title: t("deletedToast") });
                      onDeleted();
                    },
                  },
                )
              }
            >
              {t("deleteConfirm")}
            </Button>
          </>
        }
      >
        <div className="flex flex-col gap-3">
          <FormError
            error={anonymize.error}
            fallback={tc("errorGeneric")}
            referenceLabel={(id) => tc("reference", { id })}
          />
          <Input label={t("deleteReason")} value={reason} onChange={(e) => setReason(e.target.value)} maxLength={200} />
          <CheckboxField label={t("deleteCheck")} checked={confirmed} onChange={setConfirmed} />
        </div>
      </Dialog>
    </Card>
  );
}
