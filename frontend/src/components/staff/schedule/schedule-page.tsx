"use client";

import {
  CalendarCheckIcon,
  CopyIcon,
  CurrencyCircleDollarIcon,
  ListPlusIcon,
  PaperPlaneTiltIcon,
  StackIcon,
  WarningIcon,
} from "@phosphor-icons/react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";

import { AlertsFeed } from "@/components/intelligence/alerts-feed";
import { ConfirmDialog } from "@/components/staff/confirm-dialog";
import { WeekPicker } from "@/components/staff/date-pickers";
import { ErrorPanel, QueryState } from "@/components/staff/query-state";
import { SectionTabs } from "@/components/staff/section-tabs";
import { addDays, daysBetween, mondayOf, toZoned } from "@/components/staff/time";
import { useBusinessDay, useLocationFormat } from "@/components/staff/use-location-format";
import { buildWeekGrid } from "@/components/staff/week-grid-layout";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { MoneyText } from "@/components/ui/money";
import { PageHeader } from "@/components/ui/page-header";
import { toast } from "@/components/ui/toast";
import { ApiError } from "@/lib/api/client";
import {
  useApplyTemplates,
  useCopyWeek,
  useEmployees,
  useLaborSettings,
  usePublishWeek,
  useSaveShift,
  useSchedule,
  type Employee,
  type LaborSettings,
  type Shift,
  type Week,
} from "@/lib/api/staff";
import { useAlerts } from "@/lib/api/intelligence";
import { useCan, useSurface } from "@/lib/surface";

import { moveByDays } from "../week-grid-layout";
import { ConflictList } from "./conflicts";
import { ForecastDialog } from "./forecast-dialog";
import { RequestsPanel, useOpenRequestCount } from "./requests-panel";
import { ShiftSheet, type ShiftDraft } from "./shift-sheet";
import { TemplatesSheet } from "./templates-sheet";
import { WeekGrid } from "./week-grid";

type Tab = "week" | "requests" | "suggestions";

/** Schedule builder (STF-03, J-08) with time-off and pickup approvals (STF-02, STF-04). */
export function SchedulePage() {
  const t = useTranslations("staffSchedule");
  const ti = useTranslations("intelligenceSchedule");
  const { location } = useSurface();
  const canAlerts = useCan("alerts.view");
  const suggestions = useAlerts(location.id, { status: "open", domain: "vanguard" }, canAlerts);
  const suggestionCount = suggestions.data?.pages[0]?.results.length ?? 0;
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const { thisWeek } = useBusinessDay();
  const requested = params.get("week");
  const week = requested ? mondayOf(requested) : thisWeek;
  const rawTab = params.get("tab");
  const tab: Tab = rawTab === "requests" ? "requests" : rawTab === "suggestions" && canAlerts ? "suggestions" : "week";
  const openRequests = useOpenRequestCount();
  const setParam = (key: string, value: string) => {
    const q = new URLSearchParams(params.toString());
    q.set(key, value);
    router.replace(`${pathname}?${q.toString()}`, { scroll: false });
  };
  return (
    <>
      <PageHeader title={t("title")} description={t("description")} />
      <SectionTabs
        label={t("tabs")}
        active={tab}
        onChange={(key) => setParam("tab", key)}
        tabs={[
          { key: "week", label: t("tabWeek") },
          { key: "requests", label: openRequests ? t("tabRequestsCount", { count: openRequests }) : t("tabRequests") },
          ...(canAlerts
            ? [
                {
                  key: "suggestions" as const,
                  label: suggestionCount ? ti("tabSuggestionsCount", { count: suggestionCount }) : ti("tabSuggestions"),
                },
              ]
            : []),
        ]}
      >
        {tab === "week" ? (
          <WeekView week={week} thisWeek={thisWeek} onWeekChange={(w) => setParam("week", w)} />
        ) : tab === "suggestions" ? (
          <AlertsFeed fixedDomain="vanguard" emptyTitle={ti("emptyTitle")} emptyBody={ti("emptyBody")} />
        ) : (
          <RequestsPanel />
        )}
      </SectionTabs>
    </>
  );
}

function WeekView({
  week,
  thisWeek,
  onWeekChange,
}: {
  week: string;
  thisWeek: string;
  onWeekChange: (w: string) => void;
}) {
  const { location } = useSurface();
  const schedule = useSchedule(location.id, week);
  const employees = useEmployees(location.id);
  const settings = useLaborSettings(location.id);
  return (
    <div className="flex flex-col gap-4">
      <QueryState query={employees} rows={8}>
        {(people) => (
          <QueryState query={schedule} rows={8}>
            {(data) => (
              <WeekBody
                week={data}
                people={people}
                settings={settings.data}
                thisWeek={thisWeek}
                onWeekChange={onWeekChange}
                refreshing={schedule.isFetching}
              />
            )}
          </QueryState>
        )}
      </QueryState>
    </div>
  );
}

function WeekBody({
  week,
  people,
  settings,
  thisWeek,
  onWeekChange,
  refreshing,
}: {
  week: Week;
  people: Employee[];
  settings: LaborSettings | undefined;
  thisWeek: string;
  onWeekChange: (w: string) => void;
  refreshing: boolean;
}) {
  const t = useTranslations("staffSchedule");
  const fmt = useLocationFormat();
  const { location } = useSurface();
  const weekStart = week.week_start;
  const grid = useMemo(
    () =>
      buildWeekGrid({
        weekStart,
        shifts: week.shifts,
        people: people
          .filter((p) => p.roles.some((r) => r !== "owner"))
          .map((p) => ({ user_id: p.user_id, name: p.name, roles: p.roles })),
        timeZone: fmt.timeZone,
      }),
    [weekStart, week.shifts, people, fmt.timeZone],
  );
  const [draft, setDraft] = useState<ShiftDraft | null>(null);
  const [templatesOpen, setTemplatesOpen] = useState(false);
  const [forecastOpen, setForecastOpen] = useState(false);
  const [confirm, setConfirm] = useState<"publish" | "copy" | "templates" | null>(null);
  const publish = usePublishWeek(location.id);
  const copy = useCopyWeek(location.id);
  const apply = useApplyTemplates(location.id);
  const move = useSaveShift(location.id);
  const lastWeek = addDays(weekStart, -7);
  const published = week.published_at !== null;
  const drafts = grid.draftCount;
  const conflicted = week.shifts.filter((s) => s.conflicts.length > 0);

  const onMove = (shiftId: string, userId: number | null, date: string) => {
    const shift = week.shifts.find((s) => s.id === shiftId);
    if (!shift) return;
    const days = daysBetween(toZoned(shift.starts_at, fmt.timeZone).date, date);
    if (days === 0 && (shift.user_id ?? null) === userId) return;
    move.mutate(
      {
        id: shift.id,
        body: {
          ...moveByDays(shift, days, fmt.timeZone),
          user_id: userId,
          role: shift.role,
          break_minutes: shift.break_minutes,
          notes: shift.notes,
        },
      },
      {
        onSuccess: () => toast({ tone: "success", title: t("shiftMoved") }),
        onError: (error) =>
          toast({
            tone: "error",
            title: t("moveFailed"),
            description:
              error instanceof ApiError ? (Object.values(error.fields).flat()[0] ?? error.message) : undefined,
          }),
      },
    );
  };

  const confirmAction = () => {
    const done = (title: string) => () => {
      setConfirm(null);
      toast({ tone: "success", title });
    };
    if (confirm === "publish") publish.mutate(weekStart, { onSuccess: done(t("published")) });
    if (confirm === "copy") copy.mutate({ from_week: lastWeek, to_week: weekStart }, { onSuccess: done(t("copied")) });
    if (confirm === "templates") apply.mutate(weekStart, { onSuccess: done(t("templatesApplied")) });
  };
  const confirmMutation = confirm === "publish" ? publish : confirm === "copy" ? copy : apply;

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <WeekPicker week={weekStart} onChange={onWeekChange} thisWeek={thisWeek} />
        <div className="flex flex-wrap gap-2">
          <Button size="sm" icon={<CopyIcon aria-hidden className="size-4" />} onClick={() => setConfirm("copy")}>
            {t("copyLastWeek")}
          </Button>
          <Button
            size="sm"
            icon={<ListPlusIcon aria-hidden className="size-4" />}
            onClick={() => setConfirm("templates")}
          >
            {t("applyTemplates")}
          </Button>
          <Button size="sm" icon={<StackIcon aria-hidden className="size-4" />} onClick={() => setTemplatesOpen(true)}>
            {t("manageTemplates")}
          </Button>
          <Button
            variant="primary"
            icon={<PaperPlaneTiltIcon aria-hidden className="size-4" />}
            disabled={published && drafts === 0}
            onClick={() => setConfirm("publish")}
          >
            {published && drafts > 0 ? t("publishChanges", { count: drafts }) : t("publish")}
          </Button>
        </div>
      </div>

      <section aria-label={t("summaryLabel")} className="grid grid-cols-2 gap-4 md:grid-cols-3 xl:grid-cols-6">
        <Card className="flex flex-col gap-1 p-5">
          <span className="text-label font-medium text-muted">{t("status")}</span>
          {published ? (
            <Badge
              tone="success"
              className="h-auto self-start py-1 whitespace-normal"
              icon={<CalendarCheckIcon aria-hidden className="size-3.5" />}
            >
              {t("publishedAt", { when: fmt.dateTime(week.published_at!) })}
            </Badge>
          ) : (
            <Badge tone="neutral">{t("notPublished")}</Badge>
          )}
          {published && drafts > 0 ? (
            <span className="text-caption text-warning">{t("unpublishedChanges", { count: drafts })}</span>
          ) : null}
        </Card>
        <Card className="flex flex-col gap-1 p-5">
          <span className="text-label font-medium text-muted">{t("scheduledHours")}</span>
          <span className="tabular text-h2 font-semibold tracking-tight">{fmt.hours(week.scheduled_minutes)}</span>
        </Card>
        <Card className="flex flex-col gap-1 p-5">
          <span className="text-label font-medium text-muted">{t("laborCost")}</span>
          <MoneyText className="text-h2 font-semibold tracking-tight" value={week.labor_cost} />
        </Card>
        <Card className="flex flex-col gap-1 p-5">
          <span className="text-label font-medium text-muted">{t("forecast")}</span>
          <span className="flex items-center gap-2">
            {week.forecast_sales && week.forecast_sales.amount > 0 ? (
              <MoneyText className="text-h2 font-semibold tracking-tight" value={week.forecast_sales} />
            ) : (
              <span className="text-body text-muted">{t("noForecast")}</span>
            )}
          </span>
          <Button
            size="sm"
            variant="ghost"
            className="self-start px-0"
            icon={<CurrencyCircleDollarIcon aria-hidden className="size-4" />}
            onClick={() => setForecastOpen(true)}
          >
            {t("setForecast")}
          </Button>
        </Card>
        <Card className="flex flex-col gap-1 p-5">
          <span className="text-label font-medium text-muted">{t("laborPercent")}</span>
          <span className="tabular text-h2 font-semibold tracking-tight">{fmt.percentBp(week.labor_percent_bp)}</span>
          {week.labor_percent_bp === null ? (
            <span className="text-label font-medium text-muted">{t("laborPercentNeedsForecast")}</span>
          ) : null}
        </Card>
        <Card className="flex flex-col gap-1 p-5">
          <span className="text-label font-medium text-muted">{t("conflicts")}</span>
          <span
            className={
              grid.conflictCount
                ? "flex items-center gap-1 text-h2 font-semibold tracking-tight text-warning"
                : "text-h2 font-semibold tracking-tight"
            }
          >
            {grid.conflictCount ? <WarningIcon aria-hidden weight="bold" className="size-5" /> : null}
            {grid.conflictCount}
          </span>
        </Card>
      </section>

      {refreshing ? (
        <span className="sr-only" role="status">
          {t("updating")}
        </span>
      ) : null}
      {move.isPending ? (
        <span className="sr-only" role="status">
          {t("moving")}
        </span>
      ) : null}

      <p className="text-caption text-muted">{t("gridHelp")}</p>
      <WeekGrid
        grid={grid}
        weekStart={weekStart}
        settings={settings}
        editable
        onAdd={(userId, date) => setDraft({ userId, date })}
        onEdit={(shift: Shift) =>
          setDraft({ shift, userId: shift.user_id ?? null, date: toZoned(shift.starts_at, fmt.timeZone).date })
        }
        onMove={onMove}
      />

      {conflicted.length > 0 ? (
        <Card className="p-4 md:p-6">
          <h2 className="mb-3 text-h3 font-semibold">{t("conflictsTitle")}</h2>
          <ul className="flex flex-col gap-4">
            {conflicted.map((s) => (
              <li key={s.id} className="flex flex-col gap-2">
                <button
                  type="button"
                  className="self-start text-body font-semibold underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-focus"
                  onClick={() =>
                    setDraft({ shift: s, userId: s.user_id ?? null, date: toZoned(s.starts_at, fmt.timeZone).date })
                  }
                >
                  {t("conflictShift", {
                    name: s.user_name || t("openShift"),
                    day: fmt.dayShort(toZoned(s.starts_at, fmt.timeZone).date),
                    time: fmt.timeRange(s.starts_at, s.ends_at),
                  })}
                </button>
                <ConflictList codes={s.conflicts} settings={settings} />
              </li>
            ))}
          </ul>
        </Card>
      ) : null}

      <ShiftSheet
        draft={draft}
        onClose={() => setDraft(null)}
        weekStart={weekStart}
        employees={people}
        settings={settings}
      />
      <TemplatesSheet open={templatesOpen} onOpenChange={setTemplatesOpen} />
      <ForecastDialog
        open={forecastOpen}
        onOpenChange={setForecastOpen}
        week={weekStart}
        current={week.forecast_sales}
      />
      <ConfirmDialog
        open={confirm !== null}
        onOpenChange={(open) => {
          if (!open) {
            setConfirm(null);
            confirmMutation.reset();
          }
        }}
        title={
          confirm === "publish"
            ? t("publishTitle", { week: fmt.date(weekStart) })
            : confirm === "copy"
              ? t("copyTitle", { from: fmt.date(lastWeek), to: fmt.date(weekStart) })
              : t("applyTitle", { week: fmt.date(weekStart) })
        }
        body={
          confirm === "publish"
            ? t("publishBody", {
                people: new Set(week.shifts.filter((s) => s.status === "draft" && s.user_id).map((s) => s.user_id))
                  .size,
              })
            : confirm === "copy"
              ? t("copyBody", { count: week.shifts.length })
              : t("applyBody")
        }
        confirmLabel={
          confirm === "publish" ? t("publish") : confirm === "copy" ? t("copyLastWeek") : t("applyTemplates")
        }
        pending={confirmMutation.isPending}
        error={confirmMutation.error}
        onConfirm={confirmAction}
      >
        {confirm === "publish" && grid.conflictCount > 0 ? (
          <p className="flex items-center gap-2 rounded-sm bg-warning-bg p-3 text-label text-warning">
            <WarningIcon aria-hidden weight="bold" className="size-4 shrink-0" />
            {t("publishWithConflicts", { count: grid.conflictCount })}
          </p>
        ) : null}
      </ConfirmDialog>
      {move.error && !(move.error instanceof ApiError) ? <ErrorPanel error={move.error} /> : null}
    </div>
  );
}
