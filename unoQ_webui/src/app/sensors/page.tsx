"use client";

import { SidebarLayout } from "@/components/SidebarLayout";
import { SensorCard } from "@/components/cards/SensorCard";
import { useGatewayData } from "@/lib/useGatewayData";

export default function SensorsPage() {
  const { categories, pending, refresh } = useGatewayData();

  return (
    <SidebarLayout pending={pending} onResolved={refresh}>
      <div className="topbar">
        <div>
          <h1 className="page-title">Sensors</h1>
          <p className="page-subtitle">Live temperature, humidity, distance & location management</p>
        </div>
        <button className="glass-btn" onClick={refresh}>Refresh</button>
      </div>
      <div className="card-grid">
        {categories.sensor.map((d) => (
          <SensorCard key={d.device_id} device={d} onRefresh={refresh} />
        ))}
        {!categories.sensor.length && (
          <div className="glass-card" style={{ color: "var(--text-muted)" }}>No sensor devices onboarded yet.</div>
        )}
      </div>
    </SidebarLayout>
  );
}
