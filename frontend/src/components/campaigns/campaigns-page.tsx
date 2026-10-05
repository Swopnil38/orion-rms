"use client";

import { MegaphoneIcon, PlusIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { FormError } from "@/components/auth/form-error";
import { zonedToIso, todayIn } from "@/components/floor/zoned-time";
import { SettingsCard } from "@/components/loyalty/settings-card";
import { ConfirmDialog } from "@/components/staff/confirm-dialog";
import { useLocationFormat } from "@/components/staff/use-location-format";
import { fieldError } from "@/components/staff/query-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { PageHeader } from "@/components/ui/page-header";
import { LoadError, TableSkeleton } from "@/components/ui/query-state";
import { SectionToolbar } from "@/components/ui/section-toolbar";
import { SelectField } from "@/components/ui/select-field";
import { Sheet } from "@/components/ui/sheet";
import { StatStrip, StatTile } from "@/components/ui/stat-strip";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { TextareaField } from "@/components/ui/textarea-field";
import { toast } from "@/components/ui/toast";
import {
  useCampaignRecipients,
  useCampaigns,
  useCancelCampaign,
  useSaveCampaign,
  useSegments,
  useSendCampaign,
  type Campaign,
} from "@/lib/api/engagement";
import { useCan, useSurface } from "@/lib/surface";

import { SMS_MAX_BODY, campaignTone, validateCampaign, type CampaignDraftErrors } from "./campaign-logic";
import { SegmentsSection } from "./segments-section";

/** GST-04: segments, email and SMS campaigns, send log and quiet hours. Nothing is sent without a person pressing Send. */
export function CampaignsPage() {
  const t = useTranslations("campaigns");
  return (
    <>
      <PageHeader title={t("title")} description={t("description")} />
      <div className="flex flex-col gap-8">
        <CampaignList />
        <SegmentsSection />
        <SettingsCard
          title={t("quietTitle")}
          description={t("quietHelp")}
          numbers={["quiet_hours_start", "quiet_hours_end"]}
        />
      </div>
    </>
  );
}

function CampaignList() {
  const t = useTranslations("campaigns");
  const tc = useTranslations("common");
  const { location } = useSurface();
  const fmt = useLocationFormat();
  const canManage = useCan("campaigns.manage");
  const canSend = useCan("campaigns.send");
  const campaigns = useCampaigns(location.id);
  const [editing, setEditing] = useState<Campaign | "new" | null>(null);
  const [sending, setSending] = useState<Campaign | null>(null);
  const [canceling, setCanceling] = useState<Campaign | null>(null);
  const [log, setLog] = useState<Campaign | null>(null);
  const action = canManage ? (
    <Button variant="primary" icon={<PlusIcon aria-hidden className="size-5" />} onClick={() => setEditing("new")}>
      {t("newCampaign")}
    </Button>
  ) : null;

  return (
    <section aria-labelledby="campaigns-title">
      <SectionToolbar
        title={<span id="campaigns-title">{t("campaignsTitle")}</span>}
        description={t("campaignsHelp")}
        actions={action}
      />
      {campaigns.isPending ? (
        <TableSkeleton rows={3} />
      ) : campaigns.isError ? (
        <LoadError error={campaigns.error} onRetry={() => void campaigns.refetch()} />
      ) : campaigns.data.length === 0 ? (
        <EmptyState
          icon={<MegaphoneIcon className="size-10" />}
          title={t("campaignsEmptyTitle")}
          body={t("campaignsEmptyBody")}
          action={action}
        />
      ) : (
        <>
          <StatStrip label={t("statsLabel")}>
            <StatTile label={t("statCampaigns")} value={campaigns.data.length} />
            <StatTile
              label={t("statDrafts")}
              value={campaigns.data.filter((c) => c.status === "draft").length}
              hint={t("statDraftsHint")}
            />
            <StatTile
              label={t("statScheduled")}
              value={campaigns.data.filter((c) => c.status === "scheduled").length}
            />
            <StatTile
              label={t("statDelivered")}
              value={campaigns.data.reduce((sum, c) => sum + (c.status === "sent" ? c.sent_count : 0), 0)}
              hint={t("statDeliveredHint")}
            />
          </StatStrip>
          <Table>
            <caption className="sr-only">{t("campaignsTitle")}</caption>
            <THead>
              <Tr>
                <Th>{t("campaignName")}</Th>
                <Th>{t("audience")}</Th>
                <Th>{t("channel")}</Th>
                <Th>{t("status")}</Th>
                <Th numeric>{t("delivery")}</Th>
                <Th>
                  <span className="sr-only">{t("actions")}</span>
                </Th>
              </Tr>
            </THead>
            <TBody>
              {campaigns.data.map((c) => (
                <Tr key={c.id}>
                  <Td className="font-medium">
                    {c.name}
                    {c.source !== "manual" ? (
                      <Badge tone="ai" className="ml-2">
                        {t("fromPulse")}
                      </Badge>
                    ) : null}
                  </Td>
                  <Td>{c.segment_name}</Td>
                  <Td>{t(`channelName.${c.channel}`)}</Td>
                  <Td>
                    <Badge tone={campaignTone(c.status)}>{t(`statusName.${c.status}`)}</Badge>
                    {c.status === "scheduled" && c.scheduled_at ? (
                      <span className="block text-caption text-muted">{fmt.dateTime(c.scheduled_at)}</span>
                    ) : null}
                    {c.status === "sent" && c.sent_at ? (
                      <span className="block text-caption text-muted">{fmt.dateTime(c.sent_at)}</span>
                    ) : null}
                  </Td>
                  <Td numeric>
                    {c.status === "sent" ? (
                      <div className="flex flex-col items-end gap-1 py-1.5">
                        <span>{t("deliveryCounts", { sent: c.sent_count, skipped: c.skipped_count })}</span>
                        <span aria-hidden className="h-1 w-24 overflow-hidden rounded-full bg-surface-sunken">
                          <span
                            className="block h-full rounded-full bg-success"
                            style={{
                              width: `${c.sent_count + c.skipped_count > 0 ? Math.round((c.sent_count / (c.sent_count + c.skipped_count)) * 100) : 0}%`,
                            }}
                          />
                        </span>
                      </div>
                    ) : (
                      "—"
                    )}
                  </Td>
                  <Td className="text-right whitespace-nowrap">
                    {c.status === "draft" && canManage ? (
                      <Button
                        size="sm"
                        variant="ghost"
                        aria-label={t("editNamed", { name: c.name })}
                        onClick={() => setEditing(c)}
                      >
                        {t("edit")}
                      </Button>
                    ) : null}
                    {c.status === "draft" && canSend ? (
                      <Button
                        size="sm"
                        variant="primary"
                        aria-label={t("sendNamed", { name: c.name })}
                        onClick={() => setSending(c)}
                      >
                        {t("send")}
                      </Button>
                    ) : null}
                    {c.status === "scheduled" && canManage ? (
                      <Button
                        size="sm"
                        variant="ghost"
                        aria-label={t("cancelNamed", { name: c.name })}
                        onClick={() => setCanceling(c)}
                      >
                        {t("cancelCampaign")}
                      </Button>
                    ) : null}
                    {c.status === "sent" ? (
                      <Button
                        size="sm"
                        variant="ghost"
                        aria-label={t("logNamed", { name: c.name })}
                        onClick={() => setLog(c)}
                      >
                        {t("sendLog")}
                      </Button>
                    ) : null}
                  </Td>
                </Tr>
              ))}
            </TBody>
          </Table>
        </>
      )}

      <Sheet
        open={editing !== null}
        onOpenChange={(open) => !open && setEditing(null)}
        title={editing === "new" ? t("newCampaign") : (editing?.name ?? "")}
        closeLabel={tc("close")}
      >
        {editing !== null ? (
          <CampaignForm
            key={editing === "new" ? "new" : editing.id}
            campaign={editing === "new" ? null : editing}
            onDone={() => setEditing(null)}
          />
        ) : null}
      </Sheet>
      <SendDialog campaign={sending} onClose={() => setSending(null)} />
      <CancelDialog campaign={canceling} onClose={() => setCanceling(null)} />
      <LogDialog campaign={log} onClose={() => setLog(null)} />
    </section>
  );
}

function CampaignForm({ campaign, onDone }: { campaign: Campaign | null; onDone: () => void }) {
  const t = useTranslations("campaigns");
  const tc = useTranslations("common");
  const { location } = useSurface();
  const save = useSaveCampaign(location.id);
  const segments = useSegments(location.id);
  const [name, setName] = useState(campaign?.name ?? "");
  const [segmentId, setSegmentId] = useState(campaign?.segment_id ?? "");
  const [channel, setChannel] = useState<"email" | "sms">(campaign?.channel === "sms" ? "sms" : "email");
  const [subject, setSubject] = useState(campaign?.subject ?? "");
  const [body, setBody] = useState(campaign?.body ?? "");
  const [errors, setErrors] = useState<CampaignDraftErrors>({});

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const found = validateCampaign({ name, segmentId, channel, subject, body });
    setErrors(found);
    if (Object.keys(found).length > 0) return;
    save.mutate(
      { id: campaign?.id, body: { name: name.trim(), segment_id: segmentId, channel, subject: subject.trim(), body } },
      {
        onSuccess: (saved) => {
          toast({ tone: "success", title: t("campaignSaved", { name: saved.name }) });
          onDone();
        },
      },
    );
  };
  const message = (key: keyof CampaignDraftErrors) =>
    errors[key]
      ? t(`error.${errors[key]}`, { max: SMS_MAX_BODY })
      : fieldError(save.error, key === "segmentId" ? "segment_id" : key);

  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-4">
      <Input
        label={t("campaignName")}
        value={name}
        maxLength={120}
        onChange={(e) => setName(e.target.value)}
        error={message("name")}
      />
      <SelectField
        label={t("audience")}
        value={segmentId}
        placeholder={t("chooseSegment")}
        onChange={(e) => setSegmentId(e.target.value)}
        options={(segments.data ?? []).map((s) => ({ value: s.id, label: s.name }))}
        error={message("segmentId")}
      />
      <SelectField
        label={t("channel")}
        value={channel}
        onChange={(e) => setChannel(e.target.value === "sms" ? "sms" : "email")}
        options={[
          { value: "email", label: t("channelName.email") },
          { value: "sms", label: t("channelName.sms") },
        ]}
      />
      {channel === "email" ? (
        <Input
          label={t("subject")}
          value={subject}
          maxLength={200}
          onChange={(e) => setSubject(e.target.value)}
          error={message("subject")}
        />
      ) : null}
      <TextareaField
        label={t("message")}
        helper={channel === "sms" ? t("smsHelp", { count: body.length, max: SMS_MAX_BODY }) : t("messageHelp")}
        rows={6}
        value={body}
        onChange={(e) => setBody(e.target.value)}
        error={message("body")}
      />
      <FormError error={save.error} fallback={tc("errorGeneric")} referenceLabel={(id) => tc("reference", { id })} />
      <div className="flex justify-end gap-2">
        <Button onClick={onDone}>{tc("cancel")}</Button>
        <Button type="submit" variant="primary" loading={save.isPending}>
          {campaign ? t("save") : t("createDraft")}
        </Button>
      </div>
    </form>
  );
}

function SendDialog({ campaign, onClose }: { campaign: Campaign | null; onClose: () => void }) {
  const t = useTranslations("campaigns");
  const tc = useTranslations("common");
  const { location } = useSurface();
  const send = useSendCampaign(location.id);
  const [when, setWhen] = useState<"now" | "later">("now");
  const [date, setDate] = useState(() => todayIn(location.timezone));
  const [time, setTime] = useState("10:00");
  const close = () => {
    send.reset();
    setWhen("now");
    onClose();
  };
  return (
    <Dialog
      open={campaign !== null}
      onOpenChange={(open) => !open && !send.isPending && close()}
      title={t("sendTitle", { name: campaign?.name ?? "" })}
      description={t("sendBody", { segment: campaign?.segment_name ?? "" })}
      closeLabel={tc("close")}
      dismissible={!send.isPending}
      footer={
        <>
          <Button variant="ghost" onClick={close} disabled={send.isPending}>
            {tc("cancel")}
          </Button>
          <Button
            variant="primary"
            loading={send.isPending}
            onClick={() =>
              campaign &&
              send.mutate(
                { id: campaign.id, at: when === "later" ? zonedToIso(date, time, location.timezone) : undefined },
                {
                  onSuccess: () => {
                    toast({ tone: "success", title: when === "later" ? t("scheduledToast") : t("sentToast") });
                    close();
                  },
                },
              )
            }
          >
            {when === "later" ? t("schedule") : t("sendNow")}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <SelectField
          label={t("whenLabel")}
          value={when}
          onChange={(e) => setWhen(e.target.value === "later" ? "later" : "now")}
          options={[
            { value: "now", label: t("whenNow") },
            { value: "later", label: t("whenLater") },
          ]}
        />
        {when === "later" ? (
          <div className="grid grid-cols-2 gap-3">
            <Input label={t("date")} type="date" value={date} onChange={(e) => setDate(e.target.value)} />
            <Input label={t("time")} type="time" value={time} onChange={(e) => setTime(e.target.value)} />
          </div>
        ) : null}
        <p className="text-caption text-muted">{t("quietNote")}</p>
        <FormError error={send.error} fallback={tc("errorGeneric")} referenceLabel={(id) => tc("reference", { id })} />
      </div>
    </Dialog>
  );
}

function CancelDialog({ campaign, onClose }: { campaign: Campaign | null; onClose: () => void }) {
  const t = useTranslations("campaigns");
  const { location } = useSurface();
  const cancel = useCancelCampaign(location.id);
  return (
    <ConfirmDialog
      open={campaign !== null}
      onOpenChange={(open) => {
        if (!open) {
          cancel.reset();
          onClose();
        }
      }}
      title={t("cancelTitle", { name: campaign?.name ?? "" })}
      body={t("cancelBody")}
      confirmLabel={t("cancelCampaign")}
      destructive
      pending={cancel.isPending}
      error={cancel.error}
      onConfirm={() =>
        campaign &&
        cancel.mutate(campaign.id, {
          onSuccess: () => {
            toast({ tone: "success", title: t("canceledToast") });
            onClose();
          },
        })
      }
    />
  );
}

function LogDialog({ campaign, onClose }: { campaign: Campaign | null; onClose: () => void }) {
  const t = useTranslations("campaigns");
  const tc = useTranslations("common");
  const { location } = useSurface();
  const recipients = useCampaignRecipients(location.id, campaign?.id ?? null);
  return (
    <Dialog
      open={campaign !== null}
      onOpenChange={(open) => !open && onClose()}
      title={t("logTitle", { name: campaign?.name ?? "" })}
      description={t("logHelp")}
      closeLabel={tc("close")}
    >
      {recipients.isPending ? (
        <TableSkeleton rows={3} />
      ) : recipients.isError ? (
        <LoadError error={recipients.error} onRetry={() => void recipients.refetch()} />
      ) : recipients.data.length === 0 ? (
        <p className="text-muted">{t("logEmpty")}</p>
      ) : (
        <div className="max-h-96 overflow-y-auto">
          <Table>
            <caption className="sr-only">{t("sendLog")}</caption>
            <THead>
              <Tr>
                <Th>{t("recipient")}</Th>
                <Th>{t("status")}</Th>
              </Tr>
            </THead>
            <TBody>
              {recipients.data.map((r) => (
                <Tr key={r.id}>
                  <Td>{r.guest_name}</Td>
                  <Td>
                    {r.status === "skipped"
                      ? t.has(`skipReason.${r.reason}`)
                        ? t(`skipReason.${r.reason}`)
                        : t("skipped")
                      : t("queued")}
                  </Td>
                </Tr>
              ))}
            </TBody>
          </Table>
        </div>
      )}
    </Dialog>
  );
}
