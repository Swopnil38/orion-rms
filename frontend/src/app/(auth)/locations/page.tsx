"use client";

import { CaretRightIcon, StorefrontIcon } from "@phosphor-icons/react";
import Link from "next/link";
import { useTranslations } from "next-intl";

import { AuthCard } from "@/components/auth/auth-card";
import { EmptyState } from "@/components/ui/empty-state";
import { Spinner } from "@/components/ui/spinner";
import { useRequireSession } from "@/lib/hooks/use-require-session";

export default function LocationsPage() {
  const t = useTranslations("locations");
  const tr = useTranslations("roles");
  const tc = useTranslations("common");
  const { data: session, isPending } = useRequireSession();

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
    </AuthCard>
  );
}
