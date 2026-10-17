# v0.4.0 release acceptance

This report records the original 20-profile expansion and its retained evidence.
The current registry also includes Warthog mainnet: 18 chains and 21 profiles.
Its additional import, checksum, hardware and performance qualification is recorded
in [Warthog acceptance](WARTHOG.md).

References to `reports/` below identify audit evidence distributed separately.
Raw reports are excluded from release and source ZIPs; see the
[packaging policy](BUILD.md#build-reproducibility-and-packaging).

Target: all phases of goalv4.md, including the additional secp256k1 chains and
standard-seed Ed25519 accounts. Validation date: 2026-10-15. Windows GUI+CLI and
Linux x64 CLI are the supported release platforms. No hybrid execution or periodic
computational checkpoints were introduced.

All requested phases are implemented and qualified within the hardware/software
coverage below. All 46 sequential performance jobs and seven bounded sustained runs
completed. Release packages are verified separately by their recorded ZIP, hash,
notice and executable checks. The controlled Ethereum median changed from
404.394M/s (v0.3) to 403.085M/s (v0.4), a -0.324% difference; the five-minute v0.4
worker run averaged 402.724M/s.

## Milestone evidence

| Milestone | Implemented behavior | Qualification evidence |
|---|---|---|
| A: architecture | Typed registry with network/address type, derivation/encoding/alphabet/case/export/verification/backend metadata; shared public-point engine; profile selectors and CLI; authenticated schemas; legacy migration | Registry has 20 profiles on 17 networks. CLI registry/address-types and GUI switching/persistence tests. Schema 1 fingerprint compatibility and official legacy V3 seed+offset finalization regression. |
| B: EVM / TRON / Bitcoin | Seven EVM labels share original kernels; TRON; compressed P2PKH and native P2WPKH | Independent SDK addresses, encrypted recovery/import and signatures. GPU recurrence/Jacobian native address equivalence. |
| C: added secp256k1 | Litecoin both types, Dogecoin, BCH, Cosmos Hub, XRP raw classic keypair, Bitcoin key-path P2TR | Every profile has SDK recovery/signing proof. BCH full VM verifies ALL|FORKID spend and rejects corruption. XRP SDK signs without a family seed. Official Taproot tweak/spend/BIP86 vectors and recoverable tr descriptor. |
| D: Ed25519 | Trusted CPU independent standard seeds; encrypted durable hit; Solana, Stellar, Algorand native exports | All three SDK imports/signatures; all-profile real search/finalize/verify/native lifecycle; crash recovery; source-backed key-custody review and remediation; GPU feasibility research. |
| E: performance / release | Chain-specific hash/filter kernels with exact native verification, bounded Taproot dispatches, cached matching, separate CPU/OpenCL measurements | Hardware matrix and width tests passed; final performance data and release ZIP inventories linked below. |

## Automated results

- Windows: **50 passed**, 10 explicitly ignored hardware/fixture cases in the default
  run. Linux: **45 passed**, 9 ignored. Property tests use 10,000 cases.
  [Windows log](reports/v0.4-windows-tests.log), [Linux log](reports/v0.4-linux-tests.log),
  [summary](reports/v0.4-test-summary.json), [Linux binary provenance](reports/v0.4-linux-test-provenance.json).
- Strict Clippy passes on both targets:
  [Windows](reports/v0.4-windows-clippy.log), [Linux](reports/v0.4-linux-clippy.log).
  [Linux release CLI smoke checks](reports/v0.4-linux-cli-smoke.json) pass too.
  Linux cross-link emits a deprecated optimization-setting warning; it does not
  prevent build or execution. No hosted CI result is claimed.
- RTX4060: all ten non-EVM secp256k1 profiles in recurrence and Jacobian modes:
  [matrix](reports/v0.4-gpu-matrix.log), 510.88 seconds. TRON, P2WPKH and P2TR across
  all eight inversion widths: [widths](reports/v0.4-gpu-widths.log), 898.98 seconds.
  The three existing Ethereum hardware arithmetic/geometry/restart/cancel tests:
  [regression](reports/v0.4-ethereum-gpu-regression.log), 642.71 seconds.
- Independent import, recovery and signing: **20 profiles passed** with package
  versions and public synthetic transaction hashes in
  [the SDK report](reports/v0.4-native-interop.json). [BCH VM report](reports/v0.4-bch-spend.json).
  No live chain transactions were broadcast.
- New matching tests cover all legal prefix lengths, checksums, fixed versions,
  padding, exact Base58 interval endpoints, suffixes, wrong alphabets/case/networks,
  impossible complete Ed signing keys, and official BIP341/BIP86/BIP380 fixtures.
- End-to-end CPU search, encrypted finalization, private recovery, verification and
  explicit native no-clobber export pass for **every registry profile** on both OSes.
- GUI harness drives actual production widgets for EVM/Solana password dialogs,
  pause/resume/Cancel, encrypted export, reopen/verify, native export, blockchain
  selection persistence and copy disabled until private wallet verification.
- Cargo-audit: **zero vulnerabilities and zero warnings** against the recorded
  RustSec checkout. [Report](reports/v0.4-dependency-audit.json),
  [database/lockfile provenance](reports/v0.4-dependency-audit-provenance.json).

## Custody review

The scoped Standard security review covered every new custody/export path in
src/key_manager/multichain.rs with supporting files as context. One medium finding
in the pre-release snapshot is resolved: untrusted Ed25519 public candidates must
not be endorsed before encrypted-hit authentication. The immutable audit report,
fix details and post-fix regressions are in [SECURITY-v0.4.md](SECURITY-v0.4.md).
It was a source-backed internal review, not an external audit of the entire program.

New private seeds remain in KeyManager, and all OpenCL buffers contain public data.
Each export reconstructs the complete native address and proves control with ECDSA,
Schnorr or strict Ed25519 signatures, then verifies the persisted encrypted output.
Native plaintext export is a separate explicit action. Mainnet/type/key/descriptor
metadata is authenticated; bare legacy Web3 V3 retains its original unlabeled EVM
semantics and defaults to the legacy Ethereum workflow. New non-EVM metadata
modification and EVM signed-extension modification are rejected.

## Performance and endurance

[Per-profile rates, controlled v0.3 comparison and bounded sustained runs](BENCHMARKS-v0.4.md).
The original six kernel files are unchanged from the frozen v0.3 source:
[kernel digests](reports/v0.4-ethereum-kernel-preservation.json). Benchmarks count real
public candidate derivation/matching or standard Ed25519 seed derivation; Ethereum
throughput is never used as a universal-chain rate.

## Compatibility and limitations

Hardware qualification is Windows x64 / Ryzen 7 5800X / RTX4060 8GiB / NVIDIA
595.79. Linux CPU tests run under Ubuntu 24.04 userspace on WSL2. AMD, Intel,
physical multiple GPUs and Linux GPU execution remain untested hardware combinations;
startup cryptographic validation is still mandatory there. Bounded endurance runs
do not establish 24-hour reliability, universal driver compatibility, or energy
consumption per candidate.

Native Windows interaction covered chain selection, Solana encrypted creation,
live CPU progress and pause. The user stopped Computer Use with Escape; no further
UI input was automated. Remaining flows passed the actual-widget harness; native
OS picker interactions after that stop are not claimed.

The proposal's examples `Sol` (lowercase l) and `bc1qabc` (Bech32 b) are invalid;
working documentation uses `SoL` and `bc1qace` without changing user input semantics.

Only the named SDK formats in [MULTICHAIN.md](MULTICHAIN.md) are qualified. No claim
is made about every wallet GUI, mnemonic/HD recovery, XRPL family-seed recovery,
Solana PDA signing, other Cosmos chains or unsupported account variants.
[Future-chain and GPU feasibility research](FUTURE-CHAINS.md) does not expose those
research candidates in the production registry.

## Release artifacts

The release packages contain Windows VanityPro.exe+vanity.exe, Linux vanity,
documentation, actual dependency/kernel license notices, and SHA256 inventories.
The source snapshot uses an explicit source/docs/tests/config allowlist. Live
sessions, private wallet files, tooling caches, target directories and repository
metadata are excluded. ZIP CRCs, internal hashes, dependency notices, Windows PE
subsystem/static CRT and Linux x64 executable permissions are independently checked.
Frozen v0.3 archives remain unchanged. No commit, push, PR or publication was made.

Final filenames and checks are recorded in artifacts/releases/vanity-pro-0.4.0.acceptance.json.
