# v0.4 key custody review and remediation

References to `reports/` below identify audit evidence distributed separately.
Raw reports are excluded from release and source ZIPs; see the
[packaging policy](BUILD.md#build-reproducibility-and-packaging).

The completed Codex Security Standard review covered src/key_manager/multichain.rs
with supporting storage/model/CLI/GUI code as context. It used an independent full
file reviewer, an architecture reviewer and focused custody investigation. This
was a source-backed static review, not an external audit or a repository-wide scan.
The selected Daybreak model was unavailable; the configured general model performed
the review. One medium finding survived validation.

The immutable [generated audit report](reports/v0.4-key-custody-security.md) describes
the **pre-remediation** source snapshot. Original scan ID:
051f82dc-8def-4ef3-a5f2-55f5f5ec8839. It was sealed successfully on 2026-10-15.

## Resolved receiving-address authenticity issue

A public checkpoint carries an unkeyed integrity checksum. Before the fix,
Ed25519 resume unlocked the original session seed but returned an existing public
candidate before authenticating the separate winning hit. A tampered copied backup
could supply an attacker-owned valid matching address; CLI/GUI presentation could
encourage using it before finalization. Finalization already authenticated the hit
and rejected a mismatch, so the audit did not establish a forged successful wallet
export, password compromise, or bypass of protected live local storage.

The release implementation removes that early return. It authenticates the sealed
hit, compares profile/role/job and encryption parameters, verifies the derived
public address and compares the exact saved candidate. Missing-hit candidates fail.
CLI candidate text instructs ownership verification. GUI candidate and reopened
export state cannot copy an address until the encrypted wallet is privately
verified in that run. This keeps public format/pattern validation distinct from
proof of private custody.

Regression tests exercise both forged-checkpoint cases (missing hit and a different
authentic hit), incorrect passwords, genuine durable-hit recovery after interrupted
public writes, encrypted finalization, GUI copy disabled before verification and
after reload, and copy enabled after correct wallet verification. The full Windows
and Linux test logs are linked from the acceptance report. These are implementation
regressions after the sealed static review; the original report is preserved and
has not been rewritten to claim a second audit.

## Structural follow-up assessment

The appropriate release change is local authentication plus the UI verification
state guard. A later typed OwnedAddress returned only from KeyManager could make
misuse harder across new CLI/GUI features; it would need to cover restored receipts,
verification failure and state resets consistently. Process isolation could further
contain hostile native components, but is a separate architecture with IPC and
secret-lifetime costs and would not replace current address authentication. Neither
redesign is claimed as implemented or required to resolve this demonstrated path.

Measured review usage (workbench aggregate, including cached context): 19,011,289
total tokens; 18,954,084 input; 18,525,952 cached input. This is tool-reported usage,
not a monetary cost estimate or a fresh-token count.
