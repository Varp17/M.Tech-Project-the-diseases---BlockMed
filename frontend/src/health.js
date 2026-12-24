export function healthRows(status, connected) {
  if (!connected || !status) return [
    ['Dashboard telemetry', connected === false ? 'Unavailable' : 'Checking', 'Waiting for fresh server and simulation data.']
  ]
  const { registry, image_model: model, model_activation: activation, federation, image_intake: intake, image_training: training, scheduler, daemon, checkpoint_recovery_errors: errors } = status
  const receipt = [...(status.recent_events || [])].reverse().find(event => event.registry)?.registry
  return [
    ['Dashboard telemetry', 'Connected', 'Server and simulation data received.'],
    ['Hospital simulation', 'Synthetic', `${status.active_hospitals} of ${status.total_hospitals} simulated sites active. No live hospital training.`],
    ['Federation coordinator', federation ? `${federation.counts?.online ?? 0} online / ${federation.counts?.total_registered ?? 0} registered` : 'Unavailable',
      federation ? `Local independent processes · Approved: ${federation.counts?.approved ?? 0} · Offline: ${federation.counts?.offline ?? 0} · Suspended: ${federation.counts?.suspended ?? 0}. Operational metadata only.` :
      'Federation coordinator status unavailable.'],
    ['Local registry', registry?.connected ? 'Connected' : registry?.configured ? 'Disconnected' : 'Not configured',
      registry?.connected ? `Chain ${registry.chain_id} · latest verified round ${registry.latest_verified_round}` :
      registry?.reason || 'Launch START_RESEARCH.bat to start the local registry.'],
    ['Checkpoint mirroring', registry?.local_audit_mirror ? 'Enabled' : 'Off',
      receipt ? `Last visible result · ${receipt.status} · ${receipt.transaction_hash || 'Check the registry before retrying.'}` :
      'No receipt in recent events. Only accepted synthetic rounds can be mirrored.'],
    ['Image inference', model?.available ? 'Loaded' : model?.configured ? 'Unavailable' : 'Not configured',
      model?.available ? `${model.disease} · research only · ${model.model_id}` : model?.reason || 'Check the selected model bundle.'],
    ['Model activation & self-healing', activation ? `${activation.activation_status}${activation.identity_consistent === false ? ' (identity mismatch)' : ''}${activation.runtime_evaluation_consistent === false ? ' (eval mismatch)' : ''}` : 'Unavailable',
      activation ? `Eval sync: ${activation.runtime_evaluation_consistent === false ? 'Mismatch' : activation.same_inference_and_eval_engine ? 'Shared engine' : 'Independent'} · Recovery ready: ${activation.recovery_ready ? 'Yes' : 'No'} · Incidents: ${activation.incident_count ?? 0}${activation.last_recovery_duration_ms != null ? ` · Last recovery: ${activation.last_recovery_duration_ms.toFixed(1)} ms (${activation.last_recovery_action})` : ''}` :
      'Activation health unavailable.'],
    ['Research image intake', intake?.storage_ready ? `${intake.pending_review ?? 0} pending review` : 'Unavailable',
      intake ? `${intake.total ?? 0} contributed · ${intake.pending_review ?? 0} pending · ${intake.approved ?? 0} approved · ${intake.rejected ?? 0} rejected · ${intake.withdrawn ?? 0} withdrawn · ${intake.training_eligible ?? 0} training-eligible · ${intake.validation_and_testing ?? 0} val/test.` :
      'Intake queue status unavailable.'],
    ['Dataset readiness & integrity', intake ? (intake.training_ready ? 'Ready' : 'Not ready') : 'Unavailable',
      intake ? `Integrity failures: ${intake.integrity_failures ?? 0} · Latest version: ${intake.latest_dataset_version || 'None'}${intake.blocking_reasons?.length ? ` · Blocked: ${intake.blocking_reasons.join('; ')}` : ''}` :
      'Dataset readiness unavailable.'],
    ['Image training pipeline', training ? (training.active_job ? `Running (${training.active_job_status})` : 'Idle') : 'Unavailable',
      training ? `Device: ${training.device} · Candidates: ${training.candidate_model_count} · Pending: ${training.pending_jobs}${training.latest_completed_job ? ` · Latest: ${training.latest_completed_job.slice(0, 8)}` : ''}${training.last_training_failure ? ` · Last failure: ${training.last_training_failure}` : ''}` :
      'Image training status unavailable.'],
    ['Automatic training scheduler', scheduler ? `${scheduler.scheduler_state}${scheduler.heartbeat_stale ? ' (stale heartbeat)' : ''}` : 'Unavailable',
      scheduler ? `New eligible: ${scheduler.readiness?.new_approved_images ?? 0}/${scheduler.config?.new_image_threshold ?? 50} · Disk: ${scheduler.readiness?.resources?.free_disk_mb ?? '?'} MiB free${scheduler.state?.last_failure_reason ? ` · Last failure: ${scheduler.state.last_failure_reason}` : ''}${scheduler.state?.last_successful_candidate_id ? ` · Last candidate: ${scheduler.state.last_successful_candidate_id.slice(0, 18)}…` : ''}` :
      'Scheduler status unavailable.'],
    ['Synthetic auto-training', daemon?.daemon_stopping ? 'Stopping' : daemon?.daemon_active ? 'Running' : 'Stopped',
      `${daemon?.total_cycles_completed ?? 0} cycles · ${daemon?.error_count ?? 0} errors. Uploaded images do not enter this loop.`],
    ['Checkpoint recovery', errors ? 'Review errors' : 'No reported errors',
      `Local model round ${status.model_round} · ${errors} recovery errors recorded.`]
  ]
}
