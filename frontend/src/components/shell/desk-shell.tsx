"use client";

import {
  AddressBookIcon,
  BellSimpleIcon,
  BankIcon,
  BookOpenTextIcon,
  CalendarCheckIcon,
  CalendarIcon,
  CoinsIcon,
  HeartbeatIcon,
  MegaphoneIcon,
  NotebookIcon,
  ChartBarIcon,
  ChartLineUpIcon,
  ClockIcon,
  GearIcon,
  ListChecksIcon,
  SparkleIcon,
  PackageIcon,
  PlugsConnectedIcon,
  ShieldCheckIcon,
  SquaresFourIcon,
  UsersThreeIcon,
  CaretDoubleLeftIcon,
  CaretDoubleRightIcon,
  DeviceTabletIcon,
  ListIcon,
  MapPinIcon,
  SignOutIcon,
  SunHorizonIcon,
} from "@phosphor-icons/react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useState, type ReactNode } from "react";

import { firstIntegrationTab } from "@/components/integrations/tabs";
import { NotificationBell } from "@/components/notifications/notification-bell";
import { Button } from "@/components/ui/button";
import { Sheet } from "@/components/ui/sheet";
import { Toaster } from "@/components/ui/toast";
import { useLogout, type LocationAccess, type Session } from "@/lib/api/hooks";
import { useAlertSummary } from "@/lib/api/intelligence";
import { cn } from "@/lib/cn";
import { DensityProvider } from "@/lib/density";

import { ThemeToggle } from "./theme-toggle";

interface NavItem {
  href: string;
  label: string;
  icon: typeof ListIcon;
  permission?: string;
  /** For entries gated on several permissions at once: false hides the entry. */
  visible?: boolean;
  /** Count shown beside the label (open alerts). */
  badge?: number;
}

interface NavGroup {
  key: string;
  /** Section label above the group; the first group (Today) has none. */
  label?: string;
  items: NavItem[];
}

function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  return ((parts[0]?.[0] ?? "") + (parts.length > 1 ? (parts[parts.length - 1]?.[0] ?? "") : "")).toUpperCase();
}

/** Desk shell: 248 px brand sidebar (64 px rail when collapsed), 56 px top bar (§3.2). */
export function DeskShell({
  session,
  access,
  children,
}: {
  session: Session;
  access: LocationAccess;
  children: ReactNode;
}) {
  const t = useTranslations("nav");
  const tc = useTranslations("common");
  const th = useTranslations("houseAccounts");
  const ti = useTranslations("integrations");
  const pathname = usePathname();
  const router = useRouter();
  const logout = useLogout();
  const [collapsed, setCollapsed] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const base = `/m/${access.location.id}`;
  const canAlerts = access.permissions.includes("alerts.view");
  const alertCount = useAlertSummary(access.location.id, canAlerts).data?.open ?? 0;

  const allowed = (item: NavItem) =>
    item.visible !== false && (!item.permission || access.permissions.includes(item.permission));
  const groups: NavGroup[] = (
    [
      { key: "home", items: [{ href: base, label: t("today"), icon: SunHorizonIcon }] },
      {
        key: "insights",
        label: t("groupInsights"),
        items: [
          { href: `${base}/reports`, label: t("reports"), icon: ChartBarIcon, permission: "reports.view" },
          {
            href: `${base}/alerts`,
            label: t("alerts"),
            icon: BellSimpleIcon,
            permission: "alerts.view",
            badge: alertCount,
          },
          { href: `${base}/forecast`, label: t("forecast"), icon: ChartLineUpIcon, permission: "forecast.view" },
          { href: `${base}/vault`, label: t("vault"), icon: ShieldCheckIcon, permission: "reports.view" },
          { href: `${base}/pulse`, label: t("pulse"), icon: HeartbeatIcon, permission: "alerts.view" },
          { href: `${base}/assistant`, label: t("assistant"), icon: SparkleIcon, permission: "assistant.use" },
        ],
      },
      {
        key: "service",
        label: t("groupService"),
        items: [
          { href: `${base}/menu`, label: t("menu"), icon: BookOpenTextIcon, permission: "menu.view" },
          { href: `${base}/floor`, label: t("floor"), icon: SquaresFourIcon, permission: "floor.edit_plan" },
          {
            href: `${base}/reservations`,
            label: t("reservations"),
            icon: CalendarCheckIcon,
            permission: "floor.manage_reservations",
          },
          { href: `${base}/inventory`, label: t("inventory"), icon: PackageIcon, permission: "inventory.view" },
        ],
      },
      {
        key: "people",
        label: t("groupPeople"),
        items: [
          { href: `${base}/schedule`, label: t("schedule"), icon: CalendarIcon, permission: "staff.schedule" },
          { href: `${base}/team`, label: t("team"), icon: UsersThreeIcon, permission: "staff.view" },
          { href: `${base}/timesheets`, label: t("timesheets"), icon: ClockIcon, permission: "staff.approve_time" },
        ],
      },
      {
        key: "guests",
        label: t("groupGuests"),
        items: [
          { href: `${base}/guests`, label: t("guests"), icon: AddressBookIcon, permission: "guests.view" },
          { href: `${base}/loyalty`, label: t("loyalty"), icon: CoinsIcon, permission: "loyalty.view" },
          { href: `${base}/campaigns`, label: t("campaigns"), icon: MegaphoneIcon, permission: "campaigns.view" },
        ],
      },
      {
        key: "money",
        label: t("groupMoney"),
        items: [
          {
            href: `${base}/accounting`,
            label: t("accounting"),
            icon: NotebookIcon,
            permission: "accounting.view",
          },
          {
            href: `${base}/accounts`,
            label: th("navLabel"),
            icon: BankIcon,
            permission: "payments.house_accounts",
          },
          {
            href: `${base}/integrations`,
            label: ti("navLabel"),
            icon: PlugsConnectedIcon,
            visible: firstIntegrationTab(access.permissions) !== null,
          },
        ],
      },
      {
        key: "admin",
        label: t("groupAdmin"),
        items: [
          { href: `${base}/settings`, label: t("settings"), icon: GearIcon, permission: "orders.manage_settings" },
          { href: `${base}/audit`, label: t("audit"), icon: ListChecksIcon, permission: "audit.view" },
          { href: `${base}/devices`, label: t("devices"), icon: DeviceTabletIcon, permission: "devices.manage" },
          { href: `${base}/security`, label: t("security"), icon: ShieldCheckIcon },
        ],
      },
    ] satisfies NavGroup[]
  )
    .map((group) => ({ ...group, items: group.items.filter(allowed) }))
    .filter((group) => group.items.length > 0);

  const nav = (showLabels: boolean) => (
    <nav aria-label={t("mainNavigation")} className="flex min-h-0 flex-1 flex-col gap-1 overflow-y-auto px-3">
      {groups.map((group, index) => (
        <div
          key={group.key}
          role="group"
          aria-label={group.label}
          className={cn("flex flex-col gap-0.5", index > 0 && "mt-3")}
        >
          {group.label ? (
            showLabels ? (
              <p
                aria-hidden
                className="px-3 pb-1 text-caption font-semibold tracking-wider text-sidebar-muted uppercase"
              >
                {group.label}
              </p>
            ) : (
              <span aria-hidden className="mx-3 mb-1 h-px bg-sidebar-fg/10" />
            )
          ) : null}
          {group.items.map(({ href, label, icon: Icon, badge }) => {
            const active = href === base ? pathname === href : pathname.startsWith(href);
            return (
              <Link
                key={href}
                href={href}
                aria-current={active ? "page" : undefined}
                title={showLabels ? undefined : label}
                onClick={() => setDrawerOpen(false)}
                className={cn(
                  "relative flex h-10 items-center gap-3 rounded-sm px-3 text-body font-medium text-sidebar-fg/80",
                  "transition-colors duration-(--motion-fast) hover:bg-sidebar-active hover:text-sidebar-fg",
                  "focus-visible:outline-2 focus-visible:outline-focus",
                  active &&
                    "bg-sidebar-active text-sidebar-fg before:absolute before:inset-y-2 before:-left-3 before:w-1 before:rounded-r-full before:bg-primary",
                )}
              >
                <Icon aria-hidden weight={active ? "fill" : "regular"} className="size-5 shrink-0" />
                {showLabels ? <span>{label}</span> : <span className="sr-only">{label}</span>}
                {badge && showLabels ? (
                  <span
                    className="tabular ml-auto rounded-full bg-primary px-2 text-caption font-semibold text-primary-fg"
                    aria-label={t("openAlerts", { count: badge })}
                  >
                    {badge}
                  </span>
                ) : null}
              </Link>
            );
          })}
        </div>
      ))}
    </nav>
  );

  const signOut = () =>
    logout.mutate(undefined, {
      onSuccess: () => router.replace("/login"),
    });

  return (
    <DensityProvider value="desk">
      <div className="flex min-h-dvh">
        <aside
          className={cn(
            "sticky top-0 hidden h-dvh shrink-0 flex-col gap-4 border-r border-sidebar-fg/5 bg-sidebar py-4 lg:flex",
            collapsed ? "w-16" : "w-62",
          )}
        >
          <div className={cn("flex h-10 items-center px-5", collapsed && "justify-center px-0")}>
            <span className="flex items-center gap-2 text-h3 font-bold tracking-wide text-sidebar-fg">
              <span
                aria-hidden
                className="flex size-8 items-center justify-center rounded-sm bg-primary text-primary-fg"
              >
                O
              </span>
              {collapsed ? null : tc("appName")}
            </span>
          </div>
          {nav(!collapsed)}
          <div className="mt-auto flex flex-col gap-2 px-3">
            {!collapsed ? <ThemeToggle inverted /> : null}
            <button
              type="button"
              onClick={() => setCollapsed((c) => !c)}
              aria-label={collapsed ? t("expand") : t("collapse")}
              className="flex h-10 items-center justify-center rounded-sm text-sidebar-fg/80 hover:bg-sidebar-active hover:text-sidebar-fg focus-visible:outline-2 focus-visible:outline-focus"
            >
              {collapsed ? (
                <CaretDoubleRightIcon aria-hidden className="size-5" />
              ) : (
                <CaretDoubleLeftIcon aria-hidden className="size-5" />
              )}
            </button>
          </div>
        </aside>

        <div className="flex min-w-0 flex-1 flex-col">
          <header className="sticky top-0 z-10 flex h-14 items-center gap-3 border-b border-border bg-surface/85 px-4 backdrop-blur md:px-8">
            <button
              type="button"
              className="flex size-10 items-center justify-center rounded-sm hover:bg-surface-sunken lg:hidden"
              aria-label={t("openMenu")}
              onClick={() => setDrawerOpen(true)}
            >
              <ListIcon aria-hidden className="size-6" />
            </button>
            <Link
              href="/locations"
              className="flex items-center gap-2 rounded-sm px-2 py-1 text-body font-semibold hover:bg-surface-sunken"
              title={t("switchLocation")}
            >
              <MapPinIcon aria-hidden className="size-5 text-muted" />
              {access.location.name}
            </Link>
            <div className="ml-auto flex items-center gap-3">
              <NotificationBell />
              <span className="hidden items-center gap-2 text-label font-medium sm:flex">
                <span
                  aria-hidden
                  className="flex size-8 items-center justify-center rounded-full bg-brand text-caption font-semibold text-brand-fg"
                >
                  {initials(session.user.full_name)}
                </span>
                <span className="text-muted">{session.user.full_name}</span>
              </span>
              <Button
                variant="ghost"
                size="sm"
                icon={<SignOutIcon aria-hidden className="size-4" />}
                onClick={signOut}
                loading={logout.isPending}
              >
                {tc("signOut")}
              </Button>
            </div>
          </header>
          <main className="mx-auto w-full max-w-360 flex-1 p-4 md:p-8">{children}</main>
        </div>
      </div>

      <Sheet open={drawerOpen} onOpenChange={setDrawerOpen} title={tc("appName")} closeLabel={tc("close")}>
        <div className="-m-4 flex h-full flex-col gap-4 bg-sidebar py-4">
          {nav(true)}
          <div className="px-4">
            <ThemeToggle inverted />
          </div>
        </div>
      </Sheet>
      <Toaster closeLabel={tc("close")} />
    </DensityProvider>
  );
}
