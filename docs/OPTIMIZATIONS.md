# Standard 0.4.1 and research scope

The detailed experiments below are retained in the source archive. Manual kernel controls, custom Ed25519 radix tables, the extended GPU tuner, and stage profiling require a build with `--features developer-tools`. They are absent from standard downloads. Normal searches retain automatic bounded secp256k1 selection, portable fallbacks, mandatory correctness checks, and standard Ed25519 SigningKey microbatches. Use the current README for production commands.

# Search optimizations and provenance

Vanity Pro retains separate CPU and OpenCL engines. New secp256k1 sessions can
search public-point endomorphism families; ordinary profiles have six variants,
and Taproot has three because negation shares the same internal x-only key.
The strategy belongs to the saved job. Existing jobs retain their original
linear strategy and fingerprint; switching engines never changes enumeration.

CPU search uses symmetric groups of up to 1,024 public points, Montgomery batch
inversion, and runtime-dispatched hashing. Four-way SSE2 and eight-way AVX2
Hash160 and four-way AVX2 Keccak have scalar/library fallbacks. OpenCL retains
its portable arithmetic and adds fixed-message Hash160 and Warthog checksum
kernels. GPU memory contains public points, patterns, offsets and result tags.

Ed25519 continues to generate independent OS-random standard seeds inside the
trusted key manager. It uses 32-seed microbatches, optional four-way AVX2 SHA-512,
and constant-time Dalek fixed-base tables. Table size is selected through measured
qualification; a larger table is not assumed to be faster. Decrypted seed buffers
and expanded scalars are zeroized. Ed25519 does not use scalar walks or the
secp256k1 endomorphism technique, and no private seeds enter OpenCL.

## Verification and recovery

A transformed hit records its base offset and transformation. Finalization derives
its public address independently with libsecp256k1, reconstructs the matching
private scalar using libsecp256k1, proves ownership and verifies the persisted
encrypted wallet. Wallet envelopes and native import formats remain unchanged.
Public candidates are not ownership proofs. A session retains the existing
one-wallet reservation policy; start a fresh session for another wallet.

Logical work cursors are distinct from scalar offsets. New checkpoint/result
records use their own schema version and preserve exact counters. Rates count
completed address evaluations, excluding padding, infinity and omitted Taproot
negation duplicates. Base-point slots are reported separately. Evaluations are
not a claim that every private key is globally unique over a complete search.
Pause/Stop preserve recovery assets; there are no periodic computational writes.
The hash-pinned `tests/fixtures/optimization-v1.json` fixture fixes public transformed
points and a job fingerprint independently of the runtime arithmetic implementation.
Its generator uses public affine field formulas and standard hashes.

## Qualified automatic defaults

Built-in performance choices are scoped to the measured Windows Ryzen 7 5800X
(AVX2) and NVIDIA RTX 4060 / driver 610.88 configurations. The policy requires five
20-second measured windows and at least 5% improvement in every paired window
for the selected pattern class. Prefix and checksum-dependent/suffix decisions
are independent; original-release GPU prefix controls remain part of the evidence.
EVM aliases share a tested kernel and compiled-constraint representation.

For that measured hardware, ordinary secp256k1 profiles use affine CPU batches,
runtime-dispatched hashing and six-variant enumeration for new jobs. EVM labels
share the Ethereum qualification. Taproot keeps linear enumeration: its GPU uses
the qualified 64-point inversion configuration, while CPU Auto retains the
libsecp256k1 reference loop. Ed25519 Auto retains standard SigningKey derivation;
its table/SIMD alternatives remain benchmark choices after missing the gate.

New jobs select their strategy once from that policy. Existing linear jobs remain
linear; arithmetic improvements may be selected only where the same stream was
qualified. On the measured CPU, saved Linear searches now select batched
arithmetic and SIMD hashing for both pattern classes of ordinary secp256k1
profiles, including all seven EVM labels. Taproot retains reference CPU arithmetic
and linear enumeration unless its transformation family is separately qualified.
Table/SIMD alternatives that miss the threshold remain
benchmark choices. Ed25519 standard SigningKey derivation remains available.

Other processors, operating systems and GPU drivers keep reference CPU choices or
portable GPU tuning. Saved strategies still apply when those jobs move to another
engine or host. Correctness coverage and performance qualification are distinct;
passing a startup test does not qualify an unmeasured hardware configuration.
Explicit GPU tuning caches remain user-requested settings and are correctness-gated.

## Diagnostic and benchmark controls

The existing `--baseline` option selects reference CPU arithmetic/scalar hashing
and disables GPU batched inversion, while respecting the saved job strategy.
Benchmark-only options allow controlled comparisons:

```powershell
.\vanity.exe benchmark --chain warthog --backend cpu --threads 16 --search-strategy endomorphism-v1 --cpu-engine batched --hash-mode simd --seconds 20 --warmup 8 --runs 5
.\vanity.exe benchmark --chain warthog --backend cpu --threads 16 --search-strategy linear --baseline --seconds 20 --warmup 8 --runs 5
.\vanity.exe benchmark --chain warthog --backend opencl --search-strategy endomorphism-v1 --seconds 20 --warmup 8 --runs 5
.\vanity.exe benchmark --chain warthog --backend opencl --suffix 00000000 --seconds 20 --warmup 8 --runs 5
.\vanity.exe benchmark --chain solana --backend cpu --ed-table radix256 --hash-mode simd
.\vanity.exe gpu-tune --chain warthog --search-strategy endomorphism-v1
.\vanity.exe gpu-tune --chain warthog --checksum-suffix
```

`--cpu-engine` accepts auto/reference/batched; `--hash-mode` accepts
auto/scalar/simd. `--ed-table` offers reference, radix16, radix32, radix64 and
radix256 comparisons. Hash160 GPU comparisons can use `--gpu-fixed-hash` with
manual tuning. Pattern controls on `benchmark` accept the same alphabet and
checksum rules as generation. Unsupported ISA paths use scalar implementations.
Runtime cryptographic discrepancies stop work; driver/availability failures follow
the existing backend selection rules.

Tuning files are nonsecret data, scoped by device/driver, profile, search strategy,
payload-prefix versus suffix matching, and source hashes. They never authorize
loading an unchecked executable. Every selected GPU configuration still passes
startup verification. Linear GPU jobs compile out transformation dispatch and reject
transformed jobs explicitly; that specialization cannot change a saved stream.

## Licenses

The project remains MIT. The new implementations use published mathematics and
permissive libraries; no GPL DankMiner/VanitySearch code, kernels, precomputed
tables or tests are copied or translated. This is not represented as a clean-room
process because the comparison engine was inspected during benchmarking.

`k256` 0.13.4 uses its MIT licensing option and handles public search arithmetic.
Existing libsecp256k1 handles private operations and independent verification.
`curve25519-dalek` 4.1.3 retains BSD-3-Clause notices. Hash constants/schedules
reference RustCrypto `sha2` 0.10.9 and `ripemd` 0.1.3 under their MIT options.
Exact upstream revisions and reference-file digests are recorded in
`licenses/optimization-provenance.json`. Dependency notices are generated from
the locked normal/build dependency graph for each target.

Raw benchmarks, SDK import outputs and generated wallet fixtures are distributed
separately from release/source ZIPs. Archive verification remains static and
never launches packaged executables. See the separately supplied optimization
qualification report for measured defaults and platform/hardware limitations.


## Ethereum-specific hash tuning

`--gpu-address-keccak` enables fixed public-coordinate packing and the
address-output specialization of the final Keccak round. Manual comparisons
also require `--gpu-tuned-keccak`; the original full and portable hash paths
remain available. The mode changes public hashing only and never changes a saved
job's enumeration, candidate counters, wallet envelope or private reconstruction.
Every returned candidate still passes independent host derivation and matching.
See `KERNEL-PROVENANCE.md` for the output-lane restriction and provenance.

On the qualified Windows RTX 4060 / driver 610.88 configuration, new EVM
endomorphism jobs select this mode automatically after passing both prefix and
suffix paired five-window gates. Preserved Ethereum Linear jobs also select the
measured hash/arithmetic bundle on this hardware, while keeping their original
enumeration. BNB, Polygon, Arbitrum, Optimism, Base and Avalanche reuse that
Linear bundle through an explicit shared-program/public-stream proof and runtime
identity controls. Their authenticated chain labels remain distinct. TRON and
other profiles have separate class-specific qualifications below; unmeasured
configurations retain their prior selections. No additional setup is required.


## Additional Ethereum arithmetic and matching stages

The optional `--gpu-bounded-multiply` stage uses an original unrolled 8x32
product and bounded prime reduction. `--gpu-canonical-field` selects normalized
field addition/subtraction, and `--gpu-word-match` compares the final Ethereum
words against validated prefix/suffix masks. Word matching requires
`--gpu-address-keccak`. `--gpu-ternary-keccak` additionally requires the NVIDIA
OpenCL compiler and uses documented ternary-logic/funnel-shift instructions.
It executes the full 24-round permutation. The existing portable/reference paths
remain selectable, and legacy tuning records default these four stages off.

These stages operate on public points only. They retain the persisted candidate
stream, actual-evaluation counters, independent host verification and encrypted
wallet formats. Both ordinary 4,194,304 and larger 6,291,456 requested batch
sizes fit the existing limit; six-variant alignment yields 3,145,728 and
6,291,456 evaluated candidates per full batch respectively. Explicit batch
choices remain available through the existing option and GUI performance setting.

The same qualified Windows RTX 4060 / driver 610.88 new-EVM policy now enables
all four stages automatically after the paired complete-search gates. The same
bundle is qualified separately for preserved Ethereum Linear jobs: five warmed
20-second windows measured median prefix throughput of 492.65M versus 402.19M
evaluated candidates/second, and suffix throughput of 493.43M versus 401.13M.
Every paired window improved by at least 21.59% and 22.83%, respectively. These
are historical same-stream comparisons; no session migration is needed. Other
profile/strategy/pattern classes require their separate paired gates. Unmeasured
devices retain their prior selections, and existing batch choices are preserved.
Detailed measurements and platform limits are supplied
separately with the optimization report.

## Reusing public arithmetic and Keccak across profiles

Bounded multiplication and canonical field addition/subtraction operate on the
shared secp256k1 field. Explicit benchmark tuning can select them for every
secp256k1 profile, including Taproot and saved linear jobs. These options do not
apply to Ed25519 seed derivation or its field arithmetic. Performance defaults
require measurements for the selected profile, pattern class and hardware.

TRON can also select `--gpu-address-keccak --gpu-ternary-keccak` together with
`--gpu-tuned-keccak` on the supported NVIDIA compiler. It derives the same
20-byte Keccak payload as Ethereum, then uses TRON's existing network byte,
Base58Check checksum and compiled address matcher. Ethereum word matching
remains restricted to EVM profiles. The measured TRON prefix classes and saved
Linear suffix class now select this bundle automatically. TRON Endomorphism
suffix retains its previous tuning: its weakest paired window improved 4.87%,
below the 5% gate.

The focused `field_transfer` and `tron_fast` hardware tests compare public
points, complete addresses, winning transformations and exact evaluated counts
with the independent CPU implementation. They also exercise linear jobs,
infinity, order boundaries, inversion groups and cancellation. Run their ignored
hardware cases explicitly and serially on a physical GPU; ordinary host tests
alone do not establish hardware qualification.

## Cross-profile transfer qualification

On the measured GPU, each passing ordinary secp256k1 profile/strategy/pattern
class selects 64-point inversion, fixed-length hashing, bounded multiplication
and canonical field arithmetic. Taproot stays Linear and caps device lanes at
4,096. Failed or unmeasured classes use the preserved previous policy. Ethereum's
qualified hash/matcher bundle remains unchanged; TRON never enables EVM word
matching. Checksums remain deferred when payload constraints suffice.

Saved Linear CPU and GPU searches keep the same public candidate stream when
arithmetic or hashing changes. New-job strategies, explicit overrides, CPU/GPU
backend choices and batch preferences are preserved. CPU Taproot and Ed25519
retain their faster existing reference choices after their earlier negative
qualifications; Ed25519 still uses independent standard seeds on the CPU.

The transfer changes selection policy and documentation only. Mathematical
kernels, private reconstruction, encrypted storage, recovery/import formats,
public-only GPU buffers and pinned permissive license notices remain unchanged.
Every hit still passes independent host verification. Raw measurements, per-class
decisions, final Automatic controls, cancellation evidence and platform limits
are supplied in the separate qualification report outside distributable ZIPs.
# Current hardware selection

The current capability-based CPU/OpenCL selection, first-use calibration, cache
behavior, and portable measurement commands are documented in
[Hardware optimization](HARDWARE-OPTIMIZATION.md). Exact model/driver restrictions
described in historical measurement sections below are no longer permission gates.
Existing measurements retain their original hardware and evidence scope.

