"""Phase 7.7 / 7.8: Cross-platform repeatable verification utility (--quick / --full).

Read-only with respect to active user datasets and model registry.
Handles Windows executable resolution (e.g., npm.cmd), unbuffered per-stage
progress reporting, timeouts, and continued execution after stage failures.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _resolve_executable(name: str) -> Optional[str]:
    """Resolve executable cross-platform, preferring .cmd/.exe shims on Windows."""
    if os.name == "nt" and name in ("npm", "npx"):
        return shutil.which(f"{name}.cmd") or shutil.which(name)
    return shutil.which(name)


def _run_cmd(
    name: str,
    executable: str,
    args: list[str],
    *,
    cwd: Path = ROOT,
    timeout_s: int = 420,
) -> dict:
    resolved = _resolve_executable(executable) if not Path(executable).exists() else executable
    if not resolved:
        print(f"  [FAIL] {name}: executable '{executable}' not found in PATH", flush=True)
        return {
            "check": name,
            "command": " ".join([executable, *args]),
            "passed": False,
            "exit_code": None,
            "duration_s": 0.0,
            "error": f"Executable not found: {executable}",
            "output_tail": "",
        }

    cmd = [resolved, *args]
    print(f"  [RUN ] {name} ...", flush=True)
    t0 = time.perf_counter()
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout_s,
            encoding="utf-8",
            errors="replace",
        )
        duration = round(time.perf_counter() - t0, 2)
        passed = proc.returncode == 0
        tail = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()[-1000:]
        print(f"  [{'PASS' if passed else 'FAIL'}] {name} ({duration:.2f}s)", flush=True)
        return {
            "check": name,
            "command": " ".join([executable, *args]),
            "resolved_executable": resolved,
            "passed": passed,
            "exit_code": proc.returncode,
            "duration_s": duration,
            "output_tail": tail,
        }
    except subprocess.TimeoutExpired as exc:
        duration = round(time.perf_counter() - t0, 2)
        print(f"  [FAIL] {name} timed out after {timeout_s}s", flush=True)
        return {
            "check": name,
            "command": " ".join([executable, *args]),
            "resolved_executable": resolved,
            "passed": False,
            "exit_code": None,
            "duration_s": duration,
            "error": f"Timed out after {timeout_s}s",
            "output_tail": str(exc.stdout or "")[-600:],
        }
    except OSError as exc:
        duration = round(time.perf_counter() - t0, 2)
        print(f"  [FAIL] {name} OS error: {exc}", flush=True)
        return {
            "check": name,
            "command": " ".join([executable, *args]),
            "resolved_executable": resolved,
            "passed": False,
            "exit_code": None,
            "duration_s": duration,
            "error": str(exc),
            "output_tail": "",
        }


def _check_quick() -> list[dict]:
    checks: list[dict] = []

    # 1. Required executables
    node_exe = _resolve_executable("node")
    npm_exe = _resolve_executable("npm")
    checks.append({
        "check": "node_and_npm_available",
        "passed": bool(node_exe and npm_exe),
        "detail": f"node={node_exe or 'MISSING'}, npm={npm_exe or 'MISSING'}",
    })

    # 2. Frontend production build present
    dist_index = ROOT / "frontend" / "dist" / "index.html"
    checks.append({
        "check": "frontend_dist_present",
        "passed": dist_index.exists(),
        "detail": str(dist_index),
    })

    # 3. Core Python dependencies
    try:
        import fastapi, numpy, torch, PIL  # noqa: F401
        checks.append({
            "check": "python_dependencies",
            "passed": True,
            "detail": f"python={sys.version.split()[0]}, fastapi={fastapi.__version__}, torch={torch.__version__}",
        })
    except Exception as exc:
        checks.append({"check": "python_dependencies", "passed": False, "detail": str(exc)})

    # 4. Research baseline model integrity (read-only)
    baseline_dir = ROOT / "artifacts" / "pneumonia-public-v2"
    if baseline_dir.exists():
        try:
            from src.image_model import ResearchImageModel
            m = ResearchImageModel.load(baseline_dir)
            checks.append({
                "check": "baseline_model_integrity",
                "passed": True,
                "detail": f"model_id={m.model_id}",
            })
        except Exception as exc:
            checks.append({"check": "baseline_model_integrity", "passed": False, "detail": str(exc)})
    else:
        checks.append({"check": "baseline_model_integrity", "passed": False, "detail": "Baseline directory missing"})

    # 5. Shared runtime / evaluation / activation consistency contract (isolated tmp_path)
    try:
        from src.image_engine import ConfiguredResearchImageEngine
        from src.dataset_governance import DatasetGovernanceStore
        from src.image_intake import ImageIntakeStore
        from src.image_training import ImageTrainingManager
        from src.model_evaluation import ModelEvaluator
        from src.model_registry import ModelRegistry
        from src.model_activation import ModelActivationManager

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            tp = Path(tmp)
            intake = ImageIntakeStore(tp / "gov.db", tp / "images")
            gov = DatasetGovernanceStore(intake)
            tm = ImageTrainingManager(gov, tp / "candidates")
            engine = ConfiguredResearchImageEngine()
            ev = ModelEvaluator(gov, tm)
            ev.attach_engine(engine)
            reg = ModelRegistry(gov, tm, ev)
            act = ModelActivationManager(gov, reg)
            act.attach_engine(engine, restore_persisted=False)
            st = act.status("pneumonia")
            ok = bool(st["same_inference_and_eval_engine"] and st["runtime_evaluation_consistent"] and st["identity_consistent"])
            checks.append({
                "check": "shared_engine_consistency_contract",
                "passed": ok,
                "detail": json.dumps({
                    k: st[k]
                    for k in ("same_inference_and_eval_engine", "runtime_evaluation_consistent", "identity_consistent")
                }),
            })
    except Exception as exc:
        checks.append({"check": "shared_engine_consistency_contract", "passed": False, "detail": str(exc)})

    for c in checks:
        print(f"  [{'PASS' if c['passed'] else 'FAIL'}] {c['check']}", flush=True)
    return checks


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify BlockMed platform health and integration.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--quick", action="store_true", help="Run fast read-only checks")
    group.add_argument("--full", action="store_true", help="Run quick checks plus full test suites and build")
    parser.add_argument("--timeout", type=int, default=420, help="Per-stage timeout in seconds (default: 420)")
    parser.add_argument("--json", dest="json_out", help="Optional path to write JSON report")
    args = parser.parse_args()

    mode = "full" if args.full else "quick"
    print(f"Starting BlockMed Verification ({mode}) ...", flush=True)
    t_start = time.perf_counter()
    results = _check_quick()

    if args.full:
        py = sys.executable
        stages = [
            ("backend_pytest", py, ["-m", "pytest", "-q"], ROOT),
            ("frontend_unit_tests", "node", ["--test", "frontend/tests/*.test.js"], ROOT),
            ("blockchain_tests", "node", ["--test", "blockchain/tests/*.test.mjs"], ROOT),
            ("frontend_lint", "npm", ["run", "lint"], ROOT / "frontend"),
            ("frontend_build", "npm", ["run", "build"], ROOT / "frontend"),
            ("research_stack_check", py, ["start.py", "--research-stack", "--check"], ROOT),
        ]
        for name, exe, stage_args, cwd in stages:
            results.append(_run_cmd(name, exe, stage_args, cwd=cwd, timeout_s=args.timeout))

    total_duration = round(time.perf_counter() - t_start, 2)
    passed = all(r["passed"] for r in results)
    failed_count = sum(1 for r in results if not r["passed"])
    report = {
        "mode": mode,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "platform": sys.platform,
        "python": sys.version.split()[0],
        "overall_passed": passed,
        "total_checks": len(results),
        "passed_checks": len(results) - failed_count,
        "failed_checks": failed_count,
        "total_duration_s": total_duration,
        "checks": results,
    }
    if args.json_out:
        out_path = Path(args.json_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    print(
        f"\nBlockMed Verification ({mode}): {'PASSED' if passed else 'FAILED'} "
        f"({report['passed_checks']}/{report['total_checks']} passed in {total_duration:.2f}s)",
        flush=True,
    )
    for r in results:
        if not r["passed"]:
            print(f"  FAILED: {r['check']} -> {r.get('error') or r.get('detail') or r.get('output_tail', '')[:300]}", flush=True)
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
