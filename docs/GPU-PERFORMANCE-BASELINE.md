# Same-hardware EOA GPU baseline

References to `reports/` below identify audit evidence distributed separately.
Raw reports are excluded from release and source ZIPs; see the
[packaging policy](BUILD.md#build-reproducibility-and-packaging).

Measured 2026-10-14/15 UTC on Windows 11 Home 10.0.26100, AMD Ryzen 7 5800X,
NVIDIA GeForce RTX 4060 8 GB, driver 595.79, OpenCL 3.0 CUDA / OpenCL C 1.2.
The active Windows power plan was High performance. No power or clock setting was
changed. No competing benchmark, search or build ran during the controlled sweep.
Normal desktop rendering remained present and its utilization is in the telemetry.

## Provenance

- Vanity Pro: unchanged v0.2.0 release CLI, SHA-256
  `77553c884bfbad60e6922e932be428884834a1bcffe91f3c5056e4b99d01d9b2`.
  The checkout had only its initial Git commit and untracked implementation files,
  so the source hashes in `reports/v0.3-source-baseline.json` and the preserved
  source archive identify this build more usefully than its Git HEAD.
- 1miner: unmodified revision `d698053e85a152c1749e7cb55c859d0d5fa9eac7`,
  package 0.2.1, SHA-256
  `62b064edaa546796d395a7e560ab5b96a20a9cf1c96a027c8142f29649884c2d`.
- Rust 1.99.0 MSVC x64; locked release builds. Vanity uses thin LTO, one codegen
  unit and static CRT; 1miner uses its upstream full-LTO release profile and
  inherits this workspace's static-CRT target setting. OpenCL is dynamically loaded.
- Both hardware self-tests passed before comparison; see the complete
  `reports/v0.3-baseline-self-test.log` and `reports/v0.3-1miner-self-test.log`.

```powershell
$env:CARGO_HOME = Join-Path (Get-Location) '.tools/cargo'
$env:RUSTUP_HOME = Join-Path (Get-Location) '.tools/rustup'
& .tools/cargo/bin/cargo.exe build --manifest-path .tools/1miner/Cargo.toml --release --locked
python scripts/compare_gpu.py --vanity artifacts/v3-baseline/vanity-v0.2.0.exe --reference .tools/1miner/target/release/1miner.exe --reference-source .tools/1miner --output docs/reports/v0.3-baseline-comparison
```

## Equivalent workload and timing

Both engines receive the standard secp256k1 generator public point and match
exactly 40 zero hex digits in an ordinary Ethereum EOA address. Every trial
therefore requires public curve operations and Ethereum Keccak-256; this is not
CREATE2/CREATE3 salt hashing. No secret or wallet is used. The exact offsets differ:
Vanity enumerates consecutive offsets and 1miner uses its public offset walk.

Each process cools for 30 seconds, warms for 8 seconds and measures for 20 seconds.
One whole initial pass is discarded. Three measured passes alternate order:
1miner/Vanity, Vanity/1miner, 1miner/Vanity. Vanity uses 32,768 candidates per batch
and includes host preparation, transfers and its existing hit/endpoint checks.
1miner uses its validated defaults: 255 inversion width, 16,384 parallel inverse
batches, local size 128, tuned Keccak, exact mask and independent hit verification.
Compiled cache is disabled for both. The raw report retains every exact command.

1miner measures after its warmup on its own process-wide clock, whereas Vanity's
warmup begins after initialization/self-test. Actual reported measurement windows
are retained. Both exceeded the initialization transient and measured approximately
20 seconds of stable work. Telemetry was sampled once per second; process wall
observations have up to roughly 1.1 seconds of polling uncertainty and must not be
used as precise isolated initialization times.

## Results

Million genuine EOA candidates per second:

| Engine | Run 1 | Run 2 | Run 3 | Minimum | Maximum | Median | Average |
|---|---:|---:|---:|---:|---:|---:|---:|
| Vanity Pro v0.2.0 | 2.3510 | 2.3301 | 2.3168 | 2.3168 | 2.3510 | 2.3301 | 2.3327 |
| 1miner EOA/OpenCL | 377.733 | 378.946 | 378.904 | 377.733 | 378.946 | 378.904 | 378.5277 |

The same-hardware median ratio is **162.61x**. This controlled v0.2.0 reproduction
is about 8% below the earlier 2.535 M/s short benchmark; the original data remains
unchanged. The measured repeated ranges are narrow enough to establish the gap.

Reference runs started at 44–48 C and finished at 57–59 C, with sustained P0
boost clocks near 2,775–2,790 MHz. Vanity runs started at 45–49 C and finished at
45–48 C; its intermittent workload stayed mostly at lower P5 clocks. This difference
is a consequence of how each pipeline feeds the device, not a changed power policy.
Power draw is unavailable through this device's nvidia-smi telemetry; its 115 W
power limit is not a measurement of consumption.

Raw evidence: [comparison and per-process logs](reports/v0.3-baseline-comparison/comparison.json).
The 1miner summary rounds MH/s and elapsed seconds for display; its integer completed
counts are retained as well. The reference queues work one round ahead and drains
the queue before exit; steady-state differences cancel that constant lead. Vanity
must preserve its stricter authoritative interval-completion accounting in the rewrite.

## Startup and first valid result

`scripts/gpu_latency.py` ran separate five-leading-zero EOA searches, with a
30-second cooldown between contenders and 10 ms observation polling. The known
public test input is never a production wallet. The independent eth-keys 0.7.0
implementation reconstructed and checked every returned test address.

| Metric | Vanity v0.2.0 | 1miner |
|---|---:|---:|
| Process launch to first valid result | 0.340 s | 1.889 s |
| Search runtime, including scheduling/checkpoints | 0.0956 s | upstream run limited to 5 s |
| Independently verified returned hits | 1 | 1,008 |

This is one latency observation, not a statistical speed ranking: the offset
walks differ and first-match luck matters. Vanity's startup remainder was about
0.245 seconds, including process/CLI startup, compilation, self-test and initial
session loading. The dedicated host profiler reports compilation/initialization
and self-test separately. 1miner's large public-point initialization makes its
first result slower despite its much higher sustained throughput.

Evidence: [latency report](reports/v0.3-baseline-latency.json). Full local logs
remain in `.tools/v3-baseline-latency2/`; they contain public test offsets only.

Steady-state worker throughput excludes initialization and checkpoint I/O.
Production search throughput includes scheduling and durable checkpoint work;
the optimization report profiles that separately. Final qualification will repeat
the same controlled comparison against the optimized production engine.
