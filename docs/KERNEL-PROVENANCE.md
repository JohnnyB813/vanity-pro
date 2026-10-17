# Kernel sources and correctness obligations

References to `reports/` below identify audit evidence distributed separately.
Raw reports are excluded from release and source ZIPs; see the
[packaging policy](BUILD.md#build-reproducibility-and-packaging).

`kernels/search.cl` and the diagnostic probes are Vanity Pro's original public-only
OpenCL implementation. Its complete exceptional-point handling, canonical offsets,
CPU matching verification and canonical interval accounting remain authoritative.

`kernels/fast_field.cl` imports only finite-field helpers from:

- Repository: https://github.com/1inch/1miner
- Revision: `d698053e85a152c1749e7cb55c859d0d5fa9eac7`
- File: `kernels/opencl/profanity.cl`
- Original file SHA-256:
  `0ff430cd86b6f482352e028971c121b5ad99827dbd6f286418546e95f6a82a28`
- License: MIT; full notices in `licenses/1miner-MIT.txt` and
  `licenses/profanity-MIT.txt`.
- Attribution includes 1inch, original Profanity author Johan Gustafsson, and
  Rodrigo Madera's sparse secp256k1 reduction contribution.

The import contains the source region from `#define MP_WORDS 8` up to the
elliptic-point section. It includes no seed generation, RNG, point-addition caveat
implementation, offset mapping, result handling or private-key finalization.
`scripts/import_reference_field.py` pins the exact reference-file digest, creates
new files only and refuses to overwrite an existing import. The reference checkout
is unchanged and its original benchmark executable remains preserved.

Local arithmetic changes are explicit:

1. Preserve the carry from the sparse reduction fold, repeatedly folding
   `2^256` as `2^32 + 977` modulo the secp256k1 prime.
2. Canonically reduce multiplication output in `[p,2^256)` by subtracting `p`.
3. Define inverse-of-zero as zero in the diagnostic wrapper; production batch
   inversion excludes zero coordinates, as in the original kernel.
4. Canonically normalize the binary-inverse coefficient before final negation,
   including the independently detected `inverse(p-1)` boundary, then normalize
   the result and convert only public field
   elements between the helper and original point representations.

The original upstream comments about omitted normalization are historical. The
new wrapper/carry fixes above must be checked independently rather than assuming
the upstream throughput proves correctness. The field variant is available to
automatic selection and manual overrides, and may run production work only after
its configured hardware self-test.

`scripts/field_vectors.py` computes 512 public test pairs using independent Python
arbitrary-precision integers. The fixture includes zero, one, prime boundaries,
limb carries, powers of two, and deterministic randomized public integers. Tests
compare addition, subtraction, multiplication and inversion directly on real GPU
hardware, in addition to public-point/address and exceptional-case tests. The
fixture PRNG has no relationship to production wallet entropy.

Qualification results and retained/rejected performance configurations are
recorded in `GPU-OPTIMIZATION-REPORT.md` and its linked machine-readable reports.
An experimental source file or successful compilation alone is not qualification.

## Tuned Ethereum Keccak

`kernels/keccak_tuned.cl` comes from `kernels/opencl/keccak_tuned.cl` at the
same pinned 1miner revision above. The upstream file SHA-256 is
`daeb2063cf107c0029d61ce03a238e3acca7421e3840e9e9cf2b70455f8b77cf`.
The upstream MIT distribution and its attribution to Johan Gustafsson's
ERADICATE2/ERADICATE3, Markku-Juhani O. Saarinen's tiny_sha3 and xptMiner-gpu
are retained in `licenses/1miner-MIT.txt`, `licenses/tiny-sha3-MIT.txt` and the
source comments.

The local padding helper uses numeric lane `q[16] ^= 0x8000000000000000UL`
instead of its equivalent 32-bit union member expression. The search wrapper
packs the public X/Y bytes into numeric little-endian lanes, applies the Ethereum
domain byte `0x01`, executes the complete 24-round `sha3_keccakf` permutation,
and extracts address bytes 12 through 31 with shifts. It does not use the
upstream partial-address permutation or FIPS SHA3 padding. The resulting local
file SHA-256 is `86816f682cf1de6d6f905f133393c507613e32d31c2a553dcb6ef9902b127208`.

## Local arithmetic alternatives

The complete affine and slope-recurrence kernels in `kernels/recurrence.cl`
are local implementations informed by the documented fixed-stride recurrence.
They retain explicit doubling, opposite-point and infinity transitions and the
coordinator's contiguous canonical offsets. Their public-only persistent state,
bounded match slots and compact result validation are local code.

The optional wide multiplication branch in `kernels/search.cl` packs the existing
eight 32-bit limbs into four 64-bit limbs, multiplies using `ulong` and `mul_hi`,
then uses the existing canonical 32-bit reduction. It is a 64-bit multiplication
experiment, not an entirely 64-bit field or curve representation. All three
field configurations (portable, imported fast field, fast field with wide
multiplication) passed the independent 512-vector hardware qualification in
`reports/v0.3-field-wide-qualification.log`; performance selection and the wider
release regression gates remain separate obligations.

## Multi-chain hash and encoding adapters

kernels/chains.cl is local public-data code implementing standard SHA256,
RIPEMD160, Base58Check, Bech32/Bech32m and CashAddr operations plus TapTweak.
RIPEMD160 round schedules follow RustCrypto ripemd 0.1.3 (MIT OR Apache-2.0);
the original package license texts are retained in licenses/ripemd-0.1.3/.
The existing curve and Ethereum fast paths are reused. Public Taproot generator
powers are generated from libsecp256k1 public points at initialization, never keys.
GPU payload probes compare full public outputs against independent CPU derivation.
The per-chain matrix and all supported inversion widths are in v0.4 reports.


## Ethereum address-only Keccak specialization

The optional `address_keccak` mode in `kernels/search.cl` uses eight numeric
64-bit loads assembled from public coordinate limbs, preserving the exact
big-endian `x || y` message independently of device byte order. This packing is
Vanity Pro's original MIT implementation. It reuses the already attributed
`sha3_keccakf_address` helper in `kernels/keccak_tuned.cl`.

All 24 rounds still contribute to the receiving address. The last round computes
only the lanes carrying output bytes 12 through 31; unused output lanes and the
lane-zero Iota update are omitted. This is output dependency pruning, not a
reduced-round hash. It must never replace the host's full Keccak hash API or be
used to read any other output lanes. Ethereum's original Keccak domain suffix
remains `0x01`, rather than SHA3's `0x06`.

The independent message-vector and transformed-search GPU tests compare this path
against host Keccak/libsecp256k1, including zero bytes, byte-order boundaries,
infinity, order endpoints and all transformation families. Existing tuned/full
and portable reference permutations remain available. Performance defaults require
complete-search measurements; hash-only rates do not qualify a search engine.


## Original bounded field and ternary Keccak implementations

`kernels/field_bounded.cl` is original MIT code. It forms the exact 512-bit
schoolbook product of eight 32-bit limbs, then reduces it with three bounded
folds using `2^256 = 2^32 + 977 (mod p)`. A multiply/add accumulator is at most
`2^64 - 1`. The first fold retains its high value in 64 bits; the second leaves
at most one carry bit; the third cannot overflow. One final subtraction makes
the result canonical. `bounded_reduce512` is shared by the multiplier and the
independent raw-reduction diagnostic. The canonical add/sub alternatives also
require normalized field inputs; the public arithmetic probe enforces that
contract. Production public coordinates and arithmetic outputs are canonical.

`kernels/keccak_ternary.cl` is original MIT code generated from Keccak's equations
and documented NVIDIA instruction semantics. It represents each lane with two
32-bit halves and applies the Theta update with a three-input XOR. Original
inline PTX wrappers request `lop3.b32` and `shf.l.wrap.b32` from the NVIDIA
OpenCL compiler. This component is explicitly vendor gated; the existing portable
and tuned implementations remain available. All 24 rounds contribute, Ethereum's
`0x01` domain is unchanged, and only output lanes 1 through 3 are valid. The full
Keccak API is unchanged. No external implementation was copied or translated.

The original generators are `scripts/bounded_field_vectors.py` and
`scripts/generate_keccak_ternary.py`; both support `--check`. The exact public
fixture is hash pinned in the source inventory. Source digests and mathematical
references are recorded in `licenses/optimization-provenance.json`. Generated
benchmark evidence and comparison projects remain outside distributable archives.
