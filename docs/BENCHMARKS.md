# Performance methodology

Benchmark Ethereum EOA public point additions plus Keccak-256. CREATE2/CREATE3 hash
searches are different workloads and are not comparisons for these numbers.

Use a quiet machine and run modes sequentially with identical batch size, warmup,
measurement duration and run count. CPU thread count must stay consistent. Separate
baseline inversion (`--baseline`) from the automatically selected GPU variant. Avoid concurrent
builds, audits, or another GPU workload while collecting comparison results.

Each benchmark records CPU model/instructions, device/vendor/driver/API/language,
kernel source hash, compiler options, pattern, batch configuration, warmup, actual
measurement duration, valid evaluated candidates, per-worker average/peak rates,
kernel duration and device-buffer diagnostics where available. Aggregate a parallel
run's candidate totals over the longest worker duration, rather than comparing a
single worker to a whole machine.

```sh
vanity benchmark --backend cpu --threads 4 --warmup 1 --seconds 5 --runs 3 --batch-size 32768 --out cpu.json
vanity benchmark --backend opencl --warmup 8 --seconds 20 --runs 3 --out gpu.json
vanity benchmark --backend opencl --baseline --warmup 1 --seconds 5 --runs 3 --batch-size 32768 --out baseline.json
```

The optimized engine retains public GPU state, uses configurable batched inversion
and specialized point recurrence, and returns compact verified results. Device
settings come from a correctness-checked tuning cache or startup-tested preset.
The portable baseline remains available for comparison. CPU mode uses native
libsecp256k1 arithmetic and configurable threads; Automatic prefers validated
GPUs with CPU fallback. CPU and GPU searches run separately.

Use the median of at least three equivalent runs. A regression exceeding 10% on the
same device/driver/toolchain warrants investigation and another controlled run;
compare variance before treating it as a failure. Startup compilation/self-tests are
outside the measurement window. Public host work, transfer overhead, batch endpoint
checks, and candidate verification are inside the window. Search progress reports
actual search throughput, including scheduling and final progress persistence.
Searching keeps progress in memory and saves on normal pause/stop or a verified
match/fault. A crash can repeat work since the last explicit save.

Run `python scripts/stress_search.py --binary <vanity executable> --output <new
report directory> --backend auto --seconds 300` for a public-only real search soak.
It samples live progress, checks independent GPU endpoint verification and
reconciles worker totals with canonical coverage saved at normal stop.

The original v0.2 measurements remain in [acceptance evidence](ACCEPTANCE.md) and
the raw reports. Hybrid results there are historical; the mode was removed at the
user's request after measurements showed it reduced optimized GPU throughput.
See [the optimization report](GPU-OPTIMIZATION-REPORT.md) for current measurements,
exact source/binary identity, memory, timing and qualification status. Compare
against 1miner using `scripts/compare_gpu.py`: same EOA work, alternating order,
eight-second warmup, three measured twenty-second runs, thirty-second cooling
before every process and one complete initial discarded pass.
