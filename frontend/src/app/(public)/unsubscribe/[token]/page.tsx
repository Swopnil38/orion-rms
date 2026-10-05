import { UnsubscribePage } from "@/components/public/unsubscribe-page";
import { decodeToken } from "@/lib/public/params";

export default async function UnsubscribeRoute({ params }: { params: Promise<{ token: string }> }) {
  const { token } = await params;
  return <UnsubscribePage token={decodeToken(token)} />;
}
