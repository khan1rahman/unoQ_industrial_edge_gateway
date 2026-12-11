"use client";

import { SidebarLayout } from "@/components/SidebarLayout";
import { RelayCard } from "@/components/cards/RelayCard";
import { useGatewayData } from "@/lib/useGatewayData";

export default function RelaysPage() {
  const { categories, pending, refresh } = useGatewayData();

  return (
    <SidebarLayout pending={pending} onResolved={refresh}>
      <div className="topbar">
        <div>
          <h1 className="page-title">Smart Relays</h1>
          <p className="page-subtitle">Individual channel naming, glowing control buttons, cyclic & acyclic timers</p>
        </div>
        <button className="glass-btn" onClick={refresh}>Refresh</button>
      </div>
      <div className="card-grid">
        {categories.relay_module.map((d) => (
          <RelayCard key={d.device_id} device={d} onRefresh={refresh} />
        ))}
        {!categories.relay_module.length && (
          <div className="glass-card" style={{ color: "var(--text-muted)" }}>No smart relay modules onboarded yet.</div>
        )}
      </div>
    </SidebarLayout>
  );
}
