"use client";

import { useCallback, useEffect, useState } from "react";
import { apiFetch, getWsUrl } from "./api";

export interface ChannelConfig {
  device_id: string;
  channel_key: string;
  channel_name: string;
  timer_mode: "none" | "cyclic" | "acyclic";
  cyclic_on_min: number;
  cyclic_off_min: number;
  acyclic_on_hhmm: string;
  acyclic_off_hhmm: string;
  enabled: number;
  last_state: "on" | "off";
}

export interface GatewayDevice {
  device_id: string;
  mac_id: string;
  device_type: string;
  payload_schema: string;
  zone: string;
  subzone: string;
  location: string;
  connection_status: string;
  failure_status: string;
  failed_sensors_json: string;
  last_online_utc?: string | null;
  last_offline_utc?: string | null;
  last_failure_reason?: string | null;
  live_telemetry: Record<string, any>;
  channels?: ChannelConfig[];
}

export interface PendingOnboarding {
  device_id: string;
  mac_id: string;
  device_type: string;
  payload_schema: string;
  status: string;
  requested_utc: string;
}

export function useGatewayData() {
  const [devices, setDevices] = useState<GatewayDevice[]>([]);
  const [categories, setCategories] = useState<Record<string, GatewayDevice[]>>({
    sensor: [],
    relay_module: [],
    modbus_rtu: [],
    other: [],
  });
  const [pending, setPending] = useState<PendingOnboarding[]>([]);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    try {
      const [devRes, pendRes] = await Promise.all([
        apiFetch<{ devices: GatewayDevice[]; categories: Record<string, GatewayDevice[]> }>("/api/devices"),
        apiFetch<{ pending_devices: PendingOnboarding[] }>("/api/onboarding/pending"),
      ]);
      setDevices(devRes.devices || []);
      setCategories(devRes.categories || { sensor: [], relay_module: [], modbus_rtu: [], other: [] });
      setPending(pendRes.pending_devices || []);
    } catch {
      // keep existing UI state during brief reconnects
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refresh();
    const timer = setInterval(refresh, 5000);
    let ws: WebSocket | null = null;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
    let closed = false;

    const connectWs = () => {
      if (closed) return;
      try {
        ws = new WebSocket(getWsUrl());
        ws.onmessage = (ev) => {
          try {
            const msg = JSON.parse(ev.data);
            if (msg.type === "telemetry" && msg.device_id) {
              setDevices((prev) =>
                prev.map((d) => (d.device_id === msg.device_id ? { ...d, live_telemetry: msg.data } : d))
              );
            } else if (msg.type === "snapshot" && msg.data) {
              setDevices((prev) =>
                prev.map((d) => (msg.data[d.device_id] ? { ...d, live_telemetry: msg.data[d.device_id] } : d))
              );
            } else if (msg.type === "onboarding_pending" || msg.type === "lwt" || msg.type === "alert") {
              refresh();
            }
          } catch {
            // ignore malformed ws frame
          }
        };
        ws.onclose = () => {
          if (!closed) {
            reconnectTimer = setTimeout(connectWs, 1500);
          }
        };
      } catch {
        // fallback polling already active
      }
    };

    connectWs();
    return () => {
      closed = true;
      clearInterval(timer);
      if (reconnectTimer) clearTimeout(reconnectTimer);
      ws?.close();
    };
  }, [refresh]);

  return { devices, categories, pending, loading, refresh };
}
