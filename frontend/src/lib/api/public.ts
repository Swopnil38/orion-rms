"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap, type Schemas } from "./client";

/**
 * Unauthenticated guest endpoints (FOH-05 booking widget, FOH-06 QR table page, GST-05 feedback and
 * unsubscribe) and the staff side of guest orders (FOH-06). Public requests are keyed by a location
 * slug or a signed token from the link; there is no session behind them.
 */

export type PublicLocation = Schemas["PublicLocation"];
export type PublicAvailability = Schemas["PublicAvailability"];
export type Booking = Schemas["Booking"];
export type BookingResult = Schemas["BookingResult"];
export type BookIn = Schemas["BookInRequest"];
export type Deposit = Schemas["Deposit"];
export type TableInfo = Schemas["TableInfo"];
export type PublicMenu = Schemas["PublicMenu"];
export type MenuItem = Schemas["MenuItem"];
export type MenuGroup = Schemas["MenuGroup"];
export type CartIn = Schemas["CartRequest"];
export type GuestOrder = Schemas["GuestOrder"];
export type TableCheck = Schemas["TableCheck"];
export type GuestCheck = Schemas["GuestCheck"];
export type GuestPayment = Schemas["GuestPayment"];
export type GuestPaymentResult = Schemas["GuestPaymentResult"];
export type GuestReceipt = Schemas["GuestReceipt"];
export type StaffGuestOrder = Schemas["StaffGuestOrder"];
export type SurveyInfo = Schemas["SurveyInfo"];
export type UnsubscribeInfo = Schemas["UnsubscribeInfo"];

export const publicKeys = {
  location: (slug: string) => ["public", "location", slug] as const,
  availability: (slug: string, date: string, party: number) => ["public", "availability", slug, date, party] as const,
  booking: (token: string) => ["public", "booking", token] as const,
  table: (token: string) => ["public", "table", token] as const,
  menu: (token: string, allergens: string, dietary: string) => ["public", "menu", token, allergens, dietary] as const,
  check: (token: string) => ["public", "check", token] as const,
  order: (token: string, clientId: string) => ["public", "order", token, clientId] as const,
  receipt: (token: string, paymentId: string) => ["public", "receipt", token, paymentId] as const,
  survey: (token: string) => ["public", "survey", token] as const,
  unsubscribe: (token: string) => ["public", "unsubscribe", token] as const,
  guestOrders: (loc: string) => ["locations", loc, "guest-orders"] as const,
};

/** A link that no longer works (expired, rotated, canceled) never heals by retrying. */
const noRetry = { retry: false } as const;

// --- Online booking (FOH-05) ---

export function usePublicLocation(slug: string) {
  return useQuery({
    queryKey: publicKeys.location(slug),
    ...noRetry,
    queryFn: async () => unwrap(await api.GET("/api/v1/public/locations/{slug}", { params: { path: { slug } } })),
  });
}

export function usePublicAvailability(slug: string, date: string, partySize: number, enabled = true) {
  return useQuery({
    queryKey: publicKeys.availability(slug, date, partySize),
    enabled: enabled && Boolean(date) && partySize > 0,
    ...noRetry,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/public/locations/{slug}/availability", {
          params: { path: { slug }, query: { date, party_size: partySize } },
        }),
      ),
  });
}

/** `attemptKey` is stable for one filled-in form, so a double tap or a retry books once. */
export function useBook(slug: string) {
  return useMutation({
    mutationFn: async ({ body, attemptKey }: { body: BookIn; attemptKey: string }) =>
      unwrap(
        await api.POST("/api/v1/public/locations/{slug}/bookings", {
          params: { path: { slug } },
          body,
          headers: { "Idempotency-Key": attemptKey },
        }),
      ),
  });
}

export function usePublicBooking(token: string) {
  return useQuery({
    queryKey: publicKeys.booking(token),
    ...noRetry,
    queryFn: async () => unwrap(await api.GET("/api/v1/public/bookings/{token}", { params: { path: { token } } })),
  });
}

export function useCancelBooking(token: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async () =>
      unwrap(await api.POST("/api/v1/public/bookings/{token}/cancel", { params: { path: { token } } })),
    onSuccess: (booking) => queryClient.setQueryData(publicKeys.booking(token), booking),
  });
}

export function useChangeBooking(token: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (body: Schemas["ModifyBookingInRequest"]) =>
      unwrap(await api.POST("/api/v1/public/bookings/{token}/change", { params: { path: { token } }, body })),
    onSuccess: (result) => queryClient.setQueryData(publicKeys.booking(token), result.booking),
  });
}

export function useDepositSession(token: string, enabled: boolean) {
  return useQuery({
    queryKey: ["public", "deposit", token],
    enabled,
    ...noRetry,
    staleTime: Infinity,
    queryFn: async () =>
      unwrap(await api.POST("/api/v1/public/bookings/{token}/deposit", { params: { path: { token } } })),
  });
}

export function useConfirmDeposit(token: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async () =>
      unwrap(await api.POST("/api/v1/public/bookings/{token}/deposit/confirm", { params: { path: { token } } })),
    onSuccess: (booking) => queryClient.setQueryData(publicKeys.booking(token), booking),
  });
}

// --- QR table ordering and pay (FOH-06) ---

export function usePublicTable(token: string) {
  return useQuery({
    queryKey: publicKeys.table(token),
    // The table can be seated, or ordering switched on, while the guest is reading the menu.
    refetchInterval: 15_000,
    queryFn: async () => unwrap(await api.GET("/api/v1/public/tables/{token}", { params: { path: { token } } })),
  });
}

/** Allergens to avoid and dietary tags to require are filtered on the server (FOH-06 AC). */
export function usePublicTableMenu(token: string, allergens: readonly string[], dietary: readonly string[]) {
  const a = [...allergens].sort().join(",");
  const d = [...dietary].sort().join(",");
  return useQuery({
    queryKey: publicKeys.menu(token, a, d),
    ...noRetry,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/public/tables/{token}/menu", {
          params: { path: { token }, query: { allergens: a || undefined, dietary: d || undefined } },
        }),
      ),
  });
}

/** `client_id` is chosen when the cart is built: the same id on a retry returns the first order. */
export function usePlaceGuestOrder(token: string) {
  return useMutation({
    mutationFn: async (body: CartIn) =>
      unwrap(
        await api.POST("/api/v1/public/tables/{token}/orders", {
          params: { path: { token } },
          body,
          headers: { "Idempotency-Key": body.client_id },
        }),
      ),
  });
}

/** Polls until staff confirm or decline the cart. */
export function useGuestOrderStatus(token: string, clientId: string | null) {
  return useQuery({
    queryKey: publicKeys.order(token, clientId ?? ""),
    enabled: Boolean(clientId),
    refetchInterval: (query) => (query.state.data?.status === "pending" ? 3000 : false),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/public/tables/{token}/orders/{client_id}", {
          params: { path: { token, client_id: clientId ?? "" } },
        }),
      ),
  });
}

export function usePublicTableCheck(token: string, enabled = true) {
  return useQuery({
    queryKey: publicKeys.check(token),
    enabled,
    refetchInterval: 10_000,
    queryFn: async () => unwrap(await api.GET("/api/v1/public/tables/{token}/check", { params: { path: { token } } })),
  });
}

export function useStartGuestPayment(token: string) {
  return useMutation({
    mutationFn: async (body: Schemas["GuestPaymentInRequest"]) =>
      unwrap(
        await api.POST("/api/v1/public/tables/{token}/payments", {
          params: { path: { token } },
          body,
          headers: { "Idempotency-Key": body.client_id },
        }),
      ),
  });
}

export function useConfirmGuestPayment(token: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (paymentId: string) =>
      unwrap(
        await api.POST("/api/v1/public/tables/{token}/payments/{payment_id}/confirm", {
          params: { path: { token, payment_id: paymentId } },
        }),
      ),
    onSettled: () => void queryClient.invalidateQueries({ queryKey: publicKeys.check(token) }),
  });
}

export function useGuestReceipt(token: string, paymentId: string | null) {
  return useQuery({
    queryKey: publicKeys.receipt(token, paymentId ?? ""),
    enabled: Boolean(paymentId),
    ...noRetry,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/public/tables/{token}/payments/{payment_id}/receipt", {
          params: { path: { token, payment_id: paymentId ?? "" } },
        }),
      ),
  });
}

export function useEmailGuestReceipt(token: string, paymentId: string) {
  return useMutation({
    mutationFn: async (email: string) =>
      unwrap(
        await api.POST("/api/v1/public/tables/{token}/payments/{payment_id}/receipt/email", {
          params: { path: { token, payment_id: paymentId } },
          body: { email },
        }),
      ),
  });
}

// --- Staff: confirm or decline guest orders (FOH-06) ---

export function useGuestOrders(loc: string, enabled = true) {
  return useQuery({
    queryKey: publicKeys.guestOrders(loc),
    enabled,
    refetchInterval: 5000,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/guest-orders", {
          params: { path: { location_id: loc }, query: { status: "pending" } },
        }),
      ),
  });
}

export function useDecideGuestOrder(loc: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ orderId, decision }: { orderId: string; decision: "confirm" | "reject" }) => {
      const params = { params: { path: { location_id: loc, order_id: orderId } } };
      return unwrap(
        decision === "confirm"
          ? await api.POST("/api/v1/locations/{location_id}/guest-orders/{order_id}/confirm", params)
          : await api.POST("/api/v1/locations/{location_id}/guest-orders/{order_id}/reject", params),
      );
    },
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: publicKeys.guestOrders(loc) });
      void queryClient.invalidateQueries({ queryKey: ["pos", loc] });
    },
  });
}

// --- Feedback and unsubscribe (GST-05) ---

export function usePublicSurvey(token: string) {
  return useQuery({
    queryKey: publicKeys.survey(token),
    ...noRetry,
    queryFn: async () => unwrap(await api.GET("/api/v1/public/feedback/{token}", { params: { path: { token } } })),
  });
}

export function useSubmitSurvey(token: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (body: Schemas["SurveyAnswerRequest"]) =>
      unwrap(await api.POST("/api/v1/public/feedback/{token}", { params: { path: { token } }, body })),
    onSuccess: (info) => queryClient.setQueryData(publicKeys.survey(token), info),
  });
}

export function usePublicUnsubscribe(token: string) {
  return useQuery({
    queryKey: publicKeys.unsubscribe(token),
    ...noRetry,
    queryFn: async () => unwrap(await api.GET("/api/v1/public/unsubscribe/{token}", { params: { path: { token } } })),
  });
}

export function useUnsubscribe(token: string) {
  return useMutation({
    mutationFn: async () =>
      unwrap(await api.POST("/api/v1/public/unsubscribe/{token}", { params: { path: { token } } })),
  });
}
