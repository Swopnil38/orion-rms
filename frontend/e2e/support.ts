import { execFileSync } from "node:child_process";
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
