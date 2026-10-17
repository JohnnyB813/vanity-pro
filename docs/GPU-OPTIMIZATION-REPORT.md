# GPU optimization engineering record (v0.3.0)

References to `reports/` below identify audit evidence distributed separately.
Raw reports are excluded from release and source ZIPs; see the
[packaging policy](BUILD.md#build-reproducibility-and-packaging).

Status: runtime qualification complete for the tested Windows RTX 4060 and
Windows/Linux CPU configurations, under the user's updated efficiency scope.
See `ACCEPTANCE-v0.3.md` for the requirement audit and explicit hardware limits.

## Preserved baseline

The unchanged v0.2.0 CLI and GUI were copied to `artifacts/v3-baseline/` before
implementation changes. The CLI SHA-256 is
`77553c884bfbad60e6922e932be428884834a1bcffe91f3c5056e4b99d01d9b2`;
the GUI SHA-256 is
`ee3c42dcdc46a7b98e555365d0f4fa76b0d4b941946c0cd53e8f90bd87ca62c7`.
The original source snapshot is `artifacts/v3-baseline/source-v0.2.0.zip`;
its per-file hashes are recorded in `reports/v0.3-source-baseline.json`.
The original v0.1/v0.2 performance reports are retained unchanged.

The unmodified reference is 1miner revision
`d698053e85a152c1749e7cb55c859d0d5fa9eac7` (0.2.1), built with locked
dependencies and the release profile using the same Windows Rust toolchain.
Both reference and Vanity Pro hardware self-tests passed before timing.
Their complete outputs are in `reports/v0.3-1miner-self-test.log` and
`reports/v0.3-baseline-self-test.log`.

## Measurement discipline

`scripts/compare_gpu.py` runs one implementation at a time, alternates execution
order, cools down before each process, discards a whole initial pass, and retains
at least three subsequent repetitions. Public inputs are the generator point and
an exact 40-zero-digit EOA address mask. Both engines must perform the complete
elliptic-curve and Ethereum Keccak computation. No wallet or secret is created.

The machine-readable comparison retains commands, binary hashes, reference Git
revision and dirty status, actual candidate counts, measurement windows, process
wall times, temperatures, clocks and utilization. Power telemetry on this device
currently reports N/A, so candidates per joule will not be inferred from its
configured power limit.

## Profiling instrumentation

The first implementation change adds high-resolution host timers, OpenCL event
timers and `vanity profile-gpu`. The production kernel itself is unchanged at
this stage. Worker diagnostics separate CPU preparation, allocation, transfer
wall/device times, production kernel time, dispatch waiting, result verification,
and the separate batch endpoint checks. Event intervals overlap some host wall
intervals; adding them together would double-count work.

Explicit stage probes reuse the original arithmetic and hashing functions and
write public intermediate outputs. Every resulting point, hash and matching
decision is independently compared with the CPU reference. Separate global
intermediate buffers add traffic that the fused production kernel does not have:
isolated stage timings are diagnostic evidence, not an additive decomposition
of its runtime and not final candidate-throughput results.

Search output also records checkpoint-write time and coordinator active/wait
time. The coordinator profile's active time includes validation, scheduling,
checkpoint I/O and public progress reporting. Startup compilation and hardware
self-test times remain separate from completed-candidate throughput.

Portable OpenCL exposes kernel work-group limits, private-memory bytes and
local-memory bytes, but not a reliable NVIDIA register count or achieved
occupancy. Private-memory reporting alone does not prove whether a kernel spills.
Unavailable vendor profiler metrics will be identified rather than invented.

## 2026-10-15: Gate A measurements and decisions

The controlled baseline is complete: [same-hardware report](GPU-PERFORMANCE-BASELINE.md).
Vanity's median was 2.330 M/s and the unmodified 1miner median was 378.904 M/s,
a 162.61x gap. The original engine passed hardware equivalence and independent
external verification before redesign.

The instrumented original kernel ran 300 production batches of 32,768 candidates
after two seconds of warmup. Every diagnostic stage output was CPU-checked.
The short profiling interval is not a replacement for the controlled sweep.
Raw evidence: `reports/v0.3-original-profile.json` and
`reports/v0.3-original-search-profile.json`; the exact instrumented executable and
source snapshot are preserved under `artifacts/v3-profile/`.

| Original worker stage | Wall seconds across 300 batches | Share of 3.352 s |
|---|---:|---:|
| CPU public starting-point preparation and configuration | 1.342 | 40.0% |
| Separate endpoint checks, including two extra GPU evaluations | 0.994 | 29.7% |
| Production dispatch and host waiting | 0.839 | 25.0% |
| Upload wall time | 0.104 | 3.1% |
| Download wall time | 0.0208 | 0.6% |
| OpenCL buffer allocation | 0.000994 | 0.03% |

Inside dispatch waiting, the production kernel consumed 0.524 s (15.6% of worker
wall time); endpoint kernels consumed another 0.204 s. Device-event gaps between
evaluations totaled 2.619 s, about 78% of worker wall time. These overlapping
event measurements are not additional wall-time rows. Reported private memory
was 2,144 bytes/work item; the kernel's reported maximum group size was 256 and
preferred multiple was 32. Occupancy/register/spill counts were not exposed.

Isolated 32,768-point probe median GPU times were:

| Probe | Median ms | Interpretation |
|---|---:|---|
| Public state loading | 0.0113 | Small relative to arithmetic |
| Jacobian generator additions | 0.5222 | Significant arithmetic cost |
| 16-way inversion | 0.9093 | Largest isolated GPU stage |
| Affine conversion | 0.2038 | Additional multiplications |
| Full Ethereum Keccak | 0.0502 | Small after arithmetic |
| Exact matching | 0.0051 | Negligible relative to arithmetic |

The probes force global intermediate output, so these numbers rank the isolated
costs but cannot be summed to recreate the fused production kernel's time.

An original-engine 10-second production search plus forced-interruption/replay
validation completed 20,021,248 candidates in 10.066 s of accumulated search time,
about 1.989 M/s. It recorded 1,240 checkpoint writes costing 2.474 s, or about
24.6% of the current search wall interval. Other coordinator active time was
about 0.038 s; waiting for worker events took 7.527 s. Coverage and unfinished-work
replay were checked from durable checkpoint intervals.

Measured priority order is therefore:

1. Eliminate repeated CPU point preparation through persistent public GPU state.
2. Return actual boundary points from the production kernel and independently
   verify them on the CPU, removing redundant diagnostic launches without removing
   either boundary check or any discovered-hit verification.
3. Reduce small-dispatch host waiting and amortize durable checkpoint writes over
   larger bounded intervals; the pending-before-send protocol remains mandatory.
4. Replace the expensive inversion/Jacobian arithmetic after independently measuring
   the orchestration change; inversion width and arithmetic dominate GPU work.
5. Measure tuned Keccak once curve arithmetic is efficient.

Reusable buffers remain worthwhile architecture, but allocation is too small to
explain the current gap. Keccak/matching and PCIe transfer bandwidth are also not
the current dominant limitations. The next changes retain all CPU verification,
offset accounting and recovery rules rather than reducing checks for a score.

## 2026-10-15: Gate B host/device changes

Actual first/last points now come back in the production dispatch and are checked
against libsecp256k1. Both endpoint checks and every reported match check remain
mandatory. Removing the two redundant diagnostic dispatches gave short-run rates
3.982, 3.470 and 3.226 M/s (median 3.470; notable downward drift means the exact
percentage is provisional). Evidence: `reports/v0.3-returned-endpoints.json`.

Reusable buffers and persistent public Jacobian lane states then gave 10.295,
10.272 and 10.243 M/s (median 10.272) at the same 32,768-candidate batch size.
This is 4.41x the controlled original median; this shorter three-run experiment
is an implementation comparison, not the final controlled reference sweep.
Two buffer allocations served 5,635 batches, with 5,634 public-state reuses.
Host preparation fell to 0.0438 s across 18.0 s of warmup/measured worker time;
uploads cost 0.00094 s. Production kernels cost 9.028 s; host dispatch waiting
cost 17.149 s (including kernel time), exposing the existing 1 ms polling delay.
Scratch/device buffers used 379,154 bytes; kernel-reported private storage rose
from 2,144 to 2,464 bytes/work item. Evidence: `reports/v0.3-persistent-state.json`.

State is reused only for the exact same public key, batch geometry and next
contiguous offset. Any gap, tail, changed key or recreated worker initializes from
the authoritative interval instead. A fixed public jump advances each lane to its
correct position in the next interval. No private scalar enters this state.

Startup validation now exercises actual production transitions, gaps, tails,
changed public keys, infinity and doubling, with every matching decision checked
against the CPU. All original 28 automated tests plus the new production-endpoint
corruption test passed (`reports/v0.3-phase3-tests.log`). A forced-kill/replay and
30-second production soak validated complete interval coverage and 3,437 state
reuses (`reports/v0.3-persistent-recovery.json`). That small-batch search spent
15.747/30.045 s in 6,937 durable checkpoint writes, now its dominant overhead.

Increasing the bounded batch amortizes those unchanged durability checks and
keeps the GPU at useful boost clocks. Three-run median results with unchanged
16-point arithmetic were:

| Batch candidates | Median M/s | Against original 2.330 M/s |
|---|---:|---:|
| 32,768 | 10.272 | 4.41x |
| 131,072 | 38.897 | 16.69x |
| 524,288 | 54.942 | 23.58x |
| 1,048,576 | 56.993 | 24.46x |

Each larger-batch run used an 8-second cooldown, 3-second warmup and three
5-second measurement windows, sequentially, with no concurrent build/test load.
The full commands/hardware and actual counts are in the corresponding
`reports/v0.3-persistent-batch-*.json` files. All still derive real curve points,
full Ethereum Keccak addresses and matching decisions; kernel arithmetic has
not yet been replaced. This exceeds the initial order-of-magnitude target, while
the same-hardware reference remains 378.904 M/s and substantial work remains.

Decision: keep the orchestration changes. The next phase exposes inversion widths,
work-group sizes and polling parameters for correctness-gated measurements before
replacing the original arithmetic. The durable pending-before-send protocol and
encrypted wallet/private-key modules are unchanged.

## 2026-10-15: Inversion and launch-parameter experiments

`--inversion-width`, `--work-group-size` and `--gpu-poll-microseconds` now configure
the shared OpenCL implementation. Compiled cache identities include the actual
source and build options; explicit invalid/resource-failing settings are rejected.
Every configuration passes its own field/point/address/production-transition tests
before benchmark work. Manual widths remain available for other vendors.

The batch size 1,044,480 is divisible by every required width, avoiding a misleading
255-wide result that would otherwise reinitialize state because of a partial lane.
All eight widths ran successfully on the RTX 4060. Median M/s and kernel-reported
private memory/work item:

| Inversion width | M/s | Private bytes |
|---|---:|---:|
| 16 | 57.844 | 2,464 |
| 32 | 76.375 | 4,512 |
| 64 | 82.945 | 8,608 |
| 128 | 84.472 | 16,800 |
| 255 | 75.713 | 33,056 |
| 256 | 75.139 | 33,184 |
| 512 | 41.254 | 65,952 |
| 1024 | 21.577 | 131,488 |

The large private arrays strongly correlate with the fall at wider settings;
portable OpenCL does not establish a measured spill count. Width 128 is the best
tested default-group split for this original Jacobian arithmetic; larger inversion
widths are not automatically better. See `reports/v0.3-inversion-width-sweep/`.

At width 128, explicit work groups 32/64/128/256 gave 105.256/103.955/95.630/88.130
M/s. At width 64 they gave 87.195/87.719/87.178/86.096 M/s. Groups 32 and 64 are
close; the driver's default was less effective for width 128. Each setting passed
the real configured startup checks. See `reports/v0.3-work-group-sweep/`.

For width 128/group 32, status polling with yield/no sleep, 50 us, 250 us and
1,000 us sleeps gave 113.753, 110.328, 110.187 and 104.728 M/s respectively. All
retain command-error and 60-second timeout checking. The yield loop consumes more
host CPU; the shorter sleeps lose about 3%, and the prior 1 ms sleep loses about
8%. These are candidate configurations for device tuning, not a universal preset.
See `reports/v0.3-poll-*/`.

## 2026-10-15: Independent field qualification and experimental sparse arithmetic

Added direct GPU addition/subtraction/multiplication/inversion comparison against
512 independent Python arbitrary-precision vectors (256 boundary combinations and
256 randomized public pairs). Both original and experimental field variants pass
all 2,048 operations per variant, in addition to their point/address tests.
Evidence: `reports/v0.3-field-qualification.log`; reproduction:

```powershell
cargo test --locked --release --test gpu -- --ignored --nocapture
```

The experimental sparse-multiplication/binary-inverse import initially failed the
direct inverse(p-1) vector even though its ordinary point tests passed. The binary
inverse's coefficient must be reduced before final negation; otherwise a rare
noncanonical value wraps modulo 2^256. This was corrected and the complete suite
rerun successfully. Sparse-fold carry preservation and canonical multiplication
reduction are also explicit local fixes. The original curve exceptional-case
handling is retained. Source/license details are in `KERNEL-PROVENANCE.md`.

Eight independent field known-answer cases, including that boundary, now run in
every production GPU startup self-test using the same compiled arithmetic as the
search. Experimental field code remains opt-in until its performance and complete
qualification justify promotion. No private-key code was imported or changed.

Decision: retain portable arithmetic and the manual tuning alternatives; measure
the experimental field implementation separately before selecting it. Specialized
curve recurrence, compact results, tuned Keccak, automatic settings/cache,
extended qualification and v0.3.0 releases are still outstanding.

## 2026-10-15: Contiguous affine and slope-recurrence prototypes

Both new pipelines passed their configured hardware startup tests, including
independent comparison of every diagnostic point, full address, matching decision,
infinity count and production endpoint. Tests cover sequential/replayed/gapped
starts, changed public keys, full and partial inversion groups, multiple rows,
doubling, infinity, randomized public points and the scalar-order boundary.
They remain experimental until complete production qualification and integration.

The parallel mapping is `offset = interval.start + row * lanes + lane`. Each lane
adds a fixed public `H = lanes * G`, so complete rows enumerate a contiguous
interval rather than the widely spaced random walks used by some reference miners.
The affine variant stores X/Y and uses complete fixed-point addition. The slope
variant stores `delta = X-Hx` and the preceding slope, computes the next slope
using `-2Hy/delta - previous_slope`, and derives the next point with two field
multiplications. Explicit H/-H/infinity cases preserve the exceptional transitions.

GPU initialization derives lane points from one CPU public base and a 22-point
public powers-of-G table. It is chunked into bounded enqueues. Persistent arrays
survive contiguous intervals; any gap, tail, changed key or recreated worker
reconstructs the public state from the assigned canonical offset. No private key,
entropy source or offset-accounting authority moved onto the device.

Each lane has a fixed first-match slot. An atomic minimum selects the earliest
eligible offset across those bounded slots, and an in-order gather returns exactly
166 bytes: selected index/address, status/counters and both actual endpoint points.
There is no append queue to overflow. Later matches in a lane cannot beat that
lane's earlier match for the existing single-wallet result contract. Every selected
result and both endpoints are still independently checked on the CPU before any
interval is committed. Corrupt slot/index/status/counter data is rejected.

Initial two-second smoke measurements at 1,044,480 candidates, width 128, group 32,
fast field arithmetic and yield polling were **283.806 M/s affine** and
**304.111 M/s slope recurrence**. These short smoke runs are not the final controlled
comparison and do not establish release performance. Evidence:
`reports/v0.3-affine-smoke.json` and `reports/v0.3-recurrence-smoke.json`.
The recurrence smoke completed 897,208,320 actual address derivations across its
warmup and measurement worker interval; 858 of 859 batches reused public state.
Its longest profiled dispatch was 5.20 ms. Ordinary output transfers stayed 166 B.

The recurrence smoke's measured GPU times were 1.302 s inversion, 1.494 s combined
curve/hash/matching, 0.0432 s initialization and 0.0456 s reset/gather, across
2.971 s of worker time. That identifies inversion and hashing/curve computation
as the remaining material costs. A full width sweep for private versus global
prefix-product storage is running before selecting the strategy. The affine
prototype remains an independent candidate-generation alternative.

## 2026-10-15: Recurrence inversion and prefix-storage sweep

The completed sweeps used 1,044,480 candidates per interval, up to 1,048,576
lanes, group size 32, fast field arithmetic, original Keccak and yield polling.
Each configuration passed its hardware self-test before two seconds of warmup
and three three-second measurements, with an eight-second cooldown between
configurations. These tuning measurements are shorter than the final comparison.

| Inversion width | Private prefix median M/s | Global prefix median M/s |
|---|---:|---:|
| 16 | 250.292 | 250.903 |
| 32 | 305.005 | 290.845 |
| 64 | 306.279 | 308.094 |
| 128 | 312.816 | 292.624 |
| 255 | 283.850 | 265.424 |
| 256 | 280.926 | 264.305 |
| 512 | 231.056 | 221.170 |
| 1024 | 155.077 | 147.624 |

Private prefix storage at width 128 was best in this sweep. Its 312.816 M/s
median is 2.27 times the earlier 137.906 M/s fast-field Jacobian result, and
134.25 times the original 2.330 M/s controlled baseline. Width 1024 remains
correct but substantially slower. Global storage did not improve the best
configuration. The portable OpenCL resource counters report private storage,
not an authoritative register count or spill measurement; no occupancy claim is
inferred from them. Decision: retain all alternatives for device tuning, with
private width 128 as the current RTX 4060 starting point.

Raw timing, commands, memory and kernel profiles are in
`reports/v0.3-recurrence-private-sweep/sweep.json` and
`reports/v0.3-recurrence-global-sweep/sweep.json`.

## 2026-10-15: Hash and larger-geometry development smoke

The full tuned Keccak permutation and a 4,177,920-candidate interval with up to
4,194,304 lanes passed the configured hardware self-tests. A one-second warmup
and single two-second measurement reached **347.154 M/s**. This combines hash
and geometry changes and must not be interpreted as the isolated Keccak benefit
or final sustained release performance. The interval includes host waiting,
transfers and independent CPU endpoint/match checks; search checkpoint I/O and
startup are outside the measurement window.

The run used 651,757,882 device-buffer bytes and returned 166 bytes per interval.
The longest profiled dispatch was 7.40 ms. Across warmup and measurement, GPU
inversion consumed 1.115 s, curve/hash/matching 1.575 s, initialization 0.180 s,
and reset/gather 0.0398 s. CPU verification consumed 0.0110 s; device queue gaps
totaled 0.103 s. These overlap with host wait and must not be summed twice.
Evidence: `reports/v0.3-tuned-keccak-smoke.json`.

The portable, fast-field and fast-field/wide-multiplication configurations also
passed all 512 independent field vector cases on the RTX 4060, recorded in
`reports/v0.3-field-wide-qualification.log`. Wide multiplication remains a manual
alternative pending its complete candidate-throughput comparison.

## 2026-10-15: Repeated same-hardware development comparison

The comparison of this exact manual development configuration against the
preserved unmodified 1miner executable completed successfully. Both use the same
RTX 4060, driver, Windows power plan, public generator point and 40-zero Ethereum
EOA target as the original baseline. Each process cools for 30 seconds, warms for
eight seconds and measures for 20 seconds. The first complete pass is discarded,
then three passes alternate execution order. No competing GPU workload or build
runs during the comparison. Normal desktop rendering and the lightweight
once-per-second telemetry observer remain present for both contenders.

Million genuine EOA candidate addresses per second:

| Engine | Run 1 | Run 2 | Run 3 | Minimum | Maximum | Median | Average |
|---|---:|---:|---:|---:|---:|---:|---:|
| Vanity Pro development | 343.279 | 343.604 | 342.142 | 342.142 | 343.604 | 343.279 | 343.008 |
| 1miner EOA/OpenCL | 378.225 | 377.312 | 377.763 | 377.312 | 378.225 | 377.763 | 377.767 |

Vanity reaches **90.87% of the reference throughput**, or **9.13% less**.
Conversely, 1miner is 1.1005 times faster. Vanity's development median is
**147.32 times the original 2.330 M/s controlled baseline**. The measured range
is less than 0.5% of Vanity's median, supporting a stable result over these
windows. This does not replace extended stress testing or release qualification.
The earlier 347.154 M/s two-second smoke is superseded by this sustained median.

This configuration uses slope recurrence, fast 32-bit field arithmetic, private
prefix products, inversion width 128, work-group size 32, 50 microsecond polling,
up to 4,194,304 lanes, 4,177,920 candidates per interval and full tuned Keccak.
It is explicitly selected with manual CLI flags; the portable preset and eventual
validated tuning-cache selection must be qualified separately. The CLI still
reports package version 0.2.0 during development, so identify the actual binary
and assembled-kernel digests in the raw report rather than treating these as
unchanged release results.

At run 2, 9,563,258,880 addresses were derived across warmup and measurement.
Public state was reused for 2,288 of 2,289 intervals. The profile recorded
15.444 s curve/hash/matching, 10.956 s inversion, 0.184 s initialization,
0.392 s reset/gather and 1.026 s queue gaps, within 27.999 s worker time.
CPU verification consumed 0.110 s. Buffer use was 651,757,882 bytes, ordinary
result transfers were 166 bytes, and the longest dispatch was 8.37 ms.
These figures support further arithmetic/hash and launch-layout experiments;
CPU verification is too small to explain the remaining 9.13% gap by itself.

The benchmark includes host orchestration, transfers and CPU result/endpoint
checks. Initialization/self-tests and durable search checkpoint I/O are outside
the timing window. It therefore measures sustained candidate throughput, not
complete wallet-export time. Power draw remains unavailable; the 115 W limit
must not be used as consumption or candidates-per-joule evidence.

Raw commands, integer candidate counts, exact hashes, temperatures/clocks,
per-process logs and all four passes are in
`reports/v0.3-tuned-development-comparison/comparison.json`.

## 2026-10-15: Isolated hash/multiply experiments and interleaved inversion

Four matched 4,177,920-candidate experiments used width 128, group 32, private
prefix storage, recurrence and fast field arithmetic. Each cooled for 15 seconds,
warmed for two seconds and measured three five-second windows:

| Hash / multiplication | Median M/s | GPU seconds, including warmup | Worker seconds | Device bytes |
|---|---:|---:|---:|---:|
| Plain / 8x32 | 343.940 | 16.465 | 17.014 | 651,757,882 |
| Tuned / 8x32 | 344.631 | 16.369 | 17.022 | 651,757,882 |
| Plain / 4x64 multiply | 288.654 | 16.637 | 17.041 | 651,757,882 |
| Tuned / 4x64 multiply | 288.158 | 16.650 | 17.038 | 651,757,882 |

The tuned hash changed whole-pipeline throughput by about 0.2%, too small here to
claim a material independent benefit. Wide multiplication lost about 16% and
remains an optional alternative rather than the RTX 4060 starting point. All
configurations passed their startup checks. Commands/profiles are retained in
`reports/v0.3-isolated-4m-{plain,tuned,wide-plain,wide-tuned}/sweep.json`.

An interleaved inversion group indexes `group + i * ceil(lanes/BLOCK)` instead of
`group * BLOCK + i`, improving neighboring work-item memory access while retaining
the same independent inverses. The explicit tuner evaluated 33 correctness-checked
configurations. At otherwise matched one-million-lane geometry, interleaving
improved 304.013 to 345.051 M/s; global prefix storage did not improve that result.
Larger geometry, width and group refinement selected recurrence, fast 32-bit
arithmetic, private interleaved prefix products, width 255, group 64, 4,194,304
lanes, tuned Keccak and yield polling. The final three two-second windows measured
387.922/389.799/387.883 M/s, median **387.922 M/s**. Synchronous per-kernel waiting
measured 386.449 M/s during tuning, supporting the asynchronous graph choice.

The selected configuration was saved as private nonsecret JSON, then loaded by
the ordinary automatic benchmark without manual kernel flags. Three ten-second
windows measured **388.289/389.285/387.984 M/s** with `tuning_origin=validated cache`.
The exact RTX 4060 now uses this measured configuration as its startup-tested
preset; other devices retain the portable preset and explicit tuning. Subsequent
host/kernel edits invalidate the earlier tuning record as designed. These longer
automatic runs do not substitute for a new alternating reference comparison.
Evidence: `reports/v0.3-autotune.json` and
`reports/v0.3-automatic-cache-benchmark.json`.

The current expanded GPU qualification covers all inversion widths, both curve
variants, private/global storage, interleaving, full and partial prefix arrays,
large/random offsets, dense matches and range boundaries. A bounded diagnostic
compares every point/address/matching decision with libsecp256k1. Production-range
tests exercise contiguous reuse, cancellation and fresh-worker reconstruction.
See `reports/v0.3-expanded-gpu-qualification.log`; later pipeline edits require
their own rerun rather than relying on this historical pass.

## 2026-10-15: Durable search profiling exposed application bottlenecks

The first full search attempt caught a stale one-million-candidate pending-range
guard that isolated worker benchmarks did not exercise. Checkpoint validation and
allocation now use the shared 16,777,216 limit. A new test rejects oversized
allocation before mutation, persists a partially completed maximum interval and
replays its remainder without a gap. All 32 then-current Windows tests passed.

Fresh optimized GPU and hybrid searches each exported an encrypted throwaway
wallet. Independent eth-keyfile/eth-keys verification checked both original public
keys, `(d0+k) mod n`, full addresses/patterns and wrong-password rejection. Both
hybrid CPU workers and its recurrence GPU performed real work. Evidence:
`reports/v0.3-independent-exports.json`; fixtures are excluded from distributions.
The Linux CLI built and passed CPU known answers; all 29 then-current Linux tests
passed in Ubuntu glibc userspace on WSL2 using private temporary RAM storage.
The fresh full-lock RustSec audit found zero vulnerabilities and zero warnings
across 429 entries. These checks must be repeated where later changes affect them.

Thirty-second real search/recovery trials, including pending-work force-kill and
exact CPU replay, measured:

| Mode / maximum interval | End-to-end M/s | GPU worker M/s | Checkpoint seconds | Search seconds |
|---|---:|---:|---:|---:|
| GPU / 4,194,304 | 270.847 | 371.723 | 7.952 | 30.045 |
| GPU / 16,777,216 | 295.891 | 372.384 | 6.077 | 30.056 |
| Hybrid / 4,194,304, four CPU workers | 22.298 | see raw profile | 7.008 | 30.135 |

Every coverage sample partitioned the authoritative frontier, final exact counts
reconciled, and independent CPU endpoint verification ran throughout each trial.
Hybrid rebuilt GPU state in 152 of 153 GPU intervals because CPU assignments
created gaps. This is a real application bottleneck that candidate-only numbers
hide. Raw evidence is in `reports/v0.3-recovery-*-qualified-trial/` and
`reports/v0.3-recovery-hybrid-before-jump/`. These short trials do not replace the
required extended stress qualification.

The intervening implementation combined a completion and its following allocation
in one atomic checkpoint. The user subsequently removed exact crash-recovery
requirements to prioritize efficiency; the current policy is recorded below.
Public GPU points can also move across a range gap by adding the public difference
times G, then normalizing and reseeding slope state. This computes no private
scalar and reports only the assigned interval as completed. The full hardware
matrix passed after this change (three tests, 403.61 seconds), including every
point/address at all inversion widths and both curve variants. An additional
injected cached-flag corruption test passed and confirms transport cannot hide
corruption. Forward/backward and order-identity transitions are also checked.

## 2026-10-15: Efficiency priority and in-memory search progress

The user's scope update supersedes per-dispatch durability and exact crash-recovery
qualification. The coordinator now keeps canonical disjoint assignments and
verified completions in memory. Progress saves on normal pause/stop; verified
matches and cryptographic faults save immediately. There is no periodic progress
I/O. A process crash can repeat work since the last explicit save. Encrypted seed
storage, CPU verification and offset accounting remain in place.

The first 30-second real GPU search reached **378.198 M/s**, including search-loop
orchestration, versus the earlier 270.847 M/s trial with frequent checkpoints
(39.6% improvement). Its 2,708 production batches completed 11,357,995,534 genuine
candidate derivations and performed 5,416 independent CPU endpoint checks.
The single final progress save took 2.556 ms; coordinator active time was 0.117 s
out of 30.034 s. GPU memory peaked at 654,313,786 bytes, and the longest dispatch
was 8.84 ms. All 33 regular Windows tests passed with `PROPTEST_CASES=10000`,
including an injected worker that asserts dispatch performs no progress I/O.

This short measurement is preliminary; subsequent entries will record hybrid,
extended-load and controlled reference measurements. Evidence:
`reports/v0.3-efficiency-gpu-trial/stress-report.json` and
`reports/v0.3-efficiency-regression.log`.

Matched 30-second follow-up real searches with four and fifteen CPU workers
measured 237.403 M/s and 127.059 M/s respectively. Gap transport prevented full GPU
reinitialization but still cost 10.898 s across 462 shifts (four CPU workers) and
18.627 s across 790 shifts (fifteen). This explains why combining CPU work with
the much faster GPU reduces total useful throughput. Each run retained exact
coverage, verified every GPU interval's actual endpoints and saved once at stop.
Raw evidence: `reports/v0.3-efficiency-hybrid{4,15}-trial/stress-report.json`.

The user subsequently requested removal of Hybrid. The current GUI and CLI offer
Automatic, CPU and OpenCL only. Automatic chooses validated GPUs with CPU fallback
if none are available; it does not add CPU workers alongside GPUs. Legacy saved
Hybrid preferences and session metadata deserialize as Automatic, preserving
existing session keys and progress. Earlier Hybrid data remains historical
evidence, not a supported current execution mode.

The final five-minute Automatic GPU-only search completed **114,890,375,168**
candidates in 300.033 seconds: **382.926 M/s**. Including the final save, wall time
was 300.106 seconds. All 27,392 intervals reconciled with canonical coverage;
54,784 independent CPU endpoint checks ran throughout. There were no backend
errors or observed hangs. One initial state was reused 27,391 times; device
memory peaked at 654,313,786 bytes and the longest dispatch was **9.05 ms**.
The single final save took 73 ms. Coordinator active time was 0.970 seconds,
GPU kernel time 294.810 seconds and CPU verification time 1.039 seconds.

After excluding ten seconds, sampled search windows ranged **381.335–385.315 M/s**
(median 383.128 M/s). Rates use each count's matching search-progress timestamp;
using the observer's polling time would add the GUI's 500-ms reporting
quantization. The original observer-based statistics remain separately in the raw
report for traceability. First/last quarter averages were 383.871/382.704 M/s,
about 0.3% apart. Evidence:
`reports/v0.3-automatic-efficiency-soak/stress-report.json`.

Current Windows validation passes 33 regular tests with `PROPTEST_CASES=10000`,
strict all-target clippy and actual GPU selection/CPU fallback checks. Linux
passes 30 tests and strict all-target clippy after the same scheduler/mode changes.
A new optimized GPU wallet and its native Windows save-dialog export both passed
independent eth-keyfile/eth-keys verification. The actual v0.3 GUI stayed responsive
while searching on its single GPU worker, paused with a 290-ms action/capture
round trip, resumed the same encrypted seed and saved before closing. Native
measurements are functional observations, not controlled benchmark timings.
Evidence: `reports/v0.3-gpu-cpu-{regression,clippy,hardware-startup}.log`,
`reports/v0.3-linux-tests.log`, `reports/v0.3-final-linux-clippy.log`,
`reports/v0.3-final-independent-export.json`,
`reports/v0.3-native-export-verification.json` and
`reports/v0.3-native-gui-qualification.json`.

## Final controlled comparison and startup

The final release CLI uses automatic GPU selection with the tested RTX 4060
preset. The unmodified 1miner revision/binary remains the preserved reference.
Both run genuine EOA point addition and complete Ethereum Keccak against the
same public generator input and 40-zero-digit mask. Runs alternate order with
eight seconds of warmup, twenty seconds of measurement and thirty seconds of
cooling before every process. One complete initial pass is discarded, leaving
three measured runs per implementation. No competing build or search ran.

| Engine | Minimum M/s | Maximum M/s | Median M/s | Average M/s |
|---|---:|---:|---:|---:|
| Vanity Pro v0.3 automatic GPU | 387.763 | 388.123 | **388.053** | 387.980 |
| Unmodified 1miner EOA/OpenCL | 360.468 | 361.806 | **361.545** | 361.273 |

Vanity Pro was about **7.33% faster in this paired experiment**, and about
**166.5 times** its preserved 2.330 M/s controlled baseline. The reference's
earlier medians were 377–379 M/s, so these are observed results under the recorded
conditions, not a universal ranking. Commands, exact integer counts, actual time
windows, temperatures/clocks, source revision and binary hashes are retained in
`reports/v0.3-final-comparison/comparison.json`. The tested CLI SHA-256 is
`258317ae3bccd5b57cd5285ebd36fc015d2b8fe4d635220f4fa69d632bc8411e`.
The earlier five-minute soak used the same runtime source compiled as CLI
`2ebce353d97b2f9ffa4ddc66781326c16ef43df32efc8bb3447decadac4f4af4`;
the final comparison and distribution use the exact matching binary above.

A separate normal-startup five-zero public test returned a CPU-verified result
in **0.505 s**, using the default 4,194,304-candidate interval. Reported OpenCL
initialization was 0.088 s and mandatory cryptographic self-testing 0.103 s.
The reference's first independently verified result appeared in **1.889 s**;
all 990 reported hits were checked with eth-keys. These are single observations
with the installed driver's existing compilation cache, not cold-machine latency
guarantees or a predicted wallet-search deadline. Evidence:
`reports/v0.3-final-latency/latency.json`.

The final decision keeps persistent public state, fast 32-bit recurrence,
interleaved inversion and asynchronous submission. Wide multiplication and other
correct but slower variants remain optional. Per-dispatch checkpoints and Hybrid
were removed from the current requirements at the user's direction. Progress
still saves on normal pause/stop and verified matches/faults save immediately.

Windows GUI/CLI and Linux CLI packages are produced by `scripts/package_release.py`
with complete dependency/kernel notices and internal SHA256 inventories. ZIP
checksums, verification records and the final source snapshot live under
`artifacts/releases/`. No hosted release or CI execution is claimed.
