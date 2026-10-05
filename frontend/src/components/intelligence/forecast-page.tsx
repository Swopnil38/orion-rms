"use client";

import { CaretLeftIcon, CaretRightIcon, ChartLineUpIcon, CookingPotIcon } from "@phosphor-icons/react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useTranslations } from "next-intl";

import { addDays } from "@/components/staff/time";
import { SectionTabs } from "@/components/staff/section-tabs";
import { useBusinessDay, useLocationFormat } from "@/components/staff/use-location-format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { MoneyText } from "@/components/ui/money";
import { PageHeader } from "@/components/ui/page-header";
import { QueryState } from "@/components/ui/query-state";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { usePrepTasks } from "@/lib/api/inventory";
import { useForecast, type Forecast } from "@/lib/api/intelligence";
import { useCan, useSurface } from "@/lib/surface";

import { ForecastBandChart } from "./forecast-band-chart";
import { AlertsFeed } from "./alerts-feed";
import { factorText, parseDrivers } from "./logic";

type Tab = "forecast" | "orders" | "prep";

/** AI-ATLAS: the demand forecast, suggested purchase orders and the generated prep list. */
export function ForecastPage() {
  const t = useTranslations("intelligenceForecast");
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const { today } = useBusinessDay();
  const canAlerts = useCan("alerts.view");
  const canPrep = useCan("inventory.prep");
  const raw = params.get("tab");
  const tab: Tab = raw === "orders" && canAlerts ? "orders" : raw === "prep" && canPrep ? "prep" : "forecast";
  const day = params.get("day") ?? today;
  const set = (next: Record<string, string>) => {
    const query = new URLSearchParams(params.toString());
    for (const [k, v] of Object.entries(next)) query.set(k, v);
    router.replace(`${pathname}?${query.toString()}`, { scroll: false });
  };
  const tabs: { key: Tab; label: string }[] = [{ key: "forecast", label: t("tabForecast") }];
  if (canAlerts) tabs.push({ key: "orders", label: t("tabOrders") });
  if (canPrep) tabs.push({ key: "prep", label: t("tabPrep") });
  return (
    <>
      <PageHeader title={t("title")} description={t("description")} />
      <SectionTabs label={t("tabs")} active={tab} onChange={(key) => set({ tab: key })} tabs={tabs}>
        {tab === "forecast" ? (
          <ForecastDay day={day} onDayChange={(d) => set({ day: d })} today={today} />
        ) : tab === "orders" ? (
          <AlertsFeed fixedDomain="atlas" emptyTitle={t("ordersEmptyTitle")} emptyBody={t("ordersEmptyBody")} />
        ) : (
          <PrepList day={day} onDayChange={(d) => set({ day: d })} today={today} />
        )}
      </SectionTabs>
    </>
  );
}

function DayNav({ day, today, onChange }: { day: string; today: string; onChange: (day: string) => void }) {
  const t = useTranslations("intelligenceForecast");
  return (
    <div className="flex flex-wrap items-center gap-2" role="group" aria-label={t("dayLabel")}>
      <Button
        size="sm"
        aria-label={t("previousDay")}
        icon={<CaretLeftIcon aria-hidden className="size-4" />}
        onClick={() => onChange(addDays(day, -1))}
      />
      <label className="flex items-center gap-2 text-label font-medium">
        <span className="sr-only">{t("dayLabel")}</span>
        <input
          type="date"
          value={day}
          onChange={(e) => e.target.value && onChange(e.target.value)}
          className="h-8 rounded-sm border border-border-strong bg-surface px-2 text-body text-text focus-visible:outline-2 focus-visible:outline-focus"
        />
      </label>
      <Button
        size="sm"
        aria-label={t("nextDay")}
        icon={<CaretRightIcon aria-hidden className="size-4" />}
        onClick={() => onChange(addDays(day, 1))}
      />
      {day !== today ? (
        <Button size="sm" variant="ghost" onClick={() => onChange(today)}>
          {t("today")}
        </Button>
      ) : null}
    </div>
  );
}

/** Whole numbers for counts; forecasts are decimals on the wire. */
const whole = (text: string) => Math.round(Number(text));

function ForecastDay({ day, today, onDayChange }: { day: string; today: string; onDayChange: (day: string) => void }) {
  const { location } = useSurface();
  const query = useForecast(location.id, day);
  return (
    <div className="flex flex-col gap-6">
      <DayNav day={day} today={today} onChange={onDayChange} />
      <QueryState query={query}>{(forecast) => <ForecastBody forecast={forecast} day={day} />}</QueryState>
    </div>
  );
}

function ForecastBody({ forecast, day }: { forecast: Forecast; day: string }) {
  const t = useTranslations("intelligenceForecast");
  const fmt = useLocationFormat();
  if (!forecast.covers) {
    return (
      <EmptyState
        icon={<ChartLineUpIcon className="size-10" />}
        title={t("noForecastTitle")}
        body={t("noForecastBody", { day: fmt.dayLong(day) })}
      />
    );
  }
  const drivers = parseDrivers(forecast.inputs);
  const holiday = drivers ? factorText(drivers.holidayFactor) : null;
  const weather = drivers ? factorText(drivers.weatherFactor) : null;
  return (
    <div className="flex flex-col gap-6">
      <section aria-label={t("summary")} className="grid grid-cols-1 gap-6 sm:grid-cols-3">
        <Card className="flex flex-col gap-1">
          <span className="text-label font-medium text-muted">{t("expectedCovers")}</span>
          <span className="tabular text-display font-semibold tracking-tight">{whole(forecast.covers.value)}</span>
          <span className="tabular text-label text-muted">
            {t("range", { lower: whole(forecast.covers.lower), upper: whole(forecast.covers.upper) })}
          </span>
        </Card>
        {forecast.sales ? (
          <Card className="flex flex-col gap-1">
            <span className="text-label font-medium text-muted">{t("expectedSales")}</span>
            <MoneyText className="text-display font-semibold tracking-tight" value={forecast.sales.value} />
            <span className="text-label text-muted">
              <MoneyText value={forecast.sales.lower} /> – <MoneyText value={forecast.sales.upper} />
            </span>
          </Card>
        ) : null}
        <Card className="flex flex-col gap-1">
          <span className="text-label font-medium text-muted">{t("modelLabel")}</span>
          <span className="text-h3 font-semibold tracking-tight">{forecast.model_version}</span>
          <span className="text-label text-muted">
            {forecast.generated_at ? t("generatedAt", { when: fmt.dateTime(forecast.generated_at) }) : null}
          </span>
        </Card>
      </section>

      <Card>
        <CardHeader title={t("byHourTitle")} description={t("byHourHelp")} />
        {forecast.covers_by_hour.length === 0 ? (
          <p className="text-muted">{t("noHours")}</p>
        ) : (
          <>
            <ForecastBandChart
              data={forecast.covers_by_hour.map((h) => ({
                label: fmt.clock(h.hour * 60),
                value: whole(h.value),
                lower: whole(h.lower),
                upper: whole(h.upper),
              }))}
              valueLabel={t("covers")}
              rangeLabel={t("rangeHeader")}
              summary={t("byHourCaption", { day })}
              caption={t("byHourCaption", { day })}
            />
            <details className="mt-4 rounded-md bg-surface-sunken/60 p-3">
              <summary className="cursor-pointer text-label font-medium text-muted">{t("showHourly")}</summary>
              <div className="mt-3">
                <Table>
                  <caption className="sr-only">{t("byHourCaption", { day })}</caption>
                  <THead>
                    <Tr>
                      <Th>{t("hour")}</Th>
                      <Th numeric>{t("covers")}</Th>
                      <Th numeric>{t("rangeHeader")}</Th>
                    </Tr>
                  </THead>
                  <TBody>
                    {forecast.covers_by_hour.map((h) => (
                      <Tr key={h.hour}>
                        <Td className="tabular">{fmt.clock(h.hour * 60)}</Td>
                        <Td numeric>{whole(h.value)}</Td>
                        <Td numeric className="text-muted">
                          {whole(h.lower)}–{whole(h.upper)}
                        </Td>
                      </Tr>
                    ))}
                  </TBody>
                </Table>
              </div>
            </details>
          </>
        )}
      </Card>

      <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader title={t("itemsTitle")} description={t("itemsHelp")} />
          {forecast.top_items.length === 0 ? (
            <p className="text-muted">{t("noItems")}</p>
          ) : (
            <Table>
              <caption className="sr-only">{t("itemsCaption", { day })}</caption>
              <THead>
                <Tr>
                  <Th>{t("item")}</Th>
                  <Th numeric>{t("portions")}</Th>
                  <Th numeric>{t("rangeHeader")}</Th>
                </Tr>
              </THead>
              <TBody>
                {forecast.top_items.map((item) => (
                  <Tr key={item.item_id}>
                    <Td className="font-medium">{item.name}</Td>
                    <Td numeric>{whole(item.value)}</Td>
                    <Td numeric className="text-muted">
                      {whole(item.lower)}–{whole(item.upper)}
                    </Td>
                  </Tr>
                ))}
              </TBody>
            </Table>
          )}
        </Card>
        <Card>
          <CardHeader title={t("driversTitle")} description={t("driversHelp")} />
          {drivers ? (
            <ul className="flex flex-col gap-2 text-body">
              <li>{t("driverBasis", { count: drivers.days.length, days: drivers.days.map(fmt.date).join(", ") })}</li>
              {drivers.holiday ? (
                <li className="flex flex-wrap items-center gap-2">
                  <Badge tone="info">{drivers.holiday}</Badge>
                  {holiday ? t("driverFactor", { change: holiday }) : t("driverNoChange")}
                </li>
              ) : null}
              {drivers.weather ? (
                <li className="flex flex-wrap items-center gap-2">
                  <Badge tone="info">{t("weather")}</Badge>
                  {[
                    drivers.weather.tempMaxC !== null ? t("tempMax", { temp: drivers.weather.tempMaxC }) : null,
                    drivers.weather.rainPercent !== null
                      ? t("rainChance", { percent: drivers.weather.rainPercent })
                      : null,
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                  {weather ? ` · ${t("driverFactor", { change: weather })}` : ` · ${t("driverNoChange")}`}
                  {drivers.weatherReasons.length ? ` (${drivers.weatherReasons.join("; ")})` : ""}
                </li>
              ) : (
                <li className="text-muted">{t("noWeather")}</li>
              )}
            </ul>
          ) : (
            <p className="text-muted">{t("noDrivers")}</p>
          )}
        </Card>
      </div>
    </div>
  );
}

/** The prep list ATLAS generated from the item forecast; production itself happens in Inventory. */
function PrepList({ day, today, onDayChange }: { day: string; today: string; onDayChange: (day: string) => void }) {
  const t = useTranslations("intelligenceForecast");
  const fmt = useLocationFormat();
  const { location } = useSurface();
  const query = usePrepTasks(location.id, day);
  return (
    <div className="flex flex-col gap-4">
      <DayNav day={day} today={today} onChange={onDayChange} />
      <QueryState query={query}>
        {(tasks) => {
          const generated = tasks.filter((task) => task.source === "atlas");
          if (generated.length === 0) {
            return (
              <EmptyState
                icon={<CookingPotIcon className="size-10" />}
                title={t("prepEmptyTitle")}
                body={t("prepEmptyBody", { day: fmt.dayLong(day) })}
              />
            );
          }
          return (
            <Card>
              <CardHeader
                title={t("prepTitle", { day: fmt.dayLong(day) })}
                description={t("prepHelp")}
                actions={
                  <Link
                    href={`/m/${location.id}/inventory/prep`}
                    className="text-label font-semibold underline underline-offset-4 focus-visible:outline-2 focus-visible:outline-focus"
                  >
                    {t("openPrepBoard")}
                  </Link>
                }
              />
              <Table>
                <caption className="sr-only">{t("prepCaption", { day })}</caption>
                <THead>
                  <Tr>
                    <Th>{t("prepItem")}</Th>
                    <Th numeric>{t("prepQuantity")}</Th>
                    <Th>{t("prepStatus")}</Th>
                  </Tr>
                </THead>
                <TBody>
                  {generated.map((task) => (
                    <Tr key={task.id}>
                      <Td className="font-medium">
                        {task.ingredient_name}
                        {task.note ? <span className="block text-caption text-muted">{task.note}</span> : null}
                      </Td>
                      <Td numeric>
                        {task.quantity} {task.base_unit}
                      </Td>
                      <Td>
                        {task.done_at ? (
                          <Badge tone="success">{t("prepDone")}</Badge>
                        ) : (
                          <Badge tone="neutral">{t("prepToDo")}</Badge>
                        )}
                      </Td>
                    </Tr>
                  ))}
                </TBody>
              </Table>
            </Card>
          );
        }}
      </QueryState>
    </div>
  );
}
