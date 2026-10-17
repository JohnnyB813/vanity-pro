"""Public-only startup/first-result test, verified with independent eth-keys.

The known generator test input is never a production wallet. Requires the same
development-only eth-keys dependency as verify_fixture.py. No secrets are printed.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import time
import uuid
from eth_keys import keys

PUBLIC = ("79be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959f2815b16f81798"
          "483ada7726a3c4655da4fbfc0e1108a8fd17b448a68554199c47d08ffb10d4b8")
ORDER = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def run(cmd, log):
    started = time.perf_counter()
    first = None
    with log.open("wb") as stream:
        proc = subprocess.Popen([str(a) for a in cmd], stdout=stream,
                                stderr=subprocess.STDOUT, creationflags=FLAGS)
        while proc.poll() is None:
            if first is None and "Address:" in log.read_text(errors="replace"):
                first = time.perf_counter() - started
            if time.perf_counter() - started > 90:
                proc.kill()
                proc.wait()
                raise RuntimeError("Latency validation timed out")
            time.sleep(0.01)
    assert proc.returncode == 0, f"Inspect {log}"
    return time.perf_counter() - started, first, log.read_text(errors="replace")


def verify(offset, address):
    scalar = (1 + int(offset, 16)) % ORDER
    assert scalar != 0
    actual = keys.PrivateKey(scalar.to_bytes(32, "big")).public_key.to_checksum_address()
    assert actual[2:].lower() == address.removeprefix("0x").lower()
    assert actual[2:].lower().startswith("00000")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--vanity", type=Path, required=True)
    p.add_argument("--reference", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--batch-size", type=int, default=4_194_304)
    args = p.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    job = {"schema":1,"session_id":str(uuid.uuid4()),"public_key":"02"+PUBLIC[:64],
           "pattern":{"prefix":"00000","suffix":""}}
    (args.output / "job.json").write_text(json.dumps(job))
    encoded = lambda value: json.dumps(value, separators=(",", ":")).encode()
    checkpoint = {"schema":1,"job_hash":hashlib.sha256(encoded(job)).hexdigest(),
                  "next":"0"*64,"completed":[],"pending":[],"candidate":None,
                  "elapsed_seconds":0.0,"fault":None}
    (args.output / "checkpoint.json").write_text(json.dumps({
        "sha256":hashlib.sha256(encoded(checkpoint)).hexdigest(),"payload":checkpoint}))
    vanity_command = [args.vanity.resolve(), "search", "--job", (args.output/"job.json").resolve(),
                      "--backend", "opencl", "--devices", "0", "--batch-size", str(args.batch_size), "--json"]
    wall, _, output = run(vanity_command, args.output/"vanity.log")
    result = json.loads(output)
    verify(result["candidate"]["offset"], result["candidate"]["address"])
    report = {"public_test_only":True,"independent_reference":"eth-keys 0.7.0",
              "vanity":{"command":[str(a) for a in vanity_command],
                        "wall_to_valid_result_seconds":wall,"progress":result}}
    time.sleep(30)
    reference_command = [args.reference.resolve(), "profanity", "--public-key", PUBLIC,
                         "--exact", "00000", "--backend", "opencl", "--kernel", "tuned",
                         "--no-cache", "--seconds", "5"]
    wall, first, output = run(reference_command, args.output/"1miner.log")
    hits = re.findall(r"Offset: 0x([\da-f]+)\s+Address: (0x[\da-fA-F]{40})", output)
    assert hits and first is not None, "Reference produced no valid results"
    assert "UNVERIFIED" not in output and "not kept" not in output
    for offset, address in hits:
        verify(offset, address)
    report["1miner"] = {"command":[str(a) for a in reference_command],
                        "process_wall_seconds":wall,"wall_to_first_result_seconds":first,
                        "independently_verified_hits":len(hits)}
    (args.output / "latency.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
