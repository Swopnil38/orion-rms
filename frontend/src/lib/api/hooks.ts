"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ApiError, api, unwrap, type Schemas } from "./client";

export type Session = Schemas["Session"];
export type LocationAccess = Schemas["LocationAccess"];
export type Device = Schemas["Device"];
export type DeviceKind = Schemas["DeviceKindEnum"];

export const queryKeys = {
  session: ["session"] as const,
  currentDevice: ["devices", "current"] as const,
  devices: (locationId: string) => ["locations", locationId, "devices"] as const,
};

/** The current session, or null when signed out (401). */
export function useSession() {
  return useQuery({
    queryKey: queryKeys.session,
    queryFn: async (): Promise<Session | null> => {
      try {
        return unwrap(await api.GET("/api/v1/auth/session"));
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) return null;
        throw error;
      }
    },
    staleTime: 30_000,
  });
}

export function useLogin() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (body: Schemas["LoginRequest"]) => unwrap(await api.POST("/api/v1/auth/login", { body })),
    onSuccess: (session) => queryClient.setQueryData(queryKeys.session, session),
  });
}

export function useMfaVerify() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (body: Schemas["MfaCodeRequest"]) => unwrap(await api.POST("/api/v1/auth/mfa/verify", { body })),
    onSuccess: (session) => queryClient.setQueryData(queryKeys.session, session),
  });
}

export function useMfaEnroll() {
  return useMutation({
    mutationFn: async () => unwrap(await api.POST("/api/v1/auth/mfa/enroll")),
  });
}

export function useMfaEnrollConfirm() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (body: Schemas["MfaConfirmRequest"]) =>
      unwrap(await api.POST("/api/v1/auth/mfa/enroll/confirm", { body })),
    onSuccess: (confirmed) => queryClient.setQueryData(queryKeys.session, confirmed.session),
  });
}

export function usePinLogin() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (pin: string) => unwrap(await api.POST("/api/v1/auth/pin-login", { body: { pin } })),
    onSuccess: (session) => queryClient.setQueryData(queryKeys.session, session),
  });
}

export function useLogout() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      const result = await api.POST("/api/v1/auth/logout");
      if (!result.response.ok && result.response.status !== 401) unwrap(result);
    },
    onSuccess: () => {
      queryClient.setQueryData(queryKeys.session, null);
      void queryClient.invalidateQueries();
    },
  });
}

export function usePasswordResetRequest() {
  return useMutation({
    mutationFn: async (email: string) => unwrap(await api.POST("/api/v1/auth/password-reset", { body: { email } })),
  });
}

export function usePasswordResetConfirm() {
  return useMutation({
    mutationFn: async (body: Schemas["PasswordResetConfirmRequest"]) =>
      unwrap(await api.POST("/api/v1/auth/password-reset/confirm", { body })),
  });
}

/** The registered device this browser is, or null when it is not registered (404). */
export function useCurrentDevice() {
  return useQuery({
    queryKey: queryKeys.currentDevice,
    queryFn: async () => {
      try {
        return unwrap(await api.GET("/api/v1/devices/current"));
      } catch (error) {
        if (error instanceof ApiError && error.status === 404) return null;
        throw error;
      }
    },
  });
}

export function useRegisterDevice() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (body: Schemas["DeviceRegisterRequest"]) =>
      unwrap(await api.POST("/api/v1/devices/register", { body })),
    onSuccess: (device) => queryClient.setQueryData(queryKeys.currentDevice, device),
  });
}

export function useDevices(locationId: string) {
  return useQuery({
    queryKey: queryKeys.devices(locationId),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/devices", {
          params: { path: { location_id: locationId } },
        }),
      ),
  });
}

export function useIssueDeviceCode(locationId: string) {
  return useMutation({
    mutationFn: async (kind: DeviceKind) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/devices/codes", {
          params: { path: { location_id: locationId } },
          body: { kind },
        }),
      ),
  });
}

export function useRevokeDevice(locationId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (deviceId: string) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/devices/{device_id}/revoke", {
          params: { path: { location_id: locationId, device_id: deviceId } },
        }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.devices(locationId) }),
  });
}
