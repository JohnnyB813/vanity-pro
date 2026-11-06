# Hardware compatibility

## Standard 0.4.2 builds

The standard downloads target Windows x64 desktop and Windows/Linux x64 CLI use.
Selection uses available instructions, device limits, and cryptographic startup checks.
The program keeps scalar CPU and portable OpenCL 1.2 implementations; hardware age is not a device allowlist.
It does not assume that an OpenCL 3.x driver provides optional OpenCL 2.x features.
Khronos documents that these features remain optional and must be queried in its [OpenCL guide](https://github.com/KhronosGroup/OpenCL-Guide/blob/main/chapters/opencl_3.md).

Every production device still receives known-field, public-point, address, and hit checks.
A correctness failure stops the search. An unavailable automatic GPU can fall back to CPU.
Standard Ed25519 generation uses the library SigningKey implementation and CPU seed microbatches.
Experimental radix tables, manual kernel controls, and GPU stage probes require a source build with developer-tools.
No stored job, encrypted wallet, native export, or split-key file schema changed in 0.4.1.

The following records describe earlier hardware qualification. Test tools and manual variant sweeps require the source archive.

v0.4 validation date: 2026-10-15 UTC. Universal GPU/driver compatibility is not assumed.

| OS / device | Runtime | Status |
|---|---|---|
| Windows x64 / NVIDIA GeForce RTX 4060 (24 CUs, 8 GiB) | Driver 595.79, OpenCL 3.0 CUDA, OpenCL C 1.2 | All inversion widths and arithmetic variants, full point/address checks, actual corruption rejection, 300-second GPU search, native GUI and independently verified optimized GPU export. Hybrid was removed at the user's request. |
| Linux x64 / native CPU | Ubuntu 24.04 userspace on WSL2; no OpenCL loader | CPU known answers, unit/integration tests, encrypted wallet lifecycle and missing-loader discovery/fallback verified. |
| Windows x64 / native CPU | 16 logical processors; AVX2/BMI2/ADX detected | CPU known answers, multithreaded search, fault/recovery tests and encrypted wallet lifecycle verified. |
| AMD Radeon / Radeon Pro | Vendor OpenCL >=1.2, full profile | Portable implementation available; hardware validation pending. |
| Intel Arc / integrated GPU | Vendor OpenCL >=1.2, full profile | Portable implementation available; hardware validation pending. |
| Multiple physical GPUs | Compatible independent ICD devices | Scheduler implemented and injected-worker range/failure tests pass; physical multidevice validation pending. |
| Linux GPU / vendor ICD | Compatible full-profile runtime | Implemented but hardware/runtime validation pending on Linux. |

Devices must advertise availability, compilation support, the full profile, and
OpenCL C >=1.2. Buffer allocations respect per-device limits and a half-global-memory
budget. No optional subgroup/OpenCL 2.x/3.x feature is assumed. Driver-reported API
version alone does not authorize production use; cryptographic startup validation does.

`cl_khr_device_uuid` enables physical-device deduplication. If UUIDs are unavailable
and identical vendor/model identities are ambiguous, automatic selection requires
explicit `--devices`. Explicit duplicate UUID selections are rejected. Indexes may
change after driver/device changes; inspect `vanity devices` each time.

For each new combination, run both self-test modes, the ignored hardware integration
test, separate CPU and GPU benchmarks, and an independently verified throwaway wallet.
Update this matrix with device name, OS, driver, API/language, kernel hash, test report,
and date. Availability errors permit auto CPU fallback; correctness failures do not
permit silently accepting bad results. A wedged native driver may require process
termination and resume on CPU; no driver reset is promised.

## v0.4 chain qualification

RTX4060: all ten non-EVM secp256k1 address profiles passed production GPU
self-tests in recurrence and Jacobian modes. TRON, Bitcoin P2WPKH and P2TR passed
all eight inversion widths (16,32,64,128,255,256,512,1024). Full payload/address,
prefix/suffix, exceptional points and order boundaries are checked. Ed25519 is
qualified only for trusted CPU generation. Independent SDK recovery/signing for
all 20 profiles is documented in [MULTICHAIN.md](MULTICHAIN.md).
The subsequent Warthog mainnet addition brings the registry to 21 profiles;
its pinned mainnet import and hardware checks are documented in [WARTHOG.md](WARTHOG.md).
On driver 610.88, Warthog passed the RTX 4060 fast-field Jacobian/affine and all
recurrence widths, portable-field Jacobian/recurrence, checksum-suffix matching,
cancellation and GPU wallet finalization tests. Linux CPU tests passed in a
native Linux container; Linux vendor-GPU execution remains unqualified.
Native GUI checks covered selection, Solana search and pause. The user stopped
Computer Use with Escape; remaining resume/export interactions were tested through
the actual egui widgets in the headless harness. No further UI input was automated.
