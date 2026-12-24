import assert from "node:assert/strict";
import test from "node:test";
import {
  computeAverageCallbackLatency,
  formatAge,
  formatCallbackStatus,
  formatCredentialStatus,
  formatDevice,
  formatLatency,
  getStatusMeta,
} from "../src/federation/status.js";

test("maps known statuses and falls back safely for unknown states", () => {
  assert.equal(getStatusMeta("ONLINE").label, "Online");
  assert.equal(getStatusMeta("ONLINE").tone, "green");
  assert.equal(getStatusMeta("CREDENTIAL_REVOKED").tone, "red");
  assert.equal(getStatusMeta("CUSTOM_STATE").label, "CUSTOM_STATE");
  assert.equal(getStatusMeta(null).label, "Unknown");
});

test("distinguishes unverified, reachable, and unreachable callbacks", () => {
  assert.equal(formatCallbackStatus(null), "Awaiting verification");
  assert.equal(formatCallbackStatus(undefined), "Awaiting verification");
  assert.equal(formatCallbackStatus(true), "Reachable");
  assert.equal(formatCallbackStatus(false), "Unreachable");
});

test("does not fabricate missing credential status or device", () => {
  assert.equal(formatCredentialStatus(null), "Unknown");
  assert.equal(formatCredentialStatus("rotation_pending"), "rotation pending");
  assert.equal(formatDevice(null), "Not reported");
  assert.equal(formatDevice("cuda:0"), "cuda:0");
});

test("computes average successful callback latency and preserves genuine zero", () => {
  assert.equal(computeAverageCallbackLatency([]), null);
  assert.equal(formatLatency(null), "Unavailable");
  assert.equal(formatLatency(0), "0.0 ms");
  const avg = computeAverageCallbackLatency([
    { connection_state: "ONLINE", health_reachable: true, health_latency_ms: 2.0 },
    { connection_state: "ONLINE", health_reachable: true, health_latency_ms: 4.0 },
    { connection_state: "STALE", health_reachable: true, health_latency_ms: 99.0 },
    { connection_state: "DEGRADED", health_reachable: true, health_latency_ms: 77.0 },
    { connection_state: "PENDING_APPROVAL", health_reachable: true, health_latency_ms: 55.0 },
    { connection_state: "VERIFYING", health_reachable: true, health_latency_ms: 44.0 },
    { connection_state: "ONLINE", health_reachable: false, health_latency_ms: 99.0 },
    { connection_state: "SUSPENDED", health_reachable: true, health_latency_ms: 50.0 },
    { connection_state: "OFFLINE", health_reachable: true, health_latency_ms: 80.0 },
    { connection_state: "CREDENTIAL_REVOKED", health_reachable: true, health_latency_ms: 60.0 },
  ]);
  assert.equal(avg, 3.0);
  assert.equal(
    computeAverageCallbackLatency([{ connection_state: "STALE", health_reachable: true, health_latency_ms: 99.0 }]),
    null,
  );
  assert.equal(formatAge(null), "Unavailable");
  assert.equal(formatAge(1), "1s ago");
  assert.equal(formatAge(4), "4s ago");
});
