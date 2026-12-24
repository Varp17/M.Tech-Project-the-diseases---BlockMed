"""Phase 8.1.3C: Strict 4-process distributed runtime verification with fresh bidirectional boundaries."""
from __future__ import annotations

import argparse
import csv
import http.cookiejar
import json
import os
import socket
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.federation.configuration import FederationNodeConfig
from src.federation.supervisor import _is_port_open, start_node, stop_node

RESULTS_DIR = ROOT / "artifacts" / "verification"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _make_client(base_url: str):
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

    def req(
        method: str,
        path: str,
        body: Any = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, Any]]:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        h = {"Origin": base_url, "Content-Type": "application/json"}
        if headers:
            h.update(headers)
        r = urllib.request.Request(f"{base_url}{path}", data=data, headers=h, method=method)
        try:
            with opener.open(r, timeout=5.0) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", errors="replace")
            try:
                return exc.code, json.loads(raw)
            except Exception:
                return exc.code, {"detail": raw}

    return req


def _start_coordinator(env: dict[str, str], port: int) -> subprocess.Popen[bytes]:
    return subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "src.server:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def _wait_coord(base_url: str, timeout_s: float = 25.0) -> None:
    req = _make_client(base_url)
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            st, _ = req("GET", "/api/health")
            if st == 200:
                return
        except Exception:
            pass
        time.sleep(0.3)
    raise RuntimeError(f"Coordinator did not become ready on {base_url}")


def _node_map(fed: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {item["node_id"]: item for item in fed.get("nodes", [])}


def _parse_utc(ts: str | None) -> datetime | None:
    if not ts or not isinstance(ts, str):
        return None
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def _is_strictly_newer(current_ts: str | None, previous_ts: str | None) -> bool:
    cur = _parse_utc(current_ts)
    if cur is None:
        return False
    if previous_ts is None:
        return True
    prev = _parse_utc(previous_ts)
    if prev is None:
        return False
    return cur > prev


def _is_fresh(item: dict[str, Any], prev_hb: str | None, prev_cb: str | None) -> bool:
    return (
        item.get("connection_state") == "ONLINE"
        and bool(item.get("health_reachable"))
        and _is_strictly_newer(item.get("last_heartbeat_at"), prev_hb)
        and _is_strictly_newer(item.get("last_health_check_at"), prev_cb)
    )


def run_single_trial(trial_num: int, heartbeat_interval_s: float = 1.0) -> dict[str, Any]:
    coord_port = _free_port()
    base_url = f"http://127.0.0.1:{coord_port}"
    password = "StrongPassword!2026"
    ts_utc = datetime.now(timezone.utc).isoformat()
    result: dict[str, Any] = {
        "trial": trial_num,
        "timestamp": ts_utc,
        "heartbeat_interval_s": heartbeat_interval_s,
        "passed": False,
        "failure_reason": None,
        "coordinator_start_s": None,
        "enroll_3_nodes_s": None,
        "first_online_s": None,
        "stop_site_b_s": None,
        "offline_detect_site_b_s": None,
        "restart_site_b_fresh_s": None,
        "coordinator_restart_fresh_s": None,
        "shutdown_all_s": None,
        "shutdown_mode": "graceful",
    }

    with tempfile.TemporaryDirectory(prefix=f"bm_4proc_t{trial_num}_", ignore_cleanup_errors=True) as tmp:
        tp = Path(tmp)
        env = os.environ.copy()
        env.update({
            "BLOCKMED_AUTH_MODE": "required",
            "BLOCKMED_AUTH_DB_PATH": str(tp / "auth.db"),
            "BLOCKMED_DB_PATH": str(tp / "blockmed.db"),
            "BLOCKMED_INTAKE_DIR": str(tp / "intake"),
            "BLOCKMED_FEDERATION_DB": str(tp / "coordinator" / "federation.db"),
            "BLOCKMED_CHECKPOINT_DIR": str(tp / "checkpoints"),
            "BLOCKMED_CANDIDATES_DIR": str(tp / "candidates"),
            "BLOCKMED_IMAGE_MODEL_DIR": "",
            "BLOCKMED_LOCAL_MIRROR": "0",
            "BLOCKMED_BLOCKCHAIN_RPC_URL": "",
        })

        nodes = [
            FederationNodeConfig(
                node_id=f"site-{label}",
                site_name=f"Hospital {label.upper()}",
                host="127.0.0.1",
                port=_free_port(),
                storage_dir=tp / f"site_{label}",
                coordinator_url=base_url,
                heartbeat_interval_s=heartbeat_interval_s,
            )
            for label in ("a", "b", "c")
        ]

        coord = _start_coordinator(env, coord_port)
        try:
            t0 = time.perf_counter()
            _wait_coord(base_url)
            result["coordinator_start_s"] = round(time.perf_counter() - t0, 3)

            req = _make_client(base_url)
            st_setup, _ = req("POST", "/api/auth/setup", {"username": "admin", "password": password})
            assert st_setup == 201, f"Setup failed: {st_setup}"
            st_login, login_body = req("POST", "/api/auth/login", {"username": "admin", "password": password})
            assert st_login == 200
            csrf = str(login_body["csrf_token"])

            # Provision & launch 3 independent hospital OS processes
            t_enroll = time.perf_counter()
            for n in nodes:
                st_inv, inv = req("POST", "/api/federation/invitations", {"node_id": n.node_id, "ttl_seconds": 300}, {"X-CSRF-Token": csrf})
                assert st_inv == 201, inv
                ok, msg = start_node(n, coordinator_url=base_url, enrollment_token=str(inv["enrollment_token"]))
                assert ok, msg

            fed: dict[str, Any] = {}
            for _ in range(40):
                _, fed = req("GET", "/api/federation/status")
                if fed.get("counts", {}).get("total_registered") == 3:
                    break
                time.sleep(0.3)
            result["enroll_3_nodes_s"] = round(time.perf_counter() - t_enroll, 3)
            assert fed.get("counts", {}).get("total_registered") == 3, fed

            # Approve all 3 hospitals via authenticated admin API
            for n in nodes:
                st_a, _ = req("POST", f"/api/federation/nodes/{n.node_id}/approve", {"reason": "phase 8.1.3c"}, {"X-CSRF-Token": csrf})
                assert st_a == 200

            # Wait for all 3 nodes to be genuinely ONLINE with callback reachability
            t_on = time.perf_counter()
            for _ in range(60):
                _, fed = req("GET", "/api/federation/status")
                nmap = _node_map(fed)
                if len(nmap) == 3 and all(_is_fresh(nmap[n.node_id], None, None) for n in nodes):
                    break
                time.sleep(0.4)
            result["first_online_s"] = round(time.perf_counter() - t_on, 3)
            nmap = _node_map(fed)
            assert len(nmap) == 3 and all(_is_fresh(nmap[n.node_id], None, None) for n in nodes), fed

            # Duplicate start of Hospital A must NOT disturb original PID
            ok_dup, dup_msg = start_node(nodes[0], coordinator_url=base_url)
            assert ok_dup and "already running" in dup_msg.lower(), dup_msg

            # Recovery boundary BEFORE stopping Hospital B
            b_before = nmap["site-b"]
            b_prev_pid = b_before.get("resources", {}).get("pid")
            b_prev_hb = b_before.get("last_heartbeat_at")
            b_prev_cb = b_before.get("last_health_check_at")

            # Gracefully stop Hospital B
            t_stop = time.perf_counter()
            ok_b, msg_b = stop_node(nodes[1], timeout_s=6.0)
            result["stop_site_b_s"] = round(time.perf_counter() - t_stop, 3)
            assert ok_b and not _is_port_open(nodes[1].host, nodes[1].port), msg_b

            # Wait for coordinator to detect Hospital B outage (DEGRADED/STALE/OFFLINE)
            t_det = time.perf_counter()
            detected = False
            for _ in range(40):
                _, fed_d = req("GET", "/api/federation/status")
                nm_d = _node_map(fed_d)
                st_b = nm_d.get("site-b", {}).get("connection_state")
                if st_b in {"DEGRADED", "STALE", "OFFLINE"}:
                    detected = True
                    break
                time.sleep(0.4)
            result["offline_detect_site_b_s"] = round(time.perf_counter() - t_det, 3)
            assert detected, "Coordinator did not detect Hospital B outage"

            # Restart Hospital B and require NEW PID + FRESH heartbeat + FRESH callback
            t_rb = time.perf_counter()
            ok_rb, msg_rb = start_node(nodes[1], coordinator_url=base_url)
            assert ok_rb, msg_rb
            recovered_b = False
            for _ in range(60):
                _, fed = req("GET", "/api/federation/status")
                b_now = _node_map(fed).get("site-b", {})
                new_pid = b_now.get("resources", {}).get("pid")
                if new_pid != b_prev_pid and _is_fresh(b_now, b_prev_hb, b_prev_cb):
                    recovered_b = True
                    break
                time.sleep(0.4)
            result["restart_site_b_fresh_s"] = round(time.perf_counter() - t_rb, 3)
            assert recovered_b, f"Hospital B did not satisfy fresh recovery boundary: {_node_map(fed).get('site-b')}"

            # Recovery boundary BEFORE terminating coordinator
            nmap_pre_coord = _node_map(fed)
            prev_hb = {n.node_id: nmap_pre_coord[n.node_id].get("last_heartbeat_at") for n in nodes}
            prev_cb = {n.node_id: nmap_pre_coord[n.node_id].get("last_health_check_at") for n in nodes}

            # Real COORDINATOR OS-process terminate & restart against same persistent DB
            coord.terminate()
            coord.wait(timeout=8)
            t_cr = time.perf_counter()
            coord = _start_coordinator(env, coord_port)
            _wait_coord(base_url)
            req = _make_client(base_url)
            st_l2, l2 = req("POST", "/api/auth/login", {"username": "admin", "password": password})
            assert st_l2 == 200
            csrf = str(l2["csrf_token"])

            coord_recovered = False
            for _ in range(60):
                _, fed = req("GET", "/api/federation/status")
                nm = _node_map(fed)
                if len(nm) == 3 and all(_is_fresh(nm[n.node_id], prev_hb[n.node_id], prev_cb[n.node_id]) for n in nodes):
                    coord_recovered = True
                    break
                time.sleep(0.4)
            result["coordinator_restart_fresh_s"] = round(time.perf_counter() - t_cr, 3)
            assert coord_recovered, f"Coordinator did not verify fresh communication for all 3 nodes: {fed}"

            # Graceful shutdown of all 3 hospital processes + verify ports released
            t_sd = time.perf_counter()
            for n in nodes:
                ok_s, msg_s = stop_node(n, timeout_s=6.0)
                assert ok_s and not _is_port_open(n.host, n.port), msg_s
            result["shutdown_all_s"] = round(time.perf_counter() - t_sd, 3)
            result["passed"] = True
            return result
        except Exception as exc:
            result["failure_reason"] = str(exc)
            return result
        finally:
            for n in nodes:
                try:
                    stop_node(n, timeout_s=3.0)
                except Exception:
                    pass
            if coord.poll() is None:
                coord.terminate()
                try:
                    coord.wait(timeout=5)
                except Exception:
                    coord.kill()


def _stats(values: list[float]) -> dict[str, float | None]:
    if not values:
        return {"mean": None, "median": None, "std": None, "min": None, "max": None}
    return {
        "mean": round(statistics.mean(values), 3),
        "median": round(statistics.median(values), 3),
        "std": round(statistics.stdev(values), 3) if len(values) > 1 else 0.0,
        "min": round(min(values), 3),
        "max": round(max(values), 3),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Strict 4-process federation recovery verification.")
    parser.add_argument("--trials", type=int, default=1, help="Number of isolated trials to execute.")
    parser.add_argument("--heartbeat-interval", type=float, default=1.0)
    args = parser.parse_args()

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    trials = [run_single_trial(i + 1, args.heartbeat_interval) for i in range(max(1, args.trials))]
    passed_trials = [t for t in trials if t["passed"]]

    metric_keys = [
        "coordinator_start_s",
        "enroll_3_nodes_s",
        "first_online_s",
        "stop_site_b_s",
        "offline_detect_site_b_s",
        "restart_site_b_fresh_s",
        "coordinator_restart_fresh_s",
        "shutdown_all_s",
    ]
    summary = {
        "experiment": "phase_8_1_3c_strict_four_process_recovery",
        "environment": "single_windows_workstation_loopback_processes",
        "total_trials": len(trials),
        "passed_trials": len(passed_trials),
        "success_rate": round(len(passed_trials) / len(trials), 4),
        "metrics": {
            k: _stats([float(t[k]) for t in passed_trials if t[k] is not None])
            for k in metric_keys
        },
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

    with (RESULTS_DIR / "federation_recovery_trials.csv").open("w", newline="", encoding="utf-8") as fh:
        fieldnames = list(trials[0].keys())
        w = csv.DictWriter(fh, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(trials)
    (RESULTS_DIR / "federation_recovery_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    (RESULTS_DIR / "four_process_runtime_results.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    print(json.dumps(summary, indent=2))
    return 0 if len(passed_trials) == len(trials) else 1


if __name__ == "__main__":
    raise SystemExit(main())
