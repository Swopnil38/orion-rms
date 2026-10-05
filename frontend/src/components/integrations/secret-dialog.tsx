"use client";

import { CopyIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { toast } from "@/components/ui/toast";

/**
 * Shows a secret (an API key or a webhook signing secret) exactly once, right after the server
 * issued it. It cannot be dismissed by Esc or an outside click, so closing is a deliberate "I have
 * saved it"; the parent drops the value from state on close and nothing else ever holds it.
 */
export function SecretDialog({
  title,
  description,
  secretLabel,
  secret,
  onClose,
}: {
  title: string;
  description: string;
  secretLabel: string;
  /** The plaintext, or null when the dialog is closed. */
  secret: string | null;
  onClose: () => void;
}) {
  const t = useTranslations("integrations");
  const [copied, setCopied] = useState(false);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(secret ?? "");
      setCopied(true);
    } catch {
      toast({ tone: "error", title: t("copyFailed") });
    }
  };

  return (
    <Dialog
      open={secret !== null}
      onOpenChange={() => undefined}
      dismissible={false}
      title={title}
      description={description}
      closeLabel={t("close")}
      footer={
        <Button
          variant="primary"
          onClick={() => {
            setCopied(false);
            onClose();
          }}
        >
          {t("savedIt")}
        </Button>
      }
    >
      <div className="flex flex-col gap-3">
        <p role="alert" className="rounded-md bg-warning-bg p-3 text-label text-warning">
          {t("shownOnce")}
        </p>
        <div className="flex flex-col gap-1">
          <label htmlFor="issued-secret" className="text-label font-medium">
            {secretLabel}
          </label>
          <div className="flex gap-2">
            <input
              id="issued-secret"
              readOnly
              value={secret ?? ""}
              onFocus={(e) => e.currentTarget.select()}
              className="h-10 min-w-0 flex-1 rounded-sm border border-border-strong bg-surface-sunken px-3 font-mono text-label text-text focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
            />
            <Button icon={<CopyIcon aria-hidden className="size-4" />} onClick={() => void copy()}>
              {copied ? t("copied") : t("copy")}
            </Button>
          </div>
        </div>
      </div>
    </Dialog>
  );
}
