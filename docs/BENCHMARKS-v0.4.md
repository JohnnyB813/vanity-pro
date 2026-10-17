# v0.4 address-adapter performance baseline

These historical measurements precede the batched arithmetic, transformed candidate
streams and parallel hashing update. See [optimization qualification](OPTIMIZATIONS.md)
for the current implementation and its separately supplied five-window reports.

The original 20-profile measurements below retain their original driver and binary
provenance. Warthog mainnet was subsequently measured separately on driver 610.88:
prefix search **3.619M/s CPU / 466.557M/s GPU**, checksum-suffix search
**3.230M/s CPU / 366.502M/s GPU**. See [workloads, reproduction and limitations](WARTHOG.md#measured-results-and-coverage).

References to `reports/` below identify audit evidence distributed separately.
Raw reports are excluded from release and source ZIPs; see the
[packaging policy](BUILD.md#build-reproducibility-and-packaging).

Hardware: Windows x64, Ryzen 7 5800X (16 logical processors), NVIDIA RTX4060 8GiB,
driver 595.79. Release build Rust 1.99.0, MSVC static CRT. Measurements are sequential
CPU-only or GPU-only processes; there is no hybrid mode. The ordinary desktop and
vendor runtime remain part of this workstation environment.

## Controlled Ethereum regression comparison

Frozen v0.3 median: **404.394M/s**. v0.4 median: **403.085M/s**.
The relative difference is **-0.324%**. Three 20-second runs follow
an eight-second warmup for each binary, with the same manual GPU configuration.
This comparison suggests no material Ethereum regression; it does not establish
a universal throughput improvement or repeat the earlier third-party comparison.

comparison-v03: 406.386M/s, 404.394M/s, 403.636M/s.

comparison-v04: 403.252M/s, 403.085M/s, 402.453M/s.

The six existing kernel files match the frozen v0.3 source byte for byte.
All EVM network labels share the original Ethereum kernel source. The changed
network label does not change an EOA key or address.

## Per-profile candidate evaluations

Short profile measurements use three 3-second runs after a one-second warmup.
Rates below are medians. CPU rates sum aligned worker rates across 16 native
threads. GPU rates use actual production dispatches and address-payload derivation
plus exact compiled prefix matching; complete native encoding and independent CPU
verification apply to returned candidates. Optimized filtering avoids encoding a
full string for every non-matching payload. Ed25519 rates include OS-random standard
seed generation and public-key derivation in KeyManager, with no GPU secrets.
Different patterns, suffixes, devices and thermal conditions can change throughput.

| Chain / type | CPU candidates/s | GPU candidates/s |
|---|---:|---:|
| ethereum / eoa | 3,337,228 | 404,226,064 |
| bnb / eoa | 3,317,598 | 404,180,059 |
| polygon / eoa | 3,358,730 | 404,635,960 |
| arbitrum / eoa | 3,332,032 | 404,932,019 |
| optimism / eoa | 3,362,078 | 404,767,758 |
| base / eoa | 3,348,791 | 405,500,429 |
| avalanche / eoa | 3,307,352 | 404,543,116 |
| tron / eoa | 3,420,117 | 395,358,818 |
| bitcoin / p2pkh | 3,681,760 | 458,266,548 |
| bitcoin / p2wpkh | 3,674,140 | 473,866,444 |
| bitcoin / p2tr | 266,251 | 474,294 |
| litecoin / p2pkh | 3,629,562 | 457,956,736 |
| litecoin / p2wpkh | 3,723,292 | 476,113,499 |
| dogecoin / p2pkh | 3,671,084 | 458,544,574 |
| bitcoin-cash / cashaddr | 3,655,137 | 471,513,926 |
| cosmos / account | 3,636,614 | 475,802,029 |
| xrp / classic | 3,669,976 | 458,790,497 |
| solana / ed25519 | 648,469 | CPU only |
| stellar / ed25519 | 650,550 | CPU only |
| algorand / ed25519 | 639,712 | CPU only |

## Reproduction and raw evidence

[The complete index](reports/v0.4-performance/index.json) records each exact command,
measured rates, binary/report SHA256, wall duration and before/after device telemetry.
Individual JSON files contain full counts, actual durations, warmup and kernel/device
diagnostics. scripts/benchmark_chains.py reproduces the sequence against the frozen
v0.3 binary. Its completed-job cache requires the identical v0.4 binary SHA256.

GPU settings: recurrence, fast field, tuned Keccak, inversion width 255, work group
64, max lanes 4,194,304, interleaved inverse, zero microsecond polling, batch limit
4,194,304. Taproot caps each dispatch to 4,096 before allocation/enumeration so it
stays responsive with the additional independent TapTweak scalar multiplication.
CPU benchmark batches are 32,768. Startup compilation and correctness self-tests
are outside measured intervals. Sustained results below are bounded workstation
tests, not a claim about every vendor, 24-hour stability or candidates per joule.

## Sustained runs

All seven sustained runs completed without a reported error. They repeatedly
exercise production worker dispatches or the actual trusted standard-seed path;
no funded wallets or plaintext production keys are created.

| Profile | Backend | Measured seconds | Completed candidates | Mean candidates/s |
|---|---|---:|---:|---:|
| ethereum / eoa | opencl | 300.010 | 120,821,121,024 | 402,723,576 |
| tron / eoa | opencl | 60.003 | 23,542,628,352 | 392,359,316 |
| bitcoin / p2wpkh | opencl | 60.007 | 28,189,917,184 | 469,778,943 |
| bitcoin / p2tr | opencl | 62.852 | 29,360,128 | 467,135 |
| solana / ed25519 | cpu | 60.000 | 37,501,633 | 625,027 |
| stellar / ed25519 | cpu | 60.000 | 37,844,061 | 630,734 |
| algorand / ed25519 | cpu | 60.000 | 37,841,555 | 630,692 |

[Endurance verification](reports/v0.4-endurance-verification.json) reconciles the
measured counts with GPU derivation diagnostics, records completed verified batches
(including warmup) and confirms independent CPU endpoint verification ran during
each GPU workload. All 46 raw report digests match the index and the measured v0.4
CLI binary. Finalization/import/signing are qualified by the separate end-to-end
and independent SDK tests, rather than inferred from throughput.
