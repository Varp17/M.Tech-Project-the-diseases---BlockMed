import { useCallback, useEffect, useState } from "react";
import { requestJson } from "../api";

function pct(val) {
  if (val === null || val === undefined) return "—";
  return `${(Number(val) * 100).toFixed(2)}%`;
}

function deltaText(val) {
  if (val === null || val === undefined) return "—";
  const num = Number(val) * 100;
  const sign = num >= 0 ? "+" : "";
  return `${sign}${num.toFixed(2)}%`;
}

export default function EvaluationCenter({ user }) {
  const [evaluations, setEvaluations] = useState([]);
  const [jobs, setJobs] = useState([]);
  const [selectedEval, setSelectedEval] = useState(null);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState(null);

  const canRun = ["admin", "reviewer", "researcher"].includes(user?.role);

  const loadData = useCallback(async () => {
    try {
      setError(null);
      const [evRes, jobRes] = await Promise.all([
        requestJson("/api/evaluations?limit=50"),
        requestJson("/api/training/jobs?limit=30"),
      ]);
      setEvaluations(evRes.items || []);
      setJobs((jobRes.items || []).filter((j) => j.status === "completed"));
      if (!selectedEval && evRes.items?.length) {
        setSelectedEval(evRes.items[0]);
      }
    } catch (err) {
      setError(err.message || "Failed to load evaluation data");
    } finally {
      setLoading(false);
    }
  }, [selectedEval]);

  useEffect(() => {
    const id = setTimeout(() => {
      void loadData();
    }, 0);
    return () => clearTimeout(id);
  }, [loadData]);

  const handleRunEvaluation = async (jobId, useBenchmark = false) => {
    setRunning(true);
    setError(null);
    try {
      const res = await requestJson("/api/evaluations/run", {
        method: "POST",
        body: JSON.stringify({ job_id: jobId, use_benchmark_test: useBenchmark, max_samples: 100 }),
      });
      setSelectedEval(res);
      await loadData();
    } catch (err) {
      setError(err.message || "Evaluation failed");
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3 mb-3">
          <div>
            <h2 className="text-lg font-semibold text-slate-900">Independent Model Evaluation Center</h2>
            <p className="text-xs text-slate-500">
              Compare candidate models against the active research model on held-out test sets. Evaluation never automatically activates a candidate model.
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

        {canRun && jobs.length > 0 && (
          <div className="mb-5">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-2">
              Completed Candidate Jobs
            </h3>
            <div className="flex flex-wrap gap-2">
              {jobs.slice(0, 6).map((j) => (
                <button
                  key={j.id}
                  type="button"
                  disabled={running}
                  onClick={() => handleRunEvaluation(j.id, true)}
                  className="px-3 py-1.5 text-xs font-medium rounded-lg bg-blue-600 text-white hover:bg-blue-700 disabled:opacity-50"
                >
                  {running ? "Evaluating..." : `Evaluate ${j.candidate_model_id || j.id.slice(0, 8)}`}
                </button>
              ))}
            </div>
          </div>
        )}

        {loading ? (
          <p className="text-sm text-slate-500">Loading evaluations...</p>
        ) : evaluations.length === 0 ? (
          <p className="text-sm text-slate-500">No evaluations recorded yet. Complete a training job and click Evaluate.</p>
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
            <div className="lg:col-span-1 space-y-2 max-h-96 overflow-y-auto pr-1">
              {evaluations.map((ev) => (
                <button
                  key={ev.id}
                  type="button"
                  onClick={() => setSelectedEval(ev)}
                  className={`w-full text-left p-3 rounded-lg border transition ${
                    selectedEval?.id === ev.id
                      ? "border-blue-500 bg-blue-50"
                      : "border-slate-200 hover:bg-slate-50"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-slate-800">{ev.candidate_id}</span>
                    <span
                      className={`px-2 py-0.5 rounded-full text-[11px] font-medium ${
                        ev.recommendation === "IMPROVED"
                          ? "bg-emerald-100 text-emerald-800"
                          : ev.recommendation === "REGRESSED" || ev.recommendation === "INTEGRITY_FAILED" || ev.recommendation === "EVALUATION_FAILED"
                            ? "bg-red-100 text-red-800"
                            : ev.recommendation === "COMPARABLE"
                              ? "bg-blue-100 text-blue-800"
                              : "bg-amber-100 text-amber-800"
                      }`}
                    >
                      {ev.recommendation}
                    </span>
                  </div>
                  <div className="mt-1 text-[11px] text-slate-500 flex justify-between">
                    <span>{ev.dataset_source}</span>
                    <span>n={ev.sample_count}</span>
                  </div>
                </button>
              ))}
            </div>

            {selectedEval && (
              <div className="lg:col-span-2 border border-slate-200 rounded-lg p-4 space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h3 className="text-sm font-semibold text-slate-900">
                      {selectedEval.candidate_id} — {selectedEval.disease}
                    </h3>
                    <p className="text-xs text-slate-500">
                      Dataset: <span className="font-medium">{selectedEval.dataset_source}</span> ({selectedEval.sample_count} samples)
                    </p>
                  </div>
                  <span className="text-xs font-medium px-2.5 py-1 rounded-md bg-slate-100 text-slate-700">
                    {selectedEval.recommendation}
                  </span>
                </div>

                <div className="overflow-x-auto">
                  <table className="w-full text-xs text-left border-collapse">
                    <thead>
                      <tr className="border-b border-slate-200 text-slate-500">
                        <th className="py-2 pr-3">Metric</th>
                        <th className="py-2 pr-3">Candidate</th>
                        <th className="py-2 pr-3">Active Model</th>
                        <th className="py-2">Delta</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {[
                        ["Accuracy", "accuracy", "accuracy_delta"],
                        ["Balanced Accuracy", "balanced_accuracy", "balanced_accuracy_delta"],
                        ["Sensitivity", "sensitivity", "sensitivity_delta"],
                        ["Specificity", "specificity", "specificity_delta"],
                        ["F1 Score", "f1_score", "f1_delta"],
                        ["ROC-AUC", "roc_auc", null],
                        ["PR-AUC", "pr_auc", null],
                        ["Brier Score", "brier_score", "brier_delta"],
                        ["Log Loss", "log_loss", null],
                      ].map(([label, key, dKey]) => (
                        <tr key={key}>
                          <td className="py-2 pr-3 font-medium text-slate-700">{label}</td>
                          <td className="py-2 pr-3">{pct(selectedEval.candidate_metrics?.[key])}</td>
                          <td className="py-2 pr-3">{pct(selectedEval.active_metrics?.[key])}</td>
                          <td className="py-2">{dKey ? deltaText(selectedEval.comparison?.[dKey]) : "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                {selectedEval.candidate_metrics?.confusion_matrix && (
                  <div className="text-xs text-slate-600 bg-slate-50 rounded-lg p-3">
                    <span className="font-semibold text-slate-700">Candidate Confusion Matrix: </span>
                    TP={selectedEval.candidate_metrics.confusion_matrix.tp},{" "}
                    TN={selectedEval.candidate_metrics.confusion_matrix.tn},{" "}
                    FP={selectedEval.candidate_metrics.confusion_matrix.fp},{" "}
                    FN={selectedEval.candidate_metrics.confusion_matrix.fn}
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
