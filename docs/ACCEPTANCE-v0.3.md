# v0.3 acceptance record

References to `reports/` below identify audit evidence distributed separately.
Raw reports are excluded from release and source ZIPs; see the
[packaging policy](BUILD.md#build-reproducibility-and-packaging).

This record audits `goalv3.md` with the user's later scope changes: prioritize
efficiency, save progress on normal pause/stop, and remove Hybrid. The original
v0.2 evidence remains in `ACCEPTANCE.md`; earlier Hybrid and checkpoint measurements
are historical. Current modes are Automatic, CPU and OpenCL. Automatic prefers
validated GPUs and uses native CPU workers when none are available.

| Requirement | Current evidence |
|---|---|
| Fair EOA baseline | `GPU-PERFORMANCE-BASELINE.md` records pristine 1miner revision, original Vanity binary, matched public inputs, alternating order, warmup/cooling and three retained repetitions. No CREATE2/CREATE3 comparison. |
| Profile the whole pipeline | `GPU-OPTIMIZATION-REPORT.md` and linked raw profiles distinguish initialization, CPU preparation, buffers/transfers, inversion, curve/hash/matching, queue gaps, verification and scheduling. Isolated diagnostic probes are not misrepresented as an additive production breakdown. |
| Reuse buffers and public state | The final five-minute search initialized once, reused state 27,391 times, normally returned 166 bytes per interval and peaked at 654,313,786 device bytes. Public gap transport is separately hardware-qualified. |
| Inversion and arithmetic alternatives | All eight widths, affine/recurrence, private/global prefixes, interleaving and 32-/64-bit multiplication were measured. Full hardware matrix and independent field vectors pass. Slower wide multiplication remains optional; the measured RTX 4060 preset uses fast 32-bit recurrence, private interleaved width 255, group 64 and four million lanes. |
| Keccak and matching | Complete Ethereum Keccak remains mandatory. Matched experiments found only about 0.2% whole-pipeline hash improvement. Fixed per-lane match slots select the exact minimum; dense-match and corrupted-summary tests pass. Code attribution and MIT notices are included. |
| Device tuning | Explicit CLI/GUI retuning checks correctness before timing, bounds configurations/resources, records rejections and saves private nonsecret settings. Device/driver/version/source/options fingerprints invalidate old records. Normal startup loads settings or uses a tested preset and still runs cryptographic self-tests. Manual overrides and the original portable baseline remain available. |
| Cross-vendor design | OpenCL C 1.2 baseline and portable integer arithmetic remain available. No fundamental CUDA/NVIDIA-only execution dependency. Actual AMD, Intel, multi-GPU and Linux-GPU qualification limits remain explicit in `COMPATIBILITY.md`. |
| Secret custody and wallet correctness | OS-random independent seeds remain in KeyManager. GPU buffers contain only public points, offsets and patterns. Matches and actual interval endpoints are CPU-verified; typed cryptographic failures block finalization. Fresh optimized GPU and native-dialog encrypted exports passed independent eth-keyfile/eth-keys reconstruction checks. |
| Regression and corruption | Windows: 33 normal tests; Linux: 30; both with `PROPTEST_CASES=10000` and strict all-target clippy. Expanded actual-GPU tests cover all widths/variants, full point/address comparisons, high/order/exceptional boundaries, dense matches, cancellation/reconstruction and injected public-state corruption. |
| Sustained useful throughput | A 300-second real Automatic search completed 114,890,375,168 candidates, averaging 382.926 M/s, with exact coverage/worker reconciliation and 54,784 CPU endpoint checks. No backend errors or observed hangs; maximum dispatch 9.05 ms. Search-window rates stayed 381.335–385.315 M/s after warmup. |
| Final controlled comparison and startup | Three retained twenty-second runs after warmup/cooling and a discarded initial pass: Vanity Pro median 388.053 M/s versus 1miner 361.545 M/s. Separate startup/first-result observations: 0.505 s versus 1.889 s, with independently verified addresses. Exact hashes/commands/thermal data remain in the raw reports. |
| Native GUI and CLI | Both use the shared coordinator. The actual GUI showed only the three supported modes, migrated old Hybrid preferences, searched on one GPU worker, remained responsive, paused/resumed the same encrypted seed and closed safely. Native Windows password/save dialogs exported a compatible encrypted wallet. CLI rejects Hybrid; actual hardware tests verify GPU selection and CPU fallback. |
| Persistence scope | No per-batch or periodic progress writes. Normal pause/stop, a verified match or cryptographic fault saves state. A crash can repeat work since the last explicit save, as authorized by the user's scope update. Canonical in-memory range validation and saved-state integrity remain intact. |
| Dependency audit | Fresh RustSec audit of all 429 lockfile entries reports zero vulnerabilities and zero warnings; advisory database revision and lockfile hash are recorded in `reports/v0.3-audit-provenance.json`. No dependency changes followed that audit. |
| Windows/Linux builds and packaging | Release Windows GUI/CLI and Linux x64 CLI builds pass. Windows uses the static C runtime; Linux targets glibc 2.31 or newer. Packages include notices for their actual normal/build dependency graphs (216 Windows, 107 Linux), kernel license texts, source/license provenance, SHA256 inventories and ZIP checksums. Missing registry notices are supplied from pinned upstream sources, and packaging rejects absent texts. Final archive verification records and a source snapshot are retained in `artifacts/releases/`. |

The final controlled comparison, startup/first-result timing and release inventories
are linked from `GPU-OPTIMIZATION-REPORT.md`. Performance claims must use their exact
binary hashes and recorded settings. The five-minute soak is bounded local evidence;
physical untested devices and a 24-hour soak are not represented as validated.
GPU power draw is unavailable, so no candidates-per-joule claim is made.
