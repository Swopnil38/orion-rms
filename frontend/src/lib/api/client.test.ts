import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, createApiClient, readCookie, unwrap } from "./client";

afterEach(() => {
  vi.restoreAllMocks();
  document.cookie = "csrftoken=; expires=Thu, 01 Jan 1970 00:00:00 GMT";
});

describe("readCookie", () => {
  it("finds a cookie by name", () => {
    expect(readCookie("csrftoken", "a=1; csrftoken=abc%3D; b=2")).toBe("abc=");
    expect(readCookie("missing", "a=1")).toBeNull();
  });
});

describe("api client", () => {
  it("sends the CSRF token on unsafe requests", async () => {
    document.cookie = "csrftoken=tok123";
    const fetchMock = vi.fn(async (_request: Request) => new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetchMock);
    const client = createApiClient("http://test");
    await client.POST("/api/v1/auth/logout");
    const request = fetchMock.mock.calls[0][0];
    expect(request.headers.get("X-CSRFToken")).toBe("tok123");
  });

  it("turns the error shape into an ApiError", async () => {
    const body = { error: { code: "invalid_pin", message: "Wrong PIN.", fields: {}, request_id: "r-1" } };
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => Response.json(body, { status: 400 })),
    );
    document.cookie = "csrftoken=tok";
    const client = createApiClient("http://test");
    const result = await client.POST("/api/v1/auth/pin-login", { body: { pin: "1234" } });
    expect(() => unwrap(result)).toThrow(ApiError);
    try {
      unwrap(result);
    } catch (e) {
      const error = e as ApiError;
      expect([error.status, error.code, error.message, error.requestId]).toEqual([
        400,
        "invalid_pin",
        "Wrong PIN.",
        "r-1",
      ]);
    }
  });
});
