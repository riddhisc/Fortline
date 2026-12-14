import { describe, expect, it } from "vitest";
import { getRetryAfterSeconds } from "./api";

describe("rate-limit retry helper", () => {
  it("reads and rounds the Retry-After header", () => {
    expect(getRetryAfterSeconds(new Response(null, { status: 429, headers: { "Retry-After": "4.2" } }))).toBe(5);
  });

  it("returns zero when the server did not provide a usable retry value", () => {
    expect(getRetryAfterSeconds(new Response(null, { status: 429 }))).toBe(0);
  });
});
