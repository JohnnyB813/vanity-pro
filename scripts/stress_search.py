"""Public-only real search throughput/soak test. No seed or wallet exists.

Samples live completed work, checks independent GPU endpoint verification and
reconciles all worker totals with the canonical coverage saved on normal stop.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import time
import statistics


def encoded(value):
    return json.dumps(value, separators=(",", ":")).encode()


def checkpoint(path):
    value = json.loads(path.read_text())["payload"]
    intervals = sorted(value["completed"] + value["pending"], key=lambda r: int(r["start"], 16))
    cursor = 0
    for interval in intervals:
        assert int(interval["start"], 16) == cursor, "overlap or missing coverage"
        end = int(interval["end"], 16)
        assert end > cursor, "empty or reversed interval"
        cursor = end
    assert cursor == int(value["next"], 16), "inconsistent frontier"
    assert value["fault"] is None, "cryptographic failure"
    assert value["candidate"] is None, "unexpected synthetic benchmark match"
    return value, sum(int(r["end"], 16) - int(r["start"], 16) for r in value["completed"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--backend", choices=["auto", "cpu", "opencl"], default="auto")
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--seconds", type=float, default=300)
    parser.add_argument("--batch-size", type=int, default=4_194_304)
    parser.add_argument("--tuning-cache", type=Path)
    args = parser.parse_args()
    binary = args.binary.resolve()
    args.output.mkdir(parents=True, exist_ok=False)
    job = {"schema": 1, "session_id": "00000000-0000-0000-0000-000000000000", "public_key": "0279be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959f2815b16f81798", "pattern": {"prefix": "0" * 40, "suffix": ""}}
    job_hash = hashlib.sha256(encoded(job)).hexdigest()
    initial = {"schema": 1, "job_hash": job_hash, "next": "0" * 64, "completed": [], "pending": [], "candidate": None, "elapsed_seconds": 0.0, "fault": None}
    job_path = args.output / "job.json"
    checkpoint_path = args.output / "checkpoint.json"
    job_path.write_text(json.dumps(job))
    checkpoint_path.write_text(json.dumps({"sha256": hashlib.sha256(encoded(initial)).hexdigest(), "payload": initial}))
    command = [str(binary), "search", "--job", str(job_path), "--backend", args.backend, "--threads", str(args.threads), "--batch-size", str(args.batch_size), "--json-lines", "--quiet"]
    if args.tuning_cache:
        command += ["--gpu-tuning-cache",str(args.tuning_cache.resolve())]
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    samples=[]
    started=time.monotonic()
    output_path = args.output / "soak-output.jsonl"
    with output_path.open("wb") as stdout, (args.output / "soak-errors.log").open("wb") as stderr:
        soak = subprocess.Popen(command + ["--max-seconds", str(args.seconds)],stdout=stdout,stderr=stderr,creationflags=flags)
        while soak.poll() is None:
            if time.monotonic()-started > args.seconds+120:
                soak.kill()
                soak.wait()
                raise RuntimeError("soak exceeded its execution bound")
            try:
                rows = output_path.read_text().splitlines()
                if rows:
                    value = json.loads(rows[-1])
                    samples.append({"wall_seconds":time.monotonic()-started,
                        "search_seconds":value["elapsed_seconds"],
                        "completed":int(value["candidates_exact"])})
            except (OSError,json.JSONDecodeError):
                pass
            time.sleep(5)
    if soak.returncode:
        raise RuntimeError((args.output / "soak-errors.log").read_text(errors="replace"))
    stats = json.loads(output_path.read_text().splitlines()[-1])
    final, final_count = checkpoint(checkpoint_path)
    assert final_count > 0, "soak did not advance coverage"
    assert final["job_hash"] == job_hash and json.loads(job_path.read_text()) == job, "job changed"
    assert int(stats["candidates_exact"]) == final_count, "reported count disagrees with durable checkpoint"
    assert not stats["errors"], "worker errors during soak"
    assert sum(w["candidates"] for w in stats["workers"]) == final_count, "worker totals disagree with authoritative progress"
    # Counts and timestamps must describe the same progress snapshot. Dividing
    # by observer polling time introduces the UI's 500ms reporting quantization.
    rates=[(b["completed"]-a["completed"])/(b["search_seconds"]-a["search_seconds"])
        for a,b in zip(samples,samples[1:])
        if a["search_seconds"]>=10 and b["search_seconds"]>a["search_seconds"]]
    assert rates and min(rates)>0, "steady-state progress stalled"
    stability={"min":min(rates),"max":max(rates),"median":statistics.median(rates),
        "average":statistics.mean(rates),"interval_seconds":5,"warmup_excluded_seconds":10,
        "time_basis":"matching search-progress timestamps"}
    verified_batches=0
    for worker in stats["workers"]:
        if worker["name"].startswith("opencl:"):
            profile=worker["diagnostics"]["parallel"]["profile"]
            assert profile["batches"] <= worker["batches"] <= profile["batches"]+1, "GPU interval accounting mismatch"
            assert profile["derived_addresses"] == worker["candidates"], "GPU derived-address accounting mismatch"
            assert profile["verification_seconds"]>0, "GPU endpoints were not verified"
            verified_batches+=profile["batches"]
    report = {"synthetic_public_only_job": True, "backend": args.backend,
        "duration_requested_seconds": args.seconds, "threads_requested":args.threads,
        "command":command,"binary_sha256":hashlib.sha256(binary.read_bytes()).hexdigest(),
        "progress_policy":"in memory; saved on pause/stop or verified match/fault",
        "completed_after_soak": str(final_count), "coverage_validated": True,
        "independent_cpu_endpoint_checks_during_soak":verified_batches*2,
        "stability":stability,"coverage_samples":samples,"progress": stats}
    (args.output / "stress-report.json").write_text(json.dumps(report, indent=2))
    print(json.dumps({"report":str(args.output / "stress-report.json"),
        "backend":args.backend,"candidates_per_second":stats["candidates_per_second"],
        "stability":stability,"orchestration":stats["orchestration"],
        "cpu_endpoint_checks":verified_batches*2},indent=2),flush=True)


if __name__ == "__main__":
    main()
