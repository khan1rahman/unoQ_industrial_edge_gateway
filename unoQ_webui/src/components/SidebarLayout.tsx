"use client";

import { useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { apiFetch } from "@/lib/api";
import { PendingOnboarding } from "@/lib/useGatewayData";

interface OnboardingModalProps {
  pending: PendingOnboarding[];
  onResolved: () => void;
}

export function OnboardingModal({ pending, onResolved }: OnboardingModalProps) {
  const [zone, setZone] = useState("zone01");
  const [subzone, setSubzone] = useState("subzone01");
  const [location, setLocation] = useState("default");
  const [busy, setBusy] = useState(false);

  if (!pending.length) return null;
  const current = pending[0];

  async function handleAction(action: "approve" | "reject") {
    setBusy(true);
    try {
      if (action === "approve") {
        await apiFetch(`/api/onboarding/${encodeURIComponent(current.device_id)}/approve`, {
          method: "POST",
          body: JSON.stringify({ zone, subzone, location }),
        });
      } else {
        await apiFetch(`/api/onboarding/${encodeURIComponent(current.device_id)}/reject`, {
          method: "POST",
          body: JSON.stringify({ reason: "rejected_by_ui" }),
        });
      }
      onResolved();
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="modal-backdrop">
      <div className="modal-card">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
          <h3 style={{ margin: 0, color: "var(--mint-bright)" }}>New Device Onboarding</h3>
          <span className="badge warn">{pending.length} pending</span>
        </div>
        <p style={{ color: "var(--text-muted)", fontSize: "0.86rem", marginTop: 8 }}>
          Device identity and factory token verified. Approve to provision MQTT credentials and add card.
        </p>
        <div style={{ display: "grid", gap: 6, margin: "14px 0", fontSize: "0.86rem" }}>
          <div><strong>Device ID:</strong> {current.device_id}</div>
          <div><strong>Type:</strong> {current.device_type} ({current.payload_schema})</div>
          <div><strong>MAC:</strong> {current.mac_id}</div>
        </div>

        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: 8, marginBottom: 16 }}>
          <div>
            <label style={{ fontSize: "0.75rem", color: "var(--text-muted)" }}>Zone</label>
            <input className="glass-input" value={zone} onChange={(e) => setZone(e.target.value)} />
          </div>
          <div>
            <label style={{ fontSize: "0.75rem", color: "var(--text-muted)" }}>Subzone</label>
            <input className="glass-input" value={subzone} onChange={(e) => setSubzone(e.target.value)} />
          </div>
          <div>
            <label style={{ fontSize: "0.75rem", color: "var(--text-muted)" }}>Location</label>
            <input className="glass-input" value={location} onChange={(e) => setLocation(e.target.value)} />
          </div>
        </div>

        <div style={{ display: "flex", justifyContent: "flex-end", gap: 10 }}>
          <button className="glass-btn danger" disabled={busy} onClick={() => handleAction("reject")}>
            Reject
          </button>
          <button className="glass-btn primary" disabled={busy} onClick={() => handleAction("approve")}>
            {busy ? "Processing..." : "Approve & Provision"}
          </button>
        </div>
      </div>
    </div>
  );
}

const NAV_ITEMS = [
  { href: "/", label: "Overview", icon: "◈" },
  { href: "/sensors/", label: "Sensors", icon: "◉" },
  { href: "/relays/", label: "Smart Relays", icon: "⚡" },
  { href: "/modbus/", label: "Modbus / PLC", icon: "⊞" },
  { href: "/automation/", label: "Automation", icon: "⟳" },
  { href: "/alerts/", label: "Alerts", icon: "▲" },
  { href: "/system/", label: "System & Cloud", icon: "⚙" },
];

export function SidebarLayout({
  children,
  pending,
  onResolved,
}: {
  children: React.ReactNode;
  pending: PendingOnboarding[];
  onResolved: () => void;
}) {
  const [collapsed, setCollapsed] = useState(false);
  const pathname = usePathname();

  return (
    <div className="app-shell">
      <aside className={`sidebar ${collapsed ? "collapsed" : ""}`}>
        <div className="sidebar-header">
          {!collapsed && <span className="brand-title">UNO Q EDGE</span>}
          <button
            className="glass-btn"
            style={{ padding: "6px 10px" }}
            onClick={() => setCollapsed((c) => !c)}
            title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          >
            {collapsed ? "»" : "«"}
          </button>
        </div>
        <nav className="nav-list">
          {NAV_ITEMS.map((item) => {
            const active =
              item.href === "/"
                ? pathname === "/"
                : pathname?.startsWith(item.href.replace(/\/$/, ""));
            return (
              <Link
                key={item.href}
                href={item.href}
                className={`nav-item ${active ? "active" : ""}`}
              >
                <span style={{ fontSize: "1.05rem", width: 22, textAlign: "center" }}>{item.icon}</span>
                {!collapsed && <span>{item.label}</span>}
              </Link>
            );
          })}
        </nav>
      </aside>
      <main className="main-area">{children}</main>
      <OnboardingModal pending={pending} onResolved={onResolved} />
    </div>
  );
}
