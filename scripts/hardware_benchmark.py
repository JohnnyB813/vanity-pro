"""Sequential, public-only hardware qualification for explicitly supplied CLI binaries.

No downloads, wallets, sessions, or private exports. Each subprocess is owned,
bounded, and joined before another starts. Raw evidence is never overwritten.
"""
import argparse
import datetime
import hashlib
import json
import math
import os
from pathlib import Path
import signal
import statistics
import subprocess
import sys
import time

EVM = {"ethereum", "bnb", "polygon", "arbitrum", "optimism", "base", "avalanche"}
# First pinned public addresses in chains-v4.json and warthog.json: fixed
# format prefix plus eight payload characters. Keep the kit independent of fixtures.
PUBLIC_PREFIXES = {
    ("tron", "mainnet", "eoa"): "TMVQGm1qA",
    ("bitcoin", "mainnet", "p2pkh"): "1BgGZ9tcN",
    ("bitcoin", "mainnet", "p2wpkh"): "bc1qw508d6qe",
    ("bitcoin", "mainnet", "p2tr"): "bc1pmfr3p9j0",
    ("litecoin", "mainnet", "p2pkh"): "LVuDpNCSS",
    ("litecoin", "mainnet", "p2wpkh"): "ltc1qw508d6qe",
    ("dogecoin", "mainnet", "p2pkh"): "DFpN6QqFf",
    ("bitcoin-cash", "mainnet", "cashaddr"): "bitcoincash:qp63uahgr",
    ("cosmos", "mainnet", "account"): "cosmos1w508d6qe",
    ("xrp", "mainnet", "classic"): "rBgGZ9tc4",
    ("solana", "mainnet", "ed25519"): "4zvwRjXU",
    ("stellar", "mainnet", "ed25519"): "GA5WUJ54Z",
    ("algorand", "mainnet", "ed25519"): "HNVCPPGO",
    ("warthog", "mainnet", "account"): "751e76e8",
}
STRATEGIES = {"linear", "endomorphism-v1"}
WINDOWS = 5
SECONDS = 20
WARMUP = 8
LAUNCHER = "--internal-owned-launcher"


def is_windows():
    return os.name == "nt"


class WindowsJob:
    """Owned kernel handle; no PID enumeration or process-name matching.

    Layouts/API contracts: Microsoft JOBOBJECT_EXTENDED_LIMIT_INFORMATION and
    JOBOBJECT_BASIC_ACCOUNTING_INFORMATION. Children inherit job membership.
    """
    def __init__(self):
        import ctypes
        from ctypes import wintypes
        self.ctypes = ctypes
        self.dll = ctypes.WinDLL("kernel32", use_last_error=True)

        class Limits(ctypes.Structure):
            _fields_ = [("process_time", ctypes.c_int64), ("job_time", ctypes.c_int64),
                ("flags", wintypes.DWORD), ("min_working_set", ctypes.c_size_t),
                ("max_working_set", ctypes.c_size_t), ("active_limit", wintypes.DWORD),
                ("affinity", ctypes.c_size_t), ("priority", wintypes.DWORD), ("scheduling", wintypes.DWORD)]

        class Io(ctypes.Structure):
            _fields_ = [(name, ctypes.c_uint64) for name in ("reads", "writes", "other", "read_bytes", "write_bytes", "other_bytes")]

        class Extended(ctypes.Structure):
            _fields_ = [("limits", Limits), ("io", Io), ("process_memory", ctypes.c_size_t),
                ("job_memory", ctypes.c_size_t), ("peak_process", ctypes.c_size_t), ("peak_job", ctypes.c_size_t)]

        class Accounting(ctypes.Structure):
            _fields_ = [(name, ctypes.c_int64) for name in ("user", "kernel", "period_user", "period_kernel")] + [
                (name, wintypes.DWORD) for name in ("faults", "total", "active", "terminated")]

        self.accounting = Accounting
        signatures = {
            "CreateJobObjectW": ([ctypes.c_void_p, wintypes.LPCWSTR], wintypes.HANDLE),
            "SetInformationJobObject": ([wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD], wintypes.BOOL),
            "AssignProcessToJobObject": ([wintypes.HANDLE, wintypes.HANDLE], wintypes.BOOL),
            "QueryInformationJobObject": ([wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p], wintypes.BOOL),
            "TerminateJobObject": ([wintypes.HANDLE, wintypes.UINT], wintypes.BOOL),
            "CloseHandle": ([wintypes.HANDLE], wintypes.BOOL),
        }
        for name, (arguments, result) in signatures.items():
            function = getattr(self.dll, name)
            function.argtypes, function.restype = arguments, result
        self.handle = self.dll.CreateJobObjectW(None, None)
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())
        limits = Extended()
        limits.limits.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not self.dll.SetInformationJobObject(self.handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
            error = ctypes.WinError(ctypes.get_last_error())
            self.close()
            raise error

    def assign(self, child):
        # CPython's Popen owns this Windows process handle for its entire lifetime.
        if not self.dll.AssignProcessToJobObject(self.handle, int(child._handle)):
            raise self.ctypes.WinError(self.ctypes.get_last_error())

    def active(self):
        value = self.accounting()
        if not self.dll.QueryInformationJobObject(self.handle, 1, self.ctypes.byref(value), self.ctypes.sizeof(value), None):
            raise self.ctypes.WinError(self.ctypes.get_last_error())
        return value.active

    def terminate(self):
        if not self.dll.TerminateJobObject(self.handle, 1):
            raise self.ctypes.WinError(self.ctypes.get_last_error())

    def close(self):
        if self.handle:
            self.dll.CloseHandle(self.handle)
            self.handle = None


class OwnedProcess:
    """Gate command launch until an owned job/session contains the launcher.

    The launcher stays alive after command exit until cleanup, keeping the POSIX
    process-group leader's PID reserved. Cleanup signals only that owned group.
    """
    def __init__(self, command, stdout, stderr, status):
        self.command, self.status = command, status
        require(not status.exists(), "launcher status already exists")
        self.job = WindowsJob() if is_windows() else None
        self.child = None
        self.assigned = False
        try:
            self.child = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), LAUNCHER],
                stdin=subprocess.PIPE, stdout=stdout, stderr=stderr,
                creationflags=0x08000000 if is_windows() else 0,
                start_new_session=not is_windows())
            if self.job:
                self.job.assign(self.child)
                self.assigned = True
            payload = json.dumps({"command": command, "status": str(status)}).encode("utf-8") + b"\n"
            require(len(payload) <= 65_536, "launcher command exceeds bound")
            self.child.stdin.write(payload)
            self.child.stdin.flush()
        except BaseException:
            self.close()
            raise

    def wait(self, timeout):
        started = time.monotonic()
        while time.monotonic() - started < timeout:
            if self.status.is_file():
                require(self.status.stat().st_size <= 4096, "invalid launcher status size")
                try:
                    result = json.loads(self.status.read_text(encoding="utf-8"))
                except json.JSONDecodeError:
                    # The exclusive status file may be observed before its final write.
                    time.sleep(.01)
                    continue
                require(set(result) == {"returncode"} and type(result["returncode"]) is int, "invalid launcher status")
                return result["returncode"]
            time.sleep(.02)
        raise subprocess.TimeoutExpired(self.command, timeout)

    def close(self):
        if self.child is None:
            if self.job:
                self.job.close()
            return {"method": "not started", "active_processes": 0}
        child, self.child = self.child, None
        cleanup = {"method": "Windows owned job" if self.job else "POSIX owned session/group"}
        try:
            if self.job and not self.assigned:
                # Assignment failed before the gate was opened: the command has
                # never started. Kill only the blocked launcher's owned handle.
                child.kill()
                cleanup["active_processes"] = 0
            elif self.job:
                self.job.terminate()
                deadline = time.monotonic() + 10
                while self.job.active() and time.monotonic() < deadline:
                    time.sleep(.01)
                cleanup["active_processes"] = self.job.active()
                require(cleanup["active_processes"] == 0, "owned job still has active descendants")
            else:
                # The launcher has not been reaped and its PID cannot be reused.
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            child.wait(timeout=10)
            return cleanup
        finally:
            if child.stdin:
                child.stdin.close()
            if self.job:
                self.job.close()  # kill-on-close also covers a cleanup failure.


def owned_launcher():
    message = sys.stdin.buffer.readline(65_537)
    require(len(message) <= 65_536 and message.endswith(b"\n"), "invalid launcher request")
    payload = json.loads(message)
    require(set(payload) == {"command", "status"}, "invalid launcher fields")
    command = payload["command"]
    require(isinstance(command, list) and 1 <= len(command) <= 256
            and all(isinstance(part, str) for part in command), "invalid launcher command")
    status = absolute_path(payload["status"])
    try:
        child = subprocess.Popen(command, stdin=subprocess.DEVNULL,
            creationflags=0x08000000 if is_windows() else 0)
        code = child.wait()
    except Exception:
        code = 1
    write_json(status, {"returncode": code})
    # Parent terminates the complete job/group. Never exit early and permit the
    # POSIX group identifier to be reused before the parent performs cleanup.
    while sys.stdin.buffer.read(1):
        pass
    return 0


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(path):
    with path.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256")
    return digest.hexdigest()


def absolute_path(value):
    path = Path(value)
    require(path.is_absolute(), "paths must be absolute")
    require(not str(path).startswith(("\\\\", "//")), "network/device paths are unsupported")
    for component in reversed((path, *path.parents)):
        try:
            metadata = component.lstat()
        except FileNotFoundError:
            continue
        require(not component.is_symlink() and not getattr(metadata, "st_file_attributes", 0) & 0x400,
                "symlink/reparse paths are unsupported")
    return path


def write_json(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as output:
        json.dump(value, output, indent=2, allow_nan=False)
        output.write("\n")


def create_output(path):
    path = absolute_path(path)
    path.mkdir(parents=True, exist_ok=False)
    return path


def source_snapshot(root):
    if root is None:
        return {"state": "unavailable", "build_attestation": False, "files_sha256": {}}
    root = absolute_path(root)
    manifest = root / "packaging/source-files.json"
    policy = json.loads(manifest.read_text(encoding="utf-8"))
    require(policy.get("schema") == 1 and isinstance(policy.get("files"), list), "invalid source inventory")
    files = {}
    for item in policy["files"]:
        name = item.get("path", "")
        require(isinstance(name, str) and name and "\\" not in name, "invalid source path")
        relative = Path(name)
        require(not relative.is_absolute() and ".." not in relative.parts, "source path escape")
        require(name.casefold() not in {entry.casefold() for entry in files}, "duplicate source path")
        path = absolute_path(root / relative)
        require(path.is_file(), "source input missing: " + name)
        files[name] = sha(path)
    return {"state": "selected source snapshot; not proof of binary build provenance",
            "build_attestation": False, "root": str(root), "manifest_sha256": sha(manifest),
            "files_sha256": files}


def integer(value, label):
    require(type(value) is int and 0 < value <= 2**64 - 1, "invalid " + label)
    return value


def positive(value, label):
    require(type(value) in (int, float) and math.isfinite(value) and value > 0, "invalid " + label)
    return value


def measured_rate(report, backend, threads, seconds=SECONDS):
    """Total complete evaluations / slowest worker's measured wall interval."""
    require(report.get("backend") == backend, "reported backend differs from requested backend")
    require(type(report.get("runs")) is int and report["runs"] == 1, "expected exactly one measured window")
    require(report.get("measurement_seconds") == seconds, "wrong measurement duration")
    workers = report.get("measurements")
    require(isinstance(workers, list) and len(workers) == (threads if backend == "cpu" else 1),
            "missing or unexpected workers")
    count, elapsed, names, streams = 0, [], set(), []
    for worker in workers:
        name = worker.get("device")
        require(isinstance(name, str) and name not in names, "invalid/duplicate worker identity")
        names.add(name)
        cpu = name.startswith(("cpu:", "trusted-ed25519-cpu:"))
        require(cpu if backend == "cpu" else name.startswith("opencl:"), "mixed/incorrect execution backends")
        runs = worker.get("runs")
        require(isinstance(runs, list) and len(runs) == 1, "invalid worker windows")
        run = runs[0]
        evaluations = integer(run.get("candidates"), "evaluation count")
        duration = positive(run.get("seconds"), "worker duration")
        require(duration >= seconds, "worker stopped before its measured window ended")
        reported_rate = positive(run.get("per_second"), "worker rate")
        require(math.isclose(reported_rate, evaluations / duration, rel_tol=1e-9, abs_tol=1e-6),
                "worker rate/counter mismatch")
        count += evaluations
        require(count <= 2**64 - 1, "aggregate evaluation count overflow")
        elapsed.append(duration)
        if name.startswith("trusted-ed25519-cpu:"):
            strategy = "independent-ed25519-seeds"
            require(evaluations % 32 == 0, "incomplete Ed25519 microbatch")
        else:
            diagnostics = worker.get("diagnostics", {})
            strategy = diagnostics.get("search_strategy")
            require(strategy in STRATEGIES, "missing/invalid enumeration strategy")
            width = diagnostics.get("candidate_family_width")
            require(type(width) is int and width in (1, 3, 6), "invalid transformation family width")
            require((width == 1) == (strategy == "linear"), "strategy/family mismatch")
        streams.append(strategy)
    require(len(set(streams)) == 1, "workers used different enumeration strategies")
    return {"evaluated": count, "seconds": max(elapsed), "per_second": count / max(elapsed),
            "strategy": streams[0], "workers": sorted(names)}


def profile_from_registry(registry, chain, address_type):
    require(isinstance(registry, list), "invalid chain registry")
    candidates = [row for row in registry if row.get("profile", {}).get("chain") == chain
                  and (address_type is None or row["profile"].get("address_type") == address_type)]
    require(candidates, "requested chain/type is absent from the binary registry")
    # Registry order is the application's documented default address-type order.
    return candidates[0]


def benchmark_arguments(args, profile, pattern_class, output, *, candidate, calibrate=False):
    command = ["benchmark", "--backend", args.backend, "--chain", profile["chain"],
               "--type", profile["address_type"], "--threads", str(args.threads),
               "--seconds", "0.1" if calibrate else str(SECONDS), "--warmup", "0" if calibrate else str(WARMUP),
               "--runs", "1", "--out", str(output)]
    if args.backend == "opencl":
        command += ["--devices", str(args.device)]
    if profile["chain"] in EVM:
        command += ["--suffix" if pattern_class == "suffix" else "--prefix", "0" * 16]
    else:
        prefix = PUBLIC_PREFIXES.get((profile["chain"], profile["network"], profile["address_type"]))
        require(prefix is not None, "no public benchmark prefix for this profile")
        command += ["--prefix", prefix]
    if args.strategy:
        command += ["--search-strategy", args.strategy]
    if candidate:
        command += ["--tuning", "auto" if calibrate else "off", "--tuning-cache", str(args.out / "calibration-cache")]
    return command


STANDARD_ED_ORIGIN = "standard Ed25519 implementation"
STANDARD_ED_CHOICE = {"strategy": "linear", "cpu_engine": "reference", "hash_mode": "scalar",
                      "ed_table": "reference", "gpu_tuning": None}


def fixed_standard_ed(profile, backend, claim):
    return (backend == "cpu" and profile.get("chain") in {"solana", "stellar", "algorand"}
            and profile.get("address_type") == "ed25519" and profile.get("network") == "mainnet"
            and claim.get("origin") == STANDARD_ED_ORIGIN
            and claim.get("choice") == STANDARD_ED_CHOICE
            and claim.get("locally_calibrated") is False and claim.get("promoted") is False
            and "pairs" in claim and claim["pairs"] is None)


def selection_kind(profile, backend, claim):
    if claim.get("origin") == STANDARD_ED_ORIGIN:
        require(fixed_standard_ed(profile, backend, claim), "inconsistent fixed standard Ed25519 claim")
        return "fixed standard Ed25519"
    require(claim.get("locally_calibrated") is True,
            "calibration did not finish confirmation; retained raw evidence, no qualification claimed")
    return "confirmed local calibration"


def measured_selection(profile, backend, claim, choice, kind):
    if kind == "fixed standard Ed25519":
        require(fixed_standard_ed(profile, backend, claim) and claim.get("choice") == choice,
                "measured candidate changed the fixed standard Ed25519 implementation")
    else:
        require(claim.get("origin") == "validated local calibration cache"
                and claim.get("locally_calibrated") is True and claim.get("choice") == choice,
                "measured candidate did not reuse the confirmed calibration choice")


class Recorder:
    def __init__(self, output, executables, snapshot):
        self.output, self.executables, self.snapshot = output, executables, snapshot
        self.provenance = output / "source-provenance.json"
        write_json(self.provenance, snapshot)
        self.provenance_sha = sha(self.provenance)
        self.script = Path(__file__).resolve()
        self.script_sha = sha(self.script)
        self.sequence = 0

    def check_inputs(self, executable):
        require(sha(executable) == self.executables[str(executable)], "executable changed during the run")
        require(sha(self.script) == self.script_sha, "benchmark kit changed during the run")
        require(sha(self.provenance) == self.provenance_sha, "source provenance record changed")
        if "root" in self.snapshot:
            root = Path(self.snapshot["root"])
            require(sha(root / "packaging/source-files.json") == self.snapshot["manifest_sha256"], "source manifest changed")
            for name, expected in self.snapshot["files_sha256"].items():
                require(sha(absolute_path(root / name)) == expected, "source changed: " + name)

    def run(self, label, executable, arguments, json_result=None):
        self.check_inputs(executable)
        self.sequence += 1
        stem = f"{self.sequence:03d}-{label}"
        command = [str(executable), *arguments]
        stdout, stderr = self.output / (stem + ".stdout"), self.output / (stem + ".stderr")
        command_path = self.output / (stem + ".command.json")
        write_json(command_path, {"command": command, "executable_sha256": sha(executable),
            "source_provenance_sha256": self.provenance_sha, "kit_sha256": self.script_sha,
            "started_utc": datetime.datetime.now(datetime.timezone.utc).isoformat()})
        started = time.monotonic()
        failure = None
        returncode = None
        cleanup = None
        status = self.output / (stem + ".launcher.json")
        with stdout.open("xb") as out, stderr.open("xb") as err:
            child = None
            try:
                child = OwnedProcess(command, out, err, status)
                returncode = child.wait(timeout=240)
            except BaseException as error:
                failure = error
            finally:
                if child is not None:
                    try:
                        cleanup = child.close()
                    except BaseException as error:
                        cleanup = {"error": str(error)}
                        if failure is None:
                            failure = error
                elapsed = time.monotonic() - started
        files = {p.name: sha(p) for p in (stdout, stderr, command_path)}
        if json_result is not None and json_result.is_file():
            files[json_result.name] = sha(json_result)
        if status.is_file():
            files[status.name] = sha(status)
        evidence = {"label": label, "command": command, "returncode": returncode,
                    "wall_seconds": elapsed, "files_sha256": files,
                    "owned_tree_cleanup": cleanup,
                    "failure": type(failure).__name__ if failure is not None else None}
        write_json(self.output / (stem + ".result.json"), evidence)
        if failure is not None:
            raise failure
        self.check_inputs(executable)
        require(returncode == 0, "command failed; inspect " + stem + ".stderr")
        return (json.loads(json_result.read_text(encoding="utf-8")) if json_result else stdout.read_text(encoding="utf-8")), evidence


def parser():
    result = argparse.ArgumentParser(description=__doc__)
    result.add_argument("--candidate", required=True, type=Path, help="absolute path to the new vanity CLI executable")
    result.add_argument("--baseline", type=Path, help="optional absolute path to the previous vanity CLI executable")
    result.add_argument("--backend", required=True, choices=("cpu", "opencl"))
    result.add_argument("--threads", type=int, required=True, help="same explicit CPU worker budget for both binaries")
    result.add_argument("--device", type=int, help="one explicit OpenCL discovery index (OpenCL only)")
    result.add_argument("--chain", default="ethereum")
    result.add_argument("--type", dest="address_type")
    result.add_argument("--strategy", choices=sorted(STRATEGIES), help="optional fixed-stream ablation for both binaries")
    result.add_argument("--source-root", type=Path, help="optional source checkout with exact packaging/source-files.json")
    result.add_argument("--out", required=True, type=Path, help="absolute directory that must not exist")
    return result


def main(argv=None):
    args = parser().parse_args(argv)
    require(1 <= args.threads <= 256, "threads must be 1..256")
    require((args.device is not None and args.device >= 0) if args.backend == "opencl" else args.device is None,
            "OpenCL requires --device; CPU must omit --device")
    args.candidate = absolute_path(args.candidate)
    require(args.candidate.is_file(), "candidate CLI is missing")
    if args.baseline:
        args.baseline = absolute_path(args.baseline)
        require(args.baseline.is_file(), "baseline CLI is missing")
    snapshot = source_snapshot(args.source_root)
    args.out = create_output(args.out)
    binaries = [args.candidate] + ([args.baseline] if args.baseline else [])
    recorder = Recorder(args.out, {str(p): sha(p) for p in binaries}, snapshot)
    inventory = {}
    for kind, executable in (("candidate", args.candidate), ("baseline", args.baseline)):
        if executable is None:
            continue
        version, _ = recorder.run(kind + "-version", executable, ["--version"])
        registry_text, _ = recorder.run(kind + "-chains", executable, ["chains"])
        hardware_text, _ = recorder.run(kind + "-hardware", executable, ["devices", "--json"])
        registry = json.loads(registry_text)
        inventory[kind] = {"version": version.strip(), "registry": registry, "hardware": json.loads(hardware_text)}
    row = profile_from_registry(inventory["candidate"]["registry"], args.chain, args.address_type)
    profile = row["profile"]
    require(row.get("cpu") is True and (args.backend == "cpu" or row.get("opencl") is True), "unsupported profile/backend")
    require(row.get("key_family") != "Ed25519" or args.strategy in (None, "linear"), "Ed25519 requires independent seeds")
    if args.baseline:
        old = profile_from_registry(inventory["baseline"]["registry"], args.chain, profile["address_type"])
        require(old["profile"] == profile, "baseline/candidate profiles differ")
    classes = ("prefix", "suffix") if args.chain in EVM else ("default-public-target",)
    results = []
    for pattern_class in classes:
        calibration_path = args.out / (pattern_class + "-calibration.json")
        calibration, _ = recorder.run(pattern_class + "-calibrate", args.candidate,
            benchmark_arguments(args, profile, pattern_class, calibration_path, candidate=True, calibrate=True), calibration_path)
        claim = calibration.get("calibration", {})
        selected_by = selection_kind(profile, args.backend, claim)
        choice = claim.get("choice")
        pairs = []
        for window in range(WINDOWS):
            order = ("baseline", "candidate") if window % 2 == 0 else ("candidate", "baseline")
            measured = {}
            for kind in order:
                executable = args.candidate if kind == "candidate" else args.baseline
                if executable is None:
                    continue
                path = args.out / f"{pattern_class}-{window + 1}-{kind}.json"
                report, evidence = recorder.run(f"{pattern_class}-{window + 1}-{kind}", executable,
                    benchmark_arguments(args, profile, pattern_class, path, candidate=kind == "candidate"), path)
                require(report.get("profile") == profile, "measured profile changed")
                require(report.get("warmup_seconds") == WARMUP, "wrong warmup duration")
                if kind == "candidate":
                    cached = report.get("calibration", {})
                    measured_selection(profile, args.backend, cached, choice, selected_by)
                rate = measured_rate(report, args.backend, args.threads)
                if args.strategy and rate["strategy"] != "independent-ed25519-seeds":
                    require(rate["strategy"] == args.strategy, "fixed enumeration override changed")
                measured[kind] = {**rate, "evidence": evidence}
            pair = {"window": window + 1, **measured}
            if args.baseline:
                pair["candidate_baseline_ratio"] = measured["candidate"]["per_second"] / measured["baseline"]["per_second"]
            pairs.append(pair)
        results.append({"pattern_class": pattern_class, "selection": selected_by, "calibration_choice": choice, "pairs": pairs,
            "candidate_median_per_second": statistics.median(p["candidate"]["per_second"] for p in pairs),
            "no_regression_every_pair": all(p["candidate_baseline_ratio"] >= .95 for p in pairs) if args.baseline else None})
    no_regression = all(r["no_regression_every_pair"] for r in results) if args.baseline else None
    summary = {"schema": 1, "status": "regression_detected" if no_regression is False else "measurements_complete",
        "profile": profile, "backend": args.backend, "threads": args.threads, "device": args.device,
        "source_provenance_sha256": recorder.provenance_sha, "binaries_sha256": recorder.executables,
        "hardware_and_registry": inventory, "fixed_strategy": args.strategy,
        "method": "Five sequential alternating paired windows; 8s warmup then 20s measurement per process; calibration or fixed standard implementation selection precedes measured processes; sum evaluations / maximum worker elapsed.",
        "rate_semantics": "actual evaluated candidates, not globally unique keys",
        "comparison_scope": "fixed-strategy ablation" if args.strategy else "old and new Automatic defaults; enumeration may differ",
        "performance_qualification": "this machine/profile/settings only" if args.baseline else "unpaired; no comparative qualification",
        "no_regression_every_pair": no_regression, "results": results}
    write_json(args.out / "summary.json", summary)
    print(str(args.out / "summary.json"))
    return 2 if no_regression is False else 0


if __name__ == "__main__":
    try:
        if sys.argv[1:] == [LAUNCHER]:
            raise SystemExit(owned_launcher())
        raise SystemExit(main())
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        print("Benchmark stopped: " + str(error), file=sys.stderr)
        raise SystemExit(1)
