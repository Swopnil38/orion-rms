"use client";

import { CertificateIcon, UsersThreeIcon, WarningIcon } from "@phosphor-icons/react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { QueryState } from "@/components/staff/query-state";
import { useRoleLabel } from "@/components/staff/roles";
import { SectionTabs } from "@/components/staff/section-tabs";
import { useBusinessDay } from "@/components/staff/use-location-format";
import { AvatarInitials } from "@/components/ui/avatar-initials";
import { Badge } from "@/components/ui/badge";
import { EmptyState } from "@/components/ui/empty-state";
import { PageHeader } from "@/components/ui/page-header";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { useEmployees, type Employee } from "@/lib/api/staff";
import { useSurface } from "@/lib/surface";

import { certState } from "./cert-state";
import { EmployeeSheet } from "./employee-sheet";
import { LaborSettingsForm } from "./labor-settings-form";

/** Team (STF-01): people, profiles, wages, certifications, documents and labor rules. */
export function TeamPage() {
  const t = useTranslations("staffTeam");
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const tab = params.get("tab") === "settings" ? "settings" : "people";
  return (
    <>
      <PageHeader title={t("title")} description={t("description")} />
      <SectionTabs
        label={t("tabs")}
        active={tab}
        onChange={(key) => router.replace(`${pathname}?tab=${key}`, { scroll: false })}
        tabs={[
          { key: "people", label: t("tabPeople") },
          { key: "settings", label: t("tabSettings") },
        ]}
      >
        {tab === "people" ? <People /> : <LaborSettingsForm />}
      </SectionTabs>
    </>
  );
}

function People() {
  const t = useTranslations("staffTeam");
  const { location } = useSurface();
  const query = useEmployees(location.id);
  const { today } = useBusinessDay();
  const roleLabel = useRoleLabel();
  const [selected, setSelected] = useState<number | null>(null);
  const selectedEmployee = query.data?.find((e) => e.user_id === selected) ?? null;
  return (
    <>
      <QueryState query={query} rows={8}>
        {(people) =>
          people.length === 0 ? (
            <EmptyState icon={<UsersThreeIcon className="size-10" />} title={t("emptyTitle")} body={t("emptyBody")} />
          ) : (
            <Table>
              <caption className="sr-only">{t("tableCaption")}</caption>
              <THead>
                <Tr>
                  <Th>{t("name")}</Th>
                  <Th className="hidden md:table-cell">{t("email")}</Th>
                  <Th>{t("roles")}</Th>
                  <Th>{t("certifications")}</Th>
                </Tr>
              </THead>
              <TBody>
                {[...people]
                  .sort((a, b) => a.name.localeCompare(b.name))
                  .map((person) => (
                    <Tr key={person.user_id}>
                      <Td>
                        <span className="flex items-center gap-3 py-2">
                          <AvatarInitials name={person.name} />
                          <button
                            type="button"
                            onClick={() => setSelected(person.user_id)}
                            className="text-left font-semibold text-text underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-focus"
                          >
                            {person.name}
                          </button>
                        </span>
                      </Td>
                      <Td className="hidden text-muted md:table-cell">{person.email}</Td>
                      <Td>
                        <span className="flex flex-wrap gap-1">
                          {person.roles.map((r) => (
                            <Badge key={r}>{roleLabel(r)}</Badge>
                          ))}
                        </span>
                      </Td>
                      <Td>
                        <CertSummary person={person} today={today} />
                      </Td>
                    </Tr>
                  ))}
              </TBody>
            </Table>
          )
        }
      </QueryState>
      <EmployeeSheet employee={selectedEmployee} onClose={() => setSelected(null)} />
    </>
  );
}

function CertSummary({ person, today }: { person: Employee; today: string }) {
  const t = useTranslations("staffTeam");
  if (person.certifications.length === 0) return <span className="text-muted">—</span>;
  const states = person.certifications.map((c) => certState(c, today));
  const expired = states.filter((s) => s === "expired").length;
  const expiring = states.filter((s) => s === "expiring").length;
  if (expired)
    return (
      <Badge tone="danger" icon={<WarningIcon aria-hidden weight="bold" className="size-3.5" />}>
        {t("certsExpired", { count: expired })}
      </Badge>
    );
  if (expiring)
    return (
      <Badge tone="warning" icon={<WarningIcon aria-hidden weight="bold" className="size-3.5" />}>
        {t("certsExpiring", { count: expiring })}
      </Badge>
    );
  return (
    <Badge tone="success" icon={<CertificateIcon aria-hidden className="size-3.5" />}>
      {t("certsValid", { count: person.certifications.length })}
    </Badge>
  );
}
