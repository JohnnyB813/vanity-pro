"""Controlled, public-only Ethereum EOA comparison against an unmodified 1miner.

Runs one contender at a time, alternates order, cools before every process, and
records complete logs, completed-candidate counts, thermal telemetry and provenance.
The generator point is a public test input; no wallet or secret is created here.
"""
import argparse
import hashlib
import json
import platform
from pathlib import Path
import re
import statistics
import subprocess
import time

PUBLIC = ("79be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959f2815b16f81798"
          "483ada7726a3c4655da4fbfc0e1108a8fd17b448a68554199c47d08ffb10d4b8")
FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def command(args, cwd=None):
    return subprocess.run([str(a) for a in args], cwd=cwd, capture_output=True,
                          text=True, check=True, creationflags=FLAGS).stdout.strip()


def telemetry():
    try:
        return command(["nvidia-smi", "--query-gpu=name,driver_version,temperature.gpu,"
                        "power.draw,power.limit,clocks.gr,clocks.mem,pstate,utilization.gpu",
                        "--format=csv,noheader"])
    except (OSError, subprocess.CalledProcessError):
        return None


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vanity", type=Path, required=True)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--reference-source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--passes", type=int, default=3)
    parser.add_argument("--warmup", type=int, default=8)
    parser.add_argument("--seconds", type=int, default=20)
    parser.add_argument("--cooldown", type=int, default=30)
    parser.add_argument("--batch-size", type=int, default=32768)
    parser.add_argument("--vanity-extra", nargs=argparse.REMAINDER, default=[])
    args = parser.parse_args()
    assert args.passes >= 3 and args.seconds > 0 and args.warmup > 0
    args.output.mkdir(parents=True, exist_ok=False)
    vanity, reference = args.vanity.resolve(), args.reference.resolve()
    reference_source = args.reference_source.resolve()
    report = {"schema": 1, "workload": "Ethereum EOA secp256k1 offset + Keccak-256",
              "public_key_xy": PUBLIC, "pattern": "0" * 40,
              "date_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
              "os": platform.platform(), "python": platform.python_version(),
              "reference_revision": command(["git", "rev-parse", "HEAD"], reference_source),
              "reference_dirty": command(["git", "status", "--porcelain"], reference_source),
              "vanity_binary": str(vanity), "vanity_sha256": sha(vanity),
              "reference_binary": str(reference), "reference_sha256": sha(reference),
              "warmup_seconds": args.warmup, "measurement_seconds": args.seconds,
              "cooldown_seconds": args.cooldown, "discarded_passes": 1,
              "power_configuration": command(["powercfg", "/getactivescheme"]),
              "initial_telemetry": telemetry(), "runs": []}
    report_path = args.output / "comparison.json"
    report_path.write_text(json.dumps(report, indent=2))
    for index in range(args.passes + 1):
        order = ["vanity", "1miner"] if index % 2 == 0 else ["1miner", "vanity"]
        for contender in order:
            print(f"Pass {index} {contender}: cooling {args.cooldown}s", flush=True)
            time.sleep(args.cooldown)
            label = f"pass-{index}-{contender}"
            before = telemetry()
            if contender == "vanity":
                out = args.output / f"{label}.json"
                cmd = [str(vanity), "benchmark", "--backend", "opencl", "--devices", "0",
                       "--warmup", str(args.warmup), "--seconds", str(args.seconds),
                       "--runs", "1", "--batch-size", str(args.batch_size), "--out", str(out)]
                cmd += args.vanity_extra
            else:
                # An exact 40-nibble target is equivalent to Vanity's
                # benchmark mask; neither transfers ordinary candidate addresses.
                cmd = [str(reference), "profanity", "--public-key", PUBLIC,
                       "--exact", "0" * 40, "--backend", "opencl", "--kernel", "tuned",
                       "--no-cache", "--warmup", str(args.warmup),
                       "--seconds", str(args.warmup + args.seconds)]
            started = time.perf_counter()
            log_path = args.output / f"{label}.log"
            samples = []
            with log_path.open("wb") as log:
                proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT,
                                        creationflags=FLAGS)
                while proc.poll() is None:
                    samples.append({"wall_seconds": time.perf_counter() - started,
                                    "nvidia_smi": telemetry()})
                    time.sleep(1)
            output = log_path.read_text(encoding="utf-8", errors="replace")
            wall = time.perf_counter() - started
            if proc.returncode:
                raise RuntimeError(f"{label} failed ({proc.returncode}): inspect its log")
            if contender == "vanity":
                data = json.loads(out.read_text())
                runs = [m["runs"][0] for m in data["measurements"]]
                candidates = sum(r["candidates"] for r in runs)
                measured = max(r["seconds"] for r in runs)
                rate = candidates / measured
            else:
                match = re.search(r"Measured: ([\d.]+) MH/s over ([\d.]+)s \((\d+) hashes\)", output)
                if not match:
                    raise RuntimeError(f"No genuine measured summary from {label}")
                rate, measured, candidates = float(match[1]) * 1e6, float(match[2]), int(match[3])
                if "UNVERIFIED" in output or "not kept" in output:
                    raise RuntimeError("Reference reported incorrect or overflowed results")
            row = {"pass": index, "discarded": index == 0, "contender": contender,
                   "command": cmd, "completed_candidates": candidates,
                   "measurement_seconds_actual": measured, "candidates_per_second": rate,
                   "process_wall_seconds": wall, "telemetry_before": before,
                   "telemetry_after": telemetry(), "telemetry": samples}
            report["runs"].append(row)
            report_path.write_text(json.dumps(report, indent=2))
            print(f"{label}: {rate / 1e6:.3f} M/s; measured {measured:.3f}s; wall {wall:.3f}s", flush=True)
    report["summary"] = {}
    for contender in ["vanity", "1miner"]:
        rates = [r["candidates_per_second"] for r in report["runs"]
                 if not r["discarded"] and r["contender"] == contender]
        report["summary"][contender] = {"min": min(rates), "max": max(rates),
                                         "median": statistics.median(rates),
                                         "average": statistics.mean(rates)}
    report["reference_over_vanity_median"] = (report["summary"]["1miner"]["median"] /
                                               report["summary"]["vanity"]["median"])
    report_path.write_text(json.dumps(report, indent=2))
    print(json.dumps(report["summary"], indent=2), flush=True)


if __name__ == "__main__":
    main()
