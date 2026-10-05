import { execFileSync } from "node:child_process";
import { createHmac } from "node:crypto";
import { join } from "node:path";

/**
 * Runs a Django shell snippet against the same database the e2e backend uses (DATABASE_URL in the
 * environment). Used only for what a journey cannot do through the UI: a survey link and an unsubscribe
 * link normally arrive by email or text, so the test mints one the way the mailer would.
 */
export function backendShell(code: string): string {
  return execFileSync("uv", ["run", "python", "manage.py", "shell", "-c", code], {
    cwd: join(__dirname, "..", "..", "backend"),
    env: process.env,
    encoding: "utf8",
  });
}

function marker(output: string, name: string): string {
  const line = output.split("\n").find((l) => l.startsWith(`${name}=`));
  if (!line) throw new Error(`backend shell printed no ${name}:\n${output}`);
  return line.slice(name.length + 1).trim();
}

/** A survey link the way a "How was your visit?" email carries it: a sent, unanswered feedback request. */
export function mintSurveyToken(): string {
  const out = backendShell(`
import uuid
from django.utils import timezone
from apps.core.crypto import new_token
from apps.engagement import selectors
from apps.engagement.models import Feedback, FeedbackStatus
from apps.tenancy.models import Location
loc = Location.objects.get(name="Demo Bistro Downtown")
token = new_token()
Feedback.objects.create(organization_id=loc.organization_id, location=loc, check_id=uuid.uuid4(),
    status=FeedbackStatus.SENT, send_after=timezone.now(), sent_at=timezone.now(),
    token_digest=selectors.feedback_digest(token))
print("TOKEN=" + token)
`);
  return marker(out, "TOKEN");
}

/** The unsubscribe token a marketing email footer carries. */
export function mintUnsubscribeToken(channel: "email" | "sms", address: string): string {
  const out = backendShell(`
from apps.engagement import campaign_services
from apps.tenancy.models import Location
loc = Location.objects.get(name="Demo Bistro Downtown")
link = campaign_services.unsubscribe_link(organization_id=loc.organization_id, channel="${channel}", address="${address}")
print("LINK=" + link)
`);
  return marker(out, "LINK").split("/").pop() ?? "";
}

/** Rows the guest's answer wrote, for asserting that a tap on the page reached the database. */
export function surveyRow(token: string): { rating: number | null; comment: string; status: string } {
  const out = backendShell(`
from apps.engagement import selectors
r = selectors.feedback_by_token("${token}")
print("ROW=" + str(r.rating) + "|" + r.status + "|" + r.comment.replace("\\n", " "))
`);
  const [rating, status, ...comment] = marker(out, "ROW").split("|");
  return { rating: rating === "None" ? null : Number(rating), status: status ?? "", comment: comment.join("|") };
}

export interface AssistantDraftRow {
  status: string;
  source: string;
  kind: string;
  decidedBy: number | null;
  requestedBy: number | null;
  shiftId: string | null;
  shiftCreatedBy: number | null;
}

/**
 * The newest ORION Assistant draft that proposes a shift starting on `day` (local date), and, once
 * approved, the shift it created. For asserting who the owning service acted as.
 */
export function assistantShiftDraft(day: string): AssistantDraftRow {
  const out = backendShell(`
import json
from apps.intelligence.models import Recommendation
from apps.staff.models import Shift
r = Recommendation.objects.filter(source="assistant", payload__starts_at__startswith="${day}").order_by("-created_at").first()
shift_id = (r.result or {}).get("shift_id") if r else None
shift = Shift.objects.filter(pk=shift_id).first() if shift_id else None
print("ROW=" + json.dumps({
    "status": r.status, "source": r.source, "kind": r.kind, "decidedBy": r.decided_by_id,
    "requestedBy": (r.evidence or {}).get("requested_by"), "shiftId": shift_id,
    "shiftCreatedBy": shift.created_by_id if shift else None,
} if r else {}))
`);
  const row = JSON.parse(marker(out, "ROW")) as Partial<AssistantDraftRow>;
  if (!row.status) throw new Error(`no assistant draft for ${day}`);
  return row as AssistantDraftRow;
}

/** The gateway intent of the newest online card payment still waiting for the guest to confirm. */
export function pendingOnlineIntent(): string {
  const out = backendShell(`
from apps.payments.models import Payment
p = Payment.objects.filter(reader_id="online", status="pending").order_by("-created_at").first()
print("INTENT=" + (p.provider_intent_id if p else ""))
`);
  const intent = marker(out, "INTENT");
  if (!intent) throw new Error("no pending online payment");
  return intent;
}

/**
 * What Stripe sends once the guest's card is confirmed: a signed `payment_intent.succeeded` event for the
 * intent. The demo gateway cannot be completed from a browser, so the journey plays the gateway.
 */
export function signedIntentSucceeded(intentId: string): { body: string; signature: string } {
  const body = JSON.stringify({
    id: `evt_e2e_${intentId}`,
    type: "payment_intent.succeeded",
    data: { object: { id: intentId } },
  });
  const secret = process.env.ORION_FAKE_WEBHOOK_SECRET ?? "fake-webhook-secret";
  const ts = Math.floor(Date.now() / 1000);
  const mac = createHmac("sha256", secret).update(`${ts}.${body}`).digest("hex");
  return { body, signature: `t=${ts},v1=${mac}` };
}

/**
 * The e2e stack runs no Celery worker, so queued background work is run here the way a worker would:
 * stored gateway events are applied, and the loyalty points of the named guest's closed checks are posted.
 * Both are idempotent, so this is harmless when a worker has already done the work.
 */
export function runBackgroundWork(guestLastName: string): { points: number; balance: number; checkNumber: number } {
  const out = backendShell(`
from apps.guests.models import Guest
from apps.engagement import services
from apps.engagement.models import LoyaltyAccount
from apps.integrations.models import WebhookEvent
from apps.orders.models import Check
from apps.payments.tasks import process_stripe_event
for row in WebhookEvent.objects.filter(provider="stripe", processed_at__isnull=True):
    process_stripe_event(str(row.id))
guest = Guest.objects.get(last_name="${guestLastName}")
check = Check.objects.filter(guest_id=guest.id, status="closed").order_by("-closed_at").first()
posted = services.sync_check_earn(organization_id=guest.organization_id, check_id=check.id) if check else 0
account = LoyaltyAccount.objects.filter(guest_id=guest.id).first()
print("WORK=" + "|".join(map(str, [posted, account.balance if account else 0, check.number if check else 0])))
`);
  const [points, balance, checkNumber] = marker(out, "WORK").split("|").map(Number);
  return { points: points ?? 0, balance: balance ?? 0, checkNumber: checkNumber ?? 0 };
}
