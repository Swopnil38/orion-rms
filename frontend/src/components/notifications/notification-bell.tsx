"use client";

import { BellIcon, BellSimpleSlashIcon, ChecksIcon } from "@phosphor-icons/react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useFormatter, useTranslations } from "next-intl";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { LoadError, TableSkeleton } from "@/components/ui/query-state";
import { Sheet } from "@/components/ui/sheet";
import { toast } from "@/components/ui/toast";
import { useMarkNotificationsRead, useNotifications, type AppNotification } from "@/lib/api/notifications";
import { cn } from "@/lib/cn";

/** PLT-06: top-bar bell with the unread count; opens the notification center sheet. */
export function NotificationBell() {
  const t = useTranslations("notificationCenter");
  const tc = useTranslations("common");
  const pathname = usePathname();
  const [open, setOpen] = useState(false);
  const notifications = useNotifications();
  const unread = notifications.data?.unread ?? 0;
  const label = unread ? t("bellUnread", { count: unread }) : t("bell");

  return (
    <>
      <button
        type="button"
        aria-label={label}
        title={label}
        onClick={() => setOpen(true)}
        className="relative flex size-10 items-center justify-center rounded-sm text-text hover:bg-surface-sunken focus-visible:outline-2 focus-visible:outline-focus"
      >
        <BellIcon aria-hidden className="size-6" />
        {unread ? (
          <span
            aria-hidden
            className="tabular absolute top-1 right-1 flex h-5 min-w-5 items-center justify-center rounded-full bg-danger px-1 text-caption font-semibold text-inverse"
          >
            {unread > 99 ? "99+" : unread}
          </span>
        ) : null}
      </button>
      <span className="sr-only" role="status" aria-live="polite">
        {unread ? t("bellUnread", { count: unread }) : ""}
      </span>
      <Sheet open={open} onOpenChange={setOpen} title={t("title")} closeLabel={tc("close")}>
        <NotificationList onNavigate={() => setOpen(false)} />
        {pathname.startsWith("/m/") ? (
          <Link
            href={`/m/${pathname.split("/")[2]}/notifications`}
            onClick={() => setOpen(false)}
            className="mt-4 inline-block text-label font-medium text-primary underline-offset-2 hover:underline"
          >
            {t("viewAll")}
          </Link>
        ) : null}
      </Sheet>
    </>
  );
}

export function NotificationList({ onNavigate }: { onNavigate?: () => void }) {
  const t = useTranslations("notificationCenter");
  const format = useFormatter();
  const notifications = useNotifications();
  const markRead = useMarkNotificationsRead();

  const read = (ids?: string[]) =>
    markRead.mutate(ids, { onError: (error) => toast({ tone: "error", title: error.message }) });

  if (notifications.isPending) return <TableSkeleton rows={4} />;
  if (notifications.isError)
    return <LoadError error={notifications.error} onRetry={() => void notifications.refetch()} />;
  const { results, unread } = notifications.data;

  if (results.length === 0) {
    return (
      <div className="flex flex-col items-center gap-3 p-8 text-center">
        <BellSimpleSlashIcon aria-hidden className="size-10 text-muted" />
        <p className="text-body text-muted">{t("empty")}</p>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center justify-between gap-2">
        <p className="text-label text-muted">{unread ? t("unreadCount", { count: unread }) : t("allRead")}</p>
        <Button
          size="sm"
          variant="ghost"
          icon={<ChecksIcon aria-hidden className="size-4" />}
          disabled={!unread}
          loading={markRead.isPending && markRead.variables === undefined}
          onClick={() => read()}
        >
          {t("markAllRead")}
        </Button>
      </div>
      <ul className="flex flex-col gap-2">
        {results.map((n) => (
          <NotificationRow
            key={n.id}
            notification={n}
            when={format.relativeTime(new Date(n.created_at), new Date())}
            whenTitle={format.dateTime(new Date(n.created_at), { dateStyle: "medium", timeStyle: "short" })}
            onRead={() => read([n.id])}
            onNavigate={() => {
              if (!n.read_at) read([n.id]);
              onNavigate?.();
            }}
          />
        ))}
      </ul>
    </div>
  );
}

function NotificationRow({
  notification: n,
  when,
  whenTitle,
  onRead,
  onNavigate,
}: {
  notification: AppNotification;
  when: string;
  whenTitle: string;
  onRead: () => void;
  onNavigate: () => void;
}) {
  const t = useTranslations("notificationCenter");
  const unread = !n.read_at;
  return (
    <li
      className={cn(
        "flex flex-col gap-1 rounded-md border p-3",
        unread ? "border-primary bg-surface" : "border-border bg-surface-raised",
      )}
    >
      <div className="flex items-start justify-between gap-2">
        <p className="font-semibold">
          {unread ? <span className="sr-only">{t("unread")}: </span> : null}
          {n.link.startsWith("/") ? (
            <Link href={n.link} onClick={onNavigate} className="underline-offset-2 hover:underline">
              {n.title}
            </Link>
          ) : (
            n.title
          )}
        </p>
        {unread ? <span aria-hidden className="mt-2 size-2 shrink-0 rounded-full bg-primary" /> : null}
      </div>
      {n.body ? <p className="text-label text-muted">{n.body}</p> : null}
      <div className="flex items-center justify-between gap-2">
        <time dateTime={n.created_at} title={whenTitle} className="text-caption text-muted">
          {when}
        </time>
        {unread ? (
          <Button size="sm" variant="ghost" onClick={onRead}>
            {t("markRead")}
          </Button>
        ) : null}
      </div>
    </li>
  );
}
