# 0.4.1 slimming acceptance

Objective: a smaller program for ordinary vanity searches on x64 hardware from roughly 2016 onward, with a clean package to share.
Hardware selection remains capability-based. This does not claim that every driver or GPU model has been physically tested.

## Changes to verify

- Standard binaries exclude research command-line controls, extended GPU sweeps, optional profiling kernels, and experimental Ed25519 tables.
- The standard Ed25519 path uses native SigningKey seed microbatches without a redundant tuning worker or cache claim.
- Build-time SHA-256 implementation digests replace embedded Rust/Cargo source text while preserving source, compiler, target, feature, device, profile, and strategy cache invalidation.
- On-demand public probability samples replace the three 1 MiB corpora. Keep 32,768 independent draws, native Ed25519/Taproot outputs, pointwise Wilson intervals, and the 20-match suppression rule. Entropy failures provide no estimate. Temporary private sample material stays inside KeyManager and is cleared.
- Probability and ETA work must not block the GUI. Stale pattern results must not replace the latest selection.
- Remove unused GUI cache and batching controls. Consolidate advanced compute settings and selected-hardware recalibration. Preserve factual labels, accessible help, necessary cautions, session deletion, saved-wallet checks, and split-key controls.
- Standard Windows distribution contains only the desktop executable. Provide a separate CLI package built without GUI features. Linux remains CLI. Keep required licenses and strict variant-aware archive verification.
- Ship current user instructions. Keep research, development, and historical evidence in the source archive or retained evidence, not in the consumer download.

## Retained requirements

Keep all 21 profiles, public-only secp256k1 workers, CPU-only Ed25519, all 18 eligible split-key profiles, private ownership checks, encrypted export/native recovery, one-wallet reservation, session resume/recovery, and old supported wallet/job readers.
Keep scalar/library CPU and portable OpenCL 1.2 alternatives. Do not compile a globally AVX2/native-only release or assume optional GPU extensions.
Hardware age is not a reason to remove a wallet format or a correctness check.

## Evidence required before completion

1. Default and developer feature builds pass formatting, strict lint checks, and the applicable unit/integration/property suites on Windows and Linux.
2. Existing address/signing/export/recovery/split/session tests remain effective; all current profiles pass real CPU lifecycles. Physical RTX 4060 checks cover all eligible split-key profiles and mandatory startup checks.
3. Default CLI rejects research flags; developer builds retain them. GUI calibration and search work without a sibling CLI executable.
4. Native-key probability samples, invalid-scalar rejection, failed entropy, confidence rules, asynchronous GUI updates, and saved settings migration have direct tests.
5. Compare raw executable and ZIP sizes with artifacts/slim-v041/baseline.json. Assert that removed source/sample/lab payloads are absent from standard binaries.
6. Run paired old/new CPU and GPU performance windows with the existing 5% per-pair limit, and measure the standard Ed25519 profiles. Retain actual counters, exact binaries, and settings. Limit performance conclusions to the measured hardware/workloads.
7. Build desktop, Windows CLI, Linux CLI, and source archives. Verify exact file sets, variant identity, PE/ELF properties, static CRT where required, dependency notices, internal hashes, and equality with the intended executable. Exclude all user sessions, wallets, secrets, build tools, and old reports.
8. Check user-document links and control names against the final GUI. Record native visual inspection as unverified if the app permission is unavailable; automated widget/layout/workflow evidence remains required.

Baseline programs and the previous combined Windows archive are retained without user session data. New evidence belongs in artifacts/slim-v041; older acceptance and hardware reports must remain intact.
