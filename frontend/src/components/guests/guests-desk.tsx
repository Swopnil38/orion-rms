"use client";

import { AddressBookIcon, UserPlusIcon, WarningOctagonIcon } from "@phosphor-icons/react";
import { useFormatter, useTranslations } from "next-intl";
import { useState } from "react";

import { FormError } from "@/components/auth/form-error";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { PageHeader } from "@/components/ui/page-header";
import { Sheet } from "@/components/ui/sheet";
import { Spinner } from "@/components/ui/spinner";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { toast } from "@/components/ui/toast";
import { useGuestSearch } from "@/lib/api/guests";
import { cn } from "@/lib/cn";
import { useCan, useSurface } from "@/lib/surface";

import { GuestForm } from "./guest-form";
import { useDebounced } from "./guest-picker";
import { GuestProfile } from "./guest-profile";

/** GST-01 guest records on the desk: search, profile, visits; GST-06 privacy requests. */
export function GuestsDesk() {
  const t = useTranslations("fohGuests");
  const tc = useTranslations("common");
  const format = useFormatter();
  const { location } = useSurface();
  const canEdit = useCan("guests.edit");
  const [q, setQ] = useState("");
  const query = useDebounced(q);
  const results = useGuestSearch(location.id, query);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);

  return (
    <>
      <PageHeader
        title={t("title")}
        description={t("description")}
        action={
          canEdit ? (
            <Button
              variant="primary"
              icon={<UserPlusIcon aria-hidden className="size-5" />}
              onClick={() => setCreating(true)}
            >
              {t("newGuest")}
            </Button>
          ) : undefined
        }
      />
      <div className="grid gap-6 xl:grid-cols-12">
        <div className="flex flex-col gap-4 xl:col-span-5">
          <Input
            label={t("search")}
            type="search"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder={t("searchPlaceholder")}
            autoComplete="off"
          />
          {results.isPending ? (
            <div className="flex justify-center p-10">
              <Spinner label={tc("loading")} />
            </div>
          ) : results.isError ? (
            <FormError
              error={results.error}
              fallback={tc("errorGeneric")}
              referenceLabel={(id) => tc("reference", { id })}
            />
          ) : results.data.length === 0 ? (
            <EmptyState
              icon={<AddressBookIcon className="size-10" />}
              title={query ? t("noMatches") : t("emptyTitle")}
              body={query ? t("noMatchesBody") : t("emptyBody")}
            />
          ) : (
            <Table aria-busy={results.isFetching || undefined}>
              <caption className="sr-only">{query ? t("resultsFor", { query }) : t("recentGuests")}</caption>
              <THead>
                <Tr>
                  <Th>{t("name")}</Th>
                  <Th numeric>{t("visitsColumn")}</Th>
                  <Th>{t("lastVisit")}</Th>
                </Tr>
              </THead>
              <TBody>
                {results.data.map((guest) => (
                  <Tr key={guest.id} className={cn(selectedId === guest.id && "bg-surface-sunken")}>
                    <Td>
                      <button
                        type="button"
                        aria-current={selectedId === guest.id || undefined}
                        onClick={() => setSelectedId(guest.id)}
                        className="flex w-full flex-col py-2 text-left focus-visible:outline-2 focus-visible:outline-focus"
                      >
                        <span className="flex items-center gap-1 font-medium text-text underline-offset-2 hover:underline">
                          {guest.display_name}
                          {guest.allergies.length ? (
                            <WarningOctagonIcon
                              aria-label={t("hasAllergies")}
                              weight="bold"
                              className="size-4 text-danger"
                            />
                          ) : null}
                        </span>
                        <span className="text-label text-muted">
                          {[guest.phone, guest.email].filter(Boolean).join(" · ")}
                        </span>
                      </button>
                    </Td>
                    <Td numeric>{guest.visit_count}</Td>
                    <Td className="text-muted">
                      {guest.last_visit_at
                        ? format.dateTime(new Date(guest.last_visit_at), {
                            dateStyle: "medium",
                            timeZone: location.timezone,
                          })
                        : t("never")}
                    </Td>
                  </Tr>
                ))}
              </TBody>
            </Table>
          )}
        </div>
        <div className="xl:col-span-7">
          {selectedId ? (
            <GuestProfile key={selectedId} guestId={selectedId} onDeleted={() => setSelectedId(null)} />
          ) : (
            <Card>
              <p className="text-muted">{t("selectGuest")}</p>
            </Card>
          )}
        </div>
      </div>

      <Sheet open={creating} onOpenChange={setCreating} title={t("newGuest")} closeLabel={tc("close")}>
        {creating ? (
          <GuestForm
            onCancel={() => setCreating(false)}
            onSaved={(guest) => {
              setCreating(false);
              setSelectedId(guest.id);
              toast({ tone: "success", title: t("createdToast", { name: guest.display_name }) });
            }}
          />
        ) : null}
      </Sheet>
    </>
  );
}
