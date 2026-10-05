"use client";

import { BuildingsIcon, CaretRightIcon, StorefrontIcon } from "@phosphor-icons/react";
import Link from "next/link";
import { useTranslations } from "next-intl";

import { AuthCard } from "@/components/auth/auth-card";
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
    <AuthCard title={t("title")} description={t("description")}>
      {isPending || !session ? (
        <div className="flex justify-center p-6">
          <Spinner label={tc("loading")} />
        </div>
      ) : session.locations.length === 0 ? (
        <EmptyState icon={<StorefrontIcon className="size-10" />} title={t("title")} body={t("empty")} />
      ) : (
        <ul className="flex flex-col gap-2">
          {session.locations.map(({ location, roles }) => (
            <li key={location.id}>
              <Link
                href={`/m/${location.id}`}
                className="flex items-center gap-3 rounded-md border border-border bg-surface p-4 hover:bg-surface-sunken focus-visible:outline-2 focus-visible:outline-focus"
              >
                <StorefrontIcon aria-hidden className="size-6 text-muted" />
                <span className="flex flex-1 flex-col">
                  <span className="font-semibold">{location.name}</span>
                  <span className="text-caption text-muted">
                    {location.organization_name} · {t("roles", { roles: roles.map((r) => tr(r)).join(", ") })}
                  </span>
                </span>
                <CaretRightIcon aria-hidden className="size-5 text-muted" />
              </Link>
            </li>
          ))}
        </ul>
      )}
      {showOrg ? (
        <Link
          href="/org"
          className="mt-4 flex items-center gap-3 rounded-md border border-border-strong bg-surface p-4 hover:bg-surface-sunken focus-visible:outline-2 focus-visible:outline-focus"
        >
          <BuildingsIcon aria-hidden className="size-6 text-muted" />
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
