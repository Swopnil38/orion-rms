import { FeedbackPage } from "@/components/public/feedback-page";
import { decodeToken } from "@/lib/public/params";

export default async function FeedbackRoute({ params }: { params: Promise<{ token: string }> }) {
  const { token } = await params;
  return <FeedbackPage token={decodeToken(token)} />;
}
