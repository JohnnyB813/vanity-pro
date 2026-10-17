"""Sequential correctness-gated EOA tuning experiments; records real failures.

The chosen common batch is divisible by every required inversion width, so the
255-wide variant does not accidentally lose persistent-state reuse to a tail.
Every process validates its actual OpenCL configuration before timing. This is
an explicit engineering sweep, not automatic work on application startup.
"""
import argparse
import hashlib
import json
from pathlib import Path
import statistics
import subprocess
import time

FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--binary", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--widths", type=int, nargs="+", default=[16,32,64,128,255,256,512,1024])
    p.add_argument("--groups", type=int, nargs="+", default=[0])
    p.add_argument("--poll", type=int, default=1000)
    p.add_argument("--fast-field", action="store_true")
    p.add_argument("--curve", choices=["jacobian","affine","recurrence"], default="jacobian")
    p.add_argument("--lanes", type=int, default=1048576)
    p.add_argument("--global-prefix", action="store_true")
    p.add_argument("--tuned-keccak", action="store_true")
    p.add_argument("--wide-multiply", action="store_true")
    p.add_argument("--interleaved-inverse", action="store_true")
    p.add_argument("--synchronous-dispatch", action="store_true")
    p.add_argument("--batch-size", type=int, default=1044480)
    p.add_argument("--seconds", type=float, default=3)
    p.add_argument("--warmup", type=float, default=2)
    p.add_argument("--runs", type=int, default=3)
    p.add_argument("--cooldown", type=float, default=8)
    args = p.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    binary = args.binary.resolve()
    report = {"schema":1,"public_only":True,"binary":str(binary),
              "binary_sha256":hashlib.sha256(binary.read_bytes()).hexdigest(),
              "date_utc":time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime()),"configurations":[]}
    for width in args.widths:
        assert args.batch_size % width == 0, "Use a common batch without partial lanes"
        for group in args.groups:
            label = f"width-{width}-group-{group}"
            print(f"{label}: cooling {args.cooldown}s", flush=True)
            time.sleep(args.cooldown)
            cmd = [str(binary),"benchmark","--backend","opencl","--devices","0",
                   "--batch-size",str(args.batch_size),"--inversion-width",str(width),
                   "--work-group-size",str(group),"--gpu-poll-microseconds",str(args.poll),
                   "--gpu-curve",args.curve,"--gpu-lanes",str(args.lanes),
                   "--warmup",str(args.warmup),"--seconds",str(args.seconds),
                   "--runs",str(args.runs),"--out",str(args.output/f"{label}.json")]
            if args.fast_field:
                cmd.append("--fast-field")
            if args.global_prefix:
                cmd.append("--gpu-global-prefix")
            if args.tuned_keccak:
                cmd.append("--gpu-tuned-keccak")
            if args.wide_multiply:
                cmd.append("--gpu-wide-multiply")
            if args.interleaved_inverse:
                cmd.append("--gpu-interleaved-inverse")
            if args.synchronous_dispatch:
                cmd.append("--gpu-synchronous-dispatch")
            row = {"inversion_width":width,"work_group_size":group,"curve":args.curve,
                   "global_prefix":args.global_prefix,"lanes_limit":args.lanes,
                   "tuned_keccak":args.tuned_keccak,"wide_multiply":args.wide_multiply,
                   "interleaved_inverse":args.interleaved_inverse,
                   "synchronous_dispatch":args.synchronous_dispatch,"command":cmd}
            started = time.perf_counter()
            try:
                with (args.output/f"{label}.log").open("wb") as log:
                    proc = subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT,
                                          creationflags=FLAGS,timeout=240)
                if proc.returncode:
                    row["rejected"] = f"exit {proc.returncode}; inspect log"
                else:
                    data = json.loads((args.output/f"{label}.json").read_text())
                    device = data["measurements"][0]
                    assert device["diagnostics"]["validated"]
                    for run in device["runs"]:
                        assert run["candidates"] == run["batches"] * args.batch_size
                    rates = [run["per_second"] for run in device["runs"]]
                    row.update({"min":min(rates),"max":max(rates),"median":statistics.median(rates),
                                "average":statistics.mean(rates),"diagnostics":device["diagnostics"]})
            except subprocess.TimeoutExpired:
                row["rejected"] = "process exceeded 240-second compilation/validation/timing bound"
            row["process_wall_seconds"] = time.perf_counter()-started
            report["configurations"].append(row)
            (args.output/"sweep.json").write_text(json.dumps(report,indent=2))
            print(f"{label}: {row.get('rejected', str(round(row.get('median',0)/1e6,3))+' M/s')}",flush=True)


if __name__ == "__main__":
    main()
