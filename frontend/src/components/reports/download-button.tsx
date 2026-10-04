"use client";

import { DownloadSimpleIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";

import { toast } from "@/components/ui/toast";
import { Button } from "@/components/ui/button";
import { ApiError } from "@/lib/api/client";
import { useReportDownload, type ReportDownload } from "@/lib/api/reports";
import { useSurface } from "@/lib/surface";

/** Downloads one export; shows a spinner while it runs and a toast if it fails (FIN-03). */
export function DownloadButton({
  target,
  label,
  accessibleLabel,
  variant = "secondary",
}: {
  target: ReportDownload;
  label: string;
  accessibleLabel?: string;
  variant?: "secondary" | "ghost" | "primary";
}) {
  const t = useTranslations("reportsCommon");
  const tc = useTranslations("common");
  const { location } = useSurface();
  const download = useReportDownload(location.id);
  return (
    <Button
      size="sm"
      variant={variant}
      aria-label={accessibleLabel}
      loading={download.isPending}
      icon={<DownloadSimpleIcon aria-hidden className="size-4" />}
      onClick={() =>
        download.mutate(target, {
          onError: (error) =>
            toast({
              tone: "error",
              title: t("downloadFailed"),
              description: error instanceof ApiError ? error.message : tc("errorGeneric"),
            }),
        })
      }
    >
      {label}
    </Button>
  );
}
