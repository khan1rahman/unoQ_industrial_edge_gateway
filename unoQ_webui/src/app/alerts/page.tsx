"use client";

import { useCallback, useEffect, useState } from "react";
import { SidebarLayout } from "@/components/SidebarLayout";
import { apiFetch } from "@/lib/api";
import { useGatewayData } from "@/lib/useGatewayData";

export default function AlertsPage() {
  const { pending, refresh } = useGatewayData();
  const [activeAlerts, setActiveAlerts] = useState<any[]>([]);
  const [events, setEvents] = useState<any[]>([]);

  const loadAlerts = useCallback(async () => {
    try {
      const res = await apiFetch<{ active_alerts: any[]; events: any[] }>("/api/alerts");
      setActiveAlerts(res.active_alerts || []);
      setEvents(res.events || []);
    } catch {
      // ignore
    }
  }, []);

  useEffect(() => {
    loadAlerts();
    const t = setInterval(loadAlerts, 5000);
    return () => clearInterval(t);
  }, [loadAlerts]);

  return (
    <SidebarLayout pending={pending} onResolved={refresh}>
      <div className="topbar">
        <div>
          <h1 className="page-title">Alerts & Faults</h1>
          <p className="page-subtitle">Sensor faults, LWT offline alerts, and gateway audit log</p>
        </div>
        <button className="glass-btn" onClick={loadAlerts}>Refresh</button>
      </div>

      <div className="card-grid">
        {activeAlerts.map((a) => (
          <div key={a.device_id} className="glass-card" style={{ borderColor: "rgba(248, 113, 113, 0.45)" }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <strong>{a.device_id}</strong>
              <span className="badge offline">{a.failure_status}</span>
            </div>
            <div style={{ color: "var(--text-muted)", fontSize: "0.84rem", marginTop: 8 }}>
              <div>Type: {a.device_type}</div>
              <div>Reason: {a.last_failure_reason || a.connection_status}</div>
              <div>Failed Sensors: {a.failed_sensors}</div>
            </div>
          </div>
        ))}
        {!activeAlerts.length && (
          <div className="glass-card" style={{ color: "var(--mint-bright)" }}>All devices and sensors healthy.</div>
        )}
      </div>

      <div className="glass-card" style={{ overflowX: "auto" }}>
        <h3 style={{ marginTop: 0, color: "var(--mint-bright)" }}>Recent Events</h3>
        <table className="data-table">
          <thead>
            <tr>
              <th>Time (UTC)</th>
              <th>Event</th>
              <th>Device</th>
              <th>Detail</th>
            </tr>
          </thead>
          <tbody>
            {events.map((ev) => (
              <tr key={ev.event_id}>
                <td style={{ whiteSpace: "nowrap" }}>{ev.created_utc}</td>
                <td>{ev.event_type}</td>
                <td>{ev.device_id || ev.mac_id || "-"}</td>
                <td style={{ color: "var(--text-muted)" }}>{ev.detail}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </SidebarLayout>
  );
}
