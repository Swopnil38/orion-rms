"use client";

import { PlusIcon, TrashIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { ErrorPanel, QueryState } from "@/components/staff/query-state";
import { useLocationFormat } from "@/components/staff/use-location-format";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { toast } from "@/components/ui/toast";
import { useMyAvailability, useSetAvailability, type AvailabilityRow } from "@/lib/api/staff";
import { useSurface } from "@/lib/surface";

import { fromRows, toRows, validateWeek, type WeekWindows } from "./availability-model";

/** Recurring weekly availability (STF-02). No windows at all means "any time". */
export function AvailabilityEditor() {
  const { location } = useSurface();
  const query = useMyAvailability(location.id);
  return (
    <QueryState query={query} rows={4}>
      {(rows) => <Editor key={JSON.stringify(rows)} rows={rows} />}
    </QueryState>
  );
}

function Editor({ rows }: { rows: AvailabilityRow[] }) {
  const t = useTranslations("staffApp");
  const { location } = useSurface();
  const fmt = useLocationFormat();
  const save = useSetAvailability(location.id);
  const [week, setWeek] = useState<WeekWindows>(() => fromRows(rows));
  const [showErrors, setShowErrors] = useState(false);
  const problems = validateWeek(week);
  const update = (day: number, fn: (windows: WeekWindows[number]) => WeekWindows[number]) =>
    setWeek((w) => w.map((d, i) => (i === day ? fn(d) : d)));

  const submit = () => {
    setShowErrors(true);
    if (problems.size) return;
    save.mutate(toRows(week), { onSuccess: () => toast({ tone: "success", title: t("availabilitySaved") }) });
  };
  const empty = week.every((d) => d.length === 0);

  return (
    <Card className="flex flex-col gap-4 p-4">
      <CardHeader
        title={t("availabilityTitle")}
        description={empty ? t("availabilityAnyTime") : t("availabilityHint")}
        className="mb-0"
      />
      <ul className="flex flex-col gap-4">
        {week.map((windows, day) => (
          <li key={day} className="flex flex-col gap-2 border-b border-border pb-3 last:border-b-0">
            <div className="flex items-center justify-between gap-2">
              <span className="font-semibold">{fmt.weekday(day)}</span>
              <Button
                size="sm"
                variant="ghost"
                icon={<PlusIcon aria-hidden className="size-4" />}
                aria-label={t("addWindowFor", { day: fmt.weekday(day) })}
                onClick={() => update(day, (d) => [...d, { start: "09:00", end: "17:00" }])}
              >
                {t("addWindow")}
              </Button>
            </div>
            {windows.length === 0 ? <span className="text-label text-muted">{t("notAvailable")}</span> : null}
            {windows.map((w, i) => {
              const problem = showErrors ? problems.get(`${day}-${i}`) : undefined;
              return (
                <div key={i} className="flex items-end gap-2">
                  <div className="flex-1">
                    <Input
                      label={t("from")}
                      type="time"
                      value={w.start}
                      onChange={(e) =>
                        update(day, (d) => d.map((x, j) => (j === i ? { ...x, start: e.target.value } : x)))
                      }
                    />
                  </div>
                  <div className="flex-1">
                    <Input
                      label={t("to")}
                      type="time"
                      value={w.end}
                      error={problem ? t(`window_${problem}`) : undefined}
                      onChange={(e) =>
                        update(day, (d) => d.map((x, j) => (j === i ? { ...x, end: e.target.value } : x)))
                      }
                    />
                  </div>
                  <Button
                    variant="ghost"
                    aria-label={t("removeWindow", { day: fmt.weekday(day), start: w.start, end: w.end })}
                    icon={<TrashIcon aria-hidden className="size-5" />}
                    onClick={() => update(day, (d) => d.filter((_, j) => j !== i))}
                  />
                </div>
              );
            })}
          </li>
        ))}
      </ul>
      {save.error ? <ErrorPanel error={save.error} /> : null}
      <Button variant="primary" fullWidth loading={save.isPending} onClick={submit}>
        {t("saveAvailability")}
      </Button>
    </Card>
  );
}
