"use client";

import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { GatewayDevice } from "@/lib/useGatewayData";

interface WatchRegister {
  device_id: string;
  reg_type: "holding" | "input" | "coil";
  addr: number;
  label: string;
  last_value: number | null;
}

export function ModbusCard({ device, onRefresh }: { device: GatewayDevice; onRefresh: () => void }) {
  const [regType, setRegType] = useState<"holding" | "input" | "coil">("holding");
  const [addr, setAddr] = useState("0");
  const [countOrVal, setCountOrVal] = useState("4");
  const [label, setLabel] = useState("");
  const [busy, setBusy] = useState(false);
  const [rwResult, setRwResult] = useState<{ ok: boolean; addr: number; values: number[]; raw: string } | null>(null);
  const [rwError, setRwError] = useState("");
  const [watchlist, setWatchlist] = useState<WatchRegister[]>([]);

  const tel = device.live_telemetry || {};
  const isOnline = device.connection_status === "online";

  const loadWatchlist = useCallback(async () => {
    try {
      const res = await apiFetch<{ registers: WatchRegister[] }>(
        `/api/modbus/${encodeURIComponent(device.device_id)}/registers`
      );
      setWatchlist(res.registers || []);
    } catch {
      // ignore
    }
  }, [device.device_id]);

  useEffect(() => {
    loadWatchlist();
  }, [loadWatchlist]);

  async function toggleCoil(idx: number) {
    if (!isOnline) return;
    const raw = tel[`coil_${idx}`];
    const cur = typeof raw === "number" && raw === 1;
    await apiFetch(`/api/modbus/${encodeURIComponent(device.device_id)}/write`, {
      method: "POST",
      body: JSON.stringify({ target_type: "coil", key: `coil${idx}`, value: cur ? "off" : "on" }),
    });
    setTimeout(onRefresh, 350);
  }

  async function handleRead(overrideType?: "holding" | "input" | "coil", overrideAddr?: number, overrideCount?: number) {
    if (!isOnline) return;
    setBusy(true);
    setRwError("");
    const t = overrideType ?? regType;
    const a = overrideAddr ?? Number(addr);
    const c = overrideCount ?? Math.min(16, Math.max(1, Number(countOrVal) || 1));
    const op = t === "coil" ? "read_coils" : t === "input" ? "read_input" : "read_holding";
    try {
      const res = await apiFetch<{ ok: boolean; addr: number; values: number[]; raw: string }>(
        `/api/modbus/${encodeURIComponent(device.device_id)}/rw`,
        {
          method: "POST",
          body: JSON.stringify({ op, addr: a, count: c }),
        }
      );
      setRwResult(res);
      if (!res.ok) setRwError(res.raw || "Modbus read failed");
      loadWatchlist();
    } catch (err: any) {
      setRwError(err?.message || "Read failed");
    } finally {
      setBusy(false);
    }
  }

  async function handleWrite() {
    if (!isOnline || regType === "input") return;
    setBusy(true);
    setRwError("");
    const a = Number(addr);
    const v = Number(countOrVal);
    const op = regType === "coil" ? "write_coil" : "write_reg";
    try {
      const res = await apiFetch<{ ok: boolean; addr: number; values: number[]; raw: string }>(
        `/api/modbus/${encodeURIComponent(device.device_id)}/rw`,
        {
          method: "POST",
          body: JSON.stringify({ op, addr: a, value: v }),
        }
      );
      setRwResult(res);
      if (!res.ok) setRwError(res.raw || "Modbus write failed");
      loadWatchlist();
      onRefresh();
    } catch (err: any) {
      setRwError(err?.message || "Write failed");
    } finally {
      setBusy(false);
    }
  }

  async function saveToWatchlist() {
    const a = Number(addr);
    if (Number.isNaN(a) || a < 0 || a > 65535) return;
    await apiFetch(`/api/modbus/${encodeURIComponent(device.device_id)}/registers`, {
      method: "PUT",
      body: JSON.stringify({ reg_type: regType, addr: a, label: label || `${regType.toUpperCase()} ${a}` }),
    });
    setLabel("");
    loadWatchlist();
  }

  async function removeWatch(w: WatchRegister) {
    await apiFetch(
      `/api/modbus/${encodeURIComponent(device.device_id)}/registers/${w.reg_type}/${w.addr}`,
      { method: "DELETE" }
    );
    loadWatchlist();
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
          const stateLabel = hasState ? (on ? "ON" : "OFF") : "--";
          return (
            <button
              key={idx}
              className={`glass-btn relay-btn ${on ? "is-on" : ""}`}
              disabled={!isOnline}
              onClick={() => toggleCoil(idx)}
              title={!isOnline ? "Device is offline" : undefined}
            >
              <span>Coil {idx}</span>
              <span style={{ fontSize: "0.75rem" }}>{stateLabel}</span>
            </button>
          );
        })}
      </div>

      {/* Arbitrary VFD / PLC Register Read & Write */}
      <div
        style={{
          marginTop: 14,
          padding: 12,
          borderRadius: 14,
          background: "rgba(15, 19, 24, 0.72)",
          border: "1px solid var(--glass-border)",
          display: "grid",
          gap: 8,
        }}
      >
        <div style={{ fontSize: "0.8rem", fontWeight: 600, color: "var(--mint-bright)" }}>
          VFD / PLC Register Read &amp; Write (0–65535)
        </div>
        <div style={{ display: "grid", gridTemplateColumns: "1.2fr 0.8fr 0.9fr", gap: 6 }}>
          <select
            className="glass-select"
            value={regType}
            disabled={!isOnline}
            onChange={(e) => setRegType(e.target.value as "holding" | "input" | "coil")}
          >
            <option value="holding">Holding (FC03/06)</option>
            <option value="input">Input (FC04)</option>
            <option value="coil">Coil (FC01/05)</option>
          </select>
          <input
            type="number"
            min={0}
            max={65535}
            className="glass-input"
            value={addr}
            disabled={!isOnline}
            onChange={(e) => setAddr(e.target.value)}
            placeholder="Addr"
            title="Register Address (0-65535)"
          />
          <input
            type="number"
            min={0}
            max={65535}
            className="glass-input"
            value={countOrVal}
            disabled={!isOnline}
            onChange={(e) => setCountOrVal(e.target.value)}
            placeholder="Cnt / Val"
            title="Count (1-16) for Read, or Value for Write"
          />
        </div>

        <div style={{ display: "flex", gap: 6 }}>
          <button className="glass-btn" style={{ flex: 1 }} disabled={!isOnline || busy} onClick={() => handleRead()}>
            {busy ? "..." : "Read"}
          </button>
          <button
            className="glass-btn primary"
            style={{ flex: 1 }}
            disabled={!isOnline || busy || regType === "input"}
            onClick={handleWrite}
            title={regType === "input" ? "Input registers are read-only" : undefined}
          >
            Write
          </button>
        </div>

        <div style={{ display: "grid", gridTemplateColumns: "1fr auto", gap: 6 }}>
          <input
            className="glass-input"
            value={label}
            onChange={(e) => setLabel(e.target.value)}
            placeholder="Label to bookmark (e.g. VFD Freq)"
          />
          <button className="glass-btn" onClick={saveToWatchlist}>Save Addr</button>
        </div>

        {rwError && <div style={{ color: "var(--danger)", fontSize: "0.78rem" }}>{rwError}</div>}

        {rwResult && rwResult.ok && rwResult.values.length > 0 && (
          <table className="data-table" style={{ fontSize: "0.78rem" }}>
            <thead>
              <tr>
                <th>Addr</th>
                <th>Dec</th>
                <th>Hex</th>
              </tr>
            </thead>
            <tbody>
              {rwResult.values.map((val, i) => (
                <tr key={i}>
                  <td>{rwResult.addr + i}</td>
                  <td style={{ color: "var(--mint-bright)", fontWeight: 600 }}>{val}</td>
                  <td>0x{val.toString(16).toUpperCase().padStart(4, "0")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}

        {watchlist.length > 0 && (
          <div style={{ display: "grid", gap: 6, marginTop: 4 }}>
            <div style={{ fontSize: "0.74rem", color: "var(--text-muted)" }}>Saved Registers</div>
            {watchlist.map((w) => (
              <div
                key={`${w.reg_type}-${w.addr}`}
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  gap: 6,
                  padding: "6px 8px",
                  borderRadius: 10,
                  background: "rgba(255,255,255,0.03)",
                  fontSize: "0.78rem",
                }}
              >
                <div>
                  <strong>{w.label}</strong>{" "}
                  <span style={{ color: "var(--text-muted)" }}>({w.reg_type} @{w.addr})</span>
                </div>
                <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                  <span style={{ color: "var(--mint-bright)", fontWeight: 600 }}>
                    {w.last_value ?? "--"}
                  </span>
                  <button
                    className="glass-btn"
                    style={{ padding: "3px 8px", fontSize: "0.72rem" }}
                    disabled={!isOnline || busy}
                    onClick={() => handleRead(w.reg_type, w.addr, 1)}
                  >
                    Read
                  </button>
                  <button
                    className="glass-btn danger"
                    style={{ padding: "3px 7px", fontSize: "0.72rem" }}
                    onClick={() => removeWatch(w)}
                  >
                    ×
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
