# Acceptance and validation record

References to `reports/` below identify audit evidence distributed separately.
Raw reports are excluded from release and source ZIPs; see the
[packaging policy](BUILD.md#build-reproducibility-and-packaging).

Validated locally on 2026-10-14 against `goal.md`. The implementation and available
hardware checks are complete; absent hardware is explicitly outside the validated
matrix, rather than represented as tested.

## Evidence

| Requirement | Evidence / result |
|---|---|
| Ethereum EOA derivation, Keccak and ERC-55 | Known key/address/hash vectors and checksummed-address vectors pass. GPU coordinates, hashes and match decisions agree with the independent CPU reference. |
| Secure secret generation/custody | OS RNG rejection sampling in KeyManager; no production seed input; public-only Compute interface; secret/password buffers erased where feasible; no plaintext export. |
| Independent encrypted wallet compatibility | Fresh CPU, GPU and hybrid `ab` wallets independently imported/decrypted by `eth-keyfile 0.8.1` and reconstructed by `eth-keys 0.7.0`. Seed public key, final scalar equation, complete address, prefix and wrong-password rejection all pass. See [report](reports/independent-wallet-verification.json). |
| CPU-only deployment | Native multithreading, processor/model/instruction discovery, configurable threads and portable library arithmetic. Linux binary/tests execute with no OpenCL loader installed. |
| OpenCL and hybrid | NVIDIA RTX 4060, driver 595.79: baseline/optimized startup equivalence, production buffers, complete-prefix and partial-lane tests, GPU-only and hybrid wallet lifecycle pass. |
| Global scalar/range correctness | Canonical 256-bit start/end offsets, exact large totals, scalar overflow/zero/infinity tests, checkpoint partitions, cancellation/replay, forced device failures and forged matches pass. |
| Related-wallet prevention | Reservation rejects a second valid matching candidate for the same maintained session; export retries retain the same candidate; recovery refuses reserved sessions. |
| Faults and corruption | Bad schema/pattern/key/offset/results, checkpoint corruption, wrong passwords, fake GPU progress/matches and ordinary device loss reject safely or retain unfinished work. Encrypted output never overwrites an existing wallet. |
| Sustained checkpoint recovery | Forced termination retained five pending intervals. CPU replay completed exactly 2,048 additional candidates. Five-minute hybrid soak processed **607,780,249 total candidates**, validated interval coverage, unchanged public job and no backend errors. See [stress report](reports/stress.json). |
| Windows atomic-write reliability | A forced-interruption test exposed a transient access-denied replacement. Atomic replacement now retries bounded sharing/access failures while retaining the old checkpoint; the complete soak then passed. Float round-trip parsing preserves checkpoint digests exactly. |
| Kernel cache trust | Existing shared/foreign directories rejected before import; cached file ownership/DACL checked on the open handle; symlinks and foreign write permissions rejected. Versioned protected cache compilation and actual binary reuse pass. Default remains embedded-source compilation. |
| Static and parser checks | Windows and Linux `cargo clippy --all-targets -- -D warnings` pass. Each platform passes **19 normal tests**. Four property/fuzz groups were run with `PROPTEST_CASES=10000`; hardware equivalence was explicitly run separately and passed. See [Windows](reports/windows-tests.txt) / [Linux](reports/linux-tests.txt) reports. |
| Dependency audit | RustSec database snapshot downloaded 2026-10-14: **0 vulnerabilities and 0 warnings** for 136 locked dependencies. See [audit](reports/dependency-audit.json). |
| Offline standalone artifacts | Windows x64 statically links its C runtime; import inspection lists only Windows system DLLs. Linux GNU x64 targets glibc >=2.31. ZIP packages include docs, actual dependency license texts, SPDX metadata and SHA256 checksums. |

The normal test count excludes the hardware-required test and the development-only
fixture-generation test. Both were explicitly run on the local GPU, and separate
fixture generations exercised CPU, OpenCL and hybrid modes. Tests use temporary or
clearly marked throwaway encrypted data, never production seeds or funds.

## Controlled performance

AMD Ryzen 7 5800X, 16 logical processors; CPU comparisons use four threads. RTX 4060
uses driver 595.79 / OpenCL C 1.2. Runs were sequential, with 1-second warmup, three
5-second measurement intervals, identical 32,768-candidate batches and a public
40-zero-digit pattern. Aggregate rates use total candidates / longest worker duration.

| Mode | Median candidates/s |
|---|---:|
| Native CPU, 4 threads | 969,961 |
| GPU, individual inversion baseline | 1,344,902 |
| GPU, batched inversion | 2,534,668 |
| Hybrid GPU + 4 CPU threads | 3,141,482 |

Batched inversion improves GPU throughput by approximately **88%**; hybrid adds
approximately **24%** over the optimized GPU alone on this configuration. This is
measured behavior, not a universal performance promise. Raw equivalent workloads
and diagnostics are in [benchmark comparison](reports/benchmark-comparison.json).
Checkpoint I/O is represented by the separate sustained search test, not benchmarks.

## Security review and remediation

A Codex Security Standard review used an independent baseline, independent
architecture map, focused cache investigation and parent source validation. It
reviewed all 18 initial product/source/specification files and reported one conditional
local cache-provenance finding, calibrated low severity because no key disclosure
or host RCE was established. The immutable pre-hardening report is scan
`bc2c8b52-3a48-4da7-ac9f-8581e6b4fab0`; its `report.md` remains in the local Codex
Security scan artifacts. It does not describe the later hardened code as vulnerable.

The implemented fix validates directory/file ownership before binary loading,
checks protection on the opened handle, rebuilds rejected entries from embedded
source, versions the cache format, and uses native protected owner-only Windows
DACLs. Regression tests verify rejection of explicit foreign write grants and Unix
group/other permissions, protection repair, and symlink rejection. Cold/warm cache
tests and unchanged-file timestamp proof confirm protected binary reuse.

The security tool reported 11,149,368 total rollout tokens, including 10,710,912
cached input tokens, across five participating threads. This is its reported rollout
measurement, including the implementation conversation, not a separate audit bill
or a token budget requested by the user. No independent professional audit is claimed.

## External validation limits

- AMD/Intel physical GPU, multiple physical GPU, and Linux GPU combinations require
  hardware validation; the portable implementation and scheduler are present.
- The five-minute soak is a bounded local stress test. A 24-hour soak, real driver
  resets/device disappearance, power loss, full-disk failure, and broader GPU debugging
  remain release-qualification work on the target hardware. Incomplete native calls
  can require process termination; durable public progress can be resumed.
- SIMD/vendor-specific variants are not claimed. Safe instruction detection and
  optimized native integer arithmetic are implemented; unmeasured variants stay off.
- CI/release workflow configuration is prepared and locally checked; hosted CI has
  not run because this task did not push or publish the repository.

These limits are maintained in [the compatibility matrix](COMPATIBILITY.md). No
critical cryptographic defect remains known from the implemented paths and checks;
this is evidence from the stated review/testing scope, not a proof of absence.
