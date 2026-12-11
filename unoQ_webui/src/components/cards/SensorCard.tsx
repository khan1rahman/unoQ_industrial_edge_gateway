"use client";

import { useState } from "react";
import { apiFetch } from "@/lib/api";
import { GatewayDevice } from "@/lib/useGatewayData";

export function SensorCard({ device, onRefresh }: { device: GatewayDevice; onRefresh: () => void }) {
  const [editingLoc, setEditingLoc] = useState(false);
  const [zone, setZone] = useState(device.zone);
  const [subzone, setSubzone] = useState(device.subzone);
  const [location, setLocation] = useState(device.location);
  const tel = device.live_telemetry || {};
  const isOnline = device.connection_status === "online";
  const hasFault = device.failure_status && device.failure_status !== "ok";

  async function saveLocation() {
    await apiFetch(`/api/devices/${encodeURIComponent(device.device_id)}/location`, {
      method: "PATCH",
      body: JSON.stringify({ zone, subzone, location }),
    });
    setEditingLoc(false);
    onRefresh();
  }

  return (
    <div className="glass-card">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 8 }}>
        <div>
          <div style={{ fontWeight: 700, fontSize: "1rem" }}>{device.device_id}</div>
          <div style={{ color: "var(--text-muted)", fontSize: "0.78rem", marginTop: 2 }}>
            {device.zone} / {device.subzone} / {device.location}
          </div>
        </div>
        <div style={{ display: "flex", gap: 6 }}>
          {hasFault && <span className="badge warn">{device.failure_status}</span>}
          <span className={`badge ${isOnline ? "online" : "offline"}`}>
            {isOnline ? "ONLINE" : "OFFLINE"}
          </span>
        </div>
      </div>

      <div className="metric-row">
        <div className="metric-box">
          <div className="metric-label">Temp</div>
          <div className="metric-val">{tel.temperature ?? "--"} °C</div>
        </div>
        <div className="metric-box">
          <div className="metric-label">Humidity</div>
          <div className="metric-val">{tel.humidity ?? "--"} %</div>
        </div>
        <div className="metric-box">
          <div className="metric-label">Distance</div>
          <div className="metric-val">{tel.distance ?? "--"} mm</div>
        </div>
      </div>

      <div style={{ marginTop: 14, display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <button className="glass-btn" onClick={() => setEditingLoc((v) => !v)}>
          {editingLoc ? "Cancel" : "Edit Location"}
        </button>
        <span style={{ fontSize: "0.74rem", color: "var(--text-muted)" }}>{device.payload_schema}</span>
      </div>

      {editingLoc && (
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr auto", gap: 6, marginTop: 10 }}>
          <input className="glass-input" value={zone} onChange={(e) => setZone(e.target.value)} placeholder="zone" />
          <input className="glass-input" value={subzone} onChange={(e) => setSubzone(e.target.value)} placeholder="subzone" />
          <input className="glass-input" value={location} onChange={(e) => setLocation(e.target.value)} placeholder="location" />
          <button className="glass-btn primary" onClick={saveLocation}>Save</button>
        </div>
      )}
    </div>
  );
}
