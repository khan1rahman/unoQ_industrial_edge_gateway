"use client";

import { SidebarLayout } from "@/components/SidebarLayout";
import { ModbusCard } from "@/components/cards/ModbusCard";
import { RelayCard } from "@/components/cards/RelayCard";
import { SensorCard } from "@/components/cards/SensorCard";
import { useGatewayData } from "@/lib/useGatewayData";

export default function OverviewPage() {
  const { devices, categories, pending, refresh } = useGatewayData();
  const onlineCount = devices.filter((d) => d.connection_status === "online").length;
  const faultCount = devices.filter((d) => d.failure_status && d.failure_status !== "ok").length;

  return (
    <SidebarLayout pending={pending} onResolved={refresh}>
      <div className="topbar">
        <div>
          <h1 className="page-title">Edge Gateway Overview</h1>
          <p className="page-subtitle">Live categorized view across MQTT Sensors, Smart Relays, and Modbus RTU</p>
        </div>
        <button className="glass-btn" onClick={refresh}>Refresh</button>
      </div>

      <div className="stats-grid">
        <div className="glass-card">
          <div className="metric-label">Total Devices</div>
          <div className="metric-val">{devices.length}</div>
        </div>
        <div className="glass-card">
          <div className="metric-label">Online</div>
          <div className="metric-val">{onlineCount}</div>
        </div>
        <div className="glass-card">
          <div className="metric-label">Pending Approval</div>
          <div className="metric-val">{pending.length}</div>
        </div>
        <div className="glass-card">
          <div className="metric-label">Active Alerts</div>
          <div className="metric-val" style={{ color: faultCount ? "var(--danger)" : "var(--mint-bright)" }}>
            {faultCount}
          </div>
        </div>
      </div>

      {categories.sensor.length > 0 && (
        <section>
          <h2 style={{ fontSize: "1.05rem", color: "var(--mint-bright)", marginBottom: 12 }}>Sensors</h2>
          <div className="card-grid">
            {categories.sensor.map((d) => (
              <SensorCard key={d.device_id} device={d} onRefresh={refresh} />
            ))}
          </div>
        </section>
      )}

      {categories.relay_module.length > 0 && (
        <section>
          <h2 style={{ fontSize: "1.05rem", color: "var(--mint-bright)", marginBottom: 12 }}>Smart Relays</h2>
          <div className="card-grid">
            {categories.relay_module.map((d) => (
              <RelayCard key={d.device_id} device={d} onRefresh={refresh} />
            ))}
          </div>
        </section>
      )}

      {categories.modbus_rtu.length > 0 && (
        <section>
          <h2 style={{ fontSize: "1.05rem", color: "var(--mint-bright)", marginBottom: 12 }}>Modbus RTU / PLC</h2>
          <div className="card-grid">
            {categories.modbus_rtu.map((d) => (
              <ModbusCard key={d.device_id} device={d} onRefresh={refresh} />
            ))}
          </div>
        </section>
      )}
    </SidebarLayout>
  );
}
