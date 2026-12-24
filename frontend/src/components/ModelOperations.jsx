import { useCallback, useEffect, useState } from "react";
import { requestJson } from "../api";

export default function ModelOperations({ user }) {
  const [status, setStatus] = useState(null);
  const [eligible, setEligible] = useState([]);
  const [history, setHistory] = useState([]);
  const [incidents, setIncidents] = useState([]);
  const [preflight, setPreflight] = useState(null);
  const [rollbackReason, setRollbackReason] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);

  const isAdmin = user?.role === "admin";
  const canPreflight = ["admin", "reviewer", "researcher"].includes(user?.role);

  const loadData = useCallback(async () => {
    try {
      setError(null);
      const [stRes, elRes, hRes, iRes] = await Promise.all([
        requestJson("/api/activation/status?disease=pneumonia"),
        requestJson("/api/activation/eligible"),
        requestJson("/api/activation/history?limit=30"),
        requestJson("/api/activation/incidents?limit=20"),
      ]);
      setStatus(stRes);
      setEligible(elRes.items || []);
      setHistory(hRes.items || []);
      setIncidents(iRes.items || []);
    } catch (err) {
      setError(err.message || "Failed to load model operations status");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const id = setTimeout(() => {
      void loadData();
    }, 0);
    return () => clearTimeout(id);
  }, [loadData]);

  const runPreflight = async (versionId) => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await requestJson("/api/activation/preflight", {
        method: "POST",
        body: JSON.stringify({ version_id: versionId }),
      });
      setPreflight(res);
    } catch (err) {
      setError(err.message || "Preflight check failed");
    } finally {
      setBusy(false);
    }
  };

  const handleActivate = async (versionId) => {
    if (!window.confirm("Activate this approved model for live research inference?")) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await requestJson("/api/activation/activate", {
        method: "POST",
        body: JSON.stringify({ version_id: versionId, reason: "Controlled administrator activation" }),
      });
      setStatus(res);
      setNotice(`Activated model ${res.active_model_id}`);
      await loadData();
    } catch (err) {
      setError(err.message || "Activation failed");
    } finally {
      setBusy(false);
    }
  };

  const handleRollback = async () => {
    if (!status?.previous_version_id) return;
    const reason = rollbackReason.trim();
    if (reason.length < 3) {
      setError("Enter a rollback reason (at least 3 characters).");
      return;
    }
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await requestJson("/api/activation/rollback", {
        method: "POST",
        body: JSON.stringify({ target_version_id: status.previous_version_id, reason }),
      });
      setStatus(res);
      setRollbackReason("");
      setNotice(`Rolled back to ${res.active_model_id}`);
      await loadData();
    } catch (err) {
      setError(err.message || "Rollback failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
          <div>
            <h2 className="text-lg font-semibold text-slate-900">Model Operations & Self-Healing Recovery</h2>
            <p className="text-xs text-slate-500">
              Monitor live runtime vs registry identity, run pre-activation checks, activate approved research models, and manage rollbacks and recovery incidents.
            </p>
          </div>
          <button
            type="button"
            onClick={loadData}
            className="px-3 py-1.5 text-xs font-medium rounded-lg border border-slate-300 text-slate-700 hover:bg-slate-50"
          >
            Refresh
          </button>
        </div>

        {error && (
          <div className="mb-4 rounded-lg bg-red-50 border border-red-200 px-3 py-2 text-xs text-red-700">
            {error}
          </div>
        )}
        {notice && (
          <div className="mb-4 rounded-lg bg-emerald-50 border border-emerald-200 px-3 py-2 text-xs text-emerald-700">
            {notice}
          </div>
        )}

        {loading ? (
          <p className="text-sm text-slate-500">Loading model operations...</p>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
            <div className="border border-slate-200 rounded-lg p-3">
              <div className="text-slate-500">Activation Status</div>
              <div className="font-semibold text-slate-900 mt-1">{status?.status || "not_configured"}</div>
              <div className="text-[11px] text-slate-500 mt-1">
                Inference: {status?.runtime_available ? "Available" : "Unavailable"}
              </div>
            </div>
            <div className="border border-slate-200 rounded-lg p-3">
              <div className="text-slate-500">Registered Active Model</div>
              <div className="font-mono text-[11px] text-slate-900 mt-1 break-all">
                {status?.active_model_id || "—"}
              </div>
            </div>
            <div className="border border-slate-200 rounded-lg p-3">
              <div className="text-slate-500">Live Runtime Model</div>
              <div className="font-mono text-[11px] text-slate-900 mt-1 break-all">
                {status?.runtime_model_id || "—"}
              </div>
              <span
                className={`inline-block mt-1 px-2 py-0.5 rounded-full text-[11px] font-medium ${
                  status?.identity_consistent ? "bg-emerald-100 text-emerald-800" : "bg-red-100 text-red-800"
                }`}
              >
                {status?.identity_consistent ? "Identity Consistent" : "Identity Mismatch"}
              </span>
            </div>
            <div className="border border-slate-200 rounded-lg p-3">
              <div className="text-slate-500">Previous Verified Model</div>
              <div className="font-mono text-[11px] text-slate-900 mt-1 break-all">
                {status?.previous_model_id || "None"}
              </div>
              <div className="text-[11px] text-slate-500 mt-1">
                Auto-recovery: {status?.previous_version_id ? "Ready" : "No backup"}
              </div>
            </div>
          </div>
        )}

        {isAdmin && status?.previous_version_id && (
          <div className="mt-4 pt-4 border-t border-slate-100 flex flex-wrap items-center gap-2">
            <input
              type="text"
              value={rollbackReason}
              onChange={(e) => setRollbackReason(e.target.value)}
              placeholder="Reason for manual rollback..."
              className="flex-1 min-w-[200px] px-3 py-1.5 text-xs rounded-lg border border-slate-300"
            />
            <button
              type="button"
              disabled={busy}
              onClick={handleRollback}
              className="px-3 py-1.5 text-xs font-medium rounded-lg bg-amber-600 text-white hover:bg-amber-700 disabled:opacity-50"
            >
              Rollback to Previous
            </button>
          </div>
        )}
      </div>

      <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
        <h3 className="text-sm font-semibold text-slate-900 mb-3">Approved Activation Candidates</h3>
        {eligible.length === 0 ? (
          <p className="text-xs text-slate-500">No approved models available for activation.</p>
        ) : (
          <div className="space-y-2">
            {eligible.map((m) => (
              <div key={m.id} className="flex flex-wrap items-center justify-between gap-2 border border-slate-200 rounded-lg p-3 text-xs">
                <div>
                  <div className="font-semibold text-slate-800">{m.model_id} (v{m.version})</div>
                  <div className="text-[11px] text-slate-500">
                    Eval: {m.evaluation_decision || "—"} · SHA-256: <span className="font-mono">{m.weights_sha256?.slice(0, 12)}…</span>
                  </div>
                </div>
                <div className="flex gap-2">
                  {canPreflight && (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => runPreflight(m.id)}
                      className="px-2.5 py-1 rounded border border-slate-300 text-slate-700 hover:bg-slate-50"
                    >
                      Preflight
                    </button>
                  )}
                  {isAdmin && (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => handleActivate(m.id)}
                      className="px-2.5 py-1 rounded bg-blue-600 text-white hover:bg-blue-700"
                    >
                      Activate
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
        {preflight && (
          <div className={`mt-3 rounded-lg p-3 text-xs border ${preflight.eligible ? "bg-emerald-50 border-emerald-200 text-emerald-800" : "bg-red-50 border-red-200 text-red-800"}`}>
            <div className="font-semibold">
              Preflight for {preflight.model_id}: {preflight.eligible ? "ELIGIBLE" : "BLOCKED"}
            </div>
            {preflight.blocking_reasons?.length > 0 && (
              <ul className="list-disc ml-4 mt-1">
                {preflight.blocking_reasons.map((r, i) => <li key={i}>{r}</li>)}
              </ul>
            )}
          </div>
        )}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
          <h3 className="text-sm font-semibold text-slate-900 mb-3">Self-Healing Incidents</h3>
          {incidents.length === 0 ? (
            <p className="text-xs text-slate-500">No technical failure incidents recorded.</p>
          ) : (
            <div className="space-y-2 max-h-64 overflow-y-auto text-xs">
              {incidents.map((inc) => (
                <div key={inc.id} className="border-b border-slate-100 pb-2">
                  <div className="flex justify-between font-medium">
                    <span className={inc.recovered ? "text-emerald-700" : "text-red-700"}>
                      {inc.recovered ? "Recovered" : "Unavailable"} — {inc.incident_type}
                    </span>
                    <span className="text-[11px] text-slate-400">{inc.timestamp}</span>
                  </div>
                  <div className="text-slate-600 mt-0.5">{inc.reason}</div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
          <h3 className="text-sm font-semibold text-slate-900 mb-3">Activation & Recovery History</h3>
          {history.length === 0 ? (
            <p className="text-xs text-slate-500">No activation events recorded yet.</p>
          ) : (
            <div className="space-y-2 max-h-64 overflow-y-auto text-xs">
              {history.map((h) => (
                <div key={h.id} className="border-b border-slate-100 pb-2">
                  <div className="flex justify-between font-medium">
                    <span className="text-slate-800">{h.action} ({Number(h.duration_ms).toFixed(1)} ms)</span>
                    <span className="text-[11px] text-slate-400">{h.timestamp}</span>
                  </div>
                  <div className="text-slate-600 mt-0.5">By {h.actor_username} — {h.reason}</div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
