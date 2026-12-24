export const STATUS_META = {
  UNCONFIGURED: { label: "Unconfigured", tone: "grey", badge: "bg-slate-100 text-slate-700 border-slate-200", action: "Configure node identity before enrolling." },
  ENROLLING: { label: "Enrolling", tone: "amber", badge: "bg-amber-100 text-amber-800 border-amber-200", action: "Waiting for hospital registration." },
  PENDING_APPROVAL: { label: "Pending Approval", tone: "amber", badge: "bg-amber-100 text-amber-800 border-amber-200", action: "Administrator approval required." },
  VERIFYING: { label: "Verifying", tone: "amber", badge: "bg-amber-100 text-amber-800 border-amber-200", action: "Waiting for authenticated heartbeat and callback." },
  ONLINE: { label: "Online", tone: "green", badge: "bg-emerald-100 text-emerald-800 border-emerald-200", action: "Healthy bidirectional communication." },
  IDLE: { label: "Idle", tone: "green", badge: "bg-emerald-100 text-emerald-800 border-emerald-200", action: "Healthy and ready for work." },
  BUSY: { label: "Busy", tone: "green", badge: "bg-blue-100 text-blue-800 border-blue-200", action: "Actively executing a task." },
  DEGRADED: { label: "Degraded", tone: "amber", badge: "bg-amber-100 text-amber-800 border-amber-200", action: "Heartbeat or callback communication is incomplete." },
  STALE: { label: "Stale", tone: "amber", badge: "bg-amber-100 text-amber-800 border-amber-200", action: "Last heartbeat is older than expected." },
  OFFLINE: { label: "Offline", tone: "red", badge: "bg-red-100 text-red-800 border-red-200", action: "Verify the hospital node process is running." },
  RECONNECTING: { label: "Reconnecting", tone: "amber", badge: "bg-amber-100 text-amber-800 border-amber-200", action: "Waiting for fresh verification after reconnect." },
  SUSPENDED: { label: "Suspended", tone: "grey", badge: "bg-slate-200 text-slate-700 border-slate-300", action: "Administratively suspended. Resume when ready." },
  AUTHENTICATION_FAILED: { label: "Auth Failed", tone: "red", badge: "bg-red-100 text-red-800 border-red-200", action: "Check operational credentials." },
  CREDENTIAL_MISSING: { label: "Credential Missing", tone: "red", badge: "bg-red-100 text-red-800 border-red-200", action: "Recover protected operational credentials." },
  CREDENTIAL_INVALID: { label: "Credential Invalid", tone: "red", badge: "bg-red-100 text-red-800 border-red-200", action: "Re-enroll or rotate credentials." },
  CREDENTIAL_REVOKED: { label: "Credential Revoked", tone: "red", badge: "bg-red-100 text-red-800 border-red-200", action: "New authorized enrollment is required." },
  CREDENTIAL_RECOVERY_REQUIRED: { label: "Recovery Required", tone: "red", badge: "bg-red-100 text-red-800 border-red-200", action: "Follow the authorized re-enrollment workflow." },
  ROTATION_PENDING: { label: "Rotation Pending", tone: "amber", badge: "bg-amber-100 text-amber-800 border-amber-200", action: "Waiting for hospital to activate rotated credentials." },
};

export function getStatusMeta(state) {
  return STATUS_META[state] || {
    label: state || "Unknown",
    tone: "grey",
    badge: "bg-slate-100 text-slate-700 border-slate-200",
    action: "Inspect node status details.",
  };
}

export function getStatusToneHex(state) {
  const tone = getStatusMeta(state).tone;
  if (tone === "green") return "#16a34a";
  if (tone === "amber") return "#d97706";
  if (tone === "red") return "#dc2626";
  return "#64748b";
}

export function formatCallbackStatus(healthReachable) {
  if (healthReachable === true) return "Reachable";
  if (healthReachable === false) return "Unreachable";
  return "Awaiting verification";
}

export function formatCredentialStatus(status) {
  if (!status || typeof status !== "string") return "Unknown";
  return status.replace(/_/g, " ");
}

export function formatDevice(device) {
  if (!device || typeof device !== "string") return "Not reported";
  return device;
}

export function formatAge(seconds) {
  if (seconds == null || Number.isNaN(Number(seconds))) return "Unavailable";
  const s = Math.max(0, Math.round(Number(seconds)));
  return s === 1 ? "1s ago" : `${s}s ago`;
}

const LATENCY_ELIGIBLE_STATES = new Set(["ONLINE", "IDLE", "BUSY"]);

export function isCallbackLatencyEligible(node) {
  if (!node) return false;
  if (!LATENCY_ELIGIBLE_STATES.has(node.connection_state)) return false;
  if (node.health_reachable !== true) return false;
  if (typeof node.health_latency_ms !== "number" || !Number.isFinite(node.health_latency_ms) || node.health_latency_ms < 0) {
    return false;
  }
  return true;
}

export function computeAverageCallbackLatency(nodes) {
  if (!Array.isArray(nodes) || nodes.length === 0) return null;
  const eligible = nodes.filter(isCallbackLatencyEligible);
  if (eligible.length === 0) return null;
  const sum = eligible.reduce((acc, n) => acc + n.health_latency_ms, 0);
  return Math.round((sum / eligible.length) * 10) / 10;
}

export function formatLatency(ms) {
  if (typeof ms !== "number" || !Number.isFinite(ms) || ms < 0) return "Unavailable";
  return `${ms.toFixed(1)} ms`;
}

const blockedStates = new Set([
  "SUSPENDED", "REVOKED", "CREDENTIAL_REVOKED", "CREDENTIAL_MISSING",
  "CREDENTIAL_INVALID", "CREDENTIAL_RECOVERY_REQUIRED", "AUTHENTICATION_FAILED",
  "CREDENTIAL_STORAGE_UNAVAILABLE",
]);

export function isRevoked(node) {
  return [node.connection_state, node.credential_status].some(
    (state) => ["REVOKED", "CREDENTIAL_REVOKED"].includes(state?.toUpperCase()),
  );
}

export function approvalBlocked(node) {
  return node.suspended || [node.connection_state, node.credential_status, node.credential_issue]
    .some((state) => blockedStates.has(state?.toUpperCase()));
}
