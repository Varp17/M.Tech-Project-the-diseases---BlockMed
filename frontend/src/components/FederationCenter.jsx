import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { requestJson } from "../api";
import HospitalEnrollment from "./federation/HospitalEnrollment";
import {
  computeAverageCallbackLatency,
  formatAge,
  formatCallbackStatus,
  formatCredentialStatus,
  formatDevice,
  formatLatency,
  getStatusMeta,
  getStatusToneHex,
} from "../federation/status";

const card = {
  background: "#ffffff",
  border: "1px solid #e2e8f0",
  borderRadius: "14px",
  padding: "1.25rem",
  boxShadow: "0 1px 3px rgba(15,23,42,0.05)",
};

const pill = (bg, color, border) => ({
  display: "inline-flex",
  alignItems: "center",
  gap: "0.35rem",
  padding: "0.28rem 0.65rem",
  borderRadius: "999px",
  fontSize: "0.75rem",
  fontWeight: 600,
  background: bg,
  color,
  border: `1px solid ${border}`,
});

export default function FederationCenter({ user }) {
  const [summary, setSummary] = useState(null);
  const [events, setEvents] = useState([]);
  const [loading, setLoading] = useState(true);
  const [stale, setStale] = useState(false);
  const [lastUpdated, setLastUpdated] = useState(null);
  const [busyId, setBusyId] = useState(null);
  const [error, setError] = useState(null);
  const [selectedNodeId, setSelectedNodeId] = useState(null);
  const [eventFilter, setEventFilter] = useState("all");
  const [showEnrollment, setShowEnrollment] = useState(false);
  const inFlightRef = useRef(false);

  const isAdmin = user?.role === "admin";

  const loadData = useCallback(async () => {
    if (inFlightRef.current) return;
    inFlightRef.current = true;
    try {
      const [stRes, evRes] = await Promise.all([
        requestJson("/api/federation/status"),
        requestJson("/api/federation/events?limit=50"),
      ]);
      setSummary(stRes);
      setEvents(evRes.items || []);
      setStale(false);
      setError(null);
      setLastUpdated(new Date().toLocaleTimeString());
    } catch (err) {
      setStale(true);
      setError(err.message || "Failed to refresh federation status");
    } finally {
      setLoading(false);
      inFlightRef.current = false;
    }
  }, []);

  useEffect(() => {
    const initialTimer = setTimeout(() => {
      void loadData();
    }, 0);
    const timer = setInterval(() => {
      if (document.visibilityState === "visible") void loadData();
    }, 5000);
    const onVis = () => {
      if (document.visibilityState === "visible") void loadData();
    };
    document.addEventListener("visibilitychange", onVis);
    return () => {
      clearTimeout(initialTimer);
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onVis);
    };
  }, [loadData]);

  const act = async (nodeId, action, confirmText = null) => {
    if (confirmText && !window.confirm(confirmText)) return;
    setBusyId(nodeId);
    setError(null);
    try {
      await requestJson(`/api/federation/nodes/${nodeId}/${action}`, {
        method: "POST",
        body: JSON.stringify({ reason: `Operator ${action} via Federation Center` }),
      });
      await loadData();
    } catch (err) {
      setError(err.message || `Action ${action} failed`);
    } finally {
      setBusyId(null);
    }
  };

  const counts = summary?.counts || {};
  const nodes = useMemo(() => summary?.nodes || [], [summary]);
  const selectedNode = useMemo(() => nodes.find((n) => n.node_id === selectedNodeId) || null, [nodes, selectedNodeId]);
  const avgLatency = useMemo(() => formatLatency(computeAverageCallbackLatency(nodes)), [nodes]);
  const filteredEvents = useMemo(() => (eventFilter === "all" ? events : events.filter((ev) => ev.node_id === eventFilter)), [events, eventFilter]);

  const coordUp = !stale && summary != null;
  const monitor = summary?.health_monitor;
  const monitorLabel = !monitor ? "Monitor: Unavailable" : monitor.worker_running ? "Monitor: Active" : "Monitor: Stopped";
  const monitorStyle = !monitor
    ? pill("#f1f5f9", "#475569", "#cbd5e1")
    : monitor.worker_running
      ? pill("#ecfdf5", "#065f46", "#a7f3d0")
      : pill("#fef2f2", "#b91c1c", "#fecaca");

  const BLOCKED_APPROVAL_STATES = new Set(["SUSPENDED", "CREDENTIAL_REVOKED", "CREDENTIAL_INVALID", "CREDENTIAL_RECOVERY_REQUIRED"]);
  const canApproveNode = (n) => !n.approved && !n.suspended && !BLOCKED_APPROVAL_STATES.has(n.connection_state) && n.credential_status !== "revoked";

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
      <div style={card}>
        <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: "0.75rem", marginBottom: "1rem" }}>
          <div>
            <h2 style={{ fontSize: "1.1rem", fontWeight: 700, color: "#0f172a", margin: 0 }}>Federation Center</h2>
            <p style={{ fontSize: "0.8rem", color: "#64748b", margin: "0.2rem 0 0" }}>
              Manage participating research hospitals, monitor communication and review federation activity.
            </p>
          </div>
          <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: "0.5rem" }}>
            <span style={coordUp ? pill("#ecfdf5", "#065f46", "#a7f3d0") : pill("#fffbeb", "#92400e", "#fde68a")}>
              {coordUp ? "Coordinator UP" : "Data may be stale"}
            </span>
            <span style={monitorStyle}>{monitorLabel}</span>
            <span style={{ fontSize: "0.75rem", color: "#64748b" }}>
              {lastUpdated ? `Updated ${lastUpdated}` : "Waiting"} · Auto 5s
            </span>
            <button type="button" onClick={loadData} style={{ padding: "0.4rem 0.75rem", borderRadius: "8px", border: "1px solid #cbd5e1", background: "#fff", color: "#334155", fontSize: "0.78rem", fontWeight: 600, cursor: "pointer" }}>
              Refresh
            </button>
            {isAdmin && (
              <button type="button" onClick={() => setShowEnrollment(true)} style={{ padding: "0.4rem 0.85rem", borderRadius: "8px", border: "none", background: "#1a73e8", color: "#fff", fontSize: "0.78rem", fontWeight: 600, cursor: "pointer" }}>
                + Add Hospital
              </button>
            )}
          </div>
        </div>

        {error && (
          <div style={{ marginBottom: "1rem", background: "#fef2f2", border: "1px solid #fecaca", color: "#b91c1c", borderRadius: "8px", padding: "0.6rem 0.85rem", fontSize: "0.8rem" }}>
            {error}{stale ? " — showing last known values." : ""}
          </div>
        )}

        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(120px, 1fr))", gap: "0.75rem", marginBottom: "1rem" }}>
          {[
            ["Registered", counts.total_registered ?? 0],
            ["Online", counts.online ?? 0],
            ["Pending", counts.pending_approval ?? 0],
            ["Degraded", counts.degraded ?? 0],
            ["Offline", counts.offline ?? 0],
            ["Avg. Latency", avgLatency],
          ].map(([label, val]) => (
            <div key={label} style={{ border: "1px solid #e2e8f0", borderRadius: "10px", padding: "0.75rem 0.9rem", background: "#f8fafc" }}>
              <div style={{ fontSize: "0.72rem", color: "#64748b", fontWeight: 600 }}>{label}</div>
              <div style={{ fontSize: "1.25rem", fontWeight: 700, color: "#0f172a", marginTop: "0.15rem" }}>{val}</div>
            </div>
          ))}
        </div>

        <div style={{ border: "1px solid #e2e8f0", borderRadius: "10px", padding: "1rem", background: "#f8fafc", marginBottom: "1rem" }}>
          <div style={{ fontSize: "0.82rem", fontWeight: 700, color: "#334155", marginBottom: "0.5rem" }}>Live Federation Topology</div>
          {nodes.length === 0 ? (
            <p style={{ fontSize: "0.82rem", color: "#64748b", margin: 0 }}>
              No registered hospitals yet. Click <strong>+ Add Hospital</strong> or run <code>START_FEDERATION.bat</code>.
            </p>
          ) : (
            <svg viewBox="0 0 600 220" style={{ width: "100%", maxWidth: "640px", height: "190px", display: "block", margin: "0 auto" }} role="img" aria-label="Federation topology diagram">
              {nodes.map((n, idx) => {
                const angle = (idx / Math.max(nodes.length, 1)) * Math.PI * 2 - Math.PI / 2;
                const x = 300 + Math.cos(angle) * 190;
                const y = 110 + Math.sin(angle) * 75;
                const color = getStatusToneHex(n.connection_state);
                const meta = getStatusMeta(n.connection_state);
                return (
                  <g key={n.node_id}>
                    <line x1="300" y1="110" x2={x} y2={y} stroke={color} strokeWidth="2.5" strokeDasharray={n.connection_state === "ONLINE" ? undefined : "5,4"} />
                    <g role="button" tabIndex={0} aria-label={`${n.site_name}, ${meta.label}`} onClick={() => setSelectedNodeId(n.node_id)} onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && setSelectedNodeId(n.node_id)} style={{ cursor: "pointer" }}>
                      <circle cx={x} cy={y} r="18" fill={color} opacity="0.18" />
                      <circle cx={x} cy={y} r="10" fill={color} />
                      <text x={x} y={y + 28} textAnchor="middle" fontSize="11" fontWeight="600" fill="#0f172a">{n.site_name}</text>
                      <text x={x} y={y + 41} textAnchor="middle" fontSize="9.5" fill="#475569">{meta.label}</text>
                    </g>
                  </g>
                );
              })}
              <circle cx="300" cy="110" r="24" fill="#1e293b" />
              <text x="300" y="114" textAnchor="middle" fontSize="10" fontWeight="700" fill="#ffffff">COORD</text>
            </svg>
          )}
        </div>

        {loading ? (
          <p style={{ fontSize: "0.85rem", color: "#64748b" }}>Loading research nodes...</p>
        ) : nodes.length > 0 && (
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))", gap: "0.85rem" }}>
            {nodes.map((n) => {
              const meta = getStatusMeta(n.connection_state);
              const color = getStatusToneHex(n.connection_state);
              return (
                <div key={n.node_id} style={{ border: "1px solid #e2e8f0", borderRadius: "10px", padding: "0.9rem", fontSize: "0.78rem", display: "flex", flexDirection: "column", gap: "0.45rem" }}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start" }}>
                    <div>
                      <div style={{ fontWeight: 700, color: "#0f172a", fontSize: "0.9rem" }}>{n.site_name}</div>
                      <div style={{ fontFamily: "monospace", color: "#64748b", fontSize: "0.72rem" }}>{n.node_id}</div>
                    </div>
                    <span style={pill(`${color}20`, color, `${color}55`)}>{meta.label}</span>
                  </div>
                  <div style={{ color: "#475569", lineHeight: 1.5 }}>
                    <div>Approval: {n.approved ? "Approved" : "Pending"} · Creds: {formatCredentialStatus(n.credential_status)}</div>
                    <div>Last heartbeat: {formatAge(n.heartbeat_age_s)}</div>
                    <div>Callback: {formatCallbackStatus(n.health_reachable)} · Latency: {formatLatency(n.health_latency_ms)}</div>
                  </div>
                  <div style={{ display: "flex", flexWrap: "wrap", gap: "0.35rem", paddingTop: "0.4rem", borderTop: "1px solid #f1f5f9" }}>
                    <button type="button" onClick={() => setSelectedNodeId(n.node_id)} style={{ padding: "0.3rem 0.6rem", borderRadius: "6px", border: "1px solid #cbd5e1", background: "#fff", cursor: "pointer", fontSize: "0.74rem" }}>Details</button>
                    {isAdmin && canApproveNode(n) && (
                      <button type="button" disabled={busyId === n.node_id} onClick={() => act(n.node_id, "approve")} style={{ padding: "0.3rem 0.6rem", borderRadius: "6px", border: "none", background: "#059669", color: "#fff", cursor: "pointer", fontSize: "0.74rem" }}>Approve</button>
                    )}
                    {isAdmin && (!n.suspended ? (
                      <button type="button" disabled={busyId === n.node_id} onClick={() => act(n.node_id, "suspend", `Suspend ${n.site_name}?`)} style={{ padding: "0.3rem 0.6rem", borderRadius: "6px", border: "none", background: "#d97706", color: "#fff", cursor: "pointer", fontSize: "0.74rem" }}>Suspend</button>
                    ) : (
                      <button type="button" disabled={busyId === n.node_id} onClick={() => act(n.node_id, "resume")} style={{ padding: "0.3rem 0.6rem", borderRadius: "6px", border: "none", background: "#1a73e8", color: "#fff", cursor: "pointer", fontSize: "0.74rem" }}>Resume</button>
                    ))}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {selectedNode && (() => {
        const nodeEvents = events.filter((ev) => ev.node_id === selectedNode.node_id);
        const tasks = Array.isArray(selectedNode.supported_tasks) ? selectedNode.supported_tasks : [];
        return (
          <div style={card}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "0.75rem" }}>
              <div>
                <h3 style={{ margin: 0, fontSize: "1rem", fontWeight: 700, color: "#0f172a" }}>{selectedNode.site_name} ({selectedNode.node_id}) — Live Details</h3>
                <div style={{ fontSize: "0.74rem", color: "#64748b", marginTop: "0.15rem" }}>
                  Registered: {selectedNode.registered_at || "Unavailable"} · Version: {selectedNode.software_version || "Unavailable"}
                </div>
              </div>
              <button type="button" onClick={() => setSelectedNodeId(null)} style={{ padding: "0.3rem 0.65rem", borderRadius: "6px", border: "1px solid #cbd5e1", background: "#fff", cursor: "pointer", fontSize: "0.75rem" }}>Close</button>
            </div>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(210px, 1fr))", gap: "0.75rem", fontSize: "0.8rem", color: "#334155", marginBottom: "0.85rem" }}>
              <div style={{ border: "1px solid #e2e8f0", borderRadius: "8px", padding: "0.75rem", background: "#f8fafc" }}>
                <div style={{ fontWeight: 700, marginBottom: "0.35rem", color: "#0f172a" }}>Connectivity &amp; Health</div>
                <div>State: <strong>{getStatusMeta(selectedNode.connection_state).label}</strong></div>
                <div>Endpoint: {selectedNode.host}:{selectedNode.port}</div>
                <div>Heartbeat age: {formatAge(selectedNode.heartbeat_age_s)}</div>
                <div>Callback: {formatCallbackStatus(selectedNode.health_reachable)}</div>
                <div>Latency: {formatLatency(selectedNode.health_latency_ms)}</div>
              </div>
              <div style={{ border: "1px solid #e2e8f0", borderRadius: "8px", padding: "0.75rem", background: "#f8fafc" }}>
                <div style={{ fontWeight: 700, marginBottom: "0.35rem", color: "#0f172a" }}>Environment &amp; Credentials</div>
                <div>Approval: {selectedNode.approved ? "Approved" : "Pending"}</div>
                <div>Credential state: {formatCredentialStatus(selectedNode.credential_status)}</div>
                <div>Credential version: {selectedNode.credential_version ?? "—"}</div>
                <div>PID: {selectedNode.resources?.pid ?? "—"} · Device: {formatDevice(selectedNode.resources?.device)}</div>
                <div>CPU: {selectedNode.resources?.cpu_percent != null ? `${selectedNode.resources.cpu_percent}%` : "Not reported"} · RAM: {selectedNode.resources?.memory_mb != null ? `${selectedNode.resources.memory_mb} MB` : "Not reported"}</div>
              </div>
              <div style={{ border: "1px solid #e2e8f0", borderRadius: "8px", padding: "0.75rem", background: "#f8fafc" }}>
                <div style={{ fontWeight: 700, marginBottom: "0.35rem", color: "#0f172a" }}>Tasks, Model &amp; Contributions</div>
                <div style={{ marginBottom: "0.25rem" }}>
                  Tasks: {tasks.length > 0 ? tasks.join(", ") : "None reported"}
                </div>
                <div>Active model: {selectedNode.current_model_id || "Not assigned"}</div>
                <div>Recorded events: <strong>{nodeEvents.length}</strong></div>
                <div style={{ marginTop: "0.35rem", fontSize: "0.73rem", color: "#64748b" }}>
                  Local accuracy, oncology metrics &amp; FL round contributions: Not reported yet (Phase 8.2+ hospital-local FL).
                </div>
              </div>
              <div style={{ border: "1px solid #e2e8f0", borderRadius: "8px", padding: "0.75rem", background: "#f8fafc" }}>
                <div style={{ fontWeight: 700, marginBottom: "0.35rem", color: "#0f172a" }}>Operator Action</div>
                <div>{getStatusMeta(selectedNode.connection_state).action}</div>
                {selectedNode.last_error && (
                  <div style={{ marginTop: "0.35rem", color: "#b91c1c", fontSize: "0.75rem" }}>Last error: {selectedNode.last_error}</div>
                )}
              </div>
            </div>
            <div style={{ borderTop: "1px solid #e2e8f0", paddingTop: "0.65rem" }}>
              <div style={{ fontWeight: 700, fontSize: "0.82rem", color: "#0f172a", marginBottom: "0.4rem" }}>Recent Events for {selectedNode.node_id}</div>
              {nodeEvents.length === 0 ? (
                <div style={{ fontSize: "0.78rem", color: "#64748b" }}>No events recorded for this hospital yet.</div>
              ) : (
                <div style={{ display: "flex", flexDirection: "column", gap: "0.3rem", maxHeight: "150px", overflowY: "auto", fontSize: "0.78rem" }}>
                  {nodeEvents.slice(0, 8).map((ev) => (
                    <div key={ev.id} style={{ display: "flex", justifyContent: "space-between", gap: "0.5rem", borderBottom: "1px solid #f1f5f9", paddingBottom: "0.25rem" }}>
                      <span><strong>{ev.event_type}</strong> · by {ev.actor}</span>
                      <span style={{ color: "#94a3b8", fontSize: "0.72rem" }}>{ev.timestamp}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        );
      })()}

      <div style={card}>
        <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: "0.5rem", marginBottom: "0.65rem" }}>
          <h3 style={{ margin: 0, fontSize: "0.95rem", fontWeight: 700, color: "#0f172a" }}>Recent Federation Activity</h3>
          <select value={eventFilter} onChange={(e) => setEventFilter(e.target.value)} aria-label="Filter events by hospital" style={{ padding: "0.35rem 0.6rem", borderRadius: "8px", border: "1px solid #cbd5e1", fontSize: "0.78rem" }}>
            <option value="all">All hospitals</option>
            {nodes.map((n) => (
              <option key={n.node_id} value={n.node_id}>{n.site_name}</option>
            ))}
          </select>
        </div>
        {filteredEvents.length === 0 ? (
          <p style={{ fontSize: "0.82rem", color: "#64748b", margin: 0 }}>No federation activity recorded for this filter.</p>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: "0.4rem", maxHeight: "220px", overflowY: "auto", fontSize: "0.8rem" }}>
            {filteredEvents.map((ev) => (
              <div key={ev.id} style={{ display: "flex", justifyContent: "space-between", gap: "0.5rem", borderBottom: "1px solid #f1f5f9", paddingBottom: "0.35rem" }}>
                <span><strong>{ev.event_type}</strong> · {ev.node_id || "coordinator"} by {ev.actor}</span>
                <span style={{ color: "#94a3b8", fontSize: "0.74rem" }}>{ev.timestamp}</span>
              </div>
            ))}
          </div>
        )}
      </div>

      {showEnrollment && (
        <HospitalEnrollment nodes={nodes} onApprove={(id) => act(id, "approve")} onClose={() => setShowEnrollment(false)} onCreated={() => void loadData()} />
      )}
    </div>
  );
}
