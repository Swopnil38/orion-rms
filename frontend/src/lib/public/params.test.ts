import { describe, expect, it } from "vitest";

import { decodeToken } from "./params";

describe("decodeToken", () => {
  it("restores the colons a signed token carries when a link percent-encodes them", () => {
    expect(decodeToken("abc%3A1xDfWQ%3AA__x-y")).toBe("abc:1xDfWQ:A__x-y");
  });

  it("leaves a token that is already plain, and never throws on a bad escape", () => {
    expect(decodeToken("abc:1xDfWQ:A__x-y")).toBe("abc:1xDfWQ:A__x-y");
    expect(decodeToken("100%")).toBe("100%");
  });
});
