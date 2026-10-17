"""Summarize equivalent benchmark JSON without confusing workers with whole runs."""
import argparse
import json
from pathlib import Path
import statistics

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", nargs="+", type=Path)
    args = parser.parse_args()
    summary = []
    for path in args.reports:
        report = json.loads(path.read_text())
        rates = []
        for index in range(report["runs"]):
            runs = [m["runs"][index] for m in report["measurements"]]
            rates.append(sum(r["candidates"] for r in runs) / max(r["seconds"] for r in runs))
        summary.append({"report": path.name, "backend": report["backend"], "batched_inversion": report["batched_inversion"], "median_candidates_per_second": statistics.median(rates), "aggregate_runs": rates})
    print(json.dumps(summary, indent=2))
