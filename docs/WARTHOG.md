# Warthog mainnet

Select **Warthog** in the desktop blockchain selector, or use:

```powershell
.\vanity.exe generate --chain warthog --prefix 00000 --backend auto
```

CPU and OpenCL GPU modes are separate; Automatic prefers a validated GPU and
falls back to CPU when none is available. The profile is an ordinary mainnet
secp256k1 account. Mining, DeFi/testnet, mnemonics and transaction broadcasting
are outside this profile.

The address is 48 lowercase hexadecimal characters without a version byte or
`0x`: 40 characters of RIPEMD160(SHA256(compressed public key)), then eight checksum
characters from the first four bytes of **single** SHA256(payload). Uppercase
patterns are normalized to lowercase. Prefix and suffix lengths together must
not exceed 48. Non-hexadecimal input and `0x` are rejected.

For prefixes within the first 40 characters, CPU and GPU workers match payload
nibble masks and defer checksum computation and full encoding until a hit is
reported. Suffixes include checksum positions and require checksum validation;
payload masks run first. A prefix that determines all payload bits validates any
specified checksum once during pattern compilation. Complete valid addresses
have 160 bits of payload difficulty. Prefix-only difficulty is exact under the
uniform payload model; checksum-dependent estimates use the existing bounded
public sample and suppress sparse estimates. Measured rates depend on the pattern.

## Encrypted storage and native import

Finalize and verify the encrypted wallet using the normal password prompts.
Choose **Export Native Import File...** or explicitly run:

```powershell
.\vanity.exe export-native --wallet .\encrypted-wallet.json --out .\warthog-native.json
```

The native file contains a plaintext private key. Owner-only storage and
no-overwrite protections still apply. Its exact Core-compatible fields are
`address` (48 hex characters), `privateKey` (64), and `publicKey` (66, compressed).
Leading zeroes in the private key are preserved.

For the qualified mainnet Core CLI, select this JSON as the wallet file:

```sh
./wart-wallet -a -f ./warthog-native.json
```

This reads and validates the keypair and prints its receiving address without
contacting a node. Confirm it equals Vanity Pro's verified address. Core also
checks that all three native fields agree. In Wart Dapp, choose the wallet
selection screen's **private key** import workflow and enter the `privateKey`
field, preserving all 64 hex characters. Set the Dapp's wallet password and confirm
the receiving address. No mnemonic is generated.

## Qualification and reproduction

The target is mainnet Core 0.8.20 revision
`54403b863c2cbd47da2e1414a0362a4c8bf01a03` and Wart Dapp revision
`9ecf315d5faffd18bd4b974e777be6205f68f29a`. Current documentation also describes
DeFi wallets; its official SDKs target the DeFi testnet API. Compatibility here
is qualified against these pinned mainnet implementations.

Four synthetic wallets, including scalar 1 with leading zeroes, opposite public-key
parity, the last valid scalar, and an actual CPU search result passed independent
encrypted recovery, Core JSON import, and the actual Dapp private-key import and
encrypted-storage helpers. The Dapp signed offline mainnet payments; an adapter
linked to unchanged Core `PaymentCreateMessage` verified them and rejected altered
amounts. Core rejected inconsistent native keypairs. No transaction was broadcast.

`tests/fixtures/warthog.json` contains eight public vectors with pinned provenance
and a SHA256 entry in the source inventory. `scripts/validate_warthog_wallets.py`
requires the exact Dapp helper hash. `tests/reference/warthog_payment.cpp` is the
small public-transaction adapter for Core verification. Use only synthetic exports
and run qualification with networking disabled:

```sh
cargo test --release --test warthog
# Physical GPU coverage and separate public performance measurements:
cargo test --release --test warthog warthog_gpu -- --ignored --nocapture
cargo test --release --test warthog warthog_benchmark -- --ignored --nocapture
# Independent imports (requires the pinned reference builds and test dependencies):
python scripts/validate_warthog_wallets.py --dapp-source /reference/utils.py qualify \
  --fixtures /synthetic --core-wallet /reference/wart-wallet \
  --core-payment-verifier /reference/payment-verifier --out /evidence/interop.json
```

The ignored library test `write_warthog_interop_fixtures` writes test-only exports
to an explicitly supplied `VANITY_WARTHOG_FIXTURES` directory. Its fixed password
is public test data. Never use its keys for funds. Synthetic private exports and
raw generated evidence are excluded from both source and release archives.

## Measured results and coverage

Validation date: 2026-10-15. Windows x64, Ryzen 7 5800X (16 logical processors),
RTX 4060 8 GiB, driver 610.88; Rust 1.99.0 release integration harness. Three
3-second measurements followed a one-second warmup for each workload, with builds
and other tests idle. CPU rates sum aligned worker rates; GPU uses one device.

| Workload | CPU candidates/s | RTX 4060 candidates/s |
|---|---:|---:|
| Payload-only prefix (40 zeroes) | 3,618,754 | 466,557,374 |
| Checksum-only suffix (eight zeroes) | 3,229,521 | 366,502,067 |

These are medians of actual completed public candidate evaluations, including
point enumeration, Hash160 and the required matching work. The suffix workload
also computes the checksum and hex encoding on every candidate. Returned hits
still undergo host verification. Password derivation, encryption and one-time
finalization are outside the timed intervals. Rare benchmark targets avoid frequent
hit-reporting overhead; these figures do not promise a particular search duration.

The CPU benchmark uses 16 workers with batches of 32,768. GPU settings are
recurrence, fast field, inversion width 255, work group 64, 4,194,304 lanes and
batch size, interleaved inversion, and zero-microsecond polling. The ignored
`warthog_benchmark_prefix_and_checksum` test reproduces both workloads using the
production compute implementations. Existing CLI/desktop benchmarks use the
prefix path; the integration harness measures checksum suffixes separately.

Windows release tests passed 61 cases, with 14 explicitly ignored hardware or
fixture cases in the default run. Linux GNU x64 release tests passed 51, with 13
ignored. Formatting and strict Clippy passed for both targets; nine Python packaging
regressions passed normally and under optimization on both platforms. The Linux
binary was cross-built with Zig and executed in a native Linux container. Its
cross-linker emitted a deprecated optimization-setting warning; build and execution
succeeded. No hosted CI result is claimed.

Explicit RTX 4060 hardware tests passed Jacobian and affine mode at width 16 and
recurrence widths 16, 32, 64, 128, 255, 256, 512 and 1024 (327.55 seconds). They check
checksum suffixes, payload/checksum boundaries, full-address targets, startup
validation and cancellation. Portable-field Jacobian/recurrence and an actual GPU
search, encrypted finalization, readback and native export also passed (59.14 seconds).
The GUI harness exercised Warthog's production password/finalize/verify/export flow.

AMD, Intel, multiple physical GPUs, and Linux vendor-GPU execution remain hardware
verification gaps. Wart Dapp qualification uses its actual import/encryption/signing
helpers; it does not claim an interactive test of every wallet release. Raw
measurements, public import proofs, test logs, candidate archive verification and
binary digests are retained separately under `artifacts/warthog-validation/` in the
development checkout and are excluded from distributable archives.

References: [address rules](https://docs.warthog.network/developers/integration/wallets/),
[Core CLI wallet](https://docs.warthog.network/guides/wallet/cli/),
[Wart Dapp import](https://docs.warthog.network/guides/wallet/wart-dapp/),
[SDK scope](https://docs.warthog.network/developers/sdks/),
[pinned Core](https://github.com/warthog-network/core/tree/54403b863c2cbd47da2e1414a0362a4c8bf01a03),
[pinned Dapp](https://github.com/warthog-network/wart-dapp/tree/9ecf315d5faffd18bd4b974e777be6205f68f29a).
