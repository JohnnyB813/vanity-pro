# Address profiles and wallet formats

Historical validation reports are retained separately. Raw reports are excluded
from release and source ZIPs. The source archive includes the development and
review documents. See [source builds](../README.md#source-builds).

Qualification date: 2026-10-15. All transactions in the validation suite are
synthetic and offline; none were broadcast. A successful SDK signing/import test
qualifies that named format and implementation, not every consumer wallet UI.
The application reports success only after reconstructing private ownership and
independently verifying the saved encrypted wallet.

## Independent import and signing matrix

The separately retained `v0.4-native-interop.json` report records the results,
package versions and public transaction hashes. Public address
fixtures use bip-utils 2.12.2, coincurve 21.0.0 and separate ecosystem SDKs; the
production implementation uses RustCrypto, libsecp256k1 and ed25519-dalek.

| Profile | Independently tested software | Recovery and signing evidence |
|---|---|---|
| Seven EVM EOAs | eth-keyfile 0.10.0, eth-keys 0.8.0 | Web3 V3 import, public address, signed metadata extension, ECDSA signer recovery |
| TRON | tronpy 0.6.2 | Raw key import, exact Base58Check account, signed transfer transaction |
| Bitcoin P2PKH / Litecoin P2PKH / Dogecoin | bip-utils 2.12.2, embit 0.8.0, coincurve 21.0.0 | Correct WIF version/compression, public descriptor, legacy transaction signature |
| Bitcoin / Litecoin P2WPKH | embit 0.8.0, bip-utils 2.12.2 | WIF and wpkh descriptor, witness v0 address, BIP143 spending signature |
| Bitcoin P2TR | embit 0.8.0, coincurve 21.0.0 | tr(WIF) descriptor, parity normalization, TapTweak, BIP341 key-path transaction signature |
| Bitcoin Cash P2PKH | @bitauth/libauth 3.0.0 | WIF import, CashAddr locking script, ALL|FORKID transaction verified by BCH VM; corrupted signature rejected |
| Cosmos Hub | cosmpy 0.12.2 | Raw secp256k1 key, cosmos account derivation, Direct-sign transaction |
| Warthog mainnet | Core 0.8.20 at `54403b8`; Wart Dapp at `9ecf315` | Core native JSON validation, Dapp private-key import and encrypted roundtrip, offline Dapp payment verified by Core; altered payments rejected. [Details and pins](WARTHOG.md). |
| XRP classic | xrpl-py 5.2.0 | Wallet constructed from 00+scalar and compressed public key; Payment signing; seed remains absent |
| Solana | solders 0.29.0 / PyNaCl 1.6.0 | Standard 64-byte keypair import, exact address, signed transfer and verified signature |
| Stellar | stellar-sdk 16.1.0 | Secret StrKey import, exact G account, signed payment |
| Algorand | py-algorand-sdk 2.12.0 | Base64(seed+public) import, exact account, signed payment |

The separately retained `v0.4-bch-spend.json` report records the BCH VM check.
A generic Bitcoin signature test alone does not qualify Bitcoin Cash.

## Key and address rules

New jobs store a typed chain, mainnet network and address type. Secp256k1 jobs use
schema 3. Ed25519 jobs use schema 2. Schema 1 jobs remain Ethereum-only and
preserve their original fingerprint bytes.
Explicit CLI chain overrides must match the stored profile. Settings migrate old
Ethereum preferences to schema 3. The registry uses typed adapters and constants,
not executable cryptographic scripts supplied by users.

Bitcoin-derived addresses use compressed public keys. P2WPKH is witness version 0
with Bech32; P2TR is version 1 with Bech32m. Taproot normalizes the internal public
key to even y before applying tagged TapTweak, and final signing applies the same
private-key normalization and tweak. Native export preserves the internal WIF and
checksummed tr descriptor, so importing software can derive the output key.
No HD derivation path or mnemonic recovery is claimed for a standalone vanity key.
Official pinned BIP341 spending vectors, all three BIP86 address vectors, and the
BIP380 descriptor checksum vector are regression fixtures.

TRON hashes the uncompressed point without its 04 tag using Keccak-256, then adds
version 41 hex and Base58Check. Cosmos Hub is an ordinary compressed secp256k1
Hash160 account with cosmos Bech32; consensus keys and other Cosmos chains are
outside this profile. XRP uses the Ripple alphabet and classic account encoding;
its standalone scalar is **not** a conventional 16-byte family seed. Use the
verified raw-keypair SDK path. X-addresses are not enabled.

Solana, Stellar and Algorand preserve standard independent 32-byte Ed25519 seeds.
They never use public-point offset searches. Solana exports the seed followed by
its public key in the usual 64-byte keypair JSON. Stellar exports the S secret
StrKey. Algorand exports the SDK's 64-byte Base64 private key; it does not label that
string as a mnemonic. Solana PDAs, Stellar muxed/contract accounts and Algorand
application escrows are not ordinary signing accounts and are not enabled.

Warthog uses compressed-public-key Hash160 plus four bytes of single SHA256 of
that payload, encoded as 48 lowercase hex characters. The checksum follows the
40 payload characters, so leading-pattern searches defer checksum work until a
candidate is reported. The Core JSON export preserves a 64-character private key
with leading zeroes and the corresponding compressed public key. The Wart Dapp
`.db` export encrypts that same key using the wallet password. See the separate
[mainnet import and qualification guide](WARTHOG.md).

## Matching and probability

Base58Check prefixes compile into exact public payload intervals, including
checksum-boundary payloads. Bech32/CashAddr compile fixed/version/padding and data
bits; full encoding and checksum comparison validate every returned hit. GPU
filters preserve all legal matches; the independent CPU verifier reconstructs
public points and the complete native address. Prefix and suffix constraints are
combined; impossible version/alphabet/case/padding/checksum combinations fail early.

The UI distinguishes fixed prefixes. Hex input is case-insensitive; Base58 and
Base32 preserve their specified case. Bech32/CashAddr use canonical lowercase.
Solana `SoL` is valid and `Sol` is invalid because lowercase l is absent in Base58.

Exact probabilities use the uniform payload model. They do not guarantee a
completion time. Other estimates use 32,768 independent public samples.
The application makes these samples on demand with OS randomness. It keeps only
public outputs in memory for that process. Native sample seeds and scalars stay
in KeyManager and are cleared after use. Samples do not supply production keys.

Sample estimates use a pointwise Wilson 95% interval. Fewer than 20 matches
suppress the probability and time estimates. Zero sampled matches do not establish
impossibility. These intervals apply to a fixed pattern. They do not provide
simultaneous or adaptive guarantees when users select patterns after inspecting
sample results.

## Primary references

- [BIP173](https://github.com/bitcoin/bips/blob/master/bip-0173.mediawiki), [BIP350](https://github.com/bitcoin/bips/blob/master/bip-0350.mediawiki), [BIP341](https://github.com/bitcoin/bips/blob/master/bip-0341.mediawiki), [BIP86](https://github.com/bitcoin/bips/blob/master/bip-0086.mediawiki), [BIP380](https://github.com/bitcoin/bips/blob/master/bip-0380.mediawiki).
- [TRON accounts](https://developers.tron.network/docs/account), [Litecoin address prefixes](https://litecoin.info/docs/key-concepts/addresses-prefixes), [Dogecoin addresses](https://lib.dogecoin.org/docs/address), [CashAddr](https://documentation.cash/protocol/blockchain/addresses.html).
- [XRPL cryptographic keys](https://xrpl.org/docs/concepts/accounts/cryptographic-keys), [XRPL accounts](https://xrpl.org/docs/concepts/accounts/addresses).
- [RFC8032](https://www.rfc-editor.org/rfc/rfc8032), [Stellar StrKey](https://github.com/stellar/stellar-protocol/blob/master/ecosystem/sep-0023.md), [Algorand keys](https://dev.algorand.co/concepts/accounts/keys-signing/).
