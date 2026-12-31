import { afterEach, describe, expect, it, vi } from "vitest";
import { healthService } from "./health-service";

// Runs inside qontinui-web, through `scripts/vitest.cloud-control.config.mts`.

afterEach(() => {
  vi.unstubAllGlobals();
});

function stubFetch(response: Partial<Response>) {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(response));
}

describe("getHealthOverview", () => {
  it("returns unavailable, never healthy, when the read fails", async () => {
    stubFetch({ ok: false, status: 503 });
    const result = await healthService.getHealthOverview();
    expect(result).toEqual({ unavailable: true, http_status: 503 });
    expect(JSON.stringify(result)).not.toContain("healthy");
  });

  it("maps a missing database or redis status to unknown", async () => {
    stubFetch({
      ok: true,
      status: 200,
      json: async () => ({ overall_status: "healthy" }),
    });
    const result = await healthService.getHealthOverview();
    expect(result).toMatchObject({
      database_status: "unknown",
      redis_status: "unknown",
    });
  });
});
