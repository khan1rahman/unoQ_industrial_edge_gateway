"use client";

import { useState } from "react";
import { apiFetch } from "@/lib/api";
import { ChannelConfig, GatewayDevice } from "@/lib/useGatewayData";

export function RelayCard({ device, onRefresh }: { device: GatewayDevice; onRefresh: () => void }) {
  const [editingCh, setEditingCh] = useState<ChannelConfig | null>(null);
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const tel = device.live_telemetry || {};
  const isOnline = device.connection_status === "online";
  const channels = device.channels || [];

  function getLiveState(idx: number): "on" | "off" | null {
    if (!isOnline) return null;
    const liveVal = tel[`relay_${idx + 1}`];
    if (typeof liveVal !== "number") return null;
    return liveVal === 1 ? "on" : "off";
  }

  async function toggleChannel(ch: ChannelConfig, idx: number) {
    if (!isOnline) return;
    const cur = getLiveState(idx);
    const nextState = cur === "on" ? "off" : "on";
    setBusyKey(ch.channel_key);
    try {
      await apiFetch(`/api/relays/${encodeURIComponent(device.device_id)}/cmd`, {
        method: "POST",
        body: JSON.stringify({ channel: ch.channel_key, state: nextState }),
      });
      setTimeout(onRefresh, 250);
    } finally {
      setBusyKey(null);
    }
  }

  async function saveChannelConfig() {
    if (!editingCh) return;
    await apiFetch(
      `/api/relays/${encodeURIComponent(device.device_id)}/channels/${encodeURIComponent(editingCh.channel_key)}`,
      {
        method: "PUT",
        body: JSON.stringify({
          channel_name: editingCh.channel_name,
          timer_mode: editingCh.timer_mode,
          cyclic_on_min: Number(editingCh.cyclic_on_min),
          cyclic_off_min: Number(editingCh.cyclic_off_min),
          acyclic_on_hhmm: editingCh.acyclic_on_hhmm,
          acyclic_off_hhmm: editingCh.acyclic_off_hhmm,
          enabled: Boolean(editingCh.enabled),
        }),
      }
    );
    setEditingCh(null);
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
        <span className={`badge ${isOnline ? "online" : "offline"}`}>
          {isOnline ? "ONLINE" : "OFFLINE"}
        </span>
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10, marginTop: 14 }}>
        {channels.map((ch, idx) => {
          const liveState = getLiveState(idx);
          const active = liveState === "on";
          const label = liveState === "on" ? "ON" : liveState === "off" ? "OFF" : "--";
          return (
            <div key={ch.channel_key} style={{ display: "flex", flexDirection: "column", gap: 6 }}>
              <button
                className={`glass-btn relay-btn ${active ? "is-on" : ""}`}
                disabled={!isOnline || busyKey === ch.channel_key}
                onClick={() => toggleChannel(ch, idx)}
                title={!isOnline ? "Device is offline" : undefined}
              >
                <span>{ch.channel_name || ch.channel_key}</span>
                <span style={{ fontSize: "0.75rem" }}>{label}</span>
              </button>
              <button
                className="glass-btn"
                style={{ fontSize: "0.72rem", padding: "5px 8px" }}
                onClick={() => setEditingCh({ ...ch })}
              >
                {ch.enabled && ch.timer_mode !== "none"
                  ? `Timer: ${ch.timer_mode}`
                  : "Name / Timer"}
              </button>
            </div>
          );
        })}
      </div>

      {editingCh && (
        <div
          style={{
            marginTop: 14,
            padding: 12,
            borderRadius: 14,
            background: "rgba(15, 19, 24, 0.85)",
            border: "1px solid var(--glass-border)",
            display: "grid",
            gap: 8,
          }}
        >
          <div style={{ fontWeight: 600, fontSize: "0.86rem", color: "var(--mint-bright)" }}>
            Configure {editingCh.channel_key}
          </div>
          <input
            className="glass-input"
            value={editingCh.channel_name}
            onChange={(e) => setEditingCh({ ...editingCh, channel_name: e.target.value })}
            placeholder="Custom relay name (e.g. Exhaust Fan)"
          />
          <div style={{ display: "grid", gridTemplateColumns: "1fr auto", gap: 8, alignItems: "center" }}>
            <select
              className="glass-select"
              value={editingCh.timer_mode}
              onChange={(e) =>
                setEditingCh({ ...editingCh, timer_mode: e.target.value as ChannelConfig["timer_mode"] })
              }
            >
              <option value="none">No Timer</option>
              <option value="cyclic">Cyclic Timer (Minutes)</option>
              <option value="acyclic">Acyclic Timer (24h Window)</option>
            </select>
            <label style={{ display: "flex", alignItems: "center", gap: 6, fontSize: "0.82rem" }}>
              <input
                type="checkbox"
                checked={Boolean(editingCh.enabled)}
                onChange={(e) => setEditingCh({ ...editingCh, enabled: e.target.checked ? 1 : 0 })}
              />
              Enable
            </label>
          </div>

          {editingCh.timer_mode === "cyclic" && (
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
              <div>
                <label style={{ fontSize: "0.72rem", color: "var(--text-muted)" }}>On Time (min)</label>
                <input
                  type="number"
                  min={1}
                  className="glass-input"
                  value={editingCh.cyclic_on_min}
                  onChange={(e) => setEditingCh({ ...editingCh, cyclic_on_min: Number(e.target.value) })}
                />
              </div>
              <div>
                <label style={{ fontSize: "0.72rem", color: "var(--text-muted)" }}>Off Time (min)</label>
                <input
                  type="number"
                  min={1}
                  className="glass-input"
                  value={editingCh.cyclic_off_min}
                  onChange={(e) => setEditingCh({ ...editingCh, cyclic_off_min: Number(e.target.value) })}
                />
              </div>
            </div>
          )}

          {editingCh.timer_mode === "acyclic" && (
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
              <div>
                <label style={{ fontSize: "0.72rem", color: "var(--text-muted)" }}>On Time (24h)</label>
                <input
                  type="time"
                  className="glass-input"
                  value={editingCh.acyclic_on_hhmm}
                  onChange={(e) => setEditingCh({ ...editingCh, acyclic_on_hhmm: e.target.value })}
                />
              </div>
              <div>
                <label style={{ fontSize: "0.72rem", color: "var(--text-muted)" }}>Off Time (24h)</label>
                <input
                  type="time"
                  className="glass-input"
                  value={editingCh.acyclic_off_hhmm}
                  onChange={(e) => setEditingCh({ ...editingCh, acyclic_off_hhmm: e.target.value })}
                />
              </div>
            </div>
          )}

          <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
            <button className="glass-btn" onClick={() => setEditingCh(null)}>Cancel</button>
            <button className="glass-btn primary" onClick={saveChannelConfig}>Save</button>
          </div>
        </div>
      )}
    </div>
  );
}
