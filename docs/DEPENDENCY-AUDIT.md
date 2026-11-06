# Dependency audit and the public arithmetic boundary

CI runs `python scripts/audit_dependencies.py`. It checks the reviewed boundary
below before invoking Cargo Audit with exactly one advisory exception. All other
vulnerability findings still fail the audit. The wrapper has a `--check-only`
option for validating the boundary without fetching advisories.

## RUSTSEC-2026-0387

The [upstream advisory](https://rustsec.org/advisories/RUSTSEC-2026-0387.html)
describes timing variability in `crypto-bigint` operations on secret integers.
The lockfile includes version 0.5.5 through `k256` 0.13.4 and `elliptic-curve`
0.13.8. The affected dependency remains present; the exception is a scoped
non-actionability assessment, not a claim that this version has been patched.

Static review of revision `18edd28ac0cee7d18b8d084c150548d76649234f` found:

- The only `k256` API import is `FieldElement` in
  [public_batch.rs](../src/backend/public_batch.rs). Its inputs are serialized
  `secp256k1::PublicKey` coordinates, generator constants, and public candidate
  positions. Its inversions and exceptional-point branches already operate on
  public values.
- The production caller in [cpu.rs](../src/backend/cpu.rs) supplies the initial
  public point and range from the public search job. No private scalar, seed,
  password, or signing nonce enters this API.
- [KeyManager](../src/key_manager.rs) and its
  [multi-chain implementation](../src/key_manager/multichain.rs) use the separate
  `secp256k1::SecretKey` implementation for private secp256k1 operations, and
  `ed25519-dalek` for private Ed25519 operations.
- Default `k256` features are disabled. Only `arithmetic`, `expose-field`, and
  `std` are enabled; its signing and key-exchange features are absent.

The advisory's secret-integer precondition is therefore absent from this
product's `k256` path. This conclusion is static and specific to the reviewed
source and dependency configuration. It is not a side-channel measurement or a
full security audit.

## Conditions enforced before allowing the exception

[public-arithmetic-audit.json](../packaging/public-arithmetic-audit.json) records
the reviewed dependency versions, reverse dependency edges, and source hashes.
The wrapper rejects changed `k256` features or aliases, additional dependency
consumers, new Rust source consumers, and changes to any reviewed custody or
public-worker file. A failure requires fresh review of the boundary before
updating this policy. Regression tests exercise those rejection cases.

The exception is passed to Cargo Audit only after those checks succeed. The
repository does not configure a blanket Cargo Audit ignore list.

## Upgrade path

`k256` 0.14.0 removed the `expose-field` feature and exported `FieldElement` API
used by this implementation. A drop-in version bump cannot preserve the current
public affine worker. Replacing that field backend needs independent arithmetic,
address, recovery, and performance qualification. Remove the exception once the
affected dependency is removed or replaced with a patched implementation.

Reference: [k256 0.14.0 manifest](https://github.com/RustCrypto/elliptic-curves/blob/k256/v0.14.0/k256/Cargo.toml).
