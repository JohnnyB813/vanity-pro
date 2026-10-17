# v0.4.1 runtime changes

Standard builds use bounded secp256k1 calibration through the shared controller.
The extended `gpu-tune`, `cpu-tune`, and `profile-gpu` commands in the older engine notes require `developer-tools`.
Standard Ed25519 uses the native seed implementation and does not start a tuning worker.

Build-time SHA-256 digests bind implementation inputs without embedding their full source text.
Probability estimates use fresh public samples on demand. Temporary native-key material stays inside KeyManager and is cleared.
The GUI computes estimates in a background worker.

The Windows desktop package has one GUI executable. A separate CLI build omits GUI features.
Current build and feature instructions are in [BUILD.md](BUILD.md).

## v0.4 multi-chain architecture update

The detailed v0.3 engine description below remains the secp256k1 foundation.
The v0.4 layers are: KeyManager (secret custody), shared public secp256k1 Compute
engine, typed public address/matching adapters, and authenticated wallet formats
plus native recovery metadata. chains::Profile binds chain/network/address type;
its registry describes derivation, alphabet/case, export, verification and backend.
Legacy Ethereum serialization is preserved. EVM labels share byte-identical GPU
source. New chains specialize hashes and filters around the same curve scheduler.

Ed25519 is a separate trusted CPU strategy inside KeyManager. Each attempt derives
a standard public key from a fresh OS-random seed, tests a public compiled matcher,
and seals only a winning seed. Private seeds never enter Compute, progress or GPU
buffers. Public display counters are not recoverable cryptographic enumeration.
See [adapter details](MULTICHAIN.md), [key custody](SECURITY.md), and
[future research](FUTURE-CHAINS.md).

---

# Architecture and security contracts

| Component | Contract |
|---|---|
| KeyManager | Only production module importing `SecretKey`; OS RNG, seed encryption/unlock, offset addition, wallet encryption/readback. Public APIs return a public job/address. |
| CPUBackend | libsecp256k1 public starting point, sequential additions by G, Ethereum Keccak, pattern matching, cooperative cancellation. Native threads require no OpenCL. |
| OpenCLBackend | Dynamic ICD discovery, capability checks, runtime source/optional protected binary compilation, mandatory validation, public-only device buffers, untrusted output verification. |
| MatchVerifier | CPU reference reconstruction of candidate point, complete address and pattern; repeated in finalization. |
| SearchCoordinator | Independent worker queues, canonical 256-bit offset frontier, disjoint ranges, aggregate public statistics, cancellation, save on pause/stop. |
| Storage/WalletExporter | Bounded strict JSON, current-owner file protections, cooperating session lock, encrypted-only atomic writes, final no-clobber output. |
| BenchmarkEngine | Public generator fixtures, equivalent candidate workloads, warmup and repeated concurrent worker measurements, metadata and diagnostics. |

Production initializes a uniformly rejection-sampled `1 <= d0 < n` using the OS RNG.
Workers evaluate `P0 + kG`, with `0 <= k < n`. The order itself is permitted only as
an exclusive scheduler end cursor. Points at infinity do not produce addresses.
Only finalization evaluates `(d0 + k) mod n`; a zero result is rejected.

Ethereum hashes exactly 64 bytes of uncompressed X/Y coordinates using Keccak-256
and takes the last 20 bytes. SHA3-256 is never substituted. Formatting uses the hash
of lowercase address hex for ERC-55 capitalization. Matching is case-insensitive.

## Scheduling and durable coverage

Automatic selects validated GPUs, or CPU workers if none are available. Explicit
CPU and OpenCL modes remain separate. Legacy `hybrid` settings/session metadata
deserialize as Automatic; Hybrid is absent from the CLI and GUI.

The coordinator owns scheduling; workers cannot allocate offsets. Each interval is
half-open `[start,end)`. Assignments remain pending in memory during search. Successful
completed prefixes become completed intervals; unfinished tails remain pending.
Adjacent completed intervals merge, keeping accounting bounded. Validation requires
completed+pending intervals to partition `[0,next)` exactly, with no overlap/gap.

Progress saves on normal pause/stop; a verified match or cryptographic fault saves
immediately. There is no per-dispatch or periodic progress I/O. After a crash,
work since the last explicit save can repeat. Saved pending intervals are replayed;
normal workers receive disjoint ranges. Checked 256-bit arithmetic prevents scalar wrap;
device counters are bounded u32 local indices. Exact completed totals use 256-bit
integers, including fragmented coverage near the scalar boundary.

Ordinary device errors remove the worker and permit pending work to move to another
validated worker. Typed cryptographic errors block the entire session, remove any
candidate, and prevent finalization. A manual recovery requires fixing the backend
and starts coverage again with the same encrypted seed.

The OS/driver can block inside an OpenCL API. Kernel events have a 60-second polling
timeout, but Rust cannot forcibly cancel an indefinitely blocked native call.
Terminate that process and resume the durable session with CPU-only mode if needed.
This limitation must not be represented as guaranteed driver-reset recovery.

## GPU implementation

The CL1.2 implementation retains the original complete Jacobian kernel and adds
affine and slope-recurrence variants. Eight 32-bit field limbs are the ordinary
representation. Optional four-limb 64-bit multiplication uses the same canonical
32-bit reduction. Reduction uses `2^256 = 2^32+977 mod p`; zero, doubling,
opposite-point and infinity transitions are explicit. Inversion widths
16/32/64/128/255/256/512/1024, private/global prefix storage and contiguous or
interleaved inversion groups remain selectable. Every configuration must pass
its actual compiled hardware self-test before production use.

Automatic GPU selection starts from a portable recurrence preset or a private
validated tuning record. `gpu-tune` and the GUI tuning action compare actual
candidate derivations after correctness checks, then save nonsecret settings.
The cache fingerprint includes device/driver identity, application version,
compiler options, kernel sources and relevant host implementation. Changes
invalidate the record. Ordinary startup reads it without rerunning tuning;
mandatory cryptographic startup tests still run. Manual CLI overrides remain
available, including `--gpu-manual` and the original `--baseline` arithmetic.

Persistent public arrays advance by fixed `H = lanes * G`. The mapping
`start + row * lanes + lane` enumerates a contiguous authoritative interval.
Initialization derives lane points on the GPU from one CPU public base and a
public powers-of-G table; initialization launches are chunked. Contiguous
intervals reuse buffers and public state. Forward/backward gaps transport cached
public points by the public offset difference times G and reseed slope state.
Changed public keys, geometry, partial tails and worker reconstruction initialize
from the coordinator's assigned offset.
No entropy or private key reaches this pipeline.

Each lane stores its first match and an atomic minimum selects the earliest
matching offset in the interval. This fixed-slot single-wallet contract has no
append counter to overflow. An in-order gather normally returns 166 bytes:
selected address/index, counters/status and both actual endpoint points. Compact
metadata corruption is rejected. CPU verification of the selected match and
both actual endpoints precedes completion reporting. Diagnostic checks transfer
every bounded point/address and compare all matching decisions independently.

The host submits asynchronous kernel graphs for all rows of an already assigned
interval, then polls the final gather with a timeout. The diagnostic
`--gpu-synchronous-dispatch` variant waits after each kernel for comparison.
Result double buffering was evaluated against measured transfer and verification
costs: in the controlled development profile, downloads were 0.098 seconds out
of 27.999 seconds, so hiding them entirely could save at most about 0.35%.
The implementation retains compact results and authorized multirow graphs;
it does not speculatively mark an unassigned or unfinished interval complete.
Search intervals are bounded at 16,777,216 candidates, lane arrays at 4,194,304,
and device buffers at half the device's advertised memory and its per-allocation
limits. Individual kernel duration and GUI responsiveness require device-specific
qualification; interval size is not a promise about arbitrary driver latency.

The application validates deterministic, randomized, doubling, infinity, near-order,
and partial-lane ranges before enabling a device. Every reported hit is independently
verified, and batch endpoints are spot-checked. These are correctness checks, not a
proof that arbitrary malicious executable kernels are safe; cache provenance is a
separate filesystem control.

## Persistence and key lifecycle

`seed.keystore.json`, `job.json`, `checkpoint.json`, `results.json`, and
`finalization.json` live in the session. The secp256k1 Compute engine only reads public job/checkpoint data; the separate
trusted Ed25519 strategy unlocks encrypted seeds inside KeyManager.
The checkpoint is versioned and bound to the complete job fingerprint, with an
unkeyed SHA256 corruption checksum. Public state is not a cryptographic authorization
token against a writer already controlling the operator account.

Before export, a durable reservation binds the seed/session to one verified
candidate. Export failure permits retrying that candidate to a fresh path. Existing
wallet output is never overwritten, and recovery cannot reset a reserved session.
Independent wallets require independently generated new sessions.
