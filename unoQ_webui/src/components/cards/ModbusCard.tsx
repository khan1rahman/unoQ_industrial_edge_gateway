"use client";

import { useState } from "react";
import { apiFetch } from "@/lib/api";
import { GatewayDevice } from "@/lib/useGatewayData";

export function ModbusCard({ device, onRefresh }: { device: GatewayDevice; onRefresh: () => void }) {
  const [regKey, setRegKey] = useState("setpoint");
  const [regValue, setRegValue] = useState("50");
  const [busy, setBusy] = useState(false);
  const tel = device.live_telemetry || {};
  const isOnline = device.connection_status === "online";

  async function toggleCoil(idx: number) {
    if (!isOnline) return;
    const raw = tel[`coil_${idx}`];
    const cur = typeof raw === "number" && raw === 1;
    await apiFetch(`/api/modbus/${encodeURIComponent(device.device_id)}/write`, {
      method: "POST",
      body: JSON.stringify({ target_type: "coil", key: `coil${idx}`, value: cur ? "off" : "on" }),
    });
  }

  async function writeRegister() {
    if (!isOnline) return;
    setBusy(true);
    try {
      await apiFetch(`/api/modbus/${encodeURIComponent(device.device_id)}/write`, {
        method: "POST",
        body: JSON.stringify({ target_type: "register", key: regKey, value: Number(regValue) }),
      });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="glass-card">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 8 }}>
        <div>
          <div style={{ fontWeight: 700, fontSize: "1rem" }}>{device.device_id}</div>
          <div style={{ color: "var(--text-muted)", fontSize: "0.78rem", marginTop: 2 }}>
            Modbus RTU • {device.zone} / {device.location}
          </div>
        </div>
        <span className={`badge ${isOnline ? "online" : "offline"}`}>
          {isOnline ? "ONLINE" : "OFFLINE"}
        </span>
      </div>

      <div className="metric-row">
        <div className="metric-box">
          <div className="metric-label">Temp</div>
          <div className="metric-val">{tel.temperature ?? "--"} °C</div>
        </div>
        <div className="metric-box">
          <div className="metric-label">Setpoint</div>
          <div className="metric-val">{tel.setpoint ?? "--"}</div>
        </div>
        <div className="metric-box">
          <div className="metric-label">Uptime</div>
          <div className="metric-val">{tel.uptime_sec ?? "--"} s</div>
        </div>
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8, marginTop: 12 }}>
        {[0, 1, 2, 3].map((idx) => {
          const raw = isOnline ? tel[`coil_${idx}`] : undefined;
          const hasState = typeof raw === "number";
          const on = hasState && raw === 1;
          const label = hasState ? (on ? "ON" : "OFF") : "--";
          return (
            <button
              key={idx}
              className={`glass-btn relay-btn ${on ? "is-on" : ""}`}
              disabled={!isOnline}
              onClick={() => toggleCoil(idx)}
              title={!isOnline ? "Device is offline" : undefined}
            >
              <span>Coil {idx}</span>
              <span style={{ fontSize: "0.75rem" }}>{label}</span>
            </button>
          );
        })}
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr auto", gap: 8, marginTop: 14 }}>
        <select className="glass-select" value={regKey} onChange={(e) => setRegKey(e.target.value)} disabled={!isOnline}>
          <option value="setpoint">Hreg 3 (Setpoint / VFD)</option>
          <option value="reg3">Register 3</option>
        </select>
        <input
          type="number"
          min={0}
          max={65535}
          className="glass-input"
          value={regValue}
          disabled={!isOnline}
          onChange={(e) => setRegValue(e.target.value)}
        />
        <button className="glass-btn primary" disabled={!isOnline || busy} onClick={writeRegister}>
          Set Reg
        </button>
      </div>
    </div>
  );
}
