import { TableOrdering } from "@/components/public/table-ordering";
import { decodeToken } from "@/lib/public/params";

export default async function TablePage({ params }: { params: Promise<{ token: string }> }) {
  const { token } = await params;
  return <TableOrdering token={decodeToken(token)} />;
}
