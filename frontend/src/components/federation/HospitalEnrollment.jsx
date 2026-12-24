import { useMemo, useState } from "react";
import { requestJson } from "../../api";

export default function HospitalEnrollment({ nodes = [], onApprove, onClose, onCreated }) {
  const [nodeId, setNodeId] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [location, setLocation] = useState("");
  const [endpointUrl, setEndpointUrl] = useState("");
  const [contactName, setContactName] = useState("");
  const [contactPhone, setContactPhone] = useState("");
  const [ttlSeconds, setTtlSeconds] = useState(600);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState(null);
  const [invitation, setInvitation] = useState(null);
  const [revealed, setRevealed] = useState(false);

  const matchedNode = useMemo(() => {
    if (!invitation?.node_id) return null;
    return nodes.find((n) => n.node_id === invitation.node_id) || null;
  }, [nodes, invitation]);

  const handleClose = () => {
    setInvitation(null);
    setRevealed(false);
    setError(null);
    onClose();
  };

  const handleCreate = async (e) => {
    e.preventDefault();
    const trimmed = nodeId.trim().toLowerCase();
    if (!/^[a-z0-9][a-z0-9_-]{2,47}$/.test(trimmed)) {
      setError("Node ID must be 3-48 characters using lowercase letters, numbers, hyphens, or underscores.");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const res = await requestJson("/api/federation/invitations", {
        method: "POST",
        body: JSON.stringify({
          node_id: trimmed,
          ttl_seconds: Number(ttlSeconds) || 600,
          display_name: displayName.trim() || undefined,
          location: location.trim() || undefined,
          endpoint_url: endpointUrl.trim() || undefined,
          contact_name: contactName.trim() || undefined,
          contact_phone: contactPhone.trim() || undefined,
        }),
      });
      setInvitation(res);
      setRevealed(false);
      if (onCreated) onCreated(trimmed);
    } catch (err) {
      setError(err.message || "Failed to create enrollment invitation.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Add research hospital"
      style={{
        position: "fixed",
        inset: 0,
        zIndex: 1000,
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        background: "rgba(15, 23, 42, 0.5)",
        padding: "1rem",
      }}
    >
      <div
        style={{
          width: "100%",
          maxWidth: "480px",
          borderRadius: "14px",
          background: "#ffffff",
          border: "1px solid #e2e8f0",
          boxShadow: "0 20px 50px rgba(15, 23, 42, 0.2)",
          padding: "1.25rem",
          display: "flex",
          flexDirection: "column",
          gap: "1rem",
          fontSize: "0.84rem",
          color: "#0f172a",
        }}
      >
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: "0.5rem" }}>
          <div>
            <h3 style={{ margin: 0, fontSize: "1.05rem", fontWeight: 700, color: "#0f172a" }}>Add Research Hospital</h3>
            <p style={{ margin: "0.2rem 0 0", fontSize: "0.78rem", color: "#64748b" }}>
              Create a single-use, expiring enrollment invitation.
            </p>
          </div>
          <button
            type="button"
            onClick={handleClose}
            style={{ padding: "0.3rem 0.65rem", borderRadius: "6px", border: "1px solid #cbd5e1", background: "#fff", color: "#334155", fontSize: "0.76rem", cursor: "pointer" }}
          >
            Close
          </button>
        </div>

        {error && (
          <div style={{ borderRadius: "8px", background: "#fef2f2", border: "1px solid #fecaca", padding: "0.6rem 0.8rem", color: "#b91c1c", fontSize: "0.8rem" }}>
            {error}
          </div>
        )}

        {!invitation ? (
          <form onSubmit={handleCreate} style={{ display: "flex", flexDirection: "column", gap: "0.85rem" }}>
            <label style={{ display: "flex", flexDirection: "column", gap: "0.3rem", fontWeight: 600, color: "#334155", fontSize: "0.8rem" }}>
              Hospital Node ID *
              <input
                id="fed-node-id"
                type="text"
                value={nodeId}
                onChange={(e) => setNodeId(e.target.value)}
                placeholder="e.g. site-d"
                required
                style={{ width: "100%", boxSizing: "border-box", borderRadius: "8px", border: "1px solid #cbd5e1", padding: "0.55rem 0.75rem", fontSize: "0.85rem", color: "#0f172a" }}
              />
            </label>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.65rem" }}>
              <label style={{ display: "flex", flexDirection: "column", gap: "0.3rem", fontWeight: 600, color: "#334155", fontSize: "0.8rem" }}>
                Hospital Name
                <input
                  id="fed-display-name"
                  type="text"
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                  placeholder="e.g. City General Hospital"
                  style={{ width: "100%", boxSizing: "border-box", borderRadius: "8px", border: "1px solid #cbd5e1", padding: "0.5rem 0.7rem", fontSize: "0.83rem", color: "#0f172a" }}
                />
              </label>
              <label style={{ display: "flex", flexDirection: "column", gap: "0.3rem", fontWeight: 600, color: "#334155", fontSize: "0.8rem" }}>
                Place / Location
                <input
                  id="fed-location"
                  type="text"
                  value={location}
                  onChange={(e) => setLocation(e.target.value)}
                  placeholder="e.g. Pune, MH"
                  style={{ width: "100%", boxSizing: "border-box", borderRadius: "8px", border: "1px solid #cbd5e1", padding: "0.5rem 0.7rem", fontSize: "0.83rem", color: "#0f172a" }}
                />
              </label>
            </div>
            <label style={{ display: "flex", flexDirection: "column", gap: "0.3rem", fontWeight: 600, color: "#334155", fontSize: "0.8rem" }}>
              Hospital Link / Endpoint URL
              <input
                id="fed-endpoint-url"
                type="url"
                value={endpointUrl}
                onChange={(e) => setEndpointUrl(e.target.value)}
                placeholder="https://hospital.example.org/blockmed"
                style={{ width: "100%", boxSizing: "border-box", borderRadius: "8px", border: "1px solid #cbd5e1", padding: "0.5rem 0.7rem", fontSize: "0.83rem", color: "#0f172a" }}
              />
            </label>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.65rem" }}>
              <label style={{ display: "flex", flexDirection: "column", gap: "0.3rem", fontWeight: 600, color: "#334155", fontSize: "0.8rem" }}>
                Contact User / Name
                <input
                  id="fed-contact-name"
                  type="text"
                  value={contactName}
                  onChange={(e) => setContactName(e.target.value)}
                  placeholder="e.g. Dr. A. Sharma"
                  style={{ width: "100%", boxSizing: "border-box", borderRadius: "8px", border: "1px solid #cbd5e1", padding: "0.5rem 0.7rem", fontSize: "0.83rem", color: "#0f172a" }}
                />
              </label>
              <label style={{ display: "flex", flexDirection: "column", gap: "0.3rem", fontWeight: 600, color: "#334155", fontSize: "0.8rem" }}>
                Contact Phone
                <input
                  id="fed-contact-phone"
                  type="tel"
                  value={contactPhone}
                  onChange={(e) => setContactPhone(e.target.value)}
                  placeholder="e.g. +91 98765 43210"
                  style={{ width: "100%", boxSizing: "border-box", borderRadius: "8px", border: "1px solid #cbd5e1", padding: "0.5rem 0.7rem", fontSize: "0.83rem", color: "#0f172a" }}
                />
              </label>
            </div>
            <label style={{ display: "flex", flexDirection: "column", gap: "0.3rem", fontWeight: 600, color: "#334155", fontSize: "0.8rem" }}>
              Invitation Expiry (seconds)
              <input
                id="fed-ttl"
                type="number"
                min={60}
                max={3600}
                value={ttlSeconds}
                onChange={(e) => setTtlSeconds(e.target.value)}
                style={{ width: "100%", boxSizing: "border-box", borderRadius: "8px", border: "1px solid #cbd5e1", padding: "0.55rem 0.75rem", fontSize: "0.85rem", color: "#0f172a" }}
              />
            </label>
            <div style={{ display: "flex", justifyContent: "flex-end", gap: "0.5rem", paddingTop: "0.35rem" }}>
              <button
                type="button"
                onClick={handleClose}
                style={{ padding: "0.5rem 0.9rem", borderRadius: "8px", border: "1px solid #cbd5e1", background: "#fff", color: "#334155", fontSize: "0.8rem", fontWeight: 600, cursor: "pointer" }}
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={submitting}
                style={{ padding: "0.5rem 1rem", borderRadius: "8px", border: "none", background: "#1a73e8", color: "#fff", fontSize: "0.8rem", fontWeight: 600, cursor: "pointer", opacity: submitting ? 0.6 : 1 }}
              >
                {submitting ? "Creating..." : "Create Invitation"}
              </button>
            </div>
          </form>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
            <div style={{ borderRadius: "8px", background: "#ecfdf5", border: "1px solid #a7f3d0", padding: "0.65rem 0.85rem", color: "#065f46", fontSize: "0.8rem" }}>
              Invitation created for <strong>{invitation.node_id}</strong>. Expires at: {invitation.expires_at || "shortly"}.
            </div>

            {!matchedNode ? (
              <div style={{ borderRadius: "8px", border: "1px solid #e2e8f0", padding: "0.75rem", background: "#f8fafc", display: "flex", flexDirection: "column", gap: "0.5rem" }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                  <span style={{ fontWeight: 600, color: "#334155", fontSize: "0.8rem" }}>One-time enrollment token</span>
                  <button
                    type="button"
                    onClick={() => setRevealed((r) => !r)}
                    style={{ padding: "0.2rem 0.55rem", borderRadius: "6px", border: "1px solid #cbd5e1", background: "#fff", color: "#334155", fontSize: "0.74rem", cursor: "pointer" }}
                  >
                    {revealed ? "Hide" : "Reveal"}
                  </button>
                </div>
                <div style={{ fontFamily: "monospace", fontSize: "0.76rem", background: "#fff", border: "1px solid #e2e8f0", borderRadius: "6px", padding: "0.5rem 0.65rem", wordBreak: "break-all" }}>
                  {revealed ? invitation.enrollment_token : "••••••••••••••••••••••••••••"}
                </div>
                <p style={{ margin: 0, fontSize: "0.74rem", color: "#64748b", lineHeight: 1.45 }}>
                  Waiting for <strong>{invitation.node_id}</strong> to register. This token is never saved to browser storage or URLs and is cleared when this dialog closes.
                </p>
              </div>
            ) : matchedNode.suspended || ["SUSPENDED", "CREDENTIAL_REVOKED", "CREDENTIAL_INVALID", "CREDENTIAL_RECOVERY_REQUIRED"].includes(matchedNode.connection_state) || matchedNode.credential_status === "revoked" ? (
              <div style={{ borderRadius: "8px", background: "#fef2f2", border: "1px solid #fecaca", padding: "0.75rem", color: "#991b1b", fontSize: "0.8rem" }}>
                <strong>{matchedNode.site_name}</strong> ({matchedNode.node_id}) cannot be approved in its current state ({matchedNode.connection_state}). Use the authorized re-enrollment or resume workflow instead.
              </div>
            ) : !matchedNode.approved ? (
              <div style={{ borderRadius: "8px", background: "#fffbeb", border: "1px solid #fde68a", padding: "0.75rem", color: "#92400e", display: "flex", flexDirection: "column", gap: "0.5rem", fontSize: "0.8rem" }}>
                <div><strong>{matchedNode.site_name}</strong> ({matchedNode.node_id}) registered and is pending approval.</div>
                {onApprove && (
                  <button
                    type="button"
                    onClick={() => onApprove(matchedNode.node_id)}
                    style={{ width: "fit-content", padding: "0.45rem 0.9rem", borderRadius: "8px", border: "none", background: "#059669", color: "#fff", fontSize: "0.8rem", fontWeight: 600, cursor: "pointer" }}
                  >
                    Approve Hospital
                  </button>
                )}
              </div>
            ) : matchedNode.connection_state === "ONLINE" && matchedNode.health_reachable === true ? (
              <div style={{ borderRadius: "8px", background: "#ecfdf5", border: "1px solid #a7f3d0", padding: "0.75rem", color: "#065f46", fontSize: "0.8rem" }}>
                <strong>{matchedNode.site_name}</strong> is connected and verified ONLINE.
              </div>
            ) : (
              <div style={{ borderRadius: "8px", background: "#eff6ff", border: "1px solid #bfdbfe", padding: "0.75rem", color: "#1e40af", fontSize: "0.8rem" }}>
                <strong>{matchedNode.site_name}</strong> approved. Verifying authenticated heartbeat and callback ({matchedNode.connection_state})...
              </div>
            )}

            <div style={{ display: "flex", justifyContent: "flex-end" }}>
              <button
                type="button"
                onClick={handleClose}
                style={{ padding: "0.5rem 1rem", borderRadius: "8px", border: "none", background: "#0f172a", color: "#fff", fontSize: "0.8rem", fontWeight: 600, cursor: "pointer" }}
              >
                Done &amp; Clear Token
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
