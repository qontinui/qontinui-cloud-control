/**
 * Admin health monitoring service
 *
 * Provides API methods for fetching system health and Redis status.
 */

import { ApiConfig } from "@/services/api-config";

export interface HealthOverview {
  api_status: "healthy" | "degraded" | "down" | "unknown";
  database_status: "healthy" | "degraded" | "down" | "unknown";
  redis_status: "healthy" | "degraded" | "down" | "disabled" | "unknown";
  overall_status: "healthy" | "degraded" | "down" | "unknown";
  uptime_hours: number;
  critical_alerts: number;
}

/**
 * The overview read failed (non-2xx). Carries the HTTP status so the UI can say
 * so. A failed read is never rendered as a healthy one.
 */
export interface HealthOverviewUnavailable {
  unavailable: true;
  http_status: number;
}

export type HealthOverviewResult =
  | ({ unavailable?: false } & HealthOverview)
  | HealthOverviewUnavailable;

export interface RedisStatus {
  enabled: boolean;
  connected: boolean;
  mode: "redis" | "in-memory";
  memory_usage_mb: number;
  memory_limit_mb: number;
  memory_percent: number;
  uptime_seconds: number;
  connected_clients: number;
  total_keys: number;
  hit_rate: number;
}

export interface SystemMetrics {
  cpu_usage: number;
  memory: {
    total_mb: number;
    used_mb: number;
    available_mb: number;
    usage_percent: number;
  };
  storage: {
    total_gb: number;
    used_gb: number;
    available_gb: number;
    usage_percent: number;
  };
  database_connections: {
    active: number;
    idle: number;
    max: number;
  };
  uptime_hours: number;
  last_backup: string | null;
}

export interface HealthExportData {
  timestamp: string;
  overview: HealthOverviewResult;
  redis: RedisStatus;
  system_metrics: SystemMetrics;
}

class HealthService {
  private getRequestOptions(): RequestInit {
    // Use credentials: 'include' for cookie-based authentication
    return {
      headers: {
        "Content-Type": "application/json",
      },
      credentials: "include",
    };
  }

  async getHealthOverview(): Promise<HealthOverviewResult> {
    const response = await fetch(
      `${ApiConfig.API_BASE_URL}/api/v1/admin/health/overview`,
      this.getRequestOptions()
    );

    if (!response.ok) {
      return { unavailable: true, http_status: response.status };
    }

    const data = await response.json();

    // Transform backend response to frontend format
    // Backend returns nested structure, frontend expects flat structure.
    // A status the body does not carry is "unknown", never "healthy".
    return {
      api_status:
        data.system?.alert_level === "critical"
          ? "down"
          : data.system?.alert_level === "warning"
            ? "degraded"
            : "healthy",
      database_status: data.database?.status || "unknown",
      redis_status: data.redis?.status || "unknown",
      overall_status:
        data.overall_status === "critical"
          ? "down"
          : data.overall_status || "unknown",
      uptime_hours: data.redis?.uptime_hours || 0, // Use Redis uptime as proxy for system uptime
      critical_alerts: this.countCriticalAlerts(data),
    };
  }

  private countCriticalAlerts(data: unknown): number {
    let count = 0;
    const dataRecord = data as Record<string, unknown>;

    // Count critical alerts from various sources
    if (
      (dataRecord.redis as Record<string, unknown>)?.alert_level === "critical"
    )
      count++;
    if (
      (dataRecord.database as Record<string, unknown>)?.alert_level ===
      "critical"
    )
      count++;
    if (
      (dataRecord.system as Record<string, unknown>)?.alert_level === "critical"
    )
      count++;

    return count;
  }

  async getRedisStatus(): Promise<RedisStatus> {
    const response = await fetch(
      `${ApiConfig.API_BASE_URL}/api/v1/admin/health/redis`,
      this.getRequestOptions()
    );

    if (!response.ok) {
      // Fallback data
      return {
        enabled: false,
        connected: false,
        mode: "in-memory",
        memory_usage_mb: 0,
        memory_limit_mb: 0,
        memory_percent: 0,
        uptime_seconds: 0,
        connected_clients: 0,
        total_keys: 0,
        hit_rate: 0,
      };
    }

    return response.json();
  }

  async getSystemMetrics(): Promise<SystemMetrics> {
    // Use existing system health endpoint
    const response = await fetch(
      `${ApiConfig.API_BASE_URL}/api/v1/admin/system/health`,
      this.getRequestOptions()
    );

    if (!response.ok) {
      throw new Error("Failed to fetch system metrics");
    }

    return response.json();
  }

  async exportHealthReport(): Promise<HealthExportData> {
    const [overview, redis, metrics] = await Promise.all([
      this.getHealthOverview(),
      this.getRedisStatus(),
      this.getSystemMetrics(),
    ]);

    return {
      timestamp: new Date().toISOString(),
      overview,
      redis,
      system_metrics: metrics,
    };
  }

  downloadHealthReportJSON(data: HealthExportData): void {
    const json = JSON.stringify(data, null, 2);
    const blob = new Blob([json], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `health-report-${new Date().toISOString().split("T")[0]}.json`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  }

  downloadHealthReportCSV(data: HealthExportData): void {
    const rows = [
      ["Health Report", new Date().toISOString()],
      [],
      ["System Overview"],
      ["Metric", "Value"],
      ...(data.overview.unavailable
        ? [["Overview", `unavailable (HTTP ${data.overview.http_status})`]]
        : [
            ["API Status", data.overview.api_status],
            ["Database Status", data.overview.database_status],
            ["Redis Status", data.overview.redis_status],
            ["Overall Status", data.overview.overall_status],
            ["Uptime (hours)", data.overview.uptime_hours.toString()],
            ["Critical Alerts", data.overview.critical_alerts.toString()],
          ]),
      [],
      ["Redis Information"],
      ["Enabled", data.redis.enabled.toString()],
      ["Connected", data.redis.connected.toString()],
      ["Mode", data.redis.mode],
      ["Memory Usage", `${data.redis.memory_percent.toFixed(1)}%`],
    ];

    const csv = rows.map((row) => row.join(",")).join("\n");
    const blob = new Blob([csv], { type: "text/csv" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `health-report-${new Date().toISOString().split("T")[0]}.csv`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  }
}

export const healthService = new HealthService();
