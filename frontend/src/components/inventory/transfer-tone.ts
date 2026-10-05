import type { BadgeProps } from "@/components/ui/badge";
import type { TransferStatus } from "@/lib/api/transfers";

export const TRANSFER_TONE: Record<TransferStatus, NonNullable<BadgeProps["tone"]>> = {
  draft: "neutral",
  sent: "info",
  received: "success",
  cancelled: "neutral",
};
