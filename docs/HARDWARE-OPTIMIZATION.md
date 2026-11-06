# Hardware optimization and local qualification

Vanity Pro selects implementations using available instructions, OpenCL capabilities, startup correctness tests, and measurements on the current computer. Product names and driver versions do not grant permission to use an optimization.

The NVIDIA target covers RTX 30 (Ampere), RTX 40 (Ada), and RTX 50 (Blackwell), including laptop models. Optional NVIDIA architecture queries help order tuning candidates. Missing optional queries do not exclude a suitable OpenCL device. OpenCL remains the GPU backend; CUDA is not required.

AMD and Intel x86-64 CPUs use the instructions enabled by both the processor and operating system. Existing SSE2/AVX2 hashing and public affine batching retain portable scalar/library alternatives. Release binaries do not require AVX2 globally. CPU and GPU searches remain separate; an explicit thread budget remains authoritative. Intel hybrid CPUs are measured with the selected worker budget, without an affinity policy.

## Standard 0.4.2 scope

The standard build retains bounded secp256k1 calibration and portable CPU/OpenCL fallbacks.
Ed25519 has one standard SigningKey implementation, so it does not start a tuning worker or claim a calibrated cache.
Its diagnostics use the exact origin `standard Ed25519 implementation`, with no promotion or confirmation pairs.
Custom Ed25519 tables, the extended GPU sweep, manual kernel switches, and stage probes require `--features developer-tools`.
Use a separate developer target directory when building those tools. The desktop and CLI downloads exclude them.

## First use and diagnostics

The selected secp256k1 backend calibrates on first use of a new device/workload combination. Expect approximately 30–60 seconds; an owned worker isolates compiler activity and has a 120-second outer deadline. Calibration uses synthetic inputs and never receives a wallet, password, session, or private secp256k1 key. Ed25519 uses fresh independent seeds inside its existing zeroizing CPU path.

Candidates must pass correctness tests before timing. A challenger is selected only when all five confirmation pairs show at least a 5% gain. Incomplete or inconclusive calibration retains the incumbent. A cryptographic mismatch stops the operation and invalidates the affected performance record.

The GUI shows calibration progress. **Skip tuning** proceeds with the checked incumbent; **Stop** cancels the operation. The GUI Settings view provides one recalibration action for the selected hardware. Diagnostics show the selected engine, hash path, strategy, dispatch size, and configuration origin. CLI users can stop with Ctrl+C.

Validated private caches bind the device identity, usable instructions, driver/compiler/OS, implementation, profile/matching class, strategy, worker budget, and dispatch settings. GPU discovery indices and diagnostic self-test labels are excluded from stable identity. Every selected configuration still passes startup checks, including cache hits. A changed driver or implementation requires fresh calibration. Old tuning files are preserved without inheriting their qualification claims.

```powershell
# Automatic selection, with a private cache in the application's data directory.
.\vanity.exe generate --chain ethereum --prefix 00000 --backend auto

# Explicit CPU calibration; use --checksum-suffix to calibrate encoded suffix matching.
.\vanity.exe tune --chain ethereum --backend cpu --threads 16

# Bounded OpenCL calibration for one saved enumeration strategy.
.\vanity.exe tune --chain ethereum --backend opencl --devices 0 --search-strategy endomorphism-v1

# Reuse an eligible cache or checked defaults without starting calibration.
.\vanity.exe generate --chain ethereum --prefix 00000 --backend opencl --devices 0 --tuning off
```

`--tuning-cache <directory>` sets the private local-selection directory; `--gpu-tuning-cache` remains an alias. `--baseline` remains available for portable diagnostics. Explicit implementation research controls require developer-tools. Benchmark calibration runs before measured windows. Context-free `init` remains hardware-independent and Linear. Existing jobs retain their persisted enumeration strategy when resumed or moved between devices; wallet formats and recovery remain unchanged. New Taproot jobs remain Linear, and Ed25519 continues standard seed-based generation.

## Portable paired benchmark kit

The Python 3.11+ standard-library script `scripts/hardware_benchmark.py` records one selected profile and backend on the current machine. Supply the **CLI executable** (`vanity.exe`), an optional previous CLI, an explicit worker budget, and a new absolute output directory. Pause other searches and substantial CPU/GPU workloads before running it. It starts processes sequentially and does not download anything.

An owned launcher is contained before it may start the command. Windows uses a kill-on-close Job Object, and Linux uses an owned session/process group. Timeout, Ctrl+C, and ordinary completion terminate remaining descendants and join the launcher before another command can start. The kit uses owned handles/groups rather than enumerating or killing processes by name. Windows job inheritance follows [Microsoft's Job Object contract](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects).

```powershell
python scripts/hardware_benchmark.py `
  --candidate C:\VanityCandidate\vanity.exe `
  --baseline C:\VanityPrevious\vanity.exe `
  --backend opencl --threads 16 --device 0 `
  --chain ethereum --out C:\VanityBenchmarks\5060ti-ethereum-auto-01
```

For CPU comparison, use `--backend cpu --threads 16` and omit `--device`. Add `--type` to select another address type, such as `--chain bitcoin --type p2tr`. Every current profile can be selected through its registry entry; Ed25519 profiles require CPU execution. Repeat with a unique output directory for each profile, device, worker budget, or ablation.

Ethereum and the six equivalent EVM profiles measure both 16-zero prefixes and 16-zero suffixes. The other 14 profiles use explicit public prefixes from the first pinned address for each profile in the chain and Warthog test fixtures. Each target contains the fixed format prefix and the next eight address characters. The kit stores these targets directly and does not need the fixtures at runtime. It passes the same target to calibration, candidate, and baseline processes, instead of using the CLI default. These are different workloads; the kit does not infer their performance from Ethereum. Ed25519 targets are public addresses and independent seeds remain private to the generator.

For secp256k1, the candidate first completes calibration into an isolated cache outside the measured windows. Standard Ed25519 instead records its fixed reference implementation without a cache claim; the kit permits this only for the three known Ed25519 profiles and the exact fixed choice. Five alternating paired processes then run eight seconds of warmup followed by one 20-second measured window each. Candidate processes use `--tuning off` and must reuse the same confirmed cached choice. The older baseline receives neither new tuning flag. A missing/incomplete calibration, wrong backend, invalid counter, changed source/binary, or changed choice stops the run while preserving raw evidence.

By default, the comparison covers the old and new Automatic defaults, including their selected enumeration strategies. Older releases may couple that strategy to the CPU model. Use `--strategy linear` or `--strategy endomorphism-v1` in a separate run to compare the same persisted stream and isolate implementation gains. The flag is passed to both binaries. Ed25519 accepts only Linear and continues independent seeds.

The kit calculates aggregate throughput as **the sum of actual evaluations divided by the longest worker window**, rather than summing worker rates measured over different elapsed times. Rates describe evaluated candidates, not globally unique keys. It records every strategy, executable hash, command, version, hardware/registry report, raw stdout/stderr, and result hash. Raw files and the final `summary.json` are created without overwriting existing files. A detected regression beyond 5% in any paired window produces exit code 2; invalid/incomplete evidence produces exit code 1. Successful evidence collection produces exit code 0. With no baseline, the result is explicitly unpaired and makes no comparative qualification claim.

Optionally add `--source-root C:\Path\To\vanity-pro` to bind all exact source-manifest inputs. The kit verifies that snapshot and both executable hashes before and after every process. This binds available source evidence; it does not attest that an independently supplied executable was built from those sources. Without the option, missing source provenance is recorded explicitly. Logs, local caches, temporary outputs, and generated reports remain outside distributable source/release inventories.

## Support and evidence limits

**Capability support** means the available implementation can be selected and tested. **Local calibration** establishes a choice for one machine and workload. **Physical benchmark qualification** requires the five warmed paired 20-second measurements on the actual device. These are separate claims.

Previously accepted RTX 4060/Ryzen 7 5800X measurements remain historical evidence for their recorded source, driver, and settings. They do not establish RTX 5060 Ti/Ryzen 7 9700X, Ampere, other Blackwell/Ada devices, Intel CPUs, or Linux OpenCL performance. Record those combinations as unavailable until their hardware-specific reports exist. Laptop power limits, thermal state, background activity, worker budgets, and drivers can affect results; compare like conditions and retain the raw device information. A faster result on one profile does not qualify all other profiles.

The portability change adds no chains, cryptographic dependencies, CUDA backend, AVX-512 implementation, publishing, or release-version change. Existing encrypted storage, ownership verification, recovery, and public-only GPU computation remain required.
