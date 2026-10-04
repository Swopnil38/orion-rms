import createClient, { type Middleware } from "openapi-fetch";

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

async function ensureCsrfCookie(baseUrl: string): Promise<void> {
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

export function createApiClient(baseUrl = "") {
  const client = createClient<paths>({ baseUrl, credentials: "include" });
  client.use(csrfMiddleware(baseUrl));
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
