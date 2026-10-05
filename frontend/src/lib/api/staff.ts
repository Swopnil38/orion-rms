"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap, type Schemas } from "./client";
import { saveBlob } from "./reports";

export type Employee = Schemas["Employee"];
export type WageRate = Schemas["WageRate"];
export type Certification = Schemas["Certification"];
export type StaffDocument = Schemas["Document"];
export type LaborSettings = Schemas["LaborSettings"];
export type Me = Schemas["Me"];
export type AvailabilityRow = Schemas["AvailabilityRow"];
export type TimeOff = Schemas["TimeOff"];
export type Week = Schemas["Week"];
export type Shift = Schemas["Shift"];
export type ShiftTemplate = Schemas["Template"];
export type Swap = Schemas["Swap"];
export type TimeEntry = Schemas["TimeEntry"];
export type TimesheetRow = Schemas["TimesheetRow"];
export type ClockAction = Schemas["ClockActionEnum"];
export type ShiftInput = Schemas["ShiftRequest"];
export type TemplateInput = Schemas["TemplateRequest"];
export type ProfileInput = Schemas["ProfileRequest"];

export const staffKeys = {
  all: (loc: string) => ["locations", loc, "staff"] as const,
  employees: (loc: string) => ["locations", loc, "staff", "employees"] as const,
  documents: (loc: string, userId: number) => ["locations", loc, "staff", "documents", userId] as const,
  labor: (loc: string) => ["locations", loc, "staff", "labor-settings"] as const,
  me: (loc: string) => ["locations", loc, "staff", "me"] as const,
  availability: (loc: string) => ["locations", loc, "staff", "availability"] as const,
  timeOff: (loc: string, all: boolean) => ["locations", loc, "staff", "time-off", all] as const,
  timeOffAll: (loc: string) => ["locations", loc, "staff", "time-off"] as const,
  schedule: (loc: string, week: string) => ["locations", loc, "staff", "schedule", week] as const,
  schedules: (loc: string) => ["locations", loc, "staff", "schedule"] as const,
  templates: (loc: string) => ["locations", loc, "staff", "templates"] as const,
  swaps: (loc: string) => ["locations", loc, "staff", "swaps"] as const,
  entries: (loc: string, day: string) => ["locations", loc, "staff", "time-entries", day] as const,
  entriesAll: (loc: string) => ["locations", loc, "staff", "time-entries"] as const,
  timesheet: (loc: string, week: string) => ["locations", loc, "staff", "timesheet", week] as const,
  timesheets: (loc: string) => ["locations", loc, "staff", "timesheet"] as const,
};

const path = (loc: string) => ({ path: { location_id: loc } });

// --- Employees (STF-01) ---------------------------------------------------------------------------

export function useEmployees(loc: string, enabled = true) {
  return useQuery({
    queryKey: staffKeys.employees(loc),
    queryFn: async () =>
      unwrap(await api.GET("/api/v1/locations/{location_id}/staff/employees", { params: path(loc) })),
    enabled,
  });
}

export function useSaveProfile(loc: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ userId, body }: { userId: number; body: ProfileInput }) =>
      unwrap(
        await api.PUT("/api/v1/locations/{location_id}/staff/employees/{user_id}", {
          params: { path: { location_id: loc, user_id: userId } },
          body,
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: staffKeys.employees(loc) }),
  });
}

export function useSetWage(loc: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ userId, body }: { userId: number; body: Schemas["WageRateRequest"] }) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/staff/employees/{user_id}/wages", {
          params: { path: { location_id: loc, user_id: userId } },
          body,
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: staffKeys.employees(loc) }),
  });
}

export function useSaveCertification(loc: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({
      userId,
      certId,
      body,
    }: {
      userId: number;
      certId?: string;
      body: Schemas["CertificationRequest"];
    }) =>
      certId
        ? unwrap(
            await api.PUT("/api/v1/locations/{location_id}/staff/certifications/{cert_id}", {
              params: { path: { location_id: loc, cert_id: certId } },
              body,
            }),
          )
        : unwrap(
            await api.POST("/api/v1/locations/{location_id}/staff/employees/{user_id}/certifications", {
              params: { path: { location_id: loc, user_id: userId } },
              body,
            }),
          ),
    onSuccess: () => qc.invalidateQueries({ queryKey: staffKeys.employees(loc) }),
  });
}

export function useDeleteCertification(loc: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (certId: string) =>
      unwrap(
        await api.DELETE("/api/v1/locations/{location_id}/staff/certifications/{cert_id}", {
          params: { path: { location_id: loc, cert_id: certId } },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: staffKeys.employees(loc) }),
  });
}

export function useDocuments(loc: string, userId: number, enabled = true) {
  return useQuery({
    queryKey: staffKeys.documents(loc, userId),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/staff/employees/{user_id}/documents", {
          params: { path: { location_id: loc, user_id: userId } },
        }),
      ),
    enabled,
  });
}

export function useUploadDocument(loc: string, userId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ file, name }: { file: File; name: string }) => {
      const form = new FormData();
      form.append("file", file);
      if (name) form.append("name", name);
      return unwrap(
        await api.POST("/api/v1/locations/{location_id}/staff/employees/{user_id}/documents", {
          params: { path: { location_id: loc, user_id: userId } },
          // The typed body only describes the fields; the multipart payload is built above.
          body: { file: "", name },
          bodySerializer: () => form,
        }),
      );
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: staffKeys.documents(loc, userId) }),
  });
}

export function useDownloadDocument(loc: string) {
  return useMutation({
    mutationFn: async (doc: StaffDocument) => {
      const blob = unwrap(
        await api.GET("/api/v1/locations/{location_id}/staff/documents/{document_id}", {
          params: { path: { location_id: loc, document_id: doc.id } },
          parseAs: "blob",
        }),
      );
      saveBlob(blob, doc.name);
    },
  });
}

export function useDeleteDocument(loc: string, userId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (documentId: string) =>
      unwrap(
        await api.DELETE("/api/v1/locations/{location_id}/staff/documents/{document_id}", {
          params: { path: { location_id: loc, document_id: documentId } },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: staffKeys.documents(loc, userId) }),
  });
}

export function useLaborSettings(loc: string) {
  return useQuery({
    queryKey: staffKeys.labor(loc),
    queryFn: async () =>
      unwrap(await api.GET("/api/v1/locations/{location_id}/staff/labor-settings", { params: path(loc) })),
  });
}

export function useUpdateLaborSettings(loc: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: Schemas["LaborSettingsRequest"]) =>
      unwrap(await api.PUT("/api/v1/locations/{location_id}/staff/labor-settings", { params: path(loc), body })),
    onSuccess: (data) => qc.setQueryData(staffKeys.labor(loc), data),
  });
}

// --- Me (Staff app) -------------------------------------------------------------------------------

export function useMe(loc: string) {
  return useQuery({
    queryKey: staffKeys.me(loc),
    queryFn: async () => unwrap(await api.GET("/api/v1/locations/{location_id}/staff/me", { params: path(loc) })),
  });
}

export function useMyAvailability(loc: string) {
  return useQuery({
    queryKey: staffKeys.availability(loc),
    queryFn: async () =>
      unwrap(await api.GET("/api/v1/locations/{location_id}/staff/me/availability", { params: path(loc) })),
  });
}

export function useSetAvailability(loc: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (rows: AvailabilityRow[]) =>
      unwrap(
        await api.PUT("/api/v1/locations/{location_id}/staff/me/availability", { params: path(loc), body: { rows } }),
      ),
    onSuccess: (data) => qc.setQueryData(staffKeys.availability(loc), data),
  });
}

export function useClock(loc: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: Schemas["ClockRequest"]) =>
      unwrap(await api.POST("/api/v1/locations/{location_id}/staff/clock", { params: path(loc), body })),
    onSuccess: (data) => {
      qc.setQueryData(staffKeys.me(loc), data);
      void qc.invalidateQueries({ queryKey: staffKeys.entriesAll(loc) });
    },
  });
}

// --- Time off (STF-02) ----------------------------------------------------------------------------

export function useTimeOff(loc: string, all: boolean) {
  return useQuery({
    queryKey: staffKeys.timeOff(loc, all),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/staff/time-off", {
          params: { path: { location_id: loc }, query: all ? { all: true } : {} },
        }),
      ),
  });
}

export function useRequestTimeOff(loc: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: Schemas["TimeOffRequest"]) =>
      unwrap(await api.POST("/api/v1/locations/{location_id}/staff/time-off", { params: path(loc), body })),
    onSuccess: () => qc.invalidateQueries({ queryKey: staffKeys.timeOffAll(loc) }),
  });
}

export function useDecideTimeOff(loc: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, approve }: { id: string; approve: boolean }) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/staff/time-off/{request_id}/decide", {
          params: { path: { location_id: loc, request_id: id } },
          body: { approve },
        }),
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: staffKeys.timeOffAll(loc) });
      void qc.invalidateQueries({ queryKey: staffKeys.schedules(loc) });
    },
  });
}

export function useCancelTimeOff(loc: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/staff/time-off/{request_id}/cancel", {
          params: { path: { location_id: loc, request_id: id } },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: staffKeys.timeOffAll(loc) }),
  });
}

// --- Schedule (STF-03) ----------------------------------------------------------------------------

export function useSchedule(loc: string, week: string) {
  return useQuery({
    queryKey: staffKeys.schedule(loc, week),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/staff/schedule", {
          params: { path: { location_id: loc }, query: { week } },
        }),
      ),
  });
}

function useWeekMutation<TVars>(loc: string, fn: (vars: TVars) => Promise<Week>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: (week) => {
      qc.setQueryData(staffKeys.schedule(loc, week.week_start), week);
      void qc.invalidateQueries({ queryKey: staffKeys.me(loc) });
    },
  });
}

export function useCopyWeek(loc: string) {
  return useWeekMutation(loc, async (body: Schemas["CopyWeekRequest"]) =>
    unwrap(await api.POST("/api/v1/locations/{location_id}/staff/schedule/copy", { params: path(loc), body })),
  );
}

export function useSetForecast(loc: string) {
  return useWeekMutation(loc, async (body: Schemas["ForecastRequest"]) =>
    unwrap(await api.POST("/api/v1/locations/{location_id}/staff/schedule/forecast", { params: path(loc), body })),
  );
}

export function usePublishWeek(loc: string) {
  return useWeekMutation(loc, async (week: string) =>
    unwrap(
      await api.POST("/api/v1/locations/{location_id}/staff/schedule/publish", {
        params: path(loc),
        body: { week },
      }),
    ),
  );
}

export function useApplyTemplates(loc: string) {
  return useWeekMutation(loc, async (week: string) =>
    unwrap(
      await api.POST("/api/v1/locations/{location_id}/staff/schedule/apply-templates", {
        params: path(loc),
        body: { week },
      }),
    ),
  );
}

export function useSaveShift(loc: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, body }: { id?: string; body: ShiftInput }) =>
      id
        ? unwrap(
            await api.PUT("/api/v1/locations/{location_id}/staff/shifts/{shift_id}", {
              params: { path: { location_id: loc, shift_id: id } },
              body,
            }),
          )
        : unwrap(await api.POST("/api/v1/locations/{location_id}/staff/shifts", { params: path(loc), body })),
    // Conflicts and labor cost are computed for the whole week, so refetch it.
    onSuccess: () => qc.invalidateQueries({ queryKey: staffKeys.schedules(loc) }),
  });
}

export function useDeleteShift(loc: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) =>
      unwrap(
        await api.DELETE("/api/v1/locations/{location_id}/staff/shifts/{shift_id}", {
          params: { path: { location_id: loc, shift_id: id } },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: staffKeys.schedules(loc) }),
  });
}

export function useTemplates(loc: string, enabled = true) {
  return useQuery({
    queryKey: staffKeys.templates(loc),
    queryFn: async () =>
      unwrap(await api.GET("/api/v1/locations/{location_id}/staff/templates", { params: path(loc) })),
    enabled,
  });
}

export function useSaveTemplate(loc: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, body }: { id?: string; body: TemplateInput }) =>
      id
        ? unwrap(
            await api.PUT("/api/v1/locations/{location_id}/staff/templates/{template_id}", {
              params: { path: { location_id: loc, template_id: id } },
              body,
            }),
          )
        : unwrap(await api.POST("/api/v1/locations/{location_id}/staff/templates", { params: path(loc), body })),
    onSuccess: () => qc.invalidateQueries({ queryKey: staffKeys.templates(loc) }),
  });
}

export function useDeleteTemplate(loc: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) =>
      unwrap(
        await api.DELETE("/api/v1/locations/{location_id}/staff/templates/{template_id}", {
          params: { path: { location_id: loc, template_id: id } },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: staffKeys.templates(loc) }),
  });
}

// --- Swaps and open shifts (STF-04) ---------------------------------------------------------------

export function useSwaps(loc: string) {
  return useQuery({
    queryKey: staffKeys.swaps(loc),
    queryFn: async () => unwrap(await api.GET("/api/v1/locations/{location_id}/staff/swaps", { params: path(loc) })),
  });
}

function useSwapMutation<TVars>(loc: string, fn: (vars: TVars) => Promise<Swap>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: staffKeys.swaps(loc) });
      void qc.invalidateQueries({ queryKey: staffKeys.schedules(loc) });
      void qc.invalidateQueries({ queryKey: staffKeys.me(loc) });
    },
  });
}

export function useOfferShift(loc: string) {
  return useSwapMutation(loc, async (shiftId: string) =>
    unwrap(
      await api.POST("/api/v1/locations/{location_id}/staff/shifts/{shift_id}/offer", {
        params: { path: { location_id: loc, shift_id: shiftId } },
      }),
    ),
  );
}

export function useClaimOpenShift(loc: string) {
  return useSwapMutation(loc, async (shiftId: string) =>
    unwrap(
      await api.POST("/api/v1/locations/{location_id}/staff/shifts/{shift_id}/claim", {
        params: { path: { location_id: loc, shift_id: shiftId } },
      }),
    ),
  );
}

export function useClaimSwap(loc: string) {
  return useSwapMutation(loc, async (swapId: string) =>
    unwrap(
      await api.POST("/api/v1/locations/{location_id}/staff/swaps/{swap_id}/claim", {
        params: { path: { location_id: loc, swap_id: swapId } },
      }),
    ),
  );
}

export function useCancelSwap(loc: string) {
  return useSwapMutation(loc, async (swapId: string) =>
    unwrap(
      await api.POST("/api/v1/locations/{location_id}/staff/swaps/{swap_id}/cancel", {
        params: { path: { location_id: loc, swap_id: swapId } },
      }),
    ),
  );
}

export function useDecideSwap(loc: string) {
  return useSwapMutation(loc, async ({ id, approve }: { id: string; approve: boolean }) =>
    unwrap(
      await api.POST("/api/v1/locations/{location_id}/staff/swaps/{swap_id}/decide", {
        params: { path: { location_id: loc, swap_id: id } },
        body: { approve },
      }),
    ),
  );
}

// --- Time entries and timesheets (STF-05, STF-06) -------------------------------------------------

export function useTimeEntries(loc: string, day: string) {
  return useQuery({
    queryKey: staffKeys.entries(loc, day),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/staff/time-entries", {
          params: { path: { location_id: loc }, query: { day } },
        }),
      ),
  });
}

function useEntryMutation<TVars>(loc: string, fn: (vars: TVars) => Promise<TimeEntry>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: staffKeys.entriesAll(loc) });
      void qc.invalidateQueries({ queryKey: staffKeys.timesheets(loc) });
    },
  });
}

export function useEditEntry(loc: string) {
  return useEntryMutation(loc, async ({ id, body }: { id: string; body: Schemas["PatchedTimeEntryEditRequest"] }) =>
    unwrap(
      await api.PATCH("/api/v1/locations/{location_id}/staff/time-entries/{entry_id}", {
        params: { path: { location_id: loc, entry_id: id } },
        body,
      }),
    ),
  );
}

export function useAddEntry(loc: string) {
  return useEntryMutation(loc, async (body: Schemas["TimeEntryAddRequest"]) =>
    unwrap(await api.POST("/api/v1/locations/{location_id}/staff/time-entries", { params: path(loc), body })),
  );
}

export function useTimesheet(loc: string, week: string) {
  return useQuery({
    queryKey: staffKeys.timesheet(loc, week),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/staff/timesheet", {
          params: { path: { location_id: loc }, query: { week } },
        }),
      ),
  });
}

/** An owner removes a person's authenticator and recovery codes; they enrol again at next sign-in (PLT-02). */
export function useResetMfa(loc: string) {
  return useMutation({
    mutationFn: async (publicId: string) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/users/{user_id}/mfa-reset", {
          params: { path: { location_id: loc, user_id: publicId } },
        }),
      ),
  });
}
