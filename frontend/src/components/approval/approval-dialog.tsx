"use client";

import { useTranslations } from "next-intl";
import { useCallback, useRef, useState } from "react";

import { Dialog } from "@/components/ui/dialog";
import { PinPad } from "@/components/ui/pin-pad";
import { ApiError, api, unwrap } from "@/lib/api/client";
import { useSurface } from "@/lib/surface";

/** Manager approval (J-03): a manager enters their PIN on this device to approve one action. */
export function ApprovalDialog({
  open,
  action,
  reason,
  onApproved,
  onCancel,
}: {
  open: boolean;
  action: string;
  reason?: string;
  onApproved: (token: string, approverName: string) => void;
  onCancel: () => void;
}) {
  const t = useTranslations("approval");
  const tp = useTranslations("pinPad");
  const tc = useTranslations("common");
  const { location } = useSurface();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (pin: string) => {
    setBusy(true);
    setError(null);
    try {
      const approval = unwrap(
        await api.POST("/api/v1/locations/{location_id}/approvals", {
          params: { path: { location_id: location.id } },
          body: { pin, action },
        }),
      );
      onApproved(approval.token, approval.approver_name);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : tc("errorGeneric"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => !next && onCancel()}
      title={t("title")}
      description={reason ?? t("description")}
      closeLabel={tc("close")}
    >
      <div className="flex justify-center">
        <PinPad
          disabled={busy}
          error={error}
          onSubmit={(pin) => void submit(pin)}
          labels={{
            pad: tp("label"),
            digit: (digit) => tp("digit", { digit }),
            clear: tp("clear"),
            backspace: tp("backspace"),
            entered: (count, length) => tp("entered", { count, length }),
          }}
        />
      </div>
    </Dialog>
  );
}

/**
 * Runs an action that may need a manager. Call ``run(action, attempt)``: ``attempt`` is called
 * without a token first; if the server answers ``approval_required`` the PIN dialog opens and
 * ``attempt`` is called again with the approval token. The returned element must be rendered.
 */
export function useApproval() {
  const [pending, setPending] = useState<{ action: string; reason?: string } | null>(null);
  const resolver = useRef<{ resolve: (token: string | null) => void } | null>(null);

  const ask = useCallback(
    (action: string, reason?: string) =>
      new Promise<string | null>((resolve) => {
        resolver.current = { resolve };
        setPending({ action, reason });
      }),
    [],
  );

  const run = useCallback(
    async <T,>(action: string, attempt: (token?: string) => Promise<T>, reason?: string): Promise<T | null> => {
      try {
        return await attempt();
      } catch (error) {
        if (!(error instanceof ApiError) || error.code !== "approval_required") throw error;
        const token = await ask(action, reason);
        if (!token) return null;
        return attempt(token);
      }
    },
    [ask],
  );

  const finish = (token: string | null) => {
    resolver.current?.resolve(token);
    resolver.current = null;
    setPending(null);
  };

  const dialog = (
    <ApprovalDialog
      open={pending !== null}
      action={pending?.action ?? ""}
      reason={pending?.reason}
      onApproved={(token) => finish(token)}
      onCancel={() => finish(null)}
    />
  );
  return { run, ask, dialog };
}
