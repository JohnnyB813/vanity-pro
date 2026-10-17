# v0.2.0 implementation and validation

References to `reports/` below identify audit evidence distributed separately.
Raw reports are excluded from release and source ZIPs; see the
[packaging policy](BUILD.md#build-reproducibility-and-packaging).

The Windows desktop milestone is implemented against `goalv2.md`. The GUI and CLI
share KeyManager, SearchCoordinator, CPU/OpenCL backends, public match verification,
atomic checkpoints and Web3 V3 export. The GUI never invokes/parses the CLI and
contains no private-key arithmetic or alternate key generator.

## Recorded evidence

| Area | Evidence |
|---|---|
| GUI framework/distribution | Native eframe/egui 0.36.2; Windows `VanityPro.exe`, embedded V icon/version resource, statically linked C runtime. The actual window launched and rendered; PE-subsystem test confirms Windows GUI subsystem 2. |
| Prefix and passwords | Actual-widget tests reject empty/nonhex prefixes, accept pasted `0x`, display 1,048,576 expected attempts for five zeros, require password confirmation, mask values and clear transient forms/undo history. |
| Automatic sessions | Nested roots created automatically; UUID folders never overwrite another session; encrypted seed persisted before search. Windows Known Folder lookup is tested. |
| Compute modes | Native CPU workflow passes. Real RTX 4060 automatic/GPU-only/hybrid starts and baseline/optimized equivalence pass. Disabled adapters are filtered before automatic identity deduplication. |
| Live progress/recovery | Bounded public progress channel, 500 ms engine samples and 200 ms UI polling. Pause, resume, stop, shutdown and restart preserve the same public key and increase durable coverage. A failed GPU selection can retry on CPU without replacing its seed. |
| History and export records | Malformed metadata rejected; valid sessions discovered. Previous export records never claim fresh verification. Wallet-password verification compares the complete address; missing wallet files return to Match Found for re-export. |
| Finalization | Actual App widget test enters seed password, reconstructs/verifies, enters a different wallet password and exports through the production picker-result channel. Written encrypted wallet independently decrypts and verifies. One-wallet reservation and no-overwrite guarantees remain intact. |
| Filesystem errors/removal | Invalid settings and file-as-directory errors prevent search; corrupted checkpoints reject; deletion requires typed confirmation and a direct-root-child check and rejects unsafe descendants. |
| Secret handling | Password buffers are not serialized; settings/logs are checked for plaintext test passwords. Logs accept static event descriptions only. KeyManager remains the only production module importing SecretKey. |
| Core regression/static checks | **28 normal Windows tests** pass, including all 19 existing core tests, two actual-widget tests and seven desktop/distribution tests. Four property/fuzz groups use `PROPTEST_CASES=10000`. Clippy with `-D warnings` and formatting pass. |
| Dependencies | Locked dependency audit: **0 vulnerabilities, 0 warnings**, 429 lock entries against the recorded 2026-10-14 RustSec snapshot. Windows package includes actual dependency and bundled font license texts. |

Raw evidence: [Windows tests](reports/v0.2-windows-tests.txt),
[static checks](reports/v0.2-clippy.txt), [GPU startup](reports/v0.2-gpu-startup.txt),
[GPU equivalence](reports/v0.2-gpu-equivalence.txt),
[independent GUI-wallet verification](reports/v0.2-independent-gui-wallet.json),
and [dependency audit](reports/v0.2-dependency-audit.json).

The independent development verifier uses `eth-keyfile 0.8.1` and `eth-keys 0.7.0`
to decrypt a throwaway GUI test wallet, confirm the seed public key and
`(d0 + k) mod n`, compare the full EIP-55 address/pattern and reject a wrong password.
Fixtures use public test passphrases and are never intended for funds. They remain
outside the release ZIP and source inventory.

## Native interaction test limit

The native Windows window launch/render and console-free distribution are verified.
The actual-widget end-to-end test runs the production App and password dialogs;
only the operating-system filename selection is adapted to a test path. This
exercises the same picker-result channel and KeyManager export as native rfd.

The complete physical Windows password/save-dialog interaction was **not finished**.
The Computer Use helper reported stale bounds/input guards and then a physical
Escape stop, including after reconnection. Its guidance requires stopping further
app input. No successful native save-dialog automation is claimed. This remains a
separate validation gate; it must not be confused with the passing widget test.

The earlier hardware qualification limits remain in [COMPATIBILITY.md](COMPATIBILITY.md).
Hosted CI is configured but was not run or published during this task. No new
professional security audit or broad cross-vendor qualification is claimed.
