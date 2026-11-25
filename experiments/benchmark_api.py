"""Small local HTTP benchmark; records observations without enforcing timing gates."""
import argparse
import asyncio
from datetime import datetime, timezone
import io
import json
import os
from pathlib import Path
import platform
import time

import httpx
import numpy as np
from PIL import Image


async def benchmark(base_url, requests=40, concurrency=8, username=None, password=None):
    semaphore = asyncio.Semaphore(concurrency)
    async with httpx.AsyncClient(base_url=base_url, timeout=30) as client:
        session = (await client.get("/api/auth/session")).raise_for_status().json()
        if session.get("auth_enabled"):
            if not username or not password:
                raise ValueError("Set BLOCKMED_BENCH_USERNAME and BLOCKMED_BENCH_PASSWORD for an existing authorized research account")
            origin = str(httpx.URL(base_url)).rstrip("/")
            session = (await client.post("/api/auth/login", json={"username": username, "password": password}, headers={"Origin": origin})).raise_for_status().json()
            client.headers.update({"X-CSRF-Token": session["csrf_token"], "Origin": origin})
        status = (await client.get("/api/status")).raise_for_status().json()
        samples = (await client.get("/api/samples")).raise_for_status().json()["samples"]
        first = samples[0]
        buffer = io.BytesIO()
        Image.new("RGB", (512, 512), (150, 70, 140)).save(buffer, "PNG")
        image_bytes = buffer.getvalue()

        async def measure(method, endpoint, count, **kwargs):
            async def request():
                async with semaphore:
                    started = time.perf_counter()
                    response = await client.request(method, endpoint, **kwargs)
                    response.raise_for_status()
                    return (time.perf_counter() - started) * 1000
            elapsed = await asyncio.gather(*(request() for _ in range(count)))
            return {"requests": count, "concurrency": min(count, concurrency),
                    "milliseconds": {"p50": round(float(np.percentile(elapsed, 50)), 2),
                                     "p95": round(float(np.percentile(elapsed, 95)), 2),
                                     "maximum": round(max(elapsed), 2)}}

        results = {
            "status": await measure("GET", "/api/status", requests),
            "synthetic_prediction": await measure("POST", "/api/predict", requests, json={
                "features": first["features"], "modality": first["modality"], "disease": first["disease"]}),
            "image_inspection_abstention": await measure("POST", "/api/predict-image", max(10, requests // 4),
                files={"file": ("synthetic-benchmark.png", image_bytes, "image/png")}, data={"modality": "oncology"}),
        }
    return {"generated_at": datetime.now(timezone.utc).isoformat(), "python": platform.python_version(),
            "base_url": base_url, "server_mode": status.get("mode"), "image_dimensions": [512, 512],
            "results": results, "limitations": "Single-machine loopback smoke benchmark, no production or clinical performance claim. Request timings exclude semaphore queue time. Image timing measures descriptive inspection and abstention for an unselected model task, not trained image-model inference."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8765")
    parser.add_argument("--requests", type=int, default=40)
    parser.add_argument("--concurrency", type=int, default=8)
    parser.add_argument("--output", type=Path, default=Path("experiments/reports/api_smoke.json"))
    args = parser.parse_args()
    if not 1 <= args.requests <= 10000 or not 1 <= args.concurrency <= 64:
        parser.error("requests must be 1..10000 and concurrency 1..64")
    report = asyncio.run(benchmark(args.base_url, args.requests, args.concurrency,
                                  os.environ.get("BLOCKMED_BENCH_USERNAME"), os.environ.get("BLOCKMED_BENCH_PASSWORD")))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report["results"], indent=2))


if __name__ == "__main__":
    main()
