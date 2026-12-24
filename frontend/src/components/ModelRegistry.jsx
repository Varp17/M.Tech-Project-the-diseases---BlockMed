import { useCallback, useEffect, useState } from "react";
import { requestJson } from "../api";

const STATUS_BADGE = {
  candidate: "bg-slate-100 text-slate-700",
  pending_approval: "bg-amber-100 text-amber-800",
  approved: "bg-emerald-100 text-emerald-800",
  rejected: "bg-red-100 text-red-800",
  archived: "bg-slate-200 text-slate-600",
  integrity_failed: "bg-red-200 text-red-900",
};

export default function ModelRegistry({ user }) {
  const [versions, setVersions] = useState([]);
  const [events, setEvents] = useState([]);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState(null);
  const [error, setError] = useState(null);

  const canReview = ["admin", "reviewer"].includes(user?.role);
  const canSubmit = ["admin", "reviewer", "researcher"].includes(user?.role);
  const isAdmin = user?.role === "admin";

  const loadData = useCallback(async () => {
    try {
      setError(null);
      const [vRes, eRes] = await Promise.all([
        requestJson("/api/registry/versions?limit=50"),
        requestJson("/api/registry/events?limit=30"),
      ]);
      setVersions(vRes.items || []);
      setEvents(eRes.items || []);
    } catch (err) {
      setError(err.message || "Failed to load model registry");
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

  const act = async (versionId, action, body = undefined) => {
    setBusyId(versionId);
    setError(null);
    try {
      await requestJson(`/api/registry/versions/${versionId}/${action}`, {
        method: "POST",
        body: body ? JSON.stringify(body) : undefined,
      });
      await loadData();
    } catch (err) {
      setError(err.message || `Action ${action} failed`);
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="space-y-6">
      <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
          <div>
            <h2 className="text-lg font-semibold text-slate-900">Model Registry & Approval Governance</h2>
            <p className="text-xs text-slate-500">
              Manage versioned candidate models, integrity verification, lineage, and approval workflow. Approval does NOT automatically activate or replace the active model.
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

        {loading ? (
          <p className="text-sm text-slate-500">Loading registry...</p>
        ) : versions.length === 0 ? (
          <p className="text-sm text-slate-500">No model versions registered yet.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left border-collapse">
              <thead>
                <tr className="border-b border-slate-200 text-slate-500">
                  <th className="py-2 pr-3">Model ID</th>
                  <th className="py-2 pr-3">Version</th>
                  <th className="py-2 pr-3">Status</th>
                  <th className="py-2 pr-3">Eval Decision</th>
                  <th className="py-2 pr-3">SHA-256</th>
                  <th className="py-2 pr-3">Created By</th>
                  <th className="py-2">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {versions.map((v) => (
                  <tr key={v.id}>
                    <td className="py-2 pr-3 font-medium text-slate-800">{v.model_id}</td>
                    <td className="py-2 pr-3">{v.version}</td>
                    <td className="py-2 pr-3">
                      <span className={`px-2 py-0.5 rounded-full text-[11px] font-medium ${STATUS_BADGE[v.status] || "bg-slate-100"}`}>
                        {v.status}
                      </span>
                    </td>
                    <td className="py-2 pr-3">{v.evaluation_decision || "—"}</td>
                    <td className="py-2 pr-3 font-mono text-[11px] text-slate-500">
                      {v.weights_sha256?.slice(0, 12)}…
                    </td>
                    <td className="py-2 pr-3">{v.created_by}</td>
                    <td className="py-2 flex flex-wrap gap-1.5">
                      {canSubmit && (
                        <button
                          type="button"
                          disabled={busyId === v.id}
                          onClick={() => act(v.id, "verify")}
                          className="px-2 py-1 rounded border border-slate-300 text-slate-700 hover:bg-slate-50"
                        >
                          Verify
                        </button>
                      )}
                      {canSubmit && (v.status === "candidate" || v.status === "rejected") && (
                        <button
                          type="button"
                          disabled={busyId === v.id}
                          onClick={() => act(v.id, "submit")}
                          className="px-2 py-1 rounded bg-blue-600 text-white hover:bg-blue-700"
                        >
                          Submit
                        </button>
                      )}
                      {canReview && v.status === "pending_approval" && (
                        <button
                          type="button"
                          disabled={busyId === v.id}
                          onClick={() => act(v.id, "approve", { notes: "Approved via registry governance" })}
                          className="px-2 py-1 rounded bg-emerald-600 text-white hover:bg-emerald-700"
                        >
                          Approve
                        </button>
                      )}
                      {canReview && (v.status === "candidate" || v.status === "pending_approval") && (
                        <button
                          type="button"
                          disabled={busyId === v.id}
                          onClick={() => act(v.id, "reject", { reason: "Rejected via registry governance" })}
                          className="px-2 py-1 rounded bg-red-600 text-white hover:bg-red-700"
                        >
                          Reject
                        </button>
                      )}
                      {isAdmin && v.status !== "archived" && (
                        <button
                          type="button"
                          disabled={busyId === v.id}
                          onClick={() => act(v.id, "archive")}
                          className="px-2 py-1 rounded border border-slate-300 text-slate-600 hover:bg-slate-100"
                        >
                          Archive
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {events.length > 0 && (
        <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
          <h3 className="text-sm font-semibold text-slate-900 mb-3">Registry Audit Log</h3>
          <div className="space-y-1.5 max-h-60 overflow-y-auto text-xs text-slate-600">
            {events.map((ev) => (
              <div key={ev.id} className="flex flex-wrap justify-between gap-2 border-b border-slate-100 pb-1">
                <span>
                  <span className="font-semibold text-slate-800">{ev.event_type}</span> by {ev.actor_username} ({ev.actor_role})
                  {ev.notes ? ` — ${ev.notes}` : ""}
                </span>
                <span className="text-[11px] text-slate-400">{ev.timestamp}</span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
