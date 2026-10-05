"use client";

import { ChatsIcon, PaperPlaneRightIcon, PlusIcon, SparkleIcon, WarningIcon } from "@phosphor-icons/react";
import { useQueryClient } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";

import { ErrorPanel, Skeleton } from "@/components/staff/query-state";
import { useLocationFormat } from "@/components/staff/use-location-format";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { PageHeader } from "@/components/ui/page-header";
import { Spinner } from "@/components/ui/spinner";
import { TextareaField } from "@/components/ui/textarea-field";
import {
  askAssistant,
  assistantKeys,
  useConversation,
  useConversations,
  useDrafts,
  useStartConversation,
  type ToolCall,
} from "@/lib/api/assistant";
import { ApiError } from "@/lib/api/client";
import { chipsByMessage } from "@/lib/assistant/chips";
import { cn } from "@/lib/cn";
import { useSurface } from "@/lib/surface";

import { DraftCard } from "./draft-card";
import { SafeText } from "./safe-text";
import { ToolChips } from "./tool-chips";

const NOTICES: Record<string, "budget" | "unavailable" | "limit"> = {
  budget_exceeded: "budget",
  timeout: "unavailable",
  unavailable: "unavailable",
  max_tool_rounds: "limit",
};

/** The ORION Assistant (AI-ASSIST-01): conversation list, streaming answers, data chips, drafts. */
export function AssistantPage() {
  const t = useTranslations("assistant");
  const { location } = useSurface();
  const fmt = useLocationFormat();
  const queryClient = useQueryClient();
  const conversations = useConversations(location.id);
  const start = useStartConversation(location.id);
  const [activeId, setActiveId] = useState<string | null>(null);
  const detail = useConversation(location.id, activeId);
  const drafts = useDrafts(location.id, activeId);
  const [text, setText] = useState("");
  const [pending, setPending] = useState<{ text: string; calls: ToolCall[] } | null>(null);
  const [error, setError] = useState<unknown>(null);
  const endRef = useRef<HTMLDivElement>(null);

  const pendingCalls = pending?.calls.length ?? 0;
  const shownCount = detail.data?.messages.length ?? 0;
  useEffect(() => {
    endRef.current?.scrollIntoView?.({ block: "end" });
  }, [shownCount, pendingCalls, pending]);

  const send = async () => {
    const question = text.trim();
    if (!question || pending) return;
    setError(null);
    setPending({ text: question, calls: [] });
    setText("");
    try {
      let id = activeId;
      if (!id) {
        const created = await start.mutateAsync();
        id = created.id;
        setActiveId(id);
      }
      await askAssistant(location.id, id, question, {
        onToolCall: (call) => setPending((p) => (p ? { ...p, calls: [...p.calls, call] } : p)),
      });
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: assistantKeys.detail(location.id, id) }),
        queryClient.invalidateQueries({ queryKey: assistantKeys.list(location.id) }),
        queryClient.invalidateQueries({ queryKey: assistantKeys.drafts(location.id) }),
      ]);
    } catch (caught) {
      setError(caught);
      setText(question);
      if (activeId) void queryClient.invalidateQueries({ queryKey: assistantKeys.detail(location.id, activeId) });
    } finally {
      setPending(null);
    }
  };

  const onSubmit = (event: FormEvent) => {
    event.preventDefault();
    void send();
  };
  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      void send();
    }
  };
  const newChat = () => {
    setActiveId(null);
    setError(null);
  };

  const errorMessage = (e: unknown): string => {
    if (e instanceof ApiError) {
      if (e.code === "stream_cut") return t("streamCut");
      if (e.status === 429) return t("tooFast");
      return e.message;
    }
    return t("sendFailed");
  };

  const answers = (detail.data?.messages ?? []).filter((m) => m.role === "assistant");
  const { byMessage, trailing } = chipsByMessage(answers, detail.data?.tool_calls ?? []);
  const items = conversations.data?.results ?? [];

  return (
    <>
      <PageHeader
        title={t("title")}
        description={t("description")}
        action={
          <Button icon={<PlusIcon aria-hidden className="size-4" />} onClick={newChat} disabled={pending !== null}>
            {t("newChat")}
          </Button>
        }
      />
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[18rem_1fr]">
        <nav
          aria-label={t("conversations")}
          className="flex h-fit flex-col gap-2 rounded-lg border border-border bg-surface p-3 shadow-1"
        >
          {conversations.isPending ? (
            <Skeleton rows={4} />
          ) : conversations.isError ? (
            <ErrorPanel error={conversations.error} onRetry={() => void conversations.refetch()} />
          ) : items.length === 0 ? (
            <p className="rounded-md border border-dashed border-border-strong p-4 text-label text-muted">
              {t("noConversations")}
            </p>
          ) : (
            <ul className="flex max-h-[60dvh] flex-col gap-1 overflow-y-auto">
              {items.map((c) => (
                <li key={c.id}>
                  <button
                    type="button"
                    aria-current={c.id === activeId ? "true" : undefined}
                    disabled={pending !== null}
                    onClick={() => {
                      setActiveId(c.id);
                      setError(null);
                    }}
                    className={cn(
                      "flex w-full flex-col items-start rounded-md px-3 py-2 text-left hover:bg-surface-sunken",
                      "focus-visible:outline-2 focus-visible:outline-focus disabled:opacity-50",
                      c.id === activeId && "bg-ai-bg font-semibold text-ai",
                    )}
                  >
                    <span className="line-clamp-2 text-body">{c.title || t("untitled")}</span>
                    <span className="text-caption text-muted">{fmt.dateTime(c.updated_at)}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </nav>

        <section
          aria-label={t("chat")}
          className="flex min-h-[28rem] flex-col gap-4 rounded-lg border border-border bg-surface p-6 shadow-1"
        >
          <div
            role="log"
            aria-live="polite"
            aria-label={t("messages")}
            className="flex max-h-[60dvh] min-h-48 flex-1 flex-col gap-4 overflow-y-auto"
          >
            {activeId && detail.isPending ? <Skeleton rows={3} /> : null}
            {activeId && detail.isError ? (
              <ErrorPanel error={detail.error} onRetry={() => void detail.refetch()} />
            ) : null}
            {!activeId && !pending ? (
              <EmptyState icon={<ChatsIcon className="size-10" />} title={t("emptyTitle")} body={t("emptyBody")} />
            ) : null}
            {(detail.data?.messages ?? []).map((m) =>
              m.role === "user" ? (
                <div
                  key={m.id}
                  className="ml-auto max-w-[85%] rounded-lg rounded-br-sm bg-primary px-4 py-2.5 text-primary-fg"
                >
                  <p className="text-body break-words whitespace-pre-wrap">{m.text}</p>
                </div>
              ) : (
                <AnswerBubble key={m.id} stopReason={m.stop_reason} text={m.text} calls={byMessage.get(m.id) ?? []} />
              ),
            )}
            {trailing.length > 0 && !pending ? <ToolChips calls={trailing} /> : null}
            {pending ? (
              <>
                <div className="ml-auto max-w-[85%] rounded-lg rounded-br-sm bg-primary px-4 py-2.5 text-primary-fg">
                  <p className="text-body break-words whitespace-pre-wrap">{pending.text}</p>
                </div>
                <div className="flex flex-col gap-2" role="status" aria-label={t("working")}>
                  <ToolChips calls={pending.calls} />
                  <div className="flex items-center gap-2 text-label text-muted">
                    <Spinner label={t("working")} />
                    <span>
                      {pending.calls.length > 0 ? t("workingLooked", { count: pending.calls.length }) : t("working")}
                    </span>
                  </div>
                </div>
              </>
            ) : null}
            {activeId && (drafts.data?.length ?? 0) > 0 ? (
              <div className="flex flex-col gap-2" aria-label={t("drafts")} role="group">
                <h2 className="text-label font-semibold text-muted">{t("drafts")}</h2>
                {drafts.data?.map((d) => (
                  <DraftCard key={d.id} draft={d} />
                ))}
              </div>
            ) : null}
            <div ref={endRef} />
          </div>

          {error ? (
            <div role="alert" className="flex items-start gap-2 rounded-md bg-danger-bg p-3 text-body text-danger">
              <WarningIcon aria-hidden className="mt-0.5 size-5 shrink-0" />
              <span>{errorMessage(error)}</span>
            </div>
          ) : null}

          <form onSubmit={onSubmit} className="flex flex-col gap-2 border-t border-border pt-4">
            <TextareaField
              label={t("askLabel")}
              placeholder={t("askPlaceholder")}
              helper={t("askHelp")}
              value={text}
              maxLength={4000}
              onChange={(e) => setText(e.target.value)}
              onKeyDown={onKeyDown}
              disabled={pending !== null}
            />
            <div className="flex justify-end">
              <Button
                type="submit"
                variant="ai"
                icon={<PaperPlaneRightIcon aria-hidden className="size-4" />}
                loading={pending !== null}
                disabled={!text.trim()}
              >
                {t("send")}
              </Button>
            </div>
          </form>
        </section>
      </div>
    </>
  );
}

function AnswerBubble({ stopReason, text, calls }: { stopReason: string; text: string; calls: ToolCall[] }) {
  const t = useTranslations("assistant");
  const notice = NOTICES[stopReason];
  return (
    <div className="flex max-w-[92%] flex-col gap-2">
      <ToolChips calls={calls} />
      <div
        className={cn(
          "rounded-lg rounded-bl-sm px-4 py-2.5",
          notice === "budget" || notice === "unavailable"
            ? "border border-warning bg-warning-bg text-text"
            : "bg-surface-sunken",
        )}
      >
        {notice ? (
          <p className="mb-1 flex items-center gap-1 text-label font-semibold">
            <SparkleIcon aria-hidden className="size-4" />
            {t(`notice.${notice}`)}
          </p>
        ) : null}
        <SafeText text={text} />
      </div>
    </div>
  );
}
