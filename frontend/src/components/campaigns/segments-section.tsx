"use client";

import { PlusIcon, UsersThreeIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useEffect, useState, type FormEvent } from "react";

import { FormError } from "@/components/auth/form-error";
import { ConfirmDialog } from "@/components/staff/confirm-dialog";
import { fieldError } from "@/components/staff/query-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { CheckboxField } from "@/components/ui/checkbox-field";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { MoneyInput } from "@/components/ui/money-input";
import { LoadError, TableSkeleton } from "@/components/ui/query-state";
import { SectionToolbar } from "@/components/ui/section-toolbar";
import { SelectField } from "@/components/ui/select-field";
import { Sheet } from "@/components/ui/sheet";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { toast } from "@/components/ui/toast";
import {
  useArchiveSegment,
  useLoyaltyTiers,
  usePreviewSegment,
  useSaveSegment,
  useSegments,
  type Segment,
} from "@/lib/api/engagement";
import { useLocationMoney } from "@/lib/backoffice/forms";
import { useCan, useMinor, useSurface } from "@/lib/surface";
import { MoneyText } from "@/components/ui/money";

import {
  EMPTY_RULE_FORM,
  describeRules,
  formFromRules,
  rulesFromForm,
  type RuleField,
  type RuleForm,
} from "./segment-rules";

/** GST-04 segment builder: who a campaign reaches, with a live count of reachable guests. */
export function SegmentsSection() {
  const t = useTranslations("campaigns");
  const tc = useTranslations("common");
  const { location } = useSurface();
  const canManage = useCan("campaigns.manage");
  const segments = useSegments(location.id);
  const archive = useArchiveSegment(location.id);
  const [editing, setEditing] = useState<Segment | "new" | null>(null);
  const [archiving, setArchiving] = useState<Segment | null>(null);
  const action = canManage ? (
    <Button variant="primary" icon={<PlusIcon aria-hidden className="size-5" />} onClick={() => setEditing("new")}>
      {t("newSegment")}
    </Button>
  ) : null;

  return (
    <section aria-labelledby="segments-title">
      <SectionToolbar
        title={<span id="segments-title">{t("segmentsTitle")}</span>}
        description={t("segmentsHelp")}
        actions={action}
      />
      {segments.isPending ? (
        <TableSkeleton rows={3} />
      ) : segments.isError ? (
        <LoadError error={segments.error} onRetry={() => void segments.refetch()} />
      ) : segments.data.length === 0 ? (
        <EmptyState
          icon={<UsersThreeIcon className="size-10" />}
          title={t("segmentsEmptyTitle")}
          body={t("segmentsEmptyBody")}
          action={action}
        />
      ) : (
        <Table>
          <caption className="sr-only">{t("segmentsTitle")}</caption>
          <THead>
            <Tr>
              <Th>{t("segmentName")}</Th>
              <Th>{t("segmentRules")}</Th>
              <Th>
                <span className="sr-only">{t("actions")}</span>
              </Th>
            </Tr>
          </THead>
          <TBody>
            {segments.data.map((segment) => (
              <Tr key={segment.id}>
                <Td className="font-medium">{segment.name}</Td>
                <Td>
                  <RuleSummary rules={segment.rules} />
                </Td>
                <Td className="text-right whitespace-nowrap">
                  {canManage ? (
                    <>
                      <Button
                        size="sm"
                        variant="ghost"
                        aria-label={t("editNamed", { name: segment.name })}
                        onClick={() => setEditing(segment)}
                      >
                        {t("edit")}
                      </Button>
                      <Button
                        size="sm"
                        variant="ghost"
                        aria-label={t("archiveNamed", { name: segment.name })}
                        onClick={() => {
                          archive.reset();
                          setArchiving(segment);
                        }}
                      >
                        {t("archive")}
                      </Button>
                    </>
                  ) : null}
                </Td>
              </Tr>
            ))}
          </TBody>
        </Table>
      )}
      <Sheet
        open={editing !== null}
        onOpenChange={(open) => !open && setEditing(null)}
        title={editing === "new" ? t("newSegment") : (editing?.name ?? "")}
        closeLabel={tc("close")}
      >
        {editing !== null ? (
          <SegmentForm
            key={editing === "new" ? "new" : editing.id}
            segment={editing === "new" ? null : editing}
            onDone={() => setEditing(null)}
          />
        ) : null}
      </Sheet>
      <ConfirmDialog
        open={archiving !== null}
        onOpenChange={(open) => !open && setArchiving(null)}
        title={t("archiveTitle", { name: archiving?.name ?? "" })}
        body={t("archiveBody")}
        confirmLabel={t("archive")}
        destructive
        pending={archive.isPending}
        error={archive.error}
        onConfirm={() =>
          archiving &&
          archive.mutate(archiving.id, {
            onSuccess: () => {
              toast({ tone: "success", title: t("archived", { name: archiving.name }) });
              setArchiving(null);
            },
          })
        }
      />
    </section>
  );
}

/** The rules of a segment in plain words, one chip each. */
export function RuleSummary({ rules }: { rules: Record<string, unknown> }) {
  const t = useTranslations("campaigns");
  const minor = useMinor();
  const parts = describeRules(rules);
  if (parts.length === 0) return <span className="text-muted">{t("rule.none")}</span>;
  return (
    <ul className="flex flex-wrap gap-1">
      {parts.map((part) => (
        <li key={part.key}>
          <Badge>
            {part.key === "min_lifetime_spend" ? (
              <>
                {t("rule.min_lifetime_spend_label")} <MoneyText value={minor(Number(part.value))} />
              </>
            ) : (
              t(`rule.${part.key}`, { value: part.value })
            )}
          </Badge>
        </li>
      ))}
    </ul>
  );
}

function SegmentForm({ segment, onDone }: { segment: Segment | null; onDone: () => void }) {
  const t = useTranslations("campaigns");
  const tc = useTranslations("common");
  const { location } = useSurface();
  const { currency, symbol } = useLocationMoney();
  const save = useSaveSegment(location.id);
  const preview = usePreviewSegment(location.id);
  const tiers = useLoyaltyTiers(location.id);
  const [name, setName] = useState(segment?.name ?? "");
  const [nameError, setNameError] = useState<string | undefined>();
  const [form, setForm] = useState<RuleForm>(() =>
    segment ? formFromRules(segment.rules, currency) : EMPTY_RULE_FORM,
  );
  const [errors, setErrors] = useState<Partial<Record<RuleField, true>>>({});
  const set = <K extends keyof RuleForm>(key: K, value: RuleForm[K]) => setForm((f) => ({ ...f, [key]: value }));

  // The live count follows the rules once they are valid, after a short pause while typing.
  const built = rulesFromForm(form, currency, segment?.rules);
  const rulesKey = built.ok ? JSON.stringify(built.rules) : "";
  const { mutate: runPreview, reset: resetPreview } = preview;
  useEffect(() => {
    if (!rulesKey) {
      resetPreview();
      return;
    }
    const id = setTimeout(() => runPreview(JSON.parse(rulesKey) as Record<string, unknown>), 400);
    return () => clearTimeout(id);
  }, [rulesKey, runPreview, resetPreview]);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const result = rulesFromForm(form, currency, segment?.rules);
    setNameError(name.trim() ? undefined : t("nameRequired"));
    setErrors(result.ok ? {} : result.errors);
    if (!name.trim() || !result.ok) return;
    save.mutate(
      { id: segment?.id, body: { name: name.trim(), rules: result.rules } },
      {
        onSuccess: (saved) => {
          toast({ tone: "success", title: t("segmentSaved", { name: saved.name }) });
          onDone();
        },
      },
    );
  };
  const wholeError = t("wholeNumber");

  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-4">
      <Input
        label={t("segmentName")}
        value={name}
        maxLength={80}
        onChange={(e) => setName(e.target.value)}
        error={nameError ?? fieldError(save.error, "name")}
      />
      <div className="grid grid-cols-2 gap-3">
        <Input
          label={t("minVisits")}
          inputMode="numeric"
          value={form.minVisits}
          onChange={(e) => set("minVisits", e.target.value)}
          error={errors.minVisits ? wholeError : undefined}
        />
        <Input
          label={t("maxVisits")}
          inputMode="numeric"
          value={form.maxVisits}
          onChange={(e) => set("maxVisits", e.target.value)}
          error={errors.maxVisits ? t("maxBelowMin") : undefined}
        />
        <Input
          label={t("notVisitedDays")}
          helper={t("notVisitedHelp")}
          inputMode="numeric"
          value={form.notVisitedDays}
          onChange={(e) => set("notVisitedDays", e.target.value)}
          error={errors.notVisitedDays ? wholeError : undefined}
        />
        <Input
          label={t("visitedWithinDays")}
          inputMode="numeric"
          value={form.visitedWithinDays}
          onChange={(e) => set("visitedWithinDays", e.target.value)}
          error={errors.visitedWithinDays ? wholeError : undefined}
        />
      </div>
      <MoneyInput
        label={t("minSpend")}
        symbol={symbol}
        value={form.minSpend}
        onChange={(e) => set("minSpend", e.target.value)}
        error={errors.minSpend ? t("moneyInvalid") : undefined}
      />
      <Input
        label={t("tagsAny")}
        helper={t("tagsHelp")}
        value={form.tagsAny}
        onChange={(e) => set("tagsAny", e.target.value)}
      />
      <SelectField
        label={t("tier")}
        value={form.tier}
        placeholder={t("anyTier")}
        onChange={(e) => set("tier", e.target.value)}
        options={(tiers.data ?? []).map((tier) => ({ value: tier.name, label: tier.name }))}
      />
      <CheckboxField
        label={t("churnRisk")}
        description={t("churnRiskHelp")}
        checked={form.churnRisk}
        onChange={(e) => set("churnRisk", e.target.checked)}
      />

      <div aria-live="polite" className="rounded-md bg-surface-sunken p-3 text-label">
        {!built.ok ? (
          <span className="text-muted">{t("previewInvalid")}</span>
        ) : preview.isPending ? (
          <span className="text-muted">{t("previewLoading")}</span>
        ) : preview.isError ? (
          <span className="text-danger">{t("previewFailed")}</span>
        ) : preview.data ? (
          <span>
            {t("previewResult", { matched: preview.data.matched, email: preview.data.email, sms: preview.data.sms })}
          </span>
        ) : null}
        <p className="mt-1 text-caption text-muted">{t("consentNote")}</p>
      </div>

      <FormError error={save.error} fallback={tc("errorGeneric")} referenceLabel={(id) => tc("reference", { id })} />
      <div className="flex justify-end gap-2">
        <Button onClick={onDone}>{tc("cancel")}</Button>
        <Button type="submit" variant="primary" loading={save.isPending}>
          {segment ? t("save") : t("createSegment")}
        </Button>
      </div>
    </form>
  );
}
