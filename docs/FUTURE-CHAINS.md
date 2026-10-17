# Future chains and Ed25519 GPU feasibility

Research date: 2026-10-15. These profiles are deliberately absent from the release
registry. The following are implementation inferences from primary specifications;
none is a claim of completed wallet interoperability.

| Candidate | Required separate design and feasibility gate |
|---|---|
| Polkadot / Kusama | Default sr25519 keypair and network-specific SS58 handling; also distinguish Ed25519/ECDSA account rules. Prove native key backup/import and signed extrinsic verification before exposing either network. [Polkadot account guide](https://docs.polkadot.com/chain-interactions/accounts/create-account/). |
| Cardano | Extended Ed25519 HD derivation, payment/staking credential composition and address type. A conventional Ed25519 seed adapter does not establish CIP1852 wallet recovery. Prove enterprise/base address and transaction witness recovery separately. [CIP1852](https://cips.cardano.org/cip/CIP-1852). |
| Monero | Separate spend/view keys, scalar and subaddress derivation, privacy-specific encoding and recoverable wallet seed. Prove scanning and spending, not just public-address construction. [Monero research](https://www.getmonero.org/library/Zero-to-Monero-2-0-0.pdf). |
| Zcash | Choose an explicitly scoped receiver type; shielded and unified addresses require their own key/recovery model. Transparent P2PKH similarity does not qualify shielded recovery. [ZIP316](https://zips.z.cash/zip-0316), [wallet guidance](https://zips.z.cash/zip-0315). |
| Tezos | Distinguish tz1 Ed25519, tz2 secp256k1 and further signature schemes; implement native secret-key encoding, reveal operation and signed transaction recovery. [Octez account rules](https://octez.tezos.com/docs/active/accounts.html). |
| Sui | Scheme flag plus public-key address hashing, native private-key encoding and intent-aware transaction signing. Reuse an approved key family only after those chain rules pass SDK checks. [Sui authentication](https://www.docs.sui.io/develop/transactions/transaction-auth/auth-overview). |
| Aptos | Authentication-key hashing and signature-scheme serialization, account/address relationship and rotation. Verify native account import and transaction authentication; a rotated account address is not simply the current public key. [Aptos accounts](https://aptos.dev/network/blockchain/accounts). |

## Ed25519 acceleration decision

The released strategy generates independent OS-random standard seeds with
ed25519-dalek inside KeyManager-owned CPU threads. Entropy is batched, the password
KDF is derived once per active search, public prefix matching avoids unnecessary
encoding, and only a winning encrypted seed crosses the custody boundary. A seed
can reconstruct a normal wallet after import. No private seed, expanded scalar,
nonce or password is sent to OpenCL.

An arbitrary Ed25519 public-key offset generally has no known standard seed
preimage. Faster public scalar enumeration would therefore fail the native wallet
recovery requirement. It is rejected for these account profiles.

A GPU that hashes/prunes seeds or multiplies their secret scalars would place
private material inside the vendor runtime and device memory, breaking the current
public-only GPU boundary. Encrypting that material in transit does not remove the
exposure during GPU execution. It is not enabled.

Public-only encoding/filter offload could preserve the boundary after CPU keypair
generation, but CPU scalar multiplication would still dominate and host transfers
could exceed the saved encoding work. This is a hypothesis to measure, not an
implemented speedup. A future experiment must use bounded public batches, retain
seeds exclusively in KeyManager, encrypt and verify each hit, independently import
all recovered native keypairs, measure whole candidate evaluations, and reject any
change exposing secret buffers. Until that evidence exists CPU-only is the qualified
Ed25519 backend.
