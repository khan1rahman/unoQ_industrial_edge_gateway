"use client";

import { useCallback, useEffect, useState } from "react";
import { SidebarLayout } from "@/components/SidebarLayout";
import { apiFetch, getApiBase } from "@/lib/api";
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
  const [awsPort, setAwsPort] = useState("8883");
  const [awsClientId, setAwsClientId] = useState("unoq_gateway_01");
  const [awsTopicPrefix, setAwsTopicPrefix] = useState("unoq/unoq_gateway_01");
  const [awsEnabled, setAwsEnabled] = useState(false);
  const [syncEnabled, setSyncEnabled] = useState(false);

  const [certsStatus, setCertsStatus] = useState({
    root_ca: false,
    device_cert: false,
    private_key: false,
    public_key: false,
  });
  const [bridgeStatus, setBridgeStatus] = useState({
    mode: "unknown",
    aws_connected: false,
    local_mqtt: false,
    outbox_pending: 0,
  });
  const [rootCaFile, setRootCaFile] = useState<File | null>(null);
  const [deviceCertFile, setDeviceCertFile] = useState<File | null>(null);
  const [privateKeyFile, setPrivateKeyFile] = useState<File | null>(null);
  const [publicKeyFile, setPublicKeyFile] = useState<File | null>(null);
  const [uploadingCerts, setUploadingCerts] = useState(false);
  const [savingCloud, setSavingCloud] = useState(false);
  const [cloudMsg, setCloudMsg] = useState("");
  const [cloudError, setCloudError] = useState(false);

  const [esp32Info, setEsp32Info] = useState<{
    broker_host: string;
    broker_port: number;
    tls_server_name: string;
    ca_cert_available: boolean;
    files: { label: string; path: string; target: string }[];
  } | null>(null);
  const [copiedPath, setCopiedPath] = useState("");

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

  const loadCloud = useCallback(async (populateFields: boolean) => {
    try {
      const c = await apiFetch("/api/system/cloud");
      if (populateFields) {
        setEc2Url(c.ec2_api_url || "");
        setAwsEndpoint(c.aws_iot_endpoint || "");
        setAwsPort(String(c.aws_iot_port || 8883));
        setAwsClientId(c.aws_iot_client_id || "unoq_gateway_01");
        setAwsTopicPrefix(c.aws_iot_topic_prefix || "unoq/unoq_gateway_01");
        setAwsEnabled(Boolean(c.aws_iot_enabled));
        setSyncEnabled(Boolean(c.sync_enabled));
      }
      if (c.certs) setCertsStatus(c.certs);
      if (c.bridge) setBridgeStatus(c.bridge);
    } catch {
      // ignore
    }
  }, []);

  useEffect(() => {
    loadGit();
    loadCloud(true);
    apiFetch("/api/system/esp32").then(setEsp32Info).catch(() => {});
    const timer = setInterval(() => loadCloud(false), 5000);
    return () => clearInterval(timer);
  }, [loadGit, loadCloud]);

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
    setSavingCloud(true);
    setCloudError(false);
    setCloudMsg("");
    try {
      await apiFetch("/api/system/cloud", {
        method: "PUT",
        body: JSON.stringify({
          ec2_api_url: ec2Url,
          aws_iot_endpoint: awsEndpoint,
          aws_iot_port: Number(awsPort) || 8883,
          aws_iot_client_id: awsClientId,
          aws_iot_topic_prefix: awsTopicPrefix,
          aws_iot_enabled: awsEnabled,
          sync_enabled: syncEnabled,
        }),
      });
      setCloudMsg("Cloud & AWS IoT Core settings saved. Bridge reloads within 5 seconds.");
      loadCloud(false);
    } catch (err) {
      setCloudError(true);
      setCloudMsg(err instanceof Error ? err.message : "Failed to save Cloud & AWS settings.");
    } finally {
      setSavingCloud(false);
    }
  }

  async function uploadCerts() {
    if (!rootCaFile && !deviceCertFile && !privateKeyFile && !publicKeyFile) {
      setCloudError(true);
      setCloudMsg("Select at least one certificate or key file to upload.");
      return;
    }
    setUploadingCerts(true);
    setCloudError(false);
    setCloudMsg("");
    try {
      const body = {
        root_ca: rootCaFile ? await rootCaFile.text() : "",
        device_cert: deviceCertFile ? await deviceCertFile.text() : "",
        private_key: privateKeyFile ? await privateKeyFile.text() : "",
        public_key: publicKeyFile ? await publicKeyFile.text() : "",
      };
      const res = await apiFetch("/api/system/aws/certs", {
        method: "POST",
        body: JSON.stringify(body),
      });
      if (res.certs) setCertsStatus(res.certs);
      setRootCaFile(null);
      setDeviceCertFile(null);
      setPrivateKeyFile(null);
      setPublicKeyFile(null);
      setCloudMsg(`Uploaded AWS files: ${(res.saved_files || []).join(", ")}`);
      loadCloud(false);
    } catch (err) {
      setCloudError(true);
      setCloudMsg(err instanceof Error ? err.message : "Failed to upload AWS certificates.");
    } finally {
      setUploadingCerts(false);
    }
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
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
            <h3 style={{ margin: 0, color: "var(--mint-bright)" }}>EC2 &amp; AWS IoT Core Sync</h3>
            <span
              className={`status-pill ${bridgeStatus.aws_connected ? "online" : "offline"}`}
              style={{ fontSize: "0.76rem" }}
            >
              {bridgeStatus.aws_connected
                ? "AWS CONNECTED"
                : bridgeStatus.mode === "standby"
                  ? "STANDBY"
                  : "DISCONNECTED"}
            </span>
          </div>

          <input className="glass-input" placeholder="EC2 FastAPI URL (https://...)" value={ec2Url} onChange={(e) => setEc2Url(e.target.value)} />
          <input className="glass-input" placeholder="AWS IoT Core Endpoint (xxxx-ats.iot.<region>.amazonaws.com)" value={awsEndpoint} onChange={(e) => setAwsEndpoint(e.target.value)} />

          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: 8 }}>
            <input className="glass-input" placeholder="Port (8883)" value={awsPort} onChange={(e) => setAwsPort(e.target.value)} />
            <input className="glass-input" placeholder="Client ID" value={awsClientId} onChange={(e) => setAwsClientId(e.target.value)} />
            <input className="glass-input" placeholder="Topic Prefix" value={awsTopicPrefix} onChange={(e) => setAwsTopicPrefix(e.target.value)} />
          </div>

          <div style={{ display: "flex", flexWrap: "wrap", gap: 14, fontSize: "0.86rem" }}>
            <label style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <input type="checkbox" checked={awsEnabled} onChange={(e) => setAwsEnabled(e.target.checked)} />
              Enable AWS IoT Core Bridge
            </label>
            <label style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <input type="checkbox" checked={syncEnabled} onChange={(e) => setSyncEnabled(e.target.checked)} />
              Enable Cloud UI Synchronization
            </label>
          </div>

          <div style={{ borderTop: "1px solid rgba(255,255,255,0.08)", paddingTop: 10, display: "grid", gap: 8 }}>
            <div style={{ fontSize: "0.84rem", color: "var(--mint-bright)", fontWeight: 600 }}>
              AWS IoT Core Certificates &amp; Keys (stored in aws_secrets/)
            </div>

            <label style={{ display: "grid", gap: 4, fontSize: "0.8rem" }}>
              <span>Amazon Root CA (AmazonRootCA1.pem) — {certsStatus.root_ca ? "Uploaded" : "Missing"}</span>
              <input type="file" accept=".pem,.crt" className="glass-input" onChange={(e) => setRootCaFile(e.target.files?.[0] || null)} />
            </label>

            <label style={{ display: "grid", gap: 4, fontSize: "0.8rem" }}>
              <span>Device Certificate (device_certificate.pem.crt) — {certsStatus.device_cert ? "Uploaded" : "Missing"}</span>
              <input type="file" accept=".crt,.pem" className="glass-input" onChange={(e) => setDeviceCertFile(e.target.files?.[0] || null)} />
            </label>

            <label style={{ display: "grid", gap: 4, fontSize: "0.8rem" }}>
              <span>Private Key (private.pem.key) — {certsStatus.private_key ? "Uploaded" : "Missing"}</span>
              <input type="file" accept=".key,.pem" className="glass-input" onChange={(e) => setPrivateKeyFile(e.target.files?.[0] || null)} />
            </label>

            <label style={{ display: "grid", gap: 4, fontSize: "0.8rem" }}>
              <span>Public Key (public.pem.key, optional) — {certsStatus.public_key ? "Uploaded" : "Not set"}</span>
              <input type="file" accept=".key,.pem" className="glass-input" onChange={(e) => setPublicKeyFile(e.target.files?.[0] || null)} />
            </label>
          </div>

          {cloudMsg && (
            <div
              style={{
                fontSize: "0.82rem",
                padding: "8px 10px",
                borderRadius: 10,
                border: `1px solid ${cloudError ? "rgba(248,113,113,0.55)" : "var(--mint-bright)"}`,
                color: cloudError ? "var(--danger)" : "var(--mint-bright)",
                background: "rgba(0,0,0,0.22)",
              }}
            >
              {cloudMsg}
            </div>
          )}

          <div style={{ display: "flex", gap: 10, justifyContent: "flex-end", flexWrap: "wrap" }}>
            <button type="button" className="glass-btn" disabled={uploadingCerts} onClick={uploadCerts}>
              {uploadingCerts ? "Uploading..." : "Upload Certificates & Keys"}
            </button>
            <button type="submit" className="glass-btn primary" disabled={savingCloud}>
              {savingCloud ? "Saving..." : "Save Cloud & AWS Config"}
            </button>
          </div>
        </form>

        <div className="glass-card" style={{ display: "grid", gap: 10 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
            <h3 style={{ margin: 0, color: "var(--mint-bright)" }}>ESP32 Provisioning &amp; Firmware Paths</h3>
            {esp32Info?.ca_cert_available && (
              <a
                href={`${getApiBase()}/api/system/esp32/ca.crt`}
                className="glass-btn primary"
                style={{ textDecoration: "none", fontSize: "0.78rem", padding: "6px 10px" }}
              >
                Download ca.crt
              </a>
            )}
          </div>
          <div style={{ fontSize: "0.82rem", color: "var(--text-muted)" }}>
            Broker: <code>{esp32Info ? `${esp32Info.broker_host}:${esp32Info.broker_port}` : "192.168.68.129:8883"}</code>{" "}
            | TLS SNI: <code>{esp32Info?.tls_server_name || "unoq_mosquitto"}</code>
          </div>
          <div style={{ display: "grid", gap: 8 }}>
            {(esp32Info?.files || []).map((f) => (
              <div
                key={f.path}
                style={{
                  padding: "8px 10px",
                  borderRadius: 10,
                  background: "rgba(0,0,0,0.22)",
                  border: "1px solid rgba(255,255,255,0.08)",
                  display: "grid",
                  gap: 4,
                }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                  <span style={{ fontSize: "0.8rem", fontWeight: 600 }}>{f.label}</span>
                  <button
                    type="button"
                    className="glass-btn"
                    style={{ fontSize: "0.72rem", padding: "3px 8px" }}
                    onClick={() => {
                      navigator.clipboard?.writeText(f.path);
                      setCopiedPath(f.path);
                    }}
                  >
                    {copiedPath === f.path ? "Copied" : "Copy Path"}
                  </button>
                </div>
                <code style={{ fontSize: "0.74rem", wordBreak: "break-all", color: "var(--mint-bright)" }}>
                  {f.path}
                </code>
                <span style={{ fontSize: "0.72rem", color: "var(--text-muted)" }}>
                  Use in: <code>{f.target}</code>
                </span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </SidebarLayout>
  );
}
