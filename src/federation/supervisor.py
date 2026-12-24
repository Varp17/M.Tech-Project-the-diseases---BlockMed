"""Phase 8.1.3B: Safe, ownership-verified Windows/cross-platform federation node supervisor."""
from __future__ import annotations

import argparse
import json
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.federation.configuration import DEFAULT_COORDINATOR_URL, DEFAULT_NODES, FederationNodeConfig, ensure_node_directories


def _is_port_open(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.3)
        return sock.connect_ex((host, port)) == 0


def _read_meta(storage_dir: Path) -> Optional[dict]:
    meta_file = Path(storage_dir) / "database" / "node.meta.json"
    if not meta_file.exists():
        return None
    try:
        return json.loads(meta_file.read_text(encoding="utf-8"))
    except Exception:
        return None


def _is_owned_node_process(
    pid: int,
    expected_node_id: str,
    expected_executable: Optional[str] = None,
    expected_storage_dir: Optional[Path] = None,
) -> bool:
    """Verify PID belongs to a BlockMed src.federation.node process for expected_node_id."""
    def _matches_cmdline(cmdline: str) -> bool:
        tokens = cmdline.split()
        has_module = "src.federation.node" in cmdline and "-m" in cmdline
        has_node = (
            f"--node-id {expected_node_id}" in cmdline
            or f"--node-id={expected_node_id}" in cmdline
            or (
                "--node-id" in tokens
                and tokens.index("--node-id") + 1 < len(tokens)
                and tokens[tokens.index("--node-id") + 1].strip('"') == expected_node_id
            )
        )
        if expected_storage_dir is not None:
            norm_storage = str(Path(expected_storage_dir).resolve()).lower()
            if norm_storage not in cmdline.lower():
                return False
        return has_module and has_node

    if os.name == "nt":
        ps_cmd = (
            f"$p = Get-CimInstance Win32_Process -Filter \"ProcessId={pid}\" -ErrorAction SilentlyContinue; "
            "if ($p) { $p.ExecutablePath + '|' + $p.CommandLine }"
        )
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_cmd],
            capture_output=True,
            text=True,
            timeout=10,
        )
        info = (proc.stdout or "").strip()
        if "|" not in info:
            return False
        exe_path, cmdline = info.split("|", 1)
        if expected_executable:
            resolved_actual = exe_path.strip().lower()
            allowed_exes = {
                str(Path(expected_executable).resolve()).lower(),
                str((Path(sys.base_prefix) / Path(expected_executable).name).resolve()).lower(),
            }
            if resolved_actual not in allowed_exes:
                return False
        return _matches_cmdline(cmdline)
    cmdline_path = Path(f"/proc/{pid}/cmdline")
    if not cmdline_path.exists():
        return False
    raw = cmdline_path.read_bytes().replace(b"\x00", b" ").decode("utf-8", errors="ignore")
    return _matches_cmdline(raw)


def node_status(node: FederationNodeConfig) -> dict:
    meta = _read_meta(node.storage_dir)
    pid_file = node.storage_dir / "database" / "node.pid"
    pid = None
    if meta and isinstance(meta.get("pid"), int):
        pid = meta["pid"]
    elif pid_file.exists():
        raw = pid_file.read_text(encoding="utf-8", errors="ignore").strip()
        if raw.isdigit():
            pid = int(raw)
    owned = bool(
        pid
        and _is_owned_node_process(
            pid,
            node.node_id,
            expected_executable=sys.executable,
            expected_storage_dir=node.storage_dir,
        )
    )
    listening = _is_port_open(node.host, node.port)
    return {
        "node_id": node.node_id,
        "port": node.port,
        "pid": pid,
        "owned": owned,
        "listening": listening,
        "state": "running" if (owned and listening) else ("stale_metadata" if pid and not owned else "stopped"),
    }


def start_node(
    node: FederationNodeConfig,
    *,
    coordinator_url: str = DEFAULT_COORDINATOR_URL,
    enrollment_token: Optional[str] = None,
    wait_s: float = 5.0,
) -> tuple[bool, str]:
    st = node_status(node)
    if st["owned"] and st["listening"]:
        return True, f"{node.node_id}: already running (PID={st['pid']}, port={node.port})"
    if st["listening"] and not st["owned"]:
        return False, f"{node.node_id}: port {node.port} is already occupied by an unrelated process"

    dirs = ensure_node_directories(node.storage_dir)
    log_path = dirs["logs"] / "node.log"
    env = os.environ.copy()
    if enrollment_token:
        from src.federation.credential_store import FederationCredentialStore
        FederationCredentialStore(dirs["database"]).save(node.node_id, "enrollment", enrollment_token)
    env.pop("BLOCKMED_ENROLLMENT_TOKEN", None)

    cmd = [
        sys.executable, "-m", "src.federation.node",
        "--node-id", node.node_id,
        "--site-name", node.site_name,
        "--port", str(node.port),
        "--storage-dir", str(node.storage_dir),
        "--coordinator-url", coordinator_url,
        "--heartbeat-interval", str(node.heartbeat_interval_s),
    ]
    with log_path.open("a", encoding="utf-8") as log_fh:
        proc = subprocess.Popen(cmd, cwd=str(ROOT), env=env, stdout=log_fh, stderr=log_fh)

    deadline = time.monotonic() + wait_s
    while time.monotonic() < deadline:
        if _is_port_open(node.host, node.port):
            return True, f"{node.node_id}: started (PID={proc.pid}, port={node.port})"
        if proc.poll() is not None:
            return False, f"{node.node_id}: exited early (code={proc.returncode}); see {log_path}"
        time.sleep(0.15)
    return True, f"{node.node_id}: launched (PID={proc.pid}, waiting for port {node.port})"


def stop_node(node: FederationNodeConfig, *, timeout_s: float = 5.0) -> tuple[bool, str]:
    meta = _read_meta(node.storage_dir)
    pid_file = node.storage_dir / "database" / "node.pid"
    shutdown_file = node.storage_dir / "database" / "shutdown.request"
    meta_file = Path(node.storage_dir) / "database" / "node.meta.json"
    st = node_status(node)
    if st["pid"] is None:
        return True, f"{node.node_id}: already stopped"
    if not st["owned"]:
        meta_file.unlink(missing_ok=True)
        pid_file.unlink(missing_ok=True)
        return True, f"{node.node_id}: removed stale/unrelated metadata for PID {st['pid']}"

    pid = st["pid"]
    launch_id = meta.get("launch_id") if meta else None
    if launch_id:
        tmp = shutdown_file.with_suffix(".tmp")
        tmp.write_text(json.dumps({"launch_id": launch_id}), encoding="utf-8")
        os.replace(tmp, shutdown_file)
    else:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError as exc:
            return False, f"{node.node_id}: failed stopping PID {pid}: {exc}"

    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if (
            not _is_owned_node_process(
                pid,
                node.node_id,
                expected_executable=sys.executable,
                expected_storage_dir=node.storage_dir,
            )
            and not _is_port_open(node.host, node.port)
        ):
            meta_file.unlink(missing_ok=True)
            pid_file.unlink(missing_ok=True)
            shutdown_file.unlink(missing_ok=True)
            return True, f"{node.node_id}: stopped verified PID {pid} and released port {node.port}"
        time.sleep(0.2)
    # Bounded fallback only if the verified owned process did not exit gracefully
    if _is_owned_node_process(
        pid,
        node.node_id,
        expected_executable=sys.executable,
        expected_storage_dir=node.storage_dir,
    ):
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    deadline2 = time.monotonic() + 2.0
    while time.monotonic() < deadline2:
        if (
            not _is_owned_node_process(
                pid,
                node.node_id,
                expected_executable=sys.executable,
                expected_storage_dir=node.storage_dir,
            )
            and not _is_port_open(node.host, node.port)
        ):
            meta_file.unlink(missing_ok=True)
            pid_file.unlink(missing_ok=True)
            shutdown_file.unlink(missing_ok=True)
            return True, f"{node.node_id}: stopped verified PID {pid} after fallback and released port {node.port}"
        time.sleep(0.2)
    return False, f"{node.node_id}: PID {pid} did not terminate within {timeout_s + 2.0}s"


def main() -> int:
    parser = argparse.ArgumentParser(description="Safe BlockMed federation node supervisor.")
    parser.add_argument("action", choices=["start", "stop", "restart", "status"])
    parser.add_argument("--node-id", default=None)
    parser.add_argument("--coordinator-url", default=DEFAULT_COORDINATOR_URL)
    args = parser.parse_args()

    targets = [n for n in DEFAULT_NODES if args.node_id is None or n.node_id == args.node_id]
    if not targets:
        print(f"Unknown node_id: {args.node_id}")
        return 1

    ok = True
    for node in targets:
        if args.action == "start":
            passed, msg = start_node(node, coordinator_url=args.coordinator_url)
            ok = ok and passed
            print(msg)
        elif args.action == "stop":
            passed, msg = stop_node(node)
            ok = ok and passed
            print(msg)
        elif args.action == "restart":
            p1, m1 = stop_node(node)
            print(m1)
            p2, m2 = start_node(node, coordinator_url=args.coordinator_url)
            print(m2)
            ok = ok and p1 and p2
        else:
            print(json.dumps(node_status(node)))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
