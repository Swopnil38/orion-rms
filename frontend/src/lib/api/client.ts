import createClient, { type Middleware } from "openapi-fetch";

import { uuid7 } from "@/lib/ids";

import type { components, paths } from "./schema";

export type Schemas = components["schemas"];

/** The single error shape every API error uses (Architecture §9). */
export interface ApiErrorBody {
  code: string;
  message: string;
  fields: Record<string, string[]>;
  request_id: string;
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly fields: Record<string, string[]>;
  readonly requestId: string;

  constructor(status: number, body: Partial<ApiErrorBody> | undefined) {
    super(body?.message ?? "Something went wrong.");
    this.name = "ApiError";
    this.status = status;
    this.code = body?.code ?? "error";
    this.fields = body?.fields ?? {};
    this.requestId = body?.request_id ?? "";
  }
}

const UNSAFE = new Set(["POST", "PUT", "PATCH", "DELETE"]);
const CSRF_COOKIE = "csrftoken";

export function readCookie(name: string, cookieString: string = globalThis.document?.cookie ?? ""): string | null {
  for (const part of cookieString.split(";")) {
    const [key, ...rest] = part.trim().split("=");
    if (key === name) return decodeURIComponent(rest.join("="));
  }
  return null;
}

let csrfRequest: Promise<void> | null = null;

export async function ensureCsrfCookie(baseUrl: string): Promise<void> {
  if (readCookie(CSRF_COOKIE)) return;
  csrfRequest ??= fetch(`${baseUrl}/api/v1/auth/csrf`, { credentials: "include" }).then(() => {
    csrfRequest = null;
  });
  await csrfRequest;
}

export function csrfMiddleware(baseUrl: string): Middleware {
  return {
    async onRequest({ request }) {
      if (!UNSAFE.has(request.method)) return request;
      await ensureCsrfCookie(baseUrl);
      const token = readCookie(CSRF_COOKIE);
      if (token) request.headers.set("X-CSRFToken", token);
      return request;
    },
  };
}

export const IDEMPOTENCY_HEADER = "Idempotency-Key";

/** Every write carries an Idempotency-Key so a retried request is applied once. Callers that
 * replay (the offline outbox) set their own stable key; anything else gets a fresh one. */
export const idempotencyMiddleware: Middleware = {
  async onRequest({ request }) {
    if (UNSAFE.has(request.method) && !request.headers.has(IDEMPOTENCY_HEADER)) {
      request.headers.set(IDEMPOTENCY_HEADER, uuid7());
    }
    return request;
  },
};

export function createApiClient(baseUrl = "") {
  const client = createClient<paths>({ baseUrl, credentials: "include" });
  client.use(csrfMiddleware(baseUrl));
  client.use(idempotencyMiddleware);
  return client;
}

/** Browser client: same-origin, proxied to Django by next.config.ts rewrites. */
export const api = createApiClient();

/** Unwraps an openapi-fetch result: returns data or throws ApiError. */
export function unwrap<T>(result: { data?: T; error?: unknown; response: Response }): T {
  if (result.error !== undefined || !result.response.ok) {
    const body = (result.error as { error?: ApiErrorBody } | undefined)?.error;
    throw new ApiError(result.response.status, body);
  }
  return result.data as T;
}

/** A plain JSON request with CSRF and a caller-chosen Idempotency-Key (used by the outbox,
 * which stores concrete URLs). Throws ApiError for HTTP errors; network errors propagate. */
export async function sendJson(
  method: string,
  url: string,
  body: unknown,
  idempotencyKey: string,
  baseUrl = "",
): Promise<unknown> {
  await ensureCsrfCookie(baseUrl);
  const headers = new Headers({ "Content-Type": "application/json", [IDEMPOTENCY_HEADER]: idempotencyKey });
  const token = readCookie(CSRF_COOKIE);
  if (token) headers.set("X-CSRFToken", token);
  const response = await fetch(`${baseUrl}${url}`, {
    method,
    headers,
    credentials: "include",
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const text = await response.text();
  let parsed: unknown = undefined;
  try {
    parsed = text ? JSON.parse(text) : undefined;
  } catch {
    parsed = undefined;
  }
  if (!response.ok) throw new ApiError(response.status, (parsed as { error?: ApiErrorBody } | undefined)?.error);
  return parsed;
}
