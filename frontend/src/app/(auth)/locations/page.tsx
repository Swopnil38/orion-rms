"use client";

import { BuildingsIcon, CaretRightIcon, StorefrontIcon } from "@phosphor-icons/react";
import Link from "next/link";
import { useTranslations } from "next-intl";

import { AuthCard } from "@/components/auth/auth-card";
import { Badge } from "@/components/ui/badge";
import { EmptyState } from "@/components/ui/empty-state";
import { Spinner } from "@/components/ui/spinner";
import { organizationsOf } from "@/components/org/org-page";
import { useRequireSession } from "@/lib/hooks/use-require-session";

export default function LocationsPage() {
  const t = useTranslations("locations");
  const tr = useTranslations("roles");
  const tc = useTranslations("common");
  const tf = useTranslations("financeOrg");
  const { data: session, isPending } = useRequireSession();
  // Owners and GMs with numbers access get the all-locations page next to the picker (R2).
  const showOrg = session
    ? organizationsOf(session.locations).length > 0 &&
      (session.locations.length > 1 || session.locations.some((l) => l.permissions.includes("finance.view")))
    : false;

  return (
    <AuthCard title={t("title")} description={t("description")} wide>
      {isPending || !session ? (
        <div className="flex justify-center p-6">
          <Spinner label={tc("loading")} />
        </div>
      ) : session.locations.length === 0 ? (
        <EmptyState icon={<StorefrontIcon className="size-10" />} title={t("title")} body={t("empty")} />
      ) : (
        <ul className="flex flex-col gap-3">
          {session.locations.map(({ location, roles }) => (
            <li key={location.id}>
              <Link
                href={`/m/${location.id}`}
                className="group flex items-center gap-4 rounded-md border border-border bg-surface p-4 shadow-1 transition-colors hover:border-border-strong hover:bg-surface-sunken focus-visible:outline-2 focus-visible:outline-focus"
              >
                <span
                  aria-hidden
                  className="flex size-12 shrink-0 items-center justify-center rounded-md bg-brand text-h3 font-bold text-brand-fg"
                >
                  {location.name.charAt(0).toUpperCase()}
                </span>
                <span className="flex min-w-0 flex-1 flex-col gap-1">
                  <span className="truncate text-h3 font-semibold tracking-tight">{location.name}</span>
                  <span className="truncate text-label text-muted">{location.organization_name}</span>
                  <span className="flex flex-wrap gap-1">
                    {roles.map((r) => (
                      <Badge key={r} tone="neutral">
                        {tr(r)}
                      </Badge>
                    ))}
                  </span>
                </span>
                <CaretRightIcon
                  aria-hidden
                  className="size-5 text-muted transition-transform group-hover:translate-x-1"
                />
              </Link>
            </li>
          ))}
        </ul>
      )}
      {showOrg ? (
        <Link
          href="/org"
          className="mt-4 flex items-center gap-4 rounded-md border border-dashed border-border-strong bg-surface-sunken p-4 hover:bg-surface focus-visible:outline-2 focus-visible:outline-focus"
        >
          <span
            aria-hidden
            className="flex size-12 shrink-0 items-center justify-center rounded-md bg-surface text-muted shadow-1"
          >
            <BuildingsIcon className="size-6" />
          </span>
          <span className="flex flex-1 flex-col">
            <span className="font-semibold">{tf("linkTitle")}</span>
            <span className="text-caption text-muted">{tf("linkBody")}</span>
          </span>
          <CaretRightIcon aria-hidden className="size-5 text-muted" />
        </Link>
      ) : null}
    </AuthCard>
  );
}
