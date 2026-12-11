"use client";

import { SidebarLayout } from "@/components/SidebarLayout";
import { ModbusCard } from "@/components/cards/ModbusCard";
import { useGatewayData } from "@/lib/useGatewayData";

export default function ModbusPage() {
  const { categories, pending, refresh } = useGatewayData();

  return (
    <SidebarLayout pending={pending} onResolved={refresh}>
      <div className="topbar">
        <div>
          <h1 className="page-title">Modbus RTU / VFD / PLC</h1>
          <p className="page-subtitle">Read holding/input registers, toggle coils, and write VFD/PLC setpoints</p>
        </div>
        <button className="glass-btn" onClick={refresh}>Refresh</button>
      </div>
      <div className="card-grid">
        {categories.modbus_rtu.map((d) => (
          <ModbusCard key={d.device_id} device={d} onRefresh={refresh} />
        ))}
        {!categories.modbus_rtu.length && (
          <div className="glass-card" style={{ color: "var(--text-muted)" }}>No Modbus RTU devices detected yet.</div>
        )}
      </div>
    </SidebarLayout>
  );
}
