# Build and deployment

## Standard and research builds

Version 0.4.2 standard builds omit research commands, custom Ed25519 tables, and GPU stage probes.
Use `--features developer-tools` only for research and extended qualification.
Keep a separate `--target-dir target/developer` so research binaries cannot replace release downloads.
The source digest is made at build time; full Rust/Cargo files are not embedded in the application.
Build-time fingerprints bind the compiler, target, flags, active features, and the required implementation sources.

## Windows x64

Install the official Rust MSVC toolchain and Visual Studio Build Tools with the C++
build tools and Windows SDK. Build with `cargo build --release --locked`.
Rust 1.95 or newer is required; 1.99.0 is the validated toolchain.
Double-click `target\release\VanityPro.exe` for the native desktop app; no console
window is attached. Both executables embed icon and version resources and use
the statically linked Microsoft C runtime. The GUI bundles fonts and uses native
OpenGL rendering plus Windows file dialogs. See [GUI usage](GUI.md).
Run `target\release\vanity.exe self-test --backend all`.

For GPUs, the installed NVIDIA, AMD, or Intel driver must provide an OpenCL runtime
and registered ICD. No proprietary driver is bundled. The application dynamically
loads the system OpenCL loader, so CPU mode runs even if it is absent. Do not install
a CUDA Toolkit merely to run this application.

## Linux x64 (Ubuntu/Debian)

Install Rust and native build prerequisites (`build-essential` or an equivalent C
toolchain). Build and run:

```sh
cargo build --release --locked --no-default-features --bin vanity
./target/release/vanity self-test --backend all
./target/release/vanity devices --self-test
```

GPU operation needs the OpenCL ICD loader (`ocl-icd-libopencl1` on Ubuntu/Debian)
and a matching vendor ICD. NVIDIA drivers generally supply their vendor ICD;
AMD/Intel package names and supported models depend on distribution/driver releases.
Install the vendor-supported combination, then validate locally. `clinfo` is useful
as an optional independent runtime diagnostic. CPU mode requires neither loader nor ICD.

The locally cross-built GNU artifact targets glibc 2.31 or newer; CI builds GNU x64
on Ubuntu 24.04. Older Linux environments may need a native build. The application
does not bundle GPU drivers or attempt downloads at runtime.

## Build reproducibility and packaging

Commit/use `Cargo.lock` and build with `--locked`. For disconnected development,
populate Cargo caches or run `cargo vendor --locked` before disconnecting; subsequent
builds can use `--offline`. Distribution binaries are standalone with platform libc
and any optional vendor runtime dependencies. Runtime wallet commands need no network.

```sh
cargo build --release --locked
cargo build --release --locked --no-default-features --bin vanity --target-dir target/cli
python scripts/package_release.py --platform windows --binary target/release/VanityPro.exe
python scripts/package_release.py --platform windows --variant cli --binary target/cli/release/vanity.exe
python scripts/package_release.py --platform linux --binary target/release/vanity
```

Packaging runs offline Cargo metadata, includes dependency license texts and an
inventory, and creates a ZIP plus SHA256 checksums under `artifacts/releases/`.
The Windows desktop package contains only `VanityPro.exe`; the Windows CLI package contains only `vanity.exe`.
The CLI build uses `--no-default-features`. Each variant has its own reviewed dependency notice inventory.
Desktop font license texts remain included. No installer is required.
The Linux packager accepts a previously cross-built binary with `--binary`.
Archives contain no sessions, passwords, keystores, build tools, or validation keys.
Both packagers use exact checked-in inventories in `packaging/`; new source files
must be added explicitly. Public test fixtures are pinned by SHA256. Generated
`docs/reports` evidence and internal goal documents are excluded from release and
source ZIPs. References to raw reports describe separately retained audit evidence.
Unexpected local files never become packaging inputs, and selected recovery-format
payloads are rejected before archive creation.
The platform/variant-specific dependency policies bind the complete notice inventory and
notice hashes to `Cargo.lock`. Dependency updates require reviewing and regenerating
all three policies and their pinned entries in the source/release file manifests.

Every binary ZIP contains a checksummed `PACKAGE.json` identity for its platform and variant.
`python scripts/verify_release.py <archive>` checks bytes, that identity, the exact executable set, the approved inventory,
notices and PE/ELF properties without executing any program. Run the verifier from
a trusted source checkout. Internal checksums detect corruption; authenticate the
publisher with an independently trusted archive digest. Runtime checks are a
separate explicit command against your own trusted build:
`python scripts/smoke_cli.py --binary target/release/vanity.exe` (omit `.exe` on Linux).
The source is licensed MIT; third-party dependencies retain their own license terms.

CI uses pinned Rust 1.99.0, locked dependencies, formatting/clippy/tests on Windows
and Linux, parser properties, and a RustSec audit job. Routine tests use
`cargo test --profile ci --locked` (add `--no-default-features` on Linux).
This profile inherits release optimization and assertion settings, disables cross-crate LTO,
and allows 16 codegen units so every test executable does not pay the distribution
link cost. Standard and research checks share compiled dependencies in `target/ci`;
production binaries remain in `target/release` and `target/cli/release`.
CI caches Cargo downloads, CI build outputs, and the pinned audit executable.
Compiled dependencies are saved even if a subsequent test fails.
The standard CLI smoke test uses the executable built for the integration tests,
avoiding a second build with a different dependency feature set.
Superseded branch runs are cancelled. A `v*` tag or manual workflow run builds
the full release-profile executables and triggers platform artifact packaging.
Version tags also create an unpublished draft release after all checks pass.
Both platform jobs also generate synthetic Warthog exports and verify their
import, unlock, signing, tamper rejection, and merge behavior using the pinned
Wart Dapp reference described in [WARTHOG.md](WARTHOG.md#qualification-and-reproduction).
The dependency job uses `python scripts/audit_dependencies.py`; its one guarded
public-arithmetic exception is explained in [DEPENDENCY-AUDIT.md](DEPENDENCY-AUDIT.md).
These checks do not claim cross-vendor GPU validation. Build outputs/checksums support repeatable provenance;
bit-for-bit reproducibility across different host toolchains is not claimed.

## GitHub releases

The [0.4.2 candidate record](RELEASE-v0.4.2.md) describes this patch and its local verification.

Set the package version in `Cargo.toml` and update `Cargo.lock`, the README, and
versioned documentation as needed. Commit and push the reviewed changes first.
Then tag that commit with exactly `v` followed by the Cargo package version:

```sh
git tag -a v0.4.2 -m "Vanity Pro 0.4.2"
git push origin v0.4.2
```

Use the new version for subsequent releases. Actions rejects a version tag that
differs from `Cargo.toml` before compiling. The workflow tests Windows and Linux,
audits dependencies, builds production executables, smoke-tests the CLIs, and
verifies package contents. Its final job downloads those same artifacts and checks
the tag still points to the tested commit before creating a draft with:

- `vanity-pro-<version>-windows-x64.zip` for the Windows desktop application.
- `vanity-pro-<version>-windows-cli-x64.zip` for the Windows CLI.
- `vanity-pro-<version>-linux-x64.zip` for the Linux CLI.
- One `.sha256` sidecar per ZIP, plus release notes describing the downloads.

The uploader requires the complete six-file inventory and verifies GitHub's stored
asset sizes and SHA256 digests against the checked packages. Only this final job
receives write permission through the temporary `GITHUB_TOKEN`; no personal access
token is needed. Published releases are never replaced by this workflow.

Open the repository's **Releases** page, review the draft notes and downloads, and
select **Publish release** when ready. Downloads inherit repository visibility;
a private repository's releases require repository access.

If the final upload fails, rerun its failed job. A retry repairs an existing draft
without creating another release. An unexpected asset in that draft requires review
before retrying. After publishing, make corrections under a new version tag.
For a full rebuild, use **Actions → Build, test and package → Run workflow** and
select the version tag. A manual run on a branch produces workflow artifacts only.

To independently check all downloaded assets from the matching trusted checkout,
put only the three ZIPs and three sidecars in one directory and run:

```sh
python scripts/release_draft.py --tag v0.4.2 --assets path/to/downloads --verify-only
```
