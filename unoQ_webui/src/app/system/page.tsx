"use client";

import { useCallback, useEffect, useState } from "react";
import { SidebarLayout } from "@/components/SidebarLayout";
import { apiFetch } from "@/lib/api";
import { useGatewayData } from "@/lib/useGatewayData";

export default function SystemPage() {
  const { pending, refresh } = useGatewayData();
  const [repoUrl, setRepoUrl] = useState("");
  const [branch, setBranch] = useState("develop");
  const [username, setUsername] = useState("");
  const [token, setToken] = useState("");
  const [hasToken, setHasToken] = useState(false);
  const [sudoPassword, setSudoPassword] = useState("");
  const [hasSudoPassword, setHasSudoPassword] = useState(false);
  const [updateStatus, setUpdateStatus] = useState("idle");
  const [updateMsg, setUpdateMsg] = useState("");

  const [ec2Url, setEc2Url] = useState("");
  const [awsEndpoint, setAwsEndpoint] = useState("");
  const [syncEnabled, setSyncEnabled] = useState(false);

  const loadGit = useCallback(async () => {
    try {
      const g = await apiFetch("/api/system/git");
      setRepoUrl((prev) => prev || g.repo_url || "");
      setBranch((prev) => prev || g.branch || "develop");
      setUsername((prev) => prev || g.username || "");
      setHasToken(Boolean(g.has_token));
      setHasSudoPassword(Boolean(g.has_sudo_password));
      setUpdateStatus(g.last_update_status || "idle");
      if (g.last_update_message) setUpdateMsg(g.last_update_message);
    } catch {
      // ignore
    }
  }, []);

  useEffect(() => {
    loadGit();
    apiFetch("/api/system/cloud").then((c) => {
      setEc2Url(c.ec2_api_url || "");
      setAwsEndpoint(c.aws_iot_endpoint || "");
      setSyncEnabled(Boolean(c.sync_enabled));
    }).catch(() => {});
  }, [loadGit]);

  useEffect(() => {
    if (updateStatus !== "requested" && updateStatus !== "updating") return;
    const timer = setInterval(loadGit, 3000);
    return () => clearInterval(timer);
  }, [updateStatus, loadGit]);

  async function saveGit(e: React.FormEvent) {
    e.preventDefault();
    await apiFetch("/api/system/git", {
      method: "PUT",
      body: JSON.stringify({
        repo_url: repoUrl,
        branch,
        username,
        token,
        sudo_password: sudoPassword,
      }),
    });
    if (token.trim()) setHasToken(true);
    if (sudoPassword) setHasSudoPassword(true);
    setToken("");
    setSudoPassword("");
    setUpdateMsg("Git & sudo credentials saved.");
  }

  async function triggerUpdate() {
    const res = await apiFetch("/api/system/git/update", { method: "POST" });
    setUpdateStatus(res.status || "requested");
    setUpdateMsg(res.message || "Update queued.");
  }

  async function saveCloud(e: React.FormEvent) {
    e.preventDefault();
    await apiFetch("/api/system/cloud", {
      method: "PUT",
      body: JSON.stringify({ ec2_api_url: ec2Url, aws_iot_endpoint: awsEndpoint, sync_enabled: syncEnabled }),
    });
    setUpdateMsg("Cloud sync settings saved.");
  }

  return (
    <SidebarLayout pending={pending} onResolved={refresh}>
      <div className="topbar">
        <div>
          <h1 className="page-title">System, GitHub Updates &amp; Cloud Sync</h1>
          <p className="page-subtitle">Manage GitHub update credentials and EC2 / AWS IoT Core synchronization</p>
        </div>
      </div>

      {updateMsg && (
        <div
          className="glass-card"
          style={{
            borderColor: updateStatus === "failed" ? "rgba(248,113,113,0.55)" : "var(--mint-bright)",
            color: updateStatus === "failed" ? "var(--danger)" : "var(--mint-bright)",
          }}
        >
          <strong>[{updateStatus.toUpperCase()}]</strong> {updateMsg}
        </div>
      )}

      <div className="card-grid">
        <form className="glass-card" onSubmit={saveGit} style={{ display: "grid", gap: 10 }}>
          <h3 style={{ margin: 0, color: "var(--mint-bright)" }}>GitHub Repository &amp; Credentials</h3>
          <input className="glass-input" placeholder="Repository URL" value={repoUrl} onChange={(e) => setRepoUrl(e.target.value)} />
          <input className="glass-input" placeholder="Branch (e.g. develop)" value={branch} onChange={(e) => setBranch(e.target.value)} />
          <input className="glass-input" placeholder="Git Username" value={username} onChange={(e) => setUsername(e.target.value)} />
          <input
            type="password"
            className="glass-input"
            placeholder={hasToken ? "GitHub PAT stored (leave blank to keep)" : "GitHub Personal Access Token"}
            value={token}
            onChange={(e) => setToken(e.target.value)}
          />
          <input
            type="password"
            className="glass-input"
            placeholder={hasSudoPassword ? "Sudo password stored (leave blank to keep)" : "UNO Q Sudo User Password"}
            value={sudoPassword}
            onChange={(e) => setSudoPassword(e.target.value)}
          />
          <div style={{ display: "flex", gap: 10, justifyContent: "flex-end" }}>
            <button type="submit" className="glass-btn">Save Credentials</button>
            <button
              type="button"
              className="glass-btn primary"
              disabled={updateStatus === "updating"}
              onClick={triggerUpdate}
            >
              {updateStatus === "updating" ? "Updating..." : "Fetch & Update from GitHub"}
            </button>
          </div>
        </form>

        <form className="glass-card" onSubmit={saveCloud} style={{ display: "grid", gap: 10 }}>
          <h3 style={{ margin: 0, color: "var(--mint-bright)" }}>EC2 &amp; AWS IoT Core Sync</h3>
          <input className="glass-input" placeholder="EC2 FastAPI URL (https://...)" value={ec2Url} onChange={(e) => setEc2Url(e.target.value)} />
          <input className="glass-input" placeholder="AWS IoT Core Endpoint" value={awsEndpoint} onChange={(e) => setAwsEndpoint(e.target.value)} />
          <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: "0.86rem" }}>
            <input type="checkbox" checked={syncEnabled} onChange={(e) => setSyncEnabled(e.target.checked)} />
            Enable Cloud UI Synchronization
          </label>
          <div style={{ display: "flex", justifyContent: "flex-end" }}>
            <button type="submit" className="glass-btn primary">Save Cloud Config</button>
          </div>
        </form>
      </div>
    </SidebarLayout>
  );
}
