"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap, type Schemas } from "./client";

export type AppNotification = Schemas["Notification"];
export type NotificationList = Schemas["NotificationList"];

export const notificationKeys = { list: ["notifications"] as const };

/** PLT-06: the signed-in user's notification center, refreshed every 30 s and on focus. */
export function useNotifications() {
  return useQuery({
    queryKey: notificationKeys.list,
    queryFn: async () => unwrap(await api.GET("/api/v1/notifications")),
    refetchInterval: 30_000,
    refetchOnWindowFocus: true,
  });
}

/** Marks the given notifications read, or all of them when ``ids`` is omitted. */
export function useMarkNotificationsRead() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (ids?: string[]) =>
      unwrap(await api.POST("/api/v1/notifications/read", { body: ids ? { ids } : {} })),
    onMutate: async (ids) => {
      await queryClient.cancelQueries({ queryKey: notificationKeys.list });
      const previous = queryClient.getQueryData<NotificationList>(notificationKeys.list);
      if (previous) {
        const now = new Date().toISOString();
        const results = previous.results.map((n) =>
          !n.read_at && (!ids || ids.includes(n.id)) ? { ...n, read_at: now } : n,
        );
        queryClient.setQueryData<NotificationList>(notificationKeys.list, {
          unread: results.filter((n) => !n.read_at).length,
          results,
        });
      }
      return { previous };
    },
    onError: (_error, _ids, context) => {
      if (context?.previous) queryClient.setQueryData(notificationKeys.list, context.previous);
    },
    onSettled: () => queryClient.invalidateQueries({ queryKey: notificationKeys.list }),
  });
}
