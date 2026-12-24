"""Phase 8.1: Real 3-node multi-process local federation demonstration."""
from __future__ import annotations

import csv
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import uvicorn
from fastapi import FastAPI

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.federation.coordinator import create_federation_router
from src.federation.node_registry import FederationNodeRegistry

REPORTS_DIR = ROOT / "experiments" / "reports"


def _get_json(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=5.0) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> int:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    coord_port = 8190
    coord_url = f"http://127.0.0.1:{coord_port}"

    with tempfile.TemporaryDirectory(prefix="bm_fed_demo_", ignore_cleanup_errors=True) as tmp:
        tp = Path(tmp)
        reg = FederationNodeRegistry(
            db_path=tp / "coordinator.db",
            stale_threshold_s=2.0,
            offline_threshold_s=4.0,
        )
        app = FastAPI()
        app.include_router(create_federation_router(reg))

        config = uvicorn.Config(app, host="127.0.0.1", port=coord_port, log_level="warning")
        server = uvicorn.Server(config)
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        for _ in range(40):
            try:
                _get_json(f"{coord_url}/api/federation/status")
                break
            except Exception:
                time.sleep(0.1)

        node_specs = [
            ("research-site-a", "Research Site A", 8101, tp / "site_a"),
            ("research-site-b", "Research Site B", 8102, tp / "site_b"),
            ("research-site-c", "Research Site C", 8103, tp / "site_c"),
        ]
        procs: dict[str, subprocess.Popen] = {}
        t_start = time.perf_counter()
        try:
            for nid, name, port, sdir in node_specs:
                procs[nid] = subprocess.Popen(
                    [
                        sys.executable, "-m", "src.federation.node",
                        "--node-id", nid,
                        "--site-name", name,
                        "--port", str(port),
                        "--storage-dir", str(sdir),
                        "--coordinator-url", coord_url,
                        "--heartbeat-interval", "0.8",
                    ],
                    cwd=str(ROOT),
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )

            # Wait for all 3 nodes to register
            for _ in range(60):
                st = _get_json(f"{coord_url}/api/federation/status")
                if st["counts"]["total_registered"] == 3:
                    break
                time.sleep(0.15)
            startup_s = round(time.perf_counter() - t_start, 3)

            # Approve all 3 nodes
            for nid, _, _, _ in node_specs:
                reg.approve_node(nid, actor="demo-admin", reason="Phase 8.1 demo approval")

            time.sleep(1.0)
            st_online = _get_json(f"{coord_url}/api/federation/status")
            pids = {n["node_id"]: n["resources"].get("pid") for n in st_online["nodes"]}
            distinct_pids = len({p for p in pids.values() if p is not None})

            # Stop Node B -> verify coordinator detects OFFLINE while A and C remain ONLINE
            t_off = time.perf_counter()
            procs["research-site-b"].terminate()
            procs["research-site-b"].wait(timeout=5)
            offline_detected_s = None
            for _ in range(40):
                st_mid = _get_json(f"{coord_url}/api/federation/status")
                b_node = next(n for n in st_mid["nodes"] if n["node_id"] == "research-site-b")
                if b_node["connection_state"] == "OFFLINE":
                    offline_detected_s = round(time.perf_counter() - t_off, 3)
                    break
                time.sleep(0.25)

            # Restart Node B using existing persistent token
            t_rec = time.perf_counter()
            procs["research-site-b"] = subprocess.Popen(
                [
                    sys.executable, "-m", "src.federation.node",
                    "--node-id", "research-site-b",
                    "--site-name", "Research Site B",
                    "--port", "8102",
                    "--storage-dir", str(tp / "site_b"),
                    "--coordinator-url", coord_url,
                    "--heartbeat-interval", "0.8",
                ],
                cwd=str(ROOT),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            reconnect_s = None
            for _ in range(40):
                st_after = _get_json(f"{coord_url}/api/federation/status")
                if st_after["counts"]["online"] == 3:
                    reconnect_s = round(time.perf_counter() - t_rec, 3)
                    break
                time.sleep(0.25)

            st_final = _get_json(f"{coord_url}/api/federation/status")
            reconnected_b_pid = next(n["resources"].get("pid") for n in st_final["nodes"] if n["node_id"] == "research-site-b")

            rows = [
                {
                    "node_id": n["node_id"],
                    "initial_pid": pids.get(n["node_id"]),
                    "final_pid": n["resources"].get("pid"),
                    "final_state": n["connection_state"],
                    "port": n["port"],
                }
                for n in st_final["nodes"]
            ]
            csv_path = REPORTS_DIR / "federation_nodes_trials.csv"
            with csv_path.open("w", newline="", encoding="utf-8") as fh:
                writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
                writer.writeheader()
                writer.writerows(rows)

            summary = {
                "experiment": "phase_8_1_three_node_multiprocess_demo",
                "coordinator_pid": os.getpid(),
                "distinct_node_pids": distinct_pids,
                "node_startup_and_register_s": startup_s,
                "node_b_offline_detected_s": offline_detected_s,
                "node_b_reconnect_s": reconnect_s,
                "node_b_pid_before": pids.get("research-site-b"),
                "node_b_pid_after": reconnected_b_pid,
                "final_online_count": st_final["counts"]["online"],
                "final_total_registered": st_final["counts"]["total_registered"],
                "generated_at": datetime.now(timezone.utc).isoformat(),
            }
            (REPORTS_DIR / "federation_nodes_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
            print(json.dumps(summary, indent=2))
            return 0 if (distinct_pids == 3 and st_final["counts"]["online"] == 3 and offline_detected_s is not None) else 1
        finally:
            for p in procs.values():
                if p.poll() is None:
                    p.terminate()
            for p in procs.values():
                try:
                    p.wait(timeout=3)
                except Exception:
                    p.kill()
            server.should_exit = True
            thread.join(timeout=3)


if __name__ == "__main__":
    raise SystemExit(main())
