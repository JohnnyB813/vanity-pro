# Vanity Pro 0.4.2 release candidate

## Changes

- Include encrypted Wart Dapp `.db` export alongside Warthog Core JSON export.
- Fix the four exporter lint failures that stopped both hosted platform jobs.
- Verify exports against Wart Dapp commit `772f55d99d066988927d82cd787ab17be5e6c8c9`
  in Windows and Linux CI. Eight synthetic exports cover leading-zero and
  boundary keys, a finalized search result, independent recovery and signing,
  password/tamper rejection, fresh salts and IVs, and duplicate-safe database merges.
- Refresh version-bound package policies without changing dependency versions.
- Guard the single public-arithmetic dependency advisory exception with reviewed
  source hashes, dependency edges, and feature checks. See
  [the audit rationale](DEPENDENCY-AUDIT.md).

Stored sessions, Vanity Pro encrypted wallets, split-key formats, and search
implementations retain their existing contracts. See [Warthog import](WARTHOG.md)
for the encrypted database and plaintext Core JSON procedures.

## Local verification

Recorded November 5–6, 2026 (America/New_York):

- Rust 1.99.0 formatting and strict Clippy passed for Windows desktop, Windows
  CLI without GUI dependencies, and developer builds. Linux default and developer
  Clippy passed with the GNU x64 target.
- Both Windows Rust suites passed with `PROPTEST_CASES=10000`. Both Linux CPU
  suites passed in the existing pinned native glibc container, using cross-built
  GNU x64 test executables. Hardware-only ignored tests remain separate gates.
- All 50 Python regressions passed normally and under `python -O` on Windows.
- The pinned Wart Dapp importer recovered and signed with all eight synthetic
  exports. Wrong passwords and modified encrypted tokens were rejected; repeated
  imports preserved existing wallets and repeated exports used fresh salts and IVs.
- Native Windows interaction verified Warthog selection, session creation,
  pause/resume with increasing counters, encrypted wallet save/readback, the
  address-copy gate, Wart Dapp database export, restored session history, and the
  required fresh wallet check after restarting the program. The tested desktop
  executable had no companion CLI and used an isolated data directory.
- The database exported through the native GUI was independently imported,
  unlocked, and used to sign an offline message with the pinned Wart Dapp code.

Detailed logs, binary identities, and synthetic fixtures are retained under
`artifacts/v0.4.2-validation/` in the development checkout and excluded from
distributable archives. Local Windows CLI smoke checks reported version 0.4.2 and
all 21 profiles. Hosted CI results are separate from these local checks.

The local Linux cross-build removes Windows SDK search paths from its build
environment. Zig emits a deprecated linker optimization warning; the resulting
test executables run successfully in the Linux container.

## Remaining coverage

AMD, Intel, multiple physical GPUs, and Linux vendor-GPU execution retain the
qualification limits in [COMPATIBILITY.md](COMPATIBILITY.md). This patch does not
add hardware qualification or make new throughput claims. The native wallet test
uses synthetic data and makes no node connection or transaction broadcast.

Release archives must pass the inventory, dependency notice, checksum, and
executable verification in [BUILD.md](BUILD.md#build-reproducibility-and-packaging)
before publication. The existing `v0.4.1` draft predates the encrypted Wart Dapp
export; use a new `v0.4.2` tag for this candidate.
