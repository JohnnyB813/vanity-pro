"""Synthetic tests for the portable benchmark kit; never execute a search binary."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import hardware_benchmark as kit


def report(backend="cpu", threads=2):
    workers = []
    for index in range(threads if backend == "cpu" else 1):
        elapsed = 20.0 + index
        count = 2000 + index * 100
        workers.append({"device": f"cpu:{index}" if backend == "cpu" else "opencl:0:synthetic",
            "runs": [{"candidates": count, "seconds": elapsed, "per_second": count / elapsed}],
            "diagnostics": {"search_strategy": "linear", "candidate_family_width": 1}})
    return {"backend": backend, "runs": 1, "measurement_seconds": 20, "measurements": workers}


class HardwareBenchmarkTests(unittest.TestCase):
    def test_public_fixture_prefixes_cover_all_twenty_one_profiles(self):
        fixtures = Path(__file__).resolve().parent / "fixtures"
        vectors = json.loads((fixtures / "chains-v4.json").read_text(encoding="utf-8"))["vectors"]
        warthog = json.loads((fixtures / "warthog.json").read_text(encoding="utf-8"))
        vectors = vectors + [{"profile": warthog["profile"], "address": warthog["vectors"][0]["address"]}]
        addresses = {}
        for row in vectors:
            profile = row["profile"]
            addresses.setdefault((profile["chain"], profile["network"], profile["address_type"]), row["address"])
        evm = {"ethereum", "bnb", "polygon", "arbitrum", "optimism", "base", "avalanche"}
        self.assertEqual(kit.EVM, evm)
        for chain in evm:
            addresses[(chain, "mainnet", "eoa")] = addresses[("ethereum", "mainnet", "eoa")]
        self.assertEqual(len(addresses), 21)
        fixed = {("tron", "eoa"): "T", ("bitcoin", "p2pkh"): "1",
                 ("bitcoin", "p2wpkh"): "bc1q", ("bitcoin", "p2tr"): "bc1p",
                 ("litecoin", "p2pkh"): "L", ("litecoin", "p2wpkh"): "ltc1q",
                 ("dogecoin", "p2pkh"): "D", ("bitcoin-cash", "cashaddr"): "bitcoincash:q",
                 ("cosmos", "account"): "cosmos1", ("xrp", "classic"): "r",
                 ("solana", "ed25519"): "", ("stellar", "ed25519"): "G",
                 ("algorand", "ed25519"): "", ("warthog", "account"): ""}
        self.assertEqual(set(kit.PUBLIC_PREFIXES), {key for key in addresses if key[0] not in evm})
        self.assertEqual(len(kit.PUBLIC_PREFIXES), 14)
        args = SimpleNamespace(backend="cpu", threads=2, device=None, strategy=None, out=Path("synthetic"))
        for key, address in addresses.items():
            profile = dict(zip(("chain", "network", "address_type"), key))
            with self.subTest(profile=profile):
                if key[0] in evm:
                    expected = "0" * 16
                else:
                    fixed_prefix = fixed[(key[0], key[2])]
                    self.assertTrue(address.startswith(fixed_prefix))
                    expected = address[:len(fixed_prefix) + 8]
                    self.assertEqual(kit.PUBLIC_PREFIXES[key], expected)
                    self.assertNotEqual(expected, "0" * 16)
                for candidate, calibrate in ((False, False), (True, False), (True, True)):
                    command = kit.benchmark_arguments(args, profile, "prefix", Path("raw.json"),
                                                      candidate=candidate, calibrate=calibrate)
                    self.assertEqual(command.count("--prefix"), 1)
                    self.assertEqual(command[command.index("--prefix") + 1], expected)
                    self.assertNotIn("--suffix", command)
        with self.assertRaisesRegex(ValueError, "no public benchmark prefix"):
            kit.benchmark_arguments(args, {"chain": "solana", "network": "testnet", "address_type": "ed25519"},
                                    "prefix", Path("raw.json"), candidate=True)

    def test_evm_benchmark_arguments_are_unchanged(self):
        output = Path("raw.json")
        for backend in ("cpu", "opencl"):
            for strategy in (None, "linear", "endomorphism-v1"):
                args = SimpleNamespace(backend=backend, threads=16, device=0 if backend == "opencl" else None,
                                       strategy=strategy, out=Path("synthetic"))
                for chain in ("ethereum", "bnb", "polygon", "arbitrum", "optimism", "base", "avalanche"):
                    profile = {"chain": chain, "network": "mainnet", "address_type": "eoa"}
                    for pattern_class in ("prefix", "suffix"):
                        for candidate, calibrate in ((False, False), (True, False), (True, True)):
                            expected = ["benchmark", "--backend", backend, "--chain", chain,
                                        "--type", "eoa", "--threads", "16", "--seconds", "0.1" if calibrate else "20",
                                        "--warmup", "0" if calibrate else "8", "--runs", "1", "--out", str(output)]
                            if backend == "opencl":
                                expected += ["--devices", "0"]
                            expected += ["--" + pattern_class, "0" * 16]
                            if strategy:
                                expected += ["--search-strategy", strategy]
                            if candidate:
                                expected += ["--tuning", "auto" if calibrate else "off", "--tuning-cache",
                                             str(args.out / "calibration-cache")]
                            with self.subTest(backend=backend, chain=chain, pattern_class=pattern_class,
                                              candidate=candidate, calibrate=calibrate, strategy=strategy):
                                self.assertEqual(kit.benchmark_arguments(args, profile, pattern_class, output,
                                                                        candidate=candidate, calibrate=calibrate), expected)

    def test_fixed_standard_ed25519_is_explicit_and_never_claims_a_cache(self):
        claim = {"origin": kit.STANDARD_ED_ORIGIN, "choice": copy.deepcopy(kit.STANDARD_ED_CHOICE),
                 "locally_calibrated": False, "promoted": False, "pairs": None}
        for chain in ("solana", "stellar", "algorand"):
            profile = {"chain": chain, "network": "mainnet", "address_type": "ed25519"}
            kind = kit.selection_kind(profile, "cpu", claim)
            self.assertEqual(kind, "fixed standard Ed25519")
            kit.measured_selection(profile, "cpu", claim, claim["choice"], kind)
            for field, value in [("locally_calibrated", True), ("promoted", True), ("pairs", []),
                                 ("origin", "validated local calibration cache")]:
                changed = copy.deepcopy(claim)
                changed[field] = value
                with self.assertRaises(ValueError):
                    kit.measured_selection(profile, "cpu", changed, claim["choice"], kind)
            for field, value in [("strategy", "endomorphism-v1"), ("cpu_engine", "batched"),
                                 ("hash_mode", "simd"), ("ed_table", "radix64"), ("gpu_tuning", {})]:
                changed = copy.deepcopy(claim)
                changed["choice"][field] = value
                with self.assertRaises(ValueError):
                    kit.selection_kind(profile, "cpu", changed)
        for profile, backend in [({"chain": "ethereum", "network": "mainnet", "address_type": "eoa"}, "cpu"),
                                 ({"chain": "solana", "network": "mainnet", "address_type": "ed25519"}, "opencl"),
                                 ({"chain": "solana", "network": "testnet", "address_type": "ed25519"}, "cpu")]:
            with self.assertRaises(ValueError):
                kit.selection_kind(profile, backend, claim)
        ordinary = {"origin": "timeout", "locally_calibrated": False, "choice": {}}
        with self.assertRaises(ValueError):
            kit.selection_kind({"chain": "ethereum"}, "cpu", ordinary)

    def test_aggregate_uses_complete_counts_and_slowest_worker(self):
        result = kit.measured_rate(report(), "cpu", 2)
        self.assertEqual(result["evaluated"], 4100)
        self.assertEqual(result["seconds"], 21)
        self.assertEqual(result["per_second"], 4100 / 21)
        self.assertNotEqual(result["per_second"], 200)
        self.assertEqual(kit.measured_rate(report("opencl"), "opencl", 16)["workers"], ["opencl:0:synthetic"])

    def test_rejects_false_counters_rates_and_incomplete_windows(self):
        cases = []
        for count in (0, -1, True, 1.5, 2**64):
            changed = report()
            changed["measurements"][0]["runs"][0]["candidates"] = count
            cases.append(changed)
        for duration in (0, -1, float("inf"), float("nan"), 19.99, True):
            changed = report()
            changed["measurements"][0]["runs"][0]["seconds"] = duration
            cases.append(changed)
        for rate in (0, float("nan"), float("inf"), 123):
            changed = report()
            changed["measurements"][0]["runs"][0]["per_second"] = rate
            cases.append(changed)
        changed = report()
        changed["measurements"][0]["runs"].append(copy.deepcopy(changed["measurements"][0]["runs"][0]))
        cases.append(changed)
        for changed in cases:
            with self.subTest(changed=changed):
                with self.assertRaises(ValueError):
                    kit.measured_rate(changed, "cpu", 2)

    def test_rejects_hybrid_duplicate_missing_and_different_stream_workers(self):
        changed = report()
        changed["measurements"][1]["device"] = "opencl:0:mixed"
        cases = [changed]
        changed = report()
        changed["measurements"][1]["device"] = "cpu:0"
        cases.append(changed)
        changed = report()
        changed["measurements"].pop()
        cases.append(changed)
        changed = report()
        changed["measurements"][1]["diagnostics"] = {"search_strategy": "endomorphism-v1", "candidate_family_width": 6}
        cases.append(changed)
        for changed in cases:
            with self.assertRaises(ValueError):
                kit.measured_rate(changed, "cpu", 2)

    def test_ed_counts_are_complete_seed_microbatches(self):
        changed = report(threads=1)
        worker = changed["measurements"][0]
        worker["device"] = "trusted-ed25519-cpu:0"
        worker["runs"][0].update(candidates=2048, per_second=102.4)
        self.assertEqual(kit.measured_rate(changed, "cpu", 1)["strategy"], "independent-ed25519-seeds")
        worker["runs"][0].update(candidates=2049, per_second=2049 / 20)
        with self.assertRaises(ValueError):
            kit.measured_rate(changed, "cpu", 1)

    def test_old_and_new_commands_keep_default_strategy_and_calibration_separate(self):
        args = SimpleNamespace(backend="opencl", threads=16, device=0, strategy=None, out=Path("C:/synthetic"))
        profile = {"chain": "ethereum", "address_type": "eoa", "network": "mainnet"}
        old = kit.benchmark_arguments(args, profile, "suffix", Path("raw.json"), candidate=False)
        new = kit.benchmark_arguments(args, profile, "suffix", Path("raw.json"), candidate=True)
        calibration = kit.benchmark_arguments(args, profile, "suffix", Path("raw.json"), candidate=True, calibrate=True)
        self.assertNotIn("--tuning", old)
        self.assertNotIn("--tuning-cache", old)
        self.assertNotIn("--search-strategy", new)
        self.assertEqual(new[new.index("--tuning") + 1], "off")
        self.assertEqual(calibration[calibration.index("--tuning") + 1], "auto")
        self.assertEqual(new[new.index("--suffix") + 1], "0" * 16)
        self.assertEqual(new[new.index("--seconds") + 1], "20")
        self.assertEqual(new[new.index("--warmup") + 1], "8")
        args.strategy = "linear"
        self.assertIn("--search-strategy", kit.benchmark_arguments(args, profile, "prefix", Path("raw.json"), candidate=False))

    def test_duplicate_output_and_raw_files_never_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "unique"
            kit.create_output(output)
            kit.write_json(output / "raw.json", {"synthetic": True})
            with self.assertRaises(FileExistsError):
                kit.create_output(output)
            with self.assertRaises(FileExistsError):
                kit.write_json(output / "raw.json", {"replacement": True})
            self.assertEqual(json.loads((output / "raw.json").read_text()), {"synthetic": True})
        with self.assertRaises(ValueError):
            kit.absolute_path("relative-output")

    def test_timeout_kills_only_owned_child_and_retains_hashed_raw_evidence(self):
        class Child:
            killed = False

            def wait(self, timeout=None):
                raise kit.subprocess.TimeoutExpired(["synthetic"], timeout)

            def close(self):
                self.killed = True
                return {"active_processes": 0, "method": "synthetic owned tree"}

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            executable = root / "synthetic-cli"
            executable.write_bytes(b"this is data, never executed")
            output = kit.create_output(root / "results")
            recorder = kit.Recorder(output, {str(executable): kit.sha(executable)}, kit.source_snapshot(None))
            child = Child()
            with patch.object(kit, "OwnedProcess", return_value=child) as launch:
                with self.assertRaises(kit.subprocess.TimeoutExpired):
                    recorder.run("timeout", executable, ["--version"])
            self.assertTrue(child.killed)
            self.assertEqual(launch.call_count, 1)
            evidence = json.loads((output / "001-timeout.result.json").read_text())
            self.assertEqual(evidence["failure"], "TimeoutExpired")
            self.assertIsNone(evidence["returncode"])
            self.assertEqual(evidence["owned_tree_cleanup"]["active_processes"], 0)
            self.assertEqual(len(evidence["files_sha256"]), 3)
            for name, expected in evidence["files_sha256"].items():
                self.assertEqual(kit.sha(output / name), expected)

    def test_launcher_creation_failure_closes_job_and_preserves_original_error(self):
        with tempfile.TemporaryDirectory() as directory:
            job = Mock()
            expected = OSError("synthetic creation failure")
            with patch.object(kit, "is_windows", return_value=True), \
                    patch.object(kit, "WindowsJob", return_value=job), \
                    patch.object(kit.subprocess, "Popen", side_effect=expected):
                with self.assertRaises(OSError) as failure:
                    kit.OwnedProcess(["synthetic"], None, None, Path(directory) / "status.json")
            self.assertIs(failure.exception, expected)
            job.close.assert_called_once_with()
            job.assign.assert_not_called()
            job.terminate.assert_not_called()

    def test_assignment_failure_kills_and_joins_blocked_launcher_before_command_gate(self):
        with tempfile.TemporaryDirectory() as directory:
            job = Mock()
            expected = OSError("synthetic assignment failure")
            job.assign.side_effect = expected
            child = Mock()
            with patch.object(kit, "is_windows", return_value=True), \
                    patch.object(kit, "WindowsJob", return_value=job), \
                    patch.object(kit.subprocess, "Popen", return_value=child):
                with self.assertRaises(OSError) as failure:
                    kit.OwnedProcess(["synthetic"], None, None, Path(directory) / "status.json")
            self.assertIs(failure.exception, expected)
            child.stdin.write.assert_not_called()
            child.kill.assert_called_once_with()
            child.wait.assert_called_once_with(timeout=10)
            child.stdin.close.assert_called_once_with()
            job.close.assert_called_once_with()
            job.terminate.assert_not_called()

    def tree_canary(self, interrupt):
        # Real Python-only parent -> child -> grandchild. Every synthetic process
        # has an independent 20s lifetime bound if an assertion itself fails.
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            heartbeat, ready = root / "heartbeat", root / "ready"
            grandchild = root / "grandchild.py"
            grandchild.write_text("import pathlib,sys,time\np=pathlib.Path(sys.argv[1])\nend=time.monotonic()+20\nwhile time.monotonic()<end:\n with p.open('a') as f:f.write('alive\\n')\n time.sleep(.03)\n")
            parent = root / "parent.py"
            parent.write_text("import pathlib,subprocess,sys,time\nsubprocess.Popen([sys.executable,sys.argv[1],sys.argv[2]])\npathlib.Path(sys.argv[3]).write_text('ready')\ntime.sleep(20)\n")
            output = kit.create_output(root / "results")
            executable = Path(sys.executable).resolve()
            recorder = kit.Recorder(output, {str(executable): kit.sha(executable)}, kit.source_snapshot(None))

            def stopped_wait(tree, timeout):
                deadline = time.monotonic() + 5
                while not (ready.is_file() and heartbeat.is_file() and heartbeat.stat().st_size > 0):
                    if time.monotonic() >= deadline:
                        raise AssertionError("synthetic descendant did not start")
                    time.sleep(.01)
                if tree.job:
                    self.assertGreaterEqual(tree.job.active(), 3)
                if interrupt:
                    raise KeyboardInterrupt()
                raise kit.subprocess.TimeoutExpired(tree.command, timeout)

            expected = KeyboardInterrupt if interrupt else kit.subprocess.TimeoutExpired
            with patch.object(kit.OwnedProcess, "wait", stopped_wait):
                with self.assertRaises(expected):
                    recorder.run("real-tree", executable, [str(parent), str(grandchild), str(heartbeat), str(ready)])
            size = heartbeat.stat().st_size
            time.sleep(.15)
            self.assertEqual(heartbeat.stat().st_size, size, "owned grandchild survived cleanup")
            evidence = json.loads((output / "001-real-tree.result.json").read_text())
            self.assertEqual(evidence["failure"], expected.__name__)
            self.assertNotIn("error", evidence["owned_tree_cleanup"])
            if kit.os.name == "nt":
                self.assertEqual(evidence["owned_tree_cleanup"]["active_processes"], 0)
            for name, expected_hash in evidence["files_sha256"].items():
                self.assertEqual(kit.sha(output / name), expected_hash)

    def test_real_owned_tree_timeout_cleans_descendant(self):
        self.tree_canary(False)

    def test_real_owned_tree_keyboard_interrupt_cleans_descendant(self):
        self.tree_canary(True)

    def test_successful_command_still_cleans_owned_descendants(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            heartbeat = root / "heartbeat"
            descendant = root / "descendant.py"
            descendant.write_text("import pathlib,sys,time\np=pathlib.Path(sys.argv[1])\nend=time.monotonic()+20\nwhile time.monotonic()<end:\n with p.open('a') as f:f.write('alive\\n')\n time.sleep(.03)\n")
            parent = root / "parent.py"
            parent.write_text("import pathlib,subprocess,sys,time\np=pathlib.Path(sys.argv[2])\nsubprocess.Popen([sys.executable,sys.argv[1],str(p)])\nend=time.monotonic()+5\nwhile not p.exists() and time.monotonic()<end:time.sleep(.01)\n")
            output = kit.create_output(root / "results")
            executable = Path(sys.executable).resolve()
            recorder = kit.Recorder(output, {str(executable): kit.sha(executable)}, kit.source_snapshot(None))
            _, evidence = recorder.run("success-tree", executable, [str(parent), str(descendant), str(heartbeat)])
            self.assertEqual(evidence["returncode"], 0)
            self.assertIsNone(evidence["failure"])
            size = heartbeat.stat().st_size
            time.sleep(.15)
            self.assertEqual(heartbeat.stat().st_size, size)
            self.assertIn("001-success-tree.launcher.json", evidence["files_sha256"])

    def test_registry_selection_and_source_inventory_validation(self):
        registry = [{"profile": {"chain": "bitcoin", "address_type": kind}} for kind in ("p2pkh", "p2wpkh", "p2tr")]
        self.assertEqual(kit.profile_from_registry(registry, "bitcoin", None)["profile"]["address_type"], "p2pkh")
        self.assertEqual(kit.profile_from_registry(registry, "bitcoin", "p2tr")["profile"]["address_type"], "p2tr")
        with self.assertRaises(ValueError):
            kit.profile_from_registry(registry, "ethereum", None)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "packaging").mkdir()
            (root / "public.txt").write_text("synthetic public source")
            manifest = root / "packaging/source-files.json"
            manifest.write_text(json.dumps({"schema": 1, "files": [{"path": "public.txt"}]}))
            snapshot = kit.source_snapshot(root)
            self.assertEqual(snapshot["files_sha256"], {"public.txt": kit.sha(root / "public.txt")})
            self.assertFalse(snapshot["build_attestation"])
            for selected in ([{"path": "../escape"}], [{"path": "public.txt"}, {"path": "PUBLIC.TXT"}], [{"path": "missing"}]):
                manifest.write_text(json.dumps({"schema": 1, "files": selected}))
                with self.assertRaises(ValueError):
                    kit.source_snapshot(root)


if __name__ == "__main__":
    unittest.main()
