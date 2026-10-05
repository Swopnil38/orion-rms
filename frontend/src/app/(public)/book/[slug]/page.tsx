import { BookingWidget } from "@/components/public/booking-widget";

export default async function BookPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  return <BookingWidget slug={slug} />;
}
