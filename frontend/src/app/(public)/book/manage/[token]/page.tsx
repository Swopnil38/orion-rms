import { BookingManage } from "@/components/public/booking-manage";
import { decodeToken } from "@/lib/public/params";

export default async function ManageBookingPage({ params }: { params: Promise<{ token: string }> }) {
  const { token } = await params;
  return <BookingManage token={decodeToken(token)} />;
}
