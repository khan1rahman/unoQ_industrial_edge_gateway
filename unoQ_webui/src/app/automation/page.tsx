"use client";

import { useCallback, useEffect, useState } from "react";
import { SidebarLayout } from "@/components/SidebarLayout";
import { apiFetch } from "@/lib/api";
import { useGatewayData } from "@/lib/useGatewayData";

interface AutomationRule {
  rule_id: number;
  rule_name: string;
  enabled: number;
  trigger_device_id: string;
  trigger_metric: string;
  operator: string;
  threshold: number;
  target_device_id: string;
  target_channel: string;
  action: string;
  last_triggered_utc?: string | null;
}

export default function AutomationPage() {
  const { devices, pending, refresh } = useGatewayData();
  const [rules, setRules] = useState<AutomationRule[]>([]);
  const [ruleName, setRuleName] = useState("");
  const [triggerDev, setTriggerDev] = useState("");
  const [metric, setMetric] = useState("temperature");
  const [op, setOp] = useState(">");
  const [threshold, setThreshold] = useState("30");
  const [targetDev, setTargetDev] = useState("");
  const [channel, setChannel] = useState("relay1");
  const [action, setAction] = useState("on");

  const triggerDevices = devices.filter((d) => d.device_type === "sensor" || d.device_type === "modbus_rtu");
  const targetDevices = devices.filter((d) => d.device_type === "relay_module" || d.device_type === "modbus_rtu");

  const loadRules = useCallback(async () => {
    try {
      const res = await apiFetch<{ rules: AutomationRule[] }>("/api/automation/rules");
      setRules(res.rules || []);
    } catch {
      // ignore
    }
  }, []);

  useEffect(() => {
    loadRules();
  }, [loadRules]);

  useEffect(() => {
    if (!triggerDev && triggerDevices.length) setTriggerDev(triggerDevices[0].device_id);
    if (!targetDev && targetDevices.length) {
      setTargetDev(targetDevices[0].device_id);
      setChannel(targetDevices[0].device_type === "modbus_rtu" ? "coil0" : "relay1");
    }
  }, [triggerDev, targetDev, triggerDevices, targetDevices]);

  async function addRule(e: React.FormEvent) {
    e.preventDefault();
    if (!triggerDev || !targetDev) return;
    await apiFetch("/api/automation/rules", {
      method: "POST",
      body: JSON.stringify({
        rule_name: ruleName || `${triggerDev} ${metric} ${op} ${threshold}`,
        enabled: true,
        trigger_device_id: triggerDev,
        trigger_metric: metric,
        operator: op,
        threshold: Number(threshold),
        target_device_id: targetDev,
        target_channel: channel,
        action,
      }),
    });
    setRuleName("");
    loadRules();
  }

  async function deleteRule(id: number) {
    await apiFetch(`/api/automation/rules/${id}`, { method: "DELETE" });
    loadRules();
  }

  const selectedTarget = devices.find((d) => d.device_id === targetDev);
  const channelOptions =
    selectedTarget?.device_type === "modbus_rtu"
      ? ["coil0", "coil1", "coil2", "coil3"]
      : ["relay1", "relay2", "relay3", "relay4"];

  return (
    <SidebarLayout pending={pending} onResolved={refresh}>
      <div className="topbar">
        <div>
          <h1 className="page-title">Automation Rules</h1>
          <p className="page-subtitle">
            Sensor-triggered relay & coil automation ({rules.length} rule{rules.length === 1 ? "" : "s"} active in SQLite)
          </p>
        </div>
      </div>

      <form className="glass-card" onSubmit={addRule} style={{ display: "grid", gap: 12 }}>
        <div style={{ fontWeight: 600, color: "var(--mint-bright)" }}>Add Automation Rule</div>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))", gap: 10 }}>
          <input
            className="glass-input"
            placeholder="Rule Name"
            value={ruleName}
            onChange={(e) => setRuleName(e.target.value)}
          />
          <select className="glass-select" value={triggerDev} onChange={(e) => setTriggerDev(e.target.value)}>
            {triggerDevices.map((d) => (
              <option key={d.device_id} value={d.device_id}>{d.device_id}</option>
            ))}
          </select>
          <select className="glass-select" value={metric} onChange={(e) => setMetric(e.target.value)}>
            <option value="temperature">temperature</option>
            <option value="humidity">humidity</option>
            <option value="distance">distance</option>
          </select>
          <select className="glass-select" value={op} onChange={(e) => setOp(e.target.value)}>
            <option value=">">&gt;</option>
            <option value=">=">&gt;=</option>
            <option value="<">&lt;</option>
            <option value="<=">&lt;=</option>
            <option value="==">==</option>
          </select>
          <input
            type="number"
            step="0.1"
            className="glass-input"
            value={threshold}
            onChange={(e) => setThreshold(e.target.value)}
            placeholder="Threshold"
          />
          <select
            className="glass-select"
            value={targetDev}
            onChange={(e) => {
              const id = e.target.value;
              setTargetDev(id);
              const dev = devices.find((x) => x.device_id === id);
              setChannel(dev?.device_type === "modbus_rtu" ? "coil0" : "relay1");
            }}
          >
            {targetDevices.map((d) => (
              <option key={d.device_id} value={d.device_id}>{d.device_id}</option>
            ))}
          </select>
          <select className="glass-select" value={channel} onChange={(e) => setChannel(e.target.value)}>
            {channelOptions.map((c) => (
              <option key={c} value={c}>{c}</option>
            ))}
          </select>
          <select className="glass-select" value={action} onChange={(e) => setAction(e.target.value)}>
            <option value="on">Switch ON</option>
            <option value="off">Switch OFF</option>
          </select>
        </div>
        <div style={{ display: "flex", justifyContent: "flex-end" }}>
          <button type="submit" className="glass-btn primary">Create Rule</button>
        </div>
      </form>

      <div className="glass-card" style={{ overflowX: "auto" }}>
        <table className="data-table">
          <thead>
            <tr>
              <th>#</th>
              <th>Rule</th>
              <th>Trigger Sensor</th>
              <th>Condition</th>
              <th>Target Device</th>
              <th>Channel</th>
              <th>Action</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {rules.map((r) => (
              <tr key={r.rule_id}>
                <td>{r.rule_id}</td>
                <td>{r.rule_name}</td>
                <td>{r.trigger_device_id}</td>
                <td>{r.trigger_metric} {r.operator} {r.threshold}</td>
                <td>{r.target_device_id}</td>
                <td>{r.target_channel}</td>
                <td><span className={`badge ${r.action === "on" ? "online" : "offline"}`}>{r.action.toUpperCase()}</span></td>
                <td>
                  <button className="glass-btn danger" style={{ padding: "5px 10px" }} onClick={() => deleteRule(r.rule_id)}>
                    Delete
                  </button>
                </td>
              </tr>
            ))}
            {!rules.length && (
              <tr>
                <td colSpan={8} style={{ color: "var(--text-muted)" }}>No automation rules configured yet.</td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </SidebarLayout>
  );
}
